# Pawgangs — Secure Gmail SMTP Production Configuration Report

**Date:** 2026-12-08
**Repository:** `D:\Furrever`
**Branch:** `auth-checkout`

---

## 1. Exact Changes Made

### A. Production Gmail SMTP Validation (`backend/app/core/config.py`)
- Added `Settings.production_smtp_issues()` enforcing all required Gmail SMTP production checks:
  - `SMTP_HOST == "smtp.gmail.com"` (rejects `mailpit`, `localhost`, loopback, and any non-Gmail host)
  - `SMTP_PORT == 587`
  - `SMTP_USE_TLS is True` (STARTTLS required)
  - Both `SMTP_USERNAME` and `SMTP_PASSWORD` configured and non-empty
  - Valid non-empty, non-`.local` `SMTP_FROM_EMAIL`
- Updated `Settings.production_readiness_issues()` and `Settings.validate_production_ready()` to allow `EMAIL_PROVIDER="smtp"` in production **only** when `production_smtp_issues()` is empty, while rejecting Mailpit, localhost/loopback, unauthenticated SMTP, and dev-only sinks (`logging`, `in_memory`).

### B. Runtime Email Provider Factory (`backend/app/modules/email/provider.py`)
- Updated `get_email_provider()` so `ENVIRONMENT="production"` with `EMAIL_PROVIDER="smtp"` validates `settings.production_smtp_issues()` and instantiates `SmtpEmailProvider` when all Gmail SMTP checks pass, or raises `RuntimeError` if Mailpit/localhost/disabled TLS/missing credentials/invalid sender are present.
- Preserved blocking of `logging` and `in_memory` dev sinks in production and `SENDGRID_API_KEY` validation if `sendgrid` is selected.

### C. Cloud Compose Configuration (`compose.cloud.yaml`)
- Updated `api` and `worker` environment blocks in `compose.cloud.yaml` to require and forward explicit Gmail SMTP settings from `.env.cloud` without hardcoding any credentials:
  - `EMAIL_PROVIDER` (`smtp`)
  - `SMTP_HOST` (`smtp.gmail.com`)
  - `SMTP_PORT` (`587`)
  - `SMTP_USE_TLS` (`true`)
  - `SMTP_USERNAME`
  - `SMTP_PASSWORD`
  - `SMTP_FROM_EMAIL`
  - `SMTP_FROM_NAME` (defaults to `Pawgangs`)
- Assigned `mailpit: profiles: ["local-only"]` in `compose.cloud.yaml` so `mailpit` is excluded from the default merged cloud Compose runtime while preserving local dev `compose.yaml`.

### D. Regression Tests
- `backend/tests/unit/test_config.py`: Extended `test_production_rejects_mailpit_and_local_smtp` to verify rejection of Mailpit, localhost, wrong port (`1025`), and disabled STARTTLS, and acceptance of valid authenticated Gmail SMTP (`smtp.gmail.com:587`).
- `backend/tests/unit/test_email_provider.py`: Updated `test_production_blocks_dev_sinks_and_requires_explicit_sendgrid_key` to verify production acceptance of authenticated Gmail SMTP (`smtp.gmail.com:587` + STARTTLS) and rejection of `mailpit`, `localhost`, `SMTP_USE_TLS=False`, `SMTP_PASSWORD=None`, `SMTP_PORT=465`, `.local` sender, `logging`, and `in_memory`.

---

## 2. Verification & Actual Results
- **Backend Ruff & Compileall:**
  - `python -m ruff check app/core/config.py app/modules/email/provider.py tests/unit/test_email_provider.py tests/unit/test_config.py`: **All checks passed!**
  - `python -m compileall -q app`: **Passed** (exit `0`).
- **Backend Pytest (`tests/unit/test_email_provider.py`, `tests/unit/test_config.py`, `tests/unit/test_auth_and_scan_notifications.py`, `DB_SSL_MODE=disable`):** **58 passed in 222.18s** (0 failed, 0 skipped, 1 Starlette `httpx` deprecation warning).
- **Cloud Compose Validation (`docker compose --env-file .env.cloud -f compose.yaml -f compose.cloud.yaml config --quiet`):**
  - **Failed closed as expected** because `.env.cloud` does not yet define `EMAIL_PROVIDER`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USE_TLS`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, or `CLOUD_UPLOADS_HOST_PATH`.

---

## 3. Required `.env.cloud` Configuration & Remaining Blockers
Before starting or recreating the cloud stack with Gmail SMTP, `.env.cloud` must explicitly provide:
- `EMAIL_PROVIDER=smtp`
- `SMTP_HOST=smtp.gmail.com`
- `SMTP_PORT=587`
- `SMTP_USE_TLS=true`
- `SMTP_USERNAME=pawgangs4@gmail.com`
- `SMTP_PASSWORD=<Gmail App Password>`
- `SMTP_FROM_EMAIL=pawgangs4@gmail.com`
- `SMTP_FROM_NAME=Pawgangs`
- `CLOUD_UPLOADS_HOST_PATH=<host upload directory>`

No containers were stopped, recreated, or deployed, and no real emails were sent.
