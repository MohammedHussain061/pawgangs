# Furever — Phase 6C-0D: Consolidated Account-Lifecycle Security & Concurrency Audit

**Date:** 2026-11-27  
**Mode:** Strictly read-only adversarial audit of source code, SQL/locking behaviour, PostgreSQL DDL, and tests across Phases 6A, 6A.1, 6B, 6C-0A, 6C-0B, and 6C-0C.  
**Resulting Files Modified:** Only this report (`docs/PHASE_6C_0D_CONSOLIDATED_SECURITY_AUDIT.md`). No code, tests, migrations, configuration, databases, or `docs/TODO.md` were altered.

---

## 1. Verdict: CONDITIONALLY READY

**Summary Verdict:** **`CONDITIONALLY READY`** for Phase 6C account deletion request and cancellation implementation.

- **What IS ready:** The core owner-serialization boundary (`users FOR UPDATE` vs `users FOR SHARE` across auth, session creation, refresh rotation, notification outbox dispatch, active-account request enforcement, uploaded-media serving, and Finder serial resolution) is verified against real PostgreSQL (`furever_test`) and closes the critical owner-deactivation race conditions.
- **Conditions / Gaps identified by adversarial inspection:**
  1. **Legal/Product Sign-off Blocker:** Grace period, open-order handling, tag fate, Indian tax/DPDP retention/scrubbing rules, and external deletion ledger approval remain unresolved client decisions required before Phase 6C lifecycle endpoints/finalization can be coded.
  2. **Runtime Migration Blocker for `furever_demo`:** `furever_demo` is still at revision `015` while `User` maps `016` columns; code built at HEAD will fail against `furever_demo` until upgraded.
  3. **Concurrency / Schema Hardening Condition (HIGH — Gap A & B):** Active `TagAssignment` rows are **not** locked with `FOR SHARE` in Finder (`resolve_finder_profile`, `record_finder_scan`), `tags/services.py` mutates `Tag`/`TagAssignment`/`TagClaim` with **no** row locks (`FOR UPDATE`), and PostgreSQL lacks partial unique indexes on `tag_assignments(tag_id) WHERE unassigned_at IS NULL` and `tag_claims(tag_id) WHERE claim_status = 'current'`. Additionally, direct internal service calls (`delete_pet`, `claim_tag`, `assign_tag_to_pet`, `unassign_tag_from_pet`) rely on FastAPI's `get_current_user()` rather than acquiring `users FOR SHARE` themselves.

---

## 2. Exact Files & Database Objects Inspected

### Backend Python Source Inspected
- **Auth & Sessions:** `app/modules/auth/models.py`, `app/modules/auth/security.py`, `app/modules/auth/services.py`, `app/modules/auth/router.py`, `app/modules/auth/oauth.py`, `app/modules/auth/phone_service.py`, `app/infrastructure/token_rotation.py`, `app/infrastructure/logout.py`
- **Account & Export:** `app/modules/account/router.py`, `app/modules/account/services.py`
- **Pets & Tags:** `app/modules/pets/models.py`, `app/modules/pets/services.py`, `app/modules/pets/router.py`, `app/modules/tags/models.py`, `app/modules/tags/services.py`, `app/modules/tags/router.py`
- **Finder & Notifications & Media:** `app/modules/finder/models.py`, `app/modules/finder/schemas.py`, `app/modules/finder/router.py`, `app/modules/finder/services.py`, `app/modules/notifications/models.py`, `app/modules/notifications/schemas.py`, `app/modules/notifications/services.py`, `app/modules/notifications/webhook_router.py`, `app/modules/storage/provider.py`, `app/main.py` (`serve_uploaded_file`, `run_outbox_worker`, `/ready`), `app/api/v1/router.py`, `app/modules/commerce/services.py`, `app/modules/commerce/router.py`
- **Migrations:** `migrations/env.py`, `migrations/versions/004_challenge_otp_and_constraints.py`, `009_scan_location_generalization_and_notifications.py`, `015_add_pet_deleted_at.py`, `016_account_deletion_schema.py`

### PostgreSQL Objects Inspected (`furever_test` & `furever_demo`)
- `alembic_version` on both `furever_test` (`016`) and `furever_demo` (`015`)
- Tables, indexes, check constraints, FKs, and triggers on `furever_test`: `users`, `account_deletion_audits`, `pets`, `tags`, `tag_claims`, `tag_assignments`, `notification_outbox`, `refresh_sessions`, `consent_records` (`trg_consent_records_immutable`)

