"""Central error handler for AI provider failures and platform issues.

The point: never let an unhandled exception bubble up to FastAPI's default 500
handler. That handler is below CORSMiddleware, so its responses are missing
'Access-Control-Allow-Origin' headers, which the browser reports as
"Network Error" — opaque and useless for debugging.

Instead, we catch the known failure modes from OpenAI / Anthropic / our own
key-resolution layer, classify them, and raise an HTTPException with a
structured `detail` dict that the frontend can render as an actionable banner.

The structured detail shape:
{
    "error": "insufficient_quota" | "invalid_key" | "model_unavailable" | ...,
    "message": "Human-readable description",
    "action": "Suggested next step (1 sentence)",
    "action_url": "Optional URL the admin can click (provider's billing page, etc.)",
    "provider": "openai" | "anthropic" | "platform" | None,
}

Frontend renders this as: red banner with `message`, then italic `action`,
then a button linking to `action_url` if present.
"""
from __future__ import annotations
import logging
from fastapi import HTTPException

logger = logging.getLogger("rtech.errors")


# Pre-defined error contracts — make sure UI text stays consistent
ERR_INSUFFICIENT_OPENAI_QUOTA = {
    "error": "insufficient_quota",
    "provider": "openai",
    "message": "Your OpenAI account has no credit balance.",
    "action": "Add at least $5 of credit at OpenAI's billing page, then try again. Auto-recharge is recommended.",
    "action_url": "https://platform.openai.com/settings/organization/billing/overview",
}
ERR_INSUFFICIENT_ANTHROPIC_QUOTA = {
    "error": "insufficient_quota",
    "provider": "anthropic",
    "message": "Your Anthropic account has no credit balance.",
    "action": "Add credit at Anthropic console, then try again.",
    "action_url": "https://console.anthropic.com/settings/billing",
}
ERR_INVALID_OPENAI_KEY = {
    "error": "invalid_key",
    "provider": "openai",
    "message": "Your OpenAI API key is invalid or has been revoked.",
    "action": "Update your OpenAI key in Account → API Keys.",
    "action_url": None,
}
ERR_INVALID_ANTHROPIC_KEY = {
    "error": "invalid_key",
    "provider": "anthropic",
    "message": "Your Anthropic API key is invalid or has been revoked.",
    "action": "Update your Anthropic key in Account → API Keys.",
    "action_url": None,
}
ERR_OPENAI_RATE_LIMIT = {
    "error": "rate_limit",
    "provider": "openai",
    "message": "OpenAI rate limit reached. Too many requests in a short time.",
    "action": "Wait 30-60 seconds and try again. If this happens often, ask your OpenAI org admin to raise rate limits.",
    "action_url": "https://platform.openai.com/settings/organization/limits",
}
ERR_ANTHROPIC_RATE_LIMIT = {
    "error": "rate_limit",
    "provider": "anthropic",
    "message": "Anthropic rate limit reached. Too many requests in a short time.",
    "action": "Wait 30-60 seconds and try again.",
    "action_url": None,
}
ERR_MODEL_NOT_FOUND = {
    "error": "model_unavailable",
    "provider": None,
    "message": "The AI model R-Tech is configured to use is not available.",
    "action": "This is a platform issue — please contact R-Tech support. The CLAUDE_MODEL setting may need updating.",
    "action_url": None,
}
ERR_NETWORK_TIMEOUT = {
    "error": "network_timeout",
    "provider": None,
    "message": "Connection to the AI provider timed out.",
    "action": "Try again. If it keeps timing out, check your provider's status page.",
    "action_url": None,
}
ERR_PROVIDER_DOWN = {
    "error": "provider_down",
    "provider": None,
    "message": "The AI provider returned a server error.",
    "action": "Try again in a few minutes. The provider may be experiencing an outage.",
    "action_url": None,
}
ERR_KEYS_NOT_CONFIGURED = {
    "error": "keys_not_configured",
    "provider": None,
    "message": "API keys are not configured for your company.",
    "action": "Go to Account → API Keys to add your OpenAI and Anthropic keys.",
    "action_url": None,
}
ERR_KEYS_NOT_CONFIGURED_VERIFIER = {
    "error": "keys_not_configured",
    "provider": None,
    "message": "API keys are not configured for your company.",
    "action": "Ask your company admin to set up the OpenAI and Anthropic keys (Account → API Keys).",
    "action_url": None,
}
ERR_COMPANY_DEACTIVATED = {
    "error": "company_deactivated",
    "provider": None,
    "message": "Your company account is currently deactivated.",
    "action": "Contact R-Tech support to reactivate.",
    "action_url": None,
}


