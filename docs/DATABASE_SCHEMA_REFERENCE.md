# Furever — Complete Database Schema Reference (Alembic Revision `017`)

**Inspection Mode:** Strictly read-only catalog & source extraction  
**Databases Inspected:** `furever_test` (Revision **`017`**, `25` tables) & `furever_demo` (Revision **`015`**, `24` tables)  
**ORM Metadata Inspected:** `Base.metadata` (`24` application tables)

---

## 1. Database Overview

- **Engine:** PostgreSQL 15 (`asyncpg` driver via SQLAlchemy 2.x async).
- **Table Count:** `25` tables in `furever_test` (`017`) = `24` application tables + `alembic_version`; `24` tables in `furever_demo` (`015`) = `23` application tables + `alembic_version`.
- **Trigger / Function:** `trg_consent_records_immutable` (`BEFORE UPDATE OR DELETE` on `consent_records`) executing `prevent_consent_records_mutation()`.

---

## 2. Complete Table Inventory

| # | Table | Module / Domain | Purpose | In `015` (`furever_demo`) | In `017` (`furever_test`) | Created / Modified In |
|---:|---|---|---|---|---|---|
| 1 | `account_deletion_audits` | Auth & Lifecycle | Pseudonymous audit trail for pending, cancelled, and finalized account deletion requests (`ON DELETE RESTRICT`). | No | Yes | `016` |
| 2 | `alembic_version` | Infrastructure | Tracks applied Alembic schema migration revision. | Yes | Yes | `initial` |
| 3 | `cart_items` | Commerce | Line items inside a shopping cart referencing product variants. | Yes | Yes | `013` |
| 4 | `carts` | Commerce | Customer shopping carts (`active`, `converted`, `abandoned`). | Yes | Yes | `013` |
| 5 | `consent_records` | Auth & Compliance | Append-only immutable audit log of user legal/privacy consent acceptances. | Yes | Yes | `003 (ext 004)` |
| 6 | `email_verification_challenges` | Auth & Account | Time-bounded single-use email OTP verification challenges. | Yes | Yes | `002 (ext 004)` |
| 7 | `notification_outbox` | Notifications | Transactional outbox queue for external notifications (WhatsApp/SMS/email) with worker lease & backoff. | Yes | Yes | `009` |
| 8 | `notifications` | Notifications | In-dashboard owner notifications created immediately upon valid Finder tag resolution. | Yes | Yes | `009` |
| 9 | `oauth_identities` | Auth & Account | Linked external OAuth provider identities (Google, Apple). | Yes | Yes | `010` |
| 10 | `order_items` | Commerce | Immutable point-in-time product/variant price and metadata snapshots for placed orders. | Yes | Yes | `013` |
| 11 | `orders` | Commerce | Immutable customer order headers with shipping address, pricing totals, and idempotency key. | Yes | Yes | `013` |
| 12 | `password_reset_challenges` | Auth & Account | Time-bounded single-use SHA-256 password-reset token challenges. | Yes | Yes | `011` |
| 13 | `payment_webhook_events` | Commerce | Idempotent log of incoming payment gateway webhook events. | Yes | Yes | `013` |
| 14 | `payments` | Commerce | Payment gateway transaction attempts and lifecycle states per order. | Yes | Yes | `013` |
| 15 | `pet_field_visibility` | Pets | Per-pet allow-listed public/private field visibility overrides for Finder profiles. | Yes | Yes | `007` |
| 16 | `pets` | Pets | Owner pet profiles, medical/care details, lost-mode state, photo URL, and soft-delete timestamp. | Yes | Yes | `007 (ext 015)` |
| 17 | `phone_verification_challenges` | Auth & Account | Time-bounded single-use phone/WhatsApp OTP verification challenges. | Yes | Yes | `008` |
| 18 | `product_variants` | Commerce | Purchasable size/colour SKUs, pricing, and inventory tracking per product. | Yes | Yes | `013` |
| 19 | `products` | Commerce | Collar catalog product records, pricing, highlights, and media metadata. | Yes | Yes | `013 (ext 014)` |
| 20 | `refresh_sessions` | Auth & Account | Opaque rotating refresh token sessions with family-level reuse detection and stable session IDs (`sid`). | Yes | Yes | `002 (ext 005, 006)` |
| 21 | `scan_events` | Finder | QR/NFC recovery scan events with privacy-generalized coordinates (>=5 km), coarse area, and HMAC-hashed IP. | Yes | Yes | `007 (ext 009)` |
| 22 | `tag_assignments` | Tags | Assignment history linking claimed tags to pets (max 1 active `unassigned_at IS NULL` per tag). | Yes | Yes | `007 (idx 017)` |
| 23 | `tag_claims` | Tags | Ownership claim history linking physical tags to owners (max 1 `current` claim per tag). | Yes | Yes | `007 (idx 017)` |
| 24 | `tags` | Tags | Physical smart collar tags identified by keyed HMAC serial lookup and activation PIN hash. | Yes | Yes | `007` |
| 25 | `users` | Auth & Account | Core user account, credentials, verification status, alert preferences, and deletion lifecycle timestamps. | Yes | Yes | `002 (ext 008, 010, 012, 016)` |

---

## 3. Complete Column-Level Schema (`furever_test` Revision `017`)

### `account_deletion_audits`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `user_id` | `uuid` | NO | — | NO | `users.id` | RESTRICT | References `users.id` |
| `status` | `character varying(20)` | NO | `'pending'::character varying` | NO | — | — | Table column |
| `requested_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Table column |
| `scheduled_purge_at` | `timestamp with time zone` | NO | — | NO | — | — | Table column |
| `cancelled_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `finalized_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |
| `updated_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Last update timestamp (UTC) |

### `alembic_version`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `version_num` | `character varying(32)` | NO | — | YES | — | — | Table column |

### `cart_items`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `cart_id` | `uuid` | NO | — | NO | `carts.id` | CASCADE | References `carts.id` |
| `product_variant_id` | `uuid` | NO | — | NO | `product_variants.id` | RESTRICT | References `product_variants.id` |
| `quantity` | `integer` | NO | `1` | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |
| `updated_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Last update timestamp (UTC) |

### `carts`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `user_id` | `uuid` | NO | — | NO | `users.id` | CASCADE | References `users.id` |
| `status` | `character varying(20)` | NO | `'active'::character varying` | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |
| `updated_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Last update timestamp (UTC) |

### `consent_records`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `user_id` | `uuid` | NO | — | NO | `users.id` | RESTRICT | References `users.id` |
| `purpose` | `character varying(100)` | NO | — | NO | — | — | Table column |
| `policy_version` | `character varying(20)` | NO | — | NO | — | — | Table column |
| `decision` | `character varying(20)` | NO | — | NO | — | — | Table column |
| `occurred_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Table column |
| `metadata` | `json` | YES | — | NO | — | — | Table column |

### `email_verification_challenges`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `user_id` | `uuid` | NO | — | NO | `users.id` | RESTRICT | References `users.id` |
| `destination_hmac` | `character varying(256)` | NO | — | NO | — | — | Table column |
| `attempts` | `integer` | NO | `0` | NO | — | — | Table column |
| `consumer_state` | `character varying(20)` | NO | `'active'::character varying` | NO | — | — | Table column |
| `expires_at` | `timestamp with time zone` | NO | — | NO | — | — | Table column |
| `consumed_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `revoked_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |
| `otp_hash` | `character varying(128)` | YES | — | NO | — | — | Table column |

### `notification_outbox`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `owner_id` | `uuid` | NO | — | NO | `users.id` | CASCADE | References `users.id` |
| `scan_event_id` | `uuid` | NO | — | NO | `scan_events.id` | CASCADE | References `scan_events.id` |
| `tag_id` | `uuid` | NO | — | NO | `tags.id` | CASCADE | References `tags.id` |
| `notification_type` | `character varying(50)` | NO | `'scan_alert_email'::character varying` | NO | — | — | Table column |
| `recipient` | `character varying(255)` | NO | — | NO | — | — | Table column |
| `payload` | `json` | NO | — | NO | — | — | Table column |
| `status` | `character varying(20)` | NO | `'pending'::character varying` | NO | — | — | Table column |
| `attempts` | `integer` | NO | `0` | NO | — | — | Table column |
| `max_attempts` | `integer` | NO | `5` | NO | — | — | Table column |
| `next_attempt_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Table column |
| `last_error` | `character varying(500)` | YES | — | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |
| `sent_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `provider_message_id` | `character varying(64)` | YES | — | NO | — | — | Table column |
| `delivered_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |

