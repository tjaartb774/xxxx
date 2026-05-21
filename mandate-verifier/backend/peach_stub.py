"""Peach Payments stub.

Mimics the subset of the real Peach Payments Hosted Checkout / Server-to-Server
API that we'll use in production. Swap this module out for the real SDK
(or thin httpx wrapper) when Peach onboarding completes — the public surface
of this file is what callers should code against.

WHAT THE REAL INTEGRATION WILL LOOK LIKE
----------------------------------------
Peach has two relevant flows:

1.  Hosted Checkout (recommended for SaaS subscriptions)
    - We POST a "checkout" request server-to-server with amount + entityId +
      brand-list, get back a checkoutId, redirect the customer to a
      Peach-hosted page where they enter card details, and Peach calls our
      webhook with the result. PAN/CVC never touch our infrastructure.

2.  Server-to-Server (for recurring debits once a card is registered)
    - For repeat billing we use the "registrationId" returned from the first
      successful checkout. We POST that registrationId + amount to charge.

ENV VARS THE REAL INTEGRATION NEEDS
-----------------------------------
    PEACH_ENTITY_ID=xxx
    PEACH_ACCESS_TOKEN=Bearer xxx
    PEACH_BASE_URL=https://sandbox-card.peachpayments.com   (test)
                or https://card.peachpayments.com           (live)
    PEACH_WEBHOOK_SECRET=xxx
    PEACH_RETURN_URL=https://eyez.example.com/billing/peach-return

WHY A STUB FIRST
----------------
- Lets the marketing site + onboarding flow ship today, end-to-end.
- The stub returns deterministic fake-but-realistic IDs so the rest of the
  pipeline (db rows, audit log, UI states) is exercised exactly as it will
  be in production.
- Toggling to live mode is a one-line change in main.py once Peach is
  onboarded; no other code in the platform changes.
"""
from __future__ import annotations
import os
import secrets
import time
import hmac
import hashlib
from datetime import datetime
from typing import Optional
from dataclasses import dataclass, asdict


# ─── Mode toggle ────────────────────────────────────────────────────────
# Set PEACH_MODE=live and provide the env vars listed above to use the real API.
# Default is "stub" — safe for dev, demos, and Railway pre-prod.
PEACH_MODE = os.environ.get("PEACH_MODE", "stub").lower()


def _assert_stub_is_safe() -> None:
    """Refuse to run in stub mode against a production database. The stub
    accepts deterministic test cards and would otherwise silently mint
    payment_token rows that look real but charge nothing.

    Production is detected by APP_ENV=production unless PEACH_STUB_ACK_PROD=true
    is explicitly set (e.g. for a staging environment that re-uses prod env
    settings)."""
    if PEACH_MODE != "stub":
        return
    if os.environ.get("APP_ENV", "production").lower() != "production":
        return
    if os.environ.get("PEACH_STUB_ACK_PROD", "").lower() == "true":
        return
    raise RuntimeError(
        "PEACH_MODE=stub is unsafe in production (APP_ENV=production). "
        "Set PEACH_MODE=live and configure real Peach credentials, or explicitly "
        "set PEACH_STUB_ACK_PROD=true to acknowledge this is a non-prod environment."
    )


_assert_stub_is_safe()


# ─── Test card behaviour (matches Peach sandbox conventions) ───────────
# Card numbers ending in these last-4s trigger specific responses in the stub.
# This lets the frontend & QA team test failure paths deterministically.
DECLINE_LAST4 = {"0002", "0004"}   # generic decline
INSUFFICIENT_LAST4 = {"0119"}       # insufficient funds
FRAUD_LAST4 = {"0127"}              # fraud / pickup card
TIMEOUT_LAST4 = {"0069"}            # gateway timeout (raises)


# ─── Return shapes ──────────────────────────────────────────────────────

@dataclass
class TokenisationResult:
    """Result of registering a card for future recurring billing."""
    success: bool
    # Peach calls this the "registrationId" — opaque token we store and use
    # for all future subscription debits against the same card.
    registration_id: Optional[str]
    card_brand: Optional[str]        # VISA / MASTER / AMEX
    card_bin: Optional[str]          # first 6 (safe to store/display)
    card_last4: Optional[str]
    card_expiry: Optional[str]       # MM/YY
    card_holder: Optional[str]
    # Failure path
    error_code: Optional[str]
    error_message: Optional[str]
    # Audit
    processor_reference: str         # the processor's transaction ID
    raw_response: dict


