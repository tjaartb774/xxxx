-- v5.0.1 — Customer-facing BYOK key management for Mandate Verifier
-- Cumulative migration: covers both v5.0 (BYOK columns on companies)
-- and v5.0.1 (api_key_audit_log table for self-service key changes).
-- Apply once on production database after deploying backend.

-- ── v5.0 columns on companies ──────────────────────────────────────────
ALTER TABLE companies ADD COLUMN IF NOT EXISTS billing_mode VARCHAR DEFAULT 'managed' NOT NULL;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS saas_tier VARCHAR;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS openai_api_key_encrypted TEXT;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS anthropic_api_key_encrypted TEXT;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS keys_set_at TIMESTAMP;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS keys_last_tested_at TIMESTAMP;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS keys_last_test_status VARCHAR;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS keys_last_test_detail TEXT;

UPDATE companies SET billing_mode = 'managed' WHERE billing_mode IS NULL;

-- ── v5.0.1 audit log table ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS api_key_audit_log (
    id SERIAL PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    actor_user_id INTEGER NOT NULL REFERENCES users(id),
    actor_email VARCHAR NOT NULL,
    action VARCHAR NOT NULL,
    test_result VARCHAR,
    ip_address VARCHAR,
    user_agent VARCHAR,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_api_key_audit_log_company_id ON api_key_audit_log(company_id);
CREATE INDEX IF NOT EXISTS ix_api_key_audit_log_created_at ON api_key_audit_log(created_at);
