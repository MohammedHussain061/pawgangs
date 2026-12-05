# Pawgangs — Complete Commerce, International Checkout, Database & My Orders Audit and Implementation Report

**Project:** Pawgangs (internal identifiers: Furrever / Furever)  
**Repository:** `D:\Furrever`  
**Active Frontend:** `D:\Furrever\frontend-upstream`  
**Backend:** `D:\Furrever\backend`  
**Git Branch:** `auth-checkout`  
**Database Baseline:** Alembic revision `018`  
**Date:** 2026-12-04

---

## 1. Executive Summary

Completed a full-stack audit and implementation of the Pawgangs commerce system across international checkout (dynamic searchable City dropdown with manual fallback), database schema audit, backend order/webhook reliability, authenticated **My Orders** (with pagination, status/date filtering, and availability-checked Reorder), and secure guest order authorization.

## 2. Initial Architecture Audit

- **Frontend:** Already had `/collars`, `/collars/$slug`, `/checkout`, `/orders/$orderId`, `/order-placed`, `/order-failed`, `/order-cancelled`, `SearchableSelect`, and `address-validation.ts`, **but** lacked a dynamic City dropdown on checkout and lacked a My Orders listing tab/page (`/orders` + Dashboard tab) and Reorder flow.
- **Backend:** Already had authoritative server-side pricing, transactional order creation (`create_order_with_guest_token`), `PaymentProvider` abstraction (`RazorpayPaymentProvider`, `MockPaymentProvider`, `UnconfiguredPaymentProvider`), HMAC signature verification, and `PaymentWebhookEvent` deduplication, **but** `list_orders` lacked status/date filters and `process_payment_webhook` raised `409 Conflict` instead of ignoring stale `failed`/`cancelled` events arriving after `captured`.

## 3. Existing Database Schema & Revision (`018`)

Audited read-only from `backend/app/modules/commerce/models.py`:
- `products` & `product_variants` (server-side SKUs, `price_minor_units`, `currency`, `inventory_tracking_enabled`, `stock_quantity`)
- `carts` & `cart_items` (`user_id` FK `CASCADE`, `uq_cart_items_cart_variant`, `ck_cart_item_quantity_positive`)
- `orders` (`user_id` nullable FK `RESTRICT`, `guest_email`, `guest_phone`, `guest_access_token_hash` `String(64)` SHA-256 validated, `order_number` unique, `order_status` & `payment_status` check constraints, `shipping_address_snapshot` JSONB, `idempotency_key` unique)
- `order_items` (`order_id` FK `CASCADE`, `product_id` & `product_variant_id` FK `SET NULL`, immutable `product_name_snapshot`, `sku_snapshot`, `selected_size`, `selected_colour`, `quantity`, `unit_price_minor_units`, `total_minor_units`)
- `payments` (`order_id` FK `CASCADE`, `provider`, `provider_order_id`, `provider_payment_id`, `idempotency_key` unique, partial unique indexes `uq_payments_provider_order_id`, `uq_payments_provider_payment_id`)
- `payment_webhook_events` (`uq_payment_webhook_provider_event`, `payload_hash`)

## 4. Database Relationships, Indexes & Constraints

- Foreign keys enforce `ON DELETE CASCADE` for `order_items` and `payments`, `ON DELETE SET NULL` for `order_items.product_id`/`product_variant_id` (preserving historical snapshots even if products are deleted), and `ON DELETE RESTRICT` on `orders.user_id`.
- `ix_orders_user_status` indexes `(user_id, order_status)`.

## 5. Identified Schema Gaps & Proposed Changes (Not Executed)

Per database restrictions, no migrations or DDL were executed. Proposed future migrations:
1. Add composite index `ix_orders_user_created_at` on `orders (user_id, created_at DESC)` to optimize paginated My Orders sorting.
2. Add optional `product_image_url_snapshot` (`String(500)`) on `order_items` so historical order thumbnails do not rely on catalog/colour matching if a product is discontinued.

## 6. City Dropdown Implementation & Data Source

