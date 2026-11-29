# Furever — Phase 2: Supabase Cloud Production Database & Deployment Preparation Report

**Date:** 27 November 2026  
**Target Release:** 30 November 2026  
**Database Revisions Observed:** `furever_test` = **`017`**, `furever_demo` = **`015`** (both preserved untouched)  
**Live Supabase Provisioning Status:** **NOT PROVISIONED** (no `.env.supabase` or remote Supabase credentials present)

---

## 1. Project and Connection Readiness

- **Supabase Project Provisioned?** **No.** No `.env.supabase` file or remote Supabase connection details exist in `D:\Furrever`. Live remote migration and live Supabase smoke tests are **BLOCKED** pending operator project creation and credential provisioning.
- **Application Readiness:** `backend/app/infrastructure/db.py`, `backend/app/core/config.py`, and `backend/migrations/env.py` fully support Supabase `direct`, `session`, and `transaction` (`statement_cache_size=0`) connection modes, TLS (`verify-full` + CA file), and conservative connection pooling (`DB_POOL_SIZE=5`, `DB_MAX_OVERFLOW=5`).

---

## 2. Verified Source Database State and Row Counts

Direct read-only `SELECT count(*)` inspection across all public tables:

| Table | `furever_demo` (`015`) | `furever_test` (`017`) | Classification |
|---|---:|---:|---|
| `users` | `16` | `0` | Dev/test fixtures (exclude from prod) |
| `pets` | `4` | `0` | Dev/test fixtures (exclude from prod) |
| `pet_field_visibility` | `44` | `0` | Dev/test fixtures (exclude from prod) |
| `tags` | `2` | `0` | Dev/test tags (exclude; import approved prod batch) |
| `tag_claims` | `2` | `0` | Dev/test fixtures (exclude from prod) |
| `tag_assignments` | `2` | `0` | Dev/test fixtures (exclude from prod) |
| `scan_events` | `9` | `0` | Dev/test fixtures (exclude from prod) |
| `notifications` | `7` | `0` | Dev/test fixtures (exclude from prod) |
| `notification_outbox` | `9` | `0` | Dev/test fixtures (exclude from prod) |
| `consent_records` | `9` | `0` | Dev/test fixtures (exclude from prod) |
| `email_verification_challenges` | `9` | `0` | Dev/test fixtures (exclude from prod) |
| `phone_verification_challenges` | `1` | `0` | Dev/test fixtures (exclude from prod) |
| `oauth_identities` | `2` | `0` | Dev/test fixtures (exclude from prod) |
| `refresh_sessions` | `39` | `0` | Dev/test fixtures (exclude from prod) |
| `account_deletion_audits` | N/A (`015`) | `0` | Empty |
| `products` | `3` | `0` | Draft catalog seed (`is_published=False`) |
| `product_variants` | `12` | `0` | Draft catalog variants (`DRAFT-*` SKUs) |
| `carts` / `orders` / `payments` | `0` / `0` / `0` | `0` / `0` / `0` | Zero customer transactions |

- **Local Media Directory (`data/uploads/pets/`):** Contains `17` `.png` test upload files (excluded from production).
- **Reconciliation Note:** The earlier baseline report saw `pg_stat_user_tables` estimates (`0`) on `furever_test`. Direct `COUNT(*)` confirms `furever_demo` holds `16` dev users, `4` dev pets, `2` dev tags, `9` dev scans, and the `3` draft collar products / `12` variants from `seed_collar_catalog()`, with **zero** real customer orders/payments.

---

## 3. Data Migration Decisions

1. **Do NOT copy `furever_demo` or `furever_test` into production.** Initialize production from a fresh, empty Supabase PostgreSQL database migrated cleanly from `002 -> 017`.
2. **Product Catalog:** Run `seed_collar_catalog()` cleanly on production only after confirming launch publication status (`publish=True/False`), real SKUs, stock counts, and product image URLs.
3. **Physical Tag Inventory:** Import manufactured tag serials and activation PIN hashes strictly from an approved production tag batch manifest (never reuse dev tags or invent serials/PINs).

---

## 4. Supabase Database Configuration & Connection Mode

