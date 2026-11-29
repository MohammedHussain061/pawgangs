# Pawgangs / Furever — Phase 6D-1B: Deployment Verification Gaps & Environment Safety Report

**Date:** 2026-11-27  
**Phase:** 6D-1B  
**Status:** COMPLETE — Targeted safeguards implemented, live container workflows exercised, 46/46 focused tests passed  
**Test database:** `furever_test` revision `017` (unchanged)  
**Demo database:** `furever_demo` revision `015` (unchanged)

---

## 1. Files Changed

| File | Action | Purpose |
|---|---|---|
| `backend/scripts/notification_worker.py` | Modified | Added `write_heartbeat()`, `check_worker_health()` (heartbeat freshness + Redis + PostgreSQL `SELECT 1`), cleanup of heartbeat file on shutdown, and `aclose()` |
| `compose.yaml` | Modified | Updated `worker` `healthcheck` to run `check_worker_health()`, documented `COMPOSE_DATABASE_URL` as local-dev-only |
| `backend/app/core/config.py` | Modified | Hardened `validate_production_ready()` to reject any `postgres:postgres@` credentials and `/furever_demo` in production |
| `backend/tests/unit/test_worker_health.py` | Created | 5 unit tests covering fresh heartbeat, missing/stale heartbeat, Redis failure, and DB failure |
| `backend/tests/unit/test_config.py` | Modified | Added 2 fail-closed DB tests; updated public-facing host examples to `pawgangs.com` |
| `backend/tests/integration/test_phase_6d0b_production_readiness.py` | Modified | Updated public-facing host examples to `pawgangs.com` |
| `backend/tests/integration/test_release_blocker_batch_1.py` | Modified | Updated public-facing host examples to `pawgangs.com` |
| `docs/PHASE_6D_0B_PRODUCTION_DEPLOYMENT_READINESS_REPORT.md` | Modified | Updated public-facing production host examples to `pawgangs.com` / `api.pawgangs.com` |
| `docs/TODO.md` | Modified | Recorded Phase 6D-1B completion |
| `docs/PHASE_6D_1B_DEPLOYMENT_GAPS_ENV_SAFETY_REPORT.md` | Created | This report |

---

## 2. Worker Health Mechanism & Actual Healthcheck Results — **PASS**

- **Mechanism:** `backend/scripts/notification_worker.py` writes a timestamp to `HEARTBEAT_FILE` (`<tempdir>/pawgangs_worker_heartbeat`) after each completed poll cycle in `main()`, and removes it on graceful shutdown. `check_worker_health()` verifies:
  1. `HEARTBEAT_FILE` exists and its age is within `HEARTBEAT_MAX_AGE_SECONDS` (default `45.0s`),
  2. `check_redis()` returns `True`, and
  3. PostgreSQL `SELECT 1` succeeds within `3.0s`.
- **Live container verification (`furrever-worker-1`):**
  - `HEARTBEAT_EXISTS: True`
  - `check_worker_health()` → `True`
  - `check_worker_health(max_age_seconds=0.0)` (simulating stalled loop) → `False`
  - `docker ps` reported `furrever-worker-1` as `(healthy)`.

---

## 3. Safe Worker Job Processing Evidence — **PASS** *(live Twilio delivery NOT RUN)*

- Temporarily pointed `api` and `worker` at `furever_test` (`017`) via `COMPOSE_DATABASE_URL`, enqueued a safe `scan_alert_whatsapp` outbox row (`VerifyPup`, `+15550006118`) and a controlled-failure `unsupported_test_channel` outbox row.
- Live `furrever-worker-1` claimed and processed both rows:
  - **Success row:** `status='sent'`, `attempts=1`, `sent_at` populated, `last_error=None`. Worker logs confirmed `DEV WHATSAPP: Scan alert dispatched to +15*****6118` via `LoggingWhatsAppProvider` (no real Twilio request made) and `Processed 1 outbox notifications`.
  - **Failure row:** `status='pending'`, `attempts=1`, `next_attempt_at` scheduled +30s backoff, `last_error='Unsupported notification_type: unsupported_test_channel'`.
- All test rows and temporary records were deleted after verification; `api` and `worker` were restored to default `compose.yaml` settings.

