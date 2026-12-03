# Pawgangs — Cloud Schema Migration Execution Report

**Date:** 2026-12-01  
**Working Directory:** `D:\Furrever`  
**Git Branch:** `auth-checkout`  
**Target Revision:** `018` (`018 (head)`)  
**Final Status:** **SUCCESS — MIGRATED TO ALEMBIC `018` (`pawgangs-cloud-api-1` STOPPED FOR SECURITY)**

---

## 1. Executive Summary & Final Status

The initial schema deployment to the Supabase cloud PostgreSQL database succeeded cleanly from the empty baseline through Alembic revision `018` (`alembic upgrade head`). All **25** `public` tables (`24` application tables matching `Base.metadata` + `alembic_version`), `32` foreign-key constraints, `14` unique constraints, `97` indexes (including revision `018` partial unique indexes on `payments`), guest-checkout columns on `orders`, and the `trg_consent_records_immutable` trigger were verified in a read-only post-migration inspection.

Per Phase 8 security rules, because `pawgangs-cloud-api-1` was configured with the administrative `postgres` database role, **`pawgangs-cloud-api-1` was stopped** after verification and must remain stopped until a dedicated least-privilege runtime role (`furrever_app`) and Supabase Data API / PostgREST restrictions are configured. All six local containers remain healthy and completely untouched.

---

## 2. Preflight, Docker, CA Certificate & TLS Verification

- **Docker Availability:** Docker Engine running (`Up 2 minutes (healthy)` on `pawgangs-cloud-api-1` and all 6 local containers at preflight; cloud worker absent/stopped).
- **Host CA Certificate:** `D:\Data\pawgang-secrets\prod-ca-2021.crt` verified present and readable (`Supabase Inc`, `CN=Supabase Root 2021 CA`, valid `Apr 28 10:56:53 2021 GMT` – `Apr 26 10:56:53 2031 GMT`).
- **Container CA Mount:** `/run/certs/supabase-root-ca.pem` verified readable inside `pawgangs-cloud-api-1`.
- **Cloud Connection & TLS Settings:**
  - Driver: `postgresql+asyncpg`
  - Endpoint: Supabase Session Pooler (`*.pooler.supabase.com`), port `5432`
  - `DB_SSL_MODE=verify-full`
  - `DB_POOL_MODE=session`
  - `LOCAL_STORAGE_DIR=/app/data/cloud-uploads` (mounted)
  - Redis DB: `1`
  - `COMMERCE_CHECKOUT_ENABLED=false`, `PAYMENT_TEST_MODE=false`

---

## 3. Cloud Database Identity & Pre-Migration Baseline

Verified inside `SET TRANSACTION READ ONLY` (`SHOW transaction_read_only = on`):
- **Server Version:** `PostgreSQL 17.12 on aarch64-unknown-linux-gnu, compiled by gcc (GCC) 15.2.0, 64-bit`
- **Database:** `postgres`
- **Current Role:** `postgres`
- **Current Schema:** `public`
- **Pre-Migration Tables in `public`:** `0` (`[]`; `alembic_version` absent)

---

## 4. Migration Execution Details

- **Command:** `docker exec pawgangs-cloud-api-1 alembic upgrade head`
- **Start Timestamp:** `2026-12-01T23:11:00.8407765+05:30`
- **End Timestamp:** `2026-12-01T23:11:15.3859761+05:30`
- **Result:** **SUCCESS** (exit code `0`, `0` errors)
- **Revisions Executed (18 total):**
  `<base> -> 38b4f768b1e7 -> 002 -> 003 -> 004 -> 005 -> 006 -> 007 -> 008 -> 009 -> 010 -> 011 -> 012 -> 013 -> 014 -> 015 -> 016 -> 017 -> 018`
- **Final Revision:** `alembic current` = `018 (head)`, `alembic heads` = `018 (head)`, `alembic_version.version_num` = `'018'`.

---

## 5. Post-Migration Schema Verification (Read-Only)

