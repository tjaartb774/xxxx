"""eyez ON YOU — database additions for self-serve signup + subscriptions.

These models are ADDITIVE — they live alongside the existing database.py models.
The recommended integration is to append the contents of this file into
database.py and then run the migration in MIGRATION_v5.2.sql once.

We isolated them into their own file so the diff to the existing database.py
is minimal: you can either import them from here, or copy-paste them in.

NEW TABLES
----------
- subscriptions   : per-company billing record (plan, trial dates, payment token)
- payment_events  : every charge/auth/refund attempt for audit + reconciliation
- email_verification_tokens : signup email verification (one-time, expiring)
- signup_audit    : public-signup audit trail (IP, UA, plan, success/failure)

NEW COLUMNS ON `companies`
--------------------------
- industry, company_size  (collected at signup, sales-relevant)
- onboarded_via           ("signup" | "admin" | "invitation")
- email_verified_at       (set when admin clicks the verification link)
"""
from __future__ import annotations
from datetime import datetime
from sqlalchemy import Column, String, Integer, DateTime, Text, Boolean, ForeignKey, JSON
from sqlalchemy.orm import relationship

# Import the existing Base so these tables join the same metadata.
# When you copy this into database.py the import below collapses to nothing.
from database import Base


class Subscription(Base):
    """One row per company. Tracks plan, trial window, and the Peach
    registrationId we use for recurring debits.

    A company without a Subscription row is in pre-payment state (e.g. created
    by a super-admin via the legacy invite flow). The signup endpoint always
    creates a Subscription. Existing companies stay valid without one because
    the trial gate falls open when subscription is None — backwards-compatible.
    """
    __tablename__ = "subscriptions"
    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, unique=True, index=True)

    # Plan
    plan_id = Column(String, nullable=False)         # "basic" | "growth" | "enterprise"
    plan_monthly_cents = Column(Integer, nullable=False)  # snapshot of price at signup time

    # Trial
    trial_started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    trial_ends_at = Column(DateTime, nullable=False)  # trial_started_at + 14 days

    # Lifecycle status — drives the trial gate and the billing job
    # trialing        : within trial window, charges paused
    # active          : trial ended, monthly billing succeeded
    # past_due        : last charge failed; verifications soft-blocked after grace
    # cancelled       : customer cancelled; verifications hard-blocked at period end
    # expired         : trial ended without successful first charge
    status = Column(String, default="trialing", nullable=False, index=True)

    # Payment token (Peach "registrationId" or stub equivalent).
    # Never stores raw PAN/CVC. Card brand + last4 are safe metadata.
    payment_token = Column(String, nullable=True)
    payment_processor = Column(String, default="peach_stub", nullable=False)
    card_brand = Column(String, nullable=True)
    card_bin = Column(String, nullable=True)
    card_last4 = Column(String, nullable=True)
    card_expiry = Column(String, nullable=True)   # MM/YY — used for "expires soon" warnings
    card_holder = Column(String, nullable=True)
    card_added_at = Column(DateTime, nullable=True)

    # Billing address (for invoices). Lives on subscription, not company,
    # because some customers want different "bill-to" vs "ship-to" addresses.
    billing_company = Column(String, nullable=True)
    billing_vat = Column(String, nullable=True)
    billing_address = Column(String, nullable=True)
    billing_city = Column(String, nullable=True)
    billing_postcode = Column(String, nullable=True)
    billing_country = Column(String, default="South Africa")

    # Cancellation
    cancel_at_period_end = Column(Boolean, default=False, nullable=False)
    cancelled_at = Column(DateTime, nullable=True)
    cancellation_reason = Column(Text, nullable=True)

    # Last successful charge — used for "next renewal" UI and idempotency
    last_charged_at = Column(DateTime, nullable=True)
    last_charge_amount_cents = Column(Integer, nullable=True)
    last_charge_reference = Column(String, nullable=True)
    next_billing_at = Column(DateTime, nullable=True)  # = trial_ends_at on day 1, then +30d on success

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class PaymentEvent(Base):
    """Every payment attempt — successful or not. This is the source of truth
    for reconciliation against Peach statements. Never deleted, never edited."""
    __tablename__ = "payment_events"
    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    subscription_id = Column(Integer, ForeignKey("subscriptions.id"), nullable=True, index=True)

    event_type = Column(String, nullable=False, index=True)
    # tokenise_attempt | tokenise_success | tokenise_failed
    # auth_attempt     | auth_success     | auth_failed
    # charge_attempt   | charge_success   | charge_failed
    # refund_attempt   | refund_success   | refund_failed

    amount_cents = Column(Integer, default=0, nullable=False)
    currency = Column(String, default="ZAR", nullable=False)

    processor = Column(String, default="peach_stub", nullable=False)
    processor_reference = Column(String, nullable=True, index=True)
    result_code = Column(String, nullable=True)
    result_message = Column(Text, nullable=True)

    # Card metadata (NEVER the full PAN)
    card_brand = Column(String, nullable=True)
    card_last4 = Column(String, nullable=True)

    # Context for audit
    ip_address = Column(String, nullable=True)
    user_agent = Column(Text, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)


class EmailVerificationToken(Base):
    """Sent to the admin's email after signup. One-time, expiring.
    Stored as SHA-256 hash same way as PasswordResetToken (defence in depth)."""
    __tablename__ = "email_verification_tokens"
    id = Column(Integer, primary_key=True, index=True)
    token_hash = Column(String, unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    email_at_issue = Column(String, nullable=False)  # captured so we know what was sent
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)
    used_from_ip = Column(String, nullable=True)


class SignupAudit(Base):
    """Audit trail for the public /signup endpoint. Captures attempts even
    when they fail (e.g. card declined) so we can debug funnel issues and
    detect abuse patterns."""
    __tablename__ = "signup_audit"
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, nullable=False, index=True)
    company_name_attempted = Column(String, nullable=True)
    plan_id = Column(String, nullable=True)
    stage = Column(String, nullable=False)
    # company_step | account_step | payment_step | completed | failed_payment | failed_duplicate
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    ip_address = Column(String, nullable=True)
    user_agent = Column(Text, nullable=True)
    detail = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
