"""Admin endpoints: companies, users/invitations, requirements, billing, settings, dashboard."""
import re
from datetime import datetime, timedelta, date
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import func, and_

from database import (
    get_db, Company, User, Invitation, MandateRequirement, Verification, PlatformSettings
)
from security import (
    get_current_user, require_admin, require_super_admin, generate_invite_token,
)
from extract import generate_requirements_from_doc

router = APIRouter(prefix="/admin", tags=["admin"])


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "company"


# ── Companies ───────────────────────────────────────────────────
class CompanyIn(BaseModel):
    name: str
    primary_colour: str | None = "#111827"
    monthly_fee_cents: int | None = 0
    user_monthly_cents: int | None = 0
    voice_mandate_cents: int | None = 500
    pdf_mandate_cents: int | None = 300
    monthly_capture_fee_cents: int | None = 0
    bill_monthly_fee: bool | None = True
    bill_per_user: bool | None = False
    bill_voice_mandates: bool | None = True
    bill_pdf_mandates: bool | None = True
    bill_capture_monthly: bool | None = False
    billing_mode: str | None = "byok"  # always 'byok' since v5.1; field kept for forward compat
    saas_tier: str | None = None  # display-only label e.g. "basic" | "growth" | "enterprise"
    capture_enabled: bool | None = False  # R-Tech-controlled feature flag for Service 1


class CompanyOut(BaseModel):
    id: int
    name: str
    slug: str
    primary_colour: str
    monthly_fee_cents: int
    user_monthly_cents: int
    voice_mandate_cents: int
    pdf_mandate_cents: int
    monthly_capture_fee_cents: int
    bill_monthly_fee: bool
    bill_per_user: bool
    bill_voice_mandates: bool
    bill_pdf_mandates: bool
    bill_capture_monthly: bool
    is_active: bool
    has_logo: bool
    user_count: int
    verification_count: int
    created_at: str
    deactivated_at: str | None = None
    # BYOK status (super-admin and company-admin both see this)
    billing_mode: str = "byok"
    saas_tier: str | None = None
    capture_enabled: bool = False
    has_openai_key: bool = False
    has_anthropic_key: bool = False
    keys_set_at: str | None = None
    keys_last_tested_at: str | None = None
    keys_last_test_status: str | None = None
    keys_last_test_detail: str | None = None


def _company_out(db: Session, co: Company) -> CompanyOut:
    user_count = db.query(func.count(User.id)).filter(User.company_id == co.id).scalar() or 0
    verif_count = db.query(func.count(Verification.id)).filter(Verification.company_id == co.id).scalar() or 0
    return CompanyOut(
        id=co.id, name=co.name, slug=co.slug,
        primary_colour=co.primary_colour or "#111827",
        monthly_fee_cents=co.monthly_fee_cents or 0,
        user_monthly_cents=co.user_monthly_cents or 0,
        voice_mandate_cents=co.voice_mandate_cents or 0,
        pdf_mandate_cents=co.pdf_mandate_cents or 0,
        monthly_capture_fee_cents=co.monthly_capture_fee_cents or 0,
        bill_monthly_fee=bool(co.bill_monthly_fee) if co.bill_monthly_fee is not None else True,
        bill_per_user=bool(co.bill_per_user) if co.bill_per_user is not None else False,
        bill_voice_mandates=bool(co.bill_voice_mandates) if co.bill_voice_mandates is not None else True,
        bill_pdf_mandates=bool(co.bill_pdf_mandates) if co.bill_pdf_mandates is not None else True,
        bill_capture_monthly=bool(co.bill_capture_monthly) if co.bill_capture_monthly is not None else False,
        is_active=co.is_active, has_logo=co.logo_data is not None,
        user_count=user_count, verification_count=verif_count,
        created_at=co.created_at.isoformat() + "Z",
        deactivated_at=co.deactivated_at.isoformat() + "Z" if co.deactivated_at else None,
        billing_mode=co.billing_mode or "byok",
        saas_tier=co.saas_tier,
        capture_enabled=bool(co.capture_enabled),
        has_openai_key=bool(co.openai_api_key_encrypted),
        has_anthropic_key=bool(co.anthropic_api_key_encrypted),
        keys_set_at=co.keys_set_at.isoformat() + "Z" if co.keys_set_at else None,
        keys_last_tested_at=co.keys_last_tested_at.isoformat() + "Z" if co.keys_last_tested_at else None,
        keys_last_test_status=co.keys_last_test_status,
        keys_last_test_detail=co.keys_last_test_detail,
    )


