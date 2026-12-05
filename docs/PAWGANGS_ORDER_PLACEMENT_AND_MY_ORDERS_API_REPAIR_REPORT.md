# Pawgangs — Order Placement & My Orders API Investigation Report

**Date:** 2026-12-04  
**Branch:** `auth-checkout`  
**Status:** Blocked on Database Migration Authorization (Alembic `017` -> `018` on `furever_local_dev`)

---

## 1. Summary of Both API Failures

Both **Order Placement** (`POST /api/v1/orders`) and **My Orders** (`GET /api/v1/orders`) fail at runtime with **HTTP `500 Internal Server Error`** against the local Docker API (`furrever-api-1`).

---

## 2. Exact Root Cause of Order Placement Failure

- **Endpoint:** `POST /api/v1/orders` (called by `createOrder()` in [frontend-upstream/src/lib/api/commerce.ts](file:///D:/Furrever/frontend-upstream/src/lib/api/commerce.ts) from [frontend-upstream/src/routes/checkout.tsx](file:///D:/Furrever/frontend-upstream/src/routes/checkout.tsx))
- **Runtime Configuration:** `furrever-api-1` has `ENVIRONMENT=development`, `COMMERCE_CHECKOUT_ENABLED=True`, `PAYMENT_PROVIDER=mock`, `PAYMENT_TEST_MODE=True`.
- **Failure:** In `furrever-api-1` logs, `POST /api/v1/orders` raises:
  ```text
  sqlalchemy.exc.ProgrammingError: (sqlalchemy.dialects.postgresql.asyncpg.ProgrammingError) column orders.guest_email does not exist
  [SQL: SELECT orders.id, orders.user_id, orders.guest_email, orders.guest_phone, orders.guest_access_token_hash, orders.order_number, orders.order_status, orders.payment_status, orders.subtotal_minor_units, orders.shipping_minor_units, orders.discount_minor_units, orders.tax_minor_units, orders.total_minor_units, orders.currency, orders.shipping_address_snapshot, orders.idempotency_key, orders.created_at, orders.updated_at 
  FROM orders 
  WHERE orders.idempotency_key = $1::VARCHAR]
  ```
- **Cause:** `Order` ORM model ([backend/app/modules/commerce/models.py](file:///D:/Furrever/backend/app/modules/commerce/models.py)) selects `guest_email`, `guest_phone`, and `guest_access_token_hash` (and defines `user_id` as nullable), which are introduced by **Alembic revision `018`**. The local PostgreSQL database `furever_local_dev` is still at **Alembic revision `017`**.

---

## 3. Exact Root Cause of My Orders API Failure

- **Endpoint:** `GET /api/v1/orders` (called by `listOrders()` in [frontend-upstream/src/lib/api/commerce.ts](file:///D:/Furrever/frontend-upstream/src/lib/api/commerce.ts) from [frontend-upstream/src/components/dashboard/MyOrdersPanel.tsx](file:///D:/Furrever/frontend-upstream/src/components/dashboard/MyOrdersPanel.tsx))
- **Observed API Logs (`furrever-api-1`):**
  - `GET /api/v1/orders?limit=10&offset=0` -> `500 Internal Server Error`
  - `GET /api/v1/orders?limit=10&offset=0&order_status=confirmed` -> `500 Internal Server Error`
  - `GET /api/v1/orders?limit=10&offset=0&order_status=confirmed&payment_status=captured` -> `500 Internal Server Error`
- **Cause:** `list_orders` in [backend/app/modules/commerce/services.py](file:///D:/Furrever/backend/app/modules/commerce/services.py) queries `select(Order)...`, which compiles a `SELECT` referencing `orders.guest_email`, `orders.guest_phone`, and `orders.guest_access_token_hash`. Because `furever_local_dev` is at revision `017`, PostgreSQL raises `UndefinedColumnError: column orders.guest_email does not exist` (`500 Internal Server Error`) on both unfiltered and filtered My Orders requests.

---

## 4. Actual Failing Endpoints & Status Codes

| Feature | HTTP Method & URL | Observed Status | Sanitized Root Cause |
|---|---|---|---|
| Order Placement | `POST /api/v1/orders` | `500 Internal Server Error` | `ProgrammingError`: `column orders.guest_email does not exist` (DB at Alembic `017`, code expects `018`) |
| My Orders (unfiltered & filtered) | `GET /api/v1/orders?limit=10&offset=0[&order_status=...&payment_status=...]` | `500 Internal Server Error` | `ProgrammingError`: `column orders.guest_email does not exist` (DB at Alembic `017`, code expects `018`) |

---

## 5. Database Schema & Migration Compatibility Findings

- **API Database Connection (`furrever-api-1`):** `scheme=postgresql+asyncpg`, `host=db`, `port=5432`, `db=furever_local_dev`, `ssl_mode=disable` (credentials omitted).
- **Current Alembic Revision in `furever_local_dev`:** `017`
- **Expected Alembic Head:** `018 (head)` — [backend/migrations/versions/018_guest_checkout_and_payment_indexes.py](file:///D:/Furrever/backend/migrations/versions/018_guest_checkout_and_payment_indexes.py)
- **Missing Database Objects in `furever_local_dev` (verified via `\d orders` and `\d payments`):**
  1. `orders.user_id` is still `NOT NULL` (revision `018` alters it to `nullable=True` for guest checkout).
  2. `orders.guest_email` (`VARCHAR(320)`, nullable) is missing.
  3. `orders.guest_phone` (`VARCHAR(20)`, nullable) is missing.
  4. `orders.guest_access_token_hash` (`VARCHAR(64)`, nullable) is missing.
  5. `payments` partial unique index `uq_payments_provider_order_id` on `(provider, provider_order_id) WHERE provider_order_id IS NOT NULL` is missing.
  6. `payments` partial unique index `uq_payments_provider_payment_id` on `(provider, provider_payment_id) WHERE provider_payment_id IS NOT NULL` is missing.

---

## 6. Frontend Changes
- None yet in this pass (stopped before executing unauthorized DB migrations; frontend `MyOrdersPanel.tsx`, `checkout.tsx`, `commerce.ts`, and `client.ts` already target `/api/v1/orders` with strict AND params).

## 7. Backend Changes
- None yet in this pass (per instructions, missing DB columns were NOT bypassed in application code; `furrever-api-1` was already rebuilt in the prior step and serves the `018`-compatible code and OpenAPI query parameters).

## 8. Docker / Runtime Status
- `furrever-api-1`: Healthy (`Up`, port `8000->8000`), serving the latest backend code (`COMMERCE_CHECKOUT_ENABLED=True`, `PAYMENT_PROVIDER=mock`, `PAYMENT_TEST_MODE=True`).
- `furrever-db-1`: Healthy (`furever_local_dev`), currently at Alembic revision `017`.

## 9. Safe Local-Development Migration Command (Awaiting Authorization)

To upgrade **only** the local Docker development database `furever_local_dev` from revision `017` to `018`:

```powershell
docker exec furrever-api-1 alembic upgrade head
```

*(Per instructions, this command has NOT been executed yet and awaits explicit user authorization.)*

---

## 10. Status Classification
- **Diagnosed & Root-Cause Verified:** Both `POST /api/v1/orders` and `GET /api/v1/orders` `500` errors caused by `furever_local_dev` at Alembic `017` vs application ORM at `018`.
- **Fixed and unit-tested only:** My Orders strict `AND` filtering logic (16 backend commerce unit tests + 105 frontend tests passed in prior verification).
- **Blocked by database migration authorization:** Live runtime `POST /api/v1/orders` checkout, live `GET /api/v1/orders` My Orders listing/filtering, and browser end-to-end verification against `furever_local_dev`.
- **Confirmation:** Production payment settings, Razorpay credentials, cloud API/worker, and production/Supabase databases were untouched.