### `notifications`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `owner_id` | `uuid` | NO | — | NO | `users.id` | CASCADE | References `users.id` |
| `pet_id` | `uuid` | NO | — | NO | `pets.id` | CASCADE | References `pets.id` |
| `tag_id` | `uuid` | NO | — | NO | `tags.id` | CASCADE | References `tags.id` |
| `scan_event_id` | `uuid` | NO | — | NO | `scan_events.id` | CASCADE | References `scan_events.id` |
| `title` | `character varying(128)` | NO | — | NO | — | — | Table column |
| `message` | `character varying(512)` | NO | — | NO | — | — | Table column |
| `coarse_location` | `character varying(255)` | YES | — | NO | — | — | Table column |
| `location_shared` | `boolean` | NO | `false` | NO | — | — | Table column |
| `is_read` | `boolean` | NO | `false` | NO | — | — | Table column |
| `read_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |

### `oauth_identities`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `user_id` | `uuid` | NO | — | NO | `users.id` | CASCADE | References `users.id` |
| `provider` | `character varying(30)` | NO | — | NO | — | — | Table column |
| `provider_subject` | `character varying(255)` | NO | — | NO | — | — | Table column |
| `email` | `character varying(255)` | YES | — | NO | — | — | Table column |
| `email_verified` | `boolean` | NO | `true` | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |
| `updated_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Last update timestamp (UTC) |

### `order_items`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `order_id` | `uuid` | NO | — | NO | `orders.id` | CASCADE | References `orders.id` |
| `product_id` | `uuid` | YES | — | NO | `products.id` | SET NULL | References `products.id` |
| `product_variant_id` | `uuid` | YES | — | NO | `product_variants.id` | SET NULL | References `product_variants.id` |
| `product_name_snapshot` | `character varying(150)` | NO | — | NO | — | — | Table column |
| `sku_snapshot` | `character varying(50)` | NO | — | NO | — | — | Table column |
| `selected_size` | `character varying(20)` | NO | — | NO | — | — | Table column |
| `selected_colour` | `character varying(50)` | NO | — | NO | — | — | Table column |
| `quantity` | `integer` | NO | — | NO | — | — | Table column |
| `unit_price_minor_units` | `bigint` | NO | — | NO | — | — | Table column |
| `total_minor_units` | `bigint` | NO | — | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |

### `orders`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `user_id` | `uuid` | NO | — | NO | `users.id` | RESTRICT | References `users.id` |
| `order_number` | `character varying(32)` | NO | — | NO | — | — | Table column |
| `order_status` | `character varying(20)` | NO | `'pending'::character varying` | NO | — | — | Table column |
| `payment_status` | `character varying(20)` | NO | `'pending'::character varying` | NO | — | — | Table column |
| `subtotal_minor_units` | `bigint` | NO | — | NO | — | — | Table column |
| `shipping_minor_units` | `bigint` | NO | `0` | NO | — | — | Table column |
| `discount_minor_units` | `bigint` | NO | `0` | NO | — | — | Table column |
| `tax_minor_units` | `bigint` | NO | `0` | NO | — | — | Table column |
| `total_minor_units` | `bigint` | NO | — | NO | — | — | Table column |
| `currency` | `character varying(3)` | NO | `'INR'::character varying` | NO | — | — | Table column |
| `shipping_address_snapshot` | `jsonb` | NO | — | NO | — | — | Table column |
| `idempotency_key` | `character varying(100)` | YES | — | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |
| `updated_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Last update timestamp (UTC) |

### `password_reset_challenges`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `user_id` | `uuid` | NO | — | NO | `users.id` | CASCADE | References `users.id` |
| `token_hash` | `character varying(64)` | NO | — | NO | — | — | Table column |
| `consumer_state` | `character varying(20)` | NO | `'active'::character varying` | NO | — | — | Table column |
| `expires_at` | `timestamp with time zone` | NO | — | NO | — | — | Table column |
| `consumed_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `revoked_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |

### `payment_webhook_events`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `provider` | `character varying(50)` | NO | — | NO | — | — | Table column |
| `provider_event_id` | `character varying(100)` | NO | — | NO | — | — | Table column |
| `event_type` | `character varying(100)` | NO | — | NO | — | — | Table column |
| `processing_status` | `character varying(30)` | NO | `'received'::character varying` | NO | — | — | Table column |
| `received_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Table column |
| `processed_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `payload_hash` | `character varying(64)` | NO | — | NO | — | — | Table column |

### `payments`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `order_id` | `uuid` | NO | — | NO | `orders.id` | CASCADE | References `orders.id` |
| `provider` | `character varying(50)` | NO | — | NO | — | — | Table column |
| `provider_payment_id` | `character varying(100)` | YES | — | NO | — | — | Table column |
| `provider_order_id` | `character varying(100)` | YES | — | NO | — | — | Table column |
| `amount_minor_units` | `bigint` | NO | — | NO | — | — | Table column |
| `currency` | `character varying(3)` | NO | `'INR'::character varying` | NO | — | — | Table column |
| `payment_status` | `character varying(30)` | NO | `'pending'::character varying` | NO | — | — | Table column |
| `idempotency_key` | `character varying(100)` | YES | — | NO | — | — | Table column |
| `failure_reason_code` | `character varying(100)` | YES | — | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |
| `updated_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Last update timestamp (UTC) |

### `pet_field_visibility`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `pet_id` | `uuid` | NO | — | NO | `pets.id` | CASCADE | References `pets.id` |
| `field_key` | `character varying(50)` | NO | — | NO | — | — | Table column |
| `is_public` | `boolean` | NO | — | NO | — | — | Table column |
| `updated_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Last update timestamp (UTC) |

### `pets`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `owner_id` | `uuid` | NO | — | NO | `users.id` | CASCADE | References `users.id` |
| `name` | `character varying(100)` | NO | — | NO | — | — | Table column |
| `species` | `character varying(50)` | NO | — | NO | — | — | Table column |
| `breed` | `character varying(100)` | YES | — | NO | — | — | Table column |
| `age_display` | `character varying(50)` | YES | — | NO | — | — | Table column |
| `gender` | `character varying(20)` | YES | — | NO | — | — | Table column |
| `coat_colour` | `character varying(50)` | YES | — | NO | — | — | Table column |
| `medical_information` | `text` | YES | — | NO | — | — | Table column |
| `care_instructions` | `text` | YES | — | NO | — | — | Table column |
| `temperament` | `character varying(255)` | YES | — | NO | — | — | Table column |
| `feeding_warnings` | `text` | YES | — | NO | — | — | Table column |
| `collar_colour` | `character varying(50)` | YES | — | NO | — | — | Table column |
| `distinguishing_features` | `text` | YES | — | NO | — | — | Table column |
| `responds_to_names` | `text` | YES | — | NO | — | — | Table column |
| `status` | `character varying(20)` | NO | `'normal'::character varying` | NO | — | — | Table column |
| `lost_message` | `text` | YES | — | NO | — | — | Table column |
| `photo_url` | `character varying(500)` | YES | — | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |
| `updated_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Last update timestamp (UTC) |
| `deleted_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |

### `phone_verification_challenges`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `user_id` | `uuid` | NO | — | NO | `users.id` | CASCADE | References `users.id` |
| `phone_number` | `character varying(32)` | NO | — | NO | — | — | Table column |
| `is_whatsapp_enabled` | `boolean` | NO | `true` | NO | — | — | Table column |
| `otp_hash` | `character varying(128)` | NO | — | NO | — | — | Table column |
| `attempts` | `integer` | NO | `0` | NO | — | — | Table column |
| `max_attempts` | `integer` | NO | `5` | NO | — | — | Table column |
| `consumer_state` | `character varying(20)` | NO | `'active'::character varying` | NO | — | — | Table column |
| `expires_at` | `timestamp with time zone` | NO | — | NO | — | — | Table column |
| `consumed_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `revoked_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |
| `last_sent_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Table column |

