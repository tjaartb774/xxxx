"""Database models — multi-tenant with companies, roles, invitations, billing, platform settings."""
import os
from datetime import datetime
from sqlalchemy import (
    create_engine, Column, String, Integer, DateTime, Text, Boolean, ForeignKey, JSON, LargeBinary
)
from sqlalchemy.orm import sessionmaker, declarative_base, relationship

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./mandates.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class Company(Base):
    __tablename__ = "companies"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, nullable=False, index=True)
    slug = Column(String, unique=True, nullable=False, index=True)
    logo_data = Column(LargeBinary, nullable=True)
    logo_mime = Column(String, nullable=True)
    primary_colour = Column(String, default="#111827")
    is_active = Column(Boolean, default=True)
    deactivated_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    # Billing config
    monthly_fee_cents = Column(Integer, default=0)
    user_monthly_cents = Column(Integer, default=0)
    voice_mandate_cents = Column(Integer, default=500)
    pdf_mandate_cents = Column(Integer, default=300)
    bill_monthly_fee = Column(Boolean, default=True)
    bill_per_user = Column(Boolean, default=False)
    bill_voice_mandates = Column(Boolean, default=True)
    bill_pdf_mandates = Column(Boolean, default=True)

    # Service 1 (Capture) billing — bundled monthly fee for capture flows
    monthly_capture_fee_cents = Column(Integer, default=0)
    bill_capture_monthly = Column(Boolean, default=False)

    # Billing mode: kept for forward compat but always 'byok' as of v5.1.
    # Managed mode (R-Tech-held keys) was removed.
    billing_mode = Column(String, default="byok", nullable=False)

    # SaaS tier label for BYOK customers (basic | growth | enterprise). Display-only;
    # not enforced by the platform. Used for sales reporting and invoicing reference.
    saas_tier = Column(String, nullable=True)

    # Feature flags — controlled by R-Tech super-admin only. Independent of saas_tier
    # so any tier can have any feature enabled (modular pricing model).
    # capture_enabled: enables Service 1 (capture flows — public links/QR for end-customers
    # to submit debit-order authorisations directly).
    capture_enabled = Column(Boolean, default=False, nullable=False)

    # BYOK API keys — encrypted at rest using Fernet (cryptography lib).
    # Only used when billing_mode = "byok". For managed companies these stay null and
    # the platform falls back to environment variables (R-Tech-owned keys).
    openai_api_key_encrypted = Column(Text, nullable=True)
    anthropic_api_key_encrypted = Column(Text, nullable=True)
    keys_set_at = Column(DateTime, nullable=True)
    keys_last_tested_at = Column(DateTime, nullable=True)
    keys_last_test_status = Column(String, nullable=True)  # "ok" | "openai_failed" | "anthropic_failed" | "both_failed"
    keys_last_test_detail = Column(Text, nullable=True)  # short error message if failed

    # eyez v5.2 — self-serve signup metadata
    industry = Column(String, nullable=True)
    company_size = Column(String, nullable=True)
    onboarded_via = Column(String, default="admin")  # "signup" | "admin" | "invitation"
    email_verified_at = Column(DateTime, nullable=True)
    
    users = relationship("User", back_populates="company", foreign_keys="User.company_id")
    requirements = relationship("MandateRequirement", back_populates="company", cascade="all, delete-orphan")
    verifications = relationship("Verification", back_populates="company")
    capture_flows = relationship("CaptureFlow", back_populates="company", cascade="all, delete-orphan")


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=True)
    full_name = Column(String, nullable=True)
    role = Column(String, default="verifier")
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True)
    is_active = Column(Boolean, default=True)
    invited_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_login = Column(DateTime, nullable=True)

    # MFA (TOTP) — encrypted secret stored at rest
    mfa_enabled = Column(Boolean, default=False)
    mfa_secret_encrypted = Column(String, nullable=True)
    mfa_backup_codes_encrypted = Column(Text, nullable=True)  # JSON array of one-time backup codes
    mfa_enrolled_at = Column(DateTime, nullable=True)

    company = relationship("Company", back_populates="users", foreign_keys=[company_id])
    verifications = relationship("Verification", back_populates="user")


