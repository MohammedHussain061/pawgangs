# Pawgangs — Cloud Migration Preparation Report (Target: Alembic `018`)

**Date:** 2026-12-01  
**Working Directory:** `D:\Furrever`  
**Git Branch:** `auth-checkout`  
**Target Revision:** `018` (single head)  
**Mode:** Code Alignment, Offline Validation & Security Planning Only (Zero DB connections, zero migrations executed)

---

## 1. Executive Summary & Readiness Verdict

**Verdict: READY FOR CONTROLLED MIGRATION TO `018` (PENDING SECURITY ROLE & DATA API LOCKDOWN)**

All SQLAlchemy ORM mismatches between `backend/app/modules/commerce/models.py` and Alembic revision `018` (`018_guest_checkout_and_payment_indexes.py`) have been resolved, isolated unit tests and static type checks (`ruff`, `mypy`) pass with zero errors, and offline Alembic SQL generation (`alembic upgrade head --sql`) produced valid transactional PostgreSQL DDL (`678` lines) from `<base>` through `018` without opening any database connection.

No database connections, DDL/DML executions, role creations, permission grants, container restarts, or `.env*` modifications were performed.

---

## 2. Exact ORM / Migration Mismatch Found & Fixed

Comparing `backend/migrations/versions/018_guest_checkout_and_payment_indexes.py` against `backend/app/modules/commerce/models.py` confirmed:

1. **`orders.user_id` nullability mismatch:** Revision `018` executes `ALTER TABLE orders ALTER COLUMN user_id DROP NOT NULL`, whereas `Order.user_id` in `models.py` was still `nullable=False` (`Mapped[uuid.UUID]`).
2. **Missing guest-checkout columns on `Order`:** Revision `018` adds `guest_email` (`VARCHAR(320)`, nullable), `guest_phone` (`VARCHAR(20)`, nullable), and `guest_access_token_hash` (`VARCHAR(64)`, nullable), none of which were mapped on `Order`.
3. **Missing partial unique index metadata on `Payment`:** Revision `018` creates `uq_payments_provider_order_id` (`(provider, provider_order_id)` where `provider_order_id IS NOT NULL`) and `uq_payments_provider_payment_id` (`(provider, provider_payment_id)` where `provider_payment_id IS NOT NULL`), which were absent from `Payment.__table_args__`.
4. **Null `order.user_id` guard in `process_payment_webhook`:** `backend/app/modules/commerce/services.py` passed `order.user_id` unconditionally to `_clear_user_active_cart(db, order.user_id)` on `captured` webhooks.

---

## 3. Files Changed and Rationale

| File | Change Summary | Why |
|---|---|---|
| `backend/app/modules/commerce/models.py` | Updated `Order.user_id` to `Mapped[uuid.UUID \| None]` (`nullable=True`); mapped `guest_email` (`String(320)`), `guest_phone` (`String(20)`), `guest_access_token_hash` (`String(64)`); added `@validates("guest_access_token_hash")` enforcing 64-char lowercase SHA-256 hex digest (`^[0-9a-f]{64}$`); added `uq_payments_provider_order_id` and `uq_payments_provider_payment_id` partial unique `Index` entries to `Payment.__table_args__`. | Aligns SQLAlchemy ORM and `Base.metadata` 1:1 with revision `018` and prevents raw tokens from ever being stored in `guest_access_token_hash`. |
| `backend/app/modules/commerce/services.py` | Guarded `_clear_user_active_cart(db, order.user_id)` in `process_payment_webhook` with `if order.user_id is not None:`. | Prevents passing `None` when a webhook settles a guest order (`user_id IS NULL`). |
| `backend/tests/unit/test_commerce_razorpay_and_mock.py` | Added `test_order_and_payment_orm_alignment_with_revision_018` and `test_guest_and_authenticated_order_orm_token_hash_safety`. | Verifies column types/nullability, partial unique index metadata, nullable `user_id`, authenticated order compatibility, and raw-token rejection without touching any DB. |
| `docs/CLOUD_MIGRATION_PREPARATION_REPORT.md` | Created this preparation report. | Documents alignment, offline SQL validation, security plan, and execution sequence. |

