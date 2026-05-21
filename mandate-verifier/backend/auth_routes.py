"""Authentication: login, accept invitation, get current user. NO public registration."""
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session
from jose import jwt
from slowapi import Limiter
from slowapi.util import get_remote_address

from database import get_db, User, Invitation
from security import (
    hash_password, verify_password, create_access_token, get_current_user,
    validate_password_strength, JWT_SECRET, JWT_ALGO,
)

router = APIRouter(prefix="/auth", tags=["auth"])
_limiter = Limiter(key_func=get_remote_address)


# Short-lived "MFA pending" token — used between password check and MFA verification.
# Different audience claim ('mfa_pending' vs normal 'access') so it can't be used as a session token.
MFA_PENDING_TTL_MINUTES = 5


def create_mfa_pending_token(user_id: int) -> str:
    payload = {
        "sub": str(user_id),
        "aud": "mfa_pending",
        "exp": datetime.utcnow() + timedelta(minutes=MFA_PENDING_TTL_MINUTES),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGO)


class UserOut(BaseModel):
    id: int
    email: str
    full_name: str | None
    role: str
    company_id: int | None
    company_name: str | None = None
    company_logo_url: str | None = None
    company_primary_colour: str | None = None
    # Feature flags surfaced to frontend so it can show/hide capture UI etc.
    # Super-admins always see all features; normal users see only what their company has enabled.
    company_capture_enabled: bool = False

    class Config:
        from_attributes = True


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


def _user_to_out(u: User) -> UserOut:
    company = u.company
    # Super-admin sees all features as "enabled" so they can manage globally.
    # Normal users see only what their company has been granted by R-Tech.
    capture_on = u.role == "super_admin" or (company is not None and bool(company.capture_enabled))
    return UserOut(
        id=u.id, email=u.email, full_name=u.full_name, role=u.role,
        company_id=u.company_id,
        company_name=company.name if company else None,
        company_logo_url=f"/companies/{company.id}/logo" if company and company.logo_data else None,
        company_primary_colour=company.primary_colour if company else None,
        company_capture_enabled=capture_on,
    )


class AcceptInvitationIn(BaseModel):
    token: str
    password: str
    full_name: str | None = None


@router.post("/accept-invitation", response_model=TokenOut)
@_limiter.limit("10/minute")
def accept_invitation(request: Request, data: AcceptInvitationIn, db: Session = Depends(get_db)):
    validate_password_strength(data.password)

    inv = db.query(Invitation).filter(Invitation.token == data.token).first()
    if not inv:
        raise HTTPException(404, "Invalid invitation")
    if inv.accepted:
        raise HTTPException(400, "Invitation already accepted")
    if inv.expires_at < datetime.utcnow():
        raise HTTPException(400, "Invitation expired")

    user = db.query(User).filter(User.email == inv.email).first()
    if user:
        # User exists (was pre-created at invite time) — set password
        user.hashed_password = hash_password(data.password)
        user.full_name = data.full_name or user.full_name
        user.is_active = True
    else:
        user = User(
            email=inv.email,
            hashed_password=hash_password(data.password),
            full_name=data.full_name,
            role=inv.role,
            company_id=inv.company_id,
            invited_by=inv.invited_by,
            is_active=True,
        )
        db.add(user)

    inv.accepted = True
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id)
    return TokenOut(access_token=token, user=_user_to_out(user))


@router.get("/check-invitation/{token}")
def check_invitation(token: str, db: Session = Depends(get_db)):
    """Public endpoint — lets the invite page show who's inviting whom."""
    inv = db.query(Invitation).filter(Invitation.token == token).first()
    if not inv or inv.accepted or inv.expires_at < datetime.utcnow():
        raise HTTPException(404, "Invitation not valid")
    return {
        "email": inv.email,
        "company_name": inv.company.name if inv.company_id else None,
        "role": inv.role,
    }


@router.post("/login")
@_limiter.limit("20/minute")
def login(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """Login. If user has MFA enabled, returns a short-lived 'mfa_pending' token instead of a session token.
    The client must then call /mfa/verify with the 6-digit code to exchange it for a real session.
    """
    user = db.query(User).filter(User.email == form.username).first()
    if not user or not user.hashed_password or not verify_password(form.password, user.hashed_password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account deactivated")

    if user.mfa_enabled:
        # First factor passed — issue interim token, do NOT update last_login yet
        pending = create_mfa_pending_token(user.id)
        return {
            "mfa_required": True,
            "mfa_pending_token": pending,
            "expires_in_seconds": MFA_PENDING_TTL_MINUTES * 60,
        }

    user.last_login = datetime.utcnow()
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": _user_to_out(user).model_dump(),
        "mfa_required": False,
    }


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return _user_to_out(user)


# ── Password reset (admin-triggered, consumed by user) ──────────────────
class CompletePasswordResetIn(BaseModel):
    token: str
    new_password: str


@router.get("/check-reset-token/{token}")
def check_reset_token(token: str, db: Session = Depends(get_db)):
    """Look up a reset token and return the email it was issued for, without
    consuming the token. Used by the frontend to render a 'Reset password for
    user@x.com' confirmation page before the user types a new password."""
    from password_reset import peek_token
    info = peek_token(db, token)
    if not info["valid"]:
        raise HTTPException(400, info["reason"])
    return {
        "valid": True,
        "user_email": info["user_email"],
        "expires_at": info["expires_at"],
    }


@router.post("/complete-password-reset", response_model=TokenOut)
@_limiter.limit("10/minute")
def complete_password_reset(
    request: Request,
    data: CompletePasswordResetIn,
    db: Session = Depends(get_db),
):
    """Consume the reset token and set the new password.

    On success: returns an access token (auto-logs the user in) so they can
    immediately use the platform without a separate login step.

    Side effects:
      - Token is marked used (one-time use)
      - User's existing access tokens are NOT explicitly revoked, but on a
        password change we don't track them anyway. The new token returned
        here is what the user will use going forward.
    """
    validate_password_strength(data.new_password)

    from password_reset import consume_token
    ip = request.client.host if request and request.client else None
    try:
        user = consume_token(db, data.token, ip_address=ip)
    except ValueError as e:
        raise HTTPException(400, str(e))

    # Update the password
    user.hashed_password = hash_password(data.new_password)
    user.last_login = datetime.utcnow()
    db.commit()
    db.refresh(user)

    # Auto-log in: issue access token
    token = create_access_token(user.id)
    return TokenOut(access_token=token, user=_user_to_out(user))
