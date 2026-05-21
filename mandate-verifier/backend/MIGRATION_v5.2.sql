-- v5.2 — eyez ON YOU self-serve signup + Peach billing
-- Idempotent — safe to re-run. Apply ONCE on production database after
-- deploying the v5.2 backend.
--
-- Adds:
--   - new columns on `companies` for signup metadata
--   - `subscriptions` table (one row per company; trial + payment token)
--   - `payment_events` table (every auth/charge/refund — reconciliation)
--   - `email_verification_tokens` (one-time signup confirmation links)
--   - `signup_audit` (public-signup funnel audit)
--
-- Backwards-compatible: existing companies without a subscription row continue
-- to work — the trial gate falls open when subscription is null.

-- ── Columns on companies ──────────────────────────────────────────────
ALTER TABLE companies ADD COLUMN IF NOT EXISTS industry VARCHAR;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS company_size VARCHAR;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS onboarded_via VARCHAR DEFAULT 'admin';
ALTER TABLE companies ADD COLUMN IF NOT EXISTS email_verified_at TIMESTAMP;

-- ── subscriptions ─────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS subscriptions (
    id                       SERIAL PRIMARY KEY,
    company_id               INTEGER NOT NULL UNIQUE REFERENCES companies(id),
    plan_id                  VARCHAR NOT NULL,
    plan_monthly_cents       INTEGER NOT NULL,

    trial_started_at         TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    trial_ends_at            TIMESTAMP NOT NULL,
    status                   VARCHAR NOT NULL DEFAULT 'trialing',

    payment_token            VARCHAR,
    payment_processor        VARCHAR NOT NULL DEFAULT 'peach_stub',
    card_brand               VARCHAR,
    card_bin                 VARCHAR,
    card_last4               VARCHAR,
    card_expiry              VARCHAR,
    card_holder              VARCHAR,
    card_added_at            TIMESTAMP,

    billing_company          VARCHAR,
    billing_vat              VARCHAR,
    billing_address          VARCHAR,
    billing_city             VARCHAR,
    billing_postcode         VARCHAR,
    billing_country          VARCHAR DEFAULT 'South Africa',

    cancel_at_period_end     BOOLEAN NOT NULL DEFAULT FALSE,
    cancelled_at             TIMESTAMP,
    cancellation_reason      TEXT,

    last_charged_at          TIMESTAMP,
    last_charge_amount_cents INTEGER,
    last_charge_reference    VARCHAR,
    next_billing_at          TIMESTAMP,

    created_at               TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at               TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_subscriptions_company_id ON subscriptions(company_id);
CREATE INDEX IF NOT EXISTS ix_subscriptions_status    ON subscriptions(status);

-- ── payment_events ────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS payment_events (
    id                  SERIAL PRIMARY KEY,
    company_id          INTEGER NOT NULL REFERENCES companies(id),
    subscription_id     INTEGER REFERENCES subscriptions(id),
    event_type          VARCHAR NOT NULL,
    amount_cents        INTEGER NOT NULL DEFAULT 0,
    currency            VARCHAR NOT NULL DEFAULT 'ZAR',
    processor           VARCHAR NOT NULL DEFAULT 'peach_stub',
    processor_reference VARCHAR,
    result_code         VARCHAR,
    result_message      TEXT,
    card_brand          VARCHAR,
    card_last4          VARCHAR,
    ip_address          VARCHAR,
    user_agent          TEXT,
    created_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_payment_events_company_id          ON payment_events(company_id);
CREATE INDEX IF NOT EXISTS ix_payment_events_subscription_id     ON payment_events(subscription_id);
CREATE INDEX IF NOT EXISTS ix_payment_events_event_type          ON payment_events(event_type);
CREATE INDEX IF NOT EXISTS ix_payment_events_created_at          ON payment_events(created_at);
CREATE INDEX IF NOT EXISTS ix_payment_events_processor_reference ON payment_events(processor_reference);

-- ── email_verification_tokens ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS email_verification_tokens (
    id              SERIAL PRIMARY KEY,
    token_hash      VARCHAR NOT NULL UNIQUE,
    user_id         INTEGER NOT NULL REFERENCES users(id),
    email_at_issue  VARCHAR NOT NULL,
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at      TIMESTAMP NOT NULL,
    used_at         TIMESTAMP,
    used_from_ip    VARCHAR
);
CREATE INDEX IF NOT EXISTS ix_email_verification_tokens_user_id     ON email_verification_tokens(user_id);
CREATE INDEX IF NOT EXISTS ix_email_verification_tokens_token_hash  ON email_verification_tokens(token_hash);

-- ── signup_audit ──────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS signup_audit (
    id                       SERIAL PRIMARY KEY,
    email                    VARCHAR NOT NULL,
    company_name_attempted   VARCHAR,
    plan_id                  VARCHAR,
    stage                    VARCHAR NOT NULL,
    company_id               INTEGER REFERENCES companies(id),
    user_id                  INTEGER REFERENCES users(id),
    ip_address               VARCHAR,
    user_agent               TEXT,
    detail                   TEXT,
    created_at               TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_signup_audit_email      ON signup_audit(email);
CREATE INDEX IF NOT EXISTS ix_signup_audit_created_at ON signup_audit(created_at);