@router.post("/companies", response_model=CompanyOut)
def create_company(data: CompanyIn, db: Session = Depends(get_db), user: User = Depends(require_super_admin)):
    if db.query(Company).filter(Company.name == data.name).first():
        raise HTTPException(400, "Company name already exists")
    base_slug = slugify(data.name); slug = base_slug; n = 1
    while db.query(Company).filter(Company.slug == slug).first():
        n += 1; slug = f"{base_slug}-{n}"

    # billing_mode is always BYOK as of v5.1 — Managed mode removed
    bm = "byok"
    co = Company(
        name=data.name, slug=slug,
        primary_colour=data.primary_colour or "#111827",
        monthly_fee_cents=data.monthly_fee_cents or 0,
        user_monthly_cents=data.user_monthly_cents or 0,
        voice_mandate_cents=data.voice_mandate_cents or 0,
        pdf_mandate_cents=data.pdf_mandate_cents or 0,
        monthly_capture_fee_cents=data.monthly_capture_fee_cents or 0,
        bill_monthly_fee=data.bill_monthly_fee if data.bill_monthly_fee is not None else True,
        bill_per_user=data.bill_per_user if data.bill_per_user is not None else False,
        bill_voice_mandates=data.bill_voice_mandates if data.bill_voice_mandates is not None else True,
        bill_pdf_mandates=data.bill_pdf_mandates if data.bill_pdf_mandates is not None else True,
        bill_capture_monthly=data.bill_capture_monthly if data.bill_capture_monthly is not None else False,
        billing_mode=bm,
        saas_tier=data.saas_tier,
        capture_enabled=bool(data.capture_enabled),
    )
    db.add(co); db.commit(); db.refresh(co)
    return _company_out(db, co)


@router.get("/companies", response_model=list[CompanyOut])
def list_companies(db: Session = Depends(get_db), user: User = Depends(require_super_admin)):
    return [_company_out(db, c) for c in db.query(Company).order_by(Company.created_at.desc()).all()]


@router.patch("/companies/{cid}", response_model=CompanyOut)
def update_company(cid: int, data: CompanyIn, db: Session = Depends(get_db), user: User = Depends(require_super_admin)):
    co = db.query(Company).filter(Company.id == cid).first()
    if not co: raise HTTPException(404, "Company not found")
    co.name = data.name
    co.primary_colour = data.primary_colour or co.primary_colour
    co.monthly_fee_cents = data.monthly_fee_cents if data.monthly_fee_cents is not None else co.monthly_fee_cents
    co.user_monthly_cents = data.user_monthly_cents if data.user_monthly_cents is not None else co.user_monthly_cents
    co.voice_mandate_cents = data.voice_mandate_cents if data.voice_mandate_cents is not None else co.voice_mandate_cents
    co.pdf_mandate_cents = data.pdf_mandate_cents if data.pdf_mandate_cents is not None else co.pdf_mandate_cents
    co.monthly_capture_fee_cents = data.monthly_capture_fee_cents if data.monthly_capture_fee_cents is not None else co.monthly_capture_fee_cents
    if data.bill_monthly_fee is not None: co.bill_monthly_fee = data.bill_monthly_fee
    if data.bill_per_user is not None: co.bill_per_user = data.bill_per_user
    if data.bill_voice_mandates is not None: co.bill_voice_mandates = data.bill_voice_mandates
    if data.bill_pdf_mandates is not None: co.bill_pdf_mandates = data.bill_pdf_mandates
    if data.bill_capture_monthly is not None: co.bill_capture_monthly = data.bill_capture_monthly
    if data.saas_tier is not None:
        co.saas_tier = data.saas_tier or None  # empty string → null
    if data.capture_enabled is not None:
        co.capture_enabled = bool(data.capture_enabled)
    db.commit(); db.refresh(co)
    return _company_out(db, co)


@router.post("/companies/{cid}/logo")
async def upload_logo(cid: int, file: UploadFile = File(...), db: Session = Depends(get_db), user: User = Depends(require_admin)):
    if user.role == "company_admin" and user.company_id != cid:
        raise HTTPException(403, "Cannot modify another company")
    co = db.query(Company).filter(Company.id == cid).first()
    if not co: raise HTTPException(404, "Company not found")
    if file.content_type not in ("image/png", "image/jpeg", "image/svg+xml"):
        raise HTTPException(400, "Logo must be PNG, JPEG, or SVG")
    co.logo_data = await file.read()
    co.logo_mime = file.content_type
    db.commit()
    return {"status": "ok"}


@router.patch("/companies/{cid}/deactivate")
def deactivate_company(cid: int, db: Session = Depends(get_db), user: User = Depends(require_super_admin)):
    co = db.query(Company).filter(Company.id == cid).first()
    if not co: raise HTTPException(404, "Company not found")
    co.is_active = False
    co.deactivated_at = datetime.utcnow()
    # Cascade: deactivate all users
    db.query(User).filter(User.company_id == cid).update({"is_active": False})
    # Revoke pending invitations
    db.query(Invitation).filter(
        Invitation.company_id == cid, Invitation.accepted == False
    ).update({"revoked": True})
    db.commit()
    return {"status": "deactivated", "users_affected": db.query(User).filter(User.company_id == cid).count()}


