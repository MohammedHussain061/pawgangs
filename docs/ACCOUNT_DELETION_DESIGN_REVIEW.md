# Furever — Phase 5: Account Deletion Policy & Technical Impact Assessment

**Document Version:** 1.0.0  
**Date:** 2026-11-27  
**Mode:** Strictly Read-Only Architecture & Data-Lifecycle Design Review  
**Project Root:** `D:\Furrever`  
**Backend Inspected:** `D:\Furrever\backend`  
**Database Schema Inspected (Metadata Only):** `furever_demo` at Alembic Revision `015`  
**Frontend Exclusion:** `D:\Furrever\frontend` was not accessed; `pawww-pet-care-market-clean` was not modified.  
**Implementation Status:** Design review only. **No account deletion endpoints, services, models, migrations, or workers were implemented.**

---

## Legend: Evidence Distinction

Throughout this document, statements are explicitly separated into:
- **[VERIFIED EXISTING BEHAVIOUR]:** Directly observed in `D:\Furrever\backend` source code, Alembic migrations, or `furever_demo` PostgreSQL metadata (`information_schema`).
- **[RECOMMENDED FUTURE BEHAVIOUR]:** Proposed target design for Phase 6+ implementation.
- **[UNRESOLVED DECISION]:** Product, legal, or accounting policy decision required from the client or qualified advisers prior to implementation.

---

## 1. Executive Summary

Deleting a Furever user account is structurally non-trivial because `users.id` sits at the root of **13 direct foreign-key constraints** across authentication, immutable consent logs, pet profiles, physical QR/NFC smart tags, scan recovery history, notification queues, and commerce orders:
- **[VERIFIED EXISTING BEHAVIOUR]:** **Six foreign keys enforce `ON DELETE RESTRICT`**, and `consent_records` is additionally guarded by the PostgreSQL trigger `trg_consent_records_immutable` (`BEFORE UPDATE OR DELETE`), which raises a database exception on any update or delete. A naive `DELETE FROM users` statement will therefore always fail at the database level.
- **[VERIFIED EXISTING BEHAVIOUR]:** Conversely, **seven foreign keys enforce `ON DELETE CASCADE`** (including `pets -> scan_events / notifications / tag_assignments`), meaning dropping `RESTRICT` constraints for a brute-force cascade would destroy financial order records, tag ownership ledgers, and recovery audit trails.
- **[VERIFIED EXISTING BEHAVIOUR]:** Several runtime safety gaps currently exist if an account were deactivated today:
  1. `rotate_refresh_token()` (`app/infrastructure/token_rotation.py`) does not verify `users.status == 'active'` before issuing new access tokens.
  2. `NotificationOutbox` stores plaintext `recipient` (email/phone) and `payload` (`pet_name`, `tag_serial`, `coarse_location`), and `process_outbox_queue()` (`app/modules/notifications/services.py`) dispatches pending/retrying tasks without checking `users.status`.
  3. `S3StorageProvider.delete_file()` (`app/modules/storage/provider.py:190-192`) is currently a logging stub that does not delete remote objects.

**Recommended Strategy:** **[RECOMMENDED FUTURE BEHAVIOUR]** Adopt a **Staged Deletion Lifecycle with Immediate Access Revocation and a Configurable Grace Period**, transitioning into **Non-Reversible Account Anonymization + Hard Scrubbing of PII/Auth/Media** (preserving referentially required anonymized rows for immutable `consent_records`, `orders`, and anonymized `scan_events`/`tag_claims` where legally required).

---

## 2. Existing Architecture and Data Relationships

**[VERIFIED EXISTING BEHAVIOUR]:**
- **Stack:** FastAPI, SQLAlchemy 2.x Async (`asyncpg`), PostgreSQL 16 (`furever_demo` at Alembic revision `015`), Redis (rate limiting, OAuth state, access-token `sid` blocklist), and an in-process / standalone `notification_worker.py` outbox processor.
- **Authentication & Revocation:**
  - `get_current_user()` (`app/modules/auth/security.py:235-307`) validates HS256 JWTs (`access` token, 15-minute TTL) and checks Redis keys `revoked:token:{sid}` (`401`) and `revoked:user:{sub}` (`403`), failing closed (`503`) if Redis is unreachable.
  - `login_user()` (`app/modules/auth/services.py:135-136`) and `authenticate_or_link_oauth_user()` (`app/modules/auth/oauth.py:451-452`) require `user.status == "active"`.
  - **Gap:** `rotate_refresh_token()` (`app/infrastructure/token_rotation.py:41-117`) checks `refresh_sessions.consumer_state == 'active'` and expiry, but does **not** check `users.status`. No current endpoint sets `revoked:user:{user_id}` in Redis.
