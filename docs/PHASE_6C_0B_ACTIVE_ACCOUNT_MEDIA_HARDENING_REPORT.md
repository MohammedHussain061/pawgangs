# Furever — Phase 6C-0B: Active-Account Request Enforcement & Media Access Hardening Report

**Date:** 2026-11-27  
**Scope:** Active-account database enforcement across mandatory & optional auth dependencies, lock-retaining request transaction boundaries, and uploaded media access hardening  
**Database Revisions Observed:** `furever_test` = **`016`**, `furever_demo` = **`015`** (no migrations created or executed)

---

## 1. Exact Files Modified and Created

### Modified Application Files
- `backend/app/modules/auth/security.py` — added `_authenticate_access_token()`, updated `get_current_user()` and `get_optional_user()` to share `Depends(get_db)`, run fail-closed Redis checks, and enforce PostgreSQL `User.status == "active"` under `users FOR SHARE`.
- `backend/app/main.py` — hardened `serve_uploaded_file()` (`/uploads/{file_path:path}`) traversal check, pet lookup (`Pet.deleted_at.is_(None)` + `User.status == "active"`), and missing-pet rejection (`404`).
- `backend/app/modules/commerce/services.py` — added `commit: bool = True` to `get_or_create_active_cart()` using `begin_nested()` when `commit=False` (`add_cart_item`, `clear_cart`) so `users FOR SHARE` is retained through the outer mutation `commit()`.

### Created & Modified Test Files
- **Created:** `backend/tests/integration/test_phase_6c0b_active_account_media.py` — 5 PostgreSQL + Redis integration tests covering active/inactive/deleted/missing user enforcement, request-scoped `AsyncSession` sharing & `FOR SHARE` lock retention, `get_optional_user()`, `/uploads/` authorization edge cases, and `GET /api/v1/account/data-export`.
- **Modified (mock alignment for mandatory DB check in direct/mocked unit calls):**
  - `backend/tests/unit/test_redis_revocation_fail_closed.py`
  - `backend/tests/unit/test_wave1_hardening.py`
  - `backend/tests/unit/test_csrf_and_worker_concurrency.py`
  - `backend/tests/unit/test_upload_authorization.py`
  - `backend/tests/integration/test_phase_6c0a_auth_session_hardening.py`

---

## 2. Authentication Dependency & `AsyncSession` Transaction Behavior

- Both `get_current_user()` and protected route handlers declare `db: AsyncSession = Depends(get_db)`.
- Because FastAPI resolves `Depends(...)` with `use_cache=True` per request by default, **both receive the exact same `AsyncSession` instance** (explicitly verified in `test_auth_dependency_shares_session_and_retains_for_share_lock_through_commit`).
- `_authenticate_access_token()`:
  1. Validates JWT (`decode_token(token, "access")`).
  2. Runs fail-closed Redis blocklist check (`is_session_revoked`: `401` on `revoked:token:{sid}`, `403` on `revoked:user:{uid}`, `503` on `SessionRevocationError`).
  3. Queries `SELECT status FROM users WHERE id = :user_id FOR SHARE` on the request-scoped `AsyncSession`, rejecting missing users (`401`) and any `status != "active"` including `"pending_deletion"` / `"deleted"` (`403`).

---

## 3. How `users FOR SHARE` Is Retained Through Protected Mutations

- Because `get_current_user()` executes `SELECT status FROM users ... FOR SHARE` on the shared `AsyncSession`, PostgreSQL starts a transaction and retains the row-level `FOR SHARE` lock until the route commits (or rolls back on exit).
- Single-commit mutations (pets CRUD/upload/visibility/delete, tag claim/assign/unassign, order creation, payment initiation, notification read, password change, logout/logout-all, phone verify confirm, cart item update) hold `users FOR SHARE` continuously through `await db.commit()`.
- `add_cart_item()` and `clear_cart()` previously invoked `get_or_create_active_cart()` which executed an inner `await db.commit()` when lazily creating a new `Cart`, prematurely releasing `users FOR SHARE`. Passing `commit=False` uses a savepoint (`db.begin_nested()`) so the outer transaction and `users FOR SHARE` lock stay intact through the outer `await db.commit()`.

---

## 4. Optional-Authentication Behavior & Redis Failure Handling

