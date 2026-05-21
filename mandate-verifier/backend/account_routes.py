"""Account-level routes — operate on the CURRENT user's own company.

This is the customer-facing equivalent of the super-admin BYOK endpoints in
admin_routes.py. Where admin_routes.py exposes /admin/companies/{cid}/keys
(super-admin can manage any company's keys), this module exposes /account/keys
(company-admin can manage ONLY their own company's keys).

The same underlying logic, encryption, format checks and provider tests are
reused — the difference is purely about which company is implied by the URL.

Endpoints in this module:
    GET    /account/keys       — masked status of MY company's keys
    PATCH  /account/keys       — set or rotate keys for MY company
    POST   /account/keys/test  — test MY company's keys
    DELETE /account/keys       — clear MY company's keys

All endpoints require:
    - User must be authenticated
    - User's company must be in BYOK billing mode
    - User's role must be company_admin or super_admin
    - For super-admin without a company, the request is rejected with a hint
      to use the /admin/companies/{cid}/keys endpoints instead
"""
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database import get_db, Company, User, APIKeyAuditLog
from security import get_current_user
from byok import (
    encrypt_key, decrypt_key, mask_key,
    test_company_keys, basic_format_check
)

router = APIRouter(prefix="/account", tags=["account"])


# ── Models ─────────────────────────────────────────────────────────────────

class MyKeysIn(BaseModel):
    """Set or rotate keys for the current user's company.
    - Field omitted (None): leave existing key unchanged
    - Field set to "":      clear that provider's key
    - Field set to non-empty string: encrypt and store"""
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None


class MyKeysOut(BaseModel):
    company_id: int
    company_name: str
    billing_mode: str
    saas_tier: str | None = None
    has_openai_key: bool
    has_anthropic_key: bool
    openai_key_masked: str | None = None
    anthropic_key_masked: str | None = None
    keys_set_at: str | None = None
    keys_last_tested_at: str | None = None
    keys_last_test_status: str | None = None
    keys_last_test_detail: str | None = None
    can_modify: bool  # is this user allowed to modify the keys (company_admin or super_admin)


# ── Helpers ────────────────────────────────────────────────────────────────

def _get_my_company(db: Session, user: User) -> Company:
    """Return the user's company, or raise a clear error.
    Used by all endpoints in this module."""
    if not user.company_id:
        raise HTTPException(
            400,
            "Your account is not attached to a company. "
            "Super-admin without a company should use the /admin/companies/{id}/keys endpoints instead."
        )
    co = db.query(Company).filter(Company.id == user.company_id).first()
    if not co:
        raise HTTPException(404, "Your company record could not be found")
    if not co.is_active:
        raise HTTPException(400, "Your company is currently deactivated")
    return co


def _require_byok(co: Company):
    """All companies are BYOK as of v5.1 — this is now a no-op kept for backwards compat
    in case the column ever gets toggled. New deployments should never trigger this."""
    if (co.billing_mode or "byok") != "byok":
        raise HTTPException(
            400,
            "Internal: company has unexpected billing_mode. Contact R-Tech support."
        )


def _require_can_modify(user: User):
    """Only company_admin and super_admin may modify keys; verifiers can't."""
    if user.role not in ("company_admin", "super_admin"):
        raise HTTPException(
            403,
            "Only company admins can manage API keys. "
            "Ask your company's admin to set up the keys, or request admin access."
        )


def _audit(db: Session, request: Request, user: User, co: Company,
            action: str, test_result: str | None = None):
    """Record an audit log entry. Never stores the key itself."""
    db.add(APIKeyAuditLog(
        company_id=co.id,
        actor_user_id=user.id,
        actor_email=user.email,
        action=action,
        test_result=test_result,
        ip_address=(request.client.host if request and request.client else None),
        user_agent=(request.headers.get("user-agent", "")[:500] if request else None),
    ))


# ── Endpoints ──────────────────────────────────────────────────────────────