---

## 4. Real Upload Workflow Evidence — **PASS**

- Exercised the real application flow against `furrever-api-1` (pointed at `furever_test` `017`):
  - Authenticated via `POST /api/v1/auth/login`
  - Created pet via `POST /api/v1/pets`
  - Uploaded valid 1x1 PNG via `POST /api/v1/pets/{pet_id}/photo` → `200 OK`, returned `photo_url=/uploads/pets/3ae46f14-e02b-451e-bbd7-40604dd86e9e/1301f1f5.png`
  - Confirmed persisted file on host mount `D:\Furrever\data\uploads\pets\3ae46f14-e02b-451e-bbd7-40604dd86e9e\1301f1f5.png`
  - Restarted `furrever-api-1` (`docker compose restart api`)
  - Verified authorized `GET /uploads/pets/.../1301f1f5.png` returned `200 OK` both before and after restart.
- Cleaned up test user, pet, session, and uploaded file (`CLEANUP_COMPLETE`).

---

## 5. Unauthorized & Invalid Upload Test Results — **PASS**

- Unauthenticated `GET /uploads/pets/.../1301f1f5.png` → `401 Unauthorized` (both before and after API container restart).
- Invalid MIME / magic bytes (`text/plain`, `b"not an image"`) to `POST /api/v1/pets/{pet_id}/photo` → `422 Unprocessable Content`.
- Oversized upload (`>5 MiB`) to `POST /api/v1/pets/{pet_id}/photo` → `422 Unprocessable Content`.

---

## 6. Production Database Fail-Closed Test Results — **PASS**

- `Settings.validate_production_ready()` in `backend/app/core/config.py` now rejects:
  - Any `postgres:postgres@` credentials in `DATABASE_URL` (regardless of host `localhost` or Compose `db`),
  - Any `/furever_demo` database target in `ENVIRONMENT=production`.
- Verified via `test_config.py`:
  - `test_config_production_validation` → **PASS**
  - `test_production_rejects_default_postgres_credentials_on_db_host` → **PASS**
  - `test_production_rejects_furever_demo_database` → **PASS**
  - `test_config_production_valid` (explicit non-default credentials) → **PASS**

---

## 7. Public-Domain Configuration Changes — **PASS**

- Updated public-facing production host examples and test fixtures from `furever.pet` / `api.furever.pet` to `pawgangs.com` / `api.pawgangs.com` across:
  - `backend/tests/unit/test_config.py`
  - `backend/tests/integration/test_phase_6d0b_production_readiness.py`
  - `backend/tests/integration/test_release_blocker_batch_1.py`
  - `docs/PHASE_6D_0B_PRODUCTION_DEPLOYMENT_READINESS_REPORT.md`
- Internal identifiers (`errors.furever.pet`, `alerts@furever.pet`, package/DB names) remain unchanged.

---

## 8. Test, Lint, and Type-Check Results — **PASS**

- **Compose validation:** `docker compose -f D:\Furrever\compose.yaml config --quiet` → exit `0`.
- **Ruff:** `All checks passed!` across modified source and test files.
- **Mypy:** `Success: no issues found in 2 source files` (`app/core/config.py`, `scripts/notification_worker.py`).
- **Pytest:** `46/46` passed (`test_config.py` 17, `test_worker_health.py` 5, `test_phase_6d0b_production_readiness.py` 15, `test_release_blocker_batch_1.py` 9).

---

## 9. Database Revisions Before and After

| Database | Before | After | Status |
|---|---|---|---|
| `furever_test` | `017` | `017` | Unchanged |
| `furever_demo` | `015` | `015` | Unchanged |

---

## 10. Remaining Blockers / Deferred Items

- **Schema vs. demo DB note:** `furever_demo` remains at revision `015` while ORM models target `017` (`users.deletion_requested_at` added in `016`); live API auth/upload routes require a `017`-migrated database (such as `furever_test` or a future provisioned database).
- **Deferred external integrations (per strict exclusions):** Supabase cloud provisioning/cutover, live Twilio WhatsApp credentials & delivery, live Google Maps API keys, Razorpay payments, and frontend integration remain **NOT RUN / Deferred**.
