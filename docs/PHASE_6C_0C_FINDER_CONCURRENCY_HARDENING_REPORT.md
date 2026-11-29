# Furever — Phase 6C-0C: Finder Resolution & Scan Concurrency Hardening Report

**Date:** 2026-11-27  
**Scope:** Concurrency, lock-order, and deletion-safety hardening for `resolve_finder_profile()` and `record_finder_scan()`  
**Database Revisions Observed:** `furever_test` = **`016`**, `furever_demo` = **`015`** (no migrations created or executed)

---

## 1. Exact Files Modified and Created

### Modified Application File
- `backend/app/modules/finder/services.py` — added `_extract_active_assignment()` and `_validate_tag_pet_claim_consistency()`; hardened `resolve_finder_profile()` and `record_finder_scan()` with consistent `users FOR SHARE -> pets -> tags -> tag_assignments -> notification_outbox` locking, external geocoding before lock acquisition, post-lock relationship revalidation, `ScanEvent.pet_id` scoping, and atomic rollback on failure.

### Created & Modified Test Files
- **Created:** `backend/tests/integration/test_phase_6c0c_finder_concurrency.py` — 8 PostgreSQL integration tests (10 parametrized invocations) covering resolution states, scan recording, geocoding-window races (`owner_deactivated`, `pet_deleted`, `tag_reassigned`), `users FOR SHARE` serialization against deactivation, rollback atomicity, pet-deletion/tag-unassign concurrency without deadlocks, and privacy invariants.
- **Aligned (mock sequence matching post-lock revalidation / owner fields):**
  - `backend/tests/unit/test_finder_tag_validation.py`
  - `backend/tests/unit/test_immediate_scan_and_notifications.py`

---

## 2. Before / After Finder Resolution Transaction Flow (`resolve_finder_profile`)

- **Before:** Resolved `Tag`, `TagAssignment`, `Pet` (`deleted_at IS NULL`), `PetFieldVisibility`, then queried `User` **without** `FOR SHARE`, and created `ScanEvent` + `Notification` + `NotificationOutbox` + committed. A concurrent deactivation committing between the `User` read and `commit()` left a scan/notification committed for an inactive owner.
- **After:**
  1. Preliminary non-locking lookup of `Tag`, active `TagAssignment` (with duplicate active check), non-deleted `Pet`, ownership/claim consistency, and `PetFieldVisibility`.
  2. Acquires **`users FOR SHARE`** (`SELECT ... FROM users WHERE id = :owner_id FOR SHARE`) and validates `owner is not None and owner.status == "active"`; otherwise rolls back and returns the neutral invalid response.
  3. Under `users FOR SHARE`, revalidates `Pet` (`deleted_at IS NULL`, `owner_id == owner.id`, `FOR SHARE` when `record_scan=True`), `Tag` (`state == "claimed"`, `FOR SHARE` when `record_scan=True`), and active `TagAssignment` (`pet_id == pet.id`, ownership/claim consistency).
  4. Projects allow-listed public details from post-lock `Pet` state; when `record_scan=True`, inserts `ScanEvent`, `Notification`, and `NotificationOutbox` in one atomic transaction wrapped in `try / except -> rollback / raise`, retaining `users FOR SHARE` through `await db.commit()`. When `record_scan=False`, closes cleanly with `await db.rollback()`.

---

## 3. Before / After Scan-Recording Transaction Flow (`record_finder_scan`)

- **Before:** Held no locks on `User`/`Pet`/`Tag`, omitted `Pet.deleted_at.is_(None)` and `User.status == "active"`, matched `ScanEvent` only by `tag_id` (not `pet_id`), and executed `reverse_geocode_coarse_area()` inline before updating/inserting.
- **After:**
  1. Non-locking preliminary validation of `Tag` (`claimed`), active `TagAssignment`, `Pet` (`deleted_at IS NULL`), claim/ownership consistency, `User.status == "active"`, and idempotency key; closes read-only snapshot cleanly (`await db.rollback()`).
  2. Performs coordinate generalization (`generalize_coordinates`) and external HTTP `reverse_geocode_coarse_area()` **before** acquiring any database row locks.
  3. Begins protected transaction by acquiring **`users FOR SHARE` FIRST**, confirming `owner.status == "active"`.
  4. Revalidates `Pet` (`owner_id == owner.id`, `deleted_at IS NULL`, `FOR SHARE`), `Tag` (`state == "claimed"`, `FOR SHARE`), and active `TagAssignment` (`pet_id == pet.id`) + idempotency key; rejects neutrally (`404 Tag not found or not active`) if anything changed during geocoding.
  5. Scopes existing `scan_id` / 2-minute fallback `ScanEvent` lookup by **both** `tag_id == tag.id` and `pet_id == pet.id`, then updates or creates `ScanEvent` + `Notification` / `NotificationOutbox` and commits atomically (`rollback` on exception).

---

## 4. Lock Acquisition Order and Lock-Retention Boundaries

Global order strictly preserved across all concurrent paths:
**`users` -> `pets` -> `tags` -> `tag_assignments` -> `notification_outbox`**