@router.patch("/companies/{cid}/reactivate")
def reactivate_company(cid: int, db: Session = Depends(get_db), user: User = Depends(require_super_admin)):
    co = db.query(Company).filter(Company.id == cid).first()
    if not co: raise HTTPException(404, "Company not found")
    co.is_active = True
    co.deactivated_at = None
    db.query(User).filter(User.company_id == cid).update({"is_active": True})
    db.commit()
    return {"status": "reactivated"}


# ── Users / Invitations ─────────────────────────────────────────
class InviteIn(BaseModel):
    email: str
    role: str = "verifier"
    company_id: int | None = None
    full_name: str | None = None


@router.post("/invite")
def invite_user(data: InviteIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    role = data.role
    if role not in ("super_admin", "company_admin", "verifier"):
        raise HTTPException(400, "Invalid role")
    if user.role == "company_admin":
        if role == "super_admin":
            raise HTTPException(403, "Cannot create super admins")
        if data.company_id and data.company_id != user.company_id:
            raise HTTPException(403, "Cannot invite to another company")
        company_id = user.company_id
    else:
        if role != "super_admin" and not data.company_id:
            raise HTTPException(400, "company_id required for this role")
        company_id = data.company_id

    if company_id and not db.query(Company).filter(Company.id == company_id).first():
        raise HTTPException(404, "Company not found")
    if db.query(User).filter(User.email == data.email).first():
        raise HTTPException(400, "User with this email already exists")

    token = generate_invite_token()
    inv = Invitation(
        email=data.email, company_id=company_id, role=role,
        token=token, invited_by=user.id,
        expires_at=datetime.utcnow() + timedelta(days=7),
    )
    db.add(inv); db.commit(); db.refresh(inv)
    return {
        "invitation_token": token,
        "invite_link": f"/invite/{token}",
        "expires_at": inv.expires_at.isoformat() + "Z",
    }


@router.get("/invitations")
def list_invitations(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """List pending (unaccepted, non-revoked, non-expired) invitations."""
    q = db.query(Invitation).filter(
        Invitation.accepted == False,
        Invitation.revoked == False,
        Invitation.expires_at > datetime.utcnow(),
    )
    if user.role == "company_admin":
        q = q.filter(Invitation.company_id == user.company_id)

    rows = q.order_by(Invitation.created_at.desc()).all()
    return [{
        "id": i.id, "email": i.email, "role": i.role,
        "company_id": i.company_id,
        "company_name": i.company.name if i.company else None,
        "token": i.token,
        "invite_link": f"/invite/{i.token}",
        "expires_at": i.expires_at.isoformat() + "Z",
        "created_at": i.created_at.isoformat() + "Z",
    } for i in rows]


@router.delete("/invitations/{inv_id}")
def revoke_invitation(inv_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    inv = db.query(Invitation).filter(Invitation.id == inv_id).first()
    if not inv: raise HTTPException(404, "Invitation not found")
    if user.role == "company_admin" and inv.company_id != user.company_id:
        raise HTTPException(403, "Cannot revoke invitation in another company")
    inv.revoked = True
    db.commit()
    return {"status": "revoked"}


@router.post("/invitations/{inv_id}/resend")
def resend_invitation(inv_id: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """Generate a new token and extend expiry."""
    inv = db.query(Invitation).filter(Invitation.id == inv_id).first()
    if not inv: raise HTTPException(404, "Invitation not found")
    if user.role == "company_admin" and inv.company_id != user.company_id:
        raise HTTPException(403, "Cannot modify invitation in another company")
    inv.token = generate_invite_token()
    inv.expires_at = datetime.utcnow() + timedelta(days=7)
    inv.revoked = False
    db.commit(); db.refresh(inv)
    return {"invite_link": f"/invite/{inv.token}", "expires_at": inv.expires_at.isoformat() + "Z"}


class UserOut(BaseModel):
    id: int
    email: str
    full_name: str | None
    role: str
    company_id: int | None
    company_name: str | None
    is_active: bool
    last_login: str | None
    created_at: str


@router.get("/users", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    q = db.query(User)
    if user.role == "company_admin":
        q = q.filter(User.company_id == user.company_id)
    rows = q.order_by(User.created_at.desc()).all()
    return [
        UserOut(
            id=u.id, email=u.email, full_name=u.full_name, role=u.role,
            company_id=u.company_id, company_name=u.company.name if u.company else None,
            is_active=u.is_active,
            last_login=u.last_login.isoformat() + "Z" if u.last_login else None,
            created_at=u.created_at.isoformat() + "Z",
        ) for u in rows
    ]


@router.patch("/users/{uid}/deactivate")
def deactivate_user(uid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    target = db.query(User).filter(User.id == uid).first()
    if not target: raise HTTPException(404, "User not found")
    if user.role == "company_admin" and target.company_id != user.company_id:
        raise HTTPException(403, "Cannot modify user in another company")
    if target.id == user.id:
        raise HTTPException(400, "Cannot deactivate yourself")
    target.is_active = False
    db.commit()
    return {"status": "ok"}


@router.patch("/users/{uid}/reactivate")
def reactivate_user(uid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """Reactivate a previously deactivated user.

    Guards:
      - Can't reactivate a user in a deactivated company (would leave them in
        a weird state where they could log in but their company is dead).
        Reactivate the company first via /admin/companies/{cid}/reactivate.
      - Company admin can only reactivate users in their own company.
      - Reactivating a user whose role is super_admin requires the actor to also
        be super_admin (defence in depth — a company_admin shouldn't be able to
        re-enable a super_admin even if such a user happened to share their company_id).
    """
    target = db.query(User).filter(User.id == uid).first()
    if not target:
        raise HTTPException(404, "User not found")
    if user.role == "company_admin" and target.company_id != user.company_id:
        raise HTTPException(403, "Cannot modify user in another company")
    if target.role == "super_admin" and user.role != "super_admin":
        raise HTTPException(403, "Only super-admin can reactivate a super-admin user")
    if target.is_active:
        return {"status": "already_active"}
    # Block reactivation if the company is currently deactivated
    if target.company_id:
        co = db.query(Company).filter(Company.id == target.company_id).first()
        if co and not co.is_active:
            raise HTTPException(
                400,
                f"Cannot reactivate this user — their company '{co.name}' is currently deactivated. "
                f"Reactivate the company first, which will reactivate all its users."
            )
    target.is_active = True
    db.commit()
    return {"status": "ok"}


@router.post("/users/{uid}/reset-password")
def admin_trigger_password_reset(
    uid: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    """Generate a password-reset token for the target user and return the link.

    The link is shown ONCE in the response — the admin should copy it and pass
    it to the user via Slack/Signal/email. Subsequent calls do NOT return the
    same link; instead they generate a new one and invalidate the previous.

    Auth rules:
      - Only super_admin or company_admin
      - Company admin can only reset users in their own company
      - Cannot reset deactivated users (reactivate first)
      - Cannot reset super_admin users unless the actor is also super_admin
      - Cannot reset yourself this way (self-service path comes later)
    """
    target = db.query(User).filter(User.id == uid).first()
    if not target:
        raise HTTPException(404, "User not found")

    if user.role == "company_admin" and target.company_id != user.company_id:
        raise HTTPException(403, "Cannot reset password for a user in another company")
    if target.role == "super_admin" and user.role != "super_admin":
        raise HTTPException(403, "Only super-admin can reset another super-admin's password")
    if target.id == user.id:
        raise HTTPException(
            400,
            "You cannot trigger a password reset for yourself this way. "
            "Use the 'Change password' option in Account → Security to set a new password directly."
        )
    if not target.is_active:
        raise HTTPException(
            400,
            f"Cannot reset password for inactive user '{target.email}'. "
            f"Reactivate the user first, then trigger the reset."
        )

    # Issue token (also invalidates any previous unused tokens)
    from password_reset import issue_token
    raw_token, expires_at = issue_token(db, target_user=target, issuer=user)

    return {
        "status": "ok",
        "user_email": target.email,
        "user_name": target.full_name,
        "reset_path": f"/reset/{raw_token}",
        "expires_at": expires_at.isoformat() + "Z",
        "message": (
            "Reset link generated. Copy the URL and send it to the user via a secure channel "
            "(Slack DM, Signal, in-person). The link is valid for 24 hours and can only be used once. "
            "If you generate another reset for the same user, this link will be invalidated."
        ),
    }


# ── Mandate Requirements ────────────────────────────────────────
class RequirementIn(BaseModel):
    name: str
    fields_json: list
    voice_checklist_json: list | None = None
    written_checklist_json: list | None = None
    is_default: bool = False


class RequirementOut(BaseModel):
    id: int
    company_id: int
    name: str
    is_default: bool
    fields_json: list
    voice_checklist_json: list | None
    written_checklist_json: list | None
    raw_document: str | None
    updated_at: str


def _ensure_company_access(user: User, company_id: int):
    if user.role == "company_admin" and user.company_id != company_id:
        raise HTTPException(403, "Cannot access another company")


@router.post("/companies/{cid}/requirements", response_model=RequirementOut)
def create_requirement(cid: int, data: RequirementIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    _ensure_company_access(user, cid)
    if not db.query(Company).filter(Company.id == cid).first():
        raise HTTPException(404, "Company not found")
    if data.is_default:
        db.query(MandateRequirement).filter(
            MandateRequirement.company_id == cid, MandateRequirement.is_default == True
        ).update({"is_default": False})
    req = MandateRequirement(
        company_id=cid, name=data.name, is_default=data.is_default,
        fields_json=data.fields_json,
        voice_checklist_json=data.voice_checklist_json,
        written_checklist_json=data.written_checklist_json,
    )
    db.add(req); db.commit(); db.refresh(req)
    return _req_out(req)


@router.get("/companies/{cid}/requirements", response_model=list[RequirementOut])
def list_requirements(cid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    _ensure_company_access(user, cid)
    rows = db.query(MandateRequirement).filter(MandateRequirement.company_id == cid).all()
    return [_req_out(r) for r in rows]


@router.patch("/requirements/{rid}", response_model=RequirementOut)
def update_requirement(rid: int, data: RequirementIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    req = db.query(MandateRequirement).filter(MandateRequirement.id == rid).first()
    if not req: raise HTTPException(404, "Requirement not found")
    _ensure_company_access(user, req.company_id)
    if data.is_default:
        db.query(MandateRequirement).filter(
            MandateRequirement.company_id == req.company_id, MandateRequirement.id != rid
        ).update({"is_default": False})
    req.name = data.name
    req.fields_json = data.fields_json
    req.voice_checklist_json = data.voice_checklist_json
    req.written_checklist_json = data.written_checklist_json
    req.is_default = data.is_default
    db.commit(); db.refresh(req)
    return _req_out(req)


@router.delete("/requirements/{rid}")
def delete_requirement(rid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    req = db.query(MandateRequirement).filter(MandateRequirement.id == rid).first()
    if not req: raise HTTPException(404, "Requirement not found")
    _ensure_company_access(user, req.company_id)
    db.delete(req); db.commit()
    return {"status": "ok"}


@router.post("/companies/{cid}/requirements/import")
async def import_requirements(
    cid: int,
    name: str = Form(...),
    file: Optional[UploadFile] = File(None),
    text_content: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    _ensure_company_access(user, cid)

    # Resolve AI keys for this onboarding operation:
    #   - If the target company has BYOK keys set → use those (preferred)
    #   - Otherwise fall back to platform keys (super-admin onboarding before
    #     the customer has finished setting up their own keys)
    from byok import resolve_keys_for_company, resolve_platform_keys
    co = db.query(Company).filter(Company.id == cid).first()
    if not co:
        raise HTTPException(404, "Company not found")
    try:
        keys = resolve_keys_for_company(co)
    except ValueError:
        # Company has no keys yet — fall back to platform keys for onboarding
        if user.role != "super_admin":
            raise HTTPException(
                400,
                "This company has no API keys configured yet. "
                "Add OpenAI and Anthropic keys via Account → API Keys before generating requirements."
            )
        try:
            keys = resolve_platform_keys()
        except RuntimeError as e:
            raise HTTPException(
                503,
                f"Cannot generate requirements: {str(e)} "
                f"Either set platform keys in Railway env vars, or have the customer add their own keys first."
            )
    anthropic_key = keys.get("anthropic")

    raw_text = ""
    if file:
        from pdf_extract import extract_from_pdf
        import tempfile, os
        suffix = os.path.splitext(file.filename)[1].lower()
        if suffix not in (".pdf", ".txt", ".md"):
            raise HTTPException(400, "Upload PDF, TXT, or MD only")
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        tmp.write(await file.read()); tmp.close()
        try:
            if suffix == ".pdf":
                raw_text = extract_from_pdf(tmp.name, api_key=anthropic_key)
            else:
                with open(tmp.name, "r", errors="ignore") as f:
                    raw_text = f.read()
        finally:
            os.unlink(tmp.name)
    elif text_content:
        raw_text = text_content
    else:
        raise HTTPException(400, "Provide either a file or text_content")

    parsed = generate_requirements_from_doc(raw_text, api_key=anthropic_key)
    req = MandateRequirement(
        company_id=cid, name=name, is_default=False,
        fields_json=parsed.get("fields", []),
        voice_checklist_json=parsed.get("voice_checklist", []),
        written_checklist_json=parsed.get("written_checklist", []),
        raw_document=raw_text[:50000],
    )
    db.add(req); db.commit(); db.refresh(req)
    return _req_out(req)


def _req_out(r: MandateRequirement) -> RequirementOut:
    return RequirementOut(
        id=r.id, company_id=r.company_id, name=r.name, is_default=r.is_default,
        fields_json=r.fields_json or [],
        voice_checklist_json=r.voice_checklist_json,
        written_checklist_json=r.written_checklist_json,
        raw_document=r.raw_document,
        updated_at=r.updated_at.isoformat() + "Z",
    )


# ── Billing ─────────────────────────────────────────────────────
@router.get("/billing")
def billing_overview(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """Per-company invoice breakdown."""
    q_co = db.query(Company)
    if user.role == "company_admin":
        q_co = q_co.filter(Company.id == user.company_id)

    month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    out = []
    for co in q_co.all():
        user_count = db.query(func.count(User.id)).filter(
            User.company_id == co.id, User.is_active == True
        ).scalar() or 0
        voice_count = db.query(func.count(Verification.id)).filter(
            Verification.company_id == co.id,
            Verification.source == "voice",
            Verification.created_at >= month_start,
        ).scalar() or 0
        pdf_count = db.query(func.count(Verification.id)).filter(
            Verification.company_id == co.id,
            Verification.source == "pdf",
            Verification.created_at >= month_start,
        ).scalar() or 0

        monthly_fee_total = co.monthly_fee_cents if co.bill_monthly_fee else 0
        user_fee_total = (co.user_monthly_cents * user_count) if co.bill_per_user else 0
        voice_total = (co.voice_mandate_cents * voice_count) if co.bill_voice_mandates else 0
        pdf_total = (co.pdf_mandate_cents * pdf_count) if co.bill_pdf_mandates else 0
        total = monthly_fee_total + user_fee_total + voice_total + pdf_total

        out.append({
            "company_id": co.id,
            "company_name": co.name,
            "active_users": user_count,
            "voice_mandates": voice_count,
            "pdf_mandates": pdf_count,
            "rates": {
                "monthly_fee_cents": co.monthly_fee_cents,
                "user_monthly_cents": co.user_monthly_cents,
                "voice_mandate_cents": co.voice_mandate_cents,
                "pdf_mandate_cents": co.pdf_mandate_cents,
            },
            "billing_enabled": {
                "monthly_fee": co.bill_monthly_fee,
                "per_user": co.bill_per_user,
                "voice_mandates": co.bill_voice_mandates,
                "pdf_mandates": co.bill_pdf_mandates,
            },
            "totals_cents": {
                "monthly_fee": monthly_fee_total,
                "user_fees": user_fee_total,
                "voice_mandates": voice_total,
                "pdf_mandates": pdf_total,
                "total": total,
            },
        })
    return out


# ── Dashboard ──────────────────────────────────────────────────
@router.get("/dashboard")
def dashboard(
    company_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Dashboard data — scoped by role. Wrapped in try/except per section so any failure returns sensible defaults rather than 500."""
    import logging
    log = logging.getLogger("dashboard")

    now = datetime.utcnow()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today - timedelta(days=7)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    def _scope(q):
        if user.role == "verifier":
            return q.filter(Verification.user_id == user.id)
        if user.role == "company_admin" and user.company_id:
            return q.filter(Verification.company_id == user.company_id)
        if user.role == "super_admin" and company_id:
            return q.filter(Verification.company_id == company_id)
        return q

    # Stats
    stats = {"today": 0, "week": 0, "month": 0, "total": 0}
    try:
        base = _scope(db.query(Verification))
        stats["total"] = base.count()
        stats["today"] = base.filter(Verification.created_at >= today).count()
        stats["week"] = base.filter(Verification.created_at >= week_start).count()
        stats["month"] = base.filter(Verification.created_at >= month_start).count()
    except Exception as e:
        log.exception("dashboard stats failed: %s", e)

    # Verdict breakdown
    verdicts = {}
    try:
        vq = _scope(db.query(Verification.verdict, func.count(Verification.id)))
        verdicts = {v: c for v, c in vq.group_by(Verification.verdict).all() if v}
    except Exception as e:
        log.exception("dashboard verdicts failed: %s", e)

    # Daily volume — last 30 days
    daily = []
    try:
        thirty_days_ago = today - timedelta(days=29)
        for i in range(30):
            d = thirty_days_ago + timedelta(days=i)
            d_end = d + timedelta(days=1)
            day_q = _scope(db.query(Verification)).filter(
                Verification.created_at >= d, Verification.created_at < d_end
            )
            v_voice = day_q.filter(Verification.source == "voice").count()
            v_pdf = day_q.filter(Verification.source == "pdf").count()
            daily.append({"date": d.strftime("%Y-%m-%d"), "voice": v_voice, "pdf": v_pdf})
    except Exception as e:
        log.exception("dashboard daily failed: %s", e)
        daily = [{"date": (today - timedelta(days=29-i)).strftime("%Y-%m-%d"), "voice": 0, "pdf": 0} for i in range(30)]

    # Top users
    top_users = []
    try:
        if user.role != "verifier":
            rows_q = db.query(User.email, func.count(Verification.id).label("cnt")).join(
                Verification, Verification.user_id == User.id
            )
            if user.role == "company_admin" and user.company_id:
                rows_q = rows_q.filter(Verification.company_id == user.company_id)
            elif user.role == "super_admin" and company_id:
                rows_q = rows_q.filter(Verification.company_id == company_id)
            rows_q = rows_q.group_by(User.email).order_by(func.count(Verification.id).desc()).limit(5)
            top_users = [{"email": e, "count": c} for e, c in rows_q.all()]
    except Exception as e:
        log.exception("dashboard top users failed: %s", e)

    # Recent activity
    recent = []
    try:
        recent_q = _scope(db.query(Verification)).order_by(Verification.created_at.desc()).limit(10).all()
        for v in recent_q:
            try:
                recent.append({
                    "id": v.id, "filename": v.filename or "unknown", "source": v.source or "?",
                    "verdict": v.verdict or "ERROR", "compliance_score": v.compliance_score or 0,
                    "user_email": v.user.email if v.user else None,
                    "company_name": v.company.name if (v.company and user.role == "super_admin") else None,
                    "created_at": v.created_at.isoformat() + "Z" if v.created_at else None,
                })
            except Exception as ee:
                log.exception("dashboard recent row failed for id=%s: %s", v.id, ee)
    except Exception as e:
        log.exception("dashboard recent failed: %s", e)

    return {
        "stats": stats,
        "verdicts": verdicts,
        "daily_volume": daily,
        "top_users": top_users,
        "recent_activity": recent,
    }


# ── Platform Settings (super admin only) ───────────────────────
class PlatformSettingsIn(BaseModel):
    system_name: str | None = None
    primary_colour: str | None = None
    default_from_email: str | None = None
    email_signature: str | None = None
    privacy_notice: str | None = None
    cost_voice_cents: int | None = None
    cost_ocr_cents: int | None = None
    cost_extraction_cents: int | None = None
    cost_railway_monthly_cents: int | None = None
    max_mandates_per_file: int | None = None


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), user: User = Depends(require_super_admin)):
    s = db.query(PlatformSettings).filter(PlatformSettings.id == 1).first()
    if not s:
        s = PlatformSettings(id=1); db.add(s); db.commit(); db.refresh(s)
    return {
        "system_name": s.system_name, "primary_colour": s.primary_colour,
        "default_from_email": s.default_from_email, "email_signature": s.email_signature,
        "privacy_notice": s.privacy_notice,
        "cost_voice_cents": s.cost_voice_cents, "cost_ocr_cents": s.cost_ocr_cents,
        "cost_extraction_cents": s.cost_extraction_cents,
        "cost_railway_monthly_cents": s.cost_railway_monthly_cents,
        "max_mandates_per_file": s.max_mandates_per_file or 10,
        "has_logo": s.logo_data is not None,
        "updated_at": s.updated_at.isoformat() + "Z" if s.updated_at else None,
    }


@router.patch("/settings")
def update_settings(data: PlatformSettingsIn, db: Session = Depends(get_db), user: User = Depends(require_super_admin)):
    s = db.query(PlatformSettings).filter(PlatformSettings.id == 1).first()
    if not s:
        s = PlatformSettings(id=1); db.add(s)
    for field, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(s, field, value)
    db.commit(); db.refresh(s)
    return {"status": "ok"}


@router.post("/settings/logo")
async def upload_settings_logo(file: UploadFile = File(...), db: Session = Depends(get_db), user: User = Depends(require_super_admin)):
    if file.content_type not in ("image/png", "image/jpeg", "image/svg+xml"):
        raise HTTPException(400, "Logo must be PNG, JPEG, or SVG")
    s = db.query(PlatformSettings).filter(PlatformSettings.id == 1).first()
    if not s:
        s = PlatformSettings(id=1); db.add(s)
    s.logo_data = await file.read()
    s.logo_mime = file.content_type
    db.commit()
    return {"status": "ok"}


@router.delete("/settings/logo")
def remove_settings_logo(db: Session = Depends(get_db), user: User = Depends(require_super_admin)):
    s = db.query(PlatformSettings).filter(PlatformSettings.id == 1).first()
    if s:
        s.logo_data = None; s.logo_mime = None; db.commit()
    return {"status": "ok"}


# ============================================================================
# BYOK (Bring Your Own Keys) — Mode B SaaS customers manage their AI keys here.
# ============================================================================
from byok import (
    encrypt_key, decrypt_key, mask_key,
    test_company_keys, basic_format_check
)


class KeysIn(BaseModel):
    """Input for setting BYOK keys. Supplying empty string clears that provider's key.
    Supplying None leaves it unchanged."""
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None


class KeysStatusOut(BaseModel):
    has_openai_key: bool
    has_anthropic_key: bool
    openai_key_masked: str | None = None
    anthropic_key_masked: str | None = None
    keys_set_at: str | None = None
    keys_last_tested_at: str | None = None
    keys_last_test_status: str | None = None
    keys_last_test_detail: str | None = None


def _require_byok_admin(user: User, co: Company):
    """Either super-admin or company-admin of the same company can manage keys."""
    if user.role not in ("super_admin", "company_admin"):
        raise HTTPException(403, "Not authorised")
    if user.role == "company_admin" and user.company_id != co.id:
        raise HTTPException(403, "Cannot modify another company's keys")


@router.get("/companies/{cid}/keys", response_model=KeysStatusOut)
def get_company_keys_status(cid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """Return masked status of stored keys. Never returns plaintext keys."""
    co = db.query(Company).filter(Company.id == cid).first()
    if not co:
        raise HTTPException(404, "Company not found")
    if user.role == "company_admin" and user.company_id != cid:
        raise HTTPException(403, "Cannot view another company's keys")
    # Mask the keys for display
    openai_masked = None
    if co.openai_api_key_encrypted:
        try:
            openai_masked = mask_key(decrypt_key(co.openai_api_key_encrypted))
        except Exception:
            openai_masked = "(decryption failed)"
    anthropic_masked = None
    if co.anthropic_api_key_encrypted:
        try:
            anthropic_masked = mask_key(decrypt_key(co.anthropic_api_key_encrypted))
        except Exception:
            anthropic_masked = "(decryption failed)"
    return KeysStatusOut(
        has_openai_key=bool(co.openai_api_key_encrypted),
        has_anthropic_key=bool(co.anthropic_api_key_encrypted),
        openai_key_masked=openai_masked,
        anthropic_key_masked=anthropic_masked,
        keys_set_at=co.keys_set_at.isoformat() + "Z" if co.keys_set_at else None,
        keys_last_tested_at=co.keys_last_tested_at.isoformat() + "Z" if co.keys_last_tested_at else None,
        keys_last_test_status=co.keys_last_test_status,
        keys_last_test_detail=co.keys_last_test_detail,
    )


@router.patch("/companies/{cid}/keys")
def set_company_keys(cid: int, data: KeysIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """Set or rotate one or both BYOK keys.

    Behaviour:
      - Field omitted (None) → leave existing key unchanged
      - Field set to "" → clear that key
      - Field set to non-empty string → encrypt and store

    Format-checks are best-effort; the test-keys endpoint actually validates them."""
    co = db.query(Company).filter(Company.id == cid).first()
    if not co:
        raise HTTPException(404, "Company not found")
    _require_byok_admin(user, co)

    changed = False
    if data.openai_api_key is not None:
        if data.openai_api_key == "":
            co.openai_api_key_encrypted = None
            changed = True
        else:
            err = basic_format_check("openai", data.openai_api_key)
            if err:
                raise HTTPException(400, f"OpenAI key: {err}")
            co.openai_api_key_encrypted = encrypt_key(data.openai_api_key)
            changed = True

    if data.anthropic_api_key is not None:
        if data.anthropic_api_key == "":
            co.anthropic_api_key_encrypted = None
            changed = True
        else:
            err = basic_format_check("anthropic", data.anthropic_api_key)
            if err:
                raise HTTPException(400, f"Anthropic key: {err}")
            co.anthropic_api_key_encrypted = encrypt_key(data.anthropic_api_key)
            changed = True

    if changed:
        co.keys_set_at = datetime.utcnow()
        # Clear last-test status because the keys changed
        co.keys_last_tested_at = None
        co.keys_last_test_status = None
        co.keys_last_test_detail = None
        db.commit()

    return {"status": "ok", "changed": changed}


@router.post("/companies/{cid}/keys/test")
def test_company_keys_endpoint(cid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """Make test calls to OpenAI and Anthropic with the stored keys to verify they work.
    Updates keys_last_tested_at/status/detail on the company record."""
    co = db.query(Company).filter(Company.id == cid).first()
    if not co:
        raise HTTPException(404, "Company not found")
    _require_byok_admin(user, co)

    if not co.openai_api_key_encrypted or not co.anthropic_api_key_encrypted:
        raise HTTPException(400, "Both OpenAI and Anthropic keys must be set before testing")

    openai_key = decrypt_key(co.openai_api_key_encrypted)
    anthropic_key = decrypt_key(co.anthropic_api_key_encrypted)
    result = test_company_keys(openai_key, anthropic_key)

    co.keys_last_tested_at = datetime.utcnow()
    co.keys_last_test_status = result["overall_status"]
    co.keys_last_test_detail = result["detail"][:1000]
    db.commit()
    return result


@router.delete("/companies/{cid}/keys")
def clear_company_keys(cid: int, provider: str = "all",
                        db: Session = Depends(get_db), user: User = Depends(require_admin)):
    """Clear stored keys. provider can be 'all', 'openai', or 'anthropic'."""
    co = db.query(Company).filter(Company.id == cid).first()
    if not co:
        raise HTTPException(404, "Company not found")
    _require_byok_admin(user, co)

    if provider not in ("all", "openai", "anthropic"):
        raise HTTPException(400, "provider must be 'all', 'openai', or 'anthropic'")
    if provider in ("all", "openai"):
        co.openai_api_key_encrypted = None
    if provider in ("all", "anthropic"):
        co.anthropic_api_key_encrypted = None
    co.keys_last_tested_at = None
    co.keys_last_test_status = None
    co.keys_last_test_detail = None
    if provider == "all":
        co.keys_set_at = None
    db.commit()
    return {"status": "ok"}
