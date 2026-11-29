# Furever — Phase 6C-0E: Tag Assignment & Service-Layer Concurrency Hardening Report

**Date:** 2026-11-27  
**Scope:** Resolving the HIGH findings from Phase 6C-0D (`tag_assignments`, `tag_claims`, Finder `FOR SHARE` retention, global lock ordering, and direct service-layer active-owner enforcement)  
**Database Revisions Observed:** `furever_test` = **`017 (head)`**, `furever_demo` = **`015`** (untouched)

---

## 1. Exact Files Modified and Created

### Modified Application Files
- `backend/app/modules/auth/security.py` — added `require_active_owner(db, owner_id)` acquiring `users FOR SHARE` first (`404` if missing, `403` if `status != "active"`).
- `backend/app/modules/pets/services.py` — enforced `await require_active_owner(db, owner_id)` at the start of `create_pet()`, `update_pet()`, `update_lost_mode()`, and `delete_pet()`; added `for_update: bool = False` to `get_pet()` (enabled on `update_pet()` and `update_lost_mode()`); added `.with_for_update()` on `active_assign_stmt` in `delete_pet()` (`users FOR SHARE -> pets FOR UPDATE -> tag_assignments FOR UPDATE`).
- `backend/app/modules/tags/models.py` — declared partial unique indexes `uq_tag_claims_one_current_per_tag` (`tag_id` where `claim_status = 'current'`) on `TagClaim` and `uq_tag_assignments_one_active_per_tag` (`tag_id` where `unassigned_at IS NULL`) on `TagAssignment`.
- `backend/app/modules/tags/services.py` — hardened `claim_tag()`, `verify_tag_ownership()`, `assign_tag_to_pet()`, and `unassign_tag_from_pet()` with `require_active_owner()` first, row-level locking following the global order (`users -> pets -> tags -> tag_claims -> tag_assignments`), closing prior active assignments with `await db.flush()` before inserting new active rows, and atomic rollback on failure.
- `backend/app/modules/finder/services.py` — added `.with_for_update(read=True)` on `recheck_assign_stmt` in `resolve_finder_profile(record_scan=True)` and `record_finder_scan()` so active `TagAssignment` rows stay locked `FOR SHARE` through commit.

### Created Database Migration & Backup
- `backend/migrations/versions/017_enforce_active_tag_uniqueness.py` (`revision = "017"`, `down_revision = "016"`).
- `data/backups/furever_test_pre_017.dump` (`77,096` bytes, `181` TOC entries verified via `pg_restore -l`).

### Created & Updated Test Files
- **Created:** `backend/tests/integration/test_phase_6c0e_tag_assignment_concurrency.py` (10 integration test functions / 12 parametrized invocations).
- **Updated / Aligned:**
  - `backend/tests/integration/test_phase_6b_schema_migration.py` — updated revision assertion from `== "016"` to `int(rev) >= 16` while keeping all `016` schema assertions intact.
  - `backend/tests/integration/test_live_recovery_acceptance.py` — set explicit `status="active"` on seeded `User` in `test_notification_worker_concurrency_locking` so Phase 6A's active-owner worker check does not cancel the test's outbox tasks.
  - `backend/tests/unit/test_phone_verification_flow.py` — aligned mocked `db.execute.side_effect` lists with `claim_tag()` and Phase 6C-0C's post-lock revalidation in `resolve_finder_profile()`.
  - `backend/tests/unit/test_website_api_acceptance.py` — aligned mocked `db.execute.side_effect` sequences with hardened `claim_tag()`, `assign_tag_to_pet()`, `update_lost_mode()`, `resolve_finder_profile()`, and `record_finder_scan()`.

---

## 2. Duplicate Preflight & Database Schema Verification

### Preflight Duplicate Queries (`furever_test` before migration `017`)
- `SELECT tag_id, count(*) FROM tag_assignments WHERE unassigned_at IS NULL GROUP BY tag_id HAVING count(*) > 1;` -> **`0 rows`**
- `SELECT tag_id, count(*) FROM tag_claims WHERE claim_status = 'current' GROUP BY tag_id HAVING count(*) > 1;` -> **`0 rows`**

### Migration `017` Reversibility & Target Databases
- Created isolated disposable database `furever_mig_check`, restored `data/backups/furever_test_pre_017.dump`, ran `016 -> 017 -> 016 -> 017 (head)` via `python -m alembic`, then dropped `furever_mig_check`.
- Upgraded `furever_test` cleanly to **`017 (head)`**.
- Confirmed `psql` `\d tag_assignments` includes `"uq_tag_assignments_one_active_per_tag" UNIQUE, btree (tag_id) WHERE unassigned_at IS NULL`.
- Confirmed `psql` `\d tag_claims` includes `"uq_tag_claims_one_current_per_tag" UNIQUE, btree (tag_id) WHERE claim_status::text = 'current'::text`.
- Confirmed `furever_demo` remains untouched at revision **`015`**.

---

## 3. Global Lock Order & Lock-Retention Boundaries

All lifecycle-sensitive paths strictly acquire row locks in one canonical order:

**`users -> pets -> tags -> tag_claims -> tag_assignments -> notification_outbox`**

