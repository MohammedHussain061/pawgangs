# Furever — Phase 6A: Authentication, Finder & Notification Worker Security Hardening Report

**Date:** 2026-11-27  
**Scope:** Backend-only security hardening prerequisites identified in `docs/ACCOUNT_DELETION_DESIGN_REVIEW.md`  
**Alembic Revision:** `015` (unchanged; no schema migrations added)

---

## 1. Executive Summary

Phase 6A implemented the security-hardening prerequisites required before introducing account deletion:

1. **Refresh-token rotation hardening:** Non-active or missing users can no longer rotate refresh tokens; active sessions are revoked and Redis revocation markers are written.
2. **Finder smart-tag resolution hardening:** Soft-deleted pets (`deleted_at IS NOT NULL`) and non-active or missing owners return a neutral invalid response without creating `ScanEvent` or `Notification` rows, and a pre-existing exhausted SQLAlchemy `Result` cursor bug in `resolve_finder_profile()` was fixed.
3. **Notification outbox worker revalidation:** `process_outbox_queue()` revalidates `User.status == "active"` immediately before dispatching each outbox task and suppresses/redacts ineligible tasks without logging PII.
4. **Storage deletion hardening:** `S3StorageProvider.delete_file()` no longer falsely returns `True` when unconfigured; object key validation, URL-to-key resolution, local path-traversal containment, idempotent 404/`NoSuchKey` handling, and explicit `StorageDeletionError` propagation were implemented.

No account deletion endpoints, migrations, Razorpay integrations, or frontend changes were made.

---

## 2. Refresh Token Rotation Hardening

**Files modified:**
- `backend/app/infrastructure/token_rotation.py` (`rotate_refresh_token()`)
- `backend/app/modules/auth/services.py` (`refresh_access_token()`)

**Implemented behaviour:**
- After validating token expiry in `rotate_refresh_token()`, the transaction executes `SELECT status FROM users WHERE id = :user_id FOR SHARE`.
- If the user row is missing or `status != "active"`, active `refresh_sessions` for that user are revoked and `rotate_refresh_token()` returns `{"error": "USER_INACTIVE", ...}` without breaking replay/reuse detection (`handle_consumed_token_reuse()`).
- In `refresh_access_token()`, handling `err == "USER_INACTIVE"` writes `revoked:token:{sid}` to Redis (900s TTL) and raises `ValueError("Account is not active")`.

---

## 3. Finder Smart-Tag Resolution Hardening

**File modified:**
- `backend/app/modules/finder/services.py` (`resolve_finder_profile()`)

**Implemented behaviour:**
- Filters out soft-deleted pets (`Pet.deleted_at.is_(None)`) and checks `pet.deleted_at is not None`, returning the neutral response `"This tag is not active or could not be found."`.
- Revalidates owner existence and status (`if not owner or owner.status != "active":`) immediately after fetching the owner and before creating any `ScanEvent` or `Notification`, returning the same neutral response `"This tag is not active or could not be found."`.
- **Cursor bug fix:** `resolve_finder_profile()` previously called `assign_res.scalars().all()` twice, which exhausted the SQLAlchemy `Result` cursor on real PostgreSQL runs and caused `active_assignments` to evaluate as empty. Captured `all_res` once before checking for duplicate active assignments.

---

## 4. Notification Outbox Worker Revalidation

**File modified:**
- `backend/app/modules/notifications/services.py` (`process_outbox_queue()`)

**Implemented behaviour:**
- Immediately before dispatching each outbox task in `process_outbox_queue()`, executes `select(User.status).where(User.id == task.owner_id)`.
- If the owner is missing or `status != "active"`, the task is suppressed and redacted in-place:
  - `status = "failed"`
  - `last_error = "Suppressed: owner account is missing or not active"`
  - `recipient = "[redacted]"`
  - `payload = {}`