### `product_variants`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `product_id` | `uuid` | NO | — | NO | `products.id` | CASCADE | References `products.id` |
| `sku` | `character varying(50)` | NO | — | NO | — | — | Table column |
| `size` | `character varying(20)` | NO | — | NO | — | — | Table column |
| `colour` | `character varying(50)` | NO | — | NO | — | — | Table column |
| `price_minor_units` | `bigint` | NO | — | NO | — | — | Table column |
| `currency` | `character varying(3)` | NO | `'INR'::character varying` | NO | — | — | Table column |
| `inventory_tracking_enabled` | `boolean` | NO | `false` | NO | — | — | Table column |
| `stock_quantity` | `integer` | YES | — | NO | — | — | Table column |
| `is_active` | `boolean` | NO | `true` | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |
| `updated_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Last update timestamp (UTC) |

### `products`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `slug` | `character varying(100)` | NO | — | NO | — | — | Table column |
| `name` | `character varying(150)` | NO | — | NO | — | — | Table column |
| `description` | `text` | NO | — | NO | — | — | Table column |
| `category` | `character varying(50)` | NO | `'smart_collar'::character varying` | NO | — | — | Table column |
| `is_active` | `boolean` | NO | `true` | NO | — | — | Table column |
| `is_published` | `boolean` | NO | `true` | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |
| `updated_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Last update timestamp (UTC) |
| `tagline` | `character varying(255)` | YES | — | NO | — | — | Table column |
| `image_url` | `character varying(500)` | YES | — | NO | — | — | Table column |
| `gallery_urls` | `jsonb` | NO | `'[]'::jsonb` | NO | — | — | Table column |
| `highlights` | `jsonb` | NO | `'[]'::jsonb` | NO | — | — | Table column |

### `refresh_sessions`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `user_id` | `uuid` | NO | — | NO | `users.id` | RESTRICT | References `users.id` |
| `token_hash` | `character varying(128)` | NO | — | NO | — | — | Table column |
| `token_family_id` | `uuid` | NO | — | NO | — | — | Table column |
| `consumer_state` | `character varying(20)` | NO | `'active'::character varying` | NO | — | — | Table column |
| `expires_at` | `timestamp with time zone` | NO | — | NO | — | — | Table column |
| `absolute_expires_at` | `timestamp with time zone` | NO | — | NO | — | — | Table column |
| `consumed_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `revoked_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |
| `updated_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Last update timestamp (UTC) |
| `sid` | `uuid` | NO | — | NO | — | — | Table column |

### `scan_events`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `tag_id` | `uuid` | NO | — | NO | `tags.id` | CASCADE | References `tags.id` |
| `pet_id` | `uuid` | NO | — | NO | `pets.id` | CASCADE | References `pets.id` |
| `location_provenance` | `character varying(20)` | NO | `'none'::character varying` | NO | — | — | Table column |
| `coarse_area` | `character varying(255)` | YES | — | NO | — | — | Table column |
| `location_consent_status` | `character varying(20)` | NO | `'not_requested'::character varying` | NO | — | — | Table column |
| `disclosure_version` | `character varying(20)` | NO | `'v1.0'::character varying` | NO | — | — | Table column |
| `location_consent_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `ip_hash` | `character varying(64)` | YES | — | NO | — | — | Table column |
| `user_agent_hash` | `character varying(64)` | YES | — | NO | — | — | Table column |
| `idempotency_key` | `character varying(64)` | YES | — | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |
| `generalized_latitude` | `double precision` | YES | — | NO | — | — | Table column |
| `generalized_longitude` | `double precision` | YES | — | NO | — | — | Table column |
| `uncertainty_radius_meters` | `integer` | YES | — | NO | — | — | Table column |

### `tag_assignments`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `tag_id` | `uuid` | NO | — | NO | `tags.id` | CASCADE | References `tags.id` |
| `pet_id` | `uuid` | NO | — | NO | `pets.id` | CASCADE | References `pets.id` |
| `assigned_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Table column |
| `unassigned_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `assigned_by_user_id` | `uuid` | NO | — | NO | `users.id` | RESTRICT | References `users.id` |

### `tag_claims`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `tag_id` | `uuid` | NO | — | NO | `tags.id` | CASCADE | References `tags.id` |
| `owner_user_id` | `uuid` | NO | — | NO | `users.id` | RESTRICT | References `users.id` |
| `claimed_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Table column |
| `released_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `claim_status` | `character varying(20)` | NO | `'current'::character varying` | NO | — | — | Table column |

### `tags`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `serial_lookup_hmac` | `character varying(64)` | NO | — | NO | — | — | Table column |
| `display_serial` | `character varying(16)` | NO | — | NO | — | — | Table column |
| `hmac_key_version` | `character varying(10)` | NO | `'v1'::character varying` | NO | — | — | Table column |
| `activation_pin_hash` | `character varying(128)` | YES | — | NO | — | — | Table column |
| `state` | `character varying(20)` | NO | `'in_stock'::character varying` | NO | — | — | Table column |
| `failed_pin_attempts` | `integer` | NO | — | NO | — | — | Table column |
| `pin_locked_until` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `pin_consumed_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |
| `updated_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Last update timestamp (UTC) |

### `users`

| Column | PostgreSQL Type | Nullable | Default | Primary Key | Foreign Key | On Delete | Description |
|---|---|---|---|---|---|---|---|
| `id` | `uuid` | NO | — | YES | — | — | Primary UUID identifier |
| `email` | `character varying(255)` | NO | — | NO | — | — | Table column |
| `hashed_password` | `character varying(128)` | YES | — | NO | — | — | Table column |
| `status` | `character varying(20)` | NO | `'pending'::character varying` | NO | — | — | Table column |
| `email_verified_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `created_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Record creation timestamp (UTC) |
| `updated_at` | `timestamp with time zone` | NO | `now()` | NO | — | — | Last update timestamp (UTC) |
| `phone_number` | `character varying(32)` | YES | — | NO | — | — | Table column |
| `phone_verified_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `is_whatsapp_enabled` | `boolean` | NO | `true` | NO | — | — | Table column |
| `public_disclosure_acknowledged_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `sms_alerts_enabled` | `boolean` | NO | `false` | NO | — | — | Table column |
| `sms_alerts_enabled_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `whatsapp_alerts_enabled` | `boolean` | NO | `false` | NO | — | — | Table column |
| `whatsapp_alerts_enabled_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `deletion_requested_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `scheduled_purge_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |
| `deleted_at` | `timestamp with time zone` | YES | — | NO | — | — | Table column |

---

## 4. Primary and Foreign Keys

