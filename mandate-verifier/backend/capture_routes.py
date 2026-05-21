"""Capture flow management routes (Service 1 admin).

Admins create/edit/delete CaptureFlow records. Each flow gets a unique slug
that becomes part of the public capture URL: capture.rtech.co.za/m/{slug}

Phase 1 scope: CRUD + flow listing. Public capture endpoints come in Phase 2.
"""
import secrets
from typing import Optional
from datetime import datetime
from pydantic import BaseModel, Field, HttpUrl, field_validator
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database import get_db, CaptureFlow, CaptureEvent, Company, User, MandateRequirement
from security import get_current_user

router = APIRouter(prefix="/capture", tags=["capture"])


def resolve_keys_for_flow(db: Session, flow: CaptureFlow) -> dict[str, str]:
    """Return the OpenAI + Anthropic keys to use for AI calls in a public capture flow.

    BYOK-only as of v5.1. Every capture flow belongs to a Company, and that
    Company must have its own API keys configured. If keys aren't set, the
    capture flow itself can still load (so the consent stack renders) but any
    AI-dependent step must fail closed with a clear error.

    Use this helper from any future capture-side endpoint that calls Claude or
    Whisper — for example Service 1 Phase 2's mandate field extraction from
    captured voice or document data.

    Raises HTTPException 503 when keys aren't set, with a message safe to show
    to the data subject ("the merchant configured this incorrectly") rather
    than something that leaks implementation details.
    """
    from byok import resolve_keys_for_company
    co = db.query(Company).filter(Company.id == flow.company_id).first()
    if not co:
        raise HTTPException(503, "This capture flow is not currently available. Please contact the merchant.")
    if not co.is_active:
        raise HTTPException(503, "This capture flow is not currently available. Please contact the merchant.")
    try:
        return resolve_keys_for_company(co)
    except ValueError:
        # Customer-friendly message — don't reveal that "keys aren't set"
        raise HTTPException(
            503,
            "This capture flow is not currently available. The merchant has not completed setup. Please contact them directly."
        )


# ── Pydantic schemas ────────────────────────────────────────────

class FieldSpec(BaseModel):
    """A single field captured on the form."""
    key: str = Field(..., max_length=64)
    label: str = Field(..., max_length=200)
    type: str = "text"  # text | number | date | select | id_number | account_number | bank_branch | amount
    required: bool = True
    options: Optional[list[str]] = None  # for type=select
    placeholder: Optional[str] = None
    helper_text: Optional[str] = None


class CaptureFlowIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    fields_json: list[FieldSpec] = Field(default_factory=list)
    requirement_id: Optional[int] = None
    webhook_url: str
    webhook_active: bool = True
    enable_signature: bool = True
    enable_otp: bool = False
    enable_voice_consent: bool = False
    enable_avs: bool = False
    enable_id_verification: bool = False
    enable_cipc: bool = False
    brand_logo_url: Optional[str] = None
    brand_primary_colour: Optional[str] = Field(None, max_length=7)
    brand_terms_text: Optional[str] = Field(None, max_length=5000)
    privacy_disclosure_text: Optional[str] = Field(None, max_length=10000)
    mandate_authorisation_text: Optional[str] = Field(None, max_length=10000)
    biometric_consent_already_obtained: bool = False
    is_active: bool = True

    @field_validator("webhook_url")
    @classmethod
    def must_be_https(cls, v):
        if not v.startswith(("https://", "http://localhost", "http://127.0.0.1")):
            raise ValueError("webhook_url must be https (localhost permitted for dev)")
        return v


class CaptureFlowOut(BaseModel):
    id: int
    company_id: int
    name: str
    slug: str
    is_active: bool
    fields_json: list
    requirement_id: Optional[int]
    webhook_url: str
    webhook_active: bool
    has_webhook_secret: bool
    enable_signature: bool
    enable_otp: bool
    enable_voice_consent: bool
    enable_avs: bool
    enable_id_verification: bool
    enable_cipc: bool
    brand_logo_url: Optional[str]
    brand_primary_colour: Optional[str]
    brand_terms_text: Optional[str]
    capture_url: str
    embed_snippet: str
    created_at: datetime
    updated_at: datetime
    total_captures: int
    successful_captures: int


