# Furever — Commerce Database Schema Extension Report

**Document Version:** 1.0.0  
**Date:** 2026-11-23  
**Status:** Complete & Verified  
**Scope:** Database Layer Extension Only  
**Target Environments:**
- Development / Demo Database: `furever_demo` (PostgreSQL 16 on `localhost:5432`)
- Automated Testing Database: `furever_test` (PostgreSQL 16 on `localhost:5432`)
- Pre-Migration Alembic Revision: `012`
- Post-Migration Alembic Revision: `013`
- Verified Pre-Migration Backup: `data/backups/furever_demo_backup_pre_commerce_012.dump` (61,775 bytes)

---

## 1. Executive Summary

This engineering task strictly extended the existing Furever database schema with the necessary relational structures required for e-commerce functionality, including product cataloging, multi-attribute variants, active/archived shopping carts, line items, purchase orders with historical snapshots, payment audit logs, and gateway webhook idempotency tracking.

In accordance with strict boundary constraints:
- **Zero frontend changes** were made.
- **Zero API endpoints or HTTP routes** were registered in `app/api/v1/router.py`.
- **Zero backend service logic** was deployed outside database models and Alembic migrations.
- **Existing database integrity**: Existing tables (`users`, `pets`, `tags`, `scan_events`, `notifications`, `refresh_sessions`, `consent_records`) and demo accounts (`demo.owner@furever.com`) remain completely untouched and verified.
- **Legacy database isolation**: The older `furever` database was never modified.

All 8 new relational tables were applied via forward-only Alembic migration `013_create_commerce_tables.py`, fully verified for bidirectional migration safety (`012 -> 013 -> 012 -> 013`), and backed by an automated integration test suite (`tests/integration/test_commerce_schema.py`) validating all constraints, foreign key cascades, partial unique indexes, and snapshot immutability.

---

## 2. Pre-Migration Safety & Backup Verification

Before executing any DDL commands against `furever_demo`, a complete binary backup was created and validated:

- **Command Executed:**
  ```powershell
  docker exec -i furrever-db-1 pg_dump -U postgres -Fc furever_demo > D:\Furrever\data\backups\furever_demo_backup_pre_commerce_012.dump
  ```
- **Backup File:** `D:\Furrever\data\backups\furever_demo_backup_pre_commerce_012.dump`
- **File Size:** 61,775 bytes
- **Validation:** Executed `pg_restore -l` inside the container; verified 52 database items present, including baseline schema and demo user seed records.

---

## 3. Relational Schema Specification

All monetary values are strictly represented as **integers in minor units** (e.g. paisa for INR: `₹1,499.00 = 149900`) using `BigInteger` with database-level `CHECK (column >= 0)` constraints to eliminate floating-point representation bugs.

```mermaid
erDiagram
    users ||--o{ carts : "1:N (CASCADE)"
    users ||--o{ orders : "1:N (RESTRICT)"
    products ||--|{ product_variants : "1:N (CASCADE)"
    carts ||--|{ cart_items : "1:N (CASCADE)"
    product_variants ||--o{ cart_items : "1:N (RESTRICT)"
    orders ||--|{ order_items : "1:N (CASCADE)"
    products ||--o{ order_items : "1:N (SET NULL)"
    product_variants ||--o{ order_items : "1:N (SET NULL)"
    orders ||--o{ payments : "1:N (CASCADE)"
    payment_webhook_events
```

### 3.1. `products`
Root entity representing purchasable catalog items (e.g. smart collars, physical tags, accessories).

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | Primary Key, `default=gen_random_uuid()` | Unique product identifier |
| `slug` | `VARCHAR(120)` | `NOT NULL`, `UNIQUE`, Indexed | URL-safe slug (e.g. `smart-qr-collar-tag-pro`) |
| `name` | `VARCHAR(255)` | `NOT NULL` | Display name |
| `description` | `TEXT` | `NOT NULL` | Markdown or plain text description |
| `category` | `VARCHAR(64)` | `NOT NULL`, Indexed | Category classification (`tags`, `accessories`, etc.) |
| `is_active` | `BOOLEAN` | `NOT NULL`, `default=True` | Administrative availability switch |
| `is_published` | `BOOLEAN` | `NOT NULL`, `default=True` | Storefront catalog visibility |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `server_default=now()` | UTC creation timestamp |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, `server_default=now()` | UTC modification timestamp |

