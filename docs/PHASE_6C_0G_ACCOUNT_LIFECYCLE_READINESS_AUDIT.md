# Furever — Phase 6C-0G: Consolidated Account Lifecycle Readiness Audit

**Date:** 2026-11-27  
**Mode:** Strictly Read-Only Audit (no source, test, migration, config, or database changes)  
**Database Revisions Observed:** `furever_test` = **`017`**, `furever_demo` = **`015`**

---

## 1. Executive Verdict

**Verdict: CONDITIONALLY READY**

The backend has resolved all **CRITICAL** and **HIGH** concurrency, session-revocation, tag-uniqueness, Finder-race, and media-authorization blockers across Phases 6C-0A through 6C-0F. Zero critical race conditions or active-account authorization bypasses remain on HTTP paths, and `furever_test` is cleanly at schema revision `017`.

The backend is ready to proceed to **Phase 6C-1 (Account Deletion Request & Reauthentication-Based Cancellation)** provided the **2 MEDIUM** findings below (specifically the `users FOR SHARE -> FOR UPDATE` lock-upgrade deadlock risk in endpoints using `Depends(get_current_user)` + `.with_for_update()`) are accounted for or remediated before/during Phase 6C-1.

---

## 2. Database Revisions & Schema State (Read-Only Verification)

- **`furever_test`:** `017` (`SELECT version_num FROM alembic_version;`)
  - `users` includes nullable `TIMESTAMPTZ` columns `deletion_requested_at`, `scheduled_purge_at`, `deleted_at`.
  - `account_deletion_audits` present with `ON DELETE RESTRICT` FK to `users(id)`, `ck_account_deletion_audits_lifecycle_timestamps`, `ck_account_deletion_audits_schedule_after_request`, `ck_account_deletion_audits_status`, `ix_account_deletion_audits_pending_purge`, and `uq_account_deletion_audits_one_pending_per_user`.
  - `tag_assignments` has partial unique index `uq_tag_assignments_one_active_per_tag` (`UNIQUE, btree (tag_id) WHERE unassigned_at IS NULL`).
  - `tag_claims` has partial unique index `uq_tag_claims_one_current_per_tag` (`UNIQUE, btree (tag_id) WHERE claim_status::text = 'current'::text`).
- **`furever_demo`:** `015` (untouched).

---

## 3. Files and Modules Inspected

- **Auth & Sessions:** `backend/app/modules/auth/security.py`, `backend/app/modules/auth/services.py`, `backend/app/modules/auth/router.py`, `backend/app/modules/auth/oauth.py`, `backend/app/modules/auth/models.py`, `backend/app/infrastructure/logout.py`, `backend/app/infrastructure/token_rotation.py`
- **Pets, Tags & Finder:** `backend/app/modules/pets/services.py`, `backend/app/modules/tags/models.py`, `backend/app/modules/tags/services.py`, `backend/app/modules/finder/services.py`
- **Notifications, Commerce & Media:** `backend/app/modules/notifications/models.py`, `backend/app/modules/notifications/services.py`, `backend/app/modules/commerce/services.py`, `backend/app/main.py`, `backend/app/modules/storage/provider.py`
- **Migrations & Tests:** `backend/migrations/versions/017_enforce_active_tag_uniqueness.py`, `tests/integration/test_phase_6c0a_auth_session_hardening.py`, `tests/integration/test_phase_6c0b_active_account_media.py`, `tests/integration/test_phase_6c0c_finder_concurrency.py`, `tests/integration/test_phase_6c0e_tag_assignment_concurrency.py`, `tests/integration/test_phase_6c0f_password_session_revocation.py`, `tests/unit/test_account_settings.py`, `tests/unit/test_password_reset.py`

---

## 4. Actual Global Lock-Acquisition Matrix

Target canonical order: **`users -> account_deletion_audits -> pets -> tags -> tag_claims -> tag_assignments -> notification_outbox -> refresh_sessions`**

