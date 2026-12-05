# Pawgangs — Backend Production Hardening Initial Audit (Phase Zero Baseline)

**Date:** 2026-12-05  
**Branch:** `auth-checkout`  
**Backend:** `D:\Furrever\backend` (FastAPI + SQLAlchemy 2.x Async + PostgreSQL + Redis + Standalone Outbox Worker)

---

## 1. Baseline Repository & Tooling State
- **Git Branch:** `auth-checkout` (preserved all existing uncommitted commerce, guest-order, and Google Maps frontend/backend changes).
- **Dependencies (`pyproject.toml`):** Python `>=3.12`, `fastapi>=0.115.0`, `sqlalchemy[asyncio]>=2.0.36`, `alembic>=1.14.0`, `asyncpg>=0.30.0`, `redis>=5.2.0`, `argon2-cffi>=23.1.0`, `PyJWT>=2.9.0`, `httpx>=0.28.0`.
- **Static Analysis Baseline:**
  - `mypy app`: **Passed** (`0` errors across `68` source files).
  - `ruff check app`: **3 minor issues** (`I001` unsorted imports and `F401` unused `create_order_from_cart` in `app/modules/commerce/router.py`; `SIM102` nested `if` in `app/modules/commerce/schemas.py`).
- **Test Isolation Observation (`tests/conftest.py`):**
  - `cleanup_db` (`autouse=True`) attempts to truncate `furever_test` if accessible, and `cleanup_connections` calls `redis_client.flushdb()` if `REDIS_URL` is reachable. To obey strict project safety rules (never touching persistent DBs or Redis), isolated unit tests are run with `TEST_DATABASE_URL` and `REDIS_URL` pointed to unreachable `127.0.0.1:1`.

---

## 2. Initial Gaps Identified Across Phases 3–10
1. **Medium — Unrate-limited Guest Commerce Endpoints (`app/modules/commerce/router.py`):** `POST /orders` and `GET /orders/{order_id}` lacked Redis-backed rate limiting for unauthenticated guest requests.
2. **Medium — Unredacted Tokens/Keys in Structured Logs (`app/core/logging.py`):** `StructuredJsonFormatter` emitted `record.getMessage()` and `exc_info` without redacting `Bearer` tokens or `key=`/`token=`/`secret=`/`password=`/`signature=` patterns.
3. **Medium — Early Async-Generator Break in `/metrics` & `/ready` (`app/main.py`):** `async for session in get_db(): ... break` exited the generator without deterministic `aclose()`, and `lifespan` used deprecated `redis_client.close()` instead of `aclose()`.
4. **Low — Missing `pool_timeout` on PostgreSQL Async Engine (`app/infrastructure/db.py`):** Default `30s` pool wait timeout could stall workers longer than necessary under pool saturation.
5. **Informational — Upload Fallback `/uploads/{other}` (`app/main.py`):** Fallback branch #6 serves any file outside `public/`, `pets/{id}/`, or `users/{id}/` to any authenticated user (preserved for `test_upload_authorization.py` backwards compatibility; recommended for tightening in a future pass).
6. **Informational — Missing Composite Indexes for Future Migration:** `notification_outbox` polling `(status, next_attempt_at)` and `orders` `(user_id, created_at DESC)` / `(user_id, order_status, payment_status)`.
