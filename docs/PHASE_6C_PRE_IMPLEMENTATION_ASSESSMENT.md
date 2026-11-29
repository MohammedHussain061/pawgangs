# Furever — Phase 6C Pre-Implementation Assessment

**Date:** 2026-11-27  
**Mode:** Read-only architecture, concurrency, legal/retention, and implementation-planning assessment  
**Current Alembic Revisions Observed:**
- `furever_test`: **`016`**
- `furever_demo`: **`015`**

No source code, models, migrations, tests, configuration, databases, or Docker services were modified during this assessment.

---

## 1. Verified Current-State Findings

| Area | Inspected Files | Verified Behaviour & Observations |
|---|---|---|
| **Refresh-Token Rotation** | `backend/app/infrastructure/token_rotation.py`, `backend/app/modules/auth/services.py` | `rotate_refresh_token()` locks `refresh_sessions` (`FOR UPDATE`), checks expiry, then runs `SELECT status FROM users WHERE id = :user_id FOR SHARE`. If missing or `status != "active"`, revokes active `refresh_sessions` and returns `USER_INACTIVE`; `refresh_access_token()` writes `revoked:token:{sid}` to Redis (900s TTL) and raises `ValueError("Account is not active")`. |
| **Access-Token Auth (`get_current_user`)** | `backend/app/modules/auth/security.py` | Validates JWT signature/expiry and checks Redis `revoked:token:{sid}` (`401`) and `revoked:user:{sub}` (`403`), failing closed (`503`) on Redis error. **Gap:** Does **not** query PostgreSQL `users.status`; relies on Redis revocation keys until the 15-minute access token expires. |
| **Login & OAuth & Password Reset** | `backend/app/modules/auth/services.py`, `backend/app/modules/auth/oauth.py` | Login (`user.status != "active"`), forgot-password (`user.status != "active"`), and OAuth login (`status != "active"`) all reject non-active accounts. |
| **Finder Resolution** | `backend/app/modules/finder/services.py` | `resolve_finder_profile()` filters `Pet.deleted_at.is_(None)`, checks `owner` existence and `owner.status != "active"` before creating `ScanEvent` or `Notification` rows, returning neutral `"This tag is not active or could not be found."`. |
| **Outbox Concurrency & Cancellation** | `backend/app/modules/notifications/services.py`, `models.py`, `schemas.py` | `process_outbox_queue()` claims due `"pending"` (and lease-expired `"processing"`, `PROCESSING_LEASE_SECONDS = 120`) rows with `FOR UPDATE SKIP LOCKED`, commits `"processing"`, then per task acquires `SELECT status FROM users WHERE id = :owner_id FOR SHARE` **first**, cancels/redacts (`status = "cancelled"`, `recipient = "[redacted]"`, `payload = {}`) if `owner_status != "active"`, and commits per task. |
| **Phase 6B Schema & Migration** | `backend/app/modules/auth/models.py`, `backend/migrations/versions/016_account_deletion_schema.py` | `users` has nullable `TIMESTAMPTZ` `deletion_requested_at`, `scheduled_purge_at`, `deleted_at`. `account_deletion_audits` has `ON DELETE RESTRICT` FK to `users.id`, `ck_account_deletion_audits_status`, `ck_account_deletion_audits_lifecycle_timestamps`, `ck_account_deletion_audits_schedule_after_request`, `ix_account_deletion_audits_user_id`, partial `ix_account_deletion_audits_pending_purge`, and partial unique `uq_account_deletion_audits_one_pending_per_user`. |
| **Data Export** | `backend/app/modules/account/router.py`, `services.py` | `GET /api/v1/account/data-export` exports account, OAuth, consents, active + soft-deleted pets, media metadata, tags/claims/assignments, generalized scans, notifications/outbox, carts, and orders. **Note:** Currently exports `User` regardless of `status == 'pending_deletion'` as long as `get_current_user()` succeeds. |
| **Consent Immutability** | `backend/app/modules/auth/models.py`, `migrations/versions/004_challenge_otp_and_constraints.py` | `consent_records` has `ON DELETE RESTRICT` FK to `users.id` and trigger `trg_consent_records_immutable` (`BEFORE UPDATE OR DELETE`) raising an exception. **Implication:** `users` rows **cannot** be hard-deleted (`DELETE FROM users`); finalization **must** anonymize/tombstone the `users` row in place. |
| **Pets, Tags, Scans, Commerce** | `pets/models.py`, `tags/models.py`, `finder/models.py`, `commerce/models.py` | `pets` (`ON DELETE CASCADE` to `users`), `tag_claims` (`ON DELETE RESTRICT` to `users`), `tag_assignments` (`ON DELETE RESTRICT` on `assigned_by_user_id`), `orders` (`ON DELETE RESTRICT` to `users`, non-null `shipping_address_snapshot` JSONB), `carts` (`ON DELETE CASCADE`). |
| **Storage Provider** | `backend/app/modules/storage/provider.py` | `LocalStorageProvider.delete_file()` enforces traversal containment and returns `True` (deleted) / `False` (absent). `S3StorageProvider.delete_file()` raises `StorageDeletionError` when `client is None` (no S3 SDK installed in `pyproject.toml`/`.venv`). |
| **Discrepancies vs Previous Reports** | — | **None.** Actual code and database revisions (`furever_test=016`, `furever_demo=015`) match `PHASE_6A`, `PHASE_6A1`, and `PHASE_6B` reports. |