class Invitation(Base):
    __tablename__ = "invitations"
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, nullable=False, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True)
    role = Column(String, default="verifier")
    token = Column(String, unique=True, nullable=False, index=True)
    invited_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    accepted = Column(Boolean, default=False)
    revoked = Column(Boolean, default=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    company = relationship("Company")


class MandateRequirement(Base):
    __tablename__ = "mandate_requirements"
    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    name = Column(String, nullable=False)
    is_default = Column(Boolean, default=False)
    fields_json = Column(JSON, nullable=False)
    voice_checklist_json = Column(JSON, nullable=True)
    written_checklist_json = Column(JSON, nullable=True)
    raw_document = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    company = relationship("Company", back_populates="requirements")


class Verification(Base):
    __tablename__ = "verifications"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True, index=True)
    requirement_id = Column(Integer, ForeignKey("mandate_requirements.id"), nullable=True)
    file_hash = Column(String, index=True, nullable=False)
    filename = Column(String, nullable=False)
    source = Column(String, nullable=False)
    verdict = Column(String, nullable=False)
    compliance_score = Column(Integer, default=0)
    fields_present = Column(Integer, default=0)
    fields_total = Column(Integer, default=8)
    report_filename = Column(String, nullable=True)
    report_expires_at = Column(DateTime, nullable=True)
    summary = Column(Text, nullable=True)
    flags_count = Column(Integer, default=0)
    ip_address = Column(String, nullable=True)
    cost_cents = Column(Integer, default=0)
    batch_id = Column(String, nullable=True, index=True)  # groups mandates from same upload
    batch_position = Column(Integer, default=1)  # 1-indexed position within batch
    batch_size = Column(Integer, default=1)  # total mandates in this batch
    mandate_identifier = Column(String, nullable=True)  # account holder name etc
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    user = relationship("User", back_populates="verifications")
    company = relationship("Company", back_populates="verifications")


class BillingEvent(Base):
    """Audit trail of billable events for invoicing reconciliation."""
    __tablename__ = "billing_events"
    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    event_type = Column(String, nullable=False)  # voice_mandate / pdf_mandate / monthly_fee / user_fee
    amount_cents = Column(Integer, nullable=False)
    description = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class CaptureFlow(Base):
    """A merchant's mandate-capture configuration. The merchant gets an embed code/URL for this flow."""
    __tablename__ = "capture_flows"
    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    name = Column(String, nullable=False)  # e.g. "Acme Bank — Loan Signup"
    slug = Column(String, unique=True, nullable=False, index=True)  # short token used in URL
    is_active = Column(Boolean, default=True)

    # Field configuration — which mandate fields this flow collects
    fields_json = Column(JSON, nullable=False, default=list)
    # Optional reference to a MandateRequirement for validation rules
    requirement_id = Column(Integer, ForeignKey("mandate_requirements.id"), nullable=True)

    # Webhook config (zero-retention: this is where the captured mandate goes)
    webhook_url = Column(String, nullable=False)
    webhook_secret = Column(String, nullable=True)  # HMAC signing secret for webhook delivery
    webhook_active = Column(Boolean, default=True)

    # Signing methods enabled for this flow (any subset of: signature, otp, voice)
    enable_signature = Column(Boolean, default=True)
    enable_otp = Column(Boolean, default=False)
    enable_voice_consent = Column(Boolean, default=False)

    # Inline checks at capture time (each is optional, billed per-call when used)
    enable_avs = Column(Boolean, default=False)
    enable_id_verification = Column(Boolean, default=False)
    enable_cipc = Column(Boolean, default=False)

    # Branding overrides (fall back to company branding if null)
    brand_logo_url = Column(String, nullable=True)
    brand_primary_colour = Column(String, nullable=True)
    brand_terms_text = Column(Text, nullable=True)

    # Customer-configured consent text — shown to data subject during capture.
    # POPIA section 18 — general privacy notice for the processing
    privacy_disclosure_text = Column(Text, nullable=True)
    # Mandate authorisation declaration — the actual legal consent text (PASA-style)
    mandate_authorisation_text = Column(Text, nullable=True)
    # If true, the merchant attests that they have separately captured biometric consent
    # upstream. R-Tech will still show a brief acknowledgement notice (defence-in-depth).
    biometric_consent_already_obtained = Column(Boolean, default=False)

    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    company = relationship("Company", back_populates="capture_flows")


