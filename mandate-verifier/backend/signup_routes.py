"""eyez ON YOU — public self-serve signup, payment, and subscription routes.

Plugs into FastAPI as a router. Register in main.py:

    from signup_routes import router as signup_router
    app.include_router(signup_router)

PUBLIC ENDPOINTS (no auth)
--------------------------
- POST /signup/check-email      : is this email/company name available?
- POST /signup/create           : create company + admin user + subscription (trialing)
- POST /signup/payment          : tokenise card via Peach, attach to subscription
- POST /signup/verify-email     : consume email-verification token
- GET  /signup/plans            : list available plans (read by the marketing site)

AUTHED ENDPOINTS
----------------
- GET    /billing/subscription      : my company's subscription
- GET    /billing/payment-events    : my company's payment history
- POST   /billing/replace-card      : tokenise a new card, replace the old token
- POST   /billing/cancel            : cancel at period end
- POST   /billing/resume            : un-cancel before period end

INTERNAL (super-admin only)
---------------------------
- POST /admin/billing/charge-now/{company_id}  : manually trigger a charge (test or rescue)
- POST /admin/billing/run-monthly-cycle        : run the monthly billing cycle now
                                                 (in production this is a cron job)

TRIAL / SUBSCRIPTION GATE
-------------------------
The helper `gate_subscription(company)` is what main.py calls before every
verification. It raises HTTPException(402) when:
  - no subscription exists AND company.onboarded_via='signup'  → expired trial
  - subscription.status in {'expired', 'cancelled'}
  - subscription.status == 'past_due' AND past 5-day grace window

This lets existing companies (created via admin) work without subscriptions —
the gate is only active for self-serve customers.
"""
from __future__ import annotations
import os
import re
import hashlib
import secrets
import logging
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session
from slowapi import Limiter
from slowapi.util import get_remote_address

from database import get_db, Company, User
from security import (
    hash_password, create_access_token, get_current_user, require_super_admin,
    validate_password_strength,
)

# These four come from database_eyez.py (or copied into database.py)
from database_eyez import Subscription, PaymentEvent, EmailVerificationToken, SignupAudit

import peach_stub as peach

log = logging.getLogger("signup")
router = APIRouter(tags=["signup_billing"])

# Shared limiter — slowapi keys decorators to request.state.limiter so it
# resolves the same instance configured in main.py.
_limiter = Limiter(key_func=get_remote_address)

TRIAL_DAYS = 14
GRACE_DAYS_PAST_DUE = 5     # how long after a failed charge we still allow verifications
EMAIL_TOKEN_TTL_HOURS = 72
AUTH_AMOUNT_CENTS = 100     # R1 auth at signup; refunded immediately (in real Peach, voided)
EYEZ_PUBLIC_BASE_URL = os.environ.get("EYEZ_PUBLIC_BASE_URL", "")  # e.g. https://eyez.example.com


# ─── Plan catalog ───────────────────────────────────────────────────────
# Single source of truth — used by /signup/plans AND by trial creation to
# snapshot the price on the Subscription row. Customer-visible prices match
# what the marketing site shows.
PLANS = {
    "basic": {
        "id": "basic",
        "name": "Basic",
        "monthly_cents": 500000,     # R5,000
        "per_voice_cents": 50,        # R0.50
        "per_pdf_cents": 30,          # R0.30
        "capture_enabled": False,
        "tier_label": "basic",
        "max_users": 3,
    },
    "growth": {
        "id": "growth",
        "name": "Growth",
        "monthly_cents": 1500000,    # R15,000
        "per_voice_cents": 50,
        "per_pdf_cents": 30,
        "capture_enabled": True,
        "tier_label": "growth",
        "max_users": 15,
    },
    "enterprise": {
        "id": "enterprise",
        "name": "Enterprise",
        "monthly_cents": 5000000,    # R50,000
        "per_voice_cents": 50,
        "per_pdf_cents": 30,
        "capture_enabled": True,
        "tier_label": "enterprise",
        "max_users": 9999,
    },
}


