# Furever — Backend Implementation Phase 1: Commerce API & Services Report

**Document Version:** 1.0.0  
**Date:** 2026-11-26  
**Status:** Complete & Verified  
**Scope:** Backend-Only (`D:\Furrever\backend`)  
**Databases:** `furever_demo` & `furever_test` at Alembic Revision `014`  
**Pre-Implementation Backup:** `data/backups/furever_demo_backup_pre_commerce_api_013.dump` (87,288 bytes)

---

## 1. Executive Summary

Implemented the modular commerce backend under `backend/app/modules/commerce/` and registered it under `/api/v1` in `backend/app/api/v1/router.py`. The implementation provides public product catalogue endpoints, authenticated persistent shopping cart APIs, transactional order creation with immutable purchase-time snapshots and concurrency-safe inventory locking, and a provider-independent payment and webhook verification abstraction.

In strict accordance with scope rules:
- **Zero frontend files** were modified (`D:\Furrever\frontend` and `pawww-pet-care-market-clean` remain untouched).
- **Real payment initiation and unconfigured checkout rules remain safely disabled** by default until gateway approval and commercial shipping/tax rules are confirmed.
- **Incomplete catalog products remain unpublished (`is_published=False`)** in `furever_demo` until production SKUs, stock levels, and hosted product images are confirmed by the client.

---

## 2. New & Modified Backend Files

| File | Purpose |
|---|---|
| `backend/migrations/versions/014_add_product_media_metadata.py` | Forward-only migration adding `tagline`, `image_url`, `gallery_urls`, and `highlights` to `products`. |
| `backend/app/modules/commerce/models.py` | Updated `Product` model with `tagline`, `image_url`, `gallery_urls`, and `highlights`. |
| `backend/app/modules/commerce/schemas.py` | Pydantic v2 request/response schemas for products, variants, cart, orders, payments, and webhooks. |
| `backend/app/modules/commerce/payment_provider.py` | `PaymentProvider` ABC, `UnconfiguredPaymentProvider` (default 503), and test-only `FakeTestPaymentProvider`. |
| `backend/app/modules/commerce/services.py` | Business logic: catalogue filtering, cart totals, `SELECT ... FOR UPDATE` inventory locking, order snapshots, idempotency, and webhook state machine. |
| `backend/app/modules/commerce/router.py` | FastAPI endpoints for `/products`, `/cart`, `/orders`, `/orders/{id}/payments`, and `/webhooks/payments/{provider_name}`. |
| `backend/app/modules/commerce/seed.py` | Idempotent `seed_collar_catalog()` preserving the 3 collars and 4 sizes (`XS`–`L`) from `pawww-pet-care-market-clean/src/lib/catalog.ts`. |
| `backend/app/api/v1/router.py` | Mounted `commerce_router` under `/api/v1`. |
| `backend/app/core/config.py` | Added `COMMERCE_CHECKOUT_ENABLED`, `COMMERCE_SHIPPING_MINOR_UNITS`, `COMMERCE_TAX_BASIS_POINTS`, `PAYMENT_PROVIDER`, `PAYMENT_WEBHOOK_SECRET`. |
| `backend/tests/integration/test_commerce_api.py` | 9 integration & contract tests covering OpenAPI, seeding, filtering, cart IDOR, checkout blocking, snapshots, concurrency, and webhook security. |

---

## 3. API Endpoints Implemented (`/api/v1`)

### Product Catalogue (Public)
- `GET /api/v1/products` — Paginated listing of `is_published=True` & `is_active=True` products, optional `category` filter, active variants, sizes, colours, and minimum price in minor units.
- `GET /api/v1/products/{slug}` — Full product detail including `tagline`, `description`, `image_url`, `gallery_urls`, `highlights`, `available_sizes`, `available_colours`, and active `variants` (`404` if unpublished or inactive).

### Shopping Cart (Authenticated)
- `GET /api/v1/cart` — Retrieve or initialize active cart with server-computed `subtotal_minor_units` and `item_count`.
- `POST /api/v1/cart/items` — Add variant or increment quantity (`1`–`99`), validating product/variant availability and tracked stock.
- `PATCH /api/v1/cart/items/{item_id}` — Update item quantity (`404` on cross-user access).
- `DELETE /api/v1/cart/items/{item_id}` — Remove line item (`404` on cross-user access).
- `DELETE /api/v1/cart` — Clear all items in the active cart.

### Orders & History (Authenticated)
- `POST /api/v1/orders` — Transactional cart-to-order conversion with idempotency (`idempotency_key`), `SELECT ... FOR UPDATE` + `populate_existing=True` variant locking, immutable `OrderItem` snapshots, and server-side minor-unit arithmetic.
- `GET /api/v1/orders` — Paginated customer order history, newest first.
- `GET /api/v1/orders/{order_id}` — Order detail with item snapshots and payment attempts (`404` on cross-customer access).