- **Pet Deletion (Phase 3):** `DELETE /api/v1/pets/{pet_id}` (`app/modules/pets/services.py`) performs soft deletion (`pets.deleted_at = now()`, `status = "normal"`) and blocks deletion (`409 Conflict`) if any active `TagAssignment` (`unassigned_at IS NULL`) exists. Physical uploaded files in `data/uploads/pets/{pet_id}/` are not deleted on pet soft-delete.
- **Data Export (Phase 4):** `GET /api/v1/account/data-export` (`app/modules/account/router.py`) returns a downloadable JSON snapshot (`Cache-Control: no-store, private`) of all user-owned categories (including soft-deleted pets) while excluding password hashes, OTP/session/reset tokens, tag PIN hashes/HMACs, IP/UA hashes, and raw webhook payloads.

---

## 3. Verified Inventory of Personal Data

**[VERIFIED EXISTING BEHAVIOUR]:** Across the 23 application tables (excluding `alembic_version`), personal or indirectly identifiable user data resides in:
- **`users`:** `id`, `email`, `hashed_password`, `phone_number`, `status`, verification & alert preference timestamps (`email_verified_at`, `phone_verified_at`, `is_whatsapp_enabled`, `sms_alerts_enabled`, `whatsapp_alerts_enabled`, `public_disclosure_acknowledged_at`).
- **`oauth_identities`:** `provider`, `provider_subject` (external Google/Apple subject ID), `email`.
- **`refresh_sessions`:** `user_id`, `token_hash`, `sid`, `token_family_id`, timestamps.
- **`email_verification_challenges`:** `user_id`, `destination_hmac`, `otp_hash`.
- **`phone_verification_challenges`:** `user_id`, `phone_number` (plaintext), `otp_hash`.
- **`password_reset_challenges`:** `user_id`, `token_hash`.
- **`consent_records`:** `user_id`, `purpose`, `policy_version`, `decision`, `occurred_at`, `metadata` (JSON, e.g., `is_adult_confirmed`).
- **`pets` & `pet_field_visibility`:** `owner_id`, `name`, `species`, `breed`, `age_display`, `gender`, `coat_colour`, `medical_information`, `care_instructions`, `temperament`, `feeding_warnings`, `collar_colour`, `distinguishing_features`, `responds_to_names`, `lost_message`, `photo_url`, `deleted_at`.
- **`tags`, `tag_claims`, `tag_assignments`:** `display_serial`, `activation_pin_hash`, `serial_lookup_hmac`, `owner_user_id`, `assigned_by_user_id`, `pet_id`.
- **`scan_events`:** `pet_id`, `tag_id`, `generalized_latitude`, `generalized_longitude`, `uncertainty_radius_meters` (`>= 5000`), `coarse_area`, `location_consent_status`, `ip_hash` (keyed HMAC), `user_agent_hash` (keyed HMAC). *(No raw GPS or raw IP stored.)*
- **`notifications` & `notification_outbox`:** `owner_id`, `title`, `message` (contains pet name), `coarse_location`, and in `notification_outbox`: **`recipient` (plaintext email or phone)**, **`payload` (JSON with `pet_name`, `tag_serial`, `coarse_location`, `dashboard_url`)**, `provider_message_id`.
- **`carts` & `cart_items`:** `user_id`, `product_variant_id`, `quantity`.
- **`orders`, `order_items`, `payments`:** `user_id`, `order_number`, **`shipping_address_snapshot` (JSONB: `full_name`, `phone`, `address_line1`, `address_line2`, `city`, `state`, `postal_code`, `country`)**, item snapshots, `provider_payment_id`, `provider_order_id`, monetary totals.
- **Filesystem (`data/uploads/pets/{pet_id}/...`):** Uploaded JPEG/PNG/WEBP pet images.

---

## 4. Complete Data-Retention Matrix

