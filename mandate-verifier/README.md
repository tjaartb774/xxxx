# eyez ON YOU — v5.2 patch package

Self-serve signup + Peach billing on top of the existing Mandate Verifier.

## What's inside

```
eyez-v5.2/
├── README.md                      ← you are here
├── backend/
│   ├── peach_stub.py              ← mock Peach Payments client
│   ├── database_eyez.py           ← new SQLAlchemy models
│   ├── signup_routes.py           ← public signup + billing endpoints
│   └── MIGRATION_v5.2.sql         ← Postgres migration (idempotent)
├── frontend/
│   └── src/
│       └── EyezMarketing.jsx      ← marketing site + onboarding + payment
└── docs/
    ├── INTEGRATION_GUIDE.md       ← drop-in instructions
    └── CHANGELOG_v5.2.md          ← release notes
```

## Quickstart

1. Copy `backend/*` into your repo's `backend/` directory
2. Copy `frontend/src/EyezMarketing.jsx` into your repo's `frontend/src/` directory
3. Follow the 7 short patches in `docs/INTEGRATION_GUIDE.md`
4. Apply `backend/MIGRATION_v5.2.sql` to your Postgres database
5. Deploy — `PEACH_MODE=stub` is the default, no Peach account needed

## What you get

- Public marketing landing page under the eyez ON YOU brand
- Self-serve onboarding (company → admin → card on file)
- 14-day free trial gated on first card auth
- Stubbed Peach Payments processor with deterministic test-card behaviour
- All existing tenants continue to work without changes

## Going live with Peach

When Peach onboarding completes, set `PEACH_MODE=live` and implement the two `_live_*` functions in `peach_stub.py` (clearly marked, ~20 lines of `httpx`). Everything else stays the same.

## Backwards compatibility

- Existing companies (created via admin or invitation) are exempt from the subscription gate
- Existing endpoints unchanged
- No existing database columns dropped or renamed
- All v5.1 BYOK key management is untouched

See `docs/CHANGELOG_v5.2.md` for the full breakdown.