# ─── Helpers ────────────────────────────────────────────────────────────

def _slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "company"


def _client_meta(request: Request) -> tuple[Optional[str], Optional[str]]:
    ip = request.client.host if request and request.client else None
    ua = request.headers.get("user-agent") if request else None
    return ip, (ua or "")[:1000]


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _log_audit(db, *, email, plan_id, stage, company_id=None, user_id=None,
               company_name_attempted=None, ip=None, ua=None, detail=None):
    db.add(SignupAudit(
        email=email, plan_id=plan_id, stage=stage,
        company_id=company_id, user_id=user_id,
        company_name_attempted=company_name_attempted,
        ip_address=ip, user_agent=ua, detail=detail,
    ))


def _log_payment_event(db, *, company_id, subscription_id, event_type, amount_cents=0,
                        result_code=None, result_message=None, reference=None,
                        card_brand=None, card_last4=None, ip=None, ua=None):
    db.add(PaymentEvent(
        company_id=company_id, subscription_id=subscription_id,
        event_type=event_type, amount_cents=amount_cents,
        processor=peach.PEACH_MODE,
        processor_reference=reference,
        result_code=result_code, result_message=result_message,
        card_brand=card_brand, card_last4=card_last4,
        ip_address=ip, user_agent=ua,
    ))


def _create_email_verification(db: Session, user: User) -> str:
    """Generate a one-time email-verification token. Returns the raw token
    (shown ONCE — the DB only has the hash)."""
    raw = secrets.token_urlsafe(32)
    db.add(EmailVerificationToken(
        token_hash=_hash_token(raw),
        user_id=user.id,
        email_at_issue=user.email,
        expires_at=datetime.utcnow() + timedelta(hours=EMAIL_TOKEN_TTL_HOURS),
    ))
    return raw


# ─── Trial / subscription gate ──────────────────────────────────────────

def gate_subscription(company: Company, db: Session) -> None:
    """Raise HTTPException(402) if this company can't currently use paid features.

    Called by main.py before voice + pdf verification. Existing companies
    (onboarded_via != 'signup') with no subscription row are exempt — the
    gate only activates for self-serve customers.

    Status meanings:
      trialing  → ok if trial_ends_at in future, else expire & block
      active    → ok
      past_due  → ok within GRACE_DAYS_PAST_DUE, else block
      cancelled → block (customer turned themselves off)
      expired   → block (trial ended without payment)
    """
    sub = db.query(Subscription).filter(Subscription.company_id == company.id).first()
    if not sub:
        # Legacy or admin-onboarded company — no gate.
        return

    now = datetime.utcnow()

    if sub.status == "trialing":
        if now <= sub.trial_ends_at:
            return  # in trial, ok
        # Trial elapsed and no charge made → expire
        sub.status = "expired"
        db.commit()
        raise HTTPException(402, "Your 14-day trial has ended. Add a payment method to continue using eyez.")

    if sub.status == "active":
        return

    if sub.status == "past_due":
        ref = sub.last_charged_at or sub.trial_ends_at
        if ref and now <= ref + timedelta(days=GRACE_DAYS_PAST_DUE):
            return
        raise HTTPException(402, "Your last payment failed. Update your card in Billing to continue using eyez.")

    if sub.status == "cancelled":
        # If they cancelled but the period hasn't ended yet, allow
        if sub.cancel_at_period_end and sub.next_billing_at and now < sub.next_billing_at:
            return
        raise HTTPException(402, "Your subscription has been cancelled. Reactivate from Billing to continue.")

    if sub.status == "expired":
        raise HTTPException(402, "Your trial has expired. Add a payment method to continue.")


# ─── Public schemas ─────────────────────────────────────────────────────