---

## 3. Lock-Order Verification Matrix

Target global ordering: **`users` -> `pets` -> `tags` -> `tag_assignments` -> `notification_outbox` -> `refresh_sessions`**

| Entry Point | First Row Lock | Subsequent Row Locks | Commit / Rollback | Retained Through Mutation? | External Call While Locked? |
|---|---|---|---|---|---|
| **Authenticated API Routes** (`get_current_user` -> `_authenticate_access_token`) | `users FOR SHARE` | Depends on route (e.g. `pets FOR UPDATE`, `carts`/`variants FOR UPDATE`, `users FOR UPDATE` in `change_password`) | Route handler's `await db.commit()` (or rollback on read/error) | **Yes** for single-commit routes & `add_cart_item`/`clear_cart` (savepoints). Released early only in error branches (`claim_tag` failed PIN, `phone_service`) | Only in `POST /orders/{id}/payments` (`provider.initiate_payment` bounded by HTTP timeout) |
| **`create_session_for_user`** (Password login & OAuth logins) | `users FOR SHARE` | `refresh_sessions` `INSERT` | `await db.commit()` at end of `create_session_for_user` | **Yes** | **No** (Argon2 & OAuth HTTP run before `create_session_for_user`) |
| **`rotate_refresh_token`** | `users FOR SHARE` (after unlocked `refresh_sessions` peek) | `refresh_sessions FOR UPDATE` (`WHERE id & token_hash & user_id`) | `await db.commit()` (or `rollback()` on missing/expired) | **Yes** | **No** |
| **`revoke_all_user_sessions`** (`logout-all` & future deletion) | `users FOR SHARE` (or caller's `FOR UPDATE`) | `refresh_sessions` `UPDATE ... RETURNING sid` | Caller `await db.commit()` after Redis `SET` succeeds | **Yes** | Redis `SET` occurs before DB commit (documented non-atomic pair; rolls back DB on Redis error) |
| **`process_outbox_queue`** (Phase 6A.1 worker) | **Tx 1:** `notification_outbox FOR UPDATE SKIP LOCKED` -> **commits `'processing'`** | **Tx 2 (per task):** `users FOR SHARE` -> single `notification_outbox` update | Per-task `await db.commit()` (or `rollback()` on DB error) | **Yes** (per task) | Provider HTTP (`SendGrid`/`Twilio`, `10s` timeout) runs while `users FOR SHARE` is held; no AB-BA deadlock because outbox claim committed first |
| **`resolve_finder_profile`** (`POST /finder/{serial}/resolve`, `GET immediate_scan=true`) | `users FOR SHARE` (after unlocked prelim reads) | `pets FOR SHARE` -> `tags FOR SHARE` -> **NO lock on `tag_assignments`** -> `INSERT` scan/notif/outbox | `await db.commit()` when `record_scan=True` (else `rollback()`) | **Yes** for `users`/`pets`/`tags`; **NO for `tag_assignments`** | **No** |
| **`record_finder_scan`** (`POST /finder/{serial}/scan`) | `users FOR SHARE` (after `await db.rollback()` & geocoding) | `pets FOR UPDATE`/`FOR SHARE` (`FOR SHARE`) -> `tags FOR SHARE` -> **NO lock on `tag_assignments`** -> scan/notif/outbox write | `await db.commit()` (or `rollback()` on exception) | **Yes** for `users`/`pets`/`tags`; **NO for `tag_assignments`** | **No** (`reverse_geocode_coarse_area` executes strictly before `users FOR SHARE`) |
| **`delete_pet`** (direct call vs API) | API: `users FOR SHARE` via `get_current_user`; Direct: **`NONE` on `users`** | `pets FOR UPDATE`; unlocked check on `tag_assignments` | `await db.commit()` | API: `users` + `pets`; **Direct: misses `users FOR SHARE` & `tag_assignments` lock** | **No** |
| **`assign_tag_to_pet` / `unassign_tag_from_pet` / `claim_tag`** | API: `users FOR SHARE` via `get_current_user`; Direct: **`NONE` on `users`** | **None (`SELECT`s on `Tag`, `TagClaim`, `Pet`, `TagAssignment` have NO `with_for_update`)** | `await db.commit()` | **No** row locks on `tags`, `pets`, `tag_assignments` | **No** |

---

## 4. Specific Adversarial Findings (Gaps A–E & Auth/Media/DB)

### Gap A — Finder `TagAssignment` Row Locking & Missing DB Uniqueness Constraints (`HIGH`)
Inspection of `app/modules/finder/services.py`, `app/modules/tags/services.py`, and PostgreSQL DDL confirms:
1. Neither `resolve_finder_profile()` (`recheck_assign_stmt`) nor `record_finder_scan()` (`recheck_assign_stmt`) acquires `FOR SHARE` on `tag_assignments`.
2. Neither `assign_tag_to_pet()` nor `unassign_tag_from_pet()` acquires `FOR UPDATE` on `Tag`, `Pet`, or `TagAssignment`, and `get_current_user()` only acquires `users FOR SHARE` (`FOR SHARE` does **not** serialize Finder against an owner's tag reassignment!).
3. `\d tag_assignments` confirms **no** partial unique index preventing concurrent creation of multiple active assignments (`unassigned_at IS NULL`) for a single `tag_id` (only a non-unique `ix_tag_assignments_active` btree exists). Similarly, `\d tag_claims` has **no** partial unique index enforcing at most one `claim_status = 'current'` row per `tag_id`.
4. **Exploitable race:** Two concurrent `assign_tag_to_pet` calls for the same tag can insert duplicate active `TagAssignment` rows; and `unassign_tag_from_pet` can commit after Finder's `recheck_assign_stmt` read and before Finder's `ScanEvent` commit, attaching a scan to a pet that was just unassigned.
5. **Reassignment vs `record_finder_scan` (`scan_id` update):** Because `record_finder_scan` scopes both `request.scan_id` and the 2-minute fallback by `ScanEvent.tag_id == tag.id AND ScanEvent.pet_id == pet.id` against post-lock `pet.id`, an already-committed reassignment from Pet A to Pet B prevents attaching Pet A's scan to Pet B. Only the tiny window between unlocked `recheck_assign_stmt` and `commit()` remains unprotected without locking `tag_assignments`.
6. **Note on `assign_tag_to_pet` order:** `assign_tag_to_pet()` currently queries `Tag` (`verify_tag_ownership`) before `Pet` (`get_pet`). Adding `FOR UPDATE` locks later must follow `users -> pets -> tags -> tag_assignments` to prevent `pets <-> tags` deadlocks against `delete_pet` (`pets FOR UPDATE`) and Finder (`pets FOR SHARE` -> `tags FOR SHARE`).

### Gap B — Direct Service-Call Locking Reliance on HTTP Dependency (`HIGH`)
- `delete_pet()`, `create_pet()`, `update_pet()`, `update_lost_mode()`, `assign_tag_to_pet()`, `unassign_tag_from_pet()`, and `claim_tag()` do **not** validate `User.status == "active"` or acquire `users FOR SHARE` inside the service function itself. (`claim_tag()` queries `User` without `FOR SHARE` and without checking `status == "active"`.)
- While every HTTP endpoint mounts `get_current_user()`, any future background job, CLI utility, or internal cross-service call invoking those functions directly bypasses both the `User.status == "active"` check and `users FOR SHARE` serialization.

### Gap C — Pet & Tag Mutation vs Account Deactivation Compatibility
- Account deactivation/finalization (Phase 6C) acquires **`users FOR UPDATE` FIRST**. Because Finder, API pet deletion, API tag mutations, `create_session_for_user`, `rotate_refresh_token`, and `process_outbox_queue` all acquire `users FOR SHARE` **first** (and never lock `users` after child rows), **account deactivation cannot deadlock with any of those flows** once `change_password`/`assign_tag` follow the same order.

### Gap D — Authentication & Redis Revocation Findings
- **`get_current_user()` & `get_optional_user()` (`app/modules/auth/security.py`):** Verified that both share the exact same FastAPI request-scoped `AsyncSession` (`use_cache=True`), call fail-closed `is_session_revoked()`, and run `SELECT status FROM users WHERE id = :uid FOR SHARE`. Missing credentials to `get_optional_user()` return `None` with zero Redis/DB hits; any supplied revoked/inactive/missing-user/Redis-failed credential raises `401`/`403`/`503` (never downgrades to anonymous).
- **Pre-existing non-fail-closed Redis writes (`MEDIUM`):** `change_password()` (`auth/router.py:1557`) and `reset_password_with_token()` (`auth/services.py:482`) still write `revoked:token:{sid}` directly with `ex=900` (missing the `60s` clock-skew margin) and swallow `(redis.RedisError, OSError)` with `logger.debug` instead of calling `revoke_access_token_sid(..., fail_closed=True)`. Additionally, pre-existing OAuth state-peek error handlers in `auth/router.py` lines 908/1035/1132 still have Ruff `S110`/`BLE001` lints.

### Gap E — Refresh-Session & Notification Worker Verification
- **`rotate_refresh_token()` (`app/infrastructure/token_rotation.py`):** Verified exact sequence: unlocked `refresh_sessions` peek -> `users FOR SHARE` -> inactive-user revocation & commit -> `refresh_sessions FOR UPDATE` -> ownership/hash/state/expiry revalidation -> consume & insert inheriting `token_family_id` and `sid`.
- **`process_outbox_queue()` (`app/modules/notifications/services.py`):** Verified exact Phase 6A.1 sequence: Tx 1 claims `'pending'` & lease-expired (`120s`) `'processing'` via `FOR UPDATE SKIP LOCKED` and commits `'processing'`; Tx 2 per task locks `users FOR SHARE` first, rechecks `status == "active"`, cancels/redacts (`status = "cancelled"`, `recipient = "[redacted]"`, `payload = {}`) if inactive/missing, or dispatches bounded by `10s` provider HTTP timeouts and commits per task.

### Media, Storage & Privacy Verification
- **`serve_uploaded_file()` (`app/main.py`):** Uses `Path.resolve()` + `relative_to(safe_base)` (blocks symlink escapes outside `uploads_dir`), filters `Pet.deleted_at.is_(None)` AND `User.status == "active"`, rejects missing/deleted/inactive-owner pets with `404` before any auth fallthrough, and uses hardened `get_optional_user()` for private/user assets.
- **Storage cleanup readiness:** `S3StorageProvider.delete_file()` fails explicitly with `StorageDeletionError` when unconfigured and treats 404/`NoSuchKey` idempotently (`False`). External URLs (e.g. seeded Unsplash URLs) are rejected by `resolve_storage_key_from_url()` and never treated as local keys. However, no durable storage-cleanup tracking table or worker exists yet (`pets.photo_url` retention while `deleted_at IS NOT NULL` or a `017` `storage_cleanup_outbox` table is still needed in Phase 6C).
- **Finder privacy:** Verified generalized `>= 5 km` coordinates, HMAC IP/UA hashes, `PetFieldVisibility` allow-list projection, no stale location reuse, and atomic rollback on notification failure.

### Database & Migration Audit
- **`furever_test`:** revision **`016`** (all `AccountDeletionAudit` check constraints, `ON DELETE RESTRICT` FK, partial index `ix_account_deletion_audits_pending_purge`, and unique partial index `uq_account_deletion_audits_one_pending_per_user` confirmed via `\d`).
- **`furever_demo`:** revision **`015`** (untouched).
- **Consent immutability:** Verified trigger `trg_consent_records_immutable` (`BEFORE DELETE OR UPDATE ON consent_records`) and `ON DELETE RESTRICT` FK on `consent_records`, `orders`, `tag_claims`, `tag_assignments`, `refresh_sessions`, `email_verification_challenges`, and `account_deletion_audits` — hard-deleting `users` rows is impossible; Phase 6C finalization must anonymize in place.

---

## 5. Verification Evidence Ledger

| Security / Concurrency Guarantee | Verification Level | Source / Evidence |
|---|---|---|
| Outbox worker `users FOR SHARE` vs deactivation serialization & multi-worker uniqueness | **Real PostgreSQL concurrency test** | `test_phase_6a1_notification_concurrency.py` (10/10 passed, `task-14137`) |
| Migration `016` constraints, indexes, `ON DELETE RESTRICT`, & `015<->016` reversibility | **Real PostgreSQL integration + disposable DB test** | `test_phase_6b_schema_migration.py` (`task-14195`) & `furever_mig_check` (`task-14176`) |
| `rotate_refresh_token` `users FOR SHARE` -> `refresh_sessions FOR UPDATE` lock order & session-creation serialization | **Real PostgreSQL concurrency + Redis test** | `test_phase_6c0a_auth_session_hardening.py` (6/6 passed, `task-14332`) |
| Old `revoked:token:{sid}` non-resurrection after cancel/reactivate + distinct new `sid` | **Real PostgreSQL + Redis test** | `test_phase_6c0a_auth_session_hardening.py` |
| Shared `AsyncSession` & `users FOR SHARE` retained through mutation `commit()`; `get_optional_user` fail-closed `503`; `/uploads/` & `/account/data-export` | **Real PostgreSQL + Redis test** | `test_phase_6c0b_active_account_media.py` (5/5 passed, `task-14395`) |
| Finder `users FOR SHARE` through commit, geocoding unlocked before locks, rollback atomicity, privacy | **Real PostgreSQL concurrency test** | `test_phase_6c0c_finder_concurrency.py` (10/10 cases passed, `task-14434`) |
| Redis fail-closed on logout / refresh / token checks & unit mock contracts | **Unit / mock test** | `test_redis_revocation_fail_closed.py`, `test_wave1_hardening.py`, `test_upload_authorization.py`, `test_csrf_and_worker_concurrency.py` (`task-14395`), `test_finder_tag_validation.py`, `test_immediate_scan_and_notifications.py` (`task-14434`) |
| Multi-commit analysis, consent immutability trigger interaction, `change_password` / `reset_password` Redis `ex=900` swallow, missing `TagAssignment` lock / partial unique indexes | **Source & DDL inspection only** | Direct read of service modules and PostgreSQL `\d` output |
| Account deletion request / cancellation / finalization endpoints | **Not verified (not yet implemented)** | Deferred to Phase 6C |

*Note: Existing focused suites were already executed unchanged after the final edits of Phases 6A–6C-0C (e.g., 85 passed in `task-14434`, 74 passed in `task-14395`, 98 passed in `task-14332`, 100 passed in `task-14195`); the full project test suite across all unrelated modules was not re-run in a single invocation.*

---

## 6. Risk Register & Recommended Minimal Follow-Up

### BLOCKER (Must Resolve Before Phase 6C Lifecycle Implementation)
1. **Unresolved Client & Legal Decisions:** Explicit sign-off required on grace period (`14` vs `30` days), open-order blocking, tag `disabled` vs `released` fate, Indian tax/DPDP retention/scrubbing for `orders.shipping_address_snapshot` & `consent_records`, and external deletion-ledger approval.
2. **`furever_demo` Revision Skew (`015` vs `016`):** Upgrade `furever_demo` to `016` before deploying Phase 6B/6C code against it.

### HIGH (Recommended Small Pre-6C Fix or First Task of Phase 6C)
1. **Finder `TagAssignment` Locking + Tag Service Row Locking + Partial Unique Indexes (Gap A):** Add `with_for_update(read=True)` on `TagAssignment` in Finder, add ordered `users -> pets -> tags -> tag_assignments` locking in `assign_tag_to_pet`/`unassign_tag_from_pet`/`claim_tag`, and consider partial unique indexes (`uq_tag_assignments_one_active_per_tag`, `uq_tag_claims_one_current_per_tag`) in migration `017` if DB-level enforcement is desired.
2. **Direct Service-Call Guards (Gap B):** Document strictly that `pets`/`tags` write services require an active locked owner session, or add defensive `users FOR SHARE` + `status == "active"` validation directly inside `delete_pet`, `claim_tag`, `assign_tag_to_pet`, `unassign_tag_from_pet`.

### MEDIUM
1. **Password Change & Reset Redis Revocation Consistency:** Switch `change_password()` (`auth/router.py:1557`) and `reset_password_with_token()` (`auth/services.py:482`) to `revoke_access_token_sid(..., fail_closed=True)` (`960s` TTL).
2. **Durable Media Cleanup Strategy:** Decide before finalization (Phase 6C) between `pets.deleted_at IS NOT NULL` + retained `photo_url` sweep vs a dedicated `storage_cleanup_outbox` table (`017`).

### INFORMATIONAL
1. Six pre-existing Ruff `S110`/`BLE001` lints remain in untouched OAuth state-peek exception handlers in `app/modules/auth/router.py` (lines `908`, `1035`, `1132`).
2. `notification_outbox` dispatch holds `users FOR SHARE` during external provider calls (bounded by `10s` HTTP timeouts) and achieves at-least-once delivery if DB commit fails after provider acceptance.