- Logs suppression without PII (verified with `caplog` in integration tests).
- No database migration was required (`NotificationOutbox.status` is `VARCHAR(20)` without a check constraint).

---

## 5. Storage Provider Deletion Investigation & Fix

**File modified:**
- `backend/app/modules/storage/provider.py`

**Investigation findings:**
- Neither `boto3`, `aioboto3`, nor `botocore` is present in `backend/pyproject.toml` or `.venv`.
- `Settings` (`app/core/config.py`) has no AWS/S3 credentials or bucket configuration (`upload_file()` is also a logging stub).

**Implemented behaviour:**
- Added `StorageDeletionError`, `validate_object_key()`, and `resolve_storage_key_from_url()`.
- Hardened `LocalStorageProvider._safe_resolve_target()` and `LocalStorageProvider.delete_file()` with traversal/boundary containment.
- Updated `S3StorageProvider.delete_file()` to accept an optional `client` for injection/testing, raise `StorageDeletionError` when `client is None` (rather than falsely returning `True`), treat 404/`NoSuchKey` responses idempotently (`False`), and propagate genuine non-404 errors as `StorageDeletionError`.

---

## 6. Test Suite & Mock Alignments

**New integration test file:**
- `backend/tests/integration/test_phase_6a_security_hardening.py` (9 tests):
  1. `test_refresh_token_rejected_when_user_becomes_non_active`
  2. `test_rotate_refresh_token_rejects_missing_user`
  3. `test_finder_rejects_soft_deleted_pet_and_inactive_owner_neutrally`
  4. `test_finder_rejects_missing_owner`
  5. `test_outbox_worker_suppresses_inactive_and_missing_owners_without_log_leaks`
  6. `test_outbox_worker_revalidates_stale_batch_before_dispatch`
  7. `test_storage_key_validation_and_url_resolution`
  8. `test_s3_delete_fails_explicitly_without_client_and_handles_client_responses`
  9. `test_local_storage_delete_and_traversal_protection`

**Existing unit test mock alignments** (all existing assertions preserved):
- `backend/tests/unit/test_finder_tag_validation.py`: added `status="active"` to `base_test_data` `User`.
- `backend/tests/unit/test_notifications_flow.py`: added `r_active` mock for the new `User.status` query in `test_process_outbox_queue_success` and `test_process_outbox_queue_backoff_and_lockout`.
- `backend/tests/unit/test_immediate_scan_and_notifications.py`: added `status="active"` in `test_1` and `test_4`, and `r_active` mocks in `test_7` and `test_8`.

---

## 7. Verification Results

Executed in `D:\Furrever\backend` after all final code and test edits:

- **Ruff (`ruff.exe check` on all 9 modified/added backend & test files):** `All checks passed!`
- **Mypy (`mypy.exe` on all 5 modified backend source files):** `Success: no issues found in 5 source files`
- **Pytest (12 test files — Phase 6A integration tests + auth, token rotation, pet deletion, finder, tag, notification, worker concurrency, storage, and upload authorization suites):** `90 passed in 555.74s (0:09:15)` (0 failed, 0 skipped)
- **Database state:** `furever_demo` remains untouched; tests ran against `furever_test` at Alembic revision `015`.

---

## 8. Remaining Notes for Future Phases (6B / 6C)

1. **Concurrent deletion outbox micro-window:** Per-task `User.status` revalidation in `process_outbox_queue()` catches accounts inactivated before dispatch, but cannot prevent a micro-window race if a concurrent account-deletion transaction commits *after* `SELECT status FROM users` and *before* an external provider HTTP call completes. Phase 6B/6C should lock or atomically cancel pending outbox rows within the `FOR UPDATE` deletion transaction (and consider adding a dedicated `'cancelled'` status).
2. **Live S3 deletion:** Installing an S3 SDK (`boto3`/`aioboto3`) and adding S3 bucket/credential settings remain required before live S3 deletion is enabled in production.