| Data category | Tables/models | Personal information | Ownership | Dependencies | Recommended treatment | Reason | Technical impact | Approval required |
|---|---|---|---|---|---|---|---|---|
| **Account & Profile** | `users` (`User`) | `email`, `phone_number`, verification & alert timestamps | Primary `User.id` | Referenced by 13 FKs (6 `RESTRICT`, 7 `CASCADE`) | **Anonymize** (`deleted+<id>@deleted.invalid`, `phone=NULL`, `status='deleted'`) | Cannot hard-delete while `orders`/`consent_records` exist (`RESTRICT` + immutable trigger); frees former email for future sign-up | Must update `login_user`, `oauth`, `rotate_refresh_token`, `get_current_user` to block `deleted`/`pending_deletion` | **Product / Legal** |
| **Password Credentials** | `users.hashed_password` | Argon2id password hash | `User.id` | None | **Delete / Scrub** (`hashed_password = NULL`) | Eliminates credential material | Must happen on finalization | None (Security best practice) |
| **OAuth Identities** | `oauth_identities` (`OAuthIdentity`) | `provider`, `provider_subject`, `email` | `user_id` FK | `users.id` (`CASCADE`) | **Delete** | Unlinks external Google/Apple identity and removes provider subject PII | Prevents OAuth re-login into anonymized user | None |
| **Active Sessions & Refresh Tokens** | `refresh_sessions` (`RefreshSession`) | `sid`, `token_hash`, `token_family_id` | `user_id` FK | `users.id` (`RESTRICT`) | **Revoke immediately** (`consumer_state='revoked'`), then **Review / Purge after expiry** | Immediately kills all active device sessions; `RESTRICT` blocks hard delete unless migration alters or purges expired rows | Must also set Redis `revoked:token:{sid}` and `revoked:user:{id}` | **Security / Legal** (keep brief revocation log or purge) |
| **Auth Challenges (Email/Phone/Reset)** | `email_verification_challenges`, `phone_verification_challenges`, `password_reset_challenges` | `phone_number` (plaintext!), `destination_hmac`, `otp_hash`, `token_hash` | `user_id` FK | `email_*` (`RESTRICT`), `phone_*` (`CASCADE`), `password_*` (`CASCADE`) | **Delete / Scrub PII** (`phone_number`, `otp_hash`, `token_hash`) | `phone_verification_challenges` stores plaintext phone; `email_*` has `RESTRICT` so requires `ON DELETE CASCADE` or retention policy confirmation | Requires migration if deleting `email_verification_challenges` | **Security / Product** |
| **Consent History** | `consent_records` (`ConsentRecord`) | `user_id`, `purpose`, `policy_version`, `decision`, `occurred_at`, `metadata` | `user_id` FK | `users.id` (`RESTRICT`) + `trg_consent_records_immutable` | **Retain** linked to anonymized `user_id` + append withdrawal/deletion consent event | Legal proof of prior T&C, age, and deletion consent; immutable trigger forbids `UPDATE`/`DELETE` | Keep `User` row anonymized rather than dropping `users` | **Legal** |
| **Pet Profiles & Visibility** | `pets` (`Pet`), `pet_field_visibility` (`PetFieldVisibility`) | `name`, notes, medical/care info, `lost_message`, `photo_url`, visibility flags | `owner_id` FK | `pets.id` (`CASCADE` to scans, notifs, visibility, tag_assignments) | **Scrub PII fields & soft-delete** (or delete if scans/notifs decoupled; see §6B) | Protects pet/medical/note text while preserving anonymized scan aggregate if `pet_id` kept, OR cascade-deletes if scans purged | If retaining anonymized `scan_events`, `pets.name` & notes must be scrubbed instead of hard-deleting `pets` | **Product / Legal** |
| **Pet Photos & Storage** | `LocalStorageProvider`, `S3StorageProvider`, `pets.photo_url` | Pet photographs (`pets/{pet_id}/...`) | `Pet.owner_id` | `pets.photo_url` | **Delete files** from local/S3 storage and set `photo_url = NULL` | Prevents orphaned files or public image access after deletion | `S3StorageProvider.delete_file()` is currently a stub and must be implemented before S3 prod use | **Engineering / Product** |
| **Smart Tags & Claims** | `tags` (`Tag`), `tag_claims` (`TagClaim`), `tag_assignments` (`TagAssignment`) | `owner_user_id`, `assigned_by_user_id`, `display_serial`, `activation_pin_hash` | `TagClaim.owner_user_id` | `owner_user_id` (`RESTRICT`), `assigned_by_user_id` (`RESTRICT`), `pet_id` (`CASCADE`) | **Unlink active assignments** (`unassigned_at=now`), **Release claims** (`released_at=now`), **Disable/Revoke tag** | Must immediately stop finder resolution from exposing deleted owner's phone/pet | Prevents tag hijack with old PIN; preserves historical claim ledger via anonymized `user_id` | **Product** (tag reuse vs permanent disable) |
| **Recovery Scans** | `scan_events` (`ScanEvent`) | `pet_id`, `generalized_latitude/longitude`, `coarse_area`, `ip_hash`, `user_agent_hash` | Indirect via `pet_id` | `pets.id` (`CASCADE`), `tags.id` (`CASCADE`), `notifications` (`CASCADE`) | **Anonymize / Scrub `ip_hash` & `user_agent_hash`**, retain or purge per retention policy | Generalized >=5 km area has no raw GPS/IP; retaining anonymized metrics helps safety analytics without identifying owner | Requires soft-scrubbing `pets` (not hard delete) if retained, OR `SET NULL` FK migration | **Product / Legal** |
| **In-App Notifications** | `notifications` (`Notification`) | `owner_id`, `title`, `message` (pet name), `coarse_location` | `owner_id` FK | `users.id`, `pets.id`, `scan_events.id` (`CASCADE`) | **Delete** | Contains pet name and scan link solely for owner dashboard | Safe to delete (`ON DELETE CASCADE` or explicit delete) | **Product** |
| **Notification Outbox** | `notification_outbox` (`NotificationOutbox`) | **`recipient` (plaintext email/phone)**, **`payload` (pet name, serial, coarse loc)**, `provider_message_id` | `owner_id` FK | `users.id`, `scan_events.id`, `tags.id` (`CASCADE`) | **Cancel pending immediately**; **Delete or Scrub PII** on historical rows | Prevents background worker from sending post-deletion SMS/Email/WhatsApp; removes plaintext phone/email | Must update `process_outbox_queue()` to re-check `User.status == 'active'` | **Product / Legal** |
| **Shopping Carts** | `carts`, `cart_items` | `user_id`, variant selections | `user_id` FK | `users.id` (`CASCADE`) | **Delete** (`carts` cascade to `cart_items`) | Ephemeral pre-purchase state | No financial history lost | None |
| **Orders, Items & Shipping Addresses** | `orders`, `order_items` | `user_id`, **`shipping_address_snapshot`** (`full_name`, `phone`, street, postal code) | `user_id` FK | `users.id` (`RESTRICT`), `order_items.order_id` (`CASCADE`) | **Block active orders** (pending/shipped); **Retain ledger & Review address scrubbing** per tax law | `RESTRICT` prevents dropping user; tax/invoice laws typically mandate financial retention, while shipping PII may require eventual redaction | `shipping_address_snapshot` is `JSONB NOT NULL`, so scrubbing must store redacted placeholder JSON | **Legal / Accounting** |
| **Payments & Webhooks** | `payments`, `payment_webhook_events` | `provider_payment_id`, `provider_order_id`, `amount_minor_units`, `payload_hash` | Indirect via `order_id` (`Payment`); none (`PaymentWebhookEvent`) | `orders.id` (`CASCADE`) | **Retain** linked to `orders` | Needed for accounting reconciliation, refunds, and chargeback/dispute defense | Contains no card/CVV/UPI credentials | **Legal / Accounting** |
| **Database & File Backups** | `data/backups/*.dump`, DB snapshots | Point-in-time snapshot of all tables prior to deletion | N/A | N/A | **Retain until rolling expiry**; apply post-restore deletion ledger if restored | Backups are immutable snapshots; mutating dumps breaks integrity | Document restore replay procedure | **Legal / Operations** |