def _classify_openai_error(exc: Exception) -> dict:
    """Convert an openai.* exception into a structured error dict."""
    msg = str(exc)
    msg_lower = msg.lower()

    # Try to use the structured exception type if available
    try:
        import openai
        if isinstance(exc, openai.RateLimitError):
            # 429 — could be quota OR throughput; the message body distinguishes
            if "insufficient_quota" in msg or "exceeded your current quota" in msg_lower:
                return ERR_INSUFFICIENT_OPENAI_QUOTA
            return ERR_OPENAI_RATE_LIMIT
        if isinstance(exc, openai.AuthenticationError):
            return ERR_INVALID_OPENAI_KEY
        if isinstance(exc, openai.NotFoundError):
            # Model not found, e.g. 'whisper-1' deprecated
            return ERR_MODEL_NOT_FOUND
        if isinstance(exc, openai.APITimeoutError):
            return ERR_NETWORK_TIMEOUT
        if isinstance(exc, openai.APIConnectionError):
            return ERR_NETWORK_TIMEOUT
        if isinstance(exc, openai.InternalServerError):
            return ERR_PROVIDER_DOWN
    except ImportError:
        pass

    # Fallback: pattern-match on the message string
    if "401" in msg or "invalid api key" in msg_lower or "incorrect api key" in msg_lower:
        return ERR_INVALID_OPENAI_KEY
    if "insufficient_quota" in msg or "quota" in msg_lower:
        return ERR_INSUFFICIENT_OPENAI_QUOTA
    if "429" in msg:
        return ERR_OPENAI_RATE_LIMIT
    if "404" in msg and "model" in msg_lower:
        return ERR_MODEL_NOT_FOUND
    if "timeout" in msg_lower or "timed out" in msg_lower:
        return ERR_NETWORK_TIMEOUT
    if "503" in msg or "502" in msg:
        return ERR_PROVIDER_DOWN

    # Unrecognised — return a generic provider error rather than a 500
    return {
        "error": "provider_error",
        "provider": "openai",
        "message": "OpenAI returned an unexpected error.",
        "action": f"Try again. If it persists, contact R-Tech support with this detail: {msg[:150]}",
        "action_url": None,
    }


def _classify_anthropic_error(exc: Exception) -> dict:
    """Convert an anthropic.* exception into a structured error dict."""
    msg = str(exc)
    msg_lower = msg.lower()

    try:
        import anthropic
        if isinstance(exc, anthropic.RateLimitError):
            if "credit balance" in msg_lower or "insufficient" in msg_lower:
                return ERR_INSUFFICIENT_ANTHROPIC_QUOTA
            return ERR_ANTHROPIC_RATE_LIMIT
        if isinstance(exc, anthropic.AuthenticationError):
            return ERR_INVALID_ANTHROPIC_KEY
        if isinstance(exc, anthropic.NotFoundError):
            return ERR_MODEL_NOT_FOUND
        if isinstance(exc, anthropic.APITimeoutError):
            return ERR_NETWORK_TIMEOUT
        if isinstance(exc, anthropic.APIConnectionError):
            return ERR_NETWORK_TIMEOUT
        if isinstance(exc, anthropic.InternalServerError):
            return ERR_PROVIDER_DOWN
        if isinstance(exc, anthropic.BadRequestError):
            # Could be 'credit balance is too low' on some account states
            if "credit balance" in msg_lower or "insufficient" in msg_lower:
                return ERR_INSUFFICIENT_ANTHROPIC_QUOTA
    except ImportError:
        pass

    # Fallback string matching
    if "401" in msg or "authentication" in msg_lower or "invalid" in msg_lower and "key" in msg_lower:
        return ERR_INVALID_ANTHROPIC_KEY
    if "credit balance" in msg_lower or "insufficient_quota" in msg_lower:
        return ERR_INSUFFICIENT_ANTHROPIC_QUOTA
    if "429" in msg:
        return ERR_ANTHROPIC_RATE_LIMIT
    if "404" in msg and "model" in msg_lower:
        return ERR_MODEL_NOT_FOUND
    if "timeout" in msg_lower:
        return ERR_NETWORK_TIMEOUT
    if "503" in msg or "502" in msg or "overloaded" in msg_lower:
        return ERR_PROVIDER_DOWN

    return {
        "error": "provider_error",
        "provider": "anthropic",
        "message": "Anthropic returned an unexpected error.",
        "action": f"Try again. If it persists, contact R-Tech support with this detail: {msg[:150]}",
        "action_url": None,
    }


def classify_ai_error(exc: Exception) -> dict:
    """Classify any exception from an AI provider call into a structured error.
    Tries OpenAI first, then Anthropic, then falls back to generic."""
    exc_type_name = type(exc).__module__

    if "openai" in exc_type_name:
        return _classify_openai_error(exc)
    if "anthropic" in exc_type_name:
        return _classify_anthropic_error(exc)

    # Generic fallback for unrecognised exceptions
    msg = str(exc)
    return {
        "error": "unexpected_error",
        "provider": None,
        "message": "An unexpected error occurred while processing this request.",
        "action": f"Try again. If it persists, contact R-Tech support. (Detail: {msg[:150]})",
        "action_url": None,
    }


def raise_classified(exc: Exception, http_status: int | None = None):
    """Convert an exception into an HTTPException with a structured error detail.

    Logs the original exception at WARNING level (not ERROR — these are
    expected/handled failures, not unrecoverable bugs).

    Status code mapping by error type:
        invalid_key, keys_not_configured, company_deactivated → 400
        insufficient_quota → 402 Payment Required
        rate_limit → 429
        network_timeout → 504
        model_unavailable, provider_down → 503
        anything else → 500 (but with structured detail, so still useful)
    """
    detail = classify_ai_error(exc)

    if http_status is None:
        err = detail.get("error")
        http_status = {
            "invalid_key": 400,
            "keys_not_configured": 400,
            "company_deactivated": 400,
            "insufficient_quota": 402,
            "rate_limit": 429,
            "network_timeout": 504,
            "model_unavailable": 503,
            "provider_down": 503,
        }.get(err, 500)

    logger.warning(
        "AI provider failure: %s [%s] — %s",
        detail.get("error"), detail.get("provider"), str(exc)[:300]
    )

    raise HTTPException(status_code=http_status, detail=detail)
