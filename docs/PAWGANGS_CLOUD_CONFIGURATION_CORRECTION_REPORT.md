# Pawgangs — Cloud Deployment Configuration Correction Report

**Date:** 2026-12-08
**Repository:** `D:\Furrever`
**Branch:** `auth-checkout`
**Cloud Compose Project:** `pawgangs-cloud`
**Local Compose Project:** `furrever`

---

## 1. Original Architecture & Problems
1. **Local Redis / Network Coupling:** `compose.cloud.yaml` attached `api` and `worker` to `furrever_default` (`external: true`) and pointed `REDIS_URL` at `furrever-redis-1` (`redis://redis:6379/1`), meaning stopping the local `furrever` stack could break cloud rate limiting and sessions.
2. **Local Service Inheritance:** `compose.cloud.yaml` only profiled out `mailpit`, leaving `db` and `minio` in `config --services` for `pawgangs-cloud`.
3. **Implicit `ENVIRONMENT=development`:** `compose.cloud.yaml` inherited `ENVIRONMENT=development` from `compose.yaml` instead of explicitly requiring `ENVIRONMENT=production`.
4. **Unsupported Scan-Alert Channels:** `create_scan_notification_and_outbox()` unconditionally enqueued `scan_alert_email` (and `scan_alert_sms` when enabled), so running a cloud `worker` would dispatch scan-alert emails through Gmail SMTP.
5. **Stale Running Container:** `pawgangs-cloud-api-1` (created `2026-12-01T17:47:59Z`) remains running with stale Mailpit env vars and no cloud `worker` until explicitly recreated.

## 2. Exact Configuration & Code Files Modified
- `compose.cloud.yaml`:
  - Set `ENVIRONMENT: production` on both `api` and `worker`.
  - Replaced external `furrever_default` network with a dedicated `cloud-net` (`name: pawgangs_cloud_net`).
  - Added dedicated cloud `redis` service (`ports: !reset []`, `cloud_redis_data:/data`, `cloud-net`, `redis-cli ping` healthcheck) and `depends_on: redis (service_healthy)` for `api` and `worker`.
  - Profiled out `db`, `minio`, and `mailpit` (`profiles: ["local-only"]`), leaving only `api`, `worker`, and `redis` in the cloud service set.
  - Preserved Supabase (`COMPOSE_DATABASE_URL`, `DB_SSL_MODE=verify-full`, `SUPABASE_CA_HOST_PATH` -> `/run/certs/supabase-root-ca.pem`), `D:\Data\pawgang-cloud-uploads` -> `/app/data/cloud-uploads`, and required Gmail SMTP env vars (`EMAIL_PROVIDER`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USE_TLS`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_FROM_NAME`).
  - Set `ENABLE_IN_PROCESS_OUTBOX_WORKER: "false"` on `api`, and `SCAN_ALERT_EMAIL_ENABLED: ${SCAN_ALERT_EMAIL_ENABLED:-false}` + `SCAN_ALERT_SMS_ENABLED: ${SCAN_ALERT_SMS_ENABLED:-false}` on both `api` and `worker`.
- `backend/app/core/config.py`: Added `SCAN_ALERT_EMAIL_ENABLED: bool = True` and `SCAN_ALERT_SMS_ENABLED: bool = True` (preserving dev/test defaults while letting cloud disable scan-alert emails/SMS without disabling OTP or password-reset emails).
- `backend/app/modules/notifications/services.py`: Gated `scan_alert_email` and `scan_alert_sms` enqueueing in `create_scan_notification_and_outbox()` and safely cancelled disabled channel tasks in `process_outbox_queue()` while preserving in-app notifications and WhatsApp scan alerts.
- `backend/tests/unit/test_auth_and_scan_notifications.py`: Added `test_scan_alert_channel_gating_keeps_in_app_and_whatsapp_only`.

## 3. Environment Variables Still Requiring User-Supplied Values in `.env.cloud`
Before `ENVIRONMENT=production` startup can pass `Settings.validate_production_ready()` and `production_readiness_issues()` cleanly, `.env.cloud` still needs:
- **Required by `validate_production_ready()` (startup fails closed without these):**
  - `JWT_SIGNING_KEY` (>= 32 chars, non-dev)
  - `RATE_LIMIT_HMAC_KEY` (>= 16 chars, non-dev)
  - `OTP_HMAC_KEY` (>= 16 chars, non-dev)
  - `ALLOWED_HOSTS` (explicit JSON list of cloud domains, not `["*"]`)
- **Required for production readiness (currently missing/defaulting to dev):**
  - `FRONTEND_BASE_URL` (must be `https://...`, not `localhost`)
  - `CORS_ALLOWED_ORIGINS` (no wildcard `*`)
  - `WHATSAPP_PROVIDER=twilio`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM_NUMBER` (or `TWILIO_MESSAGING_SERVICE_SID`), `TWILIO_WHATSAPP_CONTENT_SID`, `TWILIO_WHATSAPP_AUTH_CONTENT_SID`, `TWILIO_STATUS_CALLBACK_URL` (`https://...`)
  - `GOOGLE_MAPS_BROWSER_API_KEY`, `GOOGLE_MAPS_GEOCODING_API_KEY`
  - Optional: `CLOUD_REDIS_URL` (if using an authenticated/external Redis instead of private `redis://redis:6379/1`)

