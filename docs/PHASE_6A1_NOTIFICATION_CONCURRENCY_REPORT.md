# Furever — Phase 6A.1: Notification Dispatch Concurrency & Deletion-Safety Hardening Report

**Date:** 2026-11-27  
**Scope:** Notification outbox concurrency serialization, terminal cancellation semantics, and S3 deletion contract review  
**Alembic Revision:** `015` (unchanged; no schema migrations created or executed)

---

## 1. Existing Worker Transaction and Locking Behaviour (Before Phase 6A.1)

Prior to Phase 6A.1, `process_outbox_queue()` in `backend/app/modules/notifications/services.py` (invoked by `run_outbox_worker()` in `backend/app/main.py`) executed a single transaction per batch:

1. **Outbox selection & locking:** Executed `SELECT ... FROM notification_outbox WHERE status = 'pending' AND next_attempt_at <= :now ORDER BY created_at ASC LIMIT :limit FOR UPDATE SKIP LOCKED`.
2. **Owner-status check:** Inside the `for task in tasks:` loop, executed an unlocked `SELECT status FROM users WHERE id = :owner_id`.
3. **Provider call & persistence:** Called the external provider (`EmailProvider`, `SMSProvider`, `WhatsAppProvider`) and updated `task.status` (`"sent"`, `"pending"`, or `"failed"`).
4. **Transaction commit:** Committed once at the end of the entire batch.

---

## 2. Concurrency Defect and Resolution

### Defect
Because `SELECT status FROM users WHERE id = :owner_id` held **no lock** on `users`, under PostgreSQL `READ COMMITTED`:
- A concurrent account-deactivation transaction could acquire `users`, set `User.status` to an inactive/deleted state, and commit **after** the worker read `"active"` and **before** the external provider call ran.
- Conversely, if the worker held `FOR UPDATE` on `notification_outbox` while waiting on `FOR SHARE` on `users`, and a concurrent deactivation held `FOR UPDATE` on `users` while attempting to `UPDATE notification_outbox`, an **AB-BA deadlock** would occur.
- Additionally, batch-wide commits kept all locks held across unrelated owners' provider HTTP calls.

### Resolution
`process_outbox_queue()` now separates batch claiming from per-task owner-locked dispatch:
1. **Short claim transaction:** Claims due `"pending"` rows (and stale `"processing"` rows whose `PROCESSING_LEASE_SECONDS = 120` lease has expired) with `FOR UPDATE SKIP LOCKED`, marks `status = "processing"` and `next_attempt_at = now + 120s`, and commits immediately.
2. **Per-task owner-locked transaction:** For each claimed task:
   - Acquires `SELECT status FROM users WHERE id = :owner_id FOR SHARE` (`with_for_update(read=True)`) **first**.
   - Revalidates `owner_status == "active"` **after** acquiring the lock.
   - If inactive or missing, cancels and redacts the task (`status = "cancelled"`, `recipient = "[redacted]"`, `payload = {}`) without calling any provider, and commits.
   - If active, calls the external provider (bounded by the 10s HTTP client timeout configured in `SendGridEmailProvider`, `TwilioSMSProvider`, and `TwilioWhatsAppProvider`), updates delivery/backoff state, and commits immediately, releasing the `users` `FOR SHARE` lock before moving to the next task.
   - If `db.commit()` fails after provider acceptance (or if cascade deletion removed the row), `await db.rollback()` releases the lock cleanly without aborting remaining independent tasks.

---

## 3. Locking Mechanism and Transaction Boundaries

| Phase | Lock Acquired | Tables Locked | Duration |
|---|---|---|---|
| **1. Batch Claim** | `FOR UPDATE SKIP LOCKED` | `notification_outbox` (due rows only) | Sub-millisecond; released at claim `COMMIT` |
| **2. Per-Task Dispatch** | `FOR SHARE` (`with_for_update(read=True)`) | Single `users` row (`owner_id` only) | Single task's provider call (bounded by 10s HTTP timeout) + outcome `COMMIT` |

**Throughput & Isolation Properties:**
- Multiple worker processes/containers never pick up the same row (`FOR UPDATE SKIP LOCKED` + `"processing"` claim lease).
- Unrelated owners' rows are never locked; Owner A's deactivation does not block Owner B's dispatch.
- Consistent lock ordering (`users` before `notification_outbox` mutations) prevents AB-BA deadlocks with Phase 6C deactivation.

---

## 4. Future Account-Deactivation Coordination Contract (Phase 6C)

Phase 6C account deactivation / deletion-request transactions **must** follow this exact lock and statement order:

1. **Acquire exclusive owner lock:**
   ```sql
   SELECT * FROM users WHERE id = :owner_id FOR UPDATE;
   ```
2. **Verify current account state** (e.g., reject/idempotently handle already-deleted accounts).
3. **Update account status** to the inactive/deletion-pending state (`User.status = ...`).
4. **Cancel pending and in-flight outbox notifications** in the same transaction:
   ```sql
   UPDATE notification_outbox
   SET status = 'cancelled',
       last_error = 'Cancelled: owner account deactivated',
       recipient = '[redacted]',
       payload = '{}'::json
   WHERE owner_id = :owner_id
     AND status IN ('pending', 'processing');
   ```
5. **Commit the transaction.**

### Serialization Guarantees
- **Worker acquires `FOR SHARE` first:** Deactivation blocks at Step 1 (`FOR UPDATE` on `users`) until the in-flight provider call finishes and the worker commits.
- **Deactivation acquires `FOR UPDATE` first:** Worker blocks at `SELECT status FROM users ... FOR SHARE` until deactivation commits; upon waking, the worker observes the non-active `User.status` and cancels/redacts the task without calling any provider.
- **Post-commit guarantee:** No new external provider dispatch can begin after deactivation has committed.

