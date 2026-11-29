# Furever — Release Blocker Batch 1 Implementation Report

**Date:** 27 November 2026  
**Target Release:** 30 November 2026  
**Database Revisions Verified:** `furever_test` = **`017`**, `furever_demo` = **`015`** (no migrations added or run)

---

## 1. Exact Files Changed

### Backend Source & Infrastructure
- `backend/app/modules/notifications/services.py` — un-nested `scan_alert_whatsapp` outbox creation from `sms_alerts_enabled`.
- `backend/app/modules/sms/provider.py` — added `send_verification_otp()` to `WhatsAppProvider`, `LoggingWhatsAppProvider`, `InMemoryWhatsAppProvider`, and `TwilioWhatsAppProvider` (using `TWILIO_WHATSAPP_AUTH_CONTENT_SID`, bounded retries, masked logging, zero OTP logging).
- `backend/app/modules/auth/phone_service.py` — switched `request_phone_challenge()` from `get_sms_provider()` to `get_whatsapp_provider()`, revoking the challenge and raising `HTTP 503` if delivery returns `False`.
- `backend/app/core/config.py` — added `DB_POOL_MODE` (`direct` | `session` | `transaction`), `TWILIO_WHATSAPP_AUTH_CONTENT_SID`, `STORAGE_PROVIDER` (`local` | `s3`), `LOCAL_STORAGE_DIR`, and `Settings.production_readiness_issues()`.
- `backend/app/infrastructure/db.py` — updated `prepare_asyncpg_connection()` to set `statement_cache_size=0` when `pool_mode == "transaction"` (leaving `direct` and `session` normal).
- `backend/migrations/env.py` — passed `DB_POOL_MODE` into `prepare_asyncpg_connection()`.
- `backend/app/modules/storage/provider.py` & `backend/app/modules/storage/__init__.py` — added `StorageUploadError`; replaced `S3StorageProvider.upload_file()` logging stub with explicit `StorageUploadError` when unconfigured and real `put_object` when configured.
- `backend/app/main.py` & `compose.yaml` & `.env.example` — wired `LOCAL_STORAGE_DIR`, mounted `./data/uploads:/app/data/uploads` on `api` in `compose.yaml`, and documented `DB_POOL_MODE`, `TWILIO_WHATSAPP_AUTH_CONTENT_SID`, `STORAGE_PROVIDER`, and `LOCAL_STORAGE_DIR`.

### Tests Created & Aligned
- **Created:** `backend/tests/integration/test_release_blocker_batch_1.py` (9 tests covering WhatsApp-only outbox/OTP, recovery sequence, Supabase pooler modes, Maps config & prod validation, and storage upload correctness).
- **Aligned with WhatsApp OTP dispatch:**
  - `backend/tests/integration/test_account_settings_integration.py`
  - `backend/tests/integration/test_live_recovery_acceptance.py`
  - `backend/tests/unit/test_phone_verification_flow.py`
  - `backend/tests/unit/test_website_api_acceptance.py`

---

## 2. WhatsApp Scheduling Correction

- **Root Cause Fixed (`backend/app/modules/notifications/services.py`):** `scan_alert_whatsapp` outbox creation was previously nested inside `if ... sms_alerts_enabled:`.
- **New Behaviour:** `scan_alert_whatsapp` is now an independent sibling check requiring only `owner.phone_verified_at`, `owner.phone_number`, `owner.is_whatsapp_enabled`, and `owner.whatsapp_alerts_enabled`.
- Verified that `whatsapp_alerts_enabled=True` + `sms_alerts_enabled=False` queues and dispatches `scan_alert_whatsapp` without `scan_alert_sms`; `whatsapp_alerts_enabled=False` skips WhatsApp while preserving immediate in-app `Notification` creation; 2-minute throttling, `users FOR SHARE` worker checks, and inactive-owner cancellation/redaction remain intact.

---

## 3. Phone OTP Delivery Channel & Consent Behaviour