class CaptureEvent(Base):
    """Zero-retention audit log of mandate captures.
    Stores ONLY hashes and metadata — never the personal data of the captured mandate."""
    __tablename__ = "capture_events"
    id = Column(Integer, primary_key=True, index=True)
    flow_id = Column(Integer, ForeignKey("capture_flows.id"), nullable=False, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    session_token = Column(String, unique=True, nullable=False, index=True)  # one-time token for the capture session

    # Lifecycle
    started_at = Column(DateTime, default=datetime.utcnow, index=True)
    submitted_at = Column(DateTime, nullable=True)
    signed_at = Column(DateTime, nullable=True)
    webhook_delivered_at = Column(DateTime, nullable=True)
    webhook_status = Column(String, nullable=True)  # pending | delivered | failed
    webhook_attempts = Column(Integer, default=0)
    webhook_last_error = Column(Text, nullable=True)
    abandoned = Column(Boolean, default=False)

    # Audit hashes — proof a mandate was captured, without storing its content
    mandate_hash = Column(String, nullable=True, index=True)  # SHA-256 of canonical mandate JSON
    signature_hash = Column(String, nullable=True)  # SHA-256 of signature payload
    audit_chain_hash = Column(String, nullable=True)  # rolling hash for tamper-evidence

    # Signing method used (signature | otp | voice)
    signing_method = Column(String, nullable=True)

    # POPIA section 18 — privacy disclosure acknowledgement (general PI processing)
    privacy_disclosure_acknowledged = Column(Boolean, default=False)
    privacy_disclosure_text = Column(Text, nullable=True)
    privacy_disclosure_at = Column(DateTime, nullable=True)

    # Mandate authorisation — the actual debit-order consent (the legally operative consent)
    mandate_authorised = Column(Boolean, default=False)
    mandate_authorisation_text = Column(Text, nullable=True)
    mandate_authorised_at = Column(DateTime, nullable=True)

    # POPIA section 26/27 — explicit consent for special personal information (biometrics)
    biometric_consent_given = Column(Boolean, default=False)
    biometric_consent_text = Column(Text, nullable=True)  # the exact text the user agreed to
    biometric_consent_at = Column(DateTime, nullable=True)
    biometric_types_consented = Column(JSON, nullable=True)  # ["voice", "signature"]

    # External check outcomes (no personal data — just verdicts)
    avs_result = Column(String, nullable=True)  # match | mismatch | error | not_run
    id_result = Column(String, nullable=True)
    cipc_result = Column(String, nullable=True)

    # Request metadata
    ip_address = Column(String, nullable=True)
    user_agent = Column(String, nullable=True)
    geo_country = Column(String, nullable=True)

    # Billable add-ons triggered by this capture (booked as separate BillingEvent rows too)
    billable_addons = Column(JSON, nullable=True)  # ["avs", "id", "signature"] etc.


class DataSubjectRequest(Base):
    """POPIA Chapter 3 Part B — log of data subject access/correction/deletion requests."""
    __tablename__ = "data_subject_requests"
    id = Column(Integer, primary_key=True, index=True)
    request_token = Column(String, unique=True, nullable=False, index=True)  # public reference
    request_type = Column(String, nullable=False)  # access | correction | deletion | objection
    requester_email = Column(String, nullable=False, index=True)
    requester_name = Column(String, nullable=True)
    requester_id_last4 = Column(String, nullable=True)  # last 4 of ID for verification, never the full ID
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True)  # for routing if known
    status = Column(String, default="received")  # received | verifying | in_progress | completed | rejected | forwarded
    description = Column(Text, nullable=True)
    forwarded_to_responsible_party = Column(Boolean, default=False)  # if R-Tech is operator, forward to RP
    forwarded_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    response_summary = Column(Text, nullable=True)
    handled_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    ip_address = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class APIKeyAuditLog(Base):
    """Audit trail for BYOK key changes. Never stores the keys themselves —
    only metadata about who changed what and when. POPIA-friendly: no PII beyond
    the actor user_id, and the action description never includes any key material."""
    __tablename__ = "api_key_audit_log"
    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    actor_email = Column(String, nullable=False)  # captured at event time so still useful if user is later deleted
    action = Column(String, nullable=False)  # set_openai | set_anthropic | rotate_openai | rotate_anthropic | clear_openai | clear_anthropic | clear_all | tested
    test_result = Column(String, nullable=True)  # only set when action='tested': 'ok' | 'openai_failed' | 'anthropic_failed' | 'both_failed'
    ip_address = Column(String, nullable=True)
    user_agent = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class PasswordResetToken(Base):
    """One-time password reset tokens. Generated by admins on behalf of users.
    The token itself is the URL-safe random string; we store its SHA-256 hash
    so the database doesn't contain the raw token (defence in depth: even if
    the DB is dumped, the tokens can't be replayed)."""
    __tablename__ = "password_reset_tokens"
    id = Column(Integer, primary_key=True, index=True)
    token_hash = Column(String, unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    issued_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    issued_by_email = Column(String, nullable=False)  # captured at issue time
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)  # null until consumed
    used_from_ip = Column(String, nullable=True)


