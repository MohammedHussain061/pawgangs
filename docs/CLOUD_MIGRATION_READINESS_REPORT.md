# Pawgangs — Cloud Migration Readiness Audit Report

**Date:** 2026-12-01  
**Working Directory:** `D:\Furrever`  
**Target:** Supabase Cloud PostgreSQL (`PostgreSQL 17.12`, currently 0 application tables)  
**Local Alembic Head:** `018`  
**Audit Mode:** Strictly Read-Only (0 DDL/DML executed, 0 cloud/local DB connections opened)

---

## 1. Executive Summary & Readiness Verdict

The Pawgangs Alembic migration chain (`38b4f768b1e7` through `018`) is **structurally linear, single-headed, and free of Supabase-incompatible extensions or platform-schema modifications**. Because the target Supabase cloud database (`postgres`) currently contains zero Pawgangs tables in `public`, an initial controlled migration run poses **zero data-loss risk**.

However, **cloud migration is CONDITIONAL (HOLD FOR APPROVAL)** on three operational and security prerequisites:
1. **Migration Scope Decision (`017` vs `018`):** Revision `018` (*Prepare guest checkout columns and unique payment provider indexes*) is present at `HEAD`, but `backend/app/modules/commerce/models.py` does not yet map the guest-checkout columns (`guest_email`, `guest_phone`, `guest_access_token_hash`), and `018` has not been applied locally (`furever_test` is at `017`, `furever_demo` is at `015`). Decide whether to target `017` or `018` (`head`).
2. **PostgREST / Data API Lockdown:** Supabase exposes `public` tables to `anon` and `authenticated` roles by default unless privileges are revoked or RLS is enabled. Because Pawgangs uses FastAPI custom JWT/cookie authentication (not Supabase GoTrue `auth.users`), `anon` and `authenticated` access on `public` application tables **must** be restricted before production use.
3. **Runtime vs Migration Role Separation:** The current cloud baseline connection reports `current_user=postgres` (administrative role). Migrations may use an elevated owner role, but the runtime FastAPI API and worker should use a dedicated least-privilege role.

---

## 2. Exact Alembic Migration Graph & Head

- **Current Head:** `018` (single head, zero branches, zero missing revisions).
- **Configured Model Coverage (`backend/migrations/env.py`):** Imports `app.modules.{auth,commerce,finder,notifications,pets,tags}.models`, registering all **24** SQLAlchemy tables in `Base.metadata`.

```text
<base>
  └─> 38b4f768b1e7 (initial_baseline — empty)
        └─> 002 (users, refresh_sessions, email_verification_challenges, uq_users_email_case_insensitive)
              └─> 003 (consent_records)
                    └─> 004 (email_verification_challenges.otp_hash, ck_challenge_state_timestamps, trigger trg_consent_records_immutable)
                          └─> 005 (drop stale refresh_sessions_sid_key constraint)
                                └─> 006 (create ix_refresh_sessions_sid IF NOT EXISTS)
                                      └─> 007 (pets, pet_field_visibility, tags, tag_claims, tag_assignments, scan_events)
                                            └─> 008 (users phone columns, phone_verification_challenges)
                                                  └─> 009 (scan_events generalized coords, notifications, notification_outbox)
                                                        └─> 010 (oauth_identities, users.hashed_password nullable)
                                                              └─> 011 (password_reset_challenges)
                                                                    └─> 012 (users sms/whatsapp alert prefs, notification_outbox provider tracking)
                                                                          └─> 013 (products, product_variants, carts, cart_items, orders, order_items, payments, payment_webhook_events)
                                                                                └─> 014 (products tagline, image_url, gallery_urls, highlights)
                                                                                      └─> 015 (pets.deleted_at + ix_pets_owner_deleted)
                                                                                            └─> 016 (users deletion timestamps, account_deletion_audits)
                                                                                                  └─> 017 (partial unique indexes on tag_assignments & tag_claims)
                                                                                                        └─> 018 [HEAD] (orders guest columns & nullable user_id, payments partial unique indexes)
```

---

## 3. Complete Table Inventory & Local/Baseline Reconciliation

### 3.1 Reconciling the "18 Models vs 25 Tables" Discrepancy