def _flow_to_dict(flow: CaptureFlow, db: Session, base_url: str = "https://capture.rtech.co.za") -> dict:
    """Serialise a CaptureFlow to API response shape."""
    total = db.query(CaptureEvent).filter(CaptureEvent.flow_id == flow.id).count()
    successful = (
        db.query(CaptureEvent)
        .filter(CaptureEvent.flow_id == flow.id, CaptureEvent.signed_at.isnot(None))
        .count()
    )
    capture_url = f"{base_url}/m/{flow.slug}"
    embed_snippet = (
        f'<script src="{base_url}/embed.js" '
        f'data-flow="{flow.slug}" async></script>'
    )
    return {
        "id": flow.id,
        "company_id": flow.company_id,
        "name": flow.name,
        "slug": flow.slug,
        "is_active": flow.is_active,
        "fields_json": flow.fields_json or [],
        "requirement_id": flow.requirement_id,
        "webhook_url": flow.webhook_url,
        "webhook_active": flow.webhook_active,
        "has_webhook_secret": flow.webhook_secret is not None,
        "enable_signature": flow.enable_signature,
        "enable_otp": flow.enable_otp,
        "enable_voice_consent": flow.enable_voice_consent,
        "enable_avs": flow.enable_avs,
        "enable_id_verification": flow.enable_id_verification,
        "enable_cipc": flow.enable_cipc,
        "brand_logo_url": flow.brand_logo_url,
        "brand_primary_colour": flow.brand_primary_colour,
        "brand_terms_text": flow.brand_terms_text,
        "privacy_disclosure_text": flow.privacy_disclosure_text,
        "mandate_authorisation_text": flow.mandate_authorisation_text,
        "biometric_consent_already_obtained": flow.biometric_consent_already_obtained,
        "capture_url": capture_url,
        "embed_snippet": embed_snippet,
        "created_at": flow.created_at,
        "updated_at": flow.updated_at,
        "total_captures": total,
        "successful_captures": successful,
    }


def _generate_slug(name: str, db: Session) -> str:
    """Make a unique URL-friendly slug from the flow name."""
    import re
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "flow"
    candidate = base
    suffix = 0
    while db.query(CaptureFlow).filter(CaptureFlow.slug == candidate).first() is not None:
        suffix += 1
        candidate = f"{base}-{suffix}"
    return candidate


def _check_admin_for_company(user: User, company_id: int):
    """Verify the user can manage flows for this company."""
    if user.role == "super_admin":
        return
    if user.role == "company_admin" and user.company_id == company_id:
        return
    raise HTTPException(403, "Not authorised to manage capture flows for this company")


def _require_capture_enabled(db: Session, user: User, company_id: Optional[int] = None) -> Company:
    """Verify the company has capture features enabled by R-Tech.

    Super-admins bypass the gate entirely (so R-Tech can always inspect/manage
    flows for any company, even those without capture enabled — useful for
    onboarding setup before the toggle is flipped).

    Returns the resolved Company object so callers can use it without re-querying.
    """
    target_company_id = company_id or user.company_id
    if not target_company_id:
        raise HTTPException(400, {
            "error": "no_company",
            "provider": None,
            "message": "Cannot determine target company for capture flow.",
            "action": "Ensure your account is linked to a company.",
            "action_url": None,
        })

    co = db.query(Company).filter(Company.id == target_company_id).first()
    if not co:
        raise HTTPException(404, "Company not found")

    if user.role == "super_admin":
        return co  # super-admin bypasses gate

    if not co.capture_enabled:
        raise HTTPException(403, {
            "error": "feature_not_enabled",
            "provider": None,
            "message": "Capture flows are not enabled for your company.",
            "action": "Contact R-Tech support to enable Service 1 (capture flows) for your account.",
            "action_url": None,
        })

    return co


def _resolve_target_company(user: User, requested_company_id: Optional[int]) -> int:
    """Pick the company id to use — super_admin can specify, company_admin uses theirs."""
    if user.role == "super_admin":
        if not requested_company_id:
            raise HTTPException(400, "company_id required when creating as super admin")
        return requested_company_id
    if user.role == "company_admin":
        if not user.company_id:
            raise HTTPException(400, "Company admin must belong to a company")
        return user.company_id
    raise HTTPException(403, "Only company admins or super admins can manage capture flows")


# ── Routes ──────────────────────────────────────────────────────

