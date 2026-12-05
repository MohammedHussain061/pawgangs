# Pawgangs — Local Database Migration Report (`017` -> `018`)

**Date:** 2026-12-04  
**Branch:** `auth-checkout`  
**Final Status:** **SUCCESS**

---

## 1. Verified Database Identity & Container
- **Container:** `furrever-api-1` (connected to `furrever-db-1`)
- **Database Connection (sanitized):** `scheme=postgresql+asyncpg`, `host=db`, `port=5432`, `db=furever_local_dev`, `ssl_mode=disable`
- **Before Alembic Revision:** `017`
- **Alembic Head:** `018 (head)` — [018_guest_checkout_and_payment_indexes.py](file:///D:/Furrever/backend/migrations/versions/018_guest_checkout_and_payment_indexes.py)
- **After Alembic Revision:** `018 (head)`

---

## 2. Logical Backup Verification (Pre-Migration)
- **Command:** `docker exec furrever-db-1 pg_dump -U postgres -d furever_local_dev > D:\Furrever\backups\furever_local_dev_pre_018_20261204.sql`
- **Backup File:** [furever_local_dev_pre_018_20261204.sql](file:///D:/Furrever/backups/furever_local_dev_pre_018_20261204.sql)
- **Verified Size:** `151,376` bytes (non-empty)

---

## 3. Migration Execution
- **Command:** `docker exec furrever-api-1 alembic upgrade head`
- **Output:**
  ```text
  INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
  INFO  [alembic.runtime.migration] Will assume transactional DDL.
  INFO  [alembic.runtime.migration] Running upgrade 017 -> 018, Prepare guest checkout columns and unique payment provider indexes.
  ```
- **Operations applied:**
  1. `ALTER TABLE orders ALTER COLUMN user_id DROP NOT NULL`
  2. `ALTER TABLE orders ADD COLUMN guest_email VARCHAR(320)`
  3. `ALTER TABLE orders ADD COLUMN guest_phone VARCHAR(20)`
  4. `ALTER TABLE orders ADD COLUMN guest_access_token_hash VARCHAR(64)`
  5. `CREATE UNIQUE INDEX uq_payments_provider_order_id ON payments (provider, provider_order_id) WHERE provider_order_id IS NOT NULL`
  6. `CREATE UNIQUE INDEX uq_payments_provider_payment_id ON payments (provider, provider_payment_id) WHERE provider_payment_id IS NOT NULL`

---

## 4. Schema, Index & Record Preservation Verification
Verified via `psql -U postgres -d furever_local_dev`:
- `orders.user_id`: nullable (`uuid`)
- `orders.guest_email`: `character varying(320)` (nullable)
- `orders.guest_phone`: `character varying(20)` (nullable)
- `orders.guest_access_token_hash`: `character varying(64)` (nullable)
- `payments` indexes:
  - `"uq_payments_provider_order_id" UNIQUE, btree (provider, provider_order_id) WHERE provider_order_id IS NOT NULL`
  - `"uq_payments_provider_payment_id" UNIQUE, btree (provider, provider_payment_id) WHERE provider_payment_id IS NOT NULL`
- **Existing record counts preserved (before & after):**
  - `users`: `44`
  - `orders`: `9`
  - `payments`: `22`

---

## 5. Live API Runtime Verification (`http://localhost:8000`)
Executed against `furrever-api-1` (`ENVIRONMENT=development`, `COMMERCE_CHECKOUT_ENABLED=True`, `PAYMENT_PROVIDER=mock`, `PAYMENT_TEST_MODE=True`), with all ephemeral smoke-test records cleaned up afterward:

- `GET /health`: `HTTP 200 {"status":"ok"}`
- `GET /ready`: `HTTP 200 {"status":"ready"}`
- **Guest Checkout Flow:**
  - `POST /api/v1/orders`: `HTTP 201` (`pending/pending`), `pg_guest_order_<id>` HttpOnly cookie captured
  - `POST /api/v1/orders/{id}/payments`: `HTTP 201` (`provider=mock`)
  - `POST /api/v1/orders/{id}/payments/verify` (`mock_outcome="success"`): `HTTP 200` (`verified=True`, `confirmed/captured`)
  - `GET /api/v1/orders/{id}` (using guest cookie): `HTTP 200`
- **Authenticated Checkout Flow:**
  - `POST /api/v1/orders` (with Bearer token): `HTTP 201` (`pending/pending`)
- **My Orders Strict AND Filtering (`GET /api/v1/orders`, 7 conflicting orders + 1 other-user order):**
  - `All + All`: `HTTP 200`, `total=7`, `items=['G', 'F', 'E', 'D', 'C', 'B', 'A']`
  - `Pending + Failed`: `HTTP 200`, `total=1`, `items=['A']`
  - `Pending + Captured`: `HTTP 200`, `total=1`, `items=['B']`
  - `Pending + All`: `HTTP 200`, `total=3`, `items=['C', 'B', 'A']`
  - `All + Failed`: `HTTP 200`, `total=4`, `items=['G', 'F', 'D', 'A']`
  - `Confirmed + Failed`: `HTTP 200`, `total=1`, `items=['D']`
  - `Processing + Pending`: `HTTP 200`, `total=0`, `items=[]`
  - Pagination (`limit=2&offset=0&payment_status=failed`): `HTTP 200`, `len=2`, `total=4`
  - Invalid filter (`order_status=all`): `HTTP 422`

---

## 6. Automated Test Results (Prior Verification, Code Unchanged)
- **Backend (`D:\Furrever\backend`):** `pytest tests/unit/test_my_orders_filtering.py tests/unit/test_guest_order_authorization.py tests/unit/test_commerce_razorpay_and_mock.py -v` -> **16 passed** (`0` failed, `0` skipped)
- **Frontend (`D:\Furrever\frontend-upstream`):**
  - `npx tsc --noEmit`: **Passed**
  - `npm test -- --maxWorkers=1`: **15 test files passed, 105 tests passed** (`0` failed, `0` skipped)
  - `npm run build`: **Passed**

---

## 7. Remaining Limitations & Scope Confirmation
- Interactive browser UI checkout was not clicked manually in a live browser session (the frontend dev server was not running on ports `3000`/`5173`/`8787`), though the live API endpoints (`POST /api/v1/orders`, `/payments`, `/payments/verify`, `GET /api/v1/orders`, `GET /api/v1/orders/{id}`) were verified end-to-end against `furrever-api-1` and `furrever-db-1`.
- Production, Supabase, cloud API/worker, demo, and test databases, as well as live Razorpay settings, were untouched.