| Table | Constraint Name | Type | Local Column(s) | Referenced Table.Column | On Delete |
|---|---|---|---|---|---|
| `account_deletion_audits` | `account_deletion_audits_user_id_fkey` | FOREIGN KEY | `user_id` | `users.id` | RESTRICT |
| `account_deletion_audits` | `account_deletion_audits_pkey` | PRIMARY KEY | `id` | — | — |
| `alembic_version` | `alembic_version_pkc` | PRIMARY KEY | `version_num` | — | — |
| `cart_items` | `cart_items_cart_id_fkey` | FOREIGN KEY | `cart_id` | `carts.id` | CASCADE |
| `cart_items` | `cart_items_product_variant_id_fkey` | FOREIGN KEY | `product_variant_id` | `product_variants.id` | RESTRICT |
| `cart_items` | `cart_items_pkey` | PRIMARY KEY | `id` | — | — |
| `carts` | `carts_user_id_fkey` | FOREIGN KEY | `user_id` | `users.id` | CASCADE |
| `carts` | `carts_pkey` | PRIMARY KEY | `id` | — | — |
| `consent_records` | `consent_records_user_id_fkey` | FOREIGN KEY | `user_id` | `users.id` | RESTRICT |
| `consent_records` | `consent_records_pkey` | PRIMARY KEY | `id` | — | — |
| `email_verification_challenges` | `email_verification_challenges_user_id_fkey` | FOREIGN KEY | `user_id` | `users.id` | RESTRICT |
| `email_verification_challenges` | `email_verification_challenges_pkey` | PRIMARY KEY | `id` | — | — |
| `notification_outbox` | `notification_outbox_owner_id_fkey` | FOREIGN KEY | `owner_id` | `users.id` | CASCADE |
| `notification_outbox` | `notification_outbox_scan_event_id_fkey` | FOREIGN KEY | `scan_event_id` | `scan_events.id` | CASCADE |
| `notification_outbox` | `notification_outbox_tag_id_fkey` | FOREIGN KEY | `tag_id` | `tags.id` | CASCADE |
| `notification_outbox` | `notification_outbox_pkey` | PRIMARY KEY | `id` | — | — |
| `notifications` | `notifications_owner_id_fkey` | FOREIGN KEY | `owner_id` | `users.id` | CASCADE |
| `notifications` | `notifications_pet_id_fkey` | FOREIGN KEY | `pet_id` | `pets.id` | CASCADE |
| `notifications` | `notifications_scan_event_id_fkey` | FOREIGN KEY | `scan_event_id` | `scan_events.id` | CASCADE |
| `notifications` | `notifications_tag_id_fkey` | FOREIGN KEY | `tag_id` | `tags.id` | CASCADE |
| `notifications` | `notifications_pkey` | PRIMARY KEY | `id` | — | — |
| `oauth_identities` | `oauth_identities_user_id_fkey` | FOREIGN KEY | `user_id` | `users.id` | CASCADE |
| `oauth_identities` | `oauth_identities_pkey` | PRIMARY KEY | `id` | — | — |
| `order_items` | `order_items_order_id_fkey` | FOREIGN KEY | `order_id` | `orders.id` | CASCADE |
| `order_items` | `order_items_product_id_fkey` | FOREIGN KEY | `product_id` | `products.id` | SET NULL |
| `order_items` | `order_items_product_variant_id_fkey` | FOREIGN KEY | `product_variant_id` | `product_variants.id` | SET NULL |
| `order_items` | `order_items_pkey` | PRIMARY KEY | `id` | — | — |
| `orders` | `orders_user_id_fkey` | FOREIGN KEY | `user_id` | `users.id` | RESTRICT |
| `orders` | `orders_pkey` | PRIMARY KEY | `id` | — | — |
| `password_reset_challenges` | `password_reset_challenges_user_id_fkey` | FOREIGN KEY | `user_id` | `users.id` | CASCADE |
| `password_reset_challenges` | `password_reset_challenges_pkey` | PRIMARY KEY | `id` | — | — |
| `payment_webhook_events` | `payment_webhook_events_pkey` | PRIMARY KEY | `id` | — | — |
| `payments` | `payments_order_id_fkey` | FOREIGN KEY | `order_id` | `orders.id` | CASCADE |
| `payments` | `payments_pkey` | PRIMARY KEY | `id` | — | — |
| `pet_field_visibility` | `pet_field_visibility_pet_id_fkey` | FOREIGN KEY | `pet_id` | `pets.id` | CASCADE |
| `pet_field_visibility` | `pet_field_visibility_pkey` | PRIMARY KEY | `id` | — | — |
| `pets` | `pets_owner_id_fkey` | FOREIGN KEY | `owner_id` | `users.id` | CASCADE |
| `pets` | `pets_pkey` | PRIMARY KEY | `id` | — | — |
| `phone_verification_challenges` | `phone_verification_challenges_user_id_fkey` | FOREIGN KEY | `user_id` | `users.id` | CASCADE |
| `phone_verification_challenges` | `phone_verification_challenges_pkey` | PRIMARY KEY | `id` | — | — |
| `product_variants` | `product_variants_product_id_fkey` | FOREIGN KEY | `product_id` | `products.id` | CASCADE |
| `product_variants` | `product_variants_pkey` | PRIMARY KEY | `id` | — | — |
| `products` | `products_pkey` | PRIMARY KEY | `id` | — | — |
| `refresh_sessions` | `refresh_sessions_user_id_fkey` | FOREIGN KEY | `user_id` | `users.id` | RESTRICT |
| `refresh_sessions` | `refresh_sessions_pkey` | PRIMARY KEY | `id` | — | — |
| `scan_events` | `scan_events_pet_id_fkey` | FOREIGN KEY | `pet_id` | `pets.id` | CASCADE |
| `scan_events` | `scan_events_tag_id_fkey` | FOREIGN KEY | `tag_id` | `tags.id` | CASCADE |
| `scan_events` | `scan_events_pkey` | PRIMARY KEY | `id` | — | — |
| `tag_assignments` | `tag_assignments_assigned_by_user_id_fkey` | FOREIGN KEY | `assigned_by_user_id` | `users.id` | RESTRICT |
| `tag_assignments` | `tag_assignments_pet_id_fkey` | FOREIGN KEY | `pet_id` | `pets.id` | CASCADE |
| `tag_assignments` | `tag_assignments_tag_id_fkey` | FOREIGN KEY | `tag_id` | `tags.id` | CASCADE |
| `tag_assignments` | `tag_assignments_pkey` | PRIMARY KEY | `id` | — | — |
| `tag_claims` | `tag_claims_owner_user_id_fkey` | FOREIGN KEY | `owner_user_id` | `users.id` | RESTRICT |
| `tag_claims` | `tag_claims_tag_id_fkey` | FOREIGN KEY | `tag_id` | `tags.id` | CASCADE |
| `tag_claims` | `tag_claims_pkey` | PRIMARY KEY | `id` | — | — |
| `tags` | `tags_pkey` | PRIMARY KEY | `id` | — | — |
| `users` | `users_pkey` | PRIMARY KEY | `id` | — | — |

---

## 5. Unique and Check Constraints