---

## 2. Proposed Lifecycle Transition Table

| Aspect | `active` -> `pending_deletion` (Request) | `pending_deletion` -> `active` (Cancel) | `pending_deletion` -> `deleted` (Finalization Worker) |
|---|---|---|---|
| **Auth & Re-authentication** | Authenticated (`get_current_user`) + fresh password verification (or recent OAuth/OTP re-auth for `hashed_password IS NULL` accounts). | **Must NOT rely solely on standard `get_current_user()` if `revoked:user:{uid}` is set on request!** Requires dedicated re-authenticated cancel endpoint (email + password / OAuth / OTP) verifying `User.status == "pending_deletion"` and `scheduled_purge_at > now`, OR scoped session policy (see Risks). | System background worker (no user session); selects `account_deletion_audits` where `status = 'pending' AND scheduled_purge_at <= now`. |
| **Database Locks (Mandatory Order)** | 1. `SELECT ... FROM users WHERE id = :uid FOR UPDATE`<br>2. `UPDATE notification_outbox ... WHERE owner_id = :uid AND status IN ('pending', 'processing')` | 1. `SELECT ... FROM users WHERE id = :uid FOR UPDATE`<br>2. Lock pending `account_deletion_audits` row (`FOR UPDATE`). | 1. `SELECT ... FROM users WHERE id = :uid FOR UPDATE`<br>2. Lock pending `account_deletion_audits` row (`FOR UPDATE`)<br>3. `UPDATE notification_outbox` (`status IN ('pending', 'processing')`) |
| **User & Audit Updates** | `User.status = "pending_deletion"`, `deletion_requested_at = now`, `scheduled_purge_at = now + grace_period`; insert `AccountDeletionAudit(status="pending", requested_at=now, scheduled_purge_at=...)`. | `User.status = "active"`, `deletion_requested_at = NULL`, `scheduled_purge_at = NULL`; update `AccountDeletionAudit(status="cancelled", cancelled_at=now)`. | `User.status = "deleted"`, `deleted_at = now`, scrub `email = f"deleted-{user.id}@deleted.invalid"`, `phone_number = NULL`, `phone_verified_at = NULL`, `hashed_password = NULL`, alert flags `False`; update `AccountDeletionAudit(status="finalized", finalized_at=now)`. |
| **Refresh Sessions & Redis** | Revoke all active `refresh_sessions` (`consumer_state = 'revoked', revoked_at = now`); set Redis `revoked:user:{uid}` (at least 900s TTL or until cancel). | Clear Redis `revoked:user:{uid}` (do not resurrect old `refresh_sessions`; user logs in cleanly). | Ensure all `refresh_sessions` revoked (`consumer_state = 'revoked'`); delete `oauth_identities`, `password_reset_challenges`, `phone_verification_challenges`. |
| **Notification Outbox** | Cancel `'pending'` & `'processing'` rows (`status = 'cancelled'`, `recipient = '[redacted]'`, `payload = {}`). | Previously cancelled rows remain `'cancelled'`; future scans create new outbox rows once `active`. | Safety sweep: cancel any remaining `'pending'`/`'processing'` rows; redact/retain or purge historical `notifications` per Decision C4. |
| **Tags & Assignments** | Finder already blocks (`User.status != "active"`). Decide whether to unassign/keep intact during grace period so cancellation restores seamlessly. | If kept intact during grace period, pet/tag resolution immediately resumes on `status = "active"`. | Per Decision B1–B3: release/disable/revoke tags and close active `TagAssignment` (`unassigned_at = now`). |
| **Pets & Uploaded Media** | Keep pet profiles & media intact during grace period (hidden from finder because `owner.status != "active"`). | Immediately restored if kept intact during grace period. | Soft-delete or anonymize `pets` (`deleted_at = now`, clear `photo_url` / PII fields) and delete stored media files (best-effort/outbox cleanup with retry on `StorageDeletionError`). |
| **Existing Scans & Notifications** | Preserved during grace period. | Preserved and visible on dashboard after re-login. | `scan_events` (already generalized/HMAC-hashed) preserved or unlinked per Decision C3; `notifications` PII scrubbed or retained per Decision C4. |
| **Carts, Orders, Payments, Shipping** | Block new cart/checkout mutations (`status != "active"`). Decide handling of open/unshipped orders before allowing deletion. | Carts/orders accessible again on re-login. | Delete active/abandoned `carts`; retain `orders`/`payments` for statutory tax/accounting (anonymize `shipping_address_snapshot` only when legally permitted — see Decision C1). |
| **Idempotency & API Codes** | `200`/`202` with `scheduled_purge_at`; repeated request while `pending_deletion` returns existing schedule idempotently (`200`), NOT a second pending audit row (`uq_account_deletion_audits_one_pending_per_user`). Reject `409` if blocked by unfulfilled orders (if policy requires). | `200`; repeated cancel while `active` is idempotent `200` (or `409` if already `deleted` / past purge). | Idempotent if `User.status == "deleted"`; skips/no-ops safely. |