- `request_phone_challenge()` (`backend/app/modules/auth/phone_service.py`) now dispatches exclusively through `get_whatsapp_provider().send_verification_otp(...)` using `TWILIO_WHATSAPP_AUTH_CONTENT_SID` (distinct from `TWILIO_WHATSAPP_CONTENT_SID` used for scan alerts).
- Missing Twilio credentials, sender, or `TWILIO_WHATSAPP_AUTH_CONTENT_SID` returns `False`, marks the `PhoneVerificationChallenge` `"revoked"`, and raises `HTTP 503` (never faking success or falling back to SMS).
- Phone verification (`verify_phone_challenge`) and WhatsApp recovery alert opt-in (`whatsapp_alerts_enabled`) remain separate explicit consents (`whatsapp_alerts_enabled` stays `False` after OTP verification).

---

## 4. Recovery Sequence Verification

Verified in `test_immediate_recovery_sequence_updates_scan_without_duplicates_or_stale_reuse`:
1. `resolve_finder_profile(record_scan=True)` immediately creates one `ScanEvent`, one in-app `Notification`, and throttled `NotificationOutbox` entries before optional location sharing.
2. `record_finder_scan(..., scan_id=resolved.scan_id)` updates that exact `ScanEvent` with `>= 5,000 m` generalized coordinates and coarse locality without creating duplicate scans or notifications.
3. Subsequent denied/absent location scans persist `location_provenance="none"` and `"Location not shared"` without reusing earlier scan coordinates.

---

## 5. Supabase Pooler-Mode Implementation & Cutover Runbook

- `prepare_asyncpg_connection(..., pool_mode=...)` (`backend/app/infrastructure/db.py`, `migrations/env.py`) supports:
  - `direct` & `session` (port `5432`): normal `asyncpg` prepared statements.
  - `transaction` (PgBouncer port `6543`): sets `connect_args["statement_cache_size"] = 0` while preserving SSL/CA verification (`DB_SSL_MODE`, `DB_SSL_CA_FILE`) and `DB_POOL_SIZE` / `DB_MAX_OVERFLOW`.

### Safe Supabase Cutover Runbook
1. **Provisioning:** Create Supabase PostgreSQL project (8 GB disk target) and record region/project ref.
2. **Connection Mode Selection:** Prefer Session Pooler (`5432`, `DB_POOL_MODE=session`) or Direct (`5432`, `DB_POOL_MODE=direct`) for Alembic/app; if using Transaction Pooler (`6543`), set `DB_POOL_MODE=transaction`.
3. **TLS & Certificates:** Download Supabase Root CA (`prod-ca-2021.crt`) and set `DB_SSL_MODE=verify-full` + `DB_SSL_CA_FILE`.
4. **Pre-Migration & Empty-DB Determination:** `furever_test` and `furever_demo` hold `0` production rows (`~9.8 MB` schema/metadata); initialize a clean production Supabase database directly rather than copying dev/test data (take a pre-cutover snapshot if any staging rows exist).
5. **Migrate to `017`:** Run `alembic upgrade head` against Supabase (`002 -> 017`) and verify `alembic current` == `017`.
6. **Seed Initial Data:** Run idempotent catalog seeding (`seed_collar_catalog()`) and initial manufactured `tags` batch import.
7. **Smoke Test:** Verify `/ready` (`db: ok`, `redis: ok`), `/api/v1/config/maps`, and worker poll loop before DNS cutover.
8. **Rollback:** Restore pre-cutover snapshot or point `DATABASE_URL` back to previous instance if smoke checks fail.

---

## 6. Google Maps Backend Configuration Readiness & Key Checklist