@dataclass
class ChargeResult:
    """Result of charging an already-tokenised card (e.g. monthly subscription)."""
    success: bool
    amount_cents: int
    currency: str
    processor_reference: str
    error_code: Optional[str]
    error_message: Optional[str]
    raw_response: dict


# ─── Utility ────────────────────────────────────────────────────────────

def _detect_brand(pan_digits: str) -> str:
    n = pan_digits.replace(" ", "")
    if n.startswith("4"):
        return "VISA"
    if n[:2] in {"51", "52", "53", "54", "55"} or n[:2] in {"22", "23", "24", "25", "26", "27"}:
        return "MASTER"
    if n[:2] in {"34", "37"}:
        return "AMEX"
    return "UNKNOWN"


def _luhn_ok(pan_digits: str) -> bool:
    """Basic Luhn check — used by stub to reject obviously-bogus card numbers."""
    digits = [int(d) for d in pan_digits if d.isdigit()]
    if len(digits) < 12:
        return False
    checksum = 0
    parity = len(digits) % 2
    for i, d in enumerate(digits):
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        checksum += d
    return checksum % 10 == 0


# ─── Public API ─────────────────────────────────────────────────────────

def tokenise_card(
    pan: str,
    cardholder_name: str,
    expiry_mm: str,
    expiry_yy: str,
    cvc: str,
    auth_amount_cents: int = 100,
    currency: str = "ZAR",
) -> TokenisationResult:
    """Register a card with Peach + perform a small auth & void to validate it.

    In live mode this is two API calls: a checkout to authorise, then a void
    (or refund). In stub mode it returns deterministic fake data based on the
    PAN's last 4.

    The "registration_id" returned here is the durable handle we store on the
    Subscription row and use for all future recurring debits. The plaintext
    PAN/CVC are NEVER persisted by us — Peach holds them.

    NEVER LOGS plaintext PAN or CVC. Last4 only.
    """
    if PEACH_MODE == "live":
        return _live_tokenise_card(pan, cardholder_name, expiry_mm, expiry_yy, cvc, auth_amount_cents, currency)
    return _stub_tokenise_card(pan, cardholder_name, expiry_mm, expiry_yy, cvc, auth_amount_cents, currency)


def charge_registered_card(
    registration_id: str,
    amount_cents: int,
    currency: str = "ZAR",
    description: str = "eyez ON YOU subscription",
) -> ChargeResult:
    """Charge a previously-tokenised card. Used by the monthly billing job."""
    if PEACH_MODE == "live":
        return _live_charge(registration_id, amount_cents, currency, description)
    return _stub_charge(registration_id, amount_cents, currency, description)


def verify_webhook_signature(payload: bytes, signature_header: str) -> bool:
    """Verify a Peach webhook signature using HMAC-SHA256.
    In stub mode we accept anything; in live mode we'd hash with PEACH_WEBHOOK_SECRET.
    """
    if PEACH_MODE != "live":
        return True
    secret = os.environ.get("PEACH_WEBHOOK_SECRET", "")
    if not secret or not signature_header:
        return False
    expected = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


# ─── Stub implementations ───────────────────────────────────────────────