### 3.2. `product_variants`
Specific SKUs for a product, tracking size, colour, monetary pricing, and inventory.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | Primary Key, `default=gen_random_uuid()` | Unique variant identifier |
| `product_id` | `UUID` | `NOT NULL`, FK `products.id` `ON DELETE CASCADE` | Associated product |
| `sku` | `VARCHAR(64)` | `NOT NULL`, `UNIQUE`, Indexed | Unique stock-keeping unit (e.g. `TAG-BRASS-M`) |
| `size` | `VARCHAR(32)` | `NOT NULL` | Size specification (e.g. `S`, `M`, `L`, `Standard`) |
| `colour` | `VARCHAR(32)` | `NOT NULL` | Colour specification (e.g. `Brass`, `Matte Black`) |
| `price_minor_units` | `BIGINT` | `NOT NULL`, `CHECK (price_minor_units >= 0)` | Price in minor currency units (>= 0) |
| `currency` | `VARCHAR(3)` | `NOT NULL`, `default='INR'` | ISO 4217 3-letter currency code |
| `inventory_tracking_enabled` | `BOOLEAN` | `NOT NULL`, `default=True` | Whether stock levels are tracked |
| `stock_quantity` | `INTEGER` | `NULLABLE`, `CHECK (stock_quantity IS NULL OR stock_quantity >= 0)` | Available units in stock (>= 0) |
| `is_active` | `BOOLEAN` | `NOT NULL`, `default=True` | Active status of SKU |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `server_default=now()` | UTC creation timestamp |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, `server_default=now()` | UTC modification timestamp |

- **Table Constraints:**
  - `uq_variant_product_size_colour`: `UNIQUE (product_id, size, colour)` prevents duplicate specs for the same product.
  - `ck_variant_price_positive`: `CHECK (price_minor_units >= 0)`.
  - `ck_variant_stock_positive`: `CHECK (stock_quantity IS NULL OR stock_quantity >= 0)`.

### 3.3. `carts`
Shopping cart instance tied to a registered user.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | Primary Key, `default=gen_random_uuid()` | Unique cart identifier |
| `user_id` | `UUID` | `NOT NULL`, FK `users.id` `ON DELETE CASCADE` | Cart owner |
| `status` | `VARCHAR(32)` | `NOT NULL`, `default='active'`, `CHECK (status IN ('active', 'converted', 'abandoned'))` | Cart lifecycle status |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `server_default=now()` | UTC creation timestamp |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, `server_default=now()` | UTC modification timestamp |

- **Partial Unique Index:**
  - `uq_active_cart_per_user`: `CREATE UNIQUE INDEX uq_active_cart_per_user ON carts (user_id) WHERE status = 'active';`  
    *Guarantees each user has at most ONE active cart at any given moment, while permitting multiple historical converted or abandoned carts.*

### 3.4. `cart_items`
Individual items placed in a cart.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | Primary Key, `default=gen_random_uuid()` | Unique line item identifier |
| `cart_id` | `UUID` | `NOT NULL`, FK `carts.id` `ON DELETE CASCADE` | Associated cart |
| `product_variant_id` | `UUID` | `NOT NULL`, FK `product_variants.id` `ON DELETE RESTRICT` | Referenced variant |
| `quantity` | `INTEGER` | `NOT NULL`, `default=1`, `CHECK (quantity > 0)` | Quantity (> 0) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `server_default=now()` | UTC creation timestamp |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, `server_default=now()` | UTC modification timestamp |

- **Table Constraints:**
  - `uq_cart_item_cart_variant`: `UNIQUE (cart_id, product_variant_id)` ensures variant quantities are incremented rather than duplicated.
  - `ck_cart_item_quantity_positive`: `CHECK (quantity > 0)`.
  - **Foreign Key Behavior:** `ON DELETE RESTRICT` on `product_variant_id` prevents deleting a variant while an active cart contains it.