---

## 5. Foreign-Key and Cascade-Dependency Findings

**[VERIFIED EXISTING BEHAVIOUR]:** Direct inspection of `information_schema.table_constraints` and `referential_constraints` on `furever_demo` (revision `015`) confirms **31 foreign-key constraints**:
- **6 `RESTRICT` blockers on `users.id`:** `consent_records`, `email_verification_challenges`, `refresh_sessions`, `tag_claims`, `tag_assignments` (`assigned_by_user_id`), and `orders`.
- **1 database immutability trigger:** `trg_consent_records_immutable` (`BEFORE UPDATE OR DELETE ON consent_records`) prevents mutating or deleting consent audit records (`migrations/versions/004_challenge_otp_and_constraints.py:47-52`).
- **Cascade Chain on `pets`:** `pets.id` is referenced with `ON DELETE CASCADE` by `pet_field_visibility`, `tag_assignments`, `scan_events`, and `notifications` (and `scan_events.id` cascades to `notifications` and `notification_outbox`).
- **Unique Index Constraint:** `uq_users_email_case_insensitive` (`lower(email)`) requires anonymized `users.email` values to be globally unique (e.g., `deleted+<uuid>@deleted.invalid`) so deleted rows never collide with each other or block future sign-ups using the freed email.

---

## 6. Analysis of Difficult Deletion Cases