| Flow / Entry Point | Actual Lock Sequence Held Through Commit | Matches Global Order? | Notes |
|---|---|---|---|
| `get_current_user()` / `get_optional_user()` (`security.py`) | `users FOR SHARE` | Yes | Shared request `AsyncSession` retains lock through route `commit()` |
| `create_session_for_user()` (`auth/services.py`) | `users FOR SHARE` -> `refresh_sessions` INSERT | Yes | Used by password login & OAuth callbacks |
| `rotate_refresh_token()` (`token_rotation.py`) | Unlocked peek -> `users FOR SHARE` -> `refresh_sessions FOR UPDATE` | Yes | Revalidates ownership/hash/state after lock |
| `logout_user()` (`auth/services.py`, `logout.py`) | (`get_current_user` `users FOR SHARE`) -> `refresh_sessions` UPDATE | Yes | Fails closed (`503`) on Redis error |
| `logout_all_sessions()` (`auth/router.py`, `logout.py`) | `users FOR SHARE` -> `refresh_sessions` UPDATE | Yes | Covers active + 960s consumed SIDs |
| `change_password()` (`auth/router.py`) | `users FOR SHARE` (`get_current_user`) -> **`users FOR UPDATE`** -> `refresh_sessions` UPDATE | **Upgrade Risk (MEDIUM-1)** | Same-user concurrent `FOR SHARE -> FOR UPDATE` can deadlock (`40P01`) |
| `update_account_settings()` / `unlink_oauth_provider()` (`auth/router.py`) | `users FOR SHARE` (`get_current_user`) -> **`users FOR UPDATE`** | **Upgrade Risk (MEDIUM-1)** | Same `FOR SHARE -> FOR UPDATE` upgrade pattern |
| `reset_password_with_token()` (`auth/services.py`) | `password_reset_challenges FOR UPDATE` -> `users FOR UPDATE` -> `refresh_sessions` UPDATE | Yes | `password_reset_challenges` is outside main chain; `users -> refresh_sessions` preserved |
| `create_pet()` (`pets/services.py`) | `users FOR SHARE` (`require_active_owner`) -> `pets` INSERT | Yes | Safe for direct service calls |
| `update_pet()` / `update_lost_mode()` (`pets/services.py`) | `users FOR SHARE` -> `pets FOR UPDATE` | Yes | Safe for direct service calls |
| `delete_pet()` (`pets/services.py`) | `users FOR SHARE` -> `pets FOR UPDATE` -> `tag_assignments FOR UPDATE` | Yes | Safe for direct service calls |
| `set_pet_visibility()` (`pets/services.py`) | None at service layer (`get_current_user` holds `users FOR SHARE` over HTTP) | **Gap on Direct Call (MEDIUM-2)** | Direct call lacks `require_active_owner()` & `pets FOR UPDATE` |
| `claim_tag()` (`tags/services.py`) | `users FOR SHARE` -> `tags FOR UPDATE` -> `tag_claims FOR UPDATE` | Yes | Partial unique index backs up lock |
| `assign_tag_to_pet()` (`tags/services.py`) | `users FOR SHARE` -> `pets FOR SHARE` -> `tags FOR UPDATE` -> `tag_claims FOR SHARE` -> `tag_assignments FOR UPDATE` | Yes | `flush()` closes prior assignment before new active insert |
| `unassign_tag_from_pet()` (`tags/services.py`) | `users FOR SHARE` -> `tags FOR UPDATE` -> `tag_claims FOR SHARE` -> `tag_assignments FOR UPDATE` | Yes | Safe for direct service calls |
| `resolve_finder_profile(record_scan=True)` (`finder/services.py`) | Unlocked prelim -> `users FOR SHARE` -> `pets FOR SHARE` -> `tags FOR SHARE` -> `tag_assignments FOR SHARE` -> outbox INSERT | Yes | Retains all locks through commit |
| `record_finder_scan()` (`finder/services.py`) | External geocoding unlocked -> `users FOR SHARE` -> `pets FOR SHARE` -> `tags FOR SHARE` -> `tag_assignments FOR SHARE` -> outbox INSERT | Yes | No DB locks held during Google Maps HTTP call |
| `process_outbox_queue()` (`notifications/services.py`) | Tx 1: `notification_outbox FOR UPDATE SKIP LOCKED` -> commit. Tx 2 (per task): `users FOR SHARE` -> external provider -> commit | Yes | Intentional per-task `FOR SHARE` across provider call |
| `add_cart_item()` / `clear_cart()` (`commerce/services.py`) | `users FOR SHARE` (`get_current_user`) -> cart/items (`commit=False` savepoint) | Yes | Lock retained through outer commit |
| `create_order_from_cart()` (`commerce/services.py`) | `users FOR SHARE` (`get_current_user`) -> `carts FOR UPDATE` -> `product_variants FOR UPDATE` (sorted UUID) | Yes | Deterministic variant order |

---

## 5. Confirmed Security & Concurrency Protections

- **Fail-closed Redis revocation:** `is_session_revoked()`, `revoke_access_token_sid()`, `revoke_session_by_sid()`, and `revoke_all_user_sessions()` consistently use `960s` (`ACCESS_TOKEN_REVOCATION_TTL_SECONDS`) and raise `SessionRevocationError` (`HTTP 503`) on Redis failures. Neither `change_password()` nor `reset_password_with_token()` silently ignores Redis errors anymore.
- **Non-resurrection of revoked SIDs:** `revoked:token:{sid}` keys are never deleted on DB rollback or reactivation; fresh logins always mint new `sid` UUIDs.
- **Active-user DB enforcement:** Both `get_current_user()` and `get_optional_user()` query `User.status` under `users FOR SHARE` and reject non-active accounts (`403`).
- **Finder & Tag integrity:** Migration `017` partial unique indexes prevent duplicate active assignments and duplicate current claims at the database level; Finder holds `users/pets/tags/tag_assignments FOR SHARE` through commit and runs external geocoding completely unlocked.
- **Media authorization:** `serve_uploaded_file()` (`app/main.py`) validates `relative_to()`, joins `User.status == "active"` and `Pet.deleted_at.is_(None)`, and fails closed (`503`) if `get_optional_user()` encounters a Redis outage.