---

## 3. Concurrency and Lock-Order Analysis

Mandatory Phase 6A.1 lock order:
1. **`users` row lock FIRST** (`SELECT ... FROM users WHERE id = :uid FOR UPDATE`)
2. **`notification_outbox` rows SECOND** (`UPDATE notification_outbox ... WHERE owner_id = :uid AND status IN ('pending', 'processing')`)
3. **Commit atomically**

How this serializes against all concurrent operations:
- **Notification Dispatch (`process_outbox_queue`):** Claims outbox rows in a short transaction and commits `'processing'`, then acquires `SELECT status FROM users ... FOR SHARE` **before** checking `status == "active"` and calling the provider.
  - Worker first -> deactivation waits on `users FOR UPDATE` until provider call commits.
  - Deactivation first -> worker waits on `users FOR SHARE`, wakes up, sees `pending_deletion`/`deleted`, cancels/redacts outbox without calling provider.
  - **Zero AB-BA deadlock** because worker never holds an `outbox` lock while waiting on `users`.
- **Refresh-Token Rotation (`rotate_refresh_token`):** Locks `refresh_sessions` (`FOR UPDATE`), then `SELECT status FROM users ... FOR SHARE`.
  - **Deadlock risk check:** Deletion request/finalization must **NOT** lock `refresh_sessions` before `users`! If deletion locks `users` (`FOR UPDATE`) FIRST and `refresh_sessions` SECOND, and rotation locks `refresh_sessions` (`FOR UPDATE`) FIRST and `users` (`FOR SHARE`) SECOND, that is an **AB-BA deadlock**!
  - **Mitigation:** Either (a) `rotate_refresh_token` acquires `SELECT status FROM users ... FOR SHARE` **before** `SELECT ... FROM refresh_sessions ... FOR UPDATE`, or (b) deletion locks `users` first and only updates `refresh_sessions` after, paired with `rotate_refresh_token` locking `users` (`FOR SHARE`) first. (Recommended: align `rotate_refresh_token` lock order to `users` -> `refresh_sessions` in Phase 6C.)
