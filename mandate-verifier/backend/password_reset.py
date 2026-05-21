"""Admin-triggered password reset.

This module is the customer-facing equivalent of letting users reset their own
passwords by email — except R-Tech doesn't have an email integration yet, so
admins generate the link manually and pass it to the user out-of-band (Slack,
Signal, in-person, whatever).

Security model:
  - Token is a 32-byte URL-safe random string (256 bits of entropy)
  - Database only stores SHA-256 hash of the token, never the raw token
  - Token expires after 24 hours
  - Token is one-time-use — used_at is set on first successful consumption
  - Admin who issued the token is recorded for audit purposes
  - Issuing a new token for a user invalidates any previous unused tokens
  - Verifier role cannot trigger resets (only company_admin / super_admin)
  - Company-admin can only reset users in their own company
"""
from __future__ import annotations
import hashlib
import secrets
from datetime import datetime, timedelta
from sqlalchemy.orm import Session

from database import PasswordResetToken, User

# 24 hours per design decision in v5.1.1
TOKEN_TTL_HOURS = 24


def _hash_token(raw_token: str) -> str:
    """SHA-256 hex digest of the raw token. Used for storage so the DB never
    contains the raw token in plaintext."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def issue_token(db: Session, target_user: User, issuer: User) -> tuple[str, datetime]:
    """Generate a new password-reset token for `target_user`, issued by `issuer`.

    Returns (raw_token, expires_at). The raw_token is shown to the issuer ONCE
    so they can hand it to the user. After this function returns, the raw token
    is unrecoverable — the DB only has the hash.

    Side effect: any existing unused tokens for the same user are invalidated
    (marked used_at=now) so only the latest token is valid. This protects
    against the case where an old token gets leaked but a new one was issued.
    """
    # Invalidate any existing unused tokens for this user
    now = datetime.utcnow()
    existing = (
        db.query(PasswordResetToken)
        .filter(
            PasswordResetToken.user_id == target_user.id,
            PasswordResetToken.used_at.is_(None),
        )
        .all()
    )
    for t in existing:
        t.used_at = now  # mark consumed so they can't be replayed

    # Generate a fresh token (32 bytes = 256 bits of entropy)
    raw_token = secrets.token_urlsafe(32)
    expires_at = now + timedelta(hours=TOKEN_TTL_HOURS)

    record = PasswordResetToken(
        token_hash=_hash_token(raw_token),
        user_id=target_user.id,
        issued_by_user_id=issuer.id,
        issued_by_email=issuer.email,
        created_at=now,
        expires_at=expires_at,
        used_at=None,
    )
    db.add(record)
    db.commit()

    return raw_token, expires_at


def consume_token(db: Session, raw_token: str, ip_address: str | None = None) -> User:
    """Validate and consume a password reset token.

    Returns the User the token was issued for. Raises ValueError on:
      - Token not found
      - Token already used
      - Token expired

    On success the token is marked used_at=now so it can't be reused.
    The caller is responsible for actually setting the new password.
    """
    if not raw_token or len(raw_token) < 20:
        raise ValueError("Invalid token format")

    token_hash = _hash_token(raw_token)
    record = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == token_hash)
        .first()
    )
    if not record:
        raise ValueError("Reset link not found. It may have been mistyped or already replaced by a newer reset request.")
    if record.used_at is not None:
        raise ValueError("This reset link has already been used. Ask your admin for a new one if you still need to reset your password.")
    if record.expires_at < datetime.utcnow():
        raise ValueError("This reset link has expired. Reset links are valid for 24 hours. Ask your admin for a new one.")

    user = db.query(User).filter(User.id == record.user_id).first()
    if not user:
        raise ValueError("The user this link was issued for no longer exists")
    if not user.is_active:
        raise ValueError("This user account is currently deactivated. Ask an admin to reactivate it before resetting the password.")

    # Mark token consumed BEFORE returning — caller will commit the password change
    record.used_at = datetime.utcnow()
    record.used_from_ip = ip_address
    db.commit()

    return user


def peek_token(db: Session, raw_token: str) -> dict:
    """Return non-sensitive info about a token without consuming it.
    Used by the frontend to render a 'Reset password for ___' page before the
    user types a new password. Does NOT mark the token as used.

    Returns {valid: bool, user_email: str | None, reason: str | None}.
    """
    if not raw_token or len(raw_token) < 20:
        return {"valid": False, "user_email": None, "reason": "Invalid token format"}

    record = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == _hash_token(raw_token))
        .first()
    )
    if not record:
        return {"valid": False, "user_email": None, "reason": "Reset link not found"}
    if record.used_at is not None:
        return {"valid": False, "user_email": None, "reason": "Reset link has already been used"}
    if record.expires_at < datetime.utcnow():
        return {"valid": False, "user_email": None, "reason": "Reset link has expired"}

    user = db.query(User).filter(User.id == record.user_id).first()
    if not user or not user.is_active:
        return {"valid": False, "user_email": None, "reason": "User account is no longer active"}

    return {
        "valid": True,
        "user_email": user.email,
        "expires_at": record.expires_at.isoformat() + "Z",
        "reason": None,
    }