### A. Active Smart Tags
- **[VERIFIED EXISTING BEHAVIOUR]:** `resolve_finder_profile()` (`app/modules/finder/services.py:77-198`) resolves a tag when `tag.state == 'claimed'`, an active `TagAssignment` (`unassigned_at IS NULL`) exists, and the linked `Pet` exists. Notice `resolve_finder_profile()` currently checks `Pet` and `User.phone_verified_at` / `public_disclosure_acknowledged_at`, **not** `User.status` or `Pet.deleted_at`!
- **[RECOMMENDED FUTURE BEHAVIOUR]:**
  1. Immediately upon deletion request (or grace start), close every active `TagAssignment` (`unassigned_at = now`) for all pets owned by the user, and clear `Pet.status = 'normal'`, `lost_message = NULL`.
  2. Upon finalization, mark every current `TagClaim` as `claim_status = 'released'`, `released_at = now`.
  3. Transition `Tag.state` to **`'disabled'`** (or `'revoked'`) and **nullify/invalidate `activation_pin_hash`** so no third party who previously photographed the printed PIN can re-claim or exploit the tag. Never silently reset a used tag back to `'sold'`/`'in_stock'` with its old PIN!
  4. As defense-in-depth, update `resolve_finder_profile()` to explicitly reject any pet with `Pet.deleted_at IS NOT NULL` or owner with `User.status != 'active'`.

### B. Recovery History (`scan_events`)
- **[VERIFIED EXISTING BEHAVIOUR]:** `scan_events` already enforces `>= 5000` m coordinate generalization and never stores raw GPS or raw IP, though it stores keyed HMAC hashes `ip_hash` and `user_agent_hash` and links to `pet_id`.
- **[RECOMMENDED FUTURE BEHAVIOUR]:** Nullify `ip_hash` and `user_agent_hash` on finalization. Because `pets` uses soft-delete (`deleted_at`), scrubbing `pets` PII (`name = 'Deleted Pet'`, clearing medical/care/notes/photo_url) while keeping `pets.deleted_at` populated avoids triggering `ON DELETE CASCADE` on `scan_events`, preserving non-identifying generalized scan metrics—OR if product/legal prefers full erasure of recovery logs, explicitly purge `scan_events` where `pet_id IN (...)` during finalization. **[UNRESOLVED DECISION]**

### C. Pending Notifications (`notification_outbox` & Worker)
- **[VERIFIED EXISTING BEHAVIOUR]:** `NotificationOutbox` copies `owner.email` / `owner.phone_number` into `recipient` and `pet.name` / `tag.display_serial` into `payload` at enqueue time. `process_outbox_queue()` processes `status == 'pending'` rows up to 5 attempts without checking `User.status`.
- **[RECOMMENDED FUTURE BEHAVIOUR]:**
  1. At deletion-request time, atomically cancel all `NotificationOutbox` rows for `owner_id == user_id` where `status == 'pending'` (`status = 'failed'` or new `'cancelled'` state, scrub `recipient` and `payload`).
  2. Update `process_outbox_queue()` to verify `User.status == 'active'` immediately before calling `EmailProvider` / `SMSProvider` / `WhatsAppProvider`, preventing race conditions with already-fetched worker batches.
  3. At finalization, scrub `recipient = '[redacted]'` and `payload = {}` from historical outbox rows and delete `notifications` rows.

### D. Commerce and Payments
- **[VERIFIED EXISTING BEHAVIOUR]:** `orders.user_id` uses `ON DELETE RESTRICT`; `orders.shipping_address_snapshot` is `JSONB NOT NULL`; `payments` cascade only if `orders` is deleted.
- **[RECOMMENDED FUTURE BEHAVIOUR]:**
  - **Open Carts:** Delete `carts` (cascades to `cart_items`) on finalization.
  - **Pending / In-Flight Orders & Active Refunds/Disputes:** Block account deletion (`409 Conflict`) while the user has active/unsettled orders (`order_status IN ('pending', 'confirmed', 'processing', 'shipped')` or open disputes/refunds), requiring completion or cancellation first.
  - **Paid / Completed Orders & Payment Records:** Retain `orders`, `order_items`, and `payments` bound to the anonymized `user_id` to preserve financial/accounting integrity (`order_number`, minor-unit totals, currency, `provider_payment_id`).
  - **Shipping Addresses:** **[UNRESOLVED DECISION]** Legal/accounting advisers must confirm statutory retention rules by jurisdiction (e.g., India GST / e-commerce tax invoice rules) before deciding whether `shipping_address_snapshot` must be retained for N years or scrubbed of `full_name` / `phone` / `address_line1` while keeping city/state/country.

### E. Uploaded Files (`data/uploads` & S3)
- **[VERIFIED EXISTING BEHAVIOUR]:** `LocalStorageProvider.delete_file(file_key)` deletes local files via `target_path.unlink()`, whereas `S3StorageProvider.delete_file(file_key)` only logs and returns `True` without calling AWS S3 / MinIO. Furthermore, `pets.photo_url` is a URL string (`/uploads/pets/...`) rather than a `file_key`.
- **[RECOMMENDED FUTURE BEHAVIOUR]:** Implement real `boto3`/`aioboto3` object deletion in `S3StorageProvider.delete_file()` (and derive `file_key` safely within `pets/{pet_id}/`), run storage deletion **idempotently** during background finalization (treating already-missing `404` files as success), and set `pets.photo_url = NULL` only after storage deletion succeeds (enabling safe worker retries).