class SchemaVersion(Base):
    """Tracks the database schema version. Updated by _apply_schema_migrations()
    after a successful migration pass. The application refuses to start if the
    code-expected version is newer than the database version — preventing silent
    drift where a column the code requires hasn't been added yet."""
    __tablename__ = "schema_version"
    id = Column(Integer, primary_key=True, default=1)
    version = Column(Integer, nullable=False, default=0)
    applied_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


# Bump this whenever a new migration is added to _apply_schema_migrations().
# init_db() will refuse to start if the database is at a lower version after
# the migration pass completes (which means a migration failed silently).
CURRENT_SCHEMA_VERSION = 6  # v5.0=4, v5.1=5, v5.2/eyez=6


class PlatformSettings(Base):
    """Singleton — only id=1 ever exists."""
    __tablename__ = "platform_settings"
    id = Column(Integer, primary_key=True, default=1)
    logo_data = Column(LargeBinary, nullable=True)
    logo_mime = Column(String, nullable=True)
    system_name = Column(String, default="Mandate Verifier")
    primary_colour = Column(String, default="#111827")
    default_from_email = Column(String, nullable=True)
    email_signature = Column(Text, nullable=True)
    privacy_notice = Column(Text, default="Uploaded mandates are processed in memory and deleted immediately after verification. Reports are retained for 7 days then auto-deleted. Audio is sent to OpenAI for transcription; document text is sent to Anthropic for analysis. Personal data is processed lawfully under POPIA.")
    cost_voice_cents = Column(Integer, default=55)
    cost_ocr_cents = Column(Integer, default=30)
    cost_extraction_cents = Column(Integer, default=50)
    cost_railway_monthly_cents = Column(Integer, default=50000)
    max_mandates_per_file = Column(Integer, default=10)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


