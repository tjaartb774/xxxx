# eyez ON YOU — Integration Guide (v5.2)

Drop the contents of this package into your existing repo. Three things change in your code, and one SQL file gets applied to the database.

---

## 1. Database changes

### 1a. Run the SQL migration (Postgres production / staging)

```bash
psql $DATABASE_URL -f backend/MIGRATION_v5.2.sql
```

Idempotent — safe to re-run.

### 1b. Merge `database_eyez.py` into `database.py`

The new file `backend/database_eyez.py` defines four new SQLAlchemy models:

- `Subscription`
- `PaymentEvent`
- `EmailVerificationToken`
- `SignupAudit`

**Pick one option:**

**Option A (recommended) — keep them in a separate file.** The signup routes already do `from database_eyez import ...`. Just drop `database_eyez.py` next to `database.py` and you're done.

**Option B — inline them.** Open `database.py`, paste the four class definitions in (skip the `from database import Base` import, since you're already in that file), then delete `database_eyez.py`. Update `signup_routes.py` to import from `database` instead.

### 1c. Add 4 columns to the `Company` model

In `backend/database.py`, find the `Company` class and add these columns (anywhere among the existing columns is fine; they're additive):

```python
    # eyez v5.2 — self-serve signup metadata
    industry = Column(String, nullable=True)
    company_size = Column(String, nullable=True)
    onboarded_via = Column(String, default="admin")  # "signup" | "admin" | "invitation"
    email_verified_at = Column(DateTime, nullable=True)
```

### 1d. Add the v5.2 statements to `_apply_schema_migrations`

In `database.py`, find the `_apply_schema_migrations` function and append these statements to the `statements = [ ... ]` list (keep them with the other `ALTER TABLE companies ADD COLUMN IF NOT EXISTS` entries):

```python
        # ── v5.2: self-serve signup + subscription billing ────────────────
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS industry VARCHAR",
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS company_size VARCHAR",
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS onboarded_via VARCHAR DEFAULT 'admin'",
        "ALTER TABLE companies ADD COLUMN IF NOT EXISTS email_verified_at TIMESTAMP",
```

You do NOT need to add ALTER statements for the four new tables — SQLAlchemy's `Base.metadata.create_all(engine)` in your existing `init_db()` handles those automatically once their models are imported.

---

## 2. Wire the router in `main.py`

At the top of `backend/main.py`, with the other router imports:

```python
from signup_routes import router as signup_router
```

In the router-registration block (where you have `app.include_router(auth_router)` etc.), add:

```python
app.include_router(signup_router)
```

### 2a. (Optional but recommended) Gate verifications on subscription status

Find where verifications are kicked off in `main.py` — the `/verify/voice` and `/verify/pdf` endpoints. Right after you've resolved `user.company`, add one line:

```python
from signup_routes import gate_subscription
# ...
gate_subscription(user.company, db)  # raises 402 if trial expired / past due
```

This only affects companies that signed up via the public form. Existing companies created by super-admin via the legacy invite flow are exempt (the gate falls open when no Subscription row exists).

### 2b. Make sure `database_eyez` models are imported before `init_db()`

In `main.py`, near where you import database stuff, add:

```python
import database_eyez  # noqa: F401 — registers Subscription/PaymentEvent/EmailVerificationToken/SignupAudit on Base.metadata
```

Without this, `Base.metadata.create_all` won't know about the new tables on a fresh DB.

---

## 3. Front-end

### 3a. Copy `EyezMarketing.jsx` into `frontend/src/`

This is the marketing landing page + onboarding + payment flow. It calls the new backend endpoints over the same axios pattern used elsewhere.

### 3b. Mount it at `/`

In `frontend/src/index.js` (or wherever your top-level routing lives), route the unauthenticated `/` to `EyezMarketing` and route `/app` (or `/login`) to the existing `App`. Example:

```jsx
import EyezMarketing from './EyezMarketing';
import App from './App';

const path = window.location.pathname;
if (path === '/' || path.startsWith('/signup')) {
  ReactDOM.createRoot(document.getElementById('root')).render(<EyezMarketing />);
} else {
  ReactDOM.createRoot(document.getElementById('root')).render(<App />);
}
```

Or if you use `react-router-dom`, wrap them with `<Routes>` accordingly.

### 3c. Set the API base URL

`EyezMarketing.jsx` reads `process.env.REACT_APP_API_URL` like the rest of your frontend. No new env vars needed.

---

## 4. Environment variables (backend)

Add to your Railway service env:

```
PEACH_MODE=stub
```

This is the default — the stub processor returns realistic responses without touching a real Peach account. To switch to live once Peach onboarding is complete:

```
PEACH_MODE=live
PEACH_ENTITY_ID=...
PEACH_ACCESS_TOKEN=Bearer ...
PEACH_BASE_URL=https://card.peachpayments.com
PEACH_WEBHOOK_SECRET=...
PEACH_RETURN_URL=https://eyez.example.com/billing/peach-return
```

You'll also need to implement the two `_live_*` functions in `peach_stub.py` (clearly marked, ~20 lines of httpx).

Optional dev-mode flag:

```
EYEZ_DEV_RETURN_TOKEN=1
```

When set, `/signup/create` returns the raw email-verification token in the response so you can test the verify flow without an email integration. **Never set in production.**

---

## 5. Stub card behaviour (for QA / demos)

The stub processor recognises these last-4s and returns deterministic failures so you can exercise the error UI:

| Card last 4 | Behaviour                |
|-------------|--------------------------|
| `0002`      | Generic decline          |
| `0004`      | Generic decline          |
| `0119`      | Insufficient funds       |
| `0127`      | Pickup card (fraud)      |
| `0069`      | Gateway timeout          |
| anything else with valid Luhn | Success    |
| anything with invalid Luhn    | Invalid card number |

The default test number `4242 4242 4242 4242` passes Luhn → success.

---

## 6. Smoke test plan

After deploy, run these in order. All should return 200 unless noted.

1. `GET /signup/plans` → returns three plans
2. `POST /signup/check-email` with a fresh email → `email_available: true`
3. `POST /signup/create` with a fresh email/company → returns `access_token` and 14-day trial dates
4. `POST /signup/payment` with `Authorization: Bearer <token>` and `4242 4242 4242 4242` → `success: true`
5. `POST /signup/payment` with last-4 `0002` → returns 200 with `success: false`, audit recorded
6. `GET /billing/subscription` → shows trial active, card on file
7. Sign in to the existing app at `/login` with the new admin credentials → works
8. `POST /admin/billing/charge-now/{company_id}` as super-admin → charges through, status flips to "active"
9. `POST /admin/billing/run-monthly-cycle` as super-admin → processes any due subscriptions

---

## 7. What's NOT in this release

Deliberately out of scope to keep the patch minimal:

- Real email sending (the welcome email contains a token but no transactional email is sent — wire SendGrid/Postmark/Mailgun separately to `/signup/verify-email` link generation)
- Cron scheduling for the monthly billing cycle (call `POST /admin/billing/run-monthly-cycle` from Railway cron or a GitHub Action at 02:00 SAST daily)
- Customer-facing billing UI in the admin app (use `/billing/subscription` from `EyezMarketing.jsx` or build an `AdminBilling.js` next — endpoint is ready)
- 3-D Secure flow for SA-issued cards (Peach handles this in their hosted checkout; we'd switch from the inline form to a redirect when going live)
- Proration on plan changes (no plan-change endpoint yet)
- Multiple cards per subscription
- Refund endpoints

All of these can be added on top of the v5.2 foundation without breaking changes.

---

## Files in this package

| Path | What it is |
|---|---|
| `backend/peach_stub.py` | Mock Peach Payments client (live mode unimplemented) |
| `backend/database_eyez.py` | New SQLAlchemy models (Subscription, PaymentEvent, EmailVerificationToken, SignupAudit) |
| `backend/signup_routes.py` | All public signup + authed billing endpoints |
| `backend/MIGRATION_v5.2.sql` | Postgres migration (idempotent) |
| `frontend/src/EyezMarketing.jsx` | Marketing site + onboarding + payment flow |
| `docs/INTEGRATION_GUIDE.md` | This file |
| `docs/CHANGELOG_v5.2.md` | Release notes |
