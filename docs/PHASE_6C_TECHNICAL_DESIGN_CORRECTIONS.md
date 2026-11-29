# Furever — Phase 6C Technical Design Correction Review

**Date:** 2026-11-27  
**Mode:** Strictly read-only security, concurrency, and recovery review  
**Scope:** Resolves outstanding technical defects before Phase 6C implementation begins (no code, migrations, configuration, or databases modified)

---

## 1. Verified Existing Implementation Behaviour

Direct inspection of `D:\Furrever\backend` confirmed the following exact mechanics:

| Component | Verified Behaviour | Gap / Finding for Phase 6C |
|---|---|---|
| **JWT Claims & Creation** (`app/modules/auth/security.py:138-158`) | Access tokens are HS256 JWTs (`JWT_ACCESS_TOKEN_EXPIRE_MINUTES = 15`) with claims `sub` (`user_id`), `sid` (session UUID), `exp`, `iat` (epoch), `kid`, `typ = "access"`. | No user-level `token_version` claim exists in JWT payloads. |
| **Access-Token Dependency** (`get_current_user`, `app/modules/auth/security.py:235-307`) | Validates JWT, checks Redis `revoked:token:{payload.sid}` (`401`) and `revoked:user:{payload.sub}` (`403`), failing closed (`503`) if Redis raises an exception. | **Does NOT query PostgreSQL `users.status`.** If Redis keys are missing, expired, or cleared, an unexpired 15-minute access token still passes `get_current_user()`. |
| **Optional Auth Dependency** (`get_optional_user`, `app/modules/auth/security.py:310-331`) | Decodes JWT without checking Redis `revoked:token:{sid}` or `revoked:user:{sub}`. | Does not enforce revocation on mixed public/private endpoints such as `GET /uploads/{file_path}`. |
| **Session & Logout Revocation** (`auth/router.py:623-638`, `1515-1530`, `auth/services.py:217-227`) | Logout-all, password change, and `USER_INACTIVE` refresh rejection set `RefreshSession.consumer_state = "revoked"` and write Redis `revoked:token:{session.sid} = "1"` (`ex=900`). Refresh rotation reuses the family's `sid` (`token_rotation.py:113,133`). | `auth/router.py` and `auth/services.py` currently swallow `redis.RedisError` (`logger.debug(...)`), and `rotate_refresh_token()` (`token_rotation.py:41-79`) locks `refresh_sessions FOR UPDATE` **before** `users FOR SHARE`. |
| **Upload Serving** (`serve_uploaded_file`, `app/main.py:253-345`) | Serves `/uploads/pets/{pet_id}/...` publicly if `pet.status == "lost"` or an active `TagAssignment` exists. | **Three gaps found:** (1) `select(Pet)` ignores `Pet.deleted_at IS NOT NULL`, (2) ignores `User.status != "active"`, (3) `if pet and pet.owner_id != auth_user.user_id:` falls through when `pet is None`. |
| **Finder Scan Fallback** (`record_finder_scan`, `app/modules/finder/services.py:260-475`) | Resolves tag/assignment, runs `reverse_geocode_coarse_area` (external HTTP call), updates `ScanEvent`/`Notification` or creates fallback `ScanEvent` + `NotificationOutbox`. | **Gap found:** Unlike `resolve_finder_profile()`, `record_finder_scan()` does not filter `Pet.deleted_at.is_(None)` or `owner.status == "active"`, and holds no `FOR SHARE` lock on `users`. |
| **Pet & Tag Operations** (`pets/services.py`, `tags/services.py`) | `claim_tag()`, `assign_tag_to_pet()`, `unassign_tag_from_pet()`, and pet CRUD depend only on `get_current_user()`. | None of them verify `User.status == "active"` in PostgreSQL or lock `users FOR SHARE`. |
| **Notification Outbox** (`notifications/services.py:326-490`) | Claims `pending` rows (and lease-expired `processing` rows, `120s` lease) via `FOR UPDATE SKIP LOCKED`, commits `"processing"`, then per task locks `users FOR SHARE` first, suppresses/redacts to terminal `"cancelled"` if inactive/missing, or dispatches and commits. | Already follows strict `users -> notification_outbox` ordering. |
| **Storage Providers** (`storage/provider.py:164-326`) | `LocalStorageProvider.delete_file()` enforces key validation + traversal containment (`True` deleted, `False` absent). `S3StorageProvider.delete_file()` raises `StorageDeletionError` when `_client is None` (`boto3`/`aioboto3` absent) or on non-404 errors, and returns `False` on 404/`NoSuchKey`. | No durable DB job/outbox table exists in revision `016` for retrying failed `delete_file()` calls after finalization commits. |

