# Pawgangs — Cloud Runtime Security & Activation Report

**Date:** 2026-12-01  
**Working Directory:** `D:\Furrever`  
**Git Branch:** `auth-checkout`  
**Alembic Revision:** `018` (`018 (head)`)  
**Status:** **COMPLETE — `furrever_app` PROVISIONED, DATA API LOCKED DOWN, `pawgangs-cloud-api-1` HEALTHY**

---

## 1. Executive Summary

Completed the post-migration Supabase cloud security hardening and runtime activation for `pawgangs-cloud-api-1`:
- Provisioned dedicated least-privilege role `furrever_app` (`NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOINHERIT`, `NOREPLICATION`, `NOBYPASSRLS`) with a high-entropy password stored exclusively in the Git-ignored `D:\Furrever\.env.cloud`.
- Revoked all table grants from `PUBLIC`, `anon`, and `authenticated` on all 25 `public` tables and configured `ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public` so future tables/sequences/functions are not exposed.
- Kept Supabase-enforced Row-Level Security (`rowsecurity = True`) active on all 25 `public` tables with explicit `TO furrever_app` policies (zero `auth.uid()` policies, zero `anon`/`authenticated` policies).
- Configured `.env.cloud` (`COMPOSE_DATABASE_URL` = `furrever_app`, preserving admin `MIGRATION_DATABASE_URL` separately) and started **only** `pawgangs-cloud-api-1`, verifying `GET /health` (`{"status": "ok"}`), `GET /ready` (`{"status": "ready"}`), `current_user = furrever_app`, `DB_SSL_MODE = verify-full`, Redis DB `1`, and `COMMERCE_CHECKOUT_ENABLED = false`.

---

## 2. Initial Security Findings (Pre-Hardening Audit)

Read-only inspection of Supabase cloud (`postgres`) prior to applying changes found:
1. All `25` `public` tables were owned by `postgres` with `rowsecurity = True` (auto-enabled by Supabase platform) and `0` policies (`POLICIES = []`).
2. `postgres` default privileges (`pg_default_acl`) and table grants had automatically granted `DELETE, INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE` on all `25` tables to `anon`, `authenticated`, and `service_role`.
3. `public` schema had `USAGE` granted to `PUBLIC`, `anon`, `authenticated`, and `service_role`.
4. Without `TO furrever_app` policies (and without `BYPASSRLS`), a least-privilege role `furrever_app` would be blocked by RLS (`0` rows / `42501`), whereas leaving `anon`/`authenticated` grants open violated defense-in-depth.

---

## 3. Runtime Role Creation & Role Attributes

Created role **`furrever_app`**:
- `LOGIN` enabled
- `NOSUPERUSER` (`rolsuper = False`)
- `NOCREATEDB` (`rolcreatedb = False`)
- `NOCREATEROLE` (`rolcreaterole = False`)
- `NOINHERIT`
- `NOREPLICATION`
- `NOBYPASSRLS` (`rolbypassrls = False`)
- Owns **0** schemas, **0** tables, **0** functions.
- `CONNECT ON DATABASE postgres` and `USAGE ON SCHEMA public` only (`has_schema_privilege('furrever_app', 'public', 'CREATE') = False`).
- Both API and worker can share `furrever_app` initially because both require identical DML access (`notification_outbox` polling + app tables); splitting into `furrever_worker` later would further isolate worker writes from web-tier session/order tables.

---

## 4. Permission Matrix by Schema / Table / Object

| Object / Table Group | `furrever_app` Grants | RLS Policies (`rowsecurity = True`) | `anon` / `authenticated` / `PUBLIC` |
|---|---|---|---|
| `public` schema | `USAGE` only (no `CREATE`) | N/A | No table/sequence/function grants |
| 21 mutable app tables (`users`, `refresh_sessions`, `email_verification_challenges`, `phone_verification_challenges`, `oauth_identities`, `password_reset_challenges`, `pets`, `pet_field_visibility`, `tags`, `tag_claims`, `tag_assignments`, `scan_events`, `notifications`, `notification_outbox`, `products`, `product_variants`, `carts`, `cart_items`, `orders`, `order_items`, `payments`) | `SELECT, INSERT, UPDATE, DELETE` | `furrever_app_rw` (`FOR ALL TO furrever_app`) | **NONE** (revoked + default-deny RLS) |
| 2 audit/webhook tables (`account_deletion_audits`, `payment_webhook_events`) | `SELECT, INSERT, UPDATE` (no `DELETE`) | `furrever_app_rw` (`SELECT`), `furrever_app_ins` (`INSERT`), `furrever_app_upd` (`UPDATE`) | **NONE** |
| `consent_records` (append-only) | `SELECT, INSERT` (no `UPDATE`, no `DELETE`) | `furrever_app_sel` (`SELECT`), `furrever_app_ins` (`INSERT`); `trg_consent_records_immutable` active | **NONE** |
| `alembic_version` | `SELECT` only (no `INSERT`, `UPDATE`, `DELETE`) | `furrever_app_sel` (`SELECT`) | **NONE** |