class CheckEmailIn(BaseModel):
    email: EmailStr
    company_name: Optional[str] = None


class SignupCreateIn(BaseModel):
    # Company step
    company_name: str = Field(min_length=2, max_length=200)
    industry: str = Field(min_length=1, max_length=50)
    company_size: str = Field(min_length=1, max_length=20)
    plan_id: str

    # Account step
    full_name: str = Field(min_length=2, max_length=200)
    work_email: EmailStr
    phone: str = Field(min_length=6, max_length=30)
    password: str = Field(min_length=10, max_length=200)
    accept_terms: bool


class SignupCreateOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    company_id: int
    user_id: int
    subscription_id: int
    trial_ends_at: str
    needs_payment: bool = True
    needs_email_verification: bool = True
    email_verification_token_dev: Optional[str] = None  # only populated when EYEZ_DEV_RETURN_TOKEN=1


class PaymentIn(BaseModel):
    # Card — never persisted, sent straight to Peach
    pan: str = Field(min_length=12, max_length=25)
    cardholder_name: str = Field(min_length=2, max_length=100)
    expiry_mm: str = Field(min_length=1, max_length=2)
    expiry_yy: str = Field(min_length=2, max_length=2)
    cvc: str = Field(min_length=3, max_length=4)
    # Billing address (kept on subscription)
    billing_company: Optional[str] = None
    billing_vat: Optional[str] = None
    billing_address: str
    billing_city: str
    billing_postcode: str
    billing_country: str = "South Africa"


class PaymentOut(BaseModel):
    success: bool
    card_brand: Optional[str] = None
    card_last4: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None


class VerifyEmailIn(BaseModel):
    token: str


# ─── Public endpoints ───────────────────────────────────────────────────

@router.get("/signup/plans")
def list_plans():
    """Public — list plans the marketing site can render."""
    return {"plans": [
        {
            "id": p["id"],
            "name": p["name"],
            "monthly_cents": p["monthly_cents"],
            "per_voice_cents": p["per_voice_cents"],
            "per_pdf_cents": p["per_pdf_cents"],
            "capture_enabled": p["capture_enabled"],
            "max_users": p["max_users"],
        } for p in PLANS.values()
    ]}


@router.post("/signup/check-email")
@_limiter.limit("20/minute")
def check_email(request: Request, data: CheckEmailIn, db: Session = Depends(get_db)):
    """Lightweight pre-check — used by the onboarding form to warn early."""
    email_taken = db.query(User).filter(User.email == data.email).first() is not None
    name_taken = False
    if data.company_name:
        name_taken = db.query(Company).filter(Company.name == data.company_name).first() is not None
    return {"email_available": not email_taken, "company_name_available": not name_taken}


