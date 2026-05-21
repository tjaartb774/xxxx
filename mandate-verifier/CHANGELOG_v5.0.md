# Mandate Verifier v5.0 — BYOK SaaS Mode

## What's new

A new billing mode lets customers like RealPay run the platform with **their own OpenAI and Anthropic API keys**. R-Tech bills a monthly SaaS subscription plus a small per-mandate orchestration fee instead of marking up AI costs.

### Two modes per company

| Mode | Who holds AI keys | R-Tech billing | Customer profile |
|---|---|---|---|
| **Managed** (default; existing customers) | R-Tech | Per-mandate at full rate (R5 voice, R3 PDF) | Smaller volume, doesn't want compliance complexity |
| **BYOK SaaS** (new) | Customer | Monthly subscription + small per-mandate orchestration fee (e.g. R0.50) | Larger volume customers who want their own data flow |

Both modes coexist: the codebase looks at each company's `billing_mode` and routes verification calls accordingly. No fork.

## Compliance benefits of BYOK

When the customer holds their own AI keys, R-Tech is **no longer the entity passing data to the AI sub-processors** — the customer is. This means:

- The customer contracts directly with OpenAI and Anthropic
- R-Tech's POPIA Operator Agreement no longer needs to list OpenAI and Anthropic as sub-operators for that customer
- The customer can argue a stronger POPIA section 72 cross-border transfer position
- R-Tech is purely a software vendor for that customer, not an AI sub-processor

This is genuinely a stronger compliance position and is what enterprises typically prefer.

## What changed (technical)

### Backend

**New file:**
- `byok.py` — encryption helpers, key validation, format check, provider test calls

**Database migration (`MIGRATION_v5.0.sql`):**
- `companies.billing_mode` (string, `'managed'` or `'byok'`, default `'managed'`)
- `companies.saas_tier` (display-only label: basic/growth/enterprise)
- `companies.openai_api_key_encrypted` (text, Fernet-encrypted)
- `companies.anthropic_api_key_encrypted` (text, Fernet-encrypted)
- `companies.keys_set_at`, `keys_last_tested_at`, `keys_last_test_status`, `keys_last_test_detail`

**Refactored to accept optional `api_key` parameter:**
- `extract.extract_mandate_fields()`
- `extract.detect_mandate_count()`
- `extract.split_into_mandates()`
- `extract.generate_requirements_from_doc()`
- `transcribe.transcribe_audio()`
- `pdf_extract.extract_from_pdf()`
- `pdf_extract._claude_vision_ocr()`

When `api_key` is `None`, falls back to environment variables (managed mode). When it's provided (BYOK mode), uses that key.

**New endpoints:**
- `GET  /admin/companies/{id}/keys` — masked status of stored keys
- `PATCH /admin/companies/{id}/keys` — set or rotate one or both keys (Fernet-encrypted before storage)
- `POST /admin/companies/{id}/keys/test` — verify keys work via test calls (cost ~$0.0001)
- `DELETE /admin/companies/{id}/keys?provider=openai|anthropic|all` — clear keys

**Modified endpoints:**
- `POST /admin/companies` and `PATCH /admin/companies/{id}` accept `billing_mode` and `saas_tier`
- `GET /admin/companies` returns `billing_mode`, `saas_tier`, `has_openai_key`, `has_anthropic_key`, `keys_*` status fields

### Frontend

**Modified:**
- `AdminCompanies.js` — adds Billing Mode picker (Managed vs BYOK SaaS), Mode column in the table, "Keys" action button for BYOK companies, and the embedded `CompanyKeysPanel` for key management

**No new files.** The keys management UI is embedded in `AdminCompanies.js` as a sub-component and triggered from the table action.

## Security

- **Keys encrypted at rest** with Fernet (AES-128-CBC + HMAC-SHA256) using the existing `ENCRYPTION_KEY` env var
- **Plaintext keys never returned by the API** — only masked form (e.g. `sk-tes...fXYZ`)
- **Plaintext keys never logged** — `byok.py` uses no logging on the keys themselves
- **Format validation** (`sk-` prefix for OpenAI, `sk-ant-` for Anthropic) before storage to catch typos
- **Live test calls** verify keys actually work (OpenAI list-models, Anthropic 1-token completion)
- **Role-based access** — only super-admin and the company's own company-admin can view/modify the keys; verifier role denied
- **Switching modes preserves keys** — flipping from BYOK → managed retains the encrypted keys but stops using them; flipping back resumes use without re-entering

## Pricing model for BYOK customers

The recommended setup (configurable per company in admin):

| Line item | BYOK | Managed |
|---|---|---|
| Monthly subscription | R5,000 / R15,000 / R50,000 (basic/growth/enterprise) | typically off |
| Per voice mandate | R0.50 (orchestration only) | R5.00 |
| Per PDF mandate | R0.30 (orchestration only) | R3.00 |
| AI API costs | Customer pays OpenAI + Anthropic directly | Bundled into per-mandate fee |

The `saas_tier` field is **display-only** — it's a label for sales reporting and invoicing reference. The platform does not enforce mandate quotas per tier in this release. (Quotas can be added later if needed.)

## Sales-led signup

Per the design decision, no self-serve signup is included. To onboard a new BYOK customer:

1. Super-admin creates company in admin: name, billing mode = BYOK, tier
2. Super-admin sets billing rates: monthly subscription on, orchestration per-mandate small
3. Super-admin clicks "Keys" → enters customer's OpenAI and Anthropic keys (received from customer over secure channel) → "Save keys" → "Test connection"
4. Super-admin invites the customer's company-admin user via existing invitation flow
5. Customer's company-admin logs in, sees their company in the platform, can rotate their own keys via "Keys" tab on their company

## Test plan after deploy

1. Apply `MIGRATION_v5.0.sql` to production database
2. Verify existing companies still work — they all default to `billing_mode='managed'`, no behaviour change
3. Create a test BYOK company in admin
4. Try to run a verification before keys are set → should fail with clear "BYOK company has no API keys configured" error
5. Add OpenAI + Anthropic keys via the Keys panel
6. Click "Test connection" → both should succeed with live call confirmation
7. Run a voice + PDF verification → should use the BYOK keys (verify by checking your OpenAI dashboard for usage on the customer's account, not yours)
8. Switch the company to managed mode → verifications use R-Tech env keys again
9. Switch back to BYOK → verifications use stored encrypted keys again

## Backwards compatibility

- All existing companies default to `billing_mode='managed'` after migration
- All existing verification flows continue to work unchanged for managed companies
- The `_resolve_keys_for_user` helper falls back to env vars when company is null (super-admin running tests)
- No existing tests broken; `extract.py` and `transcribe.py` accept the new parameter with a default of `None`

## What's NOT in this release

Deliberately excluded to keep scope tight:

- Self-service signup (sales-led only per design decision)
- Stripe / Paystack billing integration (manual invoicing continues)
- Mandate quota enforcement per tier
- Per-company SSO
- Automated key rotation
- Customer-facing AI usage dashboard (would help BYOK customers track their own spend, but customers can also just look at OpenAI/Anthropic dashboards directly)

These can be added in v5.1+ when there's demonstrated customer demand.