| Table | Constraint Name | Type | Definition |
|---|---|---|---|
| `account_deletion_audits` | `ck_account_deletion_audits_lifecycle_timestamps` | CHECK | `CHECK (((((status)::text = 'pending'::text) AND (cancelled_at IS NULL) AND (finalized_at IS NULL)) OR (((status)::text = 'cancelled'::text) AND (cancelled_at IS NOT NULL) AND (finalized_at IS NULL)) OR (((status)::text = 'finalized'::text) AND (finalized_at IS NOT NULL) AND (cancelled_at IS NULL))))` |
| `account_deletion_audits` | `ck_account_deletion_audits_schedule_after_request` | CHECK | `CHECK ((scheduled_purge_at >= requested_at))` |
| `account_deletion_audits` | `ck_account_deletion_audits_status` | CHECK | `CHECK (((status)::text = ANY ((ARRAY['pending'::character varying, 'cancelled'::character varying, 'finalized'::character varying])::text[])))` |
| `cart_items` | `ck_cart_item_quantity_positive` | CHECK | `CHECK ((quantity > 0))` |
| `cart_items` | `uq_cart_items_cart_variant` | UNIQUE | `UNIQUE (cart_id, product_variant_id)` |
| `carts` | `ck_carts_status_valid` | CHECK | `CHECK (((status)::text = ANY ((ARRAY['active'::character varying, 'converted'::character varying, 'abandoned'::character varying])::text[])))` |
| `consent_records` | `ck_consent_decision` | CHECK | `CHECK (((decision)::text = ANY ((ARRAY['granted'::character varying, 'withdrawn'::character varying])::text[])))` |
| `consent_records` | `ck_consent_policy_version` | CHECK | `CHECK ((policy_version IS NOT NULL))` |
| `email_verification_challenges` | `ck_challenge_state` | CHECK | `CHECK (((consumer_state)::text = ANY ((ARRAY['active'::character varying, 'consumed'::character varying, 'revoked'::character varying])::text[])))` |
| `email_verification_challenges` | `ck_challenge_state_timestamps` | CHECK | `CHECK (((((consumer_state)::text = 'active'::text) AND (consumed_at IS NULL) AND (revoked_at IS NULL)) OR (((consumer_state)::text = 'consumed'::text) AND (consumed_at IS NOT NULL) AND (revoked_at IS NULL)) OR (((consumer_state)::text = 'revoked'::text) AND (revoked_at IS NOT NULL) AND (consumed_at IS NULL))))` |
| `oauth_identities` | `uq_oauth_identities_provider_subject` | UNIQUE | `UNIQUE (provider, provider_subject)` |
| `oauth_identities` | `uq_oauth_identities_user_provider` | UNIQUE | `UNIQUE (user_id, provider)` |
| `order_items` | `ck_order_item_quantity_positive` | CHECK | `CHECK ((quantity > 0))` |
| `order_items` | `ck_order_item_total_positive` | CHECK | `CHECK ((total_minor_units >= 0))` |
| `order_items` | `ck_order_item_unit_price_positive` | CHECK | `CHECK ((unit_price_minor_units >= 0))` |
| `orders` | `ck_orders_discount_positive` | CHECK | `CHECK ((discount_minor_units >= 0))` |
| `orders` | `ck_orders_order_status_valid` | CHECK | `CHECK (((order_status)::text = ANY ((ARRAY['pending'::character varying, 'confirmed'::character varying, 'processing'::character varying, 'shipped'::character varying, 'delivered'::character varying, 'cancelled'::character varying])::text[])))` |
| `orders` | `ck_orders_payment_status_valid` | CHECK | `CHECK (((payment_status)::text = ANY ((ARRAY['pending'::character varying, 'authorized'::character varying, 'captured'::character varying, 'failed'::character varying, 'cancelled'::character varying, 'partially_refunded'::character varying, 'refunded'::character varying])::text[])))` |
| `orders` | `ck_orders_shipping_positive` | CHECK | `CHECK ((shipping_minor_units >= 0))` |
| `orders` | `ck_orders_subtotal_positive` | CHECK | `CHECK ((subtotal_minor_units >= 0))` |
| `orders` | `ck_orders_tax_positive` | CHECK | `CHECK ((tax_minor_units >= 0))` |
| `orders` | `ck_orders_total_positive` | CHECK | `CHECK ((total_minor_units >= 0))` |
| `orders` | `orders_idempotency_key_key` | UNIQUE | `UNIQUE (idempotency_key)` |
| `orders` | `orders_order_number_key` | UNIQUE | `UNIQUE (order_number)` |
| `password_reset_challenges` | `ck_password_reset_challenge_state` | CHECK | `CHECK (((consumer_state)::text = ANY ((ARRAY['active'::character varying, 'consumed'::character varying, 'revoked'::character varying, 'expired'::character varying])::text[])))` |
| `password_reset_challenges` | `uq_password_reset_token_hash` | UNIQUE | `UNIQUE (token_hash)` |
| `payment_webhook_events` | `ck_payment_webhook_status_valid` | CHECK | `CHECK (((processing_status)::text = ANY ((ARRAY['received'::character varying, 'processed'::character varying, 'ignored'::character varying, 'failed'::character varying])::text[])))` |
| `payment_webhook_events` | `uq_payment_webhook_provider_event` | UNIQUE | `UNIQUE (provider, provider_event_id)` |
| `payments` | `ck_payments_amount_positive` | CHECK | `CHECK ((amount_minor_units >= 0))` |
| `payments` | `ck_payments_payment_status_valid` | CHECK | `CHECK (((payment_status)::text = ANY ((ARRAY['pending'::character varying, 'authorized'::character varying, 'captured'::character varying, 'failed'::character varying, 'cancelled'::character varying, 'partially_refunded'::character varying, 'refunded'::character varying])::text[])))` |
| `payments` | `payments_idempotency_key_key` | UNIQUE | `UNIQUE (idempotency_key)` |
| `pet_field_visibility` | `uq_pet_field_visibility_pet_field` | UNIQUE | `UNIQUE (pet_id, field_key)` |
| `phone_verification_challenges` | `ck_phone_challenge_state` | CHECK | `CHECK (((consumer_state)::text = ANY ((ARRAY['active'::character varying, 'consumed'::character varying, 'revoked'::character varying, 'expired'::character varying])::text[])))` |
| `product_variants` | `ck_variant_price_positive` | CHECK | `CHECK ((price_minor_units >= 0))` |
| `product_variants` | `ck_variant_stock_positive` | CHECK | `CHECK (((stock_quantity IS NULL) OR (stock_quantity >= 0)))` |
| `product_variants` | `product_variants_sku_key` | UNIQUE | `UNIQUE (sku)` |
| `product_variants` | `uq_variant_product_size_colour` | UNIQUE | `UNIQUE (product_id, size, colour)` |
| `products` | `products_slug_key` | UNIQUE | `UNIQUE (slug)` |
| `refresh_sessions` | `ck_refresh_sessions_state` | CHECK | `CHECK ((((consumed_at IS NULL) AND (revoked_at IS NULL)) OR ((consumed_at IS NOT NULL) AND (revoked_at IS NULL)) OR ((consumed_at IS NULL) AND (revoked_at IS NOT NULL))))` |
| `refresh_sessions` | `refresh_sessions_token_hash_key` | UNIQUE | `UNIQUE (token_hash)` |
| `scan_events` | `scan_events_idempotency_key_key` | UNIQUE | `UNIQUE (idempotency_key)` |

---

## 6. Indexes and Partial Indexes