- **Target Capacity:** ~**8 GB** PostgreSQL database disk initially (`furever_test` metadata is `~9.8 MB`; pet photos are stored outside PostgreSQL in object/file storage).
- **Recommended Connection Modes:**
  - **Alembic migrations:** Use **Direct** (`5432`, `DB_POOL_MODE=direct`) or **Session Pooler** (`5432`, `DB_POOL_MODE=session`). Never route Alembic through Transaction Pooler (`6543`).
  - **API & Worker runtime:** Use **Session Pooler** (`DB_POOL_MODE=session`, `DB_POOL_SIZE=5`, `DB_MAX_OVERFLOW=5` -> `<= 20` max connections across API + worker) or **Transaction Pooler** (`6543`, `DB_POOL_MODE=transaction`, which automatically sets `statement_cache_size=0` for `asyncpg`).
  - **TLS:** Set `DB_SSL_MODE=verify-full` and `DB_SSL_CA_FILE=<path-to-supabase-ca.crt>`.

---

## 5. Migration Results & Actual Target Revision

- **Target Revision:** **`017`** (`002` through `017`, verified on `furever_test` and via `016 <-> 017` reversibility checks).
- **Remote Supabase Execution:** **Not executed** (awaiting Supabase project provisioning). Neither `furever_demo` (`015`) nor `furever_test` (`017`) was modified.

---

## 6. Schema Integrity Verification

Verified on `furever_test` (`017`):
- `users` includes `deletion_requested_at`, `scheduled_purge_at`, `deleted_at`.
- `account_deletion_audits` present with `ON DELETE RESTRICT` FK and lifecycle `CHECK` constraints.
- `tag_assignments` enforces `uq_tag_assignments_one_active_per_tag` (`WHERE unassigned_at IS NULL`).
- `tag_claims` enforces `uq_tag_claims_one_current_per_tag` (`WHERE claim_status = 'current'`).

---

## 7. Approved Seed-Data Import Results

- Verified `app/modules/commerce/seed.py` (`seed_collar_catalog()`) is idempotent and safely defaults to `is_published=False` and `DRAFT-*` SKUs until client production SKUs/inventory/images are confirmed.
- Not executed against remote Supabase (project not yet provisioned).

---

## 8. Redis Production Readiness

- Updated `backend/app/infrastructure/redis.py`: configured `redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=5.0, socket_connect_timeout=5.0, health_check_interval=30, retry_on_timeout=True)`, supporting TLS `rediss://` URLs cleanly.
- Fail-closed session revocation (`HTTP 503` on Redis outage) verified by `test_redis_revocation_fail_closed.py`.
- **External Requirement:** Managed TLS Redis (`rediss://`) provider and credentials must still be provisioned (Supabase does not provide application Redis).

---

## 9. Storage Production Readiness

- `LocalStorageProvider` writes to `settings.LOCAL_STORAGE_DIR` (`data/uploads`), backed by `./data/uploads:/app/data/uploads` in `compose.yaml` for single-host deployments with host-level backups.
- `S3StorageProvider.upload_file()` calls `put_object` when an S3 client is injected and raises `StorageUploadError` when unconfigured (no fake URLs).
- **External Requirement:** For multi-instance or ephemeral cloud hosting, wire a real `boto3`/`aioboto3` S3-compatible client (R2/S3/MinIO) in `get_storage_provider()`.

---

## 10. API & Worker Deployment Readiness

- **Updated `backend/app/core/config.py` & `backend/app/main.py`:**
  - Added `CORS_ALLOWED_ORIGINS` setting and restricted `CORSMiddleware` in `ENVIRONMENT=production` to explicit configured HTTPS origins (`FRONTEND_BASE_URL` + `CORS_ALLOWED_ORIGINS`), removing `localhost` origins and wildcard regex in production.
  - Added `CORS_ALLOWED_ORIGINS` wildcard validation in `Settings.production_readiness_issues()`.
- **Verified Existing Controls:** Non-root `appuser` in `Dockerfile`, `httponly=True` + `samesite="lax"` + `secure=is_prod` cookies in `auth/router.py`, HMAC-hashed IP logging, RFC 9457 error redaction, `/health` & `/ready` checks, standalone worker `python -m scripts.notification_worker`.
- **External Requirement:** Production hosting platform/domain and HTTPS/TLS reverse-proxy termination are not yet selected/deployed.

---

## 11. Backup and Restore Evidence

- Inspected `data/backups/furever_test_pre_017.dump` (`77,096` bytes) via `pg_restore -l` (`181` TOC entries).
- **Live Disposable Restore Verified:** Created `furever_restore_check`, restored `furever_test_pre_017.dump` via `pg_restore --no-owner --no-privileges`, verified `alembic_version = '016'` and `table_count = 25`, then dropped `furever_restore_check`.

