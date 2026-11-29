# Furever — Phase 6B: Account Deletion Schema & Database Migration Report

**Date:** 2026-11-27  
**Scope:** Minimum PostgreSQL schema and SQLAlchemy models for staged account deletion lifecycle (no deletion endpoints, services, or workers implemented)  
**Target Migration Database:** `furever_test` -> Alembic revision `016`  
**Development Database:** `furever_demo` -> remains untouched at Alembic revision `015`

---

## 1. Executive Summary

Phase 6B introduces the database schema and SQLAlchemy model definitions required to support Furever's future staged account deletion lifecycle (`015` -> `016`):

- Added three nullable `TIMESTAMPTZ` lifecycle columns (`deletion_requested_at`, `scheduled_purge_at`, `deleted_at`) to `users`.
- Created the `account_deletion_audits` table and `AccountDeletionAudit` model with `ON DELETE RESTRICT`, lifecycle `CHECK` constraints, and partial indexes for pending purge lookup and single-pending-request enforcement.
- Verified pre-migration backup (`data/backups/furever_test_pre_016.dump`), bidirectional migration reversibility (`015 -> 016 -> 015 -> 016`) on a disposable database (`furever_mig_check`), and `100/100` passing integration/unit tests on `furever_test`.

---

## 2. Existing Schema and Migration Findings

- Starting revision on both `furever_test` and `furever_demo` was `015` (`015_add_pet_deleted_at.py`).
- `users.status` is `character varying(20) NOT NULL DEFAULT 'pending'` with no PostgreSQL `ENUM` or `CHECK` constraint, so `'active'`, `'pending_deletion'`, and `'deleted'` are already compatible without modifying existing constraints or breaking auth behaviour.
- `migrations/env.py` resolves `os.environ.get("DATABASE_URL") or settings.DATABASE_URL`, requiring explicit `DATABASE_URL` targeting `furever_test` during migration execution.

---

## 3. Files Created and Modified

- **Modified:** `backend/app/modules/auth/models.py` — added `User` lifecycle columns/relationship and `AccountDeletionAudit` model.
- **Created:** `backend/migrations/versions/016_account_deletion_schema.py` — Alembic revision `016` (`down_revision = "015"`).
- **Created:** `backend/tests/integration/test_phase_6b_schema_migration.py` — 6 PostgreSQL schema, constraint, index, FK, and outbox compatibility tests.
- **Created:** `data/backups/furever_test_pre_016.dump` — pre-migration `pg_dump -Fc` backup of `furever_test` at revision `015`.
- **Created:** `docs/PHASE_6B_SCHEMA_MIGRATION_REPORT.md` and updated `docs/TODO.md`.

---

## 4. New User Lifecycle Fields

Added to `users` (`TIMESTAMPTZ`, all nullable, no data backfill required):

| Column | Type | Nullable | Purpose |
|---|---|---|---|
| `deletion_requested_at` | `timestamp with time zone` | `YES` | Timestamp when the account entered deletion-request lifecycle |
| `scheduled_purge_at` | `timestamp with time zone` | `YES` | Scheduled timestamp for eventual finalization (populated by future application config, not hard-coded in migration) |
| `deleted_at` | `timestamp with time zone` | `YES` | Timestamp when final anonymization/cleanup completed |

---

## 5. `AccountDeletionAudit` Table Design

Table `account_deletion_audits`:

| Column | Type | Nullable | Default | Purpose |
|---|---|---|---|---|
| `id` | `uuid` | `NO` | — | Primary key |
| `user_id` | `uuid` | `NO` | — | Internal pseudonymous FK to `users.id` (`ON DELETE RESTRICT`) |
| `status` | `varchar(20)` | `NO` | `'pending'` | Lifecycle state (`'pending'`, `'cancelled'`, `'finalized'`) |
| `requested_at` | `timestamptz` | `NO` | `now()` | Request creation timestamp |
| `scheduled_purge_at` | `timestamptz` | `NO` | — | Scheduled purge timestamp |
| `cancelled_at` | `timestamptz` | `YES` | — | Cancellation timestamp |
| `finalized_at` | `timestamptz` | `YES` | — | Finalization timestamp |
| `created_at` | `timestamptz` | `NO` | `now()` | Row creation timestamp |
| `updated_at` | `timestamptz` | `NO` | `now()` | Row update timestamp |

No email, phone, password, token, IP, or deletion reason PII is stored. `user_id` remains an internal pseudonymous identifier while the `users` row exists.

---

## 6. Constraints, Foreign Keys, and Indexes

- **Foreign key:** `account_deletion_audits_user_id_fkey` (`user_id -> users.id`, `ON DELETE RESTRICT`) — prevents accidental cascade deletion of audit history.
- **Check constraints:**
  - `ck_account_deletion_audits_status`: `status IN ('pending', 'cancelled', 'finalized')`
  - `ck_account_deletion_audits_lifecycle_timestamps`: enforces mutually consistent `(status, cancelled_at, finalized_at)` combinations.
  - `ck_account_deletion_audits_schedule_after_request`: `scheduled_purge_at >= requested_at`