| Table | Index Name | Unique | Primary | Definition (including Predicates) |
|---|---|---|---|---|
| `account_deletion_audits` | `account_deletion_audits_pkey` | YES | YES | `CREATE UNIQUE INDEX account_deletion_audits_pkey ON public.account_deletion_audits USING btree (id)` |
| `account_deletion_audits` | `ix_account_deletion_audits_pending_purge` | NO | NO | `CREATE INDEX ix_account_deletion_audits_pending_purge ON public.account_deletion_audits USING btree (scheduled_purge_at) WHERE ((status)::text = 'pending'::text)` |
| `account_deletion_audits` | `ix_account_deletion_audits_user_id` | NO | NO | `CREATE INDEX ix_account_deletion_audits_user_id ON public.account_deletion_audits USING btree (user_id)` |
| `account_deletion_audits` | `uq_account_deletion_audits_one_pending_per_user` | YES | NO | `CREATE UNIQUE INDEX uq_account_deletion_audits_one_pending_per_user ON public.account_deletion_audits USING btree (user_id) WHERE ((status)::text = 'pending'::text)` |
| `alembic_version` | `alembic_version_pkc` | YES | YES | `CREATE UNIQUE INDEX alembic_version_pkc ON public.alembic_version USING btree (version_num)` |
| `cart_items` | `cart_items_pkey` | YES | YES | `CREATE UNIQUE INDEX cart_items_pkey ON public.cart_items USING btree (id)` |
| `cart_items` | `ix_cart_items_cart_id` | NO | NO | `CREATE INDEX ix_cart_items_cart_id ON public.cart_items USING btree (cart_id)` |
| `cart_items` | `ix_cart_items_variant_id` | NO | NO | `CREATE INDEX ix_cart_items_variant_id ON public.cart_items USING btree (product_variant_id)` |
| `cart_items` | `uq_cart_items_cart_variant` | YES | NO | `CREATE UNIQUE INDEX uq_cart_items_cart_variant ON public.cart_items USING btree (cart_id, product_variant_id)` |
| `carts` | `carts_pkey` | YES | YES | `CREATE UNIQUE INDEX carts_pkey ON public.carts USING btree (id)` |
| `carts` | `ix_carts_user_id` | NO | NO | `CREATE INDEX ix_carts_user_id ON public.carts USING btree (user_id)` |
| `carts` | `uq_active_cart_per_user` | YES | NO | `CREATE UNIQUE INDEX uq_active_cart_per_user ON public.carts USING btree (user_id) WHERE ((status)::text = 'active'::text)` |
| `consent_records` | `consent_records_pkey` | YES | YES | `CREATE UNIQUE INDEX consent_records_pkey ON public.consent_records USING btree (id)` |
| `email_verification_challenges` | `email_verification_challenges_pkey` | YES | YES | `CREATE UNIQUE INDEX email_verification_challenges_pkey ON public.email_verification_challenges USING btree (id)` |
| `notification_outbox` | `ix_notification_outbox_owner_id` | NO | NO | `CREATE INDEX ix_notification_outbox_owner_id ON public.notification_outbox USING btree (owner_id)` |
| `notification_outbox` | `ix_notification_outbox_provider_msg_id` | NO | NO | `CREATE INDEX ix_notification_outbox_provider_msg_id ON public.notification_outbox USING btree (provider_message_id)` |
| `notification_outbox` | `ix_notification_outbox_status_next` | NO | NO | `CREATE INDEX ix_notification_outbox_status_next ON public.notification_outbox USING btree (status, next_attempt_at)` |
| `notification_outbox` | `ix_notification_outbox_tag_created` | NO | NO | `CREATE INDEX ix_notification_outbox_tag_created ON public.notification_outbox USING btree (tag_id, created_at)` |
| `notification_outbox` | `ix_notification_outbox_tag_id` | NO | NO | `CREATE INDEX ix_notification_outbox_tag_id ON public.notification_outbox USING btree (tag_id)` |
| `notification_outbox` | `notification_outbox_pkey` | YES | YES | `CREATE UNIQUE INDEX notification_outbox_pkey ON public.notification_outbox USING btree (id)` |
| `notifications` | `ix_notifications_owner_id` | NO | NO | `CREATE INDEX ix_notifications_owner_id ON public.notifications USING btree (owner_id)` |
| `notifications` | `ix_notifications_owner_read_created` | NO | NO | `CREATE INDEX ix_notifications_owner_read_created ON public.notifications USING btree (owner_id, is_read, created_at)` |
| `notifications` | `ix_notifications_pet_id` | NO | NO | `CREATE INDEX ix_notifications_pet_id ON public.notifications USING btree (pet_id)` |
| `notifications` | `ix_notifications_tag_id` | NO | NO | `CREATE INDEX ix_notifications_tag_id ON public.notifications USING btree (tag_id)` |
| `notifications` | `notifications_pkey` | YES | YES | `CREATE UNIQUE INDEX notifications_pkey ON public.notifications USING btree (id)` |
| `oauth_identities` | `ix_oauth_identities_user_id` | NO | NO | `CREATE INDEX ix_oauth_identities_user_id ON public.oauth_identities USING btree (user_id)` |
| `oauth_identities` | `oauth_identities_pkey` | YES | YES | `CREATE UNIQUE INDEX oauth_identities_pkey ON public.oauth_identities USING btree (id)` |
| `oauth_identities` | `uq_oauth_identities_provider_subject` | YES | NO | `CREATE UNIQUE INDEX uq_oauth_identities_provider_subject ON public.oauth_identities USING btree (provider, provider_subject)` |
| `oauth_identities` | `uq_oauth_identities_user_provider` | YES | NO | `CREATE UNIQUE INDEX uq_oauth_identities_user_provider ON public.oauth_identities USING btree (user_id, provider)` |
| `order_items` | `ix_order_items_order_id` | NO | NO | `CREATE INDEX ix_order_items_order_id ON public.order_items USING btree (order_id)` |
| `order_items` | `order_items_pkey` | YES | YES | `CREATE UNIQUE INDEX order_items_pkey ON public.order_items USING btree (id)` |
| `orders` | `ix_orders_idempotency_key` | NO | NO | `CREATE INDEX ix_orders_idempotency_key ON public.orders USING btree (idempotency_key)` |
| `orders` | `ix_orders_order_number` | NO | NO | `CREATE INDEX ix_orders_order_number ON public.orders USING btree (order_number)` |
| `orders` | `ix_orders_user_id` | NO | NO | `CREATE INDEX ix_orders_user_id ON public.orders USING btree (user_id)` |
| `orders` | `ix_orders_user_status` | NO | NO | `CREATE INDEX ix_orders_user_status ON public.orders USING btree (user_id, order_status)` |
| `orders` | `orders_idempotency_key_key` | YES | NO | `CREATE UNIQUE INDEX orders_idempotency_key_key ON public.orders USING btree (idempotency_key)` |
| `orders` | `orders_order_number_key` | YES | NO | `CREATE UNIQUE INDEX orders_order_number_key ON public.orders USING btree (order_number)` |
| `orders` | `orders_pkey` | YES | YES | `CREATE UNIQUE INDEX orders_pkey ON public.orders USING btree (id)` |
| `password_reset_challenges` | `ix_password_reset_user_state` | NO | NO | `CREATE INDEX ix_password_reset_user_state ON public.password_reset_challenges USING btree (user_id, consumer_state)` |
| `password_reset_challenges` | `password_reset_challenges_pkey` | YES | YES | `CREATE UNIQUE INDEX password_reset_challenges_pkey ON public.password_reset_challenges USING btree (id)` |
| `password_reset_challenges` | `uq_password_reset_token_hash` | YES | NO | `CREATE UNIQUE INDEX uq_password_reset_token_hash ON public.password_reset_challenges USING btree (token_hash)` |
| `payment_webhook_events` | `ix_payment_webhook_events_provider` | NO | NO | `CREATE INDEX ix_payment_webhook_events_provider ON public.payment_webhook_events USING btree (provider)` |
| `payment_webhook_events` | `ix_payment_webhook_events_status` | NO | NO | `CREATE INDEX ix_payment_webhook_events_status ON public.payment_webhook_events USING btree (processing_status)` |
| `payment_webhook_events` | `payment_webhook_events_pkey` | YES | YES | `CREATE UNIQUE INDEX payment_webhook_events_pkey ON public.payment_webhook_events USING btree (id)` |
| `payment_webhook_events` | `uq_payment_webhook_provider_event` | YES | NO | `CREATE UNIQUE INDEX uq_payment_webhook_provider_event ON public.payment_webhook_events USING btree (provider, provider_event_id)` |
| `payments` | `ix_payments_idempotency_key` | NO | NO | `CREATE INDEX ix_payments_idempotency_key ON public.payments USING btree (idempotency_key)` |
| `payments` | `ix_payments_order_id` | NO | NO | `CREATE INDEX ix_payments_order_id ON public.payments USING btree (order_id)` |
| `payments` | `ix_payments_provider_payment_id` | NO | NO | `CREATE INDEX ix_payments_provider_payment_id ON public.payments USING btree (provider_payment_id)` |
| `payments` | `payments_idempotency_key_key` | YES | NO | `CREATE UNIQUE INDEX payments_idempotency_key_key ON public.payments USING btree (idempotency_key)` |
| `payments` | `payments_pkey` | YES | YES | `CREATE UNIQUE INDEX payments_pkey ON public.payments USING btree (id)` |
| `pet_field_visibility` | `ix_pet_field_visibility_pet_id` | NO | NO | `CREATE INDEX ix_pet_field_visibility_pet_id ON public.pet_field_visibility USING btree (pet_id)` |
| `pet_field_visibility` | `pet_field_visibility_pkey` | YES | YES | `CREATE UNIQUE INDEX pet_field_visibility_pkey ON public.pet_field_visibility USING btree (id)` |
| `pet_field_visibility` | `uq_pet_field_visibility_pet_field` | YES | NO | `CREATE UNIQUE INDEX uq_pet_field_visibility_pet_field ON public.pet_field_visibility USING btree (pet_id, field_key)` |
| `pets` | `ix_pets_owner_deleted` | NO | NO | `CREATE INDEX ix_pets_owner_deleted ON public.pets USING btree (owner_id, deleted_at)` |
| `pets` | `ix_pets_owner_id` | NO | NO | `CREATE INDEX ix_pets_owner_id ON public.pets USING btree (owner_id)` |
| `pets` | `ix_pets_owner_status` | NO | NO | `CREATE INDEX ix_pets_owner_status ON public.pets USING btree (owner_id, status)` |
| `pets` | `pets_pkey` | YES | YES | `CREATE UNIQUE INDEX pets_pkey ON public.pets USING btree (id)` |
| `phone_verification_challenges` | `ix_phone_challenges_phone_created` | NO | NO | `CREATE INDEX ix_phone_challenges_phone_created ON public.phone_verification_challenges USING btree (phone_number, created_at)` |
| `phone_verification_challenges` | `ix_phone_challenges_user_state` | NO | NO | `CREATE INDEX ix_phone_challenges_user_state ON public.phone_verification_challenges USING btree (user_id, consumer_state)` |
| `phone_verification_challenges` | `ix_phone_verification_challenges_user_id` | NO | NO | `CREATE INDEX ix_phone_verification_challenges_user_id ON public.phone_verification_challenges USING btree (user_id)` |
| `phone_verification_challenges` | `phone_verification_challenges_pkey` | YES | YES | `CREATE UNIQUE INDEX phone_verification_challenges_pkey ON public.phone_verification_challenges USING btree (id)` |
| `product_variants` | `ix_product_variants_active` | NO | NO | `CREATE INDEX ix_product_variants_active ON public.product_variants USING btree (is_active)` |
| `product_variants` | `ix_product_variants_product_id` | NO | NO | `CREATE INDEX ix_product_variants_product_id ON public.product_variants USING btree (product_id)` |
| `product_variants` | `ix_product_variants_sku` | NO | NO | `CREATE INDEX ix_product_variants_sku ON public.product_variants USING btree (sku)` |
| `product_variants` | `product_variants_pkey` | YES | YES | `CREATE UNIQUE INDEX product_variants_pkey ON public.product_variants USING btree (id)` |
| `product_variants` | `product_variants_sku_key` | YES | NO | `CREATE UNIQUE INDEX product_variants_sku_key ON public.product_variants USING btree (sku)` |
| `product_variants` | `uq_variant_product_size_colour` | YES | NO | `CREATE UNIQUE INDEX uq_variant_product_size_colour ON public.product_variants USING btree (product_id, size, colour)` |
| `products` | `ix_products_published_active` | NO | NO | `CREATE INDEX ix_products_published_active ON public.products USING btree (is_published, is_active)` |
| `products` | `ix_products_slug` | NO | NO | `CREATE INDEX ix_products_slug ON public.products USING btree (slug)` |
| `products` | `products_pkey` | YES | YES | `CREATE UNIQUE INDEX products_pkey ON public.products USING btree (id)` |
| `products` | `products_slug_key` | YES | NO | `CREATE UNIQUE INDEX products_slug_key ON public.products USING btree (slug)` |
| `refresh_sessions` | `ix_refresh_sessions_sid` | NO | NO | `CREATE INDEX ix_refresh_sessions_sid ON public.refresh_sessions USING btree (sid)` |
| `refresh_sessions` | `ix_refresh_sessions_token_family` | NO | NO | `CREATE INDEX ix_refresh_sessions_token_family ON public.refresh_sessions USING btree (token_family_id)` |
| `refresh_sessions` | `refresh_sessions_pkey` | YES | YES | `CREATE UNIQUE INDEX refresh_sessions_pkey ON public.refresh_sessions USING btree (id)` |
| `refresh_sessions` | `refresh_sessions_token_hash_key` | YES | NO | `CREATE UNIQUE INDEX refresh_sessions_token_hash_key ON public.refresh_sessions USING btree (token_hash)` |
| `scan_events` | `ix_scan_events_pet_created` | NO | NO | `CREATE INDEX ix_scan_events_pet_created ON public.scan_events USING btree (pet_id, created_at)` |
| `scan_events` | `ix_scan_events_pet_id` | NO | NO | `CREATE INDEX ix_scan_events_pet_id ON public.scan_events USING btree (pet_id)` |
| `scan_events` | `ix_scan_events_tag_id` | NO | NO | `CREATE INDEX ix_scan_events_tag_id ON public.scan_events USING btree (tag_id)` |
| `scan_events` | `scan_events_idempotency_key_key` | YES | NO | `CREATE UNIQUE INDEX scan_events_idempotency_key_key ON public.scan_events USING btree (idempotency_key)` |
| `scan_events` | `scan_events_pkey` | YES | YES | `CREATE UNIQUE INDEX scan_events_pkey ON public.scan_events USING btree (id)` |
| `tag_assignments` | `ix_tag_assignments_active` | NO | NO | `CREATE INDEX ix_tag_assignments_active ON public.tag_assignments USING btree (tag_id, unassigned_at)` |
| `tag_assignments` | `ix_tag_assignments_pet_id` | NO | NO | `CREATE INDEX ix_tag_assignments_pet_id ON public.tag_assignments USING btree (pet_id)` |
| `tag_assignments` | `ix_tag_assignments_tag_id` | NO | NO | `CREATE INDEX ix_tag_assignments_tag_id ON public.tag_assignments USING btree (tag_id)` |
| `tag_assignments` | `tag_assignments_pkey` | YES | YES | `CREATE UNIQUE INDEX tag_assignments_pkey ON public.tag_assignments USING btree (id)` |
| `tag_assignments` | `uq_tag_assignments_one_active_per_tag` | YES | NO | `CREATE UNIQUE INDEX uq_tag_assignments_one_active_per_tag ON public.tag_assignments USING btree (tag_id) WHERE (unassigned_at IS NULL)` |
| `tag_claims` | `ix_tag_claims_owner_status` | NO | NO | `CREATE INDEX ix_tag_claims_owner_status ON public.tag_claims USING btree (owner_user_id, claim_status)` |
| `tag_claims` | `ix_tag_claims_owner_user_id` | NO | NO | `CREATE INDEX ix_tag_claims_owner_user_id ON public.tag_claims USING btree (owner_user_id)` |
| `tag_claims` | `ix_tag_claims_tag_id` | NO | NO | `CREATE INDEX ix_tag_claims_tag_id ON public.tag_claims USING btree (tag_id)` |
| `tag_claims` | `tag_claims_pkey` | YES | YES | `CREATE UNIQUE INDEX tag_claims_pkey ON public.tag_claims USING btree (id)` |
| `tag_claims` | `uq_tag_claims_one_current_per_tag` | YES | NO | `CREATE UNIQUE INDEX uq_tag_claims_one_current_per_tag ON public.tag_claims USING btree (tag_id) WHERE ((claim_status)::text = 'current'::text)` |
| `tags` | `ix_tags_display_serial` | YES | NO | `CREATE UNIQUE INDEX ix_tags_display_serial ON public.tags USING btree (display_serial)` |
| `tags` | `ix_tags_serial_lookup_hmac` | YES | NO | `CREATE UNIQUE INDEX ix_tags_serial_lookup_hmac ON public.tags USING btree (serial_lookup_hmac)` |
| `tags` | `tags_pkey` | YES | YES | `CREATE UNIQUE INDEX tags_pkey ON public.tags USING btree (id)` |
| `users` | `uq_users_email_case_insensitive` | YES | NO | `CREATE UNIQUE INDEX uq_users_email_case_insensitive ON public.users USING btree (lower((email)::text))` |
| `users` | `users_pkey` | YES | YES | `CREATE UNIQUE INDEX users_pkey ON public.users USING btree (id)` |

