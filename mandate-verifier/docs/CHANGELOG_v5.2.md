# Changelog — v5.2 (eyez ON YOU brand + self-serve signup)

This release reverses the long-standing "sales-led only" stance. The platform now has a public marketing front-door, a self-serve onboarding flow, and a card-on-file billing model. All existing tenants continue to work without changes.

## What's new

### Marketing front-door (`EyezMarketing.jsx`)
- Public landing page under the **eyez ON YOU** brand (black/cyan iris)
- 3-tier pricing display (Basic R5k / Growth R15k / Enterprise R50k)
- Embedded 2-step onboarding wizard (company → admin account)
- Inline card-on-file flow (no redirect — direct to processor tokenisation)
- Post-signup welcome page with deep-link into the existing `/login`

### Public signup endpoints
- `GET  /signup/plans` — plan catalog (used by marketing site)
- `POST /signup/check-email` — pre-flight uniqueness check
- `POST /signup/create` — creates company + first user + trialing subscription, returns JWT
- `POST /signup/payment` — tokenises card via Peach (stub or live), attaches to subscription
- `POST /signup/verify-email` — consumes one-time email-verification token

### Authed billing endpoints (for the customer's admin)
- `GET  /billing/subscription` — read subscription state
- `GET  /billing/payment-events` — payment history (auths, charges, failures)
- `POST /billing/replace-card` — swap out card on file
- `POST /billing/cancel` — cancel at period end
- `POST /billing/resume` — un-cancel

### Internal billing operations (super-admin)
- `POST /admin/billing/charge-now/{company_id}` — manual charge (rescue / test)
- `POST /admin/billing/run-monthly-cycle` — runs the billing cycle on-demand (cron-callable)

### Subscription gate
- New helper `gate_subscription(company, db)` raises `HTTPException(402)` for trial-expired / past-due / cancelled customers
- **Only activates for self-serve signups** — companies onboarded via admin or invitation are exempt (backwards-compatible)
- 5-day grace window after a failed charge before the gate blocks verifications

### Peach Payments integration (stub mode by default)
- `peach_stub.py` mimics the Peach Hosted Checkout + Server-to-Server APIs
- Deterministic test-card behaviour: last-4 `0002` declines, `0119` insufficient funds, `0127` pickup card, `0069` timeout, others succeed
- Live mode placeholders clearly marked — swap-in is ~20 lines of `httpx` once Peach onboarding completes
- Webhook signature verification stubbed (HMAC-SHA256 ready when live)

## Database

### New tables
- `subscriptions` — one per company. Plan, trial window, payment token, status (`trialing` / `active` / `past_due` / `cancelled` / `expired`)
- `payment_events` — every tokenise/auth/charge/refund attempt. Never deleted. The source of truth for reconciliation against Peach.
- `email_verification_tokens` — one-time signup confirmation links (SHA-256 hashed, 72h TTL)
- `signup_audit` — public-signup funnel audit (IP, UA, plan, stage, success/failure)

### New columns on `companies`
- `industry` (collected at signup)
- `company_size` (collected at signup)
- `onboarded_via` (`signup` | `admin` | `invitation`)
- `email_verified_at`

### Migration
- `MIGRATION_v5.2.sql` — idempotent, safe to re-run. Apply once on production after deploying the backend.

## Security

- Card PAN and CVC **never** persisted by us — tokenised by Peach (or stub equivalent), only `card_brand` + `card_bin` + `card_last4` stored
- Subscription payment tokens stored alongside subscription, not company — keeps the existing BYOK API key encryption surface untouched
- Email verification tokens stored as SHA-256 hashes (same pattern as `PasswordResetToken` from v5.1.1)
- Every payment attempt — success OR failure — logged with IP, user-agent, processor reference, result code
- Signup endpoint logs failed-duplicate attempts to `signup_audit` for funnel analytics + abuse detection
- Signup creates `role='company_admin'` only — no public path to create a `super_admin`
- All billing-mutation endpoints (`replace-card`, `cancel`, `resume`) require `company_admin` or `super_admin`

## Pricing model

| Plan | Monthly | Voice | PDF | Capture | Users |
|---|---|---|---|---|---|
| Basic | R5,000 | R0.50 | R0.30 | Add-on | 3 |
| Growth | R15,000 | R0.50 | R0.30 | Included | 15 |
| Enterprise | R50,000 | R0.50 | R0.30 | Included | Unlimited |

All plans BYOK — customer brings their own OpenAI + Anthropic keys (unchanged from v5.1). 14-day free trial on all plans, R1 card authorisation at signup (refunded by Peach on completion of trial).

## Files changed

### New
- `backend/peach_stub.py`
- `backend/database_eyez.py`
- `backend/signup_routes.py`
- `backend/MIGRATION_v5.2.sql`
- `frontend/src/EyezMarketing.jsx`
- `docs/INTEGRATION_GUIDE.md`

### Modified (small, see INTEGRATION_GUIDE.md for exact diffs)
- `backend/database.py` — 4 columns added to `Company`, 4 migration statements added to `_apply_schema_migrations`
- `backend/main.py` — register `signup_router`, import `database_eyez`, call `gate_subscription` before verifications
- `frontend/src/index.js` — route `/` to `EyezMarketing`, everything else to existing `App`

### Unchanged
- All v5.1 BYOK key management code
- All existing admin / verifier / capture flows
- All existing tests

## Backwards compatibility

- Companies created before v5.2 have no `Subscription` row — the gate falls open for them
- `onboarded_via` defaults to `'admin'` for existing rows via the migration
- The admin "Create Company" flow in `AdminCompanies.js` is unchanged — super-admins can still onboard customers manually
- No existing endpoint signatures changed
- No existing database columns dropped or renamed

## Environment variables

### Required (no change if already set in v5.1)
- `DATABASE_URL`
- `JWT_SECRET`
- `ENCRYPTION_KEY`

### New
- `PEACH_MODE` — `stub` (default) or `live`
- `EYEZ_PUBLIC_BASE_URL` — used in email verification links (optional in stub mode)

### Live mode only
- `PEACH_ENTITY_ID`
- `PEACH_ACCESS_TOKEN`
- `PEACH_BASE_URL`
- `PEACH_WEBHOOK_SECRET`
- `PEACH_RETURN_URL`

### Dev only
- `EYEZ_DEV_RETURN_TOKEN=1` — returns email-verification token in signup response (so you can test verify without email integration). **Never set in production.**

## Test plan

See `INTEGRATION_GUIDE.md` § 6 for the full smoke test sequence.

## What's NOT in this release

- Real transactional email (only token generation — wire SendGrid/Postmark separately)
- Cron scheduling for monthly billing cycle (manual or external cron for now)
- Customer-facing billing UI inside the existing admin app (`AdminBilling.js` to follow)
- 3-D Secure flow (Peach handles this when live; we redirect to hosted checkout)
- Proration on mid-cycle plan changes
- Refund endpoints (use Peach dashboard for now)

These slot on top of the v5.2 foundation without breaking changes.
