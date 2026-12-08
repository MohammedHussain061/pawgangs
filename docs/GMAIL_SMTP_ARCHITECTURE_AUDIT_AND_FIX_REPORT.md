# Pawgangs — Gmail SMTP Architecture Audit & Fix Report

**Date:** 2026-12-06
**Repository:** `D:\Furrever`
**Branch:** `auth-checkout`

## 1. Root Causes Discovered

1. **Previous `530 5.7.0 Authentication Required` & Stale Container Code:**
   - `compose.yaml` builds `api` and `worker` from `./backend/Dockerfile` (`COPY app ./app`, `pip install .`, `COPY . .`) without a source bind-mount. Host edits to `backend/app/core/config.py` and `backend/app/modules/email/provider.py` did not take effect inside running containers until `docker compose build` + `--force-recreate` ran.
   - Additionally, `SmtpEmailProvider.__init__` and `Settings.validate_smtp_auth_configuration` previously allowed `SMTP_HOST=smtp.gmail.com` to initialize without `SMTP_USERNAME`/`SMTP_PASSWORD`, causing `_send_sync` to skip `client.login(...)` and submit unauthenticated messages to Gmail (`530 5.7.0 Authentication Required`).
2. **Stale `_email_provider` Singleton Risk:**
   - `get_email_provider()` previously cached `_email_provider` on first call (`if _email_provider is None:`), so any subsequent change to `settings` (e.g. host, port, TLS, or credentials) could retain a stale provider instance.
3. **`smtplib.SMTPException` / `OSError` Exception Ordering Defect:**
   - In Python's `smtplib`, `SMTPException` inherits from `OSError`. Catching `(SMTPConnectError, SMTPServerDisconnected, TimeoutError, OSError)` before `SMTPDataError` intercepted `SMTPDataError` as a connection failure instead of a message submission rejection.
4. **Duplicate Method Definition:**
   - `SmtpEmailProvider` in `backend/app/modules/email/provider.py` contained a duplicate `send_password_reset_otp_email` method definition.

## 2. Files Inspected & Modified

### Inspected
- [config.py](file:///D:/Furrever/backend/app/core/config.py) — `Settings` SMTP fields, `SettingsConfigDict`, normalization, and validators.
- [provider.py](file:///D:/Furrever/backend/app/modules/email/provider.py) — `SmtpEmailProvider`, `_send_sync`, `_send_mail`, `get_email_provider`, `set_email_provider`.
- [templates.py](file:///D:/Furrever/backend/app/modules/email/templates.py) — branded HTML + plain-text OTP email templates.
- [services.py (auth)](file:///D:/Furrever/backend/app/modules/auth/services.py) & [router.py (auth)](file:///D:/Furrever/backend/app/modules/auth/router.py) — registration OTP and forgot-password OTP flows.
- [Dockerfile](file:///D:/Furrever/backend/Dockerfile), [.dockerignore](file:///D:/Furrever/.dockerignore), [compose.yaml](file:///D:/Furrever/compose.yaml), [.env.example](file:///D:/Furrever/.env.example).

### Modified
- **[config.py](file:///D:/Furrever/backend/app/core/config.py):** Updated `validate_smtp_auth_configuration` so `EMAIL_PROVIDER=smtp` with `smtp.gmail.com` / `smtp.googlemail.com` fails fast unless `SMTP_USERNAME`, `SMTP_PASSWORD`, and `SMTP_USE_TLS=True` are configured (Mailpit remains unauthenticated).
- **[provider.py](file:///D:/Furrever/backend/app/modules/email/provider.py):**
  - Enforced mandatory credentials + `use_tls=True` in `SmtpEmailProvider.__init__` for Gmail hosts (`smtp.gmail.com`, `smtp.googlemail.com`).
  - Fixed exception hierarchy ordering in `_send_mail` to distinguish `SMTPAuthenticationError`, `SMTPSenderRefused`, `SMTPRecipientsRefused`, `SMTPDataError`, `(SMTPConnectError, SMTPServerDisconnected)`, `SMTPException`, and `(TimeoutError, OSError)` without logging credentials or sensitive `smtp_error` responses.
  - Added config-fingerprint tracking (`_current_email_config_key`) in `get_email_provider()` so stale singletons refresh automatically when `settings` change while preserving explicit `set_email_provider(...)` overrides.
  - Removed the duplicate `send_password_reset_otp_email` definition.
- **[test_email_provider.py](file:///D:/Furrever/backend/tests/unit/test_email_provider.py):** Added tests for Gmail missing-credential/TLS fail-fast, sender/recipient/submission/connection exception differentiation + log redaction, and `get_email_provider()` singleton refresh on config change.
- **[GMAIL_SMTP_ARCHITECTURE_AUDIT_AND_FIX_REPORT.md](file:///D:/Furrever/docs/GMAIL_SMTP_ARCHITECTURE_AUDIT_AND_FIX_REPORT.md):** Created this report.

## 3. Configuration Lifecycle & Security Review

- **Lifecycle:** `.env` (excluded from image via `.dockerignore`) -> `compose.yaml` (`api` and `worker` forward identical `EMAIL_PROVIDER`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USE_TLS`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_FROM_NAME`, `FRONTEND_BASE_URL`) -> Pydantic `Settings` (`SecretStr` + whitespace normalization + paired-credential/Gmail/TLS validation) -> `get_email_provider()` (config-keyed singleton) -> `SmtpEmailProvider` (`ehlo -> starttls -> ehlo -> login -> send_message`).
- **Security:** `SMTP_PASSWORD` is stored as `SecretStr`, never printed or logged; `SMTPAuthenticationError`, `SMTPSenderRefused`, `SMTPRecipientsRefused`, and `SMTPDataError` never log `smtp_error` or passwords; `ENVIRONMENT=production` continues to block `EMAIL_PROVIDER=smtp`.
- **Auth Email Dispatch:** Both `register_user` -> `email_create_challenge` -> `send_verification_email` (10-min expiry) and `request_password_reset_otp` -> `send_password_reset_otp_email` (15-min expiry) send single OTP emails, return `False` on SMTP failure without false delivery claims, and preserve existing rate limits, cooldowns, and enumeration defenses.

## 4. Automated Test Results

Executed in `D:\Furrever\backend` (with `DB_SSL_MODE=disable` and local `DATABASE_URL` for `conftest.py` isolation, mocked `smtplib.SMTP`):

```powershell
pytest tests/unit/test_email_provider.py tests/unit/test_auth_and_scan_notifications.py -v
```

- **Result:** **PASS** — **27 passed, 0 failed, 0 skipped** (`87.45s`).
- **Live Gmail Delivery:** **NOT TESTED** in this audit (no real emails sent during automated tests per constraints).

## 5. Docker Build & Final Local Verification Commands

Because `compose.yaml` builds `api` and `worker` images without a `./backend/app` bind-mount, rebuild and recreate both services after code changes (preserving database volumes), then verify config and a live test:

```powershell
Set-Location D:\Furrever
docker compose build api worker
docker compose up -d --force-recreate api worker
docker compose exec api python -c "from app.core.config import settings; from app.modules.email.provider import get_email_provider; p=get_email_provider(); print(settings.EMAIL_PROVIDER, settings.SMTP_HOST, settings.SMTP_PORT, settings.SMTP_USE_TLS, bool(settings.SMTP_USERNAME), bool(settings.SMTP_PASSWORD), type(p).__name__)"
```