- **Finder Scans (`resolve_finder_profile`):** Reads `User` without lock; if a scan commits concurrently with `active -> pending_deletion` and inserts a `NotificationOutbox` row *after* deactivation's Step 2 `UPDATE notification_outbox`, the worker's per-task `FOR SHARE` check still catches `owner_status != "active"` and cancels it before any provider call. For even tighter safety, `resolve_finder_profile` can acquire `FOR SHARE` on `users` or recheck `User.status` before `commit`.
- **Pet / Tag Assignment Operations:** Currently `pets/services.py` and `tags/services.py` rely on `get_current_user()` (which does not check `users.status` in DB!). In Phase 6C, state-changing pet/tag/commerce endpoints should require an `active` user check (and acquire `FOR SHARE` on `users` or rely on `revoked:user:{uid}` in Redis) so a `pending_deletion` user cannot assign tags or place orders during the 15-minute access-token window.

---

## 4. Data-Retention & Client/Legal Decision Matrix

| ID | Topic | Options / Considerations | Requires Client / Indian Legal Advice? |
|---|---|---|---|
| **A1** | Grace period duration | `14` days vs `30` days; stored in `Settings` (e.g. `ACCOUNT_DELETION_GRACE_DAYS`), never hard-coded in migrations. | **Client product decision** |
| **A2** | Countdown start & cancellation window | Starts at `deletion_requested_at`; user can cancel any time before `scheduled_purge_at` (and before finalization worker locks the row). | **Client product decision** |
| **B1** | Claimed tags on finalization | Permanently `disabled`/`revoked` vs `released` (`TagClaim.claim_status = 'released'`) for re-claiming. | **Client product / operations decision** |
| **B2** | Tag transferability | Can a physical tag be transferred to another account before/during deletion? | **Client product decision** |
| **B3** | Historical `TagAssignment` | Retain `TagAssignment` (with `unassigned_at = now` and `assigned_by_user_id` pointing to anonymized `users.id`) vs purge. (`ON DELETE RESTRICT` currently prevents deleting `users`.) | **Client + Legal** |
| **C1** | Orders, payments, invoices, `shipping_address_snapshot` | `orders.user_id` is `ON DELETE RESTRICT`; `shipping_address_snapshot` is `JSONB NOT NULL` (contains recipient name/address/phone). Statutory Indian GST/accounting retention laws (Companies Act / GST Act / Income Tax Act) may require retaining invoice/transaction records for multi-year periods while masking non-mandatory contact details or retaining under legal-obligation basis (DPDP Act 2023). **Do not invent statutory periods.** | **Qualified Indian legal & tax/accounting advice required** |
| **C2** | `consent_records` | Append-only (`trg_consent_records_immutable`, `ON DELETE RESTRICT`). Retaining pseudonymous `user_id` + consent timestamps proves lawful processing/withdrawal after user email/phone are scrubbed. | **Qualified Indian legal advice (DPDP Act 2023)** |
| **C3** | `scan_events` | Already stores generalized 5km area and keyed HMAC `ip_hash`/`user_agent_hash` (no raw GPS/IP). Kept linked to anonymized pet/tag or anonymized further? | **Client + Legal** |
| **C4** | `notifications` & `notification_outbox` | Outbox PII (`recipient`, `payload`) is already redacted on `'cancelled'`. Decide whether historical `'sent'`/`'failed'` outbox payloads and in-app `notifications` (`message`, `coarse_location`) are scrubbed or purged on finalization. | **Client + Legal** |
| **C5** | `account_deletion_audits` | Minimal pseudonymous audit (`user_id`, timestamps, status). Retain indefinitely or purge after retention period? | **Client + Legal** |
| **C6** | `pets` & uploaded media | Soft-deleted (`deleted_at = now`) + scrub `photo_url`/`lost_message` + delete storage objects (`LocalStorageProvider` / `S3StorageProvider`). Decide if pet name/medical notes are also scrubbed on finalization. | **Client product decision** |
| **D1** | Active/unshipped orders at request time | Block deletion (`409 Conflict`) while non-terminal orders (`pending`/`confirmed`/`processing`/`shipped`) exist, or allow and retain? | **Client product / ops decision** |