### F. Backups
- **[VERIFIED EXISTING BEHAVIOUR]:** Pre-migration PostgreSQL dumps exist under `data/backups/` (`.dump` custom format) and Docker volumes under `./data/`.
- **[RECOMMENDED FUTURE BEHAVIOUR]:** Treat backups as immutable point-in-time recovery media governed by bounded rolling expiration. Maintain a minimal non-PII `deleted_account_audit` ledger (storing only `user_id`, `deleted_at`) so that if a disaster-recovery restore ever rolls back the database to a pre-deletion snapshot, an automated post-restore reconciliation job can re-run final anonymization/cleanup for any `user_id` deleted after the backup timestamp.

---

## 7. Recommended Account Deletion Lifecycle

### Comparison of Approaches
1. **Immediate Hard/Soft Deletion:** Simple UX, but offers zero protection against accidental clicks or transient account compromise, and races dangerously with active worker queues or in-flight webhook callbacks.
2. **Deletion Request + Grace Period (Without Immediate Revocation):** Allows cancellation, but leaves tokens/tags/outbox alive during the grace window, exposing the account if compromised.
3. **Staged Deletion with Immediate Access Revocation & Configurable Grace Period (RECOMMENDED):** Combines immediate security containment with safe recovery and asynchronous cleanup.

### Recommended Lifecycle Flow **[RECOMMENDED FUTURE BEHAVIOUR]**
1. **Reauthentication & Explicit Confirmation (`POST /api/v1/account/deletion-request`):**
   - Password users must supply `current_password` (verified with `async_verify_password`). OAuth-only users (`hashed_password IS NULL`) must supply a fresh re-authentication proof (e.g., recent OAuth login timestamp within a short window or fresh OTP/re-auth challenge — exact OAuth reauth threshold **[UNRESOLVED DECISION]**).
   - Must require explicit confirmation flag (`confirm_permanent_deletion: true`) and optionally recommend downloading `/api/v1/account/data-export` first.
   - Lock `User` row (`SELECT ... FOR UPDATE`); reject with `409 Conflict` if unsettled orders (`pending`/`confirmed`/`processing`/`shipped`) exist.
   - Check if already `pending_deletion` (idempotent return of current status) or `deleted` (`403`/`404`).
2. **Immediate Containment (Same Transaction + Redis):**
   - Set `User.status = 'pending_deletion'`, `deletion_requested_at = now()`, `scheduled_purge_at = now() + GRACE_PERIOD`.
   - Record immutable `ConsentRecord(purpose='account_deletion_request', decision='granted', ...)`.
   - Revoke all `RefreshSession` rows (`consumer_state = 'revoked'`, `revoked_at = now()`).
   - Cancel pending `NotificationOutbox` rows for `owner_id`.
   - Unassign active `TagAssignment` rows (`unassigned_at = now()`) and set `Pet.status = 'normal'` so finders immediately stop seeing recovery info.
   - Set Redis `revoked:user:{user_id}` and `revoked:token:{sid}` for all active sessions, and clear auth cookies (`access_token`, `refresh_token`).
3. **Grace Period & Cancellation (`UNRESOLVED DECISION` on duration & mechanism):**
   - Because all sessions are revoked upon request, cancellation cannot rely on an ordinary logged-in cookie unless a dedicated short-lived signed `deletion_cancellation_token` (delivered via verified email) or authenticated recovery endpoint (`POST /api/v1/account/deletion-cancel`) is approved by Product.
4. **Background Finalization Worker (Idempotent & Retry-Safe):**
   - Polls `users WHERE status = 'pending_deletion' AND scheduled_purge_at <= now()` with `SELECT ... FOR UPDATE SKIP LOCKED`.
   - Deletes pet photo files from `StorageProvider` (idempotent on missing files; retries with backoff if storage API fails before marking DB finalized).
   - Scrubs `users` PII (`email = f"deleted+{user.id}@deleted.invalid"`, `phone_number = NULL`, `hashed_password = NULL`, clears verification/alert flags, sets `status = 'deleted'`, `deleted_at = now()`).
   - Deletes `oauth_identities`, `carts`, `notifications`, `phone_verification_challenges`, `password_reset_challenges`; scrubs `notification_outbox` & `scan_events` hashes; releases `tag_claims` and sets `tags.state = 'disabled'`, `activation_pin_hash = NULL`; scrubs `pets` PII & sets `deleted_at`.
   - Writes minimal non-PII `AccountDeletionAudit` row (`user_id`, `requested_at`, `finalized_at`).

