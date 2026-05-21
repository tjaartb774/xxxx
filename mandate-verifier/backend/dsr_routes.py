"""Data Subject Rights endpoints — POPIA sections 23, 24 and Chapter 3 Part B.

Two surface areas:

1. **Public** (no auth) — anyone can submit a DSR request via /dsr/submit. We email the
   Information Officer, log the request, and respond within 30 days.

2. **Admin** — Information Officer / super admin views, processes, fulfils, or forwards
   DSR requests via /dsr/admin/*.

Important context: R-Tech is mostly an OPERATOR, not a Responsible Party, for the personal
data of bank/PSP/lender end-customers. When a Data Subject submits a request relating to
processing where R-Tech is the Operator, we must FORWARD the request to the customer
(Responsible Party) who controls the data, not action it ourselves.

For requests relating to data where R-Tech IS the Responsible Party (our own customers,
employees, prospects, website visitors), we action it directly.
"""
import secrets as _secrets
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, EmailStr
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from database import get_db, DataSubjectRequest, User, Verification, CaptureEvent, Company
from security import get_current_user

router = APIRouter(prefix="/dsr", tags=["data-subject-rights"])


# ── Public submission ───────────────────────────────────────────

class DSRSubmitIn(BaseModel):
    request_type: str = Field(..., pattern="^(access|correction|deletion|objection)$")
    requester_email: EmailStr
    requester_name: Optional[str] = Field(None, max_length=200)
    requester_id_last4: Optional[str] = Field(None, min_length=4, max_length=4)
    company_name: Optional[str] = Field(None, max_length=200)  # if known — helps routing
    description: str = Field(..., min_length=10, max_length=5000)


class DSRSubmitOut(BaseModel):
    request_token: str
    received_at: str
    next_steps: str


@router.post("/submit", response_model=DSRSubmitOut)
def public_submit(
    payload: DSRSubmitIn,
    request: Request,
    db: Session = Depends(get_db),
):
    """Public endpoint — any data subject can submit a request.

    We do NOT verify identity at this stage. Verification happens during fulfilment by the
    Information Officer (typically: requesting government-issued ID copy via reply email).
    """
    company_id = None
    if payload.company_name:
        co = db.query(Company).filter(Company.name == payload.company_name).first()
        if co:
            company_id = co.id

    token = _secrets.token_urlsafe(16)
    req = DataSubjectRequest(
        request_token=token,
        request_type=payload.request_type,
        requester_email=payload.requester_email.lower(),
        requester_name=payload.requester_name,
        requester_id_last4=payload.requester_id_last4,
        company_id=company_id,
        status="received",
        description=payload.description,
        ip_address=request.client.host if request.client else None,
    )
    db.add(req)
    db.commit()
    db.refresh(req)

    return DSRSubmitOut(
        request_token=token,
        received_at=req.created_at.isoformat() + "Z",
        next_steps=(
            "Your request has been received. The R-Tech Information Officer will respond "
            "within 30 calendar days. We may need to verify your identity by email before "
            "we can process your request. Quote this reference in any follow-up: "
            f"{token}"
        ),
    )


@router.get("/status/{request_token}")
def public_status(request_token: str, db: Session = Depends(get_db)):
    """Public — check the status of a request using the token. Returns no personal data."""
    req = db.query(DataSubjectRequest).filter(DataSubjectRequest.request_token == request_token).first()
    if not req:
        raise HTTPException(404, "Request not found")
    return {
        "request_token": request_token,
        "request_type": req.request_type,
        "status": req.status,
        "received_at": req.created_at.isoformat() + "Z",
        "completed_at": req.completed_at.isoformat() + "Z" if req.completed_at else None,
        "forwarded_to_responsible_party": req.forwarded_to_responsible_party,
    }


# ── Admin: list, view, action requests ──────────────────────────

class DSRAdminOut(BaseModel):
    id: int
    request_token: str
    request_type: str
    requester_email: str
    requester_name: Optional[str]
    requester_id_last4: Optional[str]
    company_id: Optional[int]
    company_name: Optional[str]
    status: str
    description: str
    forwarded_to_responsible_party: bool
    forwarded_at: Optional[str]
    completed_at: Optional[str]
    response_summary: Optional[str]
    handled_by_user_id: Optional[int]
    created_at: str

    class Config:
        from_attributes = True