def _apply_schema_migrations():
    """Idempotent in-place schema migrations. Adds columns/tables that newer
    application code references but may not exist in older databases.

    Safe to call on every boot — uses IF NOT EXISTS everywhere. Postgres only;
    SQLite is used in tests and creates everything via Base.metadata anyway.
    """
    from sqlalchemy import text, inspect

    inspector = inspect(engine)
    if "companies" not in inspector.get_table_names():
        # Fresh database — Base.metadata.create_all will handle it
        return

    dialect = engine.dialect.name  # 'postgresql' or 'sqlite'
    if dialect != "postgresql":
        # SQLite: tests only, schema created via Base.metadata.create_all
        return

    # Cumulative migration — covers every column added since the original v1.0 schema.
    # Listed roughly in version order so the comments stay useful as the codebase ages.
    # All statements use IF NOT EXISTS — safe to re-run on already-migrated databases.
    statements = [
        # ── v3.x: MFA on users ─────────────────────────────────────────────
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS mfa_enabled BOOLEAN DEFAULT FALSE",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS mfa_secret_encrypted TEXT",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS mfa_backup_codes_encrypted TEXT",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS mfa_enrolled_at TIMESTAMP",
        "UPDATE users SET mfa_enabled = FALSE WHERE mfa_enabled IS NULL",

        # ── v4.x: company branding/billing additions ──────────────────────
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS deactivated_at TIMESTAMP",
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS monthly_capture_fee_cents INTEGER DEFAULT 0",
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS bill_capture_monthly BOOLEAN DEFAULT FALSE",

        # ── v5.2: self-serve signup + subscription billing ────────────────
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS industry VARCHAR",
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS company_size VARCHAR",
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS onboarded_via VARCHAR DEFAULT 'admin'",
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS email_verified_at TIMESTAMP",

        # ── v4.x: multi-mandate batch tracking on verifications ───────────
        "ALTER TABLE verifications ADD COLUMN IF NOT EXISTS batch_id VARCHAR",
        "ALTER TABLE verifications ADD COLUMN IF NOT EXISTS batch_position INTEGER",
        "ALTER TABLE verifications ADD COLUMN IF NOT EXISTS batch_size INTEGER",
        "ALTER TABLE verifications ADD COLUMN IF NOT EXISTS mandate_identifier VARCHAR",

        # ── v4.x: platform settings additions ─────────────────────────────
        "ALTER TABLE platform_settings ADD COLUMN IF NOT EXISTS max_mandates_per_file INTEGER DEFAULT 10",

        # ── v4.5: capture flow consent + audit fields ─────────────────────
        "ALTER TABLE capture_flows ADD COLUMN IF NOT EXISTS privacy_disclosure_text TEXT",
        "ALTER TABLE capture_flows ADD COLUMN IF NOT EXISTS mandate_authorisation_text TEXT",
        "ALTER TABLE capture_flows ADD COLUMN IF NOT EXISTS biometric_consent_already_obtained BOOLEAN DEFAULT FALSE",
        "ALTER TABLE capture_flows ADD COLUMN IF NOT EXISTS brand_logo_url VARCHAR",
        "ALTER TABLE capture_flows ADD COLUMN IF NOT EXISTS brand_primary_colour VARCHAR",
        "ALTER TABLE capture_flows ADD COLUMN IF NOT EXISTS brand_terms_text TEXT",

        # ── v4.5: capture events consent + audit chain fields ─────────────
        "ALTER TABLE capture_events ADD COLUMN IF NOT EXISTS privacy_disclosure_acknowledged BOOLEAN",
        "ALTER TABLE capture_events ADD COLUMN IF NOT EXISTS privacy_disclosure_text TEXT",
        "ALTER TABLE capture_events ADD COLUMN IF NOT EXISTS privacy_disclosure_at TIMESTAMP",
        "ALTER TABLE capture_events ADD COLUMN IF NOT EXISTS mandate_authorised BOOLEAN",
        "ALTER TABLE capture_events ADD COLUMN IF NOT EXISTS mandate_authorisation_text TEXT",
        "ALTER TABLE capture_events ADD COLUMN IF NOT EXISTS mandate_authorised_at TIMESTAMP",
        "ALTER TABLE capture_events ADD COLUMN IF NOT EXISTS biometric_consent_given BOOLEAN",
        "ALTER TABLE capture_events ADD COLUMN IF NOT EXISTS biometric_consent_text TEXT",
        "ALTER TABLE capture_events ADD COLUMN IF NOT EXISTS biometric_consent_at TIMESTAMP",
        "ALTER TABLE capture_events ADD COLUMN IF NOT EXISTS biometric_types_consented JSON",
        "ALTER TABLE capture_events ADD COLUMN IF NOT EXISTS audit_chain_hash VARCHAR",

        # ── v5.0: BYOK on companies ───────────────────────────────────────
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS billing_mode VARCHAR DEFAULT 'managed'",
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS saas_tier VARCHAR",
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS openai_api_key_encrypted TEXT",
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS anthropic_api_key_encrypted TEXT",
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS keys_set_at TIMESTAMP",
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS keys_last_tested_at TIMESTAMP",
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS keys_last_test_status VARCHAR",
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS keys_last_test_detail TEXT",
        # ── v5.1: BYOK is now the only mode. Migrate any existing 'managed' rows.
        "UPDATE companies SET billing_mode = 'byok' WHERE billing_mode = 'managed' OR billing_mode IS NULL",
        # ── v5.1.6: Per-company feature flags (R-Tech-controlled).
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS capture_enabled BOOLEAN DEFAULT FALSE NOT NULL",
    ]

    # Each statement gets its own connection + transaction. If one fails (e.g. the
    # parent table doesn't exist on a very old DB), it doesn't poison the rest.
    success = 0
    skipped = 0
    for stmt in statements:
        try:
            with engine.begin() as conn:  # auto-commit on success, rollback on exception
                conn.execute(text(stmt))
            success += 1
        except Exception as e:
            # Most failures here are benign:
            #   - "column already exists" → fine, IF NOT EXISTS in Postgres handles this but some versions warn
            #   - "relation does not exist" → table doesn't exist yet, will be created by Base.metadata
            #   - "syntax error near IF NOT EXISTS" → very old Postgres, can't help
            skipped += 1
            print(f"[migration] skip: {stmt[:60]}... → {str(e)[:120]}")
    print(f"[migration] {success} statements applied, {skipped} skipped")


def init_db():
    # First, ensure new tables (e.g. APIKeyAuditLog, SchemaVersion) are created
    Base.metadata.create_all(bind=engine)
    # Then, apply in-place migrations for new columns on existing tables
    _apply_schema_migrations()
    # Finally, ensure singleton rows exist + verify schema version
    db = SessionLocal()
    try:
        if not db.query(PlatformSettings).filter(PlatformSettings.id == 1).first():
            db.add(PlatformSettings(id=1)); db.commit()

        sv = db.query(SchemaVersion).filter(SchemaVersion.id == 1).first()
        if not sv:
            sv = SchemaVersion(id=1, version=CURRENT_SCHEMA_VERSION)
            db.add(sv); db.commit()
        elif sv.version < CURRENT_SCHEMA_VERSION:
            # Migrations just ran — record the new version
            sv.version = CURRENT_SCHEMA_VERSION
            db.commit()
        elif sv.version > CURRENT_SCHEMA_VERSION:
            # Database is newer than code — refuse to start to avoid silent corruption
            raise RuntimeError(
                f"Database schema version ({sv.version}) is newer than this code expects "
                f"({CURRENT_SCHEMA_VERSION}). Deploy the matching application version or "
                f"roll back the database."
            )
    finally:
        db.close()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