---

## 8. Proposed API Contract **[RECOMMENDED FUTURE BEHAVIOUR]**

Fits existing FastAPI `/api/v1/account` module (`app/modules/account/router.py`):

| Method & Path | Auth / Reauth | Request / Query | Responses | Purpose |
|---|---|---|---|---|
| `GET /api/v1/account/data-export` *(Existing)* | `get_current_user` | None | `200` JSON download, `401` | Users should download export **before** requesting deletion (blocked once `pending_deletion`). |
| `POST /api/v1/account/deletion-request` *(Proposed)* | `get_current_user` + Reauth + Rate limit | `{ current_password?: str, confirm_irreversible: Literal[True], reason_code?: str }` | `202 Accepted` (`DeletionStatusResponse`), `400` bad password, `401`, `409` active orders/already pending | Transitions account to `pending_deletion`, revokes sessions, unassigns tags, cancels outbox, clears cookies. |
| `GET /api/v1/account/deletion-status` *(Proposed)* | Token or signed status token (if grace recovery enabled) | None | `200` (`status`, `requested_at`, `scheduled_purge_at`), `401` | Inspect scheduled deletion status (only needed if grace cancellation is supported). |
| `POST /api/v1/account/deletion-cancel` *(Proposed, optional)* | Signed email cancellation token + OTP/password | `{ cancellation_token: str }` | `200` restored to `active`, `400`/`410` expired | Cancels pending deletion during grace window (if approved by Product). |

---

## 9. Proposed Service & Worker Architecture

- **No New Microservices or Queues Needed:** Reuse the existing FastAPI module pattern (`app/modules/account/`) and the existing `notification_worker.py` / `lifespan` background loop (`run_outbox_worker`) by adding a periodic `process_pending_account_deletions(session)` task using `SELECT ... FOR UPDATE SKIP LOCKED`.
- **Transaction Boundaries:**
  - Step A (Request): Single atomic PostgreSQL transaction + post-commit Redis `revoked:user:{id}` & `revoked:token:{sid}` writes.
  - Step B (Media Cleanup): Executed per-pet before DB PII scrubbing so storage failures leave the user in `pending_deletion` for safe retry without orphaned files.
  - Step C (Final DB Anonymization): Single atomic PostgreSQL transaction marking `User.status = 'deleted'` and scrubbing/deleting all child rows.
- **Auth Guard Hardening Prerequisite:** Update `rotate_refresh_token()` (`app/infrastructure/token_rotation.py`) and `get_current_user()` fallback/login paths to reject any user where `status != 'active'`.

---

## 10. Security and Privacy Risks

1. **Refresh Token Bypass (`HIGH`):** Currently `rotate_refresh_token()` ignores `users.status`; must be patched before Phase 6.
2. **Redis Eviction Bypass (`HIGH`):** Relying solely on `revoked:user:{id}` TTL in Redis fails if Redis restarts; DB `RefreshSession` revocation + `users.status` check in refresh rotation is mandatory.
3. **Outbox Worker Leakage (`HIGH`):** In-flight `notification_worker.py` can leak former owner's phone/email/pet name unless pending rows are cancelled AND worker re-verifies `users.status == 'active'`.
4. **Finder Tag Exposure (`HIGH`):** `resolve_finder_profile()` must reject `Pet.deleted_at IS NOT NULL` and `User.status != 'active'`, and deletion must release claims & disable tags.
5. **S3 Stub Silent Leak (`MEDIUM-HIGH`):** `S3StorageProvider.delete_file()` does not actually delete S3 objects; must be implemented before enabling S3 in production.
6. **OAuth Reauthentication Weakness (`MEDIUM`):** OAuth-only users have `hashed_password = NULL` and need an explicit recent-reauth check rather than bypassing reauthentication.
7. **Enumeration / Cross-User IDOR (`LOW` if `get_current_user` enforced):** Never accept `user_id` from request bodies or path params.

---

## 11. Required Test Plan (Before Production Release)