- **`get_optional_user()`** (`app/modules/auth/security.py`):
  - If no `Authorization: Bearer ...` header and no `access_token` cookie are present, immediately returns `None` (zero DB/Redis calls; anonymous public endpoints unaffected).
  - If a token IS supplied, validates it identically via `_authenticate_access_token(token, db, for_share=True)`:
    - Expired/malformed/revoked-SID/missing-user -> `401 Unauthorized`
    - User-revoked or non-active DB user (`pending_deletion`, `deleted`, etc.) -> `403 Forbidden`
    - Redis outage -> **`503 Service Unavailable`** (never silently downgrades a supplied token to anonymous `None`).

---

## 5. Media Authorization Behavior Before & After (`serve_uploaded_file`)

- **Before (`app/main.py`):**
  1. Path containment checked `str(target_file).startswith(str(safe_base))`.
  2. `pets/{pet_id}/...` queried `select(Pet).where(Pet.id == pet_id)` without checking `Pet.deleted_at` or owner `User.status`.
  3. When `pet is None`, `if pet and pet.owner_id != auth_user.user_id:` skipped the ownership check and fell through to `FileResponse(target_file)`.
  4. `get_optional_user()` ignored Redis revocations and DB user status.
- **After (`app/main.py`):**
  1. Strict `target_file.relative_to(safe_base)` containment (`403` on traversal).
  2. Explicitly joins `Pet` and `User` with `Pet.deleted_at.is_(None)` and `User.status == "active"`.
  3. Missing pets, soft-deleted pets, and inactive/missing-owner pets immediately return `404 Not Found` (never falling through or leaking private ownership/deletion state).
  4. Public visibility remains limited to non-deleted `"lost"` pets or actively tagged pets of active owners; private pet/user/other assets require validated, non-revoked, active-account `auth_user`.

---

## 6. Tests Run & Exact Results (`furever_test`)

Command:
```text
..\.venv\Scripts\pytest.exe tests/integration/test_phase_6c0b_active_account_media.py tests/integration/test_phase_6c0a_auth_session_hardening.py tests/integration/test_user_data_export.py tests/integration/test_pet_deletion.py tests/integration/test_commerce_api.py tests/integration/test_token_rotation.py tests/integration/test_account_settings_integration.py tests/unit/test_upload_authorization.py tests/unit/test_redis_revocation_fail_closed.py tests/unit/test_wave1_hardening.py tests/unit/test_csrf_and_worker_concurrency.py tests/unit/test_pet_router.py tests/unit/test_wave4_storage_and_pagination.py -v
```
Result: **`74 passed in 276.41s (0:04:36)`** (0 failed, 0 skipped).

Targeted Phase 6C-0B + direct unit command (`task-14390`): **`32 passed in 110.31s (0:01:50)`** (0 failed, 0 skipped).

---

## 7. Ruff & Mypy Results

- **Ruff (`ruff.exe check` on all 9 modified/created files):** `All checks passed!`
- **Mypy (`mypy.exe` on `security.py`, `main.py`, `commerce/services.py`):** `Success: no issues found in 3 source files`

---

## 8. Endpoints With Multi-Commit / External-Call Lock Boundaries

Inspected all `.commit()` call sites in `app/modules/`:
- **`POST /api/v1/tags/claim` (`claim_tag`, `tags/services.py:86`):** Commits incremented `failed_pin_attempts` inside an error branch before immediately raising `400 Bad Request` (no subsequent mutation occurs).
- **`POST /api/v1/auth/phone/verify/start` & `resend` (`phone_service.py:102, 288`):** Commits `PhoneVerificationChallenge` before sending the SMS OTP externally; no DB mutation occurs after that `commit()`.
- **`POST /api/v1/auth/phone/verify/confirm` (`phone_service.py`):** Only commits early on failure branches before raising `HTTPException`; single commit on success (`line 210`).
- **`DELETE /api/v1/commerce/cart/items/{item_id}` (`commerce/services.py:415-416`):** Single delete `commit()`, followed only by read/re-load (`get_or_create_active_cart(db, user_id, commit=False)`).
- **`POST /api/v1/commerce/orders/{order_id}/payments` (`commerce/services.py:699-718`):** Executes external `provider.initiate_payment(...)` while holding `users FOR SHARE`, then single `commit()` at line 718; timeout-bounded by provider adapter.

---

## 9. Scope & Database Confirmations

- **No migrations created or executed.** `furever_test` remains at **`016`**; `furever_demo` remains untouched at **`015`**.
- **Out-of-scope untouched:** Finder (`resolve_finder_profile`, `record_finder_scan`, geocoding), notification worker, deletion/cancellation endpoints, refresh-token rotation lock ordering, frontend (`D:\Furrever\frontend` and `pawww-pet-care-market-clean`), Supabase, and Razorpay were all left untouched.