`docs/CLOUD_DATABASE_SCHEMA_BASELINE_REPORT.md` (Section 6) manually listed **18** names:
- It omitted **7 existing SQLAlchemy tables**: `email_verification_challenges` (`002`), `phone_verification_challenges` (`008`), `account_deletion_audits` (`016`), `pet_field_visibility` (`007`), `tag_claims` (`007`), `notifications` (`009`), and `notification_outbox` (`009`).
- It listed **1 non-existent table name** (`owner_notification_preferences`) — notification preferences are actually stored as columns on `users` (`008`, `012`).
- **Actual Count:** `Base.metadata` contains **24 application tables**. Adding Alembic's `alembic_version` table yields **25 tables** in `furever_test` (revision `017`; `018` modifies `orders` and `payments` without adding a table). `furever_demo` (revision `015`) contains **24 tables** (23 application tables + `alembic_version`, lacking `account_deletion_audits` from `016`).
- **Upload Tables:** There are **0 upload tables**. Pet photos are stored via `STORAGE_PROVIDER` (`local` or object storage) and referenced by `pets.photo_url` (`007`).

### 3.2 Complete 24-Table + `alembic_version` Inventory

| # | Table Name | Domain | Origin Migration | Subsequent Altering Migrations | In `furever_demo` (`015`) | In `furever_test` (`017`) |
|---|---|---|---|---|---|---|
| 1 | `users` | Auth & Account | `002` | `008`, `010`, `012`, `016` | Yes (pre-`016`) | Yes |
| 2 | `refresh_sessions` | Auth | `002` | `005`, `006` | Yes | Yes |
| 3 | `email_verification_challenges` | Auth | `002` | `004` | Yes | Yes |
| 4 | `consent_records` | Account Audit | `003` | `004` (immutability trigger) | Yes | Yes |
| 5 | `phone_verification_challenges` | Auth / Recovery | `008` | — | Yes | Yes |
| 6 | `oauth_identities` | Auth (OAuth) | `010` | — | Yes | Yes |
| 7 | `password_reset_challenges` | Auth | `011` | — | Yes | Yes |
| 8 | `account_deletion_audits` | Account Deletion | `016` | — | **No** | Yes |
| 9 | `pets` | Pets | `007` | `015` (`deleted_at`) | Yes | Yes |
| 10 | `pet_field_visibility` | Pets / Privacy | `007` | — | Yes | Yes |
| 11 | `tags` | Tags | `007` | — | Yes | Yes |
| 12 | `tag_claims` | Tags | `007` | `017` (partial unique index) | Yes (pre-`017`) | Yes |
| 13 | `tag_assignments` | Tags | `007` | `017` (partial unique index) | Yes (pre-`017`) | Yes |
| 14 | `scan_events` | Finder | `007` | `009` (generalized coords) | Yes | Yes |
| 15 | `notifications` | Notifications | `009` | — | Yes | Yes |
| 16 | `notification_outbox` | Notifications | `009` | `012` (provider tracking) | Yes | Yes |
| 17 | `products` | Commerce | `013` | `014` (media metadata) | Yes | Yes |
| 18 | `product_variants` | Commerce | `013` | — | Yes | Yes |
| 19 | `carts` | Commerce | `013` | — | Yes | Yes |
| 20 | `cart_items` | Commerce | `013` | — | Yes | Yes |
| 21 | `orders` | Commerce | `013` | `018` (guest cols, nullable `user_id`) | Yes | Yes |
| 22 | `order_items` | Commerce | `013` | — | Yes | Yes |
| 23 | `payments` | Commerce | `013` | `018` (partial unique indexes) | Yes | Yes |
| 24 | `payment_webhook_events` | Commerce | `013` | — | Yes | Yes |
| 25 | `alembic_version` | Alembic Internal | First `upgrade` | Every revision | Yes (`015`) | Yes (`017`) |

---

## 4. Supabase Compatibility Findings

1. **Managed Schemas (`auth`, `storage`, `vault`, `realtime`, `graphql`, `extensions`):**
   - **Zero conflicts.** Automated scan of all 18 migration files confirmed zero references to Supabase-managed schemas or tables. All Pawgangs tables, indexes, constraints, and triggers target the default `public` schema.
2. **Extensions:**
   - **Zero `CREATE EXTENSION` statements.** Migrations use standard PostgreSQL types (`UUID`, `JSONB`, `BigInteger`, `DateTime(timezone=True)`, `sa.func.now()`) and PL/pgSQL (`004`). `plpgsql` (`1.0`) is already installed on the Supabase cloud instance.
3. **PostgreSQL Features & Triggers:**
   - Functional index `uq_users_email_case_insensitive` on `lower(email)` (`002`) and partial unique indexes (`017`, `018`) are fully supported in Supabase PostgreSQL `17.12`.
   - PL/pgSQL function `prevent_consent_records_mutation()` and trigger `trg_consent_records_immutable` (`004`) execute cleanly under `postgres` / table owner.