@router.post("/signup/create", response_model=SignupCreateOut)
@_limiter.limit("5/minute")
def signup_create(request: Request, data: SignupCreateIn, db: Session = Depends(get_db)):
    """Create a company + admin user + trialing subscription. No card required
    at this stage — the caller hits /signup/payment next.

    Returns an access token so the rest of the flow (and the post-onboarding
    welcome screen) is authenticated."""
    ip, ua = _client_meta(request)

    if data.plan_id not in PLANS:
        raise HTTPException(400, "Unknown plan")
    if not data.accept_terms:
        raise HTTPException(400, "You must accept the Master Service Agreement to continue")
    validate_password_strength(data.password)

    plan = PLANS[data.plan_id]

    # Duplicate checks
    if db.query(User).filter(User.email == data.work_email).first():
        _log_audit(db, email=data.work_email, plan_id=data.plan_id,
                   stage="failed_duplicate", ip=ip, ua=ua,
                   detail="email already registered",
                   company_name_attempted=data.company_name)
        db.commit()
        raise HTTPException(400, "An account with that email already exists. Try signing in.")
    if db.query(Company).filter(Company.name == data.company_name).first():
        _log_audit(db, email=data.work_email, plan_id=data.plan_id,
                   stage="failed_duplicate", ip=ip, ua=ua,
                   detail="company name already registered",
                   company_name_attempted=data.company_name)
        db.commit()
        raise HTTPException(400, "A company with that name already exists. Try a variation.")

    # Slug — guarantee uniqueness with a numeric suffix if needed
    base_slug = _slugify(data.company_name)
    slug = base_slug
    suffix = 1
    while db.query(Company).filter(Company.slug == slug).first():
        suffix += 1
        slug = f"{base_slug}-{suffix}"

    # Create company with plan-derived billing config + feature flags.
    # These match the legacy super-admin "Create Company" flow so verifications,
    # capture, costs, and admin UIs continue to work without further code changes.
    co = Company(
        name=data.company_name,
        slug=slug,
        primary_colour="#1FB6E6",       # eyez cyan by default; admin can change
        is_active=True,
        # Billing snapshot (super-admin can adjust later in AdminCompanies UI)
        monthly_fee_cents=plan["monthly_cents"],
        voice_mandate_cents=plan["per_voice_cents"],
        pdf_mandate_cents=plan["per_pdf_cents"],
        bill_monthly_fee=True,
        bill_voice_mandates=True,
        bill_pdf_mandates=True,
        bill_capture_monthly=plan["capture_enabled"],
        billing_mode="byok",            # platform is BYOK-only as of v5.1
        saas_tier=plan["tier_label"],
        capture_enabled=plan["capture_enabled"],
        industry=data.industry,
        company_size=data.company_size,
        onboarded_via="signup",
    )
    db.add(co)
    db.flush()  # need co.id for User.company_id and Subscription.company_id

    # First user — company admin, immediately active
    user = User(
        email=data.work_email,
        hashed_password=hash_password(data.password),
        full_name=data.full_name,
        role="company_admin",
        company_id=co.id,
        is_active=True,
    )
    db.add(user)
    db.flush()

    # Trial subscription
    now = datetime.utcnow()
    sub = Subscription(
        company_id=co.id,
        plan_id=plan["id"],
        plan_monthly_cents=plan["monthly_cents"],
        trial_started_at=now,
        trial_ends_at=now + timedelta(days=TRIAL_DAYS),
        status="trialing",
        next_billing_at=now + timedelta(days=TRIAL_DAYS),
        payment_processor=peach.PEACH_MODE,
    )
    db.add(sub)
    db.flush()

    # Email verification token (dev/local can return it directly when EYEZ_DEV_RETURN_TOKEN=1)
    raw_email_token = _create_email_verification(db, user)
    return_token = os.environ.get("EYEZ_DEV_RETURN_TOKEN") == "1"

    _log_audit(db, email=data.work_email, plan_id=data.plan_id, stage="completed",
               company_id=co.id, user_id=user.id, ip=ip, ua=ua,
               company_name_attempted=data.company_name)
    db.commit()

    access_token = create_access_token(user.id)
    return SignupCreateOut(
        access_token=access_token,
        company_id=co.id,
        user_id=user.id,
        subscription_id=sub.id,
        trial_ends_at=sub.trial_ends_at.isoformat() + "Z",
        needs_payment=True,
        needs_email_verification=True,
        email_verification_token_dev=raw_email_token if return_token else None,
    )