---

## 5. Backup-Recovery Recommendation

- **Limitation:** `account_deletion_audits` resides inside the same PostgreSQL database, so restoring an older snapshot (e.g., `pre_016.dump`) reverts the audit table and loses post-backup finalization events.
- **Minimal Independent Deletion Record (if approved):**
  - Append-only, access-controlled JSONL/signed ledger stored outside the database restore boundary (e.g., dedicated restricted backup/audit volume or separate immutable object-storage prefix), containing **only**: `event_id` (UUID), `user_id` (UUID), `finalized_at` (ISO-8601 UTC), and `schema_version` — **zero** email, phone, name, or IP PII.
  - **Reconciliation flow after DB restore:** An operator-invoked reconciliation script reads the external deletion ledger for events with `finalized_at > restored_backup_timestamp`, acquires `SELECT ... FROM users WHERE id = :uid FOR UPDATE` in the restored DB, and re-runs idempotent finalization/anonymization for any user whose status reverted to `active` or `pending_deletion`.

---

## 6. Identified Security and Implementation Risks

1. **Access-token revocation vs cancellation UX:** Setting `revoked:user:{uid}` in Redis immediately blocks `get_current_user()` (`403`) across all routes — including any authenticated cancellation endpoint — unless cancellation uses a dedicated re-authentication flow (password/OTP/OAuth check against `User.status == 'pending_deletion'`) or endpoints distinguish `pending_deletion` from `active`.
2. **AB-BA deadlock between `rotate_refresh_token` and deletion:** `rotate_refresh_token` currently locks `refresh_sessions` before `users`. Phase 6C should align `rotate_refresh_token` to lock `users` (`FOR SHARE`) before `refresh_sessions` (`FOR UPDATE`), or ensure deletion never locks `refresh_sessions` out of order.
3. **`S3StorageProvider` unconfigured in current environment:** Live S3 object deletion raises `StorageDeletionError` until `boto3`/`aioboto3` and bucket/credential settings are added in a separate storage phase; finalization storage cleanup must tolerate/retry `StorageDeletionError` without leaving `User` half-finalized.
4. **In-flight access tokens on non-auth routes:** `get_current_user()` does not hit PostgreSQL; setting `revoked:user:{uid}` in Redis is mandatory on `active -> pending_deletion` to close the 15-minute access-token window.
5. **Runtime schema dependency:** Revision `016` must be applied to `furever_demo` (and any deployment target) before deploying Phase 6B/6C code, as `User` queries reference the new columns.

---

## 7. Ordered Phase 6C Implementation Plan

*Schema readiness note:* Revision `016` is **sufficient** for Units 1–5 (no speculative migration needed unless Decision C1 requires making `orders.shipping_address_snapshot` nullable or adding a storage-cleanup queue table).

1. **Unit 1 — Deletion Request API & Transactional Service**
   - *Modify:* `app/core/config.py` (configurable `ACCOUNT_DELETION_GRACE_DAYS`), `app/modules/account/router.py`, `services.py`, `schemas.py`, `app/infrastructure/token_rotation.py` (align lock order `users` -> `refresh_sessions`).
   - *Locking & Idempotency:* `users FOR UPDATE` -> `notification_outbox` cancel -> `refresh_sessions` revoke -> insert `AccountDeletionAudit(status='pending')` -> commit -> Redis `revoked:user:{uid}`. Idempotent on repeat request.
   - *Tests:* Integration tests (active -> pending_deletion, repeat idempotency, wrong password 401/403, Redis + refresh revocation, concurrency with outbox worker).
   - *Dependencies:* Decisions A1, A2, D1.