4. **Connection Pooler & `search_path`:**
   - `backend/app/infrastructure/db.py` (`prepare_asyncpg_connection`) strips libpq-only query args, enforces TLS (`verify-full` when `DB_SSL_CA_FILE` is provided), and disables `statement_cache_size=0` when `DB_POOL_MODE=transaction`.
   - **Important:** Alembic DDL migrations should be executed over **Session Pooler (`5432`) or Direct Connection** (`DB_POOL_MODE=session` or `direct`), **not** transaction pooler, to preserve transactional DDL and `alembic_version` session locking. Ensure `search_path` includes `public` (default for `postgres`).
   - Note: If `DB_SSL_MODE=verify-full` is configured on a migration runner, the CA file path in `DB_SSL_CA_FILE` must exist on that host (missing `cafile` raises `FileNotFoundError` in `ssl.create_default_context`).
5. **Index Locking:**
   - On the empty cloud DB, all index creations (`002`–`018`) are instantaneous. If applied later to populated tables, `017` and `018` create indexes without `CONCURRENTLY`, briefly taking a `SHARE` lock.

---

## 5. Database Security, Roles & RLS Assessment

1. **Current Role (`current_user=postgres`):**
   - `postgres` is an administrative Supabase role (owner/superuser-equivalent for user schemas). Running migrations as `postgres` works out of the box, **but running the production API/worker as `postgres` violates least-privilege principles**.
2. **Recommended Role Separation:**
   - **Migration Role (`postgres` or dedicated `furrever_migrator`):** Owns `public` application tables, executes DDL (`CREATE/ALTER/DROP`), and creates PL/pgSQL functions/triggers (`004`).
   - **Runtime Application Role (`furrever_app` — recommended):**
     - `USAGE` on schema `public`
     - `SELECT, INSERT, UPDATE, DELETE` on `public` application tables (excluding `UPDATE`/`DELETE` on `consent_records`, which is also blocked at DB level by `trg_consent_records_immutable`)
     - `SELECT` on `alembic_version` (if readiness checks inspect it)
     - **No** `CREATE`, `ALTER`, `DROP`, `TRIGGER`, or superuser privileges.
3. **Row-Level Security (RLS) & PostgREST Interaction:**
   - Pawgangs uses FastAPI custom authentication (`users` in `public`, Argon2id, custom JWT/HttpOnly cookies), **not** Supabase GoTrue (`auth.users`). Therefore, Supabase's `auth.uid()` returns `NULL` for FastAPI requests.
   - Standard Supabase `auth.uid()` RLS policies are **not compatible** with FastAPI's current session architecture.
   - **Critical Safeguard:** Before exposing the Supabase project to production traffic, ensure Supabase Data API / PostgREST roles (`anon`, `authenticated`) do **not** have `SELECT/INSERT/UPDATE/DELETE` grants on Pawgangs `public` tables (or enable RLS with no permissive policies for `anon`/`authenticated` while granting `furrever_app` / `BYPASSRLS` only to the backend service role).

---

## 6. Migration Risk Matrix (`38b4f768b1e7` – `018`)