---

## 2. Exact Access-Token Resurrection Scenario

This scenario demonstrates why deleting a boolean `revoked:user:{uid}` key during cancellation re-enables previously revoked access tokens:

1. **`T = 0s` (Initial Login):** User logs in on Session A (`sid = sid_A`, `iat = 0`, `exp = 900`), receiving access token `AT_A` and refresh token `RT_A`.
2. **`T = 30s` (Deletion Request):** User requests account deletion.
   - If the deletion handler only sets `SET revoked:user:{uid} "1" EX 900` (without writing `revoked:token:{sid_A}`), or relies solely on `revoked:user:{uid}` to invalidate access tokens:
   - PostgreSQL revokes `RT_A` (`consumer_state = 'revoked'`), and Redis temporarily blocks `AT_A` via `revoked:user:{uid}`.
3. **`T = 60s` (Cancellation During Grace Period):** User cancels deletion. To allow the user to access their restored account, the cancellation handler runs `DEL revoked:user:{uid}`.
4. **`T = 90s` (Re-Login):** User logs in again cleanly on Session B (`sid = sid_B`, `iat = 90`, `exp = 990`), receiving `AT_B`.
5. **Resurrection (`T = 90s..900s`):** An attacker or stale client presents **`AT_A`** (`sid = sid_A`, `exp = 900`). Because `get_current_user()` checks:
   - JWT signature/expiry -> valid (`90 < 900`),
   - `GET revoked:token:{sid_A}` -> `None` (never written or failed),
   - `GET revoked:user:{uid}` -> `None` (deleted at `T = 60s`),
   **`AT_A` is accepted as a valid active token**, resurrecting pre-deletion Session A!

Even worse: if Redis write failed silently during step 2 (as `logout-all` currently allows with `except redis.RedisError:`), `AT_A` was never blocked at all.

---

## 3. Recommended Session Invalidation & Cancellation Architecture

Without requiring any database migration or changing JWT structure (`sub`, `sid`, `exp`, `iat`, `kid`, `typ`), combine three orthogonal defenses:

### A. Immutable Per-Session Blocklist (`revoked:token:{sid}`) — Fail-Closed
- When transitioning `active -> pending_deletion` (inside the deletion-request DB flow after locking `users FOR UPDATE`), query **all** `RefreshSession.sid` values for `user_id` where:
  `consumer_state = 'active' OR (consumer_state = 'consumed' AND consumed_at >= NOW() - INTERVAL '16 minutes')`
  *(Note: a recently consumed refresh token may still correspond to an un-expired 15-minute access token with the same `sid`.)*
- Set `revoked:token:{sid} = "1"` with `ex = 960` (15 min + 60s clock-skew margin) in Redis for every distinct `sid`.
- **Fail closed:** Do **not** swallow `redis.RedisError` on deletion request (`503 Service Unavailable`, rollback DB transaction if Redis revocation cannot be guaranteed).
- **Never delete `revoked:token:{sid}` during cancellation.** Because new post-cancellation logins generate a brand-new UUID4 `sid_B` (`create_session_for_user`), `sid_A` stays permanently blocked until its `exp` passes, while `sid_B` works immediately!

### B. User-Level Cutoff (`revoked:user:{uid}` for `pending_deletion`/`deleted`, + `revoked_before:user:{uid}` Timestamp)
- Set **two** Redis keys on deletion request (`ex = 960` for `revoked_before`, persistent or renewed/DB-backed for `pending_deletion`/`deleted` state):
  1. `revoked:user_before:{uid} = "<unix_float_timestamp>"` (`ex = 960`): In `get_current_user()`, reject tokens where `payload.iat < int(cutoff)` (or `<=` combined with checking `not revoked:token:{sid}` and requiring cancellation re-login >= 1s or distinct `sid`). Better yet: because every pre-deletion `sid` already receives `revoked:token:{sid}` **and** cancellation must wait or `create_session_for_user` creates a new `sid_B`, storing a per-user `revoked_before:user:{uid}` epoch timestamp catches even access tokens created concurrently in Redis-race windows **without ever needing to delete it on cancel** (just avoid same-integer-second `iat` collision by comparing `payload.iat <= revoked_before` and advancing/ensuring `create_session_for_user` waits 1s if `int(now) == revoked_before`!).
  2. For state enforcement while `pending_deletion` / `deleted`: enforce account status in **PostgreSQL** (Section 4), not by mutating a shared boolean `revoked:user:{uid}` that has to be deleted on cancel!