*Preserved untouched:* All historical migration files (`backend/migrations/versions/*`), `.env*`, `compose*.yaml`, certificates, `frontend/`, `frontend-upstream/`, and all pre-existing unrelated changes in the working tree.

---

## 4. Guest-Checkout Model Alignment & Authorization Notes

- **Authenticated Orders:** Existing authenticated endpoints (`create_order_from_cart`, `get_order`, `list_orders`, `initiate_order_payment`, `list_order_payments`, `verify_order_payment`) require `get_current_user` and filter by `Order.user_id == current_user.user_id`. Because `user_id` is a non-null `UUID` and SQL `UUID = NULL` evaluates to unknown/false, guest orders (`user_id IS NULL`) cannot leak into authenticated user queries.
- **Guest Access Token Safety:** `Order.guest_access_token_hash` only accepts `None` or a 64-character lowercase SHA-256 hex digest (`^[0-9a-f]{64}$`), rejecting unhashed/raw tokens at the ORM boundary.
- **Unresolved Guest Checkout Scope (Documented, Not Invented):** Public guest-checkout routes (creating/viewing guest orders without `get_current_user` using a high-entropy token returned once and verified via SHA-256) are not yet implemented in `router.py` and were intentionally not invented in this alignment task.

---

## 5. Verification Results (Isolated Checks Only)

| Check | Command | Result | Scope / Notes |
|---|---|---|---|
| **Ruff Lint** | `ruff check app/modules/commerce/ tests/unit/test_commerce_razorpay_and_mock.py` | **PASS** (`All checks passed!`) | Static lint check; zero DB/network access. |
| **Mypy Type Check** | `mypy app/modules/commerce/` | **PASS** (`Success: no issues found in 7 source files`) | Static type check; zero DB/network access. |
| **Isolated Unit Tests** | `pytest --noconftest tests/unit/test_commerce_razorpay_and_mock.py -q --tb=short` | **PASS** (`7 passed in 1.33s`) | Used `--noconftest` so `tests/conftest.py` DB/Redis fixtures were never imported or invoked. |
| **DB Integration Tests** | `tests/integration/test_commerce_api.py`, `test_commerce_schema.py`, etc. | **DELIBERATELY SKIPPED** | Require `furever_test` PostgreSQL & Redis (`cleanup_db` truncates tables). |

---

## 6. Offline Migration Validation (`alembic upgrade head --sql`)

Executed with dummy offline URL (`postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/offline_validation`, `DB_SSL_MODE=disable`) — confirmed zero database connection opened:

- **Single Head Verified:** `alembic heads` returned `018 (head)`.
- **Chain Verified:** Cleanly generated `678` lines of transactional PostgreSQL DDL (`BEGIN;` ... `COMMIT;`) covering `<base> -> 38b4f768b1e7 -> 002 -> ... -> 017 -> 018`.
- **Dependency Ordering:** `users` (`002`) precedes all FK dependents (`consent_records`, `pets`, `tags`, `notifications`, `oauth_identities`, `password_reset_challenges`, `commerce`, `account_deletion_audits`); `prevent_consent_records_mutation()` & `trg_consent_records_immutable` (`004`) follow `consent_records` (`003`); `018` alters `orders` and creates partial unique indexes on `payments` after `013`.
- **Reversibility & Populated-DB Risks:**
  - `005` downgrade intentionally omits re-adding `UNIQUE(sid)` on `refresh_sessions` (irreversible once rotated sessions exist).
  - `010` downgrade (`hashed_password SET NOT NULL`) fails if OAuth-only users exist.
  - `017` and `018` create unique indexes without `CONCURRENTLY` (instant on empty cloud DB; brief `SHARE` lock if ever run on populated tables), and `018` downgrade (`orders.user_id SET NOT NULL`) fails if guest orders exist.

---

## 7. Cloud Security Plan (Review-Only — Not Executed)

### 7.1 Migration Role vs Runtime Role Permission Matrix