### Payments & Webhooks
- `POST /api/v1/orders/{order_id}/payments` — Initiates payment via `PaymentProvider` (`503 Service Unavailable` when unconfigured).
- `GET /api/v1/orders/{order_id}/payments` — Lists payment attempts for an owned order.
- `POST /api/v1/webhooks/payments/{provider_name}` — Verifies webhook signature (`403` on failure), deduplicates `(provider, provider_event_id)` via `payment_webhook_events`, and enforces monotonic payment status transitions (`409` on invalid backward transitions).

---

## 4. Database Models & Migration `014`

- **Models Used:** `Product`, `ProductVariant`, `Cart`, `CartItem`, `Order`, `OrderItem`, `Payment`, `PaymentWebhookEvent` (`backend/app/modules/commerce/models.py`).
- **Migration `014_add_product_media_metadata.py`:** Added `tagline` (`VARCHAR(255)`), `image_url` (`VARCHAR(500)`), `gallery_urls` (`JSONB`), and `highlights` (`JSONB`) to `products`.
- **Verification:** Upgrade `013 -> 014`, downgrade `014 -> 013`, and re-upgrade `013 -> 014` verified on `furever_test`; `furever_demo` upgraded cleanly to `014`.

---

## 5. Product Catalogue Import Status & Client Confirmation Needed

Executed `seed_collar_catalog(db, publish=False)` twice against `furever_demo`:
- Run 1: `{'products_created': 3, 'variants_created': 12}` (`powder-blue`, `blush-pink`, `charcoal` × `XS`, `S`, `M`, `L` at `249900`, `249900`, `269900` paise).
- Run 2: `{'products_created': 0, 'variants_created': 0}` (idempotent).

**Information Requiring Client Confirmation Before Publishing:**
1. **Production SKUs:** Currently using draft SKUs (`DRAFT-SKY01-{SIZE}`, `DRAFT-ROSE02-{SIZE}`, `DRAFT-INK03-{SIZE}`).
2. **Inventory / Stock Quantities:** Currently `inventory_tracking_enabled=False, stock_quantity=None`.
3. **Hosted Product Images & Gallery URLs:** `image_url` is `None` and `gallery_urls` is `[]` (new frontend currently bundles local `.jpg` assets via Vite rather than hosted media URLs).
4. **Commercial Checkout Rules:** Shipping fee (`COMMERCE_SHIPPING_MINOR_UNITS`), tax rate (`COMMERCE_TAX_BASIS_POINTS`), and `COMMERCE_CHECKOUT_ENABLED=True` must be configured before checkout is enabled.
5. **Payment Gateway Approval:** Gateway choice (Razorpay / Cashfree / Stripe), merchant keys, and webhook secret (`PAYMENT_PROVIDER`, `PAYMENT_WEBHOOK_SECRET`).

---

## 6. Security, Concurrency & Disabled Features

- **Ownership & IDOR Protection:** All cart, order, and payment read/write endpoints enforce `user_id == current_user.user_id` and return `404` for other users' resources.
- **No Client-Trusted Pricing or Payment Status:** Unit prices, subtotals, taxes, and totals are always computed server-side in integer minor units; clients cannot mark orders as paid.
- **Concurrency Safety:** `create_order_from_cart` locks `ProductVariant` rows in deterministic UUID order using `SELECT ... FOR UPDATE` with `populate_existing=True` so concurrent transactions always observe post-lock `stock_quantity`, preventing overselling.
- **Features Deliberately Left Disabled:**
  - `COMMERCE_CHECKOUT_ENABLED = False` (blocks `POST /api/v1/orders` with `422` until shipping/tax rules are configured).
  - `PAYMENT_PROVIDER = "unconfigured"` (blocks `POST /api/v1/orders/{id}/payments` with `503` until gateway credentials are configured).
  - Seeded products remain `is_published = False` until SKUs, stock, and hosted images are confirmed.

---

## 7. Automated Tests & Quality Gates

- **Ruff (`ruff check`):** `All checks passed!` across `app/modules/commerce`, `tests/integration/test_commerce_api.py`, `app/api/v1/router.py`, `app/core/config.py`.
- **Mypy (`mypy`):** `Success: no issues found in 9 source files`.
- **Pytest (`59 passed in 298.64s`, 0 failed):**
  - `tests/integration/test_commerce_api.py`: **9 passed** (OpenAPI contract, idempotent seeding, published/unpublished filtering, cart auth & IDOR, unconfigured checkout block, order snapshots/idempotency/ownership, concurrent inventory oversell prevention, 503 unconfigured payment, fake payment + webhook signature/dedup/invalid transition).
  - `tests/integration/test_commerce_schema.py`: **11 passed**.
  - Regression suites (`test_config.py`, `test_auth_security.py`, `test_pet_router.py`, `test_tag_router.py`, `test_finder_router.py`, `test_notifications_flow.py`, `test_readiness.py`): **39 passed**.