---

## 6. Remaining Findings (Severity Classification)

- **CRITICAL:** None.
- **HIGH:** None.
- **MEDIUM-1 — `users FOR SHARE -> FOR UPDATE` Lock Upgrade in Auth Router (`app/modules/auth/router.py:395-400, 1375-1380, 1506`):**
  `change_password()`, `update_account_settings()`, and `unlink_oauth_provider()` depend on `get_current_user()` (acquiring `users FOR SHARE`) and then execute `select(User)...with_for_update()` on the same `AsyncSession`. Future deletion-request endpoints must **not** follow this pattern if two concurrent requests for the same user can enter both queries.
- **MEDIUM-2 — `set_pet_visibility()` Lacks Direct Service-Layer `require_active_owner()` (`app/modules/pets/services.py:253-278`):**
  Unlike the 7 hardened pet/tag mutations, `set_pet_visibility()` does not call `require_active_owner()` or lock the `Pet` row (`for_update=True`), relying solely on HTTP `get_current_user()`.
- **LOW-1 — `handle_consumed_token_reuse()` (`app/infrastructure/token_rotation.py:180-208`) Does Not Blocklist Reused `sid` in Redis:**
  Token-family reuse revokes all active `refresh_sessions` in PostgreSQL, stopping future refreshes, but does not write `revoked:token:{sid}` to Redis for already-issued access tokens (up to 15 min window).
- **LOW-2 — Notification Dispatch Holds `users FOR SHARE` Across External HTTP Calls (`app/modules/notifications/services.py:395-470`):**
  Intentional Phase 6A.1 design to serialize a single task's dispatch against concurrent deactivation; slow provider timeouts temporarily delay deactivation for that specific owner.

---

## 7. Concrete Race-Condition Interleavings

### Interleaving 1 (MEDIUM-1): Concurrent `FOR SHARE -> FOR UPDATE` Upgrade on `users`
- **Involved operations:** `T1 = POST /api/v1/auth/password/change`, `T2 = PATCH /api/v1/auth/account/settings` (or two concurrent `change_password` calls) for the same `user_id`.
- **Interleaving:**
  1. `T1` runs `get_current_user()` -> acquires `users(id=U) FOR SHARE`.
  2. `T2` runs `get_current_user()` -> acquires `users(id=U) FOR SHARE` (compatible).
  3. `T1` executes `SELECT ... FROM users WHERE id = U FOR UPDATE` -> blocks waiting for `T2`'s `FOR SHARE` to release.
  4. `T2` executes `SELECT ... FROM users WHERE id = U FOR UPDATE` -> blocks waiting for `T1`'s `FOR SHARE` to release.
  5. PostgreSQL detects cycle and aborts one transaction with `deadlock detected (40P01)`.

### Interleaving 2 (MEDIUM-2): Direct Internal `set_pet_visibility()` vs Account Deactivation
- **Involved operations:** `T1 = set_pet_visibility(db, pet_id=P, owner_id=U, ...)` (direct call), `T2 = account_deactivation(U)`.
- **Interleaving:**
  1. `T1` calls `get_pet(db, pet_id=P, owner_id=U)` without `users FOR SHARE` or `User.status` check.
  2. `T2` locks `users(id=U) FOR UPDATE`, sets `status = 'pending_deletion'`, and commits.
  3. `T1` mutates `PetFieldVisibility` and commits for a `pending_deletion` owner.

---

## 8. Test-Evidence Matrix (Phases 6C-0A through 6C-0F)

