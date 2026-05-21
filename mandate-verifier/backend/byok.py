"""BYOK (Bring Your Own Key) support for Mode B SaaS customers.

When a Company has billing_mode='byok', verifications use the customer's own
OpenAI and Anthropic API keys instead of R-Tech's environment keys. This means:
  - The customer pays AI costs directly to the providers
  - R-Tech is no longer in the data path to those AI sub-processors
  - The customer can argue stronger POPIA compliance on their side

Keys are stored encrypted at rest using the same Fernet key used for MFA secrets
(ENCRYPTION_KEY env var). Keys are never logged.

Test calls verify the keys work without exposing them to R-Tech logs:
  - OpenAI: list models endpoint (free, returns ~30 model names)
  - Anthropic: 1-token completion (~$0.0001)
"""
from __future__ import annotations
import os
import logging
from datetime import datetime
from typing import Optional, Tuple

# Reuse the same Fernet helper that MFA uses — same ENCRYPTION_KEY env var
from mfa import _fernet  # type: ignore

logger = logging.getLogger("byok")


def encrypt_key(plaintext_key: str) -> str:
    """Encrypt an API key for storage. Use Fernet (AES-128-CBC + HMAC-SHA256)."""
    if not plaintext_key:
        raise ValueError("Cannot encrypt empty key")
    return _fernet().encrypt(plaintext_key.encode("utf-8")).decode("ascii")


def decrypt_key(encrypted_key: str) -> str:
    """Decrypt a stored API key. Returns plaintext for use in API calls only."""
    if not encrypted_key:
        raise ValueError("Cannot decrypt empty value")
    return _fernet().decrypt(encrypted_key.encode("ascii")).decode("utf-8")


def resolve_keys_for_company(company) -> dict[str, str]:
    """Return the OpenAI + Anthropic keys for this company.

    BYOK-only as of v5.1. Every company must have its own keys.
    Raises ValueError if keys are not configured.
    """
    if not company.openai_api_key_encrypted or not company.anthropic_api_key_encrypted:
        raise ValueError(
            "Company has no API keys configured. "
            "Go to Account → API Keys to add OpenAI and Anthropic keys."
        )
    return {
        "openai": decrypt_key(company.openai_api_key_encrypted),
        "anthropic": decrypt_key(company.anthropic_api_key_encrypted),
    }


def resolve_platform_keys() -> dict[str, str]:
    """Return R-Tech's PLATFORM API keys from environment variables.

    Use this ONLY for super-admin onboarding operations that have no specific
    customer company in scope — for example, when a super-admin uploads a spec
    PDF to generate a base ruleset that hasn't been assigned to any company yet.

    NEVER use this for processing customer mandate data — those operations must
    go through resolve_keys_for_company() so AI costs are billed to the customer
    and R-Tech stays out of the AI sub-processor chain for actual customer data.

    Raises RuntimeError if the platform keys are not set in env. This is a
    server configuration error — the deployer must set OPENAI_API_KEY and
    ANTHROPIC_API_KEY for any platform-level onboarding operations to work.
    """
    openai_key = os.environ.get("OPENAI_API_KEY")
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY")
    if not openai_key or not anthropic_key:
        raise RuntimeError(
            "Platform AI keys are not configured. The deployer must set "
            "OPENAI_API_KEY and ANTHROPIC_API_KEY environment variables to enable "
            "super-admin onboarding tasks (e.g. generating requirement rulesets from spec PDFs)."
        )
    return {"openai": openai_key, "anthropic": anthropic_key}


def mask_key(plaintext_key: str) -> str:
    """Format an API key for safe display in audit logs and admin UI.
    Shows: prefix + ... + last 4 chars. Never shows the middle."""
    if not plaintext_key or len(plaintext_key) < 12:
        return "***"
    return f"{plaintext_key[:6]}...{plaintext_key[-4:]}"


def test_openai_key(key: str) -> Tuple[bool, str]:
    """Test an OpenAI key by listing models. Costs nothing.
    Returns (success, message). On success message is e.g. "OK (32 models)".
    On failure message is a short, non-sensitive description."""
    try:
        from openai import OpenAI
        client = OpenAI(api_key=key, timeout=10.0, max_retries=0)
        models = client.models.list()
        # Iterate just enough to confirm we can — don't pull all
        count = 0
        for _m in models:
            count += 1
            if count >= 5:
                break
        return True, f"OK"
    except ImportError:
        return False, "openai library not installed"
    except Exception as e:
        msg = str(e)[:200]
        # Common failure modes — give the user useful, non-sensitive feedback
        if "401" in msg or "Incorrect API key" in msg or "Invalid API key" in msg:
            return False, "Authentication failed — invalid API key"
        if "429" in msg or "rate" in msg.lower():
            return False, "Rate limited or quota exhausted"
        if "timeout" in msg.lower():
            return False, "Network timeout"
        return False, f"Test failed: {msg[:100]}"


def test_anthropic_key(key: str) -> Tuple[bool, str]:
    """Test an Anthropic key by making a 1-token completion. Costs ~$0.0001.
    Returns (success, message)."""
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=key, timeout=10.0, max_retries=0)
        msg = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=1,
            messages=[{"role": "user", "content": "ping"}],
        )
        return True, f"OK"
    except ImportError:
        return False, "anthropic library not installed"
    except Exception as e:
        emsg = str(e)[:200]
        if "401" in emsg or "authentication" in emsg.lower() or "Invalid" in emsg.lower():
            return False, "Authentication failed — invalid API key"
        if "429" in emsg or "rate" in emsg.lower():
            return False, "Rate limited or quota exhausted"
        if "timeout" in emsg.lower():
            return False, "Network timeout"
        return False, f"Test failed: {emsg[:100]}"


def test_company_keys(openai_key: str, anthropic_key: str) -> dict:
    """Test both keys. Returns dict with overall_status and per-provider details.
    Used by the admin /test-keys endpoint."""
    openai_ok, openai_msg = test_openai_key(openai_key)
    anthropic_ok, anthropic_msg = test_anthropic_key(anthropic_key)

    if openai_ok and anthropic_ok:
        status = "ok"
    elif not openai_ok and not anthropic_ok:
        status = "both_failed"
    elif not openai_ok:
        status = "openai_failed"
    else:
        status = "anthropic_failed"

    detail = "; ".join(filter(None, [
        f"OpenAI: {openai_msg}" if not openai_ok else None,
        f"Anthropic: {anthropic_msg}" if not anthropic_ok else None,
    ])) or "Both providers OK"

    return {
        "overall_status": status,
        "openai_ok": openai_ok,
        "openai_msg": openai_msg,
        "anthropic_ok": anthropic_ok,
        "anthropic_msg": anthropic_msg,
        "detail": detail,
        "tested_at": datetime.utcnow().isoformat(),
    }


def basic_format_check(provider: str, key: str) -> Optional[str]:
    """Quick sanity check on key format BEFORE storing it. Returns error string or None.
    Catches obvious typos before we encrypt and store junk."""
    if not key or len(key) < 20:
        return "Key looks too short"
    if provider == "openai" and not key.startswith("sk-"):
        return "OpenAI keys typically start with 'sk-'"
    if provider == "anthropic" and not key.startswith("sk-ant-"):
        return "Anthropic keys typically start with 'sk-ant-'"
    return None
