  # Pawgangs — Supabase Cloud Database Read-Only Schema Baseline Report

  **Date:** 2026-12-01  
  **Working Directory:** `D:\Furrever`  
  **Target Environment:** Supabase Cloud Database (Session Pooler)  
  **Report Path:** `docs/CLOUD_DATABASE_SCHEMA_BASELINE_REPORT.md`

  ---

  ## 1. Executive Summary and Overall Status

  This report establishes a comprehensive, read-only baseline of the Supabase cloud database schema and compares its migration state with the local Alembic migration history in the `Pawgangs` repository.

  - **Connection Status:** Successfully connected using the application's SQLAlchemy async engine (`postgresql+asyncpg`), Supabase Session Pooler port `5432`, and verified TLS (`verify-full` with root CA).
  - **Read-Only Enforcement:** Verified via explicit `SET TRANSACTION READ ONLY` statements before all catalog inspection queries. `transaction_read_only` confirmed enabled (`on`).
  - **Alembic Migration Status:** The `alembic_version` table is **absent** in the cloud database (public schema currently contains 0 application tables). The cloud database is in a completely unmigrated state relative to the local repository, while Supabase-managed system schemas (`auth`, `storage`, `vault`, `realtime`, `graphql`, etc.) are present.
  - **Local Migration Head:** `018` (*Prepare guest checkout columns and unique payment provider indexes*).
  - **Discrepancy:** Complete absence of local application tables and Alembic version tracking in the cloud database.

  ---

  ## 2. Database Identity and Connection Verification

  - **Database Name:** `postgres`
  - **Connected Role (`current_user`):** `postgres`
  - **PostgreSQL Server Version:** `PostgreSQL 17.12 on aarch64-unknown-linux-gnu, compiled by gcc (GCC) 15.2.0, 64-bit`
  - **SSL / TLS Configuration:** Verified TLS (`verify-full`) via Supabase Root CA (`prod-ca-2021.crt`).
  - **Connection Mode:** Session pooler mode (`DB_POOL_MODE=session`) with statement cache disabled for PgBouncer compatibility.

  ---

  ## 3. Read-Only Transaction Verification

  To ensure strict compliance with safety boundaries:
  1. Every inspection session opened a transaction and executed `SET TRANSACTION READ ONLY` as its first statement.
  2. `SHOW transaction_read_only` was verified to return `on`.
  3. No DDL, DML, or write operations were executed.

  ---

  ## 4. Alembic Version and Local Migration-Head Comparison

  - **Cloud Alembic Version Table (`alembic_version`):** Absent.
  - **Cloud Recorded Revisions:** None (0 rows / relation does not exist).
  - **Local Migration Head:** `018` (`38b4f768b1e7` → `002` → `003` → `004` → `005` → `006` → `007` → `008` → `009` → `010` → `011` → `012` → `013` → `014` → `015` → `016` → `017` → `018`).
  - **Comparison Result:** 18 local migrations are pending relative to the unmigrated cloud database.

  ---

  ## 5. Schema and Table Inventory

  ### A. Non-System Schemas and Supabase-Managed Schemas
  - `public` (Application schema — currently empty, 0 tables)
  - `storage` (Supabase object storage management)
  - `auth` (Supabase GoTrue auth management)
  - `vault` (Supabase Vault encryption keys & secrets)
  - `realtime` (Supabase Realtime server management)
  - `graphql` / `graphql_public` (Supabase GraphQL extension schemas)
  - `extensions` (Supabase extension registry)

  ### B. Tables in `public` Schema
  - **Count:** 0 application tables currently exist in the `public` schema.

  ---

  ## 6. Column Definitions

  - **Application Tables:** None present in the cloud `public` schema.
  - **Models defined locally in SQLAlchemy (`Base.metadata`):**
    - `users`, `refresh_sessions`, `oauth_identities`, `password_reset_challenges` (`auth` module)
    - `consent_records` (`account` module)
    - `pets`, `tags`, `tag_assignments`, `scan_events` (`pets`, `tags`, `finder` modules)
    - `owner_notification_preferences` (`notifications` module)
    - `products`, `product_variants`, `carts`, `cart_items`, `orders`, `order_items`, `payments`, `payment_webhook_events` (`commerce` module)

  ---

  ## 7. Constraints, Foreign-Key Relationships, and Indexes

  - **Cloud Database:** None present in `public` schema.
  - **Local Models:** Foreign key cascades, unique constraints (including partial unique indexes for active tag assignments in migration `017` and payment idempotency in `018`), and primary keys are fully defined in the local SQLAlchemy models and Alembic migration scripts.

  ---

  ## 8. Installed Extensions

  | Extension Name | Version | Description / Purpose |
  | :--- | :--- | :--- |
  | `plpgsql` | 1.0 | PL/pgSQL procedural language |
  | `pg_stat_statements` | 1.11 | Tracking execution statistics of all SQL statements |
  | `uuid-ossp` | 1.1 | Generate universally unique identifiers (UUIDs) |
  | `pgcrypto` | 1.3 | Cryptographic functions |
  | `supabase_vault` | 0.3.2 | Supabase Vault for secure secrets storage |

  ---

  ## 9. Role, Privilege, and RLS Findings

  ### A. Database Roles
  - **Superuser/Owner Roles:** `postgres`, `supabase_admin`, `supabase_privileged_role`
  - **Application/Connection Roles:** `authenticator`, `authenticated`, `anon`, `service_role`
  - **Monitoring/Maintenance:** `pg_monitor`, `pg_read_all_data`, `pg_write_all_data`, `pgbouncer`, `dashboard_user`

  ### B. Row-Level Security (RLS)
  - No application tables exist in `public` schema; therefore, no custom RLS policies are currently active on application tables. Supabase system schemas (`auth`, `storage`) contain their own internal RLS policies managed by Supabase platform migrations.

  ---

  ## 10. Migration Compatibility Assessment

  - **Known Status:** The cloud database is at baseline zero (no tables, no `alembic_version` table).
  - **Pending Actions:** Applying migrations `38b4f768b1e7` through `018` will bring the cloud database up to parity with the local repository.
  - **Risk Assessment:** No destructive data loss risk exists since the cloud database is currently pristine/empty. However, any future migration application must be executed via controlled CI/CD pipelines or approved migration runners using the async SQLAlchemy engine.

  ---

  ## 11. Confirmed Issues and Recommended Next Actions

  ### Confirmed Issues
  1. **Unmigrated Cloud Database:** The cloud database contains Supabase system schemas but lacks all `Pawgangs` application tables and Alembic version tracking.

  ### Recommended Next Actions
  1. **Review Migration Strategy:** Decide when and how migration scripts (`001` through `018`) will be initialized/applied to the cloud Supabase instance.
  2. **Verify Environment Isolation:** Ensure local development and testing environments (`furrever_demo`, local Docker containers) remain completely untouched and operational.

  ---

  ## 12. Local/Cloud Isolation Verification

  - **Local Containers:** All local containers (`furrever-api-1`, `furrever-worker-1`, `furrever-mailpit-1`, `furrever-db-1`, `furrever-redis-1`, `furrever-minio-1`) remain healthy and running without restart count increases.
  - **Cloud Worker:** Remains stopped.
  - **Source Code / Config Integrity:** No application source files, configuration files, or `.env.cloud` files were modified during this inspection.
  - **Database Modification Check:** Confirmed 0 DDL/DML statements executed; read-only transaction mode strictly maintained throughout.

  ---

  ## 13. Explicit Confirmation

  **I explicitly confirm that NO database changes, schema alterations, data modifications, or migrations were executed during this read-only audit.**
