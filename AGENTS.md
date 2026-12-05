# Headbop development contract

- Use one Uvicorn worker and one local media instance. Preserve v1/v2 XML import/export, smart brush, manual controls and `/api/health`.
- Read `docs/ARCHITECTURE.md`, `docs/PRODUCTION.md` and `docs/COMMERCE.md` before changing commercial flows.
- Production always requires Supabase Postgres and a stable privacy key. Never add a production mock payment, client entitlement flag or SQLite fallback.
- Every full MP4 route (including inline/range requests) and XML export requires a current backend license. Preview files are separate, short and watermarked.
- Reserve free usage atomically before scheduling. Charge only after validated output and persistence. Errors/cancellation release the reservation; abandoned reservations expire without charge.
- Authenticate Cakto on the raw request body before parsing. Persist only minimal inbox metadata, then reconcile using the official read-only order API. Never log tokens, full payment payloads or email codes.
- Supabase runtime uses `headbop_server`, private schema, TLS verification and forced RLS. Migration owner credentials do not belong in the app.
- Session/project ownership cannot come from JSON or XML. Returning purchase access grants a license to the verified current identity; it does not transfer somebody else's projects.
- Do not trust arbitrary forwarded headers. Keep `--no-proxy-headers`, configure exact ingress networks and test spoofed chains.
- Python dependencies: `requirements.lock` for checks, `requirements-runtime.lock` for Docker. Keep both synchronized with `pyproject.toml` and audit the runtime lock.
- Checks: `ruff check .`, `pytest -q`, the three existing browser scripts and `scripts/commerce_browser_test.py`. Run DB integration tests with `HEADBOP_TEST_DB_URL` pointing at a disposable migrated database. They delete application tables in that database.
- Run the container commercial smoke after Docker changes. Never target a real Supabase project with test cleanup.
- Browser assertions must cover keyboard focus, closing the payment dialog, mobile overflow and preserved projects. Never disable backend authorization to fix a UI test.
- New commercial text is currently Portuguese/English; the existing editor keeps all eight locales. Do not imply additional output formats or fabricated testimonials.
- Update the production report with actual evidence and external blockers. A passing local suite does not validate Cakto credentials, SMTP deliverability, Render ingress, capacity or legal details.
- Landing sample media is licensed separately; preserve `docs/ASSET_CREDITS.md` and its visible photo credit. Use the real renderer for demo output; do not simulate playback time.
- Operator preflight must stay opt-in, bounded and separate from entitlement. Never log provider payloads. A real diagnostic email needs explicit authorization and a durable at-most-once reservation; never retry an ambiguous result automatically.
- Current checkout total is R$ 15.99 (R$ 15.00 base + R$ 0.99 buyer service fee). Verify official order baseAmount/amount and persist the total; never blindly change the Cakto product base to the advertised total.

- Render scheduling: one active plus at most three waiting; server-derived premium priority, aging after two render budgets. Recheck paid quality and full render entitlement when dequeuing. Keep request/reservation budgets synchronized.

- Analytics must never grant premium, create guest identities on public visits, persist raw IP/URL/referrer/user email, or wake the server on a timer. Admin data requires a live session and server-side OTP grant; keep codes session-bound, one-use, hashed and rate limited. Run scripts/analytics_browser_test.py and disposable Postgres tests for changes.

- Audio clip form fields must be validated before native work, with FFmpeg seek/duration bounded and decoded output checked. Preserve full-file upload limit, network-protocol whitelist and XML duration contract. Queue offers must not bypass capacity or promise immediate admission.