- *(Alternative if a future migration `017` is ever approved: add `users.token_version INTEGER NOT NULL DEFAULT 1` and include `ver` in JWTs, incrementing `token_version` on deletion request so Redis outage cannot resurrect old tokens either.)*

### C. Credentialed / Re-Authenticated Cancellation Flow
- Do **not** rely on ordinary `get_current_user()` bearer sessions to authorize cancellation, because existing sessions are revoked upon entering `pending_deletion`.
- Provide a dedicated unauthenticated/re-authenticated cancellation endpoint (e.g., `POST /api/v1/account/deletion/cancel`) requiring fresh proof of identity matching existing login mechanisms:
  - Password verification (`hashed_password` accounts), or
  - Verified Google OAuth ID token / short-lived OTP challenge (`hashed_password IS NULL` OAuth-only accounts),
  - Rate-limited via existing `check_rate_limit()` Redis helpers.
- Upon verification inside `SELECT ... FROM users WHERE id = :uid FOR UPDATE`: confirm `status == "pending_deletion"` and `scheduled_purge_at > now`, transition `User.status = "active"`, clear `deletion_requested_at` & `scheduled_purge_at`, mark `AccountDeletionAudit(status="cancelled", cancelled_at=now)`, and commit. The user then signs in normally to obtain fresh `sid_B` tokens; pre-deletion `AT_A` (`sid_A`) stays blocked in Redis via `revoked:token:{sid_A}`.

---

## 4. Account-Status Enforcement Strategy

Relying solely on `get_current_user()` leaves two gaps: (a) Redis eviction/restart would allow unexpired access tokens through for up to 15 minutes, and (b) `get_optional_user()` skips Redis checks entirely.

Introduce an explicit dependency hierarchy in `app/modules/auth/security.py` / `deps.py`:

| Dependency / Guard | What It Checks | Applied To |
|---|---|---|
| **`get_current_user`** (existing) | JWT signature/exp + Redis `revoked:token:{sid}`, `revoked:user:{uid}`, `revoked:user_before:{uid}` | Baseline token validation (read-only / auth metadata) |
| **`require_active_user`** *(new)* | Calls `get_current_user` + executes `SELECT status FROM users WHERE id = :uid FOR SHARE` (or non-locking read for reads, `FOR SHARE` inside write tx) and rejects `status != "active"` with `403 Forbidden` | **All state-changing & sensitive endpoints:** pets CRUD/upload/visibility/delete, tags claim/assign/unassign, commerce cart/checkout/orders/payments, notifications mark-read, auth password-change/phone-verify, account data-export (optional: allow data export during `pending_deletion`? Decide per policy — see Section 11) |
| **Cancellation endpoint** | Dedicated credential/OAuth/OTP re-authentication checking `User.status == "pending_deletion"` & `scheduled_purge_at > now` (no `get_current_user` required) | `POST /api/v1/account/deletion/cancel` |
| **Login / OAuth / Reset / Refresh** | Already reject `User.status != "active"` (`auth/services.py:135,351`, `oauth.py:423,451`, `token_rotation.py:81`) | Login, Google OAuth, forgot-password, `/auth/refresh` |
| **Public Media (`serve_uploaded_file`)** | Must filter `Pet.deleted_at.is_(None)` AND `User.status == "active"` before serving publicly (`status == "lost"` or active tag), must reject `404`/`403` when `pet is None`, and must validate `auth_user` revocation + `owner.status == "active"` when serving privately | `GET /uploads/{file_path:path}` in `app/main.py` |
| **Public Finder** | `resolve_finder_profile()` + `record_finder_scan()` both enforce `Pet.deleted_at.is_(None)` AND `User.status == "active"` under `FOR SHARE` | `GET`/`POST /api/v1/finder/...` |