@router.get("/flows")
def list_flows(
    company_id: Optional[int] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List capture flows visible to the user."""
    # Gate on feature flag (super-admin bypasses)
    if user.role == "company_admin":
        _require_capture_enabled(db, user, company_id=user.company_id)
    elif user.role == "super_admin":
        if company_id:
            _require_capture_enabled(db, user, company_id=company_id)
    else:
        raise HTTPException(403, "Not authorised")

    q = db.query(CaptureFlow).order_by(CaptureFlow.created_at.desc())
    if user.role == "super_admin":
        if company_id:
            q = q.filter(CaptureFlow.company_id == company_id)
    elif user.role == "company_admin":
        q = q.filter(CaptureFlow.company_id == user.company_id)
    else:
        raise HTTPException(403, "Not authorised")
    return [_flow_to_dict(f, db) for f in q.all()]


@router.post("/flows")
def create_flow(
    payload: CaptureFlowIn,
    company_id: Optional[int] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    target_company_id = _resolve_target_company(user, company_id)
    co = db.query(Company).filter(Company.id == target_company_id).first()
    if not co:
        raise HTTPException(404, "Company not found")
    if not co.is_active:
        raise HTTPException(400, "Cannot create flows for an inactive company")
    # Feature-flag gate (super-admin bypasses)
    _require_capture_enabled(db, user, company_id=target_company_id)

    if payload.requirement_id is not None:
        req = db.query(MandateRequirement).filter(
            MandateRequirement.id == payload.requirement_id,
            MandateRequirement.company_id == target_company_id,
        ).first()
        if not req:
            raise HTTPException(400, "requirement_id not found for this company")

    slug = _generate_slug(payload.name, db)
    secret = secrets.token_urlsafe(32)

    flow = CaptureFlow(
        company_id=target_company_id,
        name=payload.name,
        slug=slug,
        is_active=payload.is_active,
        fields_json=[f.model_dump() for f in payload.fields_json],
        requirement_id=payload.requirement_id,
        webhook_url=payload.webhook_url,
        webhook_secret=secret,
        webhook_active=payload.webhook_active,
        enable_signature=payload.enable_signature,
        enable_otp=payload.enable_otp,
        enable_voice_consent=payload.enable_voice_consent,
        enable_avs=payload.enable_avs,
        enable_id_verification=payload.enable_id_verification,
        enable_cipc=payload.enable_cipc,
        brand_logo_url=payload.brand_logo_url,
        brand_primary_colour=payload.brand_primary_colour,
        brand_terms_text=payload.brand_terms_text,
        privacy_disclosure_text=payload.privacy_disclosure_text,
        mandate_authorisation_text=payload.mandate_authorisation_text,
        biometric_consent_already_obtained=payload.biometric_consent_already_obtained,
        created_by=user.id,
    )
    db.add(flow)
    db.commit()
    db.refresh(flow)

    out = _flow_to_dict(flow, db)
    # Return webhook secret ONCE on creation — never again retrievable
    out["webhook_secret_once"] = secret
    return out


@router.get("/flows/{flow_id}")
def get_flow(
    flow_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    flow = db.query(CaptureFlow).filter(CaptureFlow.id == flow_id).first()
    if not flow:
        raise HTTPException(404, "Flow not found")
    _check_admin_for_company(user, flow.company_id)
    _require_capture_enabled(db, user, company_id=flow.company_id)
    return _flow_to_dict(flow, db)


@router.patch("/flows/{flow_id}")
def update_flow(
    flow_id: int,
    payload: CaptureFlowIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    flow = db.query(CaptureFlow).filter(CaptureFlow.id == flow_id).first()
    if not flow:
        raise HTTPException(404, "Flow not found")
    _check_admin_for_company(user, flow.company_id)
    _require_capture_enabled(db, user, company_id=flow.company_id)

    flow.name = payload.name
    flow.fields_json = [f.model_dump() for f in payload.fields_json]
    flow.requirement_id = payload.requirement_id
    flow.webhook_url = payload.webhook_url
    flow.webhook_active = payload.webhook_active
    flow.enable_signature = payload.enable_signature
    flow.enable_otp = payload.enable_otp
    flow.enable_voice_consent = payload.enable_voice_consent
    flow.enable_avs = payload.enable_avs
    flow.enable_id_verification = payload.enable_id_verification
    flow.enable_cipc = payload.enable_cipc
    flow.brand_logo_url = payload.brand_logo_url
    flow.brand_primary_colour = payload.brand_primary_colour
    flow.brand_terms_text = payload.brand_terms_text
    flow.privacy_disclosure_text = payload.privacy_disclosure_text
    flow.mandate_authorisation_text = payload.mandate_authorisation_text
    flow.biometric_consent_already_obtained = payload.biometric_consent_already_obtained
    flow.is_active = payload.is_active
    db.commit()
    db.refresh(flow)
    return _flow_to_dict(flow, db)


@router.post("/flows/{flow_id}/rotate-secret")
def rotate_webhook_secret(
    flow_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Generate a new webhook signing secret. Returned once, never retrievable again."""
    flow = db.query(CaptureFlow).filter(CaptureFlow.id == flow_id).first()
    if not flow:
        raise HTTPException(404, "Flow not found")
    _check_admin_for_company(user, flow.company_id)
    _require_capture_enabled(db, user, company_id=flow.company_id)
    new_secret = secrets.token_urlsafe(32)
    flow.webhook_secret = new_secret
    db.commit()
    return {"webhook_secret": new_secret, "message": "Save this secret now — it will not be shown again"}


@router.delete("/flows/{flow_id}")
def delete_flow(
    flow_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    flow = db.query(CaptureFlow).filter(CaptureFlow.id == flow_id).first()
    if not flow:
        raise HTTPException(404, "Flow not found")
    _check_admin_for_company(user, flow.company_id)
    _require_capture_enabled(db, user, company_id=flow.company_id)

    # Delete capture events first (no FK cascade in current model)
    db.query(CaptureEvent).filter(CaptureEvent.flow_id == flow_id).delete()
    db.delete(flow)
    db.commit()
    return {"deleted": True}


@router.get("/providers")
def list_providers(user: User = Depends(get_current_user)):
    """Return available providers per check type — used by the admin UI."""
    if user.role not in ("super_admin", "company_admin"):
        raise HTTPException(403, "Not authorised")
    return {
        "avs": [
            {"id": "mock", "name": "Mock (development)", "available": True},
            {"id": "hyphen", "name": "Hyphen Technology", "available": False, "note": "Pending commercial agreement"},
            {"id": "datanamix", "name": "Datanamix", "available": False, "note": "Pending commercial agreement"},
            {"id": "bankserv", "name": "BankservAfrica direct", "available": False, "note": "Pending non-bank participation rules"},
        ],
        "id_verification": [
            {"id": "mock", "name": "Mock (development)", "available": True},
            {"id": "datanamix", "name": "Datanamix", "available": False, "note": "Pending commercial agreement"},
        ],
        "cipc": [
            {"id": "mock", "name": "Mock (development)", "available": True},
            {"id": "cipc_direct", "name": "CIPC direct", "available": False, "note": "Pending registration"},
        ],
    }


@router.get("/consent-templates")
def consent_templates(user: User = Depends(get_current_user)):
    """Return suggested default consent texts for a flow.

    Customers (Responsible Parties) can use these as starting points and customise them.
    They MUST customise the [MERCHANT NAME], [RETENTION PERIOD] and contact placeholders
    before going live. Lawyer review recommended.
    """
    if user.role not in ("super_admin", "company_admin"):
        raise HTTPException(403, "Not authorised")
    return {
        "privacy_disclosure": (
            "[MERCHANT NAME] (the responsible party) collects this information to set up "
            "and operate the debit-order mandate you are about to authorise.\n\n"
            "What we collect: your name, ID number, contact details, and bank account "
            "details, together with the technical metadata of this capture session "
            "(timestamp, IP address, device). For voice or signature capture, we also "
            "process biometric data — see the next step.\n\n"
            "Why: to set up your debit order, comply with PASA mandate requirements, and "
            "evidence the authorisation in case of dispute.\n\n"
            "Who else sees it: R-Tech (Pty) Ltd, acting as our operator, captures and "
            "validates the data on our behalf. The data is then transmitted to us via "
            "secure webhook. R-Tech does not retain the personal data after capture; "
            "only an audit hash is kept.\n\n"
            "Cross-border: AI processing is performed by service providers in the United "
            "States under contractual safeguards equivalent to South African standards.\n\n"
            "How long we keep it: [RETENTION PERIOD — e.g. for the duration of the debit "
            "order plus 5 years for regulatory and tax purposes].\n\n"
            "Your rights: under POPIA you have the right to access, correct, delete, or "
            "object to the processing of your personal information. Contact us at "
            "[MERCHANT EMAIL] to exercise these rights or to lodge a complaint."
        ),
        "mandate_authorisation": (
            "I, the account holder named above, authorise [MERCHANT NAME] to draw the "
            "amount stated above from my bank account on the dates indicated, on the "
            "frequency selected, until I cancel this authorisation in writing.\n\n"
            "I understand and accept that:\n\n"
            "• This authorisation is not transferable.\n\n"
            "• I may cancel this authorisation by giving [MERCHANT NAME] written notice, "
            "but I remain liable for any amounts owed under any contract that prompted "
            "this authorisation.\n\n"
            "• If the date of payment falls on a non-business day, the payment may be "
            "drawn on the next business day.\n\n"
            "• I have the right to dispute any payment made under this authorisation by "
            "contacting my bank within the dispute window prescribed by the Payments "
            "Association of South Africa.\n\n"
            "• Bank-account details that I have provided are correct and that the "
            "account is open and accepts debit orders.\n\n"
            "By signing below, I confirm that I have read and accept this authorisation."
        ),
        "biometric_notice_brief": (
            "By signing/recording your voice, you are providing biometric data, which "
            "POPIA classifies as special personal information. [MERCHANT NAME] confirms "
            "that they have your consent to process this. R-Tech will capture and "
            "transmit it to [MERCHANT NAME] securely; we do not retain it."
        ),
    }