### 3.5. `orders`
Legally binding commercial order records.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | Primary Key, `default=gen_random_uuid()` | Unique order identifier |
| `user_id` | `UUID` | `NOT NULL`, FK `users.id` `ON DELETE RESTRICT` | Customer account |
| `order_number` | `VARCHAR(64)` | `NOT NULL`, `UNIQUE`, Indexed | Human-readable order reference (`FUR-ORD-YYYYMM-XXXX`) |
| `order_status` | `VARCHAR(32)` | `NOT NULL`, `default='pending'`, `CHECK (...)` | Status: `pending`, `confirmed`, `processing`, `shipped`, `delivered`, `cancelled` |
| `payment_status` | `VARCHAR(32)` | `NOT NULL`, `default='pending'`, `CHECK (...)` | Status: `pending`, `authorized`, `captured`, `failed`, `cancelled`, `partially_refunded`, `refunded` |
| `subtotal_minor_units` | `BIGINT` | `NOT NULL`, `CHECK (>= 0)` | Net subtotal in minor units |
| `shipping_minor_units` | `BIGINT` | `NOT NULL`, `default=0`, `CHECK (>= 0)` | Shipping fee in minor units |
| `discount_minor_units` | `BIGINT` | `NOT NULL`, `default=0`, `CHECK (>= 0)` | Discount in minor units |
| `tax_minor_units` | `BIGINT` | `NOT NULL`, `default=0`, `CHECK (>= 0)` | Tax in minor units |
| `total_minor_units` | `BIGINT` | `NOT NULL`, `CHECK (>= 0)` | Grand total in minor units |
| `currency` | `VARCHAR(3)` | `NOT NULL`, `default='INR'` | ISO 4217 currency |
| `shipping_address_snapshot`| `JSONB` | `NOT NULL` | Frozen shipping address at checkout |
| `idempotency_key` | `VARCHAR(128)`| `NOT NULL`, `UNIQUE`, Indexed | Client/API idempotency key |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `server_default=now()`, Indexed | UTC placement timestamp |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, `server_default=now()` | UTC modification timestamp |

- **Foreign Key Convention:** `users -> orders` uses `ON DELETE RESTRICT` to protect legal financial audit trails against accidental customer account deletion.

### 3.6. `order_items`
Snapshot-based line items for executed orders.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | Primary Key, `default=gen_random_uuid()` | Unique line item identifier |
| `order_id` | `UUID` | `NOT NULL`, FK `orders.id` `ON DELETE CASCADE` | Associated order |
| `product_id` | `UUID` | `NULLABLE`, FK `products.id` `ON DELETE SET NULL` | Weak link to catalog product |
| `product_variant_id` | `UUID` | `NULLABLE`, FK `product_variants.id` `ON DELETE SET NULL` | Weak link to catalog variant |
| `product_name_snapshot` | `VARCHAR(255)` | `NOT NULL` | Frozen product name at time of purchase |
| `sku_snapshot` | `VARCHAR(64)` | `NOT NULL` | Frozen SKU at time of purchase |
| `selected_size` | `VARCHAR(32)` | `NOT NULL` | Frozen size attribute |
| `selected_colour` | `VARCHAR(32)` | `NOT NULL` | Frozen colour attribute |
| `quantity` | `INTEGER` | `NOT NULL`, `CHECK (quantity > 0)` | Units purchased |
| `unit_price_minor_units`| `BIGINT` | `NOT NULL`, `CHECK (>= 0)` | Unit price charged |
| `total_minor_units` | `BIGINT` | `NOT NULL`, `CHECK (>= 0)` | Line item total charged |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `server_default=now()` | UTC creation timestamp |

- **Immutability Guarantee:** By storing snapshotted name, SKU, attributes, and unit prices, and configuring `ON DELETE SET NULL` for `product_id` and `product_variant_id`, historical orders can never be altered or corrupted if a catalog product or variant is subsequently modified or deleted.