| Suite | Classification | Verified Scenarios | Gaps Not Directly Tested |
|---|---|---|---|
| `test_phase_6c0a_auth_session_hardening.py` | Real PostgreSQL + Real Redis | Refresh lock order (`users FOR SHARE -> refresh_sessions FOR UPDATE`), session creation vs deactivation, non-resurrection of revoked SIDs, fail-closed `503` on Redis outage | `handle_consumed_token_reuse()` Redis SID blocklisting (not implemented) |
| `test_phase_6c0b_active_account_media.py` | Real PostgreSQL + Real Redis | Mandatory/optional auth `FOR SHARE` lock retention, Redis fail-closed `503`, `/uploads/...` traversal & deleted-pet/inactive-owner `404`, data-export blocking | Live S3/MinIO server integration test for `S3StorageProvider.delete_file()` |
| `test_phase_6c0c_finder_concurrency.py` | Real PostgreSQL | Finder active/inactive/deleted resolution, unlocked geocoding window races (`owner_deactivated`, `pet_deleted`, `tag_reassigned`), `users FOR SHARE` vs deactivation, rollback atomicity, privacy | — |
| `test_phase_6c0e_tag_assignment_concurrency.py` | Real PostgreSQL | `require_active_owner()` across all 7 services, partial unique indexes (`017`), concurrent `assign_tag_to_pet`/`claim_tag`, Finder `TagAssignment FOR SHARE` retention, `delete_pet` vs `assign_tag_to_pet`, deactivation blocking, rollback atomicity | Direct `set_pet_visibility()` call with inactive owner |
| `test_phase_6c0f_password_session_revocation.py` | Real PostgreSQL + Real Redis | `change_password` & `reset_password_with_token` revoking active + recent consumed SIDs with `960s` TTL, Redis outage `503` + DB rollback, DB commit failure keeping Redis SID blocked | Concurrent `FOR SHARE -> FOR UPDATE` deadlock in `change_password` + `update_account_settings` |
| `test_account_settings.py`, `test_password_reset.py` | Unit / Mock Redis | Password validation, OAuth-only rejection, 960s TTL mock assertion | Real DB/Redis covered in `6c0f` |

---

## 9. Technical Prerequisites for Request & Cancellation Implementation

- **Already Implemented:**
  - `users` lifecycle columns (`deletion_requested_at`, `scheduled_purge_at`, `deleted_at`).
  - `account_deletion_audits` table with `ON DELETE RESTRICT` FK, partial unique pending constraint, and timestamp check constraints.
  - Immediate fail-closed session revocation (`revoke_all_user_sessions()`).
  - Outbox cancellation compatibility (`cancelled` state + worker `users FOR SHARE` guard) and PII redaction pattern tested in Phase 6A.1/6C-0C.
  - Blocking authenticated requests (`get_current_user`, `get_optional_user`, `create_session_for_user`) and Finder/media access for non-`active` owners.
  - Idempotent `StorageProvider.delete_file()`.
- **Still Missing (to implement in Phase 6C-1 / 6C-2):**
  1. **Deletion Request Endpoint:** Acquire `users FOR UPDATE` (avoiding `FOR SHARE -> FOR UPDATE` deadlock), transition `active -> pending_deletion`, set timestamps, insert `AccountDeletionAudit(status='pending')`, cancel/redact `NotificationOutbox` rows, call `revoke_all_user_sessions(..., fail_closed=True)`, and commit atomically.
  2. **Dedicated Reauthentication + Cancellation Endpoint:** Must NOT use `get_current_user()` (sessions are revoked and status is `pending_deletion`); must verify credentials (password or fresh OAuth) directly, acquire `users FOR UPDATE`, verify `status == 'pending_deletion'` and within `scheduled_purge_at`, update `AccountDeletionAudit` to `cancelled`, restore `status = 'active'` and clear deletion timestamps, leave `revoked:token:{sid}` untouched, and mint a fresh session via `create_session_for_user()` (new `sid`).
  3. **Purge / Finalizer Worker (Phase 6C-2):** Anonymize user row (`status = 'deleted'`, `deleted_at = NOW()`, keeping row for `ON DELETE RESTRICT`), soft-delete pets, perform durable two-phase media deletion with retry state, and mark `AccountDeletionAudit` as `finalized`.

---

## 10. Product & Legal Decisions Still Awaiting Client Approval

- Grace period duration between `deletion_requested_at` and `scheduled_purge_at`.
- Policy for claimed/assigned physical tags upon deletion request vs finalization (unassign vs transfer vs permanent deactivation).
- Policy for open/pending/paid commerce orders during `pending_deletion` and finalization.
- Legal retention period for pseudonymous `account_deletion_audits` and financial/order records.

---

## 11. Recommended Next Implementation Phase

Proceed with **Phase 6C-1: Account Deletion Request & Reauthentication-Based Cancellation**:
- Address **MEDIUM-1** (prevent `FOR SHARE -> FOR UPDATE` lock upgrades in `change_password()`, `update_account_settings()`, `unlink_oauth_provider()`, and the new deletion-request route — e.g., via a `require_current_user_for_update` dependency or avoiding prior `FOR SHARE` on mutating `users` routes) and **MEDIUM-2** (`require_active_owner()` + `for_update=True` in `set_pet_visibility()`).
- Implement `POST /api/v1/auth/account/deletion-request` and `POST /api/v1/auth/account/deletion-cancel` (with dedicated reauthentication) once client product/legal parameters (grace period, tag policy, open-order policy) are confirmed.