---

## 7. Triggers and Database Functions

- **Trigger `trg_consent_records_immutable`** on `consent_records`: `CREATE TRIGGER trg_consent_records_immutable BEFORE DELETE OR UPDATE ON public.consent_records FOR EACH ROW EXECUTE FUNCTION prevent_consent_records_mutation()`

**Function `prevent_consent_records_mutation()`:**
```sql
CREATE OR REPLACE FUNCTION public.prevent_consent_records_mutation()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
    BEGIN
        RAISE EXCEPTION 'consent_records is an append-only audit log; UPDATE and DELETE are prohibited';
    END;
    $function$
```

---

## 8. Mermaid ER Diagram

```mermaid
erDiagram
    users ||--o{ account_deletion_audits : "user_id"
    carts ||--o{ cart_items : "cart_id"
    product_variants ||--o{ cart_items : "product_variant_id"
    users ||--o{ carts : "user_id"
    users ||--o{ consent_records : "user_id"
    users ||--o{ email_verification_challenges : "user_id"
    users ||--o{ notification_outbox : "owner_id"
    scan_events ||--o{ notification_outbox : "scan_event_id"
    tags ||--o{ notification_outbox : "tag_id"
    users ||--o{ notifications : "owner_id"
    pets ||--o{ notifications : "pet_id"
    scan_events ||--o{ notifications : "scan_event_id"
    tags ||--o{ notifications : "tag_id"
    users ||--o{ oauth_identities : "user_id"
    orders ||--o{ order_items : "order_id"
    products ||--o{ order_items : "product_id"
    product_variants ||--o{ order_items : "product_variant_id"
    users ||--o{ orders : "user_id"
    users ||--o{ password_reset_challenges : "user_id"
    orders ||--o{ payments : "order_id"
    pets ||--o{ pet_field_visibility : "pet_id"
    users ||--o{ pets : "owner_id"
    users ||--o{ phone_verification_challenges : "user_id"
    products ||--o{ product_variants : "product_id"
    users ||--o{ refresh_sessions : "user_id"
    pets ||--o{ scan_events : "pet_id"
    tags ||--o{ scan_events : "tag_id"
    users ||--o{ tag_assignments : "assigned_by_user_id"
    pets ||--o{ tag_assignments : "pet_id"
    tags ||--o{ tag_assignments : "tag_id"
    users ||--o{ tag_claims : "owner_user_id"
    tags ||--o{ tag_claims : "tag_id"
```