### 3.7. `payments`
Audit log of payment attempts and gateway transactions.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | Primary Key, `default=gen_random_uuid()` | Unique payment attempt identifier |
| `order_id` | `UUID` | `NOT NULL`, FK `orders.id` `ON DELETE CASCADE` | Associated order |
| `provider` | `VARCHAR(64)` | `NOT NULL` | Gateway provider (`mock_payment`, `razorpay`, `stripe`) |
| `provider_payment_id` | `VARCHAR(128)`| `NULLABLE`, Indexed | Gateway payment ID |
| `provider_order_id` | `VARCHAR(128)`| `NULLABLE`, Indexed | Gateway order ID |
| `amount_minor_units` | `BIGINT` | `NOT NULL`, `CHECK (amount_minor_units >= 0)` | Payment amount in minor units |
| `currency` | `VARCHAR(3)` | `NOT NULL`, `default='INR'` | Currency code |
| `payment_status` | `VARCHAR(32)` | `NOT NULL`, `default='pending'`, `CHECK (...)` | Status: `pending`, `authorized`, `captured`, `failed`, `cancelled`, `partially_refunded`, `refunded` |
| `idempotency_key` | `VARCHAR(128)`| `NULLABLE`, `UNIQUE`, Indexed | Payment transaction idempotency key |
| `failure_reason_code` | `VARCHAR(64)` | `NULLABLE` | Gateway failure code |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `server_default=now()` | UTC creation timestamp |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, `server_default=now()` | UTC modification timestamp |

### 3.8. `payment_webhook_events`
Audit log and deduplication ledger for gateway webhook deliveries.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | Primary Key, `default=gen_random_uuid()` | Unique event record identifier |
| `provider` | `VARCHAR(64)` | `NOT NULL` | Gateway provider name |
| `provider_event_id` | `VARCHAR(128)`| `NOT NULL` | Gateway delivery event ID |
| `event_type` | `VARCHAR(64)` | `NOT NULL` | Webhook event type (e.g. `payment.captured`) |
| `processing_status` | `VARCHAR(32)` | `NOT NULL`, `default='received'`, `CHECK (processing_status IN ('received', 'processed', 'ignored', 'failed'))` | Idempotent handler state |
| `received_at` | `TIMESTAMPTZ` | `NOT NULL`, `server_default=now()` | UTC delivery timestamp |
| `processed_at` | `TIMESTAMPTZ` | `NULLABLE` | UTC completion timestamp |
| `payload_hash` | `VARCHAR(64)` | `NOT NULL` | SHA-256 hash of raw webhook payload |

- **Table Constraints:**
  - `uq_payment_webhook_provider_event`: `UNIQUE (provider, provider_event_id)` guarantees gateway webhooks are never processed multiple times.

---

## 4. Migration Execution & Safety Verification

The Alembic migration script `013_create_commerce_tables.py` was tested through multiple full upgrade/downgrade cycles.

### 4.1. Migration Cycle on `furever_test`
```powershell
$env:DATABASE_URL="postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/furever_test"
alembic downgrade 012   # Clean drop of all 8 tables and partial indexes
alembic upgrade 013     # Clean creation of all 8 tables, indexes, and constraints
```
- **Result:** Downgrade `013 -> 012` and upgrade `012 -> 013` executed with code 0 and transactional DDL.

### 4.2. Migration Cycle on `furever_demo`
```powershell
$env:DATABASE_URL="postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/furever_demo"
alembic downgrade 012
alembic upgrade 013
```
- **Result:** Successfully upgraded `furever_demo` to revision `013`.

### 4.3. Data Integrity Verification on `furever_demo`
Inspected table counts and sample rows on `furever_demo` post-migration:
- `users`: 1 row (Demo user `demo.owner@furever.com`, status `active`, verified).
- `pets`: Intact.
- `tags`: Intact.
- `scan_events`: Intact.
- `notifications`: Intact.
- `products`, `product_variants`, `carts`, `cart_items`, `orders`, `order_items`, `payments`, `payment_webhook_events`: 0 rows (ready for catalog seeding and order flows).

---

## 5. Automated Database Schema Integration Tests

