# Furever — Backend Implementation Phase 2: Supabase PostgreSQL Integration Report

**Document Version:** 1.0.0  
**Date:** 2026-11-26  
**Status:** Staged Configuration Complete — Remote Migration Blocked by Missing Supabase Credentials  
**Scope:** Backend & Environment Configuration Only (`D:\Furrever\backend`, `compose.yaml`, `.env.example`)  
**Local Databases Preserved:** `furever_demo` & `furever_test` at Alembic Revision `014`

---

## 1. Executive Summary

Prepared the Furever FastAPI backend, standalone notification outbox worker, Alembic migration runner, and Docker Compose stack for **Supabase-hosted PostgreSQL** using the existing `DATABASE_URL` + `SQLAlchemy Async` + `asyncpg` architecture.

**Current Switchover Status:** The backend **remains in staged configuration** (currently pointed at local `furever_demo` on `localhost:5432`, revision `014`). No Supabase project URL or database credentials are present in the environment, so live remote connectivity and `alembic upgrade head` against Supabase could not be executed in this session.

---

## 2. Connection Method Selected & Rationale

1. **Direct Connection (`db.<PROJECT_REF>.supabase.co:5432`) — Preferred when IPv6 is routable:**
   - Host IPv6 DNS resolution (`socket.getaddrinfo(..., AF_INET6)`) is available on this Windows host.
   - Suitable for persistent FastAPI API + worker processes when end-to-end IPv6 routing is available.
2. **Shared Session Pooler (`<REGION>.pooler.supabase.com:5432`, user `postgres.<PROJECT_REF>`) — IPv4 Fallback:**
   - Required when running inside IPv4-only Docker bridge networks or IPv4-only hosts.
   - **Transaction Pooler (port `6543`) is explicitly avoided** because SQLAlchemy + `asyncpg` rely on prepared statements and session-level state.
3. **Fail-Closed Behaviour:** No silent fallback to local PostgreSQL occurs when `DATABASE_URL` points to Supabase; connection errors fail cleanly via `/ready` (`503`) and worker logs.

---

## 3. Configuration & Code Changes

- **`backend/app/core/config.py`:**
  - Lowered default `DB_POOL_SIZE` from `20` to `5` and `DB_MAX_OVERFLOW` from `10` to `5` (conservative sizing for Supabase connection limits across API + worker).
  - Retained `DB_POOL_PRE_PING=True` and `DB_POOL_RECYCLE=1800`.
  - Added `DB_SSL_MODE` (`None` [auto], `disable`, `require`, `verify-ca`, `verify-full`) with validator, and `DB_SSL_CA_FILE` (path to Supabase Root CA certificate).
- **`backend/app/infrastructure/db.py`:**
  - Added `is_supabase_host()` and `prepare_asyncpg_connection()` to strip libpq-only query parameters (`sslmode`, `sslrootcert`) that `asyncpg` rejects, preserve percent-encoded special characters in passwords, and build an `ssl.SSLContext` automatically for `.supabase.co` / `.supabase.com` hosts (using `CERT_REQUIRED` + hostname verification when `DB_SSL_CA_FILE` is supplied).
- **`backend/migrations/env.py`:**
  - Reuses `prepare_asyncpg_connection()` and passes `connect_args` to `async_engine_from_config()`.
  - Escapes `%` to `%%` in `sqlalchemy.url` so URL-encoded password characters (e.g. `%40`) do not trigger Python `ConfigParser` interpolation errors.
- **`compose.yaml`:**
  - Updated `api` and `worker` services to read `${DATABASE_URL:-postgresql+asyncpg://postgres:postgres@db:5432/furever_demo}`, `${DB_SSL_MODE:-}`, `${DB_SSL_CA_FILE:-}`, `${DB_POOL_SIZE:-5}`, and `${DB_MAX_OVERFLOW:-5}` so both processes share the exact same database target while keeping local `db` as the unconfigured development fallback.
- **`.env.example`:**
  - Documented placeholder Supabase direct and session-pooler `DATABASE_URL` formats plus `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_SSL_MODE`, and `DB_SSL_CA_FILE`. Root `.env` was not modified; `.env.*` (including `.env.supabase`) is already Git-ignored in `.gitignore`.

---

## 4. API & Worker Database Configuration

Both the FastAPI API (`app/main.py`, `get_db`) and the standalone notification outbox worker (`scripts/notification_worker.py`, `AsyncSessionLocal`) import their engine and session factory from `app/infrastructure/db.py`. Both therefore share identical SSL `connect_args`, conservative pool limits (`5 + 5` per process), `pool_pre_ping=True`, and `DATABASE_URL` targeting.

---

## 5. Migration Compatibility & Status

- **Alembic Migrations Audited (`002`–`014`):** Zero `CREATE EXTENSION`, `TABLESPACE`, `SUPERUSER`, or `CREATE ROLE` statements found; all migrations use standard PostgreSQL DDL and PL/pgSQL triggers compatible with Supabase PostgreSQL.
- **Local Databases:** `furever_demo` and `furever_test` remain intact at Alembic revision `014`.
- **Remote Supabase Database:** **Not yet migrated** (blocked by missing Supabase `DATABASE_URL` credentials in environment).
- **Proposed Data Migration Plan (Separate Phase):** Once Supabase is migrated via `alembic upgrade head` to `014`, export non-sensitive/approved demo or seed data from `furever_demo` using `pg_dump --data-only` (excluding `alembic_version`) and restore into Supabase only after verifying target tables are empty.

---

## 6. Tests & Static Checks Executed

- **Ruff (`ruff check`):** Clean after final edits.
- **Mypy (`mypy app/core/config.py app/infrastructure/db.py`):** `Success: no issues found in 2 source files`.
- **Pytest (`24 passed in 129.89s`, 0 failed against `furever_test`):**
  - `tests/unit/test_db_supabase.py`: **5 passed** (Supabase host detection, local default, `sslmode` stripping & percent-encoded password preservation, `disable` override, conservative pool & `DB_SSL_MODE` validation).
  - `tests/unit/test_config.py`: **8 passed**.
  - `tests/integration/test_readiness.py`: **2 passed**.
  - `tests/integration/test_commerce_api.py`: **9 passed**.

---

## 7. Unresolved Issues & Remaining Steps Before Production

1. **Supply Supabase Credentials Locally:** Create a Git-ignored `.env.supabase` (or update local `.env`) with the Supabase `DATABASE_URL` (`postgresql+asyncpg://...`, URL-encoding any special characters in the password) and download the Supabase Root CA into a local file referenced by `DB_SSL_CA_FILE` with `DB_SSL_MODE=verify-full`.
2. **Inspect & Migrate Remote DB:** Verify the remote Supabase database is empty, run `alembic upgrade head` from `D:\Furrever\backend`, and confirm revision `014` and all 24 tables.
3. **Verify Live Connectivity:** Start API + worker with the Supabase env, hit `GET /ready`, verify SSL via `pg_stat_ssl`, and confirm worker polling.