| Capability / Object | Migration Role (`postgres` / `furrever_migrator`) | Runtime Role (`furrever_app` — API & Worker) | `anon` / `authenticated` (Supabase PostgREST) |
|---|---|---|---|
| Connection Mode | Session Pooler (`5432`) or Direct, `DB_SSL_MODE=verify-full` | Session Pooler (`5432`) or Transaction Pooler (`statement_cache_size=0`), `verify-full` | Blocked from Pawgangs `public` tables |
| `public` Schema | `USAGE, CREATE` (owner) | `USAGE` only (no `CREATE`) | Revoke `CREATE` & `USAGE` / table grants |
| Application Tables (23 mutable tables) | Owner (`ALL`) | `SELECT, INSERT, UPDATE, DELETE` | **NONE** |
| `consent_records` (append-only) | Owner (`ALL`) + trigger owner | `SELECT, INSERT` (no `UPDATE`/`DELETE`; also enforced by `trg_consent_records_immutable`) | **NONE** |
| `alembic_version` | Owner (`ALL`) | `SELECT` only (or none) | **NONE** |
| Functions / Triggers / DDL | Allowed (`004` trigger) | **Prohibited** | **NONE** |
| Superuser / `BYPASSRLS` | Administrative / Owner | **Not granted by default** (only consider if RLS is explicitly enabled for backend-only bypass) | **NONE** |

*Keep migration credentials separate from runtime credentials; do not embed live passwords or secrets in repo files or logs.*

### 7.2 Supabase Data API, Default Privileges & RLS

- **Data API (`PostgREST`) Protection:** Supabase exposes `public` schema over PostgREST to `anon` and `authenticated` by default. **Preferred defense-in-depth:**
  1. Remove `public` from Supabase's exposed Data API schemas in Supabase Dashboard (if PostgREST is not used by the frontend), **AND**
  2. Explicitly `REVOKE ALL` on all `public` Pawgangs tables/sequences/functions from `anon`, `authenticated`, and `PUBLIC`, plus `ALTER DEFAULT PRIVILEGES` so future migrations do not expose new tables.
- **RLS Compatibility:** Pawgangs authenticates via FastAPI custom JWT/HttpOnly cookies against `public.users`, not Supabase GoTrue (`auth.users`), so `auth.uid()` is `NULL` for FastAPI requests. Do **not** invent `auth.uid()`-based RLS policies; enforce tenant/owner isolation in FastAPI + separate `furrever_app` DB role with `anon`/`authenticated` access revoked.

### 7.3 Commerce Safety

- Keep `COMMERCE_CHECKOUT_ENABLED=false` and `PAYMENT_TEST_MODE=false` in `.env.cloud` and production until live Razorpay credentials and commercial shipping/tax rules are explicitly approved.

---

## 8. Remaining Blockers & Controlled Migration Sequence

### Blockers Before Execution
1. Explicit human authorization to run the cloud migration.
2. Provisioning/configuring separate least-privilege `furrever_app` runtime credentials and locking down `anon`/`authenticated` PostgREST access on `public`.
3. Confirming `DB_SSL_CA_FILE` (`/run/certs/supabase-root-ca.pem`) is mounted on the migration runner host.

### Proposed Controlled Sequence (When Authorized)
1. Verify Supabase snapshot/backup exists.
2. Run `alembic upgrade head` (target `018`) via Session Pooler (`5432`) with `DB_POOL_MODE=session` and `DB_SSL_MODE=verify-full` using the migration role.
3. Verify `alembic current` == `018`, `25` tables exist in `public` (`24` app tables + `alembic_version`), and `trg_consent_records_immutable` is present.
4. Apply `REVOKE` / Data API lockdown for `anon` and `authenticated`, and set `ALTER DEFAULT PRIVILEGES` for future tables.
5. Configure runtime API/worker `DATABASE_URL` to use the least-privilege runtime role (`furrever_app`) with `COMMERCE_CHECKOUT_ENABLED=false` and `PAYMENT_TEST_MODE=false`, then verify `/health` and `/ready`.

---

## 9. Explicit Confirmation of Safeguards

- **Zero** database connections were opened (cloud Supabase, `furever_test`, `furever_demo`, `furever_local_dev`).
- **Zero** Alembic upgrades/downgrades, DDL, DML, role creations, permission grants, or Supabase setting changes were executed.
- **Zero** migration files, `.env*` files, Compose files, certificates, or local/cloud containers were modified, started, stopped, or restarted, and the cloud worker remains stopped.
