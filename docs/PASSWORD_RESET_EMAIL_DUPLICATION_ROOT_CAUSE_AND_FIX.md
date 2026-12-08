# Pawgangs — Password Reset Email Duplication, Delivery Delay & Mailpit Removal Report

**Date:** 2026-12-08
**Repository:** `D:\Furrever`
**Branch:** `auth-checkout`

---

## 1. Executive Summary
- **Classification:** **External Gmail post-acceptance delivery delay** (not application-side duplicate sending, startup/restart triggers, or worker retries), combined with **missing SMTP observability (`Message-ID` / `Date` / correlation IDs)** and **hardcoded Mailpit fallback in `compose.cloud.yaml`**.
- **Key fixes implemented:**
  1. Added structured correlation logging (`correlation_id`, UTC `received_at`, `instance`, `provider`, `accepted`, `completed_at`) in `request_password_reset()` without exposing tokens, OTPs, passwords, or reset URLs.
  2. Added RFC 5322 `Date` and unique `Message-ID` headers in `_build_smtp_message()`, inspected `client.send_message(msg)`'s returned refusal dictionary so partial refusals raise `SMTPRecipientsRefused` and return `False`, and logged `message_id` on SMTP acceptance.
  3. Removed hardcoded `EMAIL_PROVIDER: smtp` / `SMTP_HOST: mailpit` / `SMTP_PORT: "1025"` from `compose.cloud.yaml`, required explicit `EMAIL_PROVIDER` for cloud Compose, rejected `mailpit` and unauthenticated local SMTP in `Settings.validate_production_ready()`, and blocked `"logging"` / `"in_memory"` / `"smtp"` / unkeyed `"sendgrid"` in `get_email_provider()` when `ENVIRONMENT == "production"`.

---

## 2. Confirmed Findings vs. Hypotheses

### Confirmed Findings
1. **No duplicate frontend submission (`frontend-upstream/src/components/auth/SignInPage.tsx`, `src/lib/api/client.ts`):**
   - `handleForgot()` guards with `inFlightRef.current` and disables the submit button while `isLoading` is true. `ApiClient` excludes `/auth/password/forgot` from auto-refresh/retry.
   - `frontend-upstream/src/lib/api/config.ts` defaults `VITE_API_BASE_URL` to `http://localhost:8000/api/v1` (Local API).
2. **No startup, restart, health-check, or worker-triggered reset emails (`backend/app/main.py`, `backend/app/modules/notifications/services.py`):**
   - `furrever-api-1` (`2026-12-08 09:31:30Z`), `furrever-worker-1` (`2026-12-08 09:31:30Z`), and `pawgangs-cloud-api-1` (`2026-12-08 09:27:40Z`) sent `0` emails on startup/restart.
   - `furrever-api-1` logged `1` `POST /api/v1/auth/password/forgot` -> `1` `SMTP: Email accepted by smtp.gmail.com:587 for mdaaqil2006@gmail.com` (`2026-12-08 09:31:57Z`).
   - `NotificationOutbox` handles only `scan_alert_*` tasks, never password-reset emails.
3. **One request = one service call = one SMTP send (`backend/app/modules/auth/services.py`, `backend/app/modules/email/provider.py`):**
   - Redis rate limits (`5`/15m per IP, `3`/15m per email) execute before DB lookup; `SmtpEmailProvider` performs `1` submission with `0` retry loops.
4. **Cloud Compose previously hardcoded Mailpit (`compose.cloud.yaml`):**
   - `compose.cloud.yaml` overrode `EMAIL_PROVIDER: smtp`, `SMTP_HOST: mailpit`, `SMTP_PORT: "1025"`, while `.env.cloud` had no `EMAIL_PROVIDER` configured.

### Likely Explanations & Unproven Hypotheses
- **Likely explanation for `6,795s` delayed arrival (`<6b1552b6.b712b607.f0918.9de4@mx.google.com>`):** Gmail post-acceptance outbound/inbound queueing delay on a prior request submitted via `smtp.gmail.com:587`.
- **Remaining evidence required:** Full `Received:` header hop timestamps from the delayed Gmail message and `pawgangs4@gmail.com` Sent folder timestamps (external to the codebase/logs).

---

## 3. Exact Code Changes
- `backend/app/modules/auth/services.py`: Added `correlation_id`, UTC `received_at`, `instance` (`socket.gethostname()`), suppression reason, `provider` name, and completion logging in `request_password_reset()`.
- `backend/app/modules/email/provider.py`: Added `Date` and `Message-ID` headers in `_build_smtp_message()`, checked `send_message()` return dict in `SmtpEmailProvider._send_sync()`, logged `message_id` on acceptance, and blocked dev sinks (`logging`, `in_memory`, `smtp`) and unkeyed `sendgrid` in `get_email_provider()` when `ENVIRONMENT == "production"`.
- `backend/app/core/config.py`: Updated `Settings.validate_production_ready()` to reject `SMTP_HOST="mailpit"` and `EMAIL_PROVIDER="smtp"` with empty/local hosts in production.
- `compose.cloud.yaml`: Removed `SMTP_HOST: mailpit` and `SMTP_PORT: "1025"` defaults; required `EMAIL_PROVIDER` (`${EMAIL_PROVIDER:?Set EMAIL_PROVIDER for cloud/production (Mailpit is disabled)}`) and forwarded `SENDGRID_*` settings.
- Regression tests added in `backend/tests/unit/test_email_provider.py`, `backend/tests/unit/test_config.py`, and `frontend-upstream/src/test/sign-in.reset-privacy.test.tsx`.

---

## 4. Test Commands & Actual Results
- **Backend Ruff & Compileall:**
  - `python -m ruff check app/core/config.py app/modules/email/provider.py tests/unit/test_email_provider.py tests/unit/test_config.py`: **All checks passed!**
  - `python -m compileall -q app`: **Passed** (exit `0`).
- **Backend Pytest (`tests/unit/test_email_provider.py`, `tests/unit/test_auth_and_scan_notifications.py`, `tests/unit/test_config.py`, `DB_SSL_MODE=disable`):** **58 passed in 276.24s** (0 failed, 0 skipped, 1 Starlette `httpx` deprecation warning).
- **Frontend Vitest & TypeScript:**
  - `npm test -- --run src/test/sign-in.reset-privacy.test.tsx`: **2 passed (2)**.
  - `npx tsc --noEmit`: **Passed** (exit `0`).
- **Cloud Compose Validation:**
  - `docker compose --env-file .env.cloud -f compose.yaml -f compose.cloud.yaml config --quiet`: Exited `1` with explicit blocker `required variable EMAIL_PROVIDER is missing a value: Set EMAIL_PROVIDER for cloud/production (Mailpit is disabled)`.

---

## 5. Production Readiness Blocker & Manual Verification Steps
- **Production Email Blocker:** `.env.cloud` does not yet configure `EMAIL_PROVIDER` (e.g. `sendgrid`) or `SENDGRID_API_KEY`. Production/cloud startup now fails closed rather than silently routing to Mailpit.
- **Safety Confirmation:** No database migrations, production deployments, real email sends, container restarts/recreations, or template/logo changes were performed.