Automated tests required in `furever_test` before shipping Phase 6:
1. Unauthenticated `POST /account/deletion-request` -> `401`.
2. Cross-user isolation (User A cannot request/cancel deletion of User B via any param).
3. Wrong `current_password` -> `400`, no state change; rate limit enforced after repeated failures.
4. Repeated deletion request idempotency.
5. Cancellation before finalization (if grace period approved) & rejection after finalization.
6. Immediate session & refresh token revocation (existing access JWT rejected `401`/`403`; refresh token rotation fails even if Redis key absent).
7. Active smart tag unassignment, claim release, tag disabled (`PIN` cleared), and finder `/finder/{serial}/resolve` returns neutral `valid: false` immediately after deletion request.
8. Pending & retrying `NotificationOutbox` tasks cancelled/blocked so worker sends zero emails/SMS/WhatsApp after deletion request.
9. Historical `scan_events` anonymized (`ip_hash = NULL`, `user_agent_hash = NULL`, `>= 5 km` coordinates preserved or purged per decision).
10. Active/pending order blocks deletion (`409`); paid/completed order preserved with anonymized `user_id`; payment/webhook rows preserved.
11. Refunds/disputes active check blocks premature deletion.
12. Storage cleanup failure triggers retry without marking DB `deleted`, and succeeds idempotently on retry.
13. Concurrent deletion request + pet creation / order placement / token refresh serialized safely via `FOR UPDATE`.
14. Data export succeeds prior to deletion request and is blocked (`401`/`403`) once `pending_deletion`/`deleted`.
15. Regression suite across auth, pets, tags, finder, notifications, commerce, and data export.

---

## 12. Client / Product Decisions Required

1. **[UNRESOLVED DECISION] Grace Period vs. Immediate Finalization:** Should deletion wait for a configurable grace window (e.g. 7/14/30 days) with email-link cancellation, or finalize immediately upon password/OTP confirmation?
2. **[UNRESOLVED DECISION] OAuth-Only Reauthentication Method:** How should passwordless Google/Apple users reauthenticate before deletion (fresh OAuth sign-in within N minutes vs. email OTP)?
3. **[UNRESOLVED DECISION] Smart Tag Post-Deletion State:** Should claimed physical tags be permanently `'disabled'`/`'revoked'` (safest against PIN reuse) or support an explicit owner-initiated hardware reset/transfer prior to deletion?
4. **[UNRESOLVED DECISION] Anonymized Scan History:** Retain generalized `scan_events` (non-PII >= 5 km aggregates) or hard-delete `scan_events` on account deletion?
5. **[UNRESOLVED DECISION] Pending Orders Behaviour:** Block deletion while orders are `pending`/`processing`/`shipped` (`409 Conflict`), or allow auto-cancellation of unpaid `pending` orders?

---

## 13. Legal / Accounting Questions Requiring Professional Confirmation

1. **[UNRESOLVED DECISION] Financial & Invoice Retention:** What statutory retention period applies in the target jurisdiction (e.g., India GST / Companies Act) for `orders`, `order_items`, `payments`, and `shipping_address_snapshot`, and can buyer `full_name` / `phone` / street address be redacted while retaining tax/city/state/amount records?
2. **[UNRESOLVED DECISION] Consent & Audit Retention:** Confirm that retaining immutable `consent_records` linked to an anonymized UUID (`user_id` with all PII scrubbed from `users`) satisfies applicable privacy laws (e.g., India DPDP Act, GDPR Art. 17(3) legal-obligation exemptions).
3. **[UNRESOLVED DECISION] Auth/Tag Ledger Retention:** Confirm acceptable retention duration for revoked `refresh_sessions`, `tag_claims` audit logs, and `notification_outbox` metadata (with PII `recipient` & `payload` scrubbed).
4. **[UNRESOLVED DECISION] Backup Expiry Policy:** Confirm maximum backup retention window (e.g., 30 days) and acceptability of post-restore deletion ledger replay.

---

## 14. Recommended Implementation Phases and Dependencies

| Sub-Phase | Scope | Dependencies |
|---|---|---|
| **Phase 6A — Auth, Finder & Worker Hardening** | Check `users.status == 'active'` in `rotate_refresh_token()`, `resolve_finder_profile()`, and `process_outbox_queue()`; implement real `S3StorageProvider.delete_file()`. | None (must precede deletion endpoints!) |
| **Phase 6B — Schema Migration (`016`)** | Add `deleted_at`, `deletion_requested_at`, `scheduled_purge_at` on `users`; allow `'pending_deletion'` & `'deleted'` in `users.status`; add `AccountDeletionAudit` table; allow `'cancelled'` in `notification_outbox.status`. | Phase 6A + Product/Legal decisions (§12–13) |
| **Phase 6C — Deletion Request, Cancellation & Finalizer Worker** | Implement `POST /api/v1/account/deletion-request`, optional cancellation/status endpoints, `process_pending_account_deletions()` worker, and full anonymization/media cleanup. | Phase 6B |
| **Phase 6D — Comprehensive Security, Concurrency & Regression Testing** | Implement all 15 test scenarios in `furever_test` and verify zero regressions across all modules. | Phase 6C |