---

## 9. Business Rules (Database-Enforced vs Application-Enforced)

### Database-Enforced Rules (PostgreSQL Constraints & Triggers)
- **Single active assignment per tag:** Partial unique index `uq_tag_assignments_one_active_per_tag` on `tag_assignments(tag_id) WHERE unassigned_at IS NULL`.
- **Single current claim per tag:** Partial unique index `uq_tag_claims_one_current_per_tag` on `tag_claims(tag_id) WHERE claim_status = 'current'`.
- **Single pending deletion audit per user:** Partial unique index `uq_account_deletion_audits_one_pending_per_user` on `account_deletion_audits(user_id) WHERE status = 'pending'` plus `ON DELETE RESTRICT` FK to `users(id)` and lifecycle `CHECK` constraints.
- **Consent immutability:** Trigger `trg_consent_records_immutable` raises an exception on any `UPDATE` or `DELETE` against `consent_records`.
- **Case-insensitive unique email:** Unique index `uq_users_email_case_insensitive` on `lower(email)`.
- **Refresh session state exclusivity:** Check constraint `ck_refresh_sessions_state` enforces mutually exclusive `consumed_at` / `revoked_at` timestamps.
- **Order & cart uniqueness:** Unique `orders.order_number`, `orders.idempotency_key`, `payments.idempotency_key`, `payment_webhook_events.provider_event_id`, and `cart_items(cart_id, product_variant_id)`.

### Application-Enforced Rules (FastAPI / Services / Redis)
- **Active-owner enforcement & global lock order:** `require_active_owner()` and `get_current_user()` acquire `users FOR SHARE` and require `status == 'active'` (`users -> account_deletion_audits -> pets -> tags -> tag_claims -> tag_assignments -> notification_outbox -> refresh_sessions`).
- **Pet deletion protection:** `delete_pet()` blocks soft-deletion (`409`) while any active `TagAssignment` exists.
- **Recovery privacy & 5 km generalization:** `resolve_finder_profile()` projects allow-listed fields via `pet_field_visibility`, suppresses contact links without verified phone + disclosure ack, and `record_finder_scan()` generalizes GPS to `>= 5,000 m` without storing raw GPS or raw IP.
- **Order snapshots & server-side pricing:** `create_order_from_cart()` locks `ProductVariant` rows in UUID order and writes immutable `order_items` snapshots.
- **Soft-delete user preservation:** `users` rows are never hard-deleted (protected by `ON DELETE RESTRICT` on `account_deletion_audits`, `tag_claims`, `tag_assignments`, `orders`, `refresh_sessions`, `consent_records`).

---

## 10. Sensitive-Data Classification

| Table | Data Classification | Sensitive Columns (No Values Printed) |
|---|---|---|
| `account_deletion_audits` | Audit records | `user_id`, `status`, `requested_at`, `scheduled_purge_at`, `cancelled_at`, `finalized_at` |
| `alembic_version` | Infrastructure metadata | None |
| `cart_items` | Commerce / financial records | `product_variant_id`, `quantity` |
| `carts` | Commerce / financial records | `user_id`, `status` |
| `consent_records` | Audit records, Personal metadata | `ip_hash`, `user_agent`, `consent_type`, `consent_version` |
| `email_verification_challenges` | Auth secrets & security metadata, Personal data | `email`, `otp_hash` |
| `notification_outbox` | Notification data, Personal data | `recipient`, `payload`, `provider_message_id` |
| `notifications` | Notification data | `title`, `message`, `coarse_location` |
| `oauth_identities` | Account data, Auth metadata | `provider_subject`, `provider_email` |
| `order_items` | Commerce / financial records | `product_name_snapshot`, `sku_snapshot`, `unit_price_minor_units` |
| `orders` | Commerce / financial records, Personal data | `shipping_name`, `shipping_phone`, `shipping_address_line1/2`, `shipping_postal_code`, `total_minor_units` |
| `password_reset_challenges` | Auth secrets & security metadata | `token_hash` |
| `payment_webhook_events` | Commerce / financial records, Audit records | `provider_event_id`, `payload_json` |
| `payments` | Commerce / financial records | `provider_order_id`, `provider_payment_id`, `amount_minor_units` |
| `pet_field_visibility` | Pet data | `field_key`, `is_public` |
| `pets` | Pet data | `name`, `medical_information`, `care_instructions`, `photo_url`, `lost_message` |
| `phone_verification_challenges` | Auth secrets & security metadata, Personal data | `phone_number`, `otp_hash` |
| `product_variants` | Commerce / catalog records | `sku`, `price_minor_units`, `stock_quantity` |
| `products` | Commerce / catalog records | Non-sensitive catalog metadata |
| `refresh_sessions` | Auth secrets & security metadata | `token_hash`, `token_family_id`, `sid` |
| `scan_events` | Recovery / location information | `generalized_latitude`, `generalized_longitude`, `coarse_area`, `ip_hash`, `user_agent` |
| `tag_assignments` | Tag inventory, Pet link | `tag_id`, `pet_id`, `assigned_by_user_id` |
| `tag_claims` | Tag inventory, Ownership audit | `tag_id`, `owner_user_id`, `claim_status` |
| `tags` | Tag inventory, Auth secrets | `serial_lookup_hmac`, `display_serial`, `activation_pin_hash` |
| `users` | Account data, Personal data, Auth secrets & metadata | `email`, `hashed_password`, `phone_number`, `deletion_requested_at`, `scheduled_purge_at`, `deleted_at` |

---

## 11. Revision `015` (`furever_demo`) vs `017` (`furever_test`) Comparison

- **Table added (`016`):** `account_deletion_audits` (present in `017`, absent in `015`).
- **Columns added (`016`):** `users.deletion_requested_at`, `users.scheduled_purge_at`, `users.deleted_at` (all nullable `timestamp with time zone`, present in `017`, absent in `015`).
- **Indexes added (`017`):** `uq_tag_assignments_one_active_per_tag` on `tag_assignments`, `uq_tag_claims_one_current_per_tag` on `tag_claims` (plus 4 `account_deletion_audits` indexes from `016`).
- **Constraints added (`016`):** `account_deletion_audits` PK, `ON DELETE RESTRICT` FK, and 3 `CHECK` constraints (`ck_account_deletion_audits_status`, `ck_account_deletion_audits_schedule_after_request`, `ck_account_deletion_audits_lifecycle_timestamps`).
- **Triggers:** Identical (`trg_consent_records_immutable` on `consent_records` in both `015` and `017`).
- **Unexpected drift:** None — all differences correspond strictly to migrations `016` and `017`.

---

## 12. Source-of-Truth Discrepancies and Limitations

- **ORM vs PostgreSQL Table Count:** `furever_test` has `25` tables (`24` ORM tables + `alembic_version`); `furever_demo` has `24` tables (`23` ORM tables + `alembic_version`).
- **Column Parity:** `0` column mismatches across all `24` ORM tables in `017`.
- **Index Naming / Presence Discrepancies (ORM `Base.metadata` vs `furever_test` `017`):**
  1. `cart_items`: PostgreSQL has `ix_cart_items_variant_id`; ORM defines `ix_cart_items_product_variant_id`.
  2. `payment_webhook_events`: PostgreSQL has `ix_payment_webhook_events_status`; ORM defines `ix_payment_webhook_events_processing_status`.
  3. `notification_outbox`: PostgreSQL has `ix_notification_outbox_provider_msg_id`; ORM additionally declares `ix_notification_outbox_provider_message_id` (`index=True`).
  4. `password_reset_challenges`: ORM declares `ix_password_reset_challenges_user_id` (`index=True`), which was not created in migration `011`.
  5. `payments`: ORM declares `ix_payments_provider_order_id` (`index=True`), which was not created in migration `013`.
- **Scope Note:** All findings above are documented read-only; no schema or ORM changes were made.