| Rev | File | Risk | Key Operations & Notes | Downgrade Behaviour |
|---|---|---|---|---|
| `38b4f768b1e7` | `initial_baseline.py` | **SAFE** | Empty baseline marker. | No-op. |
| `002` | `create_auth_tables.py` | **SAFE** | Creates `users`, `refresh_sessions`, `email_verification_challenges`, functional index `lower(email)`. | Drops 3 tables & index cleanly. |
| `003` | `create_consent_records.py` | **SAFE** | Creates append-only `consent_records`. | Drops `consent_records`. |
| `004` | `challenge_otp_and_constraints.py` | **REVIEW** | Adds `otp_hash`, `ck_challenge_state_timestamps`, PL/pgSQL function `prevent_consent_records_mutation()`, trigger `trg_consent_records_immutable`. Requires function/trigger creation privilege. | Drops trigger, function, constraint, column. |
| `005` | `drop_stale_sid_unique_constraint.py` | **REVIEW** | Raw SQL `ALTER TABLE refresh_sessions DROP CONSTRAINT IF EXISTS refresh_sessions_sid_key;`. Safe on empty/fresh DB. | Intentionally non-reversible (omits re-adding `UNIQUE(sid)` to avoid breaking rotated sessions). |
| `006` | `add_ix_refresh_sessions_sid.py` | **SAFE** | Raw SQL `CREATE INDEX IF NOT EXISTS ix_refresh_sessions_sid`. | `DROP INDEX IF EXISTS`. |
| `007` | `create_pets_tags_scans_tables.py` | **SAFE** | Creates `pets`, `pet_field_visibility`, `tags`, `tag_claims`, `tag_assignments`, `scan_events` + indexes/FKs. | Drops all 6 tables cleanly. |
| `008` | `owner_phone_verification_and_recovery_contacts.py` | **SAFE** | Adds phone columns to `users`; creates `phone_verification_challenges`. | Drops table & columns cleanly. |
| `009` | `scan_location_generalization_and_notifications.py` | **SAFE** | Adds generalized coords to `scan_events`; creates `notifications`, `notification_outbox`. | Drops tables & columns cleanly. |
| `010` | `create_oauth_identities_and_nullable_password.py` | **SAFE** | Creates `oauth_identities`; `ALTER COLUMN users.hashed_password DROP NOT NULL`. | Drops table; restores `NOT NULL` (fails if OAuth-only users exist). |
| `011` | `create_password_reset_challenges.py` | **SAFE** | Creates `password_reset_challenges` + unique constraint. | Drops constraint, index, table. |
| `012` | `owner_sms_whatsapp_alert_preferences.py` | **SAFE** | Adds SMS/WhatsApp alert columns to `users`; adds provider tracking to `notification_outbox`. | Drops index & columns cleanly. |
| `013` | `create_commerce_tables.py` | **SAFE** | Creates all 8 commerce tables (`products` through `payment_webhook_events`). | Drops all 8 tables cleanly. |
| `014` | `add_product_media_metadata.py` | **SAFE** | Adds `tagline`, `image_url`, `gallery_urls`, `highlights` to `products`. | Drops those 4 columns cleanly. |
| `015` | `add_pet_deleted_at.py` | **SAFE** | Adds `pets.deleted_at` + `ix_pets_owner_deleted`. | Drops index & column cleanly. |
| `016` | `account_deletion_schema.py` | **SAFE** | Adds deletion timestamps to `users`; creates `account_deletion_audits` with lifecycle check constraints. | Drops indexes, table, columns cleanly. |
| `017` | `enforce_active_tag_uniqueness.py` | **REVIEW** | Creates 2 partial unique indexes (`tag_assignments`, `tag_claims`). Safe on empty DB; on populated DBs, fails if duplicate active claims/assignments exist. | Drops both partial unique indexes cleanly. |
| `018` | `guest_checkout_and_payment_indexes.py` | **REVIEW** | Makes `orders.user_id` nullable, adds 3 guest columns, creates 2 partial unique indexes on `payments`. Currently unapplied locally and unmapped in `commerce/models.py` ORM. | Drops indexes & guest columns; restores `user_id NOT NULL` (fails if guest orders exist). |

---

## 7. Outstanding Blockers & Recommended Controlled Migration Strategy

### Outstanding Blockers
1. **Explicit Authorization Required:** Cloud migration remains paused until approved.
2. **Revision Target Decision (`017` vs `018`):** Confirm whether cloud should be migrated to `017` (matching `furever_test` and current `Order` ORM) or `018` (`head`, including guest-checkout schema).
3. **Runtime Role & PostgREST Lockdown:** Provision least-privilege runtime role (`furrever_app`) and revoke `anon`/`authenticated` access on `public` application tables.

### Recommended Controlled Execution Order (When Authorized)
1. Take/verify Supabase snapshot backup before any DDL.
2. Run Alembic over Session Pooler (`5432`) or Direct Connection (`DB_POOL_MODE=session`, verified CA cert) as the migration role:
   - `alembic upgrade 017` (or `alembic upgrade head` if `018` is approved).
3. Verify `alembic current`, table count (`25` tables in `public`), and `trg_consent_records_immutable` trigger presence.
4. Revoke `anon`/`authenticated` privileges on `public` Pawgangs tables and switch runtime API/worker `DATABASE_URL` to the least-privilege runtime role.
5. Keep `COMMERCE_CHECKOUT_ENABLED=false` and `PAYMENT_TEST_MODE=false`, and run read-only smoke verification before enabling traffic.

---

## 8. Strict Safety Boundary Confirmation

- Zero cloud database connections were opened during this audit.
- Zero Alembic migrations, DDL statements, DML statements, or role/permission changes were executed.
- Zero application source files, migration files, Compose files, environment files, or local databases were modified.
- Local containers and the cloud worker were not started or restarted.
