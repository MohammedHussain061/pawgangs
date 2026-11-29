# Pawgangs.com / Furever — Backend Release Candidate Package

**Date:** 2026-11-27  
**Status:** Release Candidate Ready (Locally Verified; Cloud/External Integrations Deferred)  
**Public Brand:** Pawgangs.com  
**Internal Package / DB Baseline:** `furever` / Alembic head `017` (24 ORM tables + `alembic_version`)

---

## 1. Supported Architecture

- **API:** FastAPI + Uvicorn (non-root `appuser` container, RFC 9457 error handling, `X-Request-ID`, `TrustedHostMiddleware`, security headers, dynamic CORS).
- **ORM / Database:** SQLAlchemy 2.x async (`asyncpg`) + PostgreSQL 15 + Alembic (`017` head).
- **Cache / Revocation / Rate Limiting:** Redis 7 (fail-closed session revocation blocklist, sliding-window rate limits).
- **Background Worker:** Standalone `scripts.notification_worker` (`FOR UPDATE SKIP LOCKED`, exponential backoff retries, loop-progress heartbeat + Redis + DB healthcheck, `stop_grace_period: 35s`).
- **Media Storage:** `LocalStorageProvider` (`./data/uploads:/app/data/uploads` persistent mount) for local Docker; `S3StorageProvider` for future cloud storage.
- **Notifications:** In-dashboard persistent notifications + WhatsApp via Twilio (`WHATSAPP_PROVIDER=logging` locally; `twilio` in production).
- **Payments:** Disabled by default (`COMMERCE_CHECKOUT_ENABLED=False`, `PAYMENT_PROVIDER="unconfigured"`).

---

## 2. Verification Boundary

### Verified Locally
- Docker Compose build (`pip install .`, zero dev-only dependencies, no baked `.env` secrets) and container runtime (`api`, `worker`, `db`, `redis`, `minio`).
- API `/health`, `/ready`, security headers, `TrustedHostMiddleware`, and fail-closed production config validation.
- Standalone worker heartbeat healthcheck (healthy + stale/missing failure detection), safe outbox job processing (`LoggingWhatsAppProvider`), retry backoff, and graceful `SIGTERM` shutdown/restart.
- Real `POST /api/v1/pets/{pet_id}/photo` upload, MIME/magic-byte & 5 MiB rejection, persistence across API restart, and `401`/`200` access controls.
- Local `pg_dump` backup and isolated `pg_restore`, plus disposable `furever_demo` `015 -> 017` Alembic upgrade verification.
- Automated unit and integration test suites, Ruff, and Mypy.

### Still Deferred (Not Provisioned / Not Cloud-Verified)
- Supabase cloud PostgreSQL provisioning and production database cutover.
- Google Maps browser & geocoding API key configuration.
- Live Twilio WhatsApp credentials and real external message delivery.
- Razorpay payment gateway implementation.
- Frontend integration (`pawww-pet-care-market-clean` / `frontend`).

---

## 3. Required Environment Variables (Production)

```env
ENVIRONMENT=production
LOG_FORMAT=json
LOG_LEVEL=INFO
DATABASE_URL=postgresql+asyncpg://<user>:<pass>@<supabase-host>:5432/<db>
DB_POOL_MODE=transaction
DB_SSL_MODE=verify-full
DB_SSL_CA_FILE=/path/to/prod-ca-2021.crt
REDIS_URL=rediss://<user>:<pass>@<host>:6380/0
JWT_SIGNING_KEY=<32+ chars, non-dev>
RATE_LIMIT_HMAC_KEY=<16+ chars, non-dev>
OTP_HMAC_KEY=<16+ chars, non-dev>
FRONTEND_BASE_URL=https://pawgangs.com
CORS_ALLOWED_ORIGINS=["https://pawgangs.com"]
ALLOWED_HOSTS=["pawgangs.com","api.pawgangs.com"]
ENABLE_IN_PROCESS_OUTBOX_WORKER=false
WHATSAPP_PROVIDER=twilio
TWILIO_ACCOUNT_SID=<AC...>
TWILIO_AUTH_TOKEN=<secret>
TWILIO_WHATSAPP_FROM_NUMBER=whatsapp:+<number>
TWILIO_WHATSAPP_CONTENT_SID=<HX...>
TWILIO_WHATSAPP_AUTH_CONTENT_SID=<HX...>
TWILIO_STATUS_CALLBACK_URL=https://api.pawgangs.com/api/v1/webhooks/twilio/message-status
GOOGLE_MAPS_BROWSER_API_KEY=<key>
GOOGLE_MAPS_GEOCODING_API_KEY=<key>
STORAGE_PROVIDER=s3
COMMERCE_CHECKOUT_ENABLED=false
PAYMENT_PROVIDER=unconfigured
```

---

## 4. Operational Procedures

- **Local Startup:**
  ```powershell
  docker compose -f D:\Furrever\compose.yaml build
  docker compose -f D:\Furrever\compose.yaml up -d
  docker compose -f D:\Furrever\compose.yaml ps
  ```
- **Worker Startup:** Runs automatically as the `worker` service (`python -m scripts.notification_worker`) with `ENABLE_IN_PROCESS_OUTBOX_WORKER=false` on `api`.
- **Health & Readiness:** `GET /health` (`200 OK` liveness), `GET /ready` (`200 OK` when DB + Redis respond; `503` otherwise), `worker` healthcheck via `scripts.notification_worker.check_worker_health()`.
- **Database Migration:** API never auto-migrates. Take a `pg_dump` backup first, then run `alembic upgrade head` explicitly against the target `DATABASE_URL` and verify `alembic current` reports `017 (head)`.
- **Backup & Restore:** `pg_dump -U postgres -Fc -d <db> -f backup.dump`; test restore into an isolated temporary DB via `pg_restore -U postgres -d <temp_db> backup.dump` and verify `alembic_version` + table counts before touching any primary DB.
- **Media Persistence:** Local mode requires `./data/uploads:/app/data/uploads` mounted on `api`. Production should use `STORAGE_PROVIDER=s3`.
- **Security Configuration:** `ALLOWED_HOSTS` enforced by `TrustedHostMiddleware` in production; `HSTS` enabled in production; `postgres:postgres@` and `/furever_demo` rejected fail-closed in `ENVIRONMENT=production`.
- **Rollback:** Retain the previous Docker image tag (`furrever-api:prev`, `furrever-worker:prev`), redeploy the prior image tag, and if a migration was applied, restore the pre-migration `pg_dump` into an isolated DB to verify before cutover.

---

## 5. Known Limitations & Deferred Work

- `furever_demo` remains at revision `015` (pre-016 account-deletion columns); live `api` auth/upload routes require a `017`-migrated database (`furever_test` or provisioned target).
- `alembic check` reports cosmetic index/unique-constraint naming differences inherited from migrations `010`–`012` (all tables, columns, and uniqueness constraints are present; no schema migration required).
- Account deletion request/cancellation/finalization endpoints are deferred pending separate approval.