**Mutating Endpoints Audited Across `app/modules/` Requiring `require_active_user`:**
- `pets/router.py`: create pet, upload pet photo, update pet, delete pet, update visibility, mark lost/found.
- `tags/router.py`: claim tag, assign tag to pet, unassign tag.
- `commerce/router.py`: add/update/delete cart items, clear cart, create checkout order, initiate payment.
- `notifications/router.py`: mark notification read / mark all read.
- `auth/router.py`: change password, phone verify start/confirm, alert preferences update.

---

## 5. Finder Concurrency Solution

### Current Defect Confirmed in Two Places
1. `resolve_finder_profile()` (`app/modules/finder/services.py:174-233`) reads `User` **without** `FOR SHARE`, then inserts `ScanEvent`, `Notification`, and `NotificationOutbox` and commits. A concurrent deletion transaction can commit between line 175 and line 233, leaving a committed scan + notification for a `pending_deletion` user.
2. `record_finder_scan()` (`app/modules/finder/services.py:340-461`) checks neither `Pet.deleted_at.is_(None)` nor `User.status == "active"` and locks no `User` row.

### Exact Concurrency Fix
1. **In `resolve_finder_profile()`:**
   - Replace plain `select(User).where(User.id == pet.owner_id)` with `select(User).where(User.id == pet.owner_id).with_for_update(read=True)` (`FOR SHARE`) before `if not owner or owner.status != "active":`.
   - Hold that fast `FOR SHARE` lock through `ScanEvent` + `Notification` + `NotificationOutbox` insertion and `await db.commit()` (no external HTTP calls occur inside `resolve_finder_profile()`).
   - **Serialization:**
     - Deletion holds `users FOR UPDATE` first -> Finder blocks on `users FOR SHARE`, wakes up after deletion commits, sees `pending_deletion != "active"`, and returns neutral `"This tag is not active or could not be found."` with zero inserts.
     - Finder holds `users FOR SHARE` first -> Deletion blocks on `users FOR UPDATE` until Finder commits, then Deletion immediately updates `User.status = "pending_deletion"` and cancels the newly inserted `NotificationOutbox` row in the same transaction.
2. **In `record_finder_scan()`:**
   - Filter `Pet.deleted_at.is_(None)`.
   - Execute `reverse_geocode_coarse_area(...)` (external Google Maps HTTP call) **before** acquiring any PostgreSQL row locks so external network latency never holds `users FOR SHARE`.
   - Then acquire `select(User).where(User.id == pet.owner_id).with_for_update(read=True)` (`FOR SHARE`), verify `owner.status == "active"` (rejecting neutrally with `404 Tag not found or not active` / aborting writes if inactive), update/insert `ScanEvent`/`Notification`/`NotificationOutbox`, and `commit()`.

*(Zero impact on public finder UI/privacy model; locks only the single tag owner row for sub-millisecond DB writes.)*

---

## 6. Complete Lock-Order Matrix

**Confirmed Deadlock Defect in Existing Code:**
- `rotate_refresh_token()` (`app/infrastructure/token_rotation.py:41-79`) acquires:
  1. `refresh_sessions` (`FOR UPDATE`)
  2. `users` (`FOR SHARE`)
- Account deletion / finalization acquires `users` (`FOR UPDATE`) first (mandatory per Phase 6A.1 to serialize with outbox dispatch) and then revokes `refresh_sessions`.
- **Concurrent rotation + deletion creates an AB-BA deadlock!**
  - Tx A (Deletion): holds `users(U) FOR UPDATE`, waits for `refresh_sessions(S)` (`UPDATE` needs `FOR UPDATE`).
  - Tx B (Rotation): holds `refresh_sessions(S) FOR UPDATE`, waits for `users(U)` (`FOR SHARE` conflicts with `FOR UPDATE`).

**Required Fix:** Update `rotate_refresh_token()` to perform a non-locking lookup of `user_id` from `refresh_sessions` (`SELECT user_id FROM refresh_sessions WHERE token_hash = :old_hash`), then lock **`users FOR SHARE` FIRST**, then lock **`refresh_sessions FOR UPDATE` SECOND** (and re-check `token_hash` / `consumer_state` / `expires_at` after acquiring locks).

### Authoritative Phase 6C Global Lock-Order Hierarchy

Global total order: **`users` -> `account_deletion_audits` -> `pets` / `tags` / `tag_assignments` -> `notification_outbox` -> `refresh_sessions`**