Verified with `SET TRANSACTION READ ONLY` (`SHOW transaction_read_only = on`), zero application data queried or inserted:

- **Table Inventory (`25` tables in `public`; `Base.metadata` exact match `True`):**
  - **Auth & Account (8):** `users`, `refresh_sessions`, `email_verification_challenges`, `consent_records`, `phone_verification_challenges`, `oauth_identities`, `password_reset_challenges`, `account_deletion_audits`
  - **Pets, Tags & Finder (6):** `pets`, `pet_field_visibility`, `tags`, `tag_claims`, `tag_assignments`, `scan_events`
  - **Notifications (2):** `notifications`, `notification_outbox`
  - **Commerce (8):** `products`, `product_variants`, `carts`, `cart_items`, `orders`, `order_items`, `payments`, `payment_webhook_events`
  - **Alembic (1):** `alembic_version`
- **Constraints, Indexes & Triggers:**
  - `32` foreign-key constraints, `14` unique constraints, `97` indexes in `public`.
  - Trigger `trg_consent_records_immutable` verified active on `consent_records` for `UPDATE` and `DELETE`.
- **Revision `018` Guest-Checkout & Payment Verification:**
  - `orders.user_id`: `uuid`, `is_nullable = YES`
  - `orders.guest_email`: `character varying(320)`, `is_nullable = YES`
  - `orders.guest_phone`: `character varying(20)`, `is_nullable = YES`
  - `orders.guest_access_token_hash`: `character varying(64)`, `is_nullable = YES`
  - `uq_payments_provider_order_id`: `CREATE UNIQUE INDEX uq_payments_provider_order_id ON public.payments USING btree (provider, provider_order_id) WHERE (provider_order_id IS NOT NULL)`
  - `uq_payments_provider_payment_id`: `CREATE UNIQUE INDEX uq_payments_provider_payment_id ON public.payments USING btree (provider, provider_payment_id) WHERE (provider_payment_id IS NOT NULL)`
- **Supabase-Managed Schemas:** Zero Pawgangs objects created in `auth`, `storage`, `vault`, `realtime`, `graphql`, or `extensions` (the single `users` table in `auth` is Supabase's pre-existing `auth.users`).

---

## 6. Container, Worker & Checkout Safety Status

- **Cloud API (`pawgangs-cloud-api-1`):** **STOPPED** after post-migration verification because it was configured with the administrative `postgres` role. Keep stopped until a least-privilege runtime role is configured.
- **Cloud Worker:** **STOPPED** (never started).
- **Local Containers (`furrever-api-1`, `furrever-worker-1`, `furrever-mailpit-1`, `furrever-db-1`, `furrever-redis-1`, `furrever-minio-1`):** All six remain healthy and completely untouched.
- **Commerce Safety:** `COMMERCE_CHECKOUT_ENABLED=false`, `PAYMENT_TEST_MODE=false`, Razorpay disabled.

---

## 7. Remaining Security Tasks & Operations Not Performed

### Remaining Before Enabling Cloud Runtime
1. Provision a dedicated least-privilege runtime role (`furrever_app`) for FastAPI and the worker, keeping `postgres` migration credentials separate.
2. Revoke `anon` and `authenticated` privileges on all `public` Pawgangs tables / restrict Supabase Data API (`PostgREST`) exposure for `public`, and configure `ALTER DEFAULT PRIVILEGES`.
3. Assess/confirm RLS is not enabled with incompatible `auth.uid()` policies (Pawgangs uses FastAPI custom JWT/cookie auth on `public.users`).

### Operations Explicitly NOT Performed
- **No** local databases (`furever_test`, `furever_demo`, `furever_local_dev`) were connected to or migrated.
- **No** database roles were created or permissions/RLS/Supabase settings modified.
- **No** demo/customer data was inserted and no cloud integration tests were run.
- **No** application source files, migrations, `.env*` files, or Compose files were modified, and no secrets or certificate contents were disclosed.
