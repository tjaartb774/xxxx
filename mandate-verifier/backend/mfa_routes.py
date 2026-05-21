"""MFA endpoints — TOTP enrolment, verification, and management."""
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from database import get_db, User
from security import get_current_user, verify_password, create_access_token, get_user_from_mfa_pending
import mfa

router = APIRouter(prefix="/mfa", tags=["mfa"])


class MFAEnrolStartOut(BaseModel):
    secret: str  # base32, shown to user once for manual entry
    provisioning_uri: str
    qr_code_url: str  # the URL the frontend can call to get the PNG


class MFAEnrolConfirmIn(BaseModel):
    code: str = Field(..., min_length=6, max_length=10)
    password: str  # re-verify identity before binding


class MFAEnrolConfirmOut(BaseModel):
    enabled: bool
    backup_codes: list[str]  # shown ONCE to user
    enrolled_at: str


class MFAVerifyIn(BaseModel):
    code: str
    is_backup_code: bool = False


class MFADisableIn(BaseModel):
    password: str
    code: str  # current TOTP or backup code as final confirmation
    is_backup_code: bool = False


class MFAStatusOut(BaseModel):
    enabled: bool
    enrolled_at: Optional[str]
    backup_codes_remaining: int


@router.get("/status", response_model=MFAStatusOut)
def mfa_status(user: User = Depends(get_current_user)):
    return MFAStatusOut(
        enabled=user.mfa_enabled or False,
        enrolled_at=user.mfa_enrolled_at.isoformat() + "Z" if user.mfa_enrolled_at else None,
        backup_codes_remaining=mfa.count_remaining_backup_codes(user.mfa_backup_codes_encrypted),
    )