| Operation | Lock 1 | Lock 2 | Lock 3 / Writes |
|---|---|---|---|
| **Deletion Request** (`active -> pending_deletion`) | `users` (`FOR UPDATE`) | `account_deletion_audits` (`INSERT` pending; unique partial index enforces 1 pending) | `notification_outbox` (`UPDATE` `pending`/`processing` -> `cancelled`), `refresh_sessions` (`UPDATE` -> `revoked`) |
| **Deletion Cancellation** (`pending_deletion -> active`) | `users` (`FOR UPDATE`) | `account_deletion_audits` (`FOR UPDATE` pending row -> `cancelled`) | Clear user timestamps, commit |
| **Scheduled Finalization** (`pending_deletion -> deleted`) | `users` (`FOR UPDATE`) | `account_deletion_audits` (`FOR UPDATE` pending row -> `finalized`) | `pets` / `tag_claims` / `tag_assignments` (`FOR UPDATE` / `UPDATE`), `notification_outbox` (`UPDATE` -> `cancelled`), `refresh_sessions` (`UPDATE` -> `revoked`), `carts` (`DELETE`) |
| **Refresh-Token Rotation** *(corrected)* | `users` (`FOR SHARE` via un-locked `user_id` peek) | — | `refresh_sessions` (`FOR UPDATE`, recheck state/expiry, consume + insert) |
| **Notification Dispatch** (Phase 6A.1) | **Step 1 tx:** `notification_outbox` (`FOR UPDATE SKIP LOCKED` -> `processing` -> **COMMIT**) | **Step 2 tx:** `users` (`FOR SHARE`) | Update single `notification_outbox` row (never holds `outbox` lock while waiting on `users`) |
| **Finder Processing** (`resolve_finder_profile` / `record_finder_scan`) | `users` (`FOR SHARE`, acquired after external geocoding if any) | — | `INSERT`/`UPDATE` `scan_events`, `notifications`, `notification_outbox` |
| **Pet / Tag Assignment** (`pet` / `tag` mutations) | `users` (`FOR SHARE`, check `status == "active"`) | `pets` (`FOR UPDATE`) / `tags` + `tag_assignments` | Mutate pet, claim, or assignment |

Because **every** multi-table transaction acquires `users` (`FOR SHARE` or `FOR UPDATE`) **before** any child table lock (and notification dispatch releases its short `notification_outbox` claim lock via `COMMIT` before acquiring `users FOR SHARE`), no cycle exists in the wait-for graph.

---

## 7. Durable Storage-Cleanup Design (Without a Migration vs With a Future Table)

Why post-commit `delete_file()` with logging is **insufficient**: a crash, restart, or transient `StorageDeletionError` after clearing `pet.photo_url = None` permanently orphans the remote/local media file with zero database record left to retry.

### Option Comparison
1. **Reusing `NotificationOutbox` (`notification_outbox`):** **Not feasible cleanly without a migration** because `scan_event_id` and `tag_id` are `NOT NULL` foreign keys tied to tag-scan alerts (`notification_outbox` model lines 75-80).
2. **Minimum Reliable Design Within Revision `016` (Two-Phase `pets.photo_url` Cleanup — Zero Migrations Required):**
   - `pets` already has nullable `deleted_at` (`TIMESTAMPTZ`) and `photo_url` (`VARCHAR(500)`).
   - **Step A (Atomic Finalization DB Commit):** While holding `users FOR UPDATE`, scrub all PII/descriptive fields on `pets` (`name = 'Deleted Pet'`, `lost_message = NULL`, `medical_information = NULL`, `care_instructions = NULL`, `temperament = NULL`, `feeding_warnings = NULL`, `distinguishing_features = NULL`, `responds_to_names = NULL`), set `pet.status = 'normal'` and `pet.deleted_at = now` — **but preserve `pet.photo_url`** as the durable cleanup pointer until physical deletion succeeds!
   - **Step B (Access Block Immediately Upon Step A):** Fix `serve_uploaded_file()` (`app/main.py`) to reject any `Pet` with `deleted_at IS NOT NULL` or `owner.status != "active"` with `404 Not Found`. Even before the file is unlinked, the URL is inaccessible.
   - **Step C (Durable Idempotent Media Sweep):** Immediately after Step A commits (and on a periodic recovery sweep in the finalization worker), query:
     `SELECT id, photo_url FROM pets WHERE deleted_at IS NOT NULL AND photo_url IS NOT NULL LIMIT :batch`
     - Ignore non-managed external URLs (like seeded Unsplash demo URLs) or handle `ValueError` from `resolve_storage_key_from_url()` by clearing `photo_url = NULL` if it cannot resolve to a managed key, or tagging appropriately.
     - For managed keys (`/uploads/...` or configured S3 bucket/endpoint URL), call `await storage.delete_file(key)`:
       - Returns `True` (deleted) **or** `False` (already absent — idempotent success per Phase 6A.1) -> update `pets.photo_url = NULL` (`WHERE id = :id`).
       - Raises `StorageDeletionError` (outage or unconfigured `S3StorageProvider`): **leave `pet.photo_url` non-null** and apply bounded retry/skip logic so it survives crashes/restarts and retries once storage recovers!
   - **Trade-off / Limitation without a dedicated table:** `pets` lacks per-object `cleanup_attempts` and `last_cleanup_error` columns, so terminal dead-lettering after N retries relies on bounded worker backoff/logging rather than persistent per-file failure counters. (If persistent attempt counters and dead-lettering are desired, add a small `storage_cleanup_outbox` table in a targeted future migration `017`.)