@router.get("/keys", response_model=MyKeysOut)
def get_my_keys_status(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Return the masked status of the current user's company keys.
    Verifiers can view (read-only); only admins can modify."""
    co = _get_my_company(db, user)
    # Note: we DON'T enforce BYOK here for the GET — verifiers in managed-mode companies
    # might still want to see "managed" so the UI can render appropriately.

    # Mask the keys for display only
    openai_masked = None
    if co.openai_api_key_encrypted:
        try:
            openai_masked = mask_key(decrypt_key(co.openai_api_key_encrypted))
        except Exception:
            openai_masked = "(decryption failed — please re-enter)"
    anthropic_masked = None
    if co.anthropic_api_key_encrypted:
        try:
            anthropic_masked = mask_key(decrypt_key(co.anthropic_api_key_encrypted))
        except Exception:
            anthropic_masked = "(decryption failed — please re-enter)"

    return MyKeysOut(
        company_id=co.id,
        company_name=co.name,
        billing_mode=co.billing_mode or "byok",
        saas_tier=co.saas_tier,
        has_openai_key=bool(co.openai_api_key_encrypted),
        has_anthropic_key=bool(co.anthropic_api_key_encrypted),
        openai_key_masked=openai_masked,
        anthropic_key_masked=anthropic_masked,
        keys_set_at=co.keys_set_at.isoformat() + "Z" if co.keys_set_at else None,
        keys_last_tested_at=co.keys_last_tested_at.isoformat() + "Z" if co.keys_last_tested_at else None,
        keys_last_test_status=co.keys_last_test_status,
        keys_last_test_detail=co.keys_last_test_detail,
        can_modify=user.role in ("company_admin", "super_admin"),
    )


@router.patch("/keys")
def set_my_keys(
    data: MyKeysIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Set or rotate the current user's company keys."""
    co = _get_my_company(db, user)
    _require_byok(co)
    _require_can_modify(user)

    changed_actions = []

    # OpenAI
    if data.openai_api_key is not None:
        if data.openai_api_key == "":
            if co.openai_api_key_encrypted:
                co.openai_api_key_encrypted = None
                changed_actions.append("clear_openai")
        else:
            err = basic_format_check("openai", data.openai_api_key)
            if err:
                raise HTTPException(400, f"OpenAI key: {err}")
            was_set = bool(co.openai_api_key_encrypted)
            co.openai_api_key_encrypted = encrypt_key(data.openai_api_key)
            changed_actions.append("rotate_openai" if was_set else "set_openai")

    # Anthropic
    if data.anthropic_api_key is not None:
        if data.anthropic_api_key == "":
            if co.anthropic_api_key_encrypted:
                co.anthropic_api_key_encrypted = None
                changed_actions.append("clear_anthropic")
        else:
            err = basic_format_check("anthropic", data.anthropic_api_key)
            if err:
                raise HTTPException(400, f"Anthropic key: {err}")
            was_set = bool(co.anthropic_api_key_encrypted)
            co.anthropic_api_key_encrypted = encrypt_key(data.anthropic_api_key)
            changed_actions.append("rotate_anthropic" if was_set else "set_anthropic")

    if changed_actions:
        co.keys_set_at = datetime.utcnow()
        # The keys changed, so any previous test result is now stale
        co.keys_last_tested_at = None
        co.keys_last_test_status = None
        co.keys_last_test_detail = None
        for action in changed_actions:
            _audit(db, request, user, co, action)
        db.commit()

    return {"status": "ok", "actions": changed_actions}


@router.post("/keys/test")
def test_my_keys(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Make live test calls to OpenAI and Anthropic with the stored keys
    to verify they work. Costs ~$0.0001."""
    co = _get_my_company(db, user)
    _require_byok(co)
    _require_can_modify(user)

    if not co.openai_api_key_encrypted or not co.anthropic_api_key_encrypted:
        raise HTTPException(
            400,
            "Both OpenAI and Anthropic keys must be set before testing. "
            "Add the missing key first."
        )

    openai_key = decrypt_key(co.openai_api_key_encrypted)
    anthropic_key = decrypt_key(co.anthropic_api_key_encrypted)
    result = test_company_keys(openai_key, anthropic_key)

    co.keys_last_tested_at = datetime.utcnow()
    co.keys_last_test_status = result["overall_status"]
    co.keys_last_test_detail = result["detail"][:1000]
    _audit(db, request, user, co, "tested", test_result=result["overall_status"])
    db.commit()

    return result


@router.delete("/keys")
def clear_my_keys(
    request: Request,
    provider: str = "all",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Clear stored keys. provider can be 'all', 'openai', or 'anthropic'."""
    co = _get_my_company(db, user)
    _require_byok(co)
    _require_can_modify(user)

    if provider not in ("all", "openai", "anthropic"):
        raise HTTPException(400, "provider must be 'all', 'openai', or 'anthropic'")

    actions = []
    if provider in ("all", "openai"):
        if co.openai_api_key_encrypted:
            co.openai_api_key_encrypted = None
            actions.append("clear_openai")
    if provider in ("all", "anthropic"):
        if co.anthropic_api_key_encrypted:
            co.anthropic_api_key_encrypted = None
            actions.append("clear_anthropic")

    if actions:
        co.keys_last_tested_at = None
        co.keys_last_test_status = None
        co.keys_last_test_detail = None
        if provider == "all":
            co.keys_set_at = None
            actions = ["clear_all"]  # condense
        for action in actions:
            _audit(db, request, user, co, action)
        db.commit()

    return {"status": "ok", "actions": actions}


@router.get("/keys/audit")
def get_my_keys_audit(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    limit: int = 50,
):
    """Return the most recent key-management audit events for the user's company.
    Useful for compliance reviews and detecting unauthorised changes."""
    co = _get_my_company(db, user)
    if user.role not in ("company_admin", "super_admin"):
        raise HTTPException(403, "Only company admins can view the audit log")

    entries = (
        db.query(APIKeyAuditLog)
        .filter(APIKeyAuditLog.company_id == co.id)
        .order_by(APIKeyAuditLog.created_at.desc())
        .limit(min(max(1, limit), 200))
        .all()
    )
    return [{
        "id": e.id,
        "action": e.action,
        "test_result": e.test_result,
        "actor_email": e.actor_email,
        "ip_address": e.ip_address,
        "user_agent": e.user_agent[:120] if e.user_agent else None,
        "created_at": e.created_at.isoformat() + "Z",
    } for e in entries]
