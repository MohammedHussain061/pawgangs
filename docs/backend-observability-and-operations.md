# Pawgangs — Backend Observability, Operations & Disaster Recovery

**Date:** 2026-12-05  
**Branch:** `auth-checkout`

---

## 1. Logging & Error Handling
- **RFC 9457 Problem Details (`app/core/errors.py`):** All `HTTPException`, `RequestValidationError`, and unhandled exceptions return structured `application/problem+json` responses with `request_id` correlation, never leaking internal tracebacks or SQL errors to clients.
- **Structured JSON Logging (`app/core/logging.py`):** Propagates `request_id_ctx`, `user_id_ctx`, and HMAC-derived `client_ip_ctx` via `ContextVar`.
- **Remediation Implemented (Medium):** Added `redact_sensitive_text()` to `StructuredJsonFormatter` so bearer tokens and secret/key/password parameters are scrubbed from log messages and exception tracebacks.

## 2. Health & Readiness Monitoring
- `GET /health`: Lightweight liveness probe (`{"status": "ok"}`).
- `GET /ready`: Checks PostgreSQL (`SELECT 1`, `5s` timeout) and Redis (`PING`, `3s` timeout), returning `503` if either dependency is unavailable.
- `GET /metrics`: Authenticated operational endpoint returning uptime, SQLAlchemy pool metrics, `notification_outbox` pending/failed counts, and Redis status.

## 3. Backup & Disaster Recovery Strategy (Recommendations — Not Executed)
- **PostgreSQL (Primary State):**
  - **RPO / RTO Target:** RPO `<= 15 minutes` (continuous WAL archiving / managed PITR), RTO `<= 30 minutes`.
  - **Backup Frequency:** Automated daily full snapshots + continuous WAL archiving; encrypt backups at rest (AES-256 / KMS) and in transit (TLS).
  - **Retention:** 7 daily, 4 weekly, 3 monthly encrypted backups stored in a separate region/account.
  - **Verification:** Monthly automated restore drill to an isolated staging database followed by `alembic current`, row-count sanity checks, and `pg_catalog` consistency verification.
- **Redis (Ephemeral Rate Limits & Geocode Cache):**
  - RPO/RTO tolerant (rate-limit counters and geocode cache rebuild automatically; fail-closed auth/rate-limiter behavior protects endpoints during Redis restart). Enable AOF/RDB snapshots if session revocation keys are stored exclusively in Redis.
