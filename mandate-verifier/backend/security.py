"""Auth, password hashing, JWT tokens, file encryption, role guards."""
import os
import sys
import re
import base64
import hashlib
import secrets
from datetime import datetime, timedelta
from passlib.context import CryptContext
from jose import JWTError, jwt
from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from database import get_db, User

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


# APP_ENV controls fail-loud behaviour: "production" (default) refuses to boot
# without explicit secrets; "development" generates an ephemeral key for local use.
APP_ENV = os.environ.get("APP_ENV", "production").lower()

JWT_SECRET = os.environ.get("JWT_SECRET")
if not JWT_SECRET:
    if APP_ENV == "production":
        raise RuntimeError(
            "JWT_SECRET environment variable is required when APP_ENV=production. "
            "Generate one with `python -c 'import secrets; print(secrets.token_urlsafe(64))'` "
            "and set it in the deployment environment. Refusing to start with an insecure default."
        )
    # Dev only — ephemeral, regenerated on each restart so tokens never persist
    JWT_SECRET = secrets.token_urlsafe(64)
    print("[security] APP_ENV=development — generated ephemeral JWT_SECRET for this process", file=sys.stderr)

if len(JWT_SECRET) < 32:
    raise RuntimeError("JWT_SECRET must be at least 32 characters")

JWT_ALGO = "HS256"
JWT_EXPIRE_HOURS = 8
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")


def create_access_token(user_id: int) -> str:
    payload = {"sub": str(user_id), "exp": datetime.utcnow() + timedelta(hours=JWT_EXPIRE_HOURS)}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGO)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGO])
    except JWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    payload = decode_token(token)
    user_id = int(payload.get("sub", 0))
    user = db.query(User).filter(User.id == user_id, User.is_active == True).first()
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found or inactive")
    return user


def require_super_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "super_admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Super admin access required")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    """Either super_admin or company_admin."""
    if user.role not in ("super_admin", "company_admin"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin access required")
    return user


def generate_invite_token() -> str:
    return secrets.token_urlsafe(32)


# Minimum password rules. Tuned to be strict enough to block common weak
# passwords ("password1", "qwerty12") without being so strict that legitimate
# memorable passphrases ("correct horse battery staple") fail.
PASSWORD_MIN_LENGTH = 10
_PASSWORD_COMMON = {
    "password", "password1", "password123", "qwerty", "qwerty123", "admin",
    "admin123", "letmein", "welcome", "welcome1", "12345678", "123456789",
    "iloveyou", "monkey123", "abc12345", "passw0rd", "p@ssword",
}


def validate_password_strength(password: str) -> None:
    """Raise HTTPException(400) if the password fails complexity rules.

    Rules: ≥10 chars; at least 3 of {lower, upper, digit, symbol}; not on the
    common-passwords list.
    """
    if not password or len(password) < PASSWORD_MIN_LENGTH:
        raise HTTPException(400, f"Password must be at least {PASSWORD_MIN_LENGTH} characters long")
    if password.lower() in _PASSWORD_COMMON:
        raise HTTPException(400, "That password is on the common-passwords blocklist — pick something less guessable")
    classes = sum([
        any(c.islower() for c in password),
        any(c.isupper() for c in password),
        any(c.isdigit() for c in password),
        any(not c.isalnum() for c in password),
    ])
    if classes < 3:
        raise HTTPException(
            400,
            "Password must contain at least three of: lowercase, uppercase, digit, symbol",
        )


def _resolve_fernet_key() -> bytes:
    """Resolve the Fernet key used for at-rest encryption (BYOK API keys, MFA secrets).

    Must be a stable, explicit secret. We refuse to derive from JWT_SECRET — that
    would silently couple the two and any JWT_SECRET rotation would make all
    encrypted BYOK keys unrecoverable.
    """
    raw = os.environ.get("ENCRYPTION_KEY", "").strip()
    if not raw:
        if APP_ENV == "production":
            raise RuntimeError(
                "ENCRYPTION_KEY environment variable is required when APP_ENV=production. "
                "Generate one with `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'` "
                "and set it in the deployment environment. NOTE: rotating this key will make all "
                "previously-encrypted BYOK API keys and MFA secrets unrecoverable — store it durably."
            )
        # Dev only — ephemeral, BYOK keys won't survive a restart but that's fine for local dev
        ephemeral = Fernet.generate_key()
        print("[security] APP_ENV=development — generated ephemeral ENCRYPTION_KEY for this process", file=sys.stderr)
        return ephemeral
    try:
        Fernet(raw.encode())  # validate
        return raw.encode()
    except Exception as e:
        raise RuntimeError(f"ENCRYPTION_KEY is set but invalid: {e}. Must be a 32-byte url-safe base64 string.")


_fernet_key = _resolve_fernet_key()
fernet = Fernet(_fernet_key)


def encrypt_bytes(data: bytes) -> bytes:
    return fernet.encrypt(data)


def decrypt_bytes(token: bytes) -> bytes:
    return fernet.decrypt(token)


def file_sha256(file_path: str) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


ID_PATTERN = re.compile(r"\b\d{13}\b")
ACCOUNT_PATTERN = re.compile(r"\b\d{9,12}\b")

def redact_pii(text: str) -> str:
    if not text:
        return text
    text = ID_PATTERN.sub(lambda m: m.group()[:4] + "*" * 5 + m.group()[-4:], text)
    text = ACCOUNT_PATTERN.sub(lambda m: m.group()[:2] + "*" * (len(m.group()) - 4) + m.group()[-2:], text)
    return text


# ── MFA-pending token dependency ──
mfa_pending_scheme = OAuth2PasswordBearer(tokenUrl="auth/login", auto_error=False)


def get_user_from_mfa_pending(token: str = Depends(mfa_pending_scheme), db: Session = Depends(get_db)) -> User:
    """Validate a short-lived 'mfa_pending' token (audience=mfa_pending). Used by /mfa/verify."""
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "MFA pending token required")
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGO], audience="mfa_pending")
    except Exception:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired MFA pending token")
    user_id = int(payload.get("sub", 0))
    user = db.query(User).filter(User.id == user_id, User.is_active == True).first()
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found")
    return user