- **Indexes:**
  - `ix_account_deletion_audits_user_id` (`btree (user_id)`) — account lookup.
  - `ix_account_deletion_audits_pending_purge` (`btree (scheduled_purge_at) WHERE status = 'pending'`) — partial index for future scheduled purge worker queries.
  - `uq_account_deletion_audits_one_pending_per_user` (`UNIQUE btree (user_id) WHERE status = 'pending'`) — allows multiple historical `'cancelled'` records per user while preventing concurrent `'pending'` requests.

---

## 7. Outbox Cancellation Compatibility

Verified against migrated revision `016`:
- `notification_outbox.status` (`VARCHAR(20)`) supports `'cancelled'`.
- `process_outbox_queue()` skips `'cancelled'` rows and never schedules them for retry/backoff.
- Existing `'pending'`, `'processing'`, `'sent'`, and `'failed'` semantics are unchanged.

---

## 8. Migration Upgrade and Downgrade Behaviour

- **Upgrade (`015 -> 016`):** Adds the 3 nullable `TIMESTAMPTZ` columns to `users` (metadata-only in PostgreSQL, no table rewrite), creates `account_deletion_audits` with constraints, and builds the 3 indexes.
- **Downgrade (`016 -> 015`):** Drops the 3 indexes, drops `account_deletion_audits`, and drops the 3 columns from `users`.
  - **Data loss warning:** Running `downgrade 015` after deletion requests exist permanently destroys all `account_deletion_audits` history and `users` deletion lifecycle timestamps (`deletion_requested_at`, `scheduled_purge_at`, `deleted_at`).
- **Isolated Reversibility Check:** Verified `015 -> 016 -> 015 -> 016` on disposable database `furever_mig_check` (restored from `furever_test_pre_016.dump`, then dropped) without downgrading `furever_test`.

---

## 9. Backup Creation and Verification

- Created `data/backups/furever_test_pre_016.dump` (`73,148` bytes) via `pg_dump -Fc -d furever_test`.
- Verified archive readability via `pg_restore -l` (`174` TOC entries).

---

## 10. Exact Migration Target and Revision

- `furever_test`: **`016 (head)`**
- `furever_demo`: **`015`** (untouched)

---

## 11. Tests and Exact Results

Command executed against `furever_test`:
```text
..\.venv\Scripts\pytest.exe tests/integration/test_phase_6b_schema_migration.py tests/integration/test_phase_6a1_notification_concurrency.py tests/integration/test_phase_6a_security_hardening.py tests/integration/test_user_data_export.py tests/integration/test_commerce_api.py tests/integration/test_pet_deletion.py tests/integration/test_token_rotation.py tests/unit/test_auth_security.py tests/unit/test_finder_tag_validation.py tests/unit/test_finder_router.py tests/unit/test_tag_router.py tests/unit/test_notifications_flow.py tests/unit/test_immediate_scan_and_notifications.py tests/unit/test_csrf_and_worker_concurrency.py -v
```
Result: **`100 passed in 357.16s (0:05:57)`** (0 failed, 0 skipped), including all 6 new tests in `tests/integration/test_phase_6b_schema_migration.py`.

---

## 12. Ruff and Mypy Results

- **Ruff:** `..\.venv\Scripts\ruff.exe check app/modules/auth/models.py migrations/versions/016_account_deletion_schema.py tests/integration/test_phase_6b_schema_migration.py` -> `All checks passed!`
- **Mypy:** `..\.venv\Scripts\mypy.exe app/modules/auth/models.py` -> `Success: no issues found in 1 source file`

---

## 13. `furever_demo` Preservation Confirmation

Confirmed via `SELECT version_num FROM alembic_version;` on `furever_demo`: remains at **`015`** with all data intact.

---

## 14. Runtime Compatibility Considerations

- **Strict deployment ordering:** Revision `016` **must** be applied to a target database before running application code that imports/queries the updated `User` model (`deletion_requested_at`, `scheduled_purge_at`, `deleted_at`), because SQLAlchemy `SELECT` statements on `User` will reference those columns.
- Do not run code built against revision `016` models against `furever_demo` while `furever_demo` remains at revision `015`.

---

## 15. Remaining Product / Legal Decisions (Future Phases)

- Configurable deletion grace-period duration (e.g., 14 or 30 days) via application settings (intentionally omitted from Phase 6B migration).
- Legal retention window and anonymization policy for `account_deletion_audits`, `orders`, and `consent_records` upon finalization in Phase 6C.

---

## 16. Backup Restoration Limitation & Recommendation

- **Limitation:** Storing `account_deletion_audits` only inside the same PostgreSQL database means restoring an older snapshot (e.g., `pre_016.dump` or a point-in-time backup prior to a deletion) also restores the older audit table state and cannot independently detect or replay deletions finalized *after* that backup was taken.
- **Recommendation (future work, not implemented in Phase 6B):** Reliable post-restore deletion reconciliation requires an independently retained, access-controlled deletion record stored outside the database restore boundary.