2. **Unit 2 — Cancellation API & Transactional Service**
   - *Modify:* `app/modules/account/router.py`, `services.py`, `schemas.py`.
   - *Locking & Idempotency:* Re-authenticate user with `User.status == 'pending_deletion'`; `users FOR UPDATE` -> verify `scheduled_purge_at > now` -> restore `active`, clear timestamps, update `AccountDeletionAudit(status='cancelled', cancelled_at=now)` -> commit -> clear Redis `revoked:user:{uid}`.
   - *Tests:* Cancel within grace period, cancel after expiry rejected, idempotent/error handling when already `active` or `deleted`.
   - *Dependencies:* Decision A2 & cancellation auth UX.
3. **Unit 3 — Scheduled Finalization Worker**
   - *Modify:* `app/modules/account/services.py`, `app/main.py` (or dedicated worker loop).
   - *Locking & Idempotency:* Query due `account_deletion_audits` (`status='pending' AND scheduled_purge_at <= now`), then per user acquire `users FOR UPDATE`, recheck `status == 'pending_deletion'`, finalize atomically.
   - *Tests:* Due finalization, future purge skipped, race between user cancel and worker finalization serialized by `users FOR UPDATE`.
4. **Unit 4 — Data Anonymization & Retention Handling**
   - *Modify:* `app/modules/account/services.py` (and `pets/tags/commerce` helpers as decided).
   - *Scope:* In-place `User` scrubbing (`deleted-<id>@deleted.invalid`), delete ephemeral auth challenges/OAuth/carts, handle tags/pets/orders per Decisions B1–B3, C1–C6. Preserve `consent_records` (`trg_consent_records_immutable`).
   - *Dependencies:* Decisions B1–B3, C1–C6.
5. **Unit 5 — Storage Cleanup & Failure Recovery**
   - *Modify:* `app/modules/account/services.py`, `app/modules/storage/provider.py` (callers).
   - *Scope:* Collect pet `photo_url` keys before scrubbing `Pet`, delete via `LocalStorageProvider` / `S3StorageProvider` after DB commit (or track failed deletions for retry on `StorageDeletionError`).
   - *Tests:* Local file deletion, missing file (`False`) treated as idempotent success, `StorageDeletionError` logged/retried without rolling back user anonymization.
6. **Unit 6 — Independent Deletion Ledger (if approved)**
   - *New:* Minimal append-only ledger writer + post-restore reconciliation CLI script (`scripts/reconcile_deleted_accounts.py`).
   - *Dependencies:* Decision D (client approval of external ledger path).
7. **Unit 7 — Security, Concurrency & Regression Suite**
   - *New:* `tests/integration/test_phase_6c_account_deletion.py` covering end-to-end lifecycle, `users -> outbox -> refresh_sessions` lock ordering, `consent_records` immutability preservation, and full regression across auth, finder, tags, pets, notifications, commerce, and data export.

---

## 8. Explicit Client Decisions Required Before Implementation

1. **Grace period (A1, A2):** 14 vs 30 days, and whether cancellation is allowed anytime before worker finalization.
2. **Open orders (D1):** Block deletion while non-terminal orders exist (`409`) or allow with order retention.
3. **Tags (B1–B3):** Permanent `disabled`/`revoked` vs `released` for re-claim upon finalization.
4. **Legal retention & scrubbing (C1–C6):** Indian legal/tax sign-off on `orders.shipping_address_snapshot`, `consent_records`, `notifications`, `account_deletion_audits`, and `pets` fields.
5. **Cancellation authentication UX:** Dedicated credentialed cancel endpoint vs scoped `pending_deletion` session access.
6. **External deletion ledger (Unit 6):** Approve/reject independent post-restore deletion ledger and storage location.
