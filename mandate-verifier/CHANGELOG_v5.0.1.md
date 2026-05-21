# Mandate Verifier v5.0.1 — Customer-managed BYOK keys

## What changed from v5.0

In v5.0, BYOK keys could only be managed by **R-Tech super-admins** through the AdminCompanies page. That meant the customer had to send their OpenAI and Anthropic keys to R-Tech (over email or whatever channel) for R-Tech to enter them — which is bad practice for credentials of that sensitivity.

v5.0.1 fixes this. **Customers can now add and rotate their own keys** in the platform via a new "API Keys" tab, without R-Tech ever seeing the keys in transit.

## What's new

### New customer-facing "API Keys" page

A new page at `/apikeys` accessible from the top nav for any user with admin role (`company_admin` or `super_admin`):

- **Empty state**: 3-step guided setup walking the customer through getting keys from OpenAI and Anthropic, with direct links to each provider's keys page
- **Configured state**: shows masked keys, last-set timestamp, last-tested timestamp, test status — with rotate, test, and clear actions
- **Read-only for verifiers**: verifiers can see the page (and the setup status) but the inputs are disabled and the backend rejects PATCH from verifier role

### New backend endpoints

All operate on the **current user's company** (no company ID in the URL):

| Endpoint | Who | Purpose |
|---|---|---|
| `GET /account/keys` | Anyone in BYOK company | Masked key status |
| `PATCH /account/keys` | Company admin or super admin | Set or rotate keys |
| `POST /account/keys/test` | Company admin or super admin | Live test with both providers |
| `DELETE /account/keys?provider=…` | Company admin or super admin | Clear keys (selective or all) |
| `GET /account/keys/audit` | Company admin or super admin | View recent key activity |

### New audit log

A new `api_key_audit_log` table records every key event:
- Setting a key (`set_openai`, `set_anthropic`)
- Rotating a key (`rotate_openai`, `rotate_anthropic`)
- Clearing a key (`clear_openai`, `clear_anthropic`, `clear_all`)
- Testing keys (`tested`, plus the test result)

**Each record includes**: actor user ID, actor email (captured at the time so it survives user deletion), action, test result (if applicable), IP address, user agent (truncated to 500 chars), timestamp. **Never stores the key itself.**

Customers can review their own audit log via the "View audit log" button on the API Keys page.

### Better verification error messages

When a BYOK company tries to verify a mandate without keys configured, the error is now role-aware:

- **For company admins**: "Your company is in BYOK mode but has no API keys configured. Go to Account → API Keys to set up your OpenAI and Anthropic keys before running verifications."
- **For verifiers**: "Your company is in BYOK mode but has no API keys configured. Please ask your company admin to set up the OpenAI and Anthropic keys (Account → API Keys) before running verifications."

## Files changed

### New
- `backend/account_routes.py` — customer-facing key endpoints
- `frontend/src/AccountAPIKeys.js` — customer-facing key management page

### Modified
- `backend/database.py` — added `APIKeyAuditLog` model
- `backend/main.py` — register `account_router`, role-aware error in `_resolve_keys_for_user`
- `frontend/src/App.js` — add "API Keys" nav button (admins only) and route

### Unchanged from v5.0
The super-admin BYOK endpoints (`/admin/companies/{cid}/keys` etc.) still exist and work identically. They're useful for super-admins to set up a customer's keys during white-glove onboarding before the customer's admin user is invited.

## Onboarding flow now

The recommended flow for a new BYOK customer like RealPay:

1. **R-Tech super-admin** creates the company in admin: name, BYOK mode, tier, billing rates
2. **R-Tech super-admin** invites the customer's admin user via the existing invitation flow
3. **Customer's admin** logs in for the first time, sees a prompt to set up keys
4. **Customer's admin** goes to API Keys → follows the 3-step guided setup → enters their own OpenAI and Anthropic keys
5. **Customer's admin** clicks "Test connection" → both providers respond OK
6. **Customer's verifiers** can now run mandate verifications using the customer's own keys

R-Tech never sees the keys. They never travel via email. They go directly from the customer's browser session into encrypted storage in R-Tech's database.

## Security model

- Keys are encrypted at rest with Fernet (AES-128-CBC + HMAC-SHA256) using the platform's `ENCRYPTION_KEY` env var
- Plaintext keys are **never** returned by any API endpoint — only the masked form (e.g. `sk-tes...fXYZ`)
- Plaintext keys are never logged
- Format validation rejects keys that don't start with `sk-` (OpenAI) or `sk-ant-` (Anthropic) before storage to catch typos
- Every key change is recorded in the audit log with actor identity and source IP
- Verifier role is denied modify access at both the UI and API layer
- Switching between BYOK and managed modes preserves the encrypted keys but stops using them
- A user from one company cannot access another company's keys (enforced by `_get_my_company`)

## Migration

Apply `MIGRATION_v5.0.1.sql` once on production database after deploying the backend. The migration is cumulative and idempotent — safe to re-run, and includes both the v5.0 column changes and the v5.0.1 audit table.

## Test plan

1. Apply migration to production database
2. As super-admin, create a test BYOK company with `realpay-test` slug
3. As super-admin, invite a test user with company_admin role to that company
4. Accept the invitation, log in as the new admin
5. Click "API Keys" in the top nav → confirm 3-step setup is shown
6. Click the OpenAI link → opens platform.openai.com in new tab
7. Generate a real API key (or use a test key in dev)
8. Paste the key in the OpenAI field
9. Repeat for Anthropic
10. Click "Save keys" → confirm both keys are saved (masked display appears)
11. Click "Test connection" → both providers should respond OK with green status
12. Run a verification → should use the customer's keys (verify by checking the customer's OpenAI/Anthropic dashboards)
13. Click "View audit log" → should show set_openai, set_anthropic, tested events
14. As a verifier (different user in same company), confirm "API Keys" tab not visible (or shows read-only if accessed via URL)
15. As verifier, try to verify when keys are temporarily cleared → confirm friendly error message tells them to ask admin

## Tests passed (12/12)

- Company admin GET /account/keys works ✓
- Verifier GET /account/keys works (read-only) ✓
- Verifier blocked from PATCH /account/keys ✓
- Managed-company admin gets clear "switch to BYOK" error ✓
- Company admin set both keys via /account/keys ✓
- Keys masked in API response; plaintext never leaks ✓
- Audit log records set/rotate/test/clear events ✓
- Audit log entries contain no key material ✓
- Rotating an existing key logged as 'rotate' not 'set' ✓
- Selective key clearing (just OpenAI) works ✓
- Verifier without keys gets role-aware error message ✓
- Admin without keys gets action-oriented error message ✓