def _stub_tokenise_card(pan, cardholder_name, expiry_mm, expiry_yy, cvc, auth_amount_cents, currency) -> TokenisationResult:
    pan_digits = "".join(c for c in pan if c.isdigit())
    last4 = pan_digits[-4:] if len(pan_digits) >= 4 else "????"
    bin6 = pan_digits[:6] if len(pan_digits) >= 6 else None

    # Simulate the network
    time.sleep(0.4)

    # Stub failure modes — purely based on last4 so QA can hit them deterministically
    if last4 in TIMEOUT_LAST4:
        return TokenisationResult(
            success=False, registration_id=None,
            card_brand=None, card_bin=None, card_last4=last4,
            card_expiry=None, card_holder=None,
            error_code="200.300.404",
            error_message="Gateway timeout — please retry.",
            processor_reference=f"stub_{secrets.token_hex(8)}",
            raw_response={"result": {"code": "200.300.404", "description": "Gateway timeout"}},
        )

    if not _luhn_ok(pan_digits):
        return TokenisationResult(
            success=False, registration_id=None,
            card_brand=_detect_brand(pan_digits), card_bin=bin6, card_last4=last4,
            card_expiry=f"{expiry_mm}/{expiry_yy}", card_holder=cardholder_name,
            error_code="800.100.151",
            error_message="Invalid card number.",
            processor_reference=f"stub_{secrets.token_hex(8)}",
            raw_response={"result": {"code": "800.100.151", "description": "Invalid card number"}},
        )

    if last4 in DECLINE_LAST4:
        return TokenisationResult(
            success=False, registration_id=None,
            card_brand=_detect_brand(pan_digits), card_bin=bin6, card_last4=last4,
            card_expiry=f"{expiry_mm}/{expiry_yy}", card_holder=cardholder_name,
            error_code="800.100.100",
            error_message="Transaction declined by the issuer.",
            processor_reference=f"stub_{secrets.token_hex(8)}",
            raw_response={"result": {"code": "800.100.100", "description": "Transaction declined"}},
        )

    if last4 in INSUFFICIENT_LAST4:
        return TokenisationResult(
            success=False, registration_id=None,
            card_brand=_detect_brand(pan_digits), card_bin=bin6, card_last4=last4,
            card_expiry=f"{expiry_mm}/{expiry_yy}", card_holder=cardholder_name,
            error_code="800.100.171",
            error_message="Transaction declined — insufficient funds.",
            processor_reference=f"stub_{secrets.token_hex(8)}",
            raw_response={"result": {"code": "800.100.171", "description": "Insufficient funds"}},
        )

    if last4 in FRAUD_LAST4:
        return TokenisationResult(
            success=False, registration_id=None,
            card_brand=_detect_brand(pan_digits), card_bin=bin6, card_last4=last4,
            card_expiry=f"{expiry_mm}/{expiry_yy}", card_holder=cardholder_name,
            error_code="800.100.165",
            error_message="Transaction declined — please contact your bank.",
            processor_reference=f"stub_{secrets.token_hex(8)}",
            raw_response={"result": {"code": "800.100.165", "description": "Pickup card"}},
        )

    # Happy path
    return TokenisationResult(
        success=True,
        registration_id=f"reg_{secrets.token_urlsafe(20)}",
        card_brand=_detect_brand(pan_digits),
        card_bin=bin6,
        card_last4=last4,
        card_expiry=f"{expiry_mm}/{expiry_yy}",
        card_holder=cardholder_name,
        error_code=None,
        error_message=None,
        processor_reference=f"stub_{secrets.token_hex(8)}",
        raw_response={"result": {"code": "000.100.110", "description": "Request successfully processed"}},
    )


def _stub_charge(registration_id, amount_cents, currency, description) -> ChargeResult:
    time.sleep(0.3)
    if not registration_id or not registration_id.startswith("reg_"):
        return ChargeResult(
            success=False, amount_cents=amount_cents, currency=currency,
            processor_reference=f"stub_{secrets.token_hex(8)}",
            error_code="700.400.200", error_message="Invalid registration id",
            raw_response={"result": {"code": "700.400.200"}},
        )
    return ChargeResult(
        success=True, amount_cents=amount_cents, currency=currency,
        processor_reference=f"stub_{secrets.token_hex(8)}",
        error_code=None, error_message=None,
        raw_response={"result": {"code": "000.100.110", "description": "OK"}},
    )


# ─── Live implementations (unimplemented placeholders) ──────────────────

def _live_tokenise_card(*args, **kwargs) -> TokenisationResult:  # pragma: no cover
    # When Peach onboarding completes, replace this with an httpx POST to:
    #   {PEACH_BASE_URL}/v1/registrations
    # passing: entityId, paymentBrand, card.number, card.holder, card.expiryMonth,
    # card.expiryYear, card.cvv, and an Authorization: Bearer header.
    raise NotImplementedError(
        "PEACH_MODE=live requires the real Peach SDK / httpx wiring. "
        "See top-of-file docstring for the env vars and endpoints."
    )


def _live_charge(*args, **kwargs) -> ChargeResult:  # pragma: no cover
    raise NotImplementedError(
        "PEACH_MODE=live recurring charge requires real SDK wiring. "
        "Endpoint: {PEACH_BASE_URL}/v1/registrations/{registrationId}/payments"
    )