## 4. Test Commands & Validation Results
- `docker compose --env-file .env.cloud -f compose.yaml -f compose.cloud.yaml config --quiet`: **Passed (`exit=0`)**.
- `docker compose --env-file .env.cloud -f compose.yaml -f compose.cloud.yaml config --services`: **`redis`, `api`, `worker`** (`db`, `minio`, `mailpit` excluded).
- `docker compose -f compose.yaml config --services`: **`redis`, `db`, `worker`, `minio`, `api`, `mailpit`** (local dev intact).
- `python -m ruff check app/core/config.py app/modules/notifications/services.py tests/unit/test_config.py tests/unit/test_email_provider.py`: **All checks passed!**.
- `python -m compileall -q app`: **Passed (`exit=0`)**.
- `pytest tests/unit/test_email_provider.py tests/unit/test_config.py tests/unit/test_auth_and_scan_notifications.py -v` (`DB_SSL_MODE=disable`): **59 passed in 183.11s** (0 failed, 0 skipped, 1 Starlette `httpx` deprecation warning).

## 5. Future Deployment Command (**NOT EXECUTED**)
After populating the missing production secrets/URLs in `.env.cloud` and getting explicit approval:
```powershell
docker compose -p pawgangs-cloud --env-file .env.cloud -f compose.yaml -f compose.cloud.yaml up -d --build --force-recreate api worker redis
```

## 6. Safety Confirmation
No containers were started, stopped, restarted, or recreated (`pawgangs-cloud-api-1` and `furrever-*` remain untouched). No migrations, deployments, or real email/WhatsApp sends were performed.


---

## 7. Round 2 Corrections (Environment Forwarding, Fail-Closed Startup & Redis Auth)