Created `backend/tests/integration/test_commerce_schema.py` targeting `furever_test`.

### 5.1. Test Cases Implemented

1. **`test_product_and_variant_creation`**: Verifies product and variant model insertion, UUID PK generation, default flags (`is_active=True`, `is_published=True`), and timestamp initialization.
2. **`test_variant_negative_price_rejected`**: Verifies `ck_variant_price_positive` rejects negative prices (`price_minor_units < 0`) with `IntegrityError`.
3. **`test_variant_duplicate_sku_rejected`**: Verifies SKU unique constraint prevents duplicate SKU values across variants.
4. **`test_variant_duplicate_size_colour_rejected`**: Verifies `uq_variant_product_size_colour` rejects inserting duplicate `(product_id, size, colour)` combinations.
5. **`test_active_cart_per_user_uniqueness`**: Verifies partial unique index `uq_active_cart_per_user` rejects multiple `status='active'` carts for the same user, but allows a new active cart after the previous cart transitions to `converted` or `abandoned`.
6. **`test_cart_item_constraints`**: Verifies positive quantity check constraint (`quantity > 0` rejects 0) and unique constraint `uq_cart_item_cart_variant` rejecting duplicate variants in the same cart.
7. **`test_cart_cascade_and_variant_restrict`**: Verifies deleting a cart cascades to its `cart_items`, and deleting a variant currently referenced in an active cart is `RESTRICTED` by foreign key constraints.
8. **`test_order_creation_and_snapshots`**: Verifies order placement, JSONB address snapshot storage, line item snapshot fields (`product_name_snapshot`, `sku_snapshot`, unit price, total), and verifies `ON DELETE SET NULL` behavior: deleting catalog products/variants sets foreign keys to `NULL` while retaining all snapshotted order item data intact.
9. **`test_order_user_delete_restricted`**: Verifies `ON DELETE RESTRICT` on `orders.user_id`, preventing hard deletion of user accounts with historical purchase orders.
10. **`test_order_check_constraints`**: Verifies check constraints reject invalid `order_status` values and negative monetary amounts (`total_minor_units < 0`).
11. **`test_payment_and_webhook_constraints`**: Verifies payment record creation, positive amount constraint, and webhook idempotency constraint `uq_payment_webhook_provider_event` rejecting duplicate `(provider, provider_event_id)` webhook deliveries.

### 5.2. Test Results

- **Commerce Schema Suite:**
  ```text
  tests/integration/test_commerce_schema.py: 11 passed in 52.41s
  ```
- **Static Analysis & Linting:**
  ```text
  ruff check app/modules/commerce tests/integration/test_commerce_schema.py -> 0 errors
  mypy app/modules/commerce -> Success: no issues found in 2 source files
  ```
- **Regression Suite Across App Modules:**
  ```text
  tests/unit/test_config.py: 8 passed
  tests/unit/test_auth_security.py: 14 passed
  tests/integration/test_readiness.py: 2 passed
  tests/integration/test_commerce_schema.py: 11 passed
  Total: 35 passed in 162.52s, 0 failures, 0 regressions
  ```

---

## 6. Deliverables & Artifacts Summary

| Artifact | Location | Status |
| :--- | :--- | :--- |
| **SQLAlchemy Models** | `backend/app/modules/commerce/models.py` | Complete, fully typed with Mapped |
| **Alembic Migration** | `backend/migrations/versions/013_create_commerce_tables.py` | Verified forward and backward |
| **Alembic Env Import** | `backend/migrations/env.py` | Registered commerce models |
| **Database Integration Tests** | `backend/tests/integration/test_commerce_schema.py` | 11/11 tests passing |
| **Verified Demo DB Backup** | `data/backups/furever_demo_backup_pre_commerce_012.dump` | 61,775 bytes, verified |
| **Architecture Documentation** | `docs/COMMERCE_DATABASE_SCHEMA_REPORT.md` | Published |
| **Project Checklist** | `docs/TODO.md` | Updated |

The database layer for Furever commerce is fully extended, validated, and ready for future service logic, API endpoints, and frontend integration phases.