def _dsr_to_out(req: DataSubjectRequest, db: Session) -> dict:
    co_name = None
    if req.company_id:
        co = db.query(Company).filter(Company.id == req.company_id).first()
        co_name = co.name if co else None
    return {
        "id": req.id,
        "request_token": req.request_token,
        "request_type": req.request_type,
        "requester_email": req.requester_email,
        "requester_name": req.requester_name,
        "requester_id_last4": req.requester_id_last4,
        "company_id": req.company_id,
        "company_name": co_name,
        "status": req.status,
        "description": req.description,
        "forwarded_to_responsible_party": req.forwarded_to_responsible_party,
        "forwarded_at": req.forwarded_at.isoformat() + "Z" if req.forwarded_at else None,
        "completed_at": req.completed_at.isoformat() + "Z" if req.completed_at else None,
        "response_summary": req.response_summary,
        "handled_by_user_id": req.handled_by_user_id,
        "created_at": req.created_at.isoformat() + "Z",
    }


def _check_dsr_admin(user: User):
    """Only super admins (Information Officer role) handle DSRs."""
    if user.role != "super_admin":
        raise HTTPException(403, "Data subject requests can only be managed by the Information Officer (super admin)")


@router.get("/admin")
def list_requests(
    status_filter: Optional[str] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _check_dsr_admin(user)
    q = db.query(DataSubjectRequest).order_by(DataSubjectRequest.created_at.desc())
    if status_filter:
        q = q.filter(DataSubjectRequest.status == status_filter)
    return [_dsr_to_out(r, db) for r in q.limit(200).all()]


@router.get("/admin/{request_id}")
def get_request(
    request_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _check_dsr_admin(user)
    req = db.query(DataSubjectRequest).filter(DataSubjectRequest.id == request_id).first()
    if not req:
        raise HTTPException(404, "Request not found")
    return _dsr_to_out(req, db)


class DSRSearchOut(BaseModel):
    """Result of searching what data R-Tech holds about a data subject by email/ID."""
    requester_email: str
    requester_id_last4: Optional[str]
    found_user_account: Optional[dict]
    found_verifications: list[dict]
    found_capture_events: list[dict]


@router.post("/admin/{request_id}/search")
def search_for_data(
    request_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Search R-Tech's data for everything held about the data subject.

    NOTE: For Service 1 capture events, R-Tech holds NO personal data — only audit hashes.
    For Service 2 verifications, R-Tech holds the verdict + report metadata, not the source files.
    For our own platform users, we hold their account record.
    """
    _check_dsr_admin(user)
    req = db.query(DataSubjectRequest).filter(DataSubjectRequest.id == request_id).first()
    if not req:
        raise HTTPException(404, "Request not found")

    # 1. Is the requester a user of our platform?
    matching_user = db.query(User).filter(User.email == req.requester_email).first()
    user_dict = None
    if matching_user:
        user_dict = {
            "id": matching_user.id,
            "email": matching_user.email,
            "full_name": matching_user.full_name,
            "role": matching_user.role,
            "company_id": matching_user.company_id,
            "is_active": matching_user.is_active,
            "created_at": matching_user.created_at.isoformat() + "Z" if matching_user.created_at else None,
            "last_login": matching_user.last_login.isoformat() + "Z" if matching_user.last_login else None,
        }

    # 2. Verifications they ran (if they're a platform user)
    verifications = []
    if matching_user:
        rows = db.query(Verification).filter(Verification.user_id == matching_user.id).limit(500).all()
        for v in rows:
            verifications.append({
                "id": v.id, "filename": v.filename, "source": v.source,
                "verdict": v.verdict, "compliance_score": v.compliance_score,
                "created_at": v.created_at.isoformat() + "Z",
                "company_id": v.company_id,
                "note": "Source files were deleted post-processing. Reports retained 7 days then auto-deleted.",
            })

    # 3. Capture events — note we only have hashes, not personal data
    captures = []
    captures_count = db.query(CaptureEvent).count()  # for context
    captures.append({
        "info": (
            "R-Tech operates Service 1 on a zero-retention basis. We do not store the personal "
            "data captured through capture flows. Only audit hashes (SHA-256 of mandate JSON) "
            "are retained, which cannot be linked back to your personal data without the "
            "original mandate. To request the captured mandate itself, please contact the "
            "merchant who runs the capture flow (the Responsible Party). "
            f"Total capture events in the system: {captures_count}."
        ),
    })

    return DSRSearchOut(
        requester_email=req.requester_email,
        requester_id_last4=req.requester_id_last4,
        found_user_account=user_dict,
        found_verifications=verifications,
        found_capture_events=captures,
    )


class DSRStatusUpdateIn(BaseModel):
    status: str = Field(..., pattern="^(received|verifying|in_progress|completed|rejected|forwarded)$")
    response_summary: Optional[str] = Field(None, max_length=5000)
    forwarded_to_responsible_party: bool = False


@router.patch("/admin/{request_id}/status")
def update_status(
    request_id: int,
    payload: DSRStatusUpdateIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _check_dsr_admin(user)
    req = db.query(DataSubjectRequest).filter(DataSubjectRequest.id == request_id).first()
    if not req:
        raise HTTPException(404, "Request not found")

    req.status = payload.status
    if payload.response_summary is not None:
        req.response_summary = payload.response_summary
    if payload.forwarded_to_responsible_party and not req.forwarded_to_responsible_party:
        req.forwarded_to_responsible_party = True
        req.forwarded_at = datetime.utcnow()
    if payload.status in ("completed", "rejected"):
        req.completed_at = datetime.utcnow()
    req.handled_by_user_id = user.id
    db.commit()
    return _dsr_to_out(req, db)


class DSRDeleteIn(BaseModel):
    confirm_email: EmailStr  # type the email exactly to confirm
    delete_user_account: bool = False
    anonymise_verifications: bool = False
    notes: Optional[str] = None


@router.post("/admin/{request_id}/execute-deletion")
def execute_deletion(
    request_id: int,
    payload: DSRDeleteIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Execute a deletion request. Requires explicit confirmation via email match.

    SAFETY: deletion only applies to data where R-Tech is the Responsible Party.
    For Operator-role data, the request must be forwarded to the customer instead.
    """
    _check_dsr_admin(user)
    req = db.query(DataSubjectRequest).filter(DataSubjectRequest.id == request_id).first()
    if not req:
        raise HTTPException(404, "Request not found")
    if req.requester_email != payload.confirm_email.lower():
        raise HTTPException(400, "Confirm email does not match the requester email exactly")
    if req.request_type != "deletion":
        raise HTTPException(400, "This request is not a deletion request")

    actions_taken = []

    if payload.delete_user_account:
        target = db.query(User).filter(User.email == req.requester_email).first()
        if target:
            target.is_active = False
            target.email = f"deleted-{target.id}@deleted.rtech.local"
            target.full_name = None
            target.hashed_password = None
            target.mfa_enabled = False
            target.mfa_secret_encrypted = None
            target.mfa_backup_codes_encrypted = None
            actions_taken.append(f"Deactivated and anonymised user account id={target.id}")

    if payload.anonymise_verifications:
        target = db.query(User).filter(User.email == req.requester_email).first()
        if target:
            count = db.query(Verification).filter(Verification.user_id == target.id).update({
                "ip_address": None,
                "filename": "[anonymised]",
                "summary": "[anonymised]",
                "mandate_identifier": None,
            })
            actions_taken.append(f"Anonymised {count} verification record(s)")

    req.status = "completed"
    req.completed_at = datetime.utcnow()
    req.response_summary = (req.response_summary or "") + (
        f"\n\n[Deletion executed at {datetime.utcnow().isoformat()}Z by user {user.id}]\n"
        + "\n".join(f"- {a}" for a in actions_taken)
        + (f"\nNotes: {payload.notes}" if payload.notes else "")
    )
    req.handled_by_user_id = user.id
    db.commit()
    return {"actions_taken": actions_taken, "request": _dsr_to_out(req, db)}
