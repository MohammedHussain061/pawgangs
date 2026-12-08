# Pawgangs — Password Reset Email Logo & Duplicate Delivery Audit

**Date:** 2026-12-08
**Repository:** `D:\Furrever`
**Branch:** `auth-checkout`

---

## 1. Root Cause of the Logo Mismatch (Part 1)
1. **Unconfigured `EMAIL_PAW_BADGE_URL` falls back to HTML-table paw approximation:**
   - In `backend/app/modules/email/templates.py` (`_resolve_https_badge_url()` / `_render_paw_badge()`), `EMAIL_PAW_BADGE_URL` is currently unset (`None` / `""`), because no public HTTPS asset host is configured to serve `backend/app/modules/email/assets/pawgangs-paw-badge.png`.
   - As a result, emails render the nested HTML-table fallback (`4px`/`5px`/`14px` `&nbsp;` cells with `border-radius:999px`) instead of the PNG badge artwork (`pawgangs-paw-badge.png` / `pawgangs-logo-ref1.png`).
   - Inline CID PNG attachments (`multipart/related`) were intentionally removed after controlled Gmail testing on Dec 6 showed `multipart/related` CID attachments correlated with failed Gmail delivery, whereas `multipart/alternative` (`text/plain` + `text/html`) delivered reliably.
2. **Dark-mode color-scheme hints were missing from `<head>`:**
   - `_render_email_shell()` lacked `<meta name="color-scheme" content="light only">`, `<meta name="supported-color-schemes" content="light only">`, and `:root{color-scheme:light only;supported-color-schemes:light only;}`, allowing supporting dark-mode clients to invert `#F7EBD3`, `#F8B897`, and `#252E7A`.
   - *Client limitation:* Gmail's forced dark-mode inverter may still invert CSS `background-color` on HTML-table shapes even with `color-scheme: light only`; hosting `pawgangs-paw-badge.png` on a verified `https://` URL via `EMAIL_PAW_BADGE_URL` is required for pixel-exact, dark-mode-safe PNG rendering without reintroducing CID attachments.

## 2. Exact Files Changed for the Logo Correction
- `backend/app/modules/email/templates.py` (`_render_email_shell`): Added `<meta name="color-scheme" content="light only">`, `<meta name="supported-color-schemes" content="light only">`, and `<style>:root{color-scheme:light only;supported-color-schemes:light only;}</style>`.
- `backend/tests/unit/test_email_provider.py` (`test_all_transactional_templates_share_unified_two_tier_header`): Added assertions for the light-mode color-scheme meta tags and CSS rule.

## 3. Root Cause of Repeated / Delayed Emails (Part 2)
- **Origin:** **Gmail post-acceptance delivery latency (external to the application)** — no application-side duplicate-send bug was found across frontend, API, auth service, SMTP provider, worker, or Docker lifecycle:
  - **Frontend (`frontend-upstream/src/components/auth/SignInPage.tsx`, `src/lib/api/client.ts`):** `handleForgot()` guards double-clicks with `inFlightRef.current` and `ApiClient` explicitly skips auto-retry/refresh on `/auth/password/forgot`.
  - **API & Worker Startup / Health (`backend/app/main.py`):** `lifespan()` and `/health` send zero emails. `furrever-api-1` startup (`2026-12-08 09:31:30Z`), `furrever-worker-1` startup (`2026-12-08 09:31:30Z`), and `pawgangs-cloud-api-1` startup (`2026-12-08 09:27:40Z`) triggered zero password-reset emails.
  - **Dual-API separation (`compose.cloud.yaml`):** `pawgangs-cloud-api-1` (`127.0.0.1:8001->8000`) is configured with `SMTP_HOST=mailpit`, `SMTP_PORT=1025` (Mailpit `total=0`), and its logs show zero `/password/forgot` requests. `furrever-api-1` (`0.0.0.0:8000->8000`) logged a single `SMTP: Email accepted by smtp.gmail.com:587 for mdaaqil2006@gmail.com` for the single `POST /api/v1/auth/password/forgot` request at `2026-12-08 09:31:57Z`.
  - **Auth service (`backend/app/modules/auth/services.py`):** Enforces Redis rate limits (`5` requests / 15 min per IP, `3` requests / 15 min per email), revokes prior active challenges, creates 1 challenge, and invokes `send_password_reset_email()` once.
  - **SMTP provider (`backend/app/modules/email/provider.py`):** `SmtpEmailProvider._send_sync()` submits once with zero retry loops.
  - **Worker (`backend/app/modules/notifications/services.py`):** `NotificationOutbox` handles only `scan_alert_*` tasks, never password-reset emails.
- Because no application duplicate-send defect exists, no speculative changes were made to auth, rate limits, SMTP provider, or worker logic.

## 4. Exact Files Changed for Email Behaviour Verification
- `backend/tests/unit/test_auth_and_scan_notifications.py`: Added `test_password_reset_lifecycle_no_unwanted_emails_on_startup_health_and_single_request` verifying startup, restart, `/health`, single reset request, subsequent request, and provider-failure handling.

## 5. Tests Executed & Actual Results
- `pytest tests/unit/test_email_provider.py tests/unit/test_auth_and_scan_notifications.py -v` (`DB_SSL_MODE=disable`): **38 passed in 122.93s** (0 failed, 0 skipped, 1 Starlette `httpx` deprecation warning).
- `python -m ruff check app/modules/email/templates.py tests/unit/test_email_provider.py tests/unit/test_auth_and_scan_notifications.py`: `0` issues in `app/modules/email/templates.py` and `tests/unit/test_email_provider.py`; 4 pre-existing import-sorting/unused-import items in `tests/unit/test_auth_and_scan_notifications.py` (lines 3, 16, 406, 511; 0 issues in the newly added test).
- `python -m compileall -q app/modules/email/templates.py`: **Passed** (exit `0`).

## 6. Before / After Behaviour
- **Before:** Password-reset HTML omitted `color-scheme: light only` meta/CSS hints; no automated lifecycle test verified startup/restart/health non-emission alongside `request_password_reset`.
- **After:** All 4 transactional templates include `color-scheme: light only` hints; regression tests verify 0 reset emails on startup/restart/health and 1 send per `request_password_reset` call. Existing MIME (`multipart/alternative` -> `text/plain` + `text/html`, no CID) and rate limits (`5`/15m IP, `3`/15m email) are unchanged.

## 7. Remaining Risks & Manual Verification Steps
1. To replace the HTML-table fallback paw with the exact `pawgangs-paw-badge.png` artwork (and make the badge immune to Gmail CSS dark-mode inversion), host `backend/app/modules/email/assets/pawgangs-paw-badge.png` on a verified public `https://` URL and set `EMAIL_PAW_BADGE_URL`.
2. Existing Docker containers (`furrever-api-1`, `furrever-worker-1`, `pawgangs-cloud-api-1`) were **not** stopped, deleted, or recreated per safety rule 8; rebuild `api` when ready to include the `color-scheme` `<head>` hint in container images.

## 8. Safety Confirmation
- No database migrations, schema changes, production deployments, real email sends, container restarts/deletions, or unrelated module rewrites were performed.