---

## 8. Independent Deletion-Ledger Recommendation

- **Distinction from PostgreSQL `account_deletion_audits`:**
  - `account_deletion_audits` lives *inside* PostgreSQL and protects historical deletion requests during normal operation; however, restoring an older PostgreSQL dump/PITR snapshot reverts `account_deletion_audits` to its pre-deletion state.
  - The **independent deletion ledger** sits **outside** the PostgreSQL restore boundary (e.g., an append-only, integrity-protected JSONL file on a separate volume/host-independent object store not overwritten by DB restores).
- **Minimum Sufficiency Check (UUID-Only Record):**
  Because `consent_records` (`ON DELETE RESTRICT`) forces Furever to preserve `users.id` in PostgreSQL (and PostgreSQL backups preserve existing `users.id` UUIDs), a minimal record containing **only**:
  - `event_id` (UUID4)
  - `user_id` (UUID — pseudonymous FK preserved in DB)
  - `finalized_at` (ISO-8601 UTC timestamp)
  - `ledger_version` (e.g. `1`)
  - `hmac_sha256` (keyed HMAC over `f"{ledger_version}:{event_id}:{user_id}:{finalized_at}"` using a dedicated server-side signing secret, NOT a DB secret)
  **is sufficient** for post-restore reconciliation, with zero email/phone/name/password/token PII.
- **Anti-Tamper, Replay Safety, & Authenticated Reconciliation:**
  - Storage directory permissions restricted to service account (append-only / restricted ACL); reconciliation verifies each line's `hmac_sha256` before acting (failing on invalid/tampered lines).
  - Operator-invoked reconciliation script (CLI/admin-authenticated tool logged to stdout/audit log with operator/run ID and count of reconciled UUIDs — no PII) checks `users WHERE id = :user_id FOR UPDATE`:
    - If `user` already has `status == "deleted"`, replay is an **idempotent no-op**.
    - If `user` exists with `status IN ("active", "pending_deletion")`, triggers idempotent finalization (`deleted_at = finalized_at`, scrub PII, close tags/pets/sessions).

---

## 9. Is Alembic Revision `016` Sufficient?

- **Sufficient for Phase 6C core staged deletion?** **Yes — revision `016` is sufficient** for:
  - Deletion requests, grace period tracking, and cancellations (`users` + `account_deletion_audits`),
  - Outbox `"cancelled"` semantics (already supported without migration),
  - Two-phase durable pet media cleanup (`pets.deleted_at IS NOT NULL` + `pets.photo_url`),
  - Per-session access-token revocation (`revoked:token:{sid}` + `revoked:user_before:{uid}` in Redis + `require_active_user` DB checks).
- **When a migration `017` WOULD genuinely be needed (only if chosen):**
  1. If Decision C1 legally requires nullifying `orders.shipping_address_snapshot` (currently `JSONB NOT NULL`) rather than masking fields inside JSONB, OR
  2. If `token_version` / `tokens_valid_after` on `users` is chosen for stateless DB-backed JWT cutoff independent of Redis TTL, OR
  3. If persistent `storage_cleanup_outbox` (`attempts`, `next_attempt_at`, `last_error`, `status`) is chosen over `pets.photo_url` two-phase cleanup.

---

## 10. Revised, Ordered Phase 6C Implementation Plan