- `resolve_finder_profile(record_scan=True)`: acquires `users FOR SHARE` -> `pets FOR SHARE` -> `tags FOR SHARE` -> inserts `ScanEvent` / `Notification` / `NotificationOutbox` -> `commit()`.
- `record_finder_scan()`: external geocoding runs unlocked -> acquires `users FOR SHARE` -> `pets FOR SHARE` -> `tags FOR SHARE` -> updates/inserts `ScanEvent` / `Notification` / `NotificationOutbox` -> `commit()`.
- Compatible with `delete_pet` (`users FOR SHARE` in `get_current_user` -> `pets FOR UPDATE`), tag assignment mutations (`users FOR SHARE` in `get_current_user` -> `tags`/`pets`/`tag_assignments`), Phase 6A.1 worker (`users FOR SHARE` -> single `notification_outbox`), and Phase 6C deactivation (`users FOR UPDATE` -> `pets`/`tags` -> `notification_outbox`).

---

## 5. Geocoding Placement Relative to Database Locks

- `generalize_coordinates()` and external Google Maps HTTP `reverse_geocode_coarse_area()` execute strictly between preliminary validation (`await db.rollback()`) and `SELECT ... FROM users ... FOR SHARE`.
- Verified directly by `test_record_scan_rejects_changes_during_external_geocoding_without_holding_locks`: while `reverse_geocode_coarse_area` is paused, `SELECT ... FROM users ... FOR UPDATE NOWAIT` succeeds immediately with zero lock contention.

---

## 6. Privacy Guarantees Verified by Tests

Verified in `test_phase_6c0c_finder_concurrency.py`:
- Raw GPS coordinates (`47.6062`, `-122.3321`) are generalized before persistence (`generalized_latitude != 47.6062`, `generalized_longitude != -122.3321`, `uncertainty_radius_meters >= 5000`).
- Raw client IP (`203.0.113.42`, `198.51.100.77`) is never persisted (`ip_hash != raw_ip`).
- Denied/missing location on a subsequent scan never reuses prior scan coordinates or coarse labels.
- Private `PetFieldVisibility` fields (`medical_information`) remain excluded from `public_details`, and inactive/pending-deletion/deleted owners produce identical neutral `valid=False` responses without leaking status.

---

## 7. Concurrency Scenarios Tested & Exact Results (`furever_test`)

Command:
```text
..\.venv\Scripts\pytest.exe tests/integration/test_phase_6c0c_finder_concurrency.py tests/integration/test_phase_6a_security_hardening.py tests/integration/test_phase_6a1_notification_concurrency.py tests/integration/test_phase_6c0a_auth_session_hardening.py tests/integration/test_phase_6c0b_active_account_media.py tests/integration/test_pet_deletion.py tests/unit/test_finder_tag_validation.py tests/unit/test_finder_router.py tests/unit/test_tag_router.py tests/unit/test_pet_router.py tests/unit/test_notifications_flow.py tests/unit/test_immediate_scan_and_notifications.py tests/unit/test_csrf_and_worker_concurrency.py -v
```
Result: **`85 passed in 308.92s (0:05:08)`** (0 failed, 0 skipped), including all 10 parametrized test cases in `tests/integration/test_phase_6c0c_finder_concurrency.py`:
- `test_finder_resolution_active_and_rejected_states` — PASSED
- `test_scan_recording_active_and_no_stale_location_reuse_and_privacy` — PASSED
- `test_record_scan_rejects_changes_during_external_geocoding_without_holding_locks[owner_deactivated]` — PASSED
- `test_record_scan_rejects_changes_during_external_geocoding_without_holding_locks[pet_deleted]` — PASSED
- `test_record_scan_rejects_changes_during_external_geocoding_without_holding_locks[tag_reassigned]` — PASSED
- `test_finder_resolution_holds_user_for_share_through_commit_and_serializes_with_deactivation` — PASSED
- `test_finder_rollback_on_notification_failure_leaves_zero_partial_rows` — PASSED
- `test_concurrent_finder_pet_deletion_and_tag_unassign_no_deadlock` — PASSED

---

## 8. Ruff & Mypy Results

- **Ruff (`ruff.exe check` on `finder/services.py` and the 3 new/updated Finder test files):** `All checks passed!`
- **Mypy (`mypy.exe` on `app/modules/finder/services.py`):** `Success: no issues found in 1 source file`

---

## 9. Remaining Concurrency Notes

- In direct internal service calls bypassing FastAPI routes (`delete_pet()` or `assign_tag_to_pet()` called directly in scripts/tests without `get_current_user()`), callers do not acquire `users FOR SHARE` before `pets`/`tags`. Normal API requests go through `get_current_user()`, which acquires `users FOR SHARE` first (`users -> pets/tags`).
- Account deletion, cancellation, and finalization endpoints remain unimplemented pending Phase 6C implementation authorization.

---

## 10. Scope & Database Confirmations

- **No migrations were created or executed.** `furever_test` remains at **`016`**, and `furever_demo` remains untouched at **`015`**.
- **No frontend files (`D:\Furrever\frontend`, `pawww-pet-care-market-clean`), Supabase connections, or Razorpay changes were made.**