### A. Explicit Allowlisted Environment Forwarding & Redis Auth (`compose.cloud.yaml`)
- Added explicit allowlisted production environment mappings to **both** `api` and `worker` for:
  - **Security:** `JWT_SIGNING_KEY`, `RATE_LIMIT_HMAC_KEY`, `OTP_HMAC_KEY`, `ALLOWED_HOSTS`
  - **Frontend & CORS:** `FRONTEND_BASE_URL`, `CORS_ALLOWED_ORIGINS`
  - **Gmail SMTP:** `EMAIL_PROVIDER`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USE_TLS`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_FROM_NAME`
  - **WhatsApp:** `WHATSAPP_PROVIDER`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM_NUMBER`, `TWILIO_MESSAGING_SERVICE_SID` (preserving the alternative between number and messaging service SID), `TWILIO_WHATSAPP_CONTENT_SID`, `TWILIO_WHATSAPP_AUTH_CONTENT_SID`, `TWILIO_STATUS_CALLBACK_URL`
  - **Maps:** `GOOGLE_MAPS_BROWSER_API_KEY`, `GOOGLE_MAPS_GEOCODING_API_KEY`
- Configured private authenticated cloud Redis (`CLOUD_REDIS_PASSWORD` required via `--requirepass "$CLOUD_REDIS_PASSWORD"`, `REDISCLI_AUTH` healthcheck, `ports: !reset []`, and `REDIS_URL=${CLOUD_REDIS_URL:-redis://:${CLOUD_REDIS_PASSWORD}@redis:6379/1}`).

### B. Fail-Closed Production Startup (`backend/app/main.py`, `backend/scripts/notification_worker.py`)
- Updated `app.main.lifespan()` and `scripts.notification_worker.main()` so when `settings.is_production` (`ENVIRONMENT == "production"`) and `settings.production_readiness_issues()` is non-empty, both API and worker fail closed by raising `RuntimeError` instead of logging warnings and starting in a degraded/insecure state.

### C. Round 2 Tests, Ruff & Compose Validation Results
- **Tests added:**
  - `test_process_outbox_queue_cancels_disabled_email_and_sms_without_retries` in `backend/tests/unit/test_auth_and_scan_notifications.py` (also fixed 3 `I001` import-order items and 1 unused `register_user` `F401` import).
  - `test_compose_cloud_forwards_required_production_vars_to_api_and_worker` and `test_production_lifespan_fails_closed_on_readiness_issues` in `backend/tests/unit/test_config.py`.
- **`pytest tests/unit/test_email_provider.py tests/unit/test_config.py tests/unit/test_auth_and_scan_notifications.py -v`** (`DB_SSL_MODE=disable`): **62 passed in 196.87s** (0 failed, 0 skipped, 1 Starlette `httpx` deprecation warning).
- **`ruff check app/core/config.py app/main.py app/modules/notifications/services.py scripts/notification_worker.py tests/unit/test_auth_and_scan_notifications.py tests/unit/test_config.py tests/unit/test_email_provider.py`:** **All checks passed!**
- **`python -m compileall -q app scripts`:** **Passed** (exit `0`).
- **`git diff --check`:** **Passed** (exit `0`).
- **Cloud Compose validation (`docker compose --env-file .env.cloud -f compose.yaml -f compose.cloud.yaml config --quiet`):** Exited `1` reporting the **15 missing `.env.cloud` variables**:
  `CLOUD_REDIS_PASSWORD`, `JWT_SIGNING_KEY`, `RATE_LIMIT_HMAC_KEY`, `OTP_HMAC_KEY`, `ALLOWED_HOSTS`, `FRONTEND_BASE_URL`, `CORS_ALLOWED_ORIGINS`, `WHATSAPP_PROVIDER`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_CONTENT_SID`, `TWILIO_WHATSAPP_AUTH_CONTENT_SID`, `TWILIO_STATUS_CALLBACK_URL`, `GOOGLE_MAPS_BROWSER_API_KEY`, `GOOGLE_MAPS_GEOCODING_API_KEY` (plus `TWILIO_WHATSAPP_FROM_NUMBER` or `TWILIO_MESSAGING_SERVICE_SID` for WhatsApp sender).
- **Local Compose validation (`docker compose -f compose.yaml config --quiet`):** **Passed** (`exit=0`, services: `redis`, `db`, `worker`, `minio`, `api`, `mailpit`).


---

## 8. Domainless Cloud Staging & Local Gmail SMTP Opt-In

### A. Explicit `ENVIRONMENT=staging` Mode
- Added `Settings.staging_readiness_issues()`, `Settings.is_staging`, and `Settings.is_deployed` in `backend/app/core/config.py`.
- `staging_readiness_issues()` enforces: external Supabase (`DB_SSL_MODE=verify-ca`/`verify-full` + CA file), authenticated cloud Redis, non-dev `JWT_SIGNING_KEY` / `RATE_LIMIT_HMAC_KEY` / `OTP_HMAC_KEY`, restricted `ALLOWED_HOSTS`, exact non-wildcard `CORS_ALLOWED_ORIGINS`, valid `FRONTEND_BASE_URL` (permitting `http://localhost:8080`), persistent `LOCAL_STORAGE_DIR`, and authenticated Gmail SMTP (`smtp.gmail.com:587` + STARTTLS, blocking Mailpit and dev sinks).
- `app.main.lifespan()`, `scripts.notification_worker.main()`, and `app.modules.email.provider.get_email_provider()` fail closed (`RuntimeError`) in both `staging` and `production` if any required check fails, while keeping public HTTPS domains, Twilio WhatsApp, and Google Maps checks strictly enforced in `ENVIRONMENT=production`.

### B. Cloud Compose (`compose.cloud.yaml`) & Local Opt-In (`compose.yaml` + `.env`)
- `compose.cloud.yaml` requires `ENVIRONMENT` (`staging` or `production`) with no silent fallback to `development`, defaults domainless `FRONTEND_BASE_URL` (`http://localhost:8080`), `CORS_ALLOWED_ORIGINS` (`["http://localhost:8080"]`), and `ALLOWED_HOSTS` (`["localhost","127.0.0.1"]`), and keeps `WHATSAPP_PROVIDER` / `TWILIO_*` / `GOOGLE_MAPS_*` optional in Compose (still fail-closed in `ENVIRONMENT=production`).
- Local development keeps Mailpit (`mailpit:1025`) as default and supports opting in to Gmail SMTP via `.env` (documented in `docs/PAWGANGS_GMAIL_SMTP_TESTING_GUIDE.md`).

### C. Validation Results
- `pytest tests/unit/test_email_provider.py tests/unit/test_config.py tests/unit/test_auth_and_scan_notifications.py -v` (`DB_SSL_MODE=disable`): **63 passed in 195.44s** (0 failed, 0 skipped, 1 Starlette `httpx` deprecation warning).
- `ruff check` on all 7 modified Python files: **All checks passed!**
- `python -m compileall -q app scripts` & `git diff --check`: **Passed** (`exit=0`).
- Local Compose (`docker compose -f compose.yaml config --quiet`): **Passed** (`exit=0`, services: `mailpit`, `minio`, `redis`, `db`, `worker`, `api`).
- Cloud Compose (`docker compose --env-file .env.cloud -f compose.yaml -f compose.cloud.yaml config --quiet`): Exited `1` listing only the 5 missing staging variables in `.env.cloud`: `ENVIRONMENT`, `CLOUD_REDIS_PASSWORD`, `JWT_SIGNING_KEY`, `RATE_LIMIT_HMAC_KEY`, `OTP_HMAC_KEY`.
- **Live SMTP delivery:** Configuration-tested only (no real emails sent; no containers started, stopped, or recreated).