@router.post("/signup/payment", response_model=PaymentOut)
@_limiter.limit("10/minute")
def signup_payment(
    request: Request,
    data: PaymentIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Tokenise the card via Peach (or stub) and attach it to the user's
    company subscription. Records every attempt — success or failure — in
    payment_events for audit + reconciliation.

    The caller authenticates with the token returned from /signup/create,
    so we know exactly which company this card belongs to.
    """
    ip, ua = _client_meta(request)

    if not user.company_id:
        raise HTTPException(400, "User is not attached to a company")

    sub = db.query(Subscription).filter(Subscription.company_id == user.company_id).first()
    if not sub:
        raise HTTPException(400, "No subscription found for this company. Complete signup first.")

    # Defence in depth: validate expiry format before we hand to Peach
    if not data.expiry_mm.isdigit() or not data.expiry_yy.isdigit():
        raise HTTPException(400, "Invalid expiry format")
    mm = int(data.expiry_mm)
    if mm < 1 or mm > 12:
        raise HTTPException(400, "Invalid expiry month")

    _log_payment_event(
        db, company_id=user.company_id, subscription_id=sub.id,
        event_type="tokenise_attempt", amount_cents=AUTH_AMOUNT_CENTS,
        ip=ip, ua=ua,
    )
    db.commit()  # flush attempt before Peach call

    result = peach.tokenise_card(
        pan=data.pan,
        cardholder_name=data.cardholder_name,
        expiry_mm=data.expiry_mm.zfill(2),
        expiry_yy=data.expiry_yy,
        cvc=data.cvc,
        auth_amount_cents=AUTH_AMOUNT_CENTS,
    )

    if not result.success:
        _log_payment_event(
            db, company_id=user.company_id, subscription_id=sub.id,
            event_type="tokenise_failed",
            result_code=result.error_code,
            result_message=result.error_message,
            reference=result.processor_reference,
            card_brand=result.card_brand, card_last4=result.card_last4,
            ip=ip, ua=ua,
        )
        db.commit()
        return PaymentOut(
            success=False,
            card_brand=result.card_brand,
            card_last4=result.card_last4,
            error_code=result.error_code,
            error_message=result.error_message or "Card could not be authorised",
        )

    # Persist the durable token + safe card metadata.
    sub.payment_token = result.registration_id
    sub.payment_processor = peach.PEACH_MODE
    sub.card_brand = result.card_brand
    sub.card_bin = result.card_bin
    sub.card_last4 = result.card_last4
    sub.card_expiry = result.card_expiry
    sub.card_holder = result.card_holder
    sub.card_added_at = datetime.utcnow()
    # Billing address
    sub.billing_company = data.billing_company or sub.billing_company
    sub.billing_vat = data.billing_vat
    sub.billing_address = data.billing_address
    sub.billing_city = data.billing_city
    sub.billing_postcode = data.billing_postcode
    sub.billing_country = data.billing_country

    _log_payment_event(
        db, company_id=user.company_id, subscription_id=sub.id,
        event_type="tokenise_success", amount_cents=AUTH_AMOUNT_CENTS,
        reference=result.processor_reference,
        card_brand=result.card_brand, card_last4=result.card_last4,
        result_code=peach.PEACH_MODE == "stub" and "stub_ok" or "000.100.110",
        ip=ip, ua=ua,
    )
    db.commit()

    return PaymentOut(success=True, card_brand=result.card_brand, card_last4=result.card_last4)


@router.post("/signup/verify-email")
@_limiter.limit("10/minute")
def verify_email(request: Request, data: VerifyEmailIn, db: Session = Depends(get_db)):
    """Consume a one-time email verification token. Marks the company
    email_verified_at so admin UI can hide the 'verify your email' banner."""
    ip, _ = _client_meta(request)
    record = db.query(EmailVerificationToken).filter(
        EmailVerificationToken.token_hash == _hash_token(data.token)
    ).first()
    if not record:
        raise HTTPException(404, "Invalid verification link")
    if record.used_at:
        raise HTTPException(400, "This verification link has already been used")
    if record.expires_at < datetime.utcnow():
        raise HTTPException(400, "This verification link has expired. Sign in and request a new one from Account.")

    record.used_at = datetime.utcnow()
    record.used_from_ip = ip
    user = db.query(User).filter(User.id == record.user_id).first()
    if user and user.company_id:
        co = db.query(Company).filter(Company.id == user.company_id).first()
        if co:
            co.email_verified_at = datetime.utcnow()
    db.commit()
    return {"verified": True}


# ─── Authed billing endpoints ───────────────────────────────────────────

def _my_sub(db: Session, user: User) -> Subscription:
    if not user.company_id:
        raise HTTPException(400, "No company attached")
    sub = db.query(Subscription).filter(Subscription.company_id == user.company_id).first()
    if not sub:
        raise HTTPException(404, "No subscription for this company")
    return sub


def _sub_to_dict(sub: Subscription) -> dict:
    return {
        "id": sub.id,
        "plan_id": sub.plan_id,
        "plan_monthly_cents": sub.plan_monthly_cents,
        "status": sub.status,
        "trial_started_at": sub.trial_started_at.isoformat() + "Z" if sub.trial_started_at else None,
        "trial_ends_at": sub.trial_ends_at.isoformat() + "Z" if sub.trial_ends_at else None,
        "next_billing_at": sub.next_billing_at.isoformat() + "Z" if sub.next_billing_at else None,
        "card_brand": sub.card_brand,
        "card_last4": sub.card_last4,
        "card_expiry": sub.card_expiry,
        "card_holder": sub.card_holder,
        "cancel_at_period_end": sub.cancel_at_period_end,
        "last_charged_at": sub.last_charged_at.isoformat() + "Z" if sub.last_charged_at else None,
        "last_charge_amount_cents": sub.last_charge_amount_cents,
    }


@router.get("/billing/subscription")
def my_subscription(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sub = _my_sub(db, user)
    return _sub_to_dict(sub)


@router.get("/billing/payment-events")
def my_payment_events(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user.company_id:
        raise HTTPException(400, "No company attached")
    rows = db.query(PaymentEvent).filter(
        PaymentEvent.company_id == user.company_id
    ).order_by(PaymentEvent.created_at.desc()).limit(100).all()
    return [{
        "id": r.id, "event_type": r.event_type, "amount_cents": r.amount_cents,
        "currency": r.currency, "result_code": r.result_code, "result_message": r.result_message,
        "card_brand": r.card_brand, "card_last4": r.card_last4,
        "processor_reference": r.processor_reference,
        "created_at": r.created_at.isoformat() + "Z",
    } for r in rows]


@router.post("/billing/replace-card", response_model=PaymentOut)
@_limiter.limit("10/minute")
def replace_card(
    request: Request,
    data: PaymentIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Add a new card (replacing the existing token). Same flow as signup but
    available to the logged-in admin."""
    if user.role not in ("super_admin", "company_admin"):
        raise HTTPException(403, "Only company admins can update billing")
    # Re-use signup_payment — it does the right thing because the user already
    # has a company + subscription.
    return signup_payment(request, data, db, user)


class CancelIn(BaseModel):
    reason: Optional[str] = None


@router.post("/billing/cancel")
def cancel_subscription(
    data: CancelIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role not in ("super_admin", "company_admin"):
        raise HTTPException(403, "Only company admins can cancel billing")
    sub = _my_sub(db, user)
    sub.cancel_at_period_end = True
    sub.cancelled_at = datetime.utcnow()
    sub.cancellation_reason = (data.reason or "")[:1000]
    # Don't change status yet — they keep access until next_billing_at
    db.commit()
    return {"cancelled": True, "access_until": sub.next_billing_at.isoformat() + "Z" if sub.next_billing_at else None}


@router.post("/billing/resume")
def resume_subscription(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role not in ("super_admin", "company_admin"):
        raise HTTPException(403, "Only company admins can resume billing")
    sub = _my_sub(db, user)
    if not sub.cancel_at_period_end:
        return {"already_active": True}
    sub.cancel_at_period_end = False
    sub.cancelled_at = None
    sub.cancellation_reason = None
    db.commit()
    return {"resumed": True}


# ─── Internal billing operations (super-admin) ──────────────────────────

def _charge_subscription(db: Session, sub: Subscription) -> PaymentEvent:
    """Charge a subscription's stored card for one month. Updates sub.status
    based on outcome. Returns the PaymentEvent row created."""
    if not sub.payment_token:
        ev = PaymentEvent(
            company_id=sub.company_id, subscription_id=sub.id,
            event_type="charge_failed", amount_cents=sub.plan_monthly_cents,
            processor=sub.payment_processor or peach.PEACH_MODE,
            result_code="missing_token", result_message="No payment token on subscription",
        )
        db.add(ev)
        sub.status = "past_due"
        db.commit()
        return ev

    db.add(PaymentEvent(
        company_id=sub.company_id, subscription_id=sub.id,
        event_type="charge_attempt", amount_cents=sub.plan_monthly_cents,
        processor=sub.payment_processor or peach.PEACH_MODE,
    ))
    db.commit()

    result = peach.charge_registered_card(
        registration_id=sub.payment_token,
        amount_cents=sub.plan_monthly_cents,
        description=f"eyez {sub.plan_id} subscription",
    )

    ev = PaymentEvent(
        company_id=sub.company_id, subscription_id=sub.id,
        event_type="charge_success" if result.success else "charge_failed",
        amount_cents=sub.plan_monthly_cents,
        processor=sub.payment_processor or peach.PEACH_MODE,
        processor_reference=result.processor_reference,
        result_code=result.error_code, result_message=result.error_message,
        card_brand=sub.card_brand, card_last4=sub.card_last4,
    )
    db.add(ev)

    if result.success:
        sub.status = "active"
        sub.last_charged_at = datetime.utcnow()
        sub.last_charge_amount_cents = sub.plan_monthly_cents
        sub.last_charge_reference = result.processor_reference
        sub.next_billing_at = datetime.utcnow() + timedelta(days=30)
    else:
        sub.status = "past_due"
    db.commit()
    return ev


@router.post("/admin/billing/charge-now/{company_id}")
def admin_charge_now(
    company_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(require_super_admin),
):
    """Super-admin: charge a company's subscription right now. Useful for
    rescuing a past-due account or testing the live integration."""
    sub = db.query(Subscription).filter(Subscription.company_id == company_id).first()
    if not sub:
        raise HTTPException(404, "No subscription for this company")
    ev = _charge_subscription(db, sub)
    return {
        "success": ev.event_type == "charge_success",
        "event_id": ev.id,
        "result_code": ev.result_code,
        "result_message": ev.result_message,
        "subscription_status": sub.status,
    }


@router.post("/admin/billing/run-monthly-cycle")
def admin_run_monthly_cycle(
    db: Session = Depends(get_db),
    actor: User = Depends(require_super_admin),
):
    """Charge every subscription whose next_billing_at has passed.
    In production this runs from a daily cron. Idempotent — only charges
    subscriptions actually due."""
    now = datetime.utcnow()
    due = db.query(Subscription).filter(
        Subscription.next_billing_at <= now,
        Subscription.status.in_(["trialing", "active", "past_due"]),
        Subscription.cancel_at_period_end == False,  # noqa: E712
    ).all()

    successes, failures = 0, 0
    for sub in due:
        # If trial just ended for this row, the charge transition handles status
        ev = _charge_subscription(db, sub)
        if ev.event_type == "charge_success":
            successes += 1
        else:
            failures += 1

    # Also flip cancel_at_period_end → cancelled when period ends
    cancelling = db.query(Subscription).filter(
        Subscription.cancel_at_period_end == True,  # noqa: E712
        Subscription.next_billing_at <= now,
        Subscription.status != "cancelled",
    ).all()
    for sub in cancelling:
        sub.status = "cancelled"
    db.commit()

    return {
        "processed": len(due),
        "successes": successes,
        "failures": failures,
        "cancelled_at_period_end": len(cancelling),
    }