| Operation | Lock Sequence Held Through `commit()` |
|---|---|
| `create_pet()` | `users FOR SHARE` |
| `update_pet()` | `users FOR SHARE` -> `pets FOR UPDATE` |
| `update_lost_mode()` | `users FOR SHARE` -> `pets FOR UPDATE` |
| `delete_pet()` | `users FOR SHARE` -> `pets FOR UPDATE` -> `tag_assignments FOR UPDATE` |
| `claim_tag()` | `users FOR SHARE` -> `tags FOR UPDATE` -> `tag_claims FOR UPDATE` |
| `assign_tag_to_pet()` | `users FOR SHARE` -> `pets FOR SHARE` -> `tags FOR UPDATE` -> `tag_claims FOR SHARE` -> `tag_assignments FOR UPDATE` (`flush()` before new active insert) |
| `unassign_tag_from_pet()` | `users FOR SHARE` -> `tags FOR UPDATE` -> `tag_claims FOR SHARE` -> `tag_assignments FOR UPDATE` |
| `resolve_finder_profile(record_scan=True)` | `users FOR SHARE` -> `pets FOR SHARE` -> `tags FOR SHARE` -> `tag_assignments FOR SHARE` -> `ScanEvent` / `Notification` / `NotificationOutbox` |
| `record_finder_scan()` | External geocoding unlocked -> `users FOR SHARE` -> `pets FOR SHARE` -> `tags FOR SHARE` -> `tag_assignments FOR SHARE` -> `ScanEvent` / `Notification` / `NotificationOutbox` |

---

## 4. Direct Service-Layer Active-Owner Enforcement

- Added `require_active_owner(db, owner_id)` in `backend/app/modules/auth/security.py`, which acquires `SELECT ... FROM users WHERE id = :owner_id FOR SHARE` and raises `404` if missing or `403` if `status != "active"`.
- Invoked directly at the start of all 7 targeted service mutations (`create_pet`, `update_pet`, `update_lost_mode`, `delete_pet`, `claim_tag`, `assign_tag_to_pet`, `unassign_tag_from_pet`), ensuring internal script or service-level callers cannot bypass FastAPI dependency checks or create AB-BA lock-order inversions against `users FOR UPDATE`.

---

## 5. Verification Results (`furever_test` at Revision `017`)

### Ruff
Command:
```text
python -m ruff check app/modules/auth/security.py app/modules/pets/services.py app/modules/tags/models.py app/modules/tags/services.py app/modules/finder/services.py migrations/versions/017_enforce_active_tag_uniqueness.py tests/integration/test_phase_6c0e_tag_assignment_concurrency.py tests/integration/test_phase_6b_schema_migration.py tests/integration/test_live_recovery_acceptance.py tests/unit/test_phone_verification_flow.py tests/unit/test_website_api_acceptance.py
```
Result: **`All checks passed!`**

### Mypy
Command:
```text
python -m mypy app/modules/auth/security.py app/modules/pets/services.py app/modules/tags/models.py app/modules/tags/services.py app/modules/finder/services.py migrations/versions/017_enforce_active_tag_uniqueness.py
```
Result: **`Success: no issues found in 6 source files`**

### Pytest (Phase 6C-0E + Full Regression Suite)
Command:
```text
python -m pytest tests/integration/test_phase_6c0e_tag_assignment_concurrency.py tests/integration/test_phase_6c0c_finder_concurrency.py tests/integration/test_phase_6c0b_active_account_media.py tests/integration/test_phase_6c0a_auth_session_hardening.py tests/integration/test_phase_6a_security_hardening.py tests/integration/test_phase_6a1_notification_concurrency.py tests/integration/test_phase_6b_schema_migration.py tests/integration/test_pet_deletion.py tests/integration/test_live_recovery_acceptance.py tests/unit/test_tag_router.py tests/unit/test_pet_router.py tests/unit/test_finder_tag_validation.py tests/unit/test_finder_router.py tests/unit/test_phone_verification_flow.py tests/unit/test_website_api_acceptance.py -v
```
Result: **`99 passed in 386.61s (0:06:26)`** (`0 failed`, `0 skipped`), including all 12 parametrized test cases in `tests/integration/test_phase_6c0e_tag_assignment_concurrency.py`:
- `test_require_active_owner_enforces_missing_and_inactive_states` — PASSED
- `test_direct_pet_and_tag_services_reject_inactive_and_missing_owners[pending_deletion]` — PASSED
- `test_direct_pet_and_tag_services_reject_inactive_and_missing_owners[deleted]` — PASSED
- `test_direct_pet_and_tag_services_reject_inactive_and_missing_owners[suspended]` — PASSED
- `test_partial_unique_indexes_enforce_single_active_assignment_and_current_claim` — PASSED
- `test_concurrent_assign_tag_to_different_pets_serializes_with_single_active_row` — PASSED
- `test_concurrent_claim_tag_serializes_with_one_winner_and_one_rejection` — PASSED
- `test_finder_holds_tag_assignment_for_share_blocking_concurrent_unassign_through_commit` — PASSED
- `test_concurrent_record_finder_scan_and_reassign_serialize_cleanly` — PASSED
- `test_concurrent_delete_pet_and_assign_tag_serialize_without_deadlock` — PASSED
- `test_account_deactivation_for_update_blocks_and_rejects_direct_services` — PASSED
- `test_tag_claim_and_assignment_rollback_atomicity_on_commit_failure` — PASSED

---

## 6. Readiness Assessment & Remaining Scope Notes

- All HIGH concurrency, uniqueness, lock-ordering, and direct service-layer authorization findings from Phase 6C-0D are resolved and verified against live PostgreSQL (`furever_test` at `017`).
- Non-mutated sibling helpers outside the 7 targeted services (e.g., `set_pet_visibility()`, `list_pets()`, `list_owner_tags()`) continue to rely on HTTP-layer `get_current_user()` active-account checks.
- Account deletion request, cancellation, and purge finalization endpoints remain unimplemented pending Phase 6C feature authorization.
- **No frontend files (`D:\Furrever\frontend`, `pawww-pet-care-market-clean`), Supabase connections, or Razorpay integrations were modified.**