- Reused `country-state-city` (`City.getCitiesOfState(countryCode, stateCode)` and `City.getCitiesOfCountry(countryCode)`).
- Added `getCitiesForCountryAndState()` (deduplicated, sorted) and `isValidCityForSelection()` in [address-validation.ts](file:///D:/Furrever/frontend-upstream/src/lib/address-validation.ts).
- Enhanced [SearchableSelect.tsx](file:///D:/Furrever/frontend-upstream/src/components/commerce/SearchableSelect.tsx) with fast search filtering (`shouldFilter={false}`, capped at 100 visible items per render for large datasets like Bavaria's 1,756 cities or California's 1,123 cities) and a `footerAction` slot.
- Updated [checkout.tsx](file:///D:/Furrever/frontend-upstream/src/routes/checkout.tsx) to render a searchable City dropdown with a **"Can't find your city? Enter manually"** fallback (and automatic free-text fallback when no city dataset exists), clearing incompatible `city` values whenever `country` or `state` changes.

## 7. International Checkout Changes

- Country (`country-state-city`), dynamic State/Province/Region/Emirate/Prefecture (`country-state-city`), dynamic City (`country-state-city` + manual fallback), country-aware Postal/ZIP/PIN (`postcode-validator`, optional for countries without postal systems), and international E.164 phone validation (`libphonenumber-js`) all work together in [checkout.tsx](file:///D:/Furrever/frontend-upstream/src/routes/checkout.tsx) and [schemas.py](file:///D:/Furrever/backend/app/modules/commerce/schemas.py).

## 8. Backend Cart & Checkout Flow

- **Audited:** `add_cart_item`, `update_cart_item`, `remove_cart_item`, `clear_cart`, `create_order_with_guest_token`.
- **Verified:** Cart items are locked with `with_for_update()`, product availability and `is_active`/`is_published` are verified from DB, prices are never trusted from the client, and guest cart cleanup is skipped (`if user_id is not None:`) on payment verification.

## 9. Server-Side Pricing & Order Creation

- **Audited:** `create_order_with_guest_token` computes `unit_price_minor_units`, `line_total`, `subtotal_minor_units`, `shipping_minor_units`, `tax_minor_units`, and `total_minor_units` in integer minor units inside a single transaction, with `idempotency_key` deduplication.

## 10. Order Lifecycle & Payment State Management

- Separate `order_status` (`pending`, `confirmed`, `processing`, `shipped`, `delivered`, `cancelled`) and `payment_status` (`pending`, `authorized`, `captured`, `failed`, `cancelled`, `partially_refunded`, `refunded`) check constraints.
- Updated `process_payment_webhook` in [services.py](file:///D:/Furrever/backend/app/modules/commerce/services.py#L1239-L1250) so stale `authorized`, `failed`, or `cancelled` events arriving after `captured` return `out_of_order_ignored` (`200 OK`) instead of `409 Conflict`.

## 11. My Orders Frontend Implementation

- Created [MyOrdersPanel.tsx](file:///D:/Furrever/frontend-upstream/src/components/dashboard/MyOrdersPanel.tsx) with:
  - Pagination (`PAGE_SIZE = 10`, Previous / Next)
  - Newest-first sorting
  - Order status, payment status, and date-range (`From` / `To`) filters
  - Order summary cards (order number, timestamp, item thumbnails, quantities, amounts, status badges)
  - Loading, empty (`No orders yet` + `/collars` link), and error states
  - **Reorder** (`reorderItemsToCart`): checks `listProducts()` for active, in-stock variants at current prices and adds them to cart without creating a new order.
- Added **My orders** tab in [dashboard.tsx](file:///D:/Furrever/frontend-upstream/src/routes/dashboard.tsx), created `/orders` route ([orders.index.tsx](file:///D:/Furrever/frontend-upstream/src/routes/orders.index.tsx)), and added Reorder + Back to `/orders` in [orders.$orderId.tsx](file:///D:/Furrever/frontend-upstream/src/routes/orders.$orderId.tsx).

## 12. My Orders Backend APIs & Authorization

- Extended `GET /api/v1/orders` ([router.py](file:///D:/Furrever/backend/app/modules/commerce/router.py)) and `list_orders` ([services.py](file:///D:/Furrever/backend/app/modules/commerce/services.py)) with `order_status`, `payment_status`, `created_after`, and `created_before` filters, strictly scoped to `Order.user_id == current_user.user_id`.

## 13. Guest & Authenticated Order Handling

- Preserved `guest_access_token_hash` (SHA-256), `secrets.token_urlsafe(32)`, constant-time `hmac.compare_digest`, order-scoped `HttpOnly` cookies (`pg_guest_order_<hex>`), `X-Guest-Order-Token` fallback, and `_authorize_order_access` across `/order-placed`, `/order-failed`, and `/order-cancelled`.

## 14. Razorpay / Payment / Webhook Improvements

- Checkout remains disabled by default unless `COMMERCE_CHECKOUT_ENABLED` and a provider are configured.
- Production Razorpay was not activated; mock/unit tests verify initiation, signature verification, retry on existing `order_id`, and out-of-order webhook idempotency.

## 15. Security & Performance Improvements

- `SearchableSelect` caps visible DOM options at `100` per query for large city datasets.
- Stale failure webhooks cannot overwrite or trigger retries against captured payments.
- My Orders queries strictly isolate by `user_id`.

## 16. Files Created & Modified

### Created
- [MyOrdersPanel.tsx](file:///D:/Furrever/frontend-upstream/src/components/dashboard/MyOrdersPanel.tsx)
- [MyOrdersPanel.test.tsx](file:///D:/Furrever/frontend-upstream/src/components/dashboard/MyOrdersPanel.test.tsx)
- [orders.index.tsx](file:///D:/Furrever/frontend-upstream/src/routes/orders.index.tsx)
- [PAWGANGS_COMMERCE_ARCHITECTURE_AND_MY_ORDERS_REPORT.md](file:///D:/Furrever/docs/PAWGANGS_COMMERCE_ARCHITECTURE_AND_MY_ORDERS_REPORT.md)

### Modified
- [address-validation.ts](file:///D:/Furrever/frontend-upstream/src/lib/address-validation.ts)
- [address-validation.test.ts](file:///D:/Furrever/frontend-upstream/src/lib/address-validation.test.ts)
- [SearchableSelect.tsx](file:///D:/Furrever/frontend-upstream/src/components/commerce/SearchableSelect.tsx)
- [checkout.tsx](file:///D:/Furrever/frontend-upstream/src/routes/checkout.tsx)
- [commerce.ts](file:///D:/Furrever/frontend-upstream/src/lib/api/commerce.ts)
- [dashboard.tsx](file:///D:/Furrever/frontend-upstream/src/routes/dashboard.tsx)
- [orders.$orderId.tsx](file:///D:/Furrever/frontend-upstream/src/routes/orders.$orderId.tsx)
- [routeTree.gen.ts](file:///D:/Furrever/frontend-upstream/src/routeTree.gen.ts)
- [services.py](file:///D:/Furrever/backend/app/modules/commerce/services.py)
- [router.py](file:///D:/Furrever/backend/app/modules/commerce/router.py)
- [test_guest_order_authorization.py](file:///D:/Furrever/backend/tests/unit/test_guest_order_authorization.py)

## 17. Verification Results

- **Frontend (`D:\Furrever\frontend-upstream`):**
  - `npx tsc --noEmit`: **Passed** (exit code `0`)
  - `npm test -- --maxWorkers=1`: **15 test files passed, 99 tests passed** (`0` failed, `0` skipped)
  - `npm run build`: **Passed** (`vite build`, exit code `0`)
- **Backend (`D:\Furrever\backend`):**
  - `pytest tests/unit/test_guest_order_authorization.py tests/unit/test_commerce_razorpay_and_mock.py -v` (with local test `DATABASE_URL` and `DB_SSL_MODE=disable`): **12 passed** (`0` failed, `0` skipped)

## 18. Remaining Limitations & Unverified Integrations

- Live Razorpay hosted checkout, live webhooks, and external WhatsApp order notifications were not executed against live external credentials.
- `order_items` does not yet store a dedicated `product_image_url_snapshot` column (documented as a proposed future migration).

## 19. Changes Intentionally Not Made

- No Alembic migrations, DDL statements, database role/grant changes, `.env*` edits, Docker changes, or `D:\Furrever\frontend` edits were made.

---

## Follow-Up: Targeted My Orders, Order Details UI & Live Order Tracking Improvements

### 1. My Orders — Single Local-Date Filter
- Updated [MyOrdersPanel.tsx](file:///D:/Furrever/frontend-upstream/src/components/dashboard/MyOrdersPanel.tsx) to replace the two side-by-side date inputs (`createdAfter` / `createdBefore`) with a single `Order date` (`dd-mm-yyyy`) input in a balanced 3-column filter bar (`sm:grid-cols-3`).
- Selecting a calendar date computes local start-of-day (`00:00:00.000`) and end-of-day (`23:59:59.999`) bounds before converting to ISO timestamps, avoiding UTC date-shift issues.

### 2. Order Details — Global Items Card Icon Alignment & Guest Access
- Updated [orders.$orderId.tsx](file:///D:/Furrever/frontend-upstream/src/routes/orders.$orderId.tsx) (`OrderDetailView`) to center the `size-16` icon container (`grid size-16 shrink-0 place-items-center`) and vertically align each item row (`flex items-center gap-4`) across all order and payment statuses.
- Removed the `beforeLoad` sign-in redirect on `/orders/$orderId` so guest customers with an order-scoped `HttpOnly` cookie can navigate directly to `/orders/$orderId` via **Track order** without being forced to log in (while backend `get_order` continues enforcing strict owner/guest authorization).

### 3. Order Placed — Live Order Tracking Timeline & Track Order Button
- Updated [order-placed.tsx](file:///D:/Furrever/frontend-upstream/src/routes/order-placed.tsx) (`OrderPlacedView`) to render a backend-driven `What happens next?` lifecycle timeline (`Order placed` → `Order confirmed` → `Processing` → `Shipped` → `Delivered`) with distinct `Order status` and `Payment status` indicators, no fabricated shipping dates/tracking numbers, and a functional **Track order** button linking to `/orders/$orderId`.
- Added 30-second background polling (`POLL_INTERVAL_MS = 30_000`) with monotonic `requestSeqRef` stale-response protection, automatic stop on terminal states (`delivered`, `cancelled`, `failed`, `refunded`), and `clearInterval` cleanup on unmount.

### 4. Verification Results
- `npx tsc --noEmit`: **Passed** (exit code `0`).
- `npm test -- --maxWorkers=1`: **15 test files passed, 102 tests passed** (`0` failed, `0` skipped), including:
  - [MyOrdersPanel.test.tsx](file:///D:/Furrever/frontend-upstream/src/components/dashboard/MyOrdersPanel.test.tsx) (4 tests)
  - [order-status.test.tsx](file:///D:/Furrever/frontend-upstream/src/test/order-status.test.tsx) (9 tests, including live polling/cleanup and all 42 `order_status × payment_status` combinations on `OrderDetailView`)
- `npm run build`: **Passed** (`vite build`, exit code `0`).

---

## Follow-Up: My Orders Filtering & Order Summary Calculation Fixes

### 1. Root Cause of My Orders Filter Failures
- In [MyOrdersPanel.tsx](file:///D:/Furrever/frontend-upstream/src/components/dashboard/MyOrdersPanel.tsx), the local calendar date end bound previously used `23:59:59.999` instead of a half-open `[start_of_selected_day, start_of_next_day)` interval, and rapid filter changes lacked a request-sequence guard (`requestSeqRef`) against stale responses.
- In [services.py](file:///D:/Furrever/backend/app/modules/commerce/services.py), `list_orders` used `<= created_before` instead of `< created_before` and did not validate normalized status filter values against canonical enums. Additionally, any running Docker API container started prior to `list_orders` filter additions would ignore unknown query parameters until rebuilt/restarted.

### 2. Frontend Filter-State & API Changes
- Updated [MyOrdersPanel.tsx](file:///D:/Furrever/frontend-upstream/src/components/dashboard/MyOrdersPanel.tsx):
  - Normalizes `orderStatus` and `paymentStatus` (`.trim().toLowerCase()`) and omits empty filters.
  - Computes half-open local calendar day boundaries `[YYYY-MM-DD 00:00:00.000, (YYYY-MM-DD + 1) 00:00:00.000)` converted to UTC ISO strings.
  - Resets `page` to `0` on any filter change and discards stale out-of-order responses via `requestSeqRef`.
  - Displays `My orders (total)` from the backend's filtered `total` count (`count_stmt` and `stmt` share `*filters`).
  - `Clear filters` resets `orderStatus`, `paymentStatus`, `orderDate`, and `page`.

### 3. Backend Query & Filter Corrections
- Updated `list_orders` in [services.py](file:///D:/Furrever/backend/app/modules/commerce/services.py):
  - Validates normalized `order_status` against `_VALID_ORDER_STATUSES` and `payment_status` against `_VALID_PAYMENT_STATUSES` (HTTP 422 on invalid non-empty values).
  - Applies all active filters with `AND` semantics (`where(*filters)`), using `Order.created_at >= created_after` and `Order.created_at < created_before`.
  - Uses identical `*filters` in both `count_stmt` and `stmt`.

### 4. Root Cause of Order Summary Financial Calculation Inconsistency
- Backend `create_order_with_guest_token` defaults to **Model B — Tax-inclusive pricing** (`COMMERCE_TAX_INCLUSIVE = true`, 18% GST): for a `₹2,499` (`249900` paise) item, `subtotal_minor_units` is `249900`, `tax_minor_units` is `(249900 * 1800) // 11800 = 38120` (`₹381`), and `total_minor_units` is `249900` (`₹2,499`).
- [orders.$orderId.tsx](file:///D:/Furrever/frontend-upstream/src/routes/orders.$orderId.tsx) previously rendered `Subtotal: ₹2,499`, `Tax: ₹381`, `Total: ₹2,499` without indicating that tax was already included in `Subtotal`.

### 5. Backend & Frontend Order Summary Corrections
- **Backend ([schemas.py](file:///D:/Furrever/backend/app/modules/commerce/schemas.py) & [services.py](file:///D:/Furrever/backend/app/modules/commerce/services.py)):**
  - Added `tax_inclusive: bool | None = None` to `OrderResponse` with `@model_validator(mode="after")` deriving it from `shipping_address_snapshot["tax_inclusive"]` (persisted on new orders) or historical financial invariants (`total == subtotal + shipping - discount` vs `+ tax`), without modifying historical records or database schemas.
- **Frontend ([commerce.ts](file:///D:/Furrever/frontend-upstream/src/lib/api/commerce.ts) & [orders.$orderId.tsx](file:///D:/Furrever/frontend-upstream/src/routes/orders.$orderId.tsx)):**
  - For tax-inclusive orders (`Model B`): displays `Subtotal (before tax)` (`₹2,118`), `Tax (included)` (`₹381`), `Subtotal (incl. tax)` (`₹2,499`), optional `Discount` / `Shipping`, and `Total` (`₹2,499`).
  - For tax-exclusive orders (`Model A`): displays `Subtotal`, optional `Discount`, optional `Shipping`, `Tax`, and `Total`.

### 6. Verification Results (Latest Runs)
- **Frontend (`D:\Furrever\frontend-upstream`):**
  - `npx tsc --noEmit`: **Passed** (exit code `0`)
  - `npm test -- --maxWorkers=1`: **15 test files passed, 104 tests passed** (`0` failed, `0` skipped), including [MyOrdersPanel.test.tsx](file:///D:/Furrever/frontend-upstream/src/components/dashboard/MyOrdersPanel.test.tsx) (5 tests) and [order-status.test.tsx](file:///D:/Furrever/frontend-upstream/src/test/order-status.test.tsx) (10 tests).
  - `npm run build`: **Passed** (`vite build`, exit code `0`).
- **Backend (`D:\Furrever\backend`):**
  - `pytest tests/unit/test_guest_order_authorization.py tests/unit/test_commerce_razorpay_and_mock.py -v` (with local test `DATABASE_URL` and `DB_SSL_MODE=disable`): **14 passed** (`0` failed, `0` skipped).

### 7. Files Changed
- [backend/app/modules/commerce/schemas.py](file:///D:/Furrever/backend/app/modules/commerce/schemas.py)
- [backend/app/modules/commerce/services.py](file:///D:/Furrever/backend/app/modules/commerce/services.py)
- [backend/tests/unit/test_guest_order_authorization.py](file:///D:/Furrever/backend/tests/unit/test_guest_order_authorization.py)
- [frontend-upstream/src/lib/api/commerce.ts](file:///D:/Furrever/frontend-upstream/src/lib/api/commerce.ts)
- [frontend-upstream/src/components/dashboard/MyOrdersPanel.tsx](file:///D:/Furrever/frontend-upstream/src/components/dashboard/MyOrdersPanel.tsx)
- [frontend-upstream/src/components/dashboard/MyOrdersPanel.test.tsx](file:///D:/Furrever/frontend-upstream/src/components/dashboard/MyOrdersPanel.test.tsx)
- [frontend-upstream/src/routes/orders.$orderId.tsx](file:///D:/Furrever/frontend-upstream/src/routes/orders.$orderId.tsx)
- [frontend-upstream/src/test/order-status.test.tsx](file:///D:/Furrever/frontend-upstream/src/test/order-status.test.tsx)
- [docs/PAWGANGS_COMMERCE_ARCHITECTURE_AND_MY_ORDERS_REPORT.md](file:///D:/Furrever/docs/PAWGANGS_COMMERCE_ARCHITECTURE_AND_MY_ORDERS_REPORT.md)

### 8. Remaining Limitations
- Full integration tests requiring a live PostgreSQL instance were not run against production/cloud databases; backend tests executed as isolated unit suites with mocked async DB sessions. Note that any running Docker `furrever-api-1` container must be rebuilt/restarted to serve the updated backend code.

---

## Follow-Up: Runtime Container Verification & 7-Order Strict AND Filtering Regression Tests

### 1. Runtime Root Cause Confirmed
- Inspecting the running local `furrever-api-1` container via `http://localhost:8000/openapi.json` and `docker exec furrever-api-1 grep -n "order_status" ...` revealed that `furrever-api-1` was running an older Docker image built before `order_status`, `payment_status`, `created_after`, and `created_before` were added to `GET /api/v1/orders`.
- Because FastAPI silently ignores undeclared query parameters, `GET /api/v1/orders?limit=10&offset=0&order_status=pending&payment_status=failed` was returning all customer orders unfiltered.
- Rebuilt and recreated only the local `api` service (`docker compose -f compose.yaml up -d --build --no-deps api`). Verified `http://localhost:8000/health` (`{"status":"ok"}`), `http://localhost:8000/ready` (`{"status":"ready"}`), and `http://localhost:8000/openapi.json` now exposing `['limit', 'offset', 'order_status', 'payment_status', 'created_after', 'created_before', 'authorization']` on `/api/v1/orders`.
- **Local DB Note:** `furrever-db-1` (`furever_local_dev`) is currently at Alembic revision `017` (`orders` table lacks revision `018` columns `guest_email`, `guest_phone`, `guest_access_token_hash`), so live PostgreSQL `orders` queries against `furever_local_dev` require running `alembic upgrade head` (to `018`) when authorized.

### 2. 7-Order Conflicting-Records Regression Tests
- Added [backend/tests/unit/test_my_orders_filtering.py](file:///D:/Furrever/backend/tests/unit/test_my_orders_filtering.py), which compiles real SQLAlchemy `SELECT` / `COUNT(*)` statements from `list_orders` and `GET /api/v1/orders` against an in-memory SQLite `orders` table seeded with 7 conflicting orders (`A: pending+failed`, `B: pending+captured`, `C: pending+cancelled`, `D: confirmed+failed`, `E: confirmed+captured`, `F: processing+failed`, `G: cancelled+failed`) plus another user's order, verifying strict `AND` combinations (`Pending+Failed` -> `[A]`, `Pending+Captured` -> `[B]`, `Pending+All` -> `[A,B,C]`, `All+Failed` -> `[A,D,F,G]`, `Confirmed+Failed` -> `[D]`, `All+All` -> 7, `Processing+Pending` -> 0), pagination, whitespace/case normalization, and `HTTP 422` on `"all"` / invalid statuses.
- Extended [frontend-upstream/src/components/dashboard/MyOrdersPanel.test.tsx](file:///D:/Furrever/frontend-upstream/src/components/dashboard/MyOrdersPanel.test.tsx) with a 7-order conflicting-records test verifying `My orders (N)` counts, rendered order numbers, `Clear filters`, and outgoing `listOrders` parameters.

### 3. Latest Verification Results
- **Frontend (`D:\Furrever\frontend-upstream`):**
  - `npx tsc --noEmit`: **Passed** (exit code `0`)
  - `npm test -- --maxWorkers=1`: **15 test files passed, 105 tests passed** (`0` failed, `0` skipped)
  - `npm run build`: **Passed** (`vite build`, exit code `0`)
- **Backend (`D:\Furrever\backend`):**
  - `pytest tests/unit/test_my_orders_filtering.py tests/unit/test_guest_order_authorization.py tests/unit/test_commerce_razorpay_and_mock.py -v` (with local test `DATABASE_URL` and `DB_SSL_MODE=disable`): **16 passed** (`0` failed, `0` skipped).

