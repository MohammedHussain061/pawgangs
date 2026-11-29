# Furever — Backend Implementation Phase 3: Pet Deletion API Report

**Document Version:** 1.0.0  
**Date:** 2026-11-26  
**Status:** Complete & Verified  
**Scope:** Backend-Only (`D:\Furrever\backend`)  
**Databases:** `furever_demo` & `furever_test` at Alembic Revision `015`

---

## 1. Executive Summary

Implemented `DELETE /api/v1/pets/{pet_id}` to allow authenticated pet owners to delete their own pet profiles safely while preserving historical scan events, notification records, and smart tag lifecycle integrity.

---

## 2. Files Changed

| File | Change |
|---|---|
| `backend/migrations/versions/015_add_pet_deleted_at.py` | Forward-only migration adding nullable `deleted_at` (`TIMESTAMPTZ`) and `ix_pets_owner_deleted` index to `pets`. |
| `backend/app/modules/pets/models.py` | Added `deleted_at` column and `ix_pets_owner_deleted` index to `Pet`. |
| `backend/app/modules/pets/services.py` | Filtered `deleted_at IS NULL` in `list_pets()` and `get_pet()`; added transactional `delete_pet()` with active-tag conflict check. |
| `backend/app/modules/pets/router.py` | Added `DELETE /api/v1/pets/{pet_id}` (`204 No Content`, documented `401`, `404`, `409` in OpenAPI). |
| `backend/tests/integration/test_pet_deletion.py` | Added 7 focused integration & contract tests covering auth, IDOR, tag conflict, historical preservation, and rollback. |

---

## 3. Deletion Strategy & Justification

- **Foreign-Key Audit:** In `furever_demo`, `scan_events.pet_id`, `notifications.pet_id`, `tag_assignments.pet_id`, and `pet_field_visibility.pet_id` all declare `ON DELETE CASCADE`. Hard-deleting a `pets` row would cascade-delete historical scan events, notifications, and tag assignment history.
- **Soft Deletion (`deleted_at`):** Adding `pets.deleted_at` is the smallest safe change that preserves all historical `scan_events`, `notifications`, `notification_outbox`, and `tag_assignments` without altering existing foreign keys or performing a broad schema redesign.
- **Query Isolation:** Filtering `Pet.deleted_at.is_(None)` in `list_pets()` and `get_pet()` hides soft-deleted pets from all owner CRUD, visibility, photo upload, last-scan, and tag-assignment endpoints, while `GET /api/v1/scans` and `GET /api/v1/notifications` continue to resolve historical records cleanly.

---

## 4. Tag Lifecycle & Historical Data Preservation

- **Active Tag Safeguard:** `delete_pet()` locks the owned `Pet` row (`SELECT ... FOR UPDATE`) and checks `tag_assignments` for any active assignment (`unassigned_at IS NULL`). If one exists, deletion is rejected with `409 Conflict` (`"Cannot delete a pet while a smart tag is actively assigned. Unassign the tag first."`).
- **No Silent Unclaim/Reset:** Deleting a pet never releases or resets `Tag.state` or `TagClaim`. Owners must explicitly unassign via `DELETE /api/v1/tags/{tag_id}/assignments/current` first, after which the pet can be deleted while the tag remains `claimed` by the owner.
- **Lost Mode Reset:** Upon soft deletion, `pet.status` is reset to `"normal"` so a deleted pet's uploaded photo is no longer treated as an active `"lost"` public asset.

---

## 5. Migration Details

- **Revision:** `015` (revises `014`).
- **Verification:** Executed `alembic upgrade 015`, `alembic downgrade 014`, and `alembic upgrade 015` on `furever_test`, then upgraded `furever_demo` cleanly to `015`.

---

## 6. Automated Tests & Static Checks

- **Ruff (`ruff check`):** Clean (`All checks passed!`).
- **Mypy (`mypy app/modules/pets`):** `Success: no issues found in 5 source files`.
- **Pytest (`furever_test`):**
  - `tests/integration/test_pet_deletion.py`: **7 passed** (OpenAPI contract, 401 unauthenticated, 204 success + 404 repeated delete, IDOR/nonexistent 404, 409 active tag block + unassign + 204 delete preserving claimed tag, scan/notification history preservation, commit-failure rollback).
  - Combined targeted + regression run (`test_pet_deletion.py`, `test_pet_router.py`, `test_pet_schemas.py`, `test_tag_router.py`, `test_tag_security.py`, `test_finder_router.py`, `test_upload_authorization.py`): **38 passed in 148.57s**.

---

## 7. Unresolved Limitations

- Physical uploaded pet image files in `data/uploads/pets/{pet_id}/` are not purged from disk on soft-delete so historical references remain intact; a future retention/GDPR purge job can clean them up when hard-anonymizing deleted records.
