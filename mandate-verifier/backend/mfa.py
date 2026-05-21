"""Multi-factor authentication helpers.

Implements TOTP (RFC 6238) using pyotp, with secrets encrypted at rest using Fernet.

Security model:
- Each user has a unique TOTP secret generated server-side, encrypted before storage
- Secret is shown to the user ONCE during enrolment (as a QR code + manual entry string)
- 10 single-use backup codes also generated, encrypted, and shown ONCE
- Backup codes are bcrypt-hashed individually (so we can verify without revealing them)
- 30-second time window for TOTP codes, with ±1 step tolerance for clock drift

Operational:
- ENCRYPTION_KEY env var must be a Fernet key (44-char base64)
- Generate one with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
"""
import os
import json
import secrets
import base64
from typing import Optional
from cryptography.fernet import Fernet, InvalidToken
import pyotp
import qrcode
from io import BytesIO
from passlib.context import CryptContext


_FERNET: Optional[Fernet] = None
_BACKUP_CODE_HASHER = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")


def _fernet() -> Fernet:
    global _FERNET
    if _FERNET is None:
        key = os.environ.get("ENCRYPTION_KEY")
        if not key:
            raise RuntimeError("ENCRYPTION_KEY env var not set — cannot encrypt MFA secrets")
        _FERNET = Fernet(key.encode() if isinstance(key, str) else key)
    return _FERNET


def generate_totp_secret() -> str:
    """Generate a new base32 TOTP secret (160 bits, RFC 6238 compatible)."""
    return pyotp.random_base32()


def encrypt_secret(secret: str) -> str:
    """Encrypt a TOTP secret for storage. Returns base64 token."""
    return _fernet().encrypt(secret.encode("utf-8")).decode("ascii")


def decrypt_secret(encrypted: str) -> str:
    """Decrypt a stored TOTP secret. Raises InvalidToken if tampered/wrong key."""
    return _fernet().decrypt(encrypted.encode("ascii")).decode("utf-8")


def make_provisioning_uri(secret: str, account_email: str, issuer: str = "R-Tech") -> str:
    """Build the otpauth:// URI for the user's authenticator app (Google Authenticator, Authy, 1Password)."""
    return pyotp.totp.TOTP(secret).provisioning_uri(name=account_email, issuer_name=issuer)


def make_qr_code_png(provisioning_uri: str) -> bytes:
    """Generate a PNG QR code for the provisioning URI. Returns raw PNG bytes."""
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(provisioning_uri)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def verify_totp(secret: str, code: str, valid_window: int = 1) -> bool:
    """Verify a TOTP code. valid_window=1 allows ±30s clock drift."""
    if not code or not secret:
        return False
    code = code.strip().replace(" ", "")
    if not code.isdigit() or len(code) != 6:
        return False
    return pyotp.TOTP(secret).verify(code, valid_window=valid_window)


def generate_backup_codes(count: int = 10) -> list[str]:
    """Generate human-readable single-use backup codes. Format: XXXX-XXXX (8 hex chars)."""
    codes = []
    for _ in range(count):
        raw = secrets.token_hex(4).upper()  # 8 hex chars
        codes.append(f"{raw[:4]}-{raw[4:]}")
    return codes


def hash_backup_codes(codes: list[str]) -> str:
    """Hash a list of backup codes for storage. Returns JSON-encoded list of bcrypt hashes,
    Fernet-encrypted as a single payload."""
    hashed = [_BACKUP_CODE_HASHER.hash(c) for c in codes]
    payload = json.dumps(hashed)
    return _fernet().encrypt(payload.encode("utf-8")).decode("ascii")


def verify_and_consume_backup_code(encrypted_payload: str, code: str) -> tuple[bool, Optional[str]]:
    """Verify a backup code. If valid, return (True, new_encrypted_payload_with_code_removed).
    If invalid, return (False, None). The caller MUST persist the new payload to consume the code."""
    if not code or not encrypted_payload:
        return False, None
    code = code.strip().upper()
    try:
        raw = _fernet().decrypt(encrypted_payload.encode("ascii")).decode("utf-8")
        hashed_list: list[str] = json.loads(raw)
    except (InvalidToken, ValueError):
        return False, None

    for i, hashed in enumerate(hashed_list):
        if _BACKUP_CODE_HASHER.verify(code, hashed):
            # Consume — remove from list and re-encrypt
            remaining = hashed_list[:i] + hashed_list[i+1:]
            new_payload = _fernet().encrypt(json.dumps(remaining).encode("utf-8")).decode("ascii")
            return True, new_payload
    return False, None


def count_remaining_backup_codes(encrypted_payload: Optional[str]) -> int:
    """Return how many backup codes are left, without revealing them."""
    if not encrypted_payload:
        return 0
    try:
        raw = _fernet().decrypt(encrypted_payload.encode("ascii")).decode("utf-8")
        return len(json.loads(raw))
    except (InvalidToken, ValueError):
        return 0
