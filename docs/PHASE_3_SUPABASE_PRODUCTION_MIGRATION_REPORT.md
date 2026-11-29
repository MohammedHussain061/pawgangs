# Furever — Phase 3: Supabase Production Database Provisioning & Controlled Migration Report

**Date:** 27 November 2026  
**Target Release:** 30 November 2026  
**Critical Gate Outcome:** **BLOCKED AT PROVISIONING PREFLIGHT** — No Supabase project has been provisioned locally (`D:\Furrever\.env.supabase` does not exist), so no remote connection or cloud migration was attempted.

---

## 1. Supabase Provisioning Status

- `D:\Furrever\.env.supabase` exists? **`False`** (only `.env` and `.env.example` exist).
- Git-ignore status: `.gitignore` lines 12–14 ignore `.env` and `.env.*` (with `!.env.example`), so `.env.supabase` will be safely Git-ignored once created.
- Local runtime `DATABASE_URL` host check: `localhost:5432` (`is_supabase=False`), `DB_POOL_MODE=direct`, `DB_SSL_MODE=None`.
- Per the Phase 3 Critical Gate, remote connections were **not** attempted, no credentials or project references were invented, and both local databases remain untouched.

---

## 2. Connection Target Verification

- **Local Development (`furever_demo`):** Revision **`015`** (untouched).
- **Local Test (`furever_test`):** Revision **`017 (head)`** (untouched).
- **Remote Supabase Target:** **Not yet provisioned / not verifiable.**

---

## 3. Database Capacity and Connection Mode

- **Planned Capacity:** ~**8 GB** PostgreSQL database disk initially on Supabase (current schema metadata is `~9.8 MB`; pet photos remain outside PostgreSQL in object/file storage).
- **Planned Connection Modes (Verified Locally in `app/infrastructure/db.py` & `migrations/env.py`):**
  - **Migrations (`alembic`):** `DB_POOL_MODE=direct` or `DB_POOL_MODE=session` on port `5432` (`statement_cache_size` left enabled).
  - **API & Worker Runtime:** `DB_POOL_MODE=session` (`5432`) or `DB_POOL_MODE=transaction` (`6543`, setting `statement_cache_size=0`), with `DB_POOL_SIZE=5`, `DB_MAX_OVERFLOW=5` (`<= 20` connections total across API + worker).
  - **TLS:** `DB_SSL_MODE=verify-full` with `DB_SSL_CA_FILE=<path-to-supabase-ca.crt>`.

---

## 4. Migration Execution Details

- **Local Alembic Chain Verified:** `python -m alembic heads` -> **`017 (head)`** (`013 -> 014 -> 015 -> 016 -> 017`).
- **Remote Execution:** **Not executed** (blocked pending `.env.supabase` and Supabase project provisioning).

---

## 5. Actual Alembic Revision

- **`furever_test`:** `017`
- **`furever_demo`:** `015`
- **Production Supabase:** `N/A (not provisioned)`

---

## 6. Schema and Constraint Verification

- **Remote Supabase Schema:** **Not verifiable** until provisioned and migrated.
- **Local `017` Schema Reference (`furever_test`):** Confirmed `017` head includes `account_deletion_audits`, `users` lifecycle columns, `pets.deleted_at`, `uq_tag_assignments_one_active_per_tag`, `uq_tag_claims_one_current_per_tag`, `notification_outbox` `cancelled` support, and commerce tables (`013`–`015`).

---

## 7. Seed-Data Status

- **Not executed.** Production accounts, pets, physical tags, and approved catalog items remain unseeded pending Supabase provisioning and client confirmation of launch SKUs, stock counts, product image URLs, and manufactured tag serial/PIN manifests (never copying `furever_demo` dev fixtures).

---

## 8. Backup and Recovery Readiness

- Local `pg_restore` verification succeeded earlier against disposable `furever_restore_check` using `data/backups/furever_test_pre_017.dump` (`016`, `25` tables).
- **Cloud Backup Status:** **Not verified.** Once Supabase is provisioned, the operator must record the plan's automated backup frequency, retention period, Point-in-Time Recovery (PITR) status, and perform a disposable restore test on a non-production database.

---

## 9. Live Database Smoke-Test Results

- **Not executed** (blocked pending Supabase project provisioning and `.env.supabase`). All 12 live smoke checks (TLS connection, `alembic current == 017`, `/health`, `/ready`, reads/writes, Redis connectivity, catalog/pet/tag/finder/notification/outbox, media retrieval) remain pending until cutover.

---

## 10. Rollback Procedure

1. **Migration Failure / Partial Migration:** Do **not** blindly run `alembic downgrade` or `alembic stamp` on a partially migrated production database. Inspect `alembic_version` and PostgreSQL schema first; restore the pre-migration snapshot or replace the empty database cleanly.
2. **Application / Worker Readiness Failure:** Revert deployment environment variables / traffic routing to the previous stable environment before opening customer traffic.
3. **Local Preservation:** Keep `furever_demo` (`015`) and `furever_test` (`017`) isolated for development/testing.

---

## 11. Operator Provisioning Checklist & Exact Required Configuration

To resume Phase 3, the operator must:
1. Create a Supabase PostgreSQL project (~8 GB database disk initially, region nearest target users).
2. Download the Supabase Root CA certificate (`prod-ca-2021.crt`).
3. Create Git-ignored `D:\Furrever\.env.supabase` (without committing or pasting secrets into chat/logs) containing:
   - `DATABASE_URL` (Direct/Session `5432` URL for Alembic, or Session/Transaction URL for runtime)
   - `DB_POOL_MODE` (`direct` or `session` for migrations; `session` or `transaction` for runtime)
   - `DB_SSL_MODE=verify-full`
   - `DB_SSL_CA_FILE` (path to Supabase Root CA `.crt`)
   - `DB_POOL_SIZE=5`
   - `DB_MAX_OVERFLOW=5`
4. Confirm whether target database is empty, then resume with `alembic upgrade head` -> `017`, schema verification, approved seeding decision, and live smoke tests.

---

## 12. Production Database Readiness Verdict

**NOT READY / BLOCKED ON EXTERNAL PROVISIONING.**  
The codebase and Alembic `017` migration chain are ready for Supabase, but **no live Supabase database has been provisioned, migrated, or verified yet**.