1. **Unit 0 — Pre-Requisite Security & Lock Fixes (Foundations)**
   - Fix `rotate_refresh_token()` (`app/infrastructure/token_rotation.py`) to lock `users FOR SHARE` before `refresh_sessions FOR UPDATE`.
   - Fix `serve_uploaded_file()` (`app/main.py`) to enforce `Pet.deleted_at.is_(None)`, `User.status == "active"`, non-null `pet` ownership checks, and revoked-token checks.
   - Fix `record_finder_scan()` & `resolve_finder_profile()` (`app/modules/finder/services.py`) to enforce `Pet.deleted_at.is_(None)` + `User.status == "active"` under `users FOR SHARE` (after external geocoding).
   - Add `require_active_user` dependency across all mutating pet, tag, commerce, notification, and auth account endpoints; keep `users` `FOR SHARE` lock ordering consistent.
2. **Unit 1 — Deletion Request API (`active -> pending_deletion`)**
   - Configurable `ACCOUNT_DELETION_GRACE_DAYS` in `app/core/config.py`.
   - `POST /api/v1/account/deletion-request` with fresh credential/OAuth re-auth; locks `users FOR UPDATE`, cancels `notification_outbox` (`pending`/`processing` -> `cancelled`), revokes `refresh_sessions`, inserts `AccountDeletionAudit(status='pending')`, writes fail-closed Redis `revoked:token:{sid}` (`ex=960`) for active + recently-consumed `sid`s plus `revoked:user_before:{uid}` (`ex=960`).
3. **Unit 2 — Credentialed Cancellation API (`pending_deletion -> active`)**
   - `POST /api/v1/account/deletion/cancel` with credential/OAuth/OTP re-authentication verifying `User.status == 'pending_deletion'` and `scheduled_purge_at > now`.
   - Locks `users FOR UPDATE`, updates `AccountDeletionAudit` -> `'cancelled'`, restores `User.status = 'active'`, does **not** delete `revoked:token:{sid}` or `revoked:user_before:{uid}` (preventing pre-deletion token resurrection while permitting new logins).
4. **Unit 3 — Scheduled Finalization Worker & Data Anonymization (`pending_deletion -> deleted`)**
   - Worker loop (or shared worker runner) querying `account_deletion_audits` (`status='pending' AND scheduled_purge_at <= now`), acquiring `users FOR UPDATE`, scrubbing `User`, carts, OAuth/challenges, tags/assignments (per Decision B1), `pets` text fields + `deleted_at` (retaining `photo_url` temporarily), notifications/orders (per Decisions C1–C4), and updating `AccountDeletionAudit` -> `'finalized'`.
5. **Unit 4 — Durable Two-Phase Storage Cleanup**
   - Post-commit sweep over `pets WHERE deleted_at IS NOT NULL AND photo_url IS NOT NULL`, calling `storage.delete_file()` idempotently and setting `photo_url = NULL` only upon `True`/`False`, leaving non-null on `StorageDeletionError`.
6. **Unit 5 — Independent Deletion Ledger & Reconciliation CLI (if approved)**
   - HMAC-signed append-only UUID ledger writer + idempotent post-restore reconciliation script.
7. **Unit 6 — Comprehensive Security, Lock-Order & E2E Integration Tests**
   - Test pre-deletion access-token non-resurrection after cancel+relogin, `rotate_refresh_token` vs deletion concurrency without deadlock, finder `FOR SHARE` vs deletion race, `serve_uploaded_file` on deleted/pending-deletion pets, durable storage cleanup crash recovery, and full regression.

---

## 11. Risks & Unresolved Technical / Client Decisions

1. **Data-Export Access During `pending_deletion`:** Should `GET /api/v1/account/data-export` be permitted via a dedicated re-authenticated export flow during the grace period, or only while `active`?
2. **Client & Legal Decisions Still Pending from Pre-Implementation Assessment:** Grace period length (`14` vs `30` days), blocking open/unshipped orders (`D1`), tag terminal `disabled`/`revoked` vs `released` (`B1`), Indian legal retention/masking policy for `orders.shipping_address_snapshot` & `consent_records` (`C1`–`C4`), and approval of the external HMAC deletion ledger + optional `017` `storage_cleanup_outbox` migration.
3. **`furever_demo` Upgrade Timing:** `furever_demo` remains at revision `015`; it must be upgraded to `016` before deploying Phase 6B/6C code against it.