- `GET /api/v1/config/maps` returns only `GOOGLE_MAPS_BROWSER_API_KEY`; `GOOGLE_MAPS_GEOCODING_API_KEY` is never exposed.
- `Settings.production_readiness_issues()` flags missing/placeholder `GOOGLE_MAPS_BROWSER_API_KEY` and `GOOGLE_MAPS_GEOCODING_API_KEY` without breaking dev/test runs.
- **Operator Restriction Checklist (rotate any previously exposed keys first):**
  - `GOOGLE_MAPS_BROWSER_API_KEY`: Restrict to **Maps JavaScript API** + **HTTP referrers** (`https://<prod-domain>/*`), set daily quota/billing alerts.
  - `GOOGLE_MAPS_GEOCODING_API_KEY`: Restrict to **Geocoding API** + **Backend server egress IPs**, never exposed to browser clients.

---

## 7. Storage Correctness & Persistent-Path Findings

- `S3StorageProvider.upload_file()` (`backend/app/modules/storage/provider.py`) no longer fakes success: it raises `StorageUploadError` when `self._client is None`, and executes `put_object` when configured.
- `LocalStorageProvider` and `app/main.py` now share `settings.LOCAL_STORAGE_DIR` (`data/uploads`), and `compose.yaml` mounts `./data/uploads:/app/data/uploads` on `api` so uploads survive container replacement on single-host deployments.
- **Multi-node caveat:** If deploying across multiple API replicas or ephemeral cloud filesystems, configure `S3StorageProvider` with a real `boto3`/`aioboto3` client before launch.

---

## 8. Tests Executed & Exact Results

- **Ruff (`ruff check` across 9 source files + 5 new/updated test files):** `All checks passed!`
- **Mypy (`mypy` across all 9 modified source/migration files):** `Success: no issues found in 9 source files`
- **Pytest (selected Release Blocker Batch 1 + targeted regression suite against `furever_test` at `017`):**
  ```text
  python -m pytest tests/integration/test_release_blocker_batch_1.py tests/integration/test_account_settings_integration.py tests/integration/test_live_recovery_acceptance.py tests/integration/test_phase_6c0c_finder_concurrency.py tests/unit/test_phone_verification_flow.py tests/unit/test_website_api_acceptance.py tests/unit/test_twilio_webhook_and_consent.py tests/unit/test_geospatial.py tests/unit/test_upload_authorization.py tests/unit/test_wave4_storage_and_pagination.py tests/unit/test_db_supabase.py tests/unit/test_config.py -v
  ```
  Result: **`86 passed in 331.09s (0:05:31)`** (`0` failed, `0` skipped — selected targeted suite, not the full repository test suite).

---

## 9. Remaining External Configuration Requirements

- Provision Supabase PostgreSQL (8 GB) + managed TLS Redis (`rediss://`) + HTTPS production hosting.
- Configure live Twilio WhatsApp credentials (`WHATSAPP_PROVIDER=twilio`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM_NUMBER`, `TWILIO_WHATSAPP_CONTENT_SID`, `TWILIO_WHATSAPP_AUTH_CONTENT_SID`, `TWILIO_STATUS_CALLBACK_URL`).
- Rotate and restrict `GOOGLE_MAPS_BROWSER_API_KEY` and `GOOGLE_MAPS_GEOCODING_API_KEY`, plus production `GOOGLE_OAUTH_CLIENT_ID`/`SECRET` & redirect URI, and production `JWT_SIGNING_KEY`/`RATE_LIMIT_HMAC_KEY`/`OTP_HMAC_KEY`.

---

## 10. Blockers Outside Backend Scope

1. **Frontend API & Maps Integration (`pawww-pet-care-market-main`):** Wiring `/sign-in`, `/find`, `/dashboard` (including Google Maps JS `Circle >= 5 km`, pets/tags/notifications/phone OTP + WhatsApp opt-in) to the FastAPI backend.
2. **Live External & Hardware Verification:** Real Twilio WhatsApp message + delivery webhook test, live Google OAuth production sign-in, and physical QR/NFC tag scan testing on iOS/Android.
3. **Product Scope Decisions:** Commerce checkout/Razorpay activation (currently disabled `HTTP 503`) and Phase 6C-1/6C-2 account deletion request/cancellation/purge endpoints.