- **Limitation:** Browser-level frontend/backend commerce integration was not executed because `pawww-pet-care-market-clean` currently contains no API client or live commerce requests.


---

## 9. Checkout, Order Persistence & Razorpay Integration Update (2026-11-29)

### 9.1 New & Updated Endpoints (`/api/v1`)

| Method & Path | Auth | Purpose |
|---|---|---|
| `GET /commerce/config` | Public | Returns non-sensitive `checkout_enabled`, `payment_mode` (`disabled \| mock \| razorpay \| fake_test`), `currency`, `shipping_minor_units`, `tax_basis_points`, `tax_inclusive`, and `supported_methods`. |
| `POST /orders` | Authenticated | Converts active `Cart` or validated `items` (`slug` + `size` or `product_variant_id`) into a persisted `Order` + `OrderItem` snapshots using authoritative DB prices (`BigInteger` minor units), `COMMERCE_TAX_INCLUSIVE` handling, and `idempotency_key`. |
| `POST /orders/{order_id}/payments` | Authenticated | Initiates a payment attempt via `PaymentProvider` (`RazorpayPaymentProvider`, `MockPaymentProvider`, `FakeTestPaymentProvider`, or `503` on `UnconfiguredPaymentProvider`). |
| `POST /orders/{order_id}/payments/verify` | Authenticated | Verifies Razorpay Checkout callback (`HMAC-SHA256` over server-stored `provider_order_id + "|" + provider_payment_id`) + fetches gateway payment status/amount/currency before marking `captured` / `confirmed` and clearing the active cart; also handles explicit dev-only `mock` outcomes (`success`, `failed`, `cancelled`). |
| `POST /webhooks/payments/{provider_name}` | Public (signed) | Verifies `X-Razorpay-Signature` / `X-Mock-Signature` against raw request bytes before JSON parsing, deduplicates via `PaymentWebhookEvent`, matches `Payment` by `provider_payment_id` or `provider_order_id`, and handles out-of-order/duplicate transitions idempotently. |

### 9.2 Order & Payment Lifecycle

- **Order statuses:** `pending` -> `confirmed` (only upon confirmed `captured` payment) -> `processing` -> `shipped` -> `delivered` / `cancelled`.
- **Payment statuses:** `pending` -> `authorized` -> `captured` (or `failed` / `cancelled`) -> `partially_refunded` / `refunded`.
- **Cart clearing:** Active cart items are cleared **only** when payment capture is verified (`POST /orders/{order_id}/payments/verify` or verified `captured` webhook).

### 9.3 Environment Modes

| Mode | Required Env Vars |
|---|---|
| **Disabled (Default)** | `COMMERCE_CHECKOUT_ENABLED=false`, `PAYMENT_PROVIDER=unconfigured`, `PAYMENT_TEST_MODE=false` |
| **Local Mock Mode (Dev Only)** | `ENVIRONMENT=development`, `COMMERCE_CHECKOUT_ENABLED=true`, `COMMERCE_SHIPPING_MINOR_UNITS=0`, `COMMERCE_TAX_BASIS_POINTS=1800`, `COMMERCE_TAX_INCLUSIVE=true`, `PAYMENT_TEST_MODE=true` (blocked in `production`) |
| **Razorpay Test / Live Mode** | `COMMERCE_CHECKOUT_ENABLED=true`, `COMMERCE_SHIPPING_MINOR_UNITS=0`, `COMMERCE_TAX_BASIS_POINTS=1800`, `COMMERCE_TAX_INCLUSIVE=true`, `PAYMENT_PROVIDER=razorpay`, `PAYMENT_TEST_MODE=false`, `RAZORPAY_KEY_ID=...`, `RAZORPAY_KEY_SECRET=...`, `RAZORPAY_WEBHOOK_SECRET=...` |

Never place `RAZORPAY_KEY_SECRET` or `RAZORPAY_WEBHOOK_SECRET` in `VITE_*` variables.

### 9.4 Guest Checkout & Unapplied Migration (`018`)

- Live schemas (`furever_local_dev`, `furever_test`, `furever_demo`) currently require `orders.user_id NOT NULL`.
- Created unapplied Alembic migration `backend/migrations/versions/018_guest_checkout_and_payment_indexes.py` (`revision="018"`, `down_revision="017"`) with `upgrade()` / `downgrade()` to make `orders.user_id` nullable, add `guest_email`, `guest_phone`, and `guest_access_token_hash`, and add partial unique indexes on `payments(provider, provider_order_id)` and `payments(provider, provider_payment_id)`. Not applied to any database.