---

## 12. Exact External Configuration Still Required (No Secret Values Printed)

- **Database:** `DATABASE_URL`, `DB_POOL_MODE`, `DB_SSL_MODE=verify-full`, `DB_SSL_CA_FILE`
- **Redis:** `REDIS_URL` (`rediss://...`)
- **App / Security (rotate all dev/exposed keys):** `ENVIRONMENT=production`, `FRONTEND_BASE_URL`, `CORS_ALLOWED_ORIGINS`, `JWT_SIGNING_KEY`, `RATE_LIMIT_HMAC_KEY`, `OTP_HMAC_KEY`
- **WhatsApp (Twilio):** `WHATSAPP_PROVIDER=twilio`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM_NUMBER` (or `TWILIO_MESSAGING_SERVICE_SID`), `TWILIO_WHATSAPP_CONTENT_SID`, `TWILIO_WHATSAPP_AUTH_CONTENT_SID`, `TWILIO_STATUS_CALLBACK_URL`
- **Maps & OAuth:** `GOOGLE_MAPS_BROWSER_API_KEY` (HTTP-referrer restricted), `GOOGLE_MAPS_GEOCODING_API_KEY` (server-IP restricted), `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI`, `ALLOWED_OAUTH_REDIRECT_ORIGINS`
- **Storage:** Persistent host volume for `LOCAL_STORAGE_DIR` (single-host) or S3 credentials/client (`STORAGE_PROVIDER=s3`)

---

## 13. Production Cutover & Rollback Runbook

1. **Supabase Provisioning:** Create Supabase project (~8 GB disk, region nearest target users), enable automated daily backups, download Root CA certificate.
2. **Redis & Hosting Provisioning:** Provision managed TLS Redis (`rediss://`) and HTTPS hosting for API + standalone worker.
3. **Secrets & Config:** Populate all rotated keys, Maps keys, OAuth production callback, Twilio WhatsApp credentials/templates, `ENVIRONMENT=production`, `FRONTEND_BASE_URL`, `CORS_ALLOWED_ORIGINS`.
4. **Pre-Migration Check & Backup:** Confirm target Supabase DB is empty; take initial snapshot if any staging data exists.
5. **Migrate:** Run `alembic upgrade head` via Direct/Session (`5432`) connection and confirm `alembic current == 017` + verify indexes/constraints via `psql`.
6. **Seed:** Run `seed_collar_catalog()` (with approved SKU/publish decision) and import approved physical tag batch.
7. **Deploy & Smoke Test:** Start API (`ENABLE_IN_PROCESS_OUTBOX_WORKER=false`) and `worker` (`python -m scripts.notification_worker`), verify `/health`, `/ready`, `/api/v1/config/maps`, Redis session revocation, isolated test pet/tag/finder flow, and media upload/retrieval.
8. **Rollback:** Restore pre-cutover DB snapshot or revert DNS/app deployment to previous environment if any smoke test fails.

---

## 14. Tests Executed & Actual Results

- **Ruff (`ruff check app/core/config.py app/infrastructure/redis.py app/main.py`):** `All checks passed!`
- **Mypy (`mypy app/core/config.py app/infrastructure/redis.py app/main.py`):** `Success: no issues found in 3 source files`
- **Pytest (`tests/unit/test_config.py`, `tests/unit/test_db_supabase.py`, `tests/integration/test_readiness.py`, `tests/unit/test_redis_revocation_fail_closed.py`):** **`21 passed in 69.75s (0:01:09)`** (`0` failed, `0` skipped).
- **Backup Restore Verification (`furever_restore_check`):** Restored `furever_test_pre_017.dump` (`016`, `25` tables) cleanly and dropped disposable DB.

---

## 15. Remaining Blockers

1. **Supabase Project & Managed Redis Not Provisioned:** Operator must provision Supabase (8 GB) and TLS Redis and supply credentials before live migration/smoke tests can run.
2. **Production Hosting, TLS Domain & External Credentials:** Hosting target, rotated Maps/JWT/HMAC/OAuth secrets, and live Twilio WhatsApp credentials/templates are required.
3. **Frontend Integration (`pawww-pet-care-market-main`):** Separate frontend implementation owner must wire APIs and Google Maps JS `Circle`.