---

## 5. Grants Revoked & Default Privileges Configured

- Executed `REVOKE ALL ON TABLE public.<table> FROM PUBLIC, anon, authenticated` across all **25** `public` tables (`ANON_AUTH_PUBLIC_GRANT_ROWS = 0` verified).
- Executed for future objects created by `postgres` in `public`:
  - `ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public REVOKE ALL ON TABLES FROM PUBLIC, anon, authenticated;`
  - `ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public REVOKE ALL ON SEQUENCES FROM PUBLIC, anon, authenticated;`
  - `ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public REVOKE ALL ON FUNCTIONS FROM PUBLIC, anon, authenticated;`
- Supabase-managed schemas (`auth`, `storage`, `vault`, `realtime`, `extensions`, `graphql`) were **not** modified.

---

## 6. RLS & Supabase Data API Decisions

- **No `auth.uid()` policies:** Pawgangs uses FastAPI custom JWT/HttpOnly cookie auth against `public.users`, not Supabase GoTrue `auth.users`.
- **RLS preserved enabled:** All 25 `public` tables keep `rowsecurity = True` with policies explicitly scoped `TO furrever_app` only.
- **Data API protection:** `anon`, `authenticated`, and `PUBLIC` have `0` table privileges and `0` RLS policies on all 25 Pawgangs tables, preventing PostgREST/Data API reads or writes even if `public` remains listed in Supabase Data API settings.

---

## 7. Runtime Credential Storage & TLS Verification

- **Credential Storage Path:** `D:\Furrever\.env.cloud` (`COMPOSE_DATABASE_URL` updated to `furrever_app`; `MIGRATION_DATABASE_URL` preserved separately for `postgres` migrations).
- **Git Isolation:** Verified `.env.cloud` is ignored by `.gitignore:13:.env.*` and untracked in `git status`. No passwords or URLs are logged or committed.
- **TLS Verification:** `DB_SSL_MODE=verify-full`, `DB_POOL_MODE=session`, host CA `D:\Data\pawgang-secrets\prod-ca-2021.crt` mounted read-only at `/run/certs/supabase-root-ca.pem`, `postgresql+asyncpg`, Supabase Session Pooler port `5432`.

---

## 8. Role Isolation & Cloud API Verification Results

- **Direct `furrever_app` isolation checks:**
  - `SELECT 1` -> `1`, `current_user` -> `furrever_app`
  - `(rolsuper, rolcreaterole, rolcreatedb, rolbypassrls)` -> `(False, False, False, False)`
  - `has_schema_privilege('furrever_app', 'public', 'CREATE')` -> `False`
  - `consent_records` `(S, I, U, D)` -> `(True, True, False, False)`
  - `alembic_version` `(S, U, D)` -> `(True, False, False)`
  - `CREATE TABLE` -> denied (`ProgrammingError`)
  - `ANON_AUTH_PUBLIC_GRANT_ROWS` -> `0`
- **Cloud API (`pawgangs-cloud-api-1`):**
  - Started via `docker compose -p pawgangs-cloud --env-file .env.cloud -f compose.yaml -f compose.cloud.yaml up -d --no-deps --force-recreate api`.
  - Docker status: `Up 25 seconds (healthy)`.
  - `GET http://127.0.0.1:8001/health` -> `200 OK` (`{"status": "ok"}`).
  - `GET http://127.0.0.1:8001/ready` -> `200 OK` (`{"status": "ready"}`).
  - Container SQLAlchemy engine confirmed `current_user = furrever_app`, `alembic_version = 018`, `REDIS_DB = 1`, `STORAGE_DIR = /app/data/cloud-uploads`, `DB_SSL_MODE = verify-full`.
  - Startup logs confirmed clean Uvicorn startup with zero DB permission errors and zero automatic migrations.

---

## 9. Isolation, Worker, Checkout & Remaining Risks

- **Cloud Worker:** Remains **stopped** (never started).
- **Six Local Containers (`furrever-api-1`, `furrever-worker-1`, `furrever-mailpit-1`, `furrever-db-1`, `furrever-redis-1`, `furrever-minio-1`):** All remain `Up 10 minutes (healthy)` and untouched.
- **Alembic Revision:** Remains `018` (no migrations executed).
- **Commerce Flags:** `COMMERCE_CHECKOUT_ENABLED=false`, `PAYMENT_TEST_MODE=false`, Razorpay disabled.
- **Remaining Risks Before Public Cutover:** As logged by `app.main` startup readiness warnings, production Redis credentials, `https://` `FRONTEND_BASE_URL`, Google Maps keys, Twilio WhatsApp credentials/HTTPS callback URL, and production email provider (`sendgrid`) are still using local/development placeholders.

---

## 10. Operations Explicitly NOT Performed

- **No** Alembic migrations or application-table DDL executed.
- **No** local databases or local containers modified or restarted.
- **No** cloud worker started; **no** public deployment or production cutover performed.
- **No** Razorpay payments, WhatsApp/SMS/email sends, or demo/customer data inserts performed.