---

## 5. Outbox Terminal-Status Behaviour

- `notification_outbox.status` is `VARCHAR(20)` (`sa.String(20)`) with no PostgreSQL `CHECK` constraint or enum, so `"cancelled"` is supported without a schema migration.
- `"cancelled"` is now used exclusively for intentionally suppressed/deactivated-owner tasks (`recipient = "[redacted]"`, `payload = {}`).
- `"failed"` is reserved strictly for genuine provider/delivery exhaustion (`attempts >= max_attempts`).
- `_handle_failure()` explicitly resets `task.status = "pending"` when scheduling exponential backoff retries from `"processing"`.
- `process_outbox_queue()` only selects `"pending"` rows (and lease-expired `"processing"` rows), so `"cancelled"`, `"sent"`, and `"failed"` rows are strictly terminal and never retried.

---

## 6. S3 Deletion Semantics Review

Reinspected `backend/app/modules/storage/provider.py`:
- **Unconfigured S3:** `S3StorageProvider.delete_file()` raises `StorageDeletionError` when `self._client is None` (no S3 SDK/`boto3` added).
- **Genuine remote errors:** Non-404 errors log safely and raise `StorageDeletionError`.
- **Idempotent absence (`False`):** Both `LocalStorageProvider.delete_file()` and `S3StorageProvider.delete_file()` return `True` when an object is deleted and `False` when the object is already absent (404 / `NoSuchKey` / `NotFound`). Documented explicitly on `StorageProvider.delete_file()` that idempotent cleanup callers treat both `True` and `False` as completed deletion and retry/fail only on `StorageDeletionError`.
- **Local traversal protection:** `LocalStorageProvider._safe_resolve_target()` and `validate_object_key()` remain intact.

---

## 7. Tests Added & Exact Results

Created `backend/tests/integration/test_phase_6a1_notification_concurrency.py` (10 real PostgreSQL integration tests against `furever_test`, using `asyncio.Event` synchronization and fake providers only):

1. `test_worker_lock_first_blocks_deactivation_until_dispatch_finishes` — PASSED
2. `test_deactivation_lock_first_prevents_dispatch_and_cancels_outbox` — PASSED
3. `test_multiple_workers_cannot_dispatch_same_outbox_twice` — PASSED
4. `test_independent_owners_not_blocked_by_each_other` — PASSED
5. `test_inactive_owner_never_calls_provider_and_cancels_task` — PASSED
6. `test_missing_owner_never_calls_provider` — PASSED
7. `test_cancelled_task_never_dispatched_or_retried` — PASSED
8. `test_provider_timeout_schedules_retry_and_releases_locks` — PASSED
9. `test_provider_accepts_but_commit_fails_recovers_after_lease` — PASSED
10. `test_active_owner_delivery_and_max_attempts_failed_semantics` — PASSED

Updated `backend/tests/integration/test_phase_6a_security_hardening.py` to expect `status == "cancelled"` for inactive-owner outbox suppression.

**Regression Command & Exact Count (`furever_test`):**
```text
..\.venv\Scripts\pytest.exe tests/integration/test_phase_6a1_notification_concurrency.py tests/integration/test_phase_6a_security_hardening.py tests/integration/test_token_rotation.py tests/integration/test_pet_deletion.py tests/unit/test_auth_security.py tests/unit/test_finder_tag_validation.py tests/unit/test_finder_router.py tests/unit/test_tag_router.py tests/unit/test_notifications_flow.py tests/unit/test_immediate_scan_and_notifications.py tests/unit/test_csrf_and_worker_concurrency.py tests/unit/test_wave4_storage_and_pagination.py tests/unit/test_upload_authorization.py -v
```
Result: **`100 passed in 351.46s (0:05:51)`** (0 failed, 0 skipped).

---

## 8. Ruff & Mypy Results

- **Ruff:** `..\.venv\Scripts\ruff.exe check app/modules/notifications/models.py app/modules/notifications/schemas.py app/modules/notifications/services.py app/modules/storage/provider.py tests/integration/test_phase_6a_security_hardening.py tests/integration/test_phase_6a1_notification_concurrency.py` -> `All checks passed!`
- **Mypy:** `..\.venv\Scripts\mypy.exe app/modules/notifications/models.py app/modules/notifications/schemas.py app/modules/notifications/services.py app/modules/storage/provider.py` -> `Success: no issues found in 4 source files`

---

## 9. Migration & Database Revision Confirmation

- `..\.venv\Scripts\alembic.exe current` -> **`015 (head)`**
- No migrations were created or executed. `furever_demo` remains untouched.

---

## 10. Remaining External-Provider Delivery Limitations

- External email/SMS/WhatsApp HTTP APIs cannot be transactionally rolled back once a provider accepts a request.
- If a worker process crashes or loses its database connection **after** the external provider accepts a message and **before** `await db.commit()` succeeds, the session rolls back, releases the `users` `FOR SHARE` lock, and leaves the outbox row in `"processing"` until `PROCESSING_LEASE_SECONDS` (120s) expires, resulting in **at-least-once** delivery semantics.

---

## 11. Instructions for Phase 6C

When implementing account deactivation / deletion requests in Phase 6C:
1. Always acquire `SELECT ... FROM users WHERE id = :owner_id FOR UPDATE` **before** updating `User.status` or modifying `notification_outbox`.
2. Within that same transaction, cancel both `'pending'` and `'processing'` outbox rows for `owner_id` (`status = 'cancelled'`, redact `recipient` and `payload`).
3. Never reverse this lock order (`users` -> `notification_outbox`) in any deletion or cleanup job.