@router.post("/enrol/start", response_model=MFAEnrolStartOut)
def mfa_enrol_start(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Generate a new TOTP secret. NOT yet bound — caller must confirm with a valid code in /enrol/confirm."""
    if user.mfa_enabled:
        raise HTTPException(400, "MFA already enabled. Disable it first to re-enrol.")

    secret = mfa.generate_totp_secret()
    # Store encrypted secret pending confirmation. We use a separate "pending" field convention by
    # writing to the same field — but flag mfa_enabled remains False until /confirm succeeds.
    user.mfa_secret_encrypted = mfa.encrypt_secret(secret)
    user.mfa_enabled = False  # stays disabled until confirmed
    db.commit()

    uri = mfa.make_provisioning_uri(secret, user.email, issuer="R-Tech")
    return MFAEnrolStartOut(
        secret=secret,  # shown once for manual entry
        provisioning_uri=uri,
        qr_code_url=f"/mfa/enrol/qr",
    )


@router.get("/enrol/qr")
def mfa_enrol_qr(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Returns the QR code PNG for the user's PENDING secret (during enrolment only)."""
    if user.mfa_enabled:
        raise HTTPException(400, "MFA already enabled — re-enrol to get a new QR")
    if not user.mfa_secret_encrypted:
        raise HTTPException(400, "No pending enrolment. Start with /mfa/enrol/start first.")
    secret = mfa.decrypt_secret(user.mfa_secret_encrypted)
    uri = mfa.make_provisioning_uri(secret, user.email, issuer="R-Tech")
    png = mfa.make_qr_code_png(uri)
    return Response(content=png, media_type="image/png")


@router.post("/enrol/confirm", response_model=MFAEnrolConfirmOut)
def mfa_enrol_confirm(
    payload: MFAEnrolConfirmIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Confirm enrolment by submitting a valid TOTP code. Activates MFA and returns backup codes."""
    if user.mfa_enabled:
        raise HTTPException(400, "MFA already enabled")
    if not user.mfa_secret_encrypted:
        raise HTTPException(400, "No pending enrolment. Start with /mfa/enrol/start first.")
    if not user.hashed_password or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(401, "Password verification failed")

    secret = mfa.decrypt_secret(user.mfa_secret_encrypted)
    if not mfa.verify_totp(secret, payload.code):
        raise HTTPException(400, "Invalid TOTP code. Check that your authenticator clock is in sync and try again.")

    backup_codes = mfa.generate_backup_codes(10)
    user.mfa_backup_codes_encrypted = mfa.hash_backup_codes(backup_codes)
    user.mfa_enabled = True
    user.mfa_enrolled_at = datetime.utcnow()
    db.commit()
    db.refresh(user)

    return MFAEnrolConfirmOut(
        enabled=True,
        backup_codes=backup_codes,  # ONLY time these are shown
        enrolled_at=user.mfa_enrolled_at.isoformat() + "Z",
    )


@router.post("/verify")
def mfa_verify_during_login(
    payload: MFAVerifyIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_user_from_mfa_pending),
):
    """Second factor verification during login.

    The login endpoint issues a short-lived 'mfa_pending' token if MFA is enabled.
    The frontend then exchanges that token + a TOTP/backup code here for a full session token.
    """
    if not user.mfa_enabled:
        raise HTTPException(400, "MFA not enabled for this user")
    if not user.mfa_secret_encrypted:
        raise HTTPException(500, "MFA secret missing — contact support")

    if payload.is_backup_code:
        ok, new_payload = mfa.verify_and_consume_backup_code(
            user.mfa_backup_codes_encrypted, payload.code
        )
        if not ok:
            raise HTTPException(401, "Invalid or already-used backup code")
        user.mfa_backup_codes_encrypted = new_payload
    else:
        secret = mfa.decrypt_secret(user.mfa_secret_encrypted)
        if not mfa.verify_totp(secret, payload.code):
            raise HTTPException(401, "Invalid TOTP code")

    user.last_login = datetime.utcnow()
    db.commit()

    # Issue full-strength access token now that 2FA is verified
    full_token = create_access_token(user.id)
    return {
        "access_token": full_token,
        "token_type": "bearer",
        "backup_codes_remaining": mfa.count_remaining_backup_codes(user.mfa_backup_codes_encrypted),
    }


@router.post("/disable")
def mfa_disable(
    payload: MFADisableIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Disable MFA. Requires both password AND a valid current code (TOTP or backup)."""
    if not user.mfa_enabled:
        raise HTTPException(400, "MFA not enabled")
    if not user.hashed_password or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(401, "Password verification failed")

    if payload.is_backup_code:
        ok, _ = mfa.verify_and_consume_backup_code(user.mfa_backup_codes_encrypted, payload.code)
    else:
        secret = mfa.decrypt_secret(user.mfa_secret_encrypted) if user.mfa_secret_encrypted else None
        ok = secret and mfa.verify_totp(secret, payload.code)
    if not ok:
        raise HTTPException(401, "Invalid code")

    user.mfa_enabled = False
    user.mfa_secret_encrypted = None
    user.mfa_backup_codes_encrypted = None
    user.mfa_enrolled_at = None
    db.commit()
    return {"disabled": True}


@router.post("/backup-codes/regenerate")
def regenerate_backup_codes(
    payload: MFADisableIn,  # reuse — needs password + current code
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Generate a new set of backup codes, invalidating the old ones."""
    if not user.mfa_enabled:
        raise HTTPException(400, "MFA not enabled")
    if not user.hashed_password or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(401, "Password verification failed")

    if payload.is_backup_code:
        ok, _ = mfa.verify_and_consume_backup_code(user.mfa_backup_codes_encrypted, payload.code)
    else:
        secret = mfa.decrypt_secret(user.mfa_secret_encrypted)
        ok = mfa.verify_totp(secret, payload.code)
    if not ok:
        raise HTTPException(401, "Invalid code")

    new_codes = mfa.generate_backup_codes(10)
    user.mfa_backup_codes_encrypted = mfa.hash_backup_codes(new_codes)
    db.commit()
    return {"backup_codes": new_codes, "message": "Save these now — old codes are invalidated."}
