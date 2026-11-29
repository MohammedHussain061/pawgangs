# Furever Data Model

**Status:** Phase 0 logical model
**Database target:** PostgreSQL
**Implementation note:** This is a logical design. Exact SQL types, indexes and migration details are to be finalized during the approved implementation phase.

## 1. Design principles

- Use UUID primary keys for internal records unless a documented reason requires otherwise.
- Use foreign keys and database constraints for ownership, uniqueness and state integrity.
- Store timestamps in UTC (`timestamptz`).
- Keep provider identities separate from internal user accounts.
- Keep private pet data separate from the public response projection.
- Never use a public serial as a database primary key.
- Never store plaintext passwords, refresh tokens, activation PINs, raw GPS or raw IP addresses.
- Enforce authorization in application services and test it; foreign keys alone do not prevent IDOR.

## 2. Entity relationship overview

```text
users 1----N pets
users 1----N oauth_identities
users 1----N refresh_sessions
users 1----N device_tokens
users 1----N contact_verification_challenges
users 1----N consent_records
users 1----N tag_claims

pets 1----N pet_emergency_contacts
pets 1----N pet_photos
pets 1----N tag_assignments (historical; at most one current pet per tag)
tags 1----N tag_claims (ownership history; at most one current owner)

tags 1----N tag_claim_attempts
tags 1----N scan_events
scan_events 1----N notification_outbox

users 1----N audit_events (actor)
```

The relationship diagram is conceptual. Use a separate assignment/history table if needed to preserve tag reassignment history rather than overwriting it.

## 3. Core entities

### 3.1 users

| Field | Purpose / rule |
|---|---|
| id | UUID primary key |
| email | Normalized email; unique according to account policy |
| email_verified_at | Nullable timestamp |
| phone_number | Owner's primary recovery phone number; required and verified before tag activation |
| phone_verified_at | Verification timestamp for the exact current primary phone; changing the number clears it |
| public_disclosure_acknowledged_at | Timestamp of explicit owner acknowledgement that verified phone and WhatsApp contacts will be publicly visible to finders; reset whenever primary phone changes |
| whatsapp_number | WhatsApp number; may equal primary phone after explicit owner confirmation, or be separately OTP-verified |
| whatsapp_verified_at | Verification timestamp when a separate WhatsApp number was OTP-verified; null for same-as-phone confirmation |
| whatsapp_same_as_phone_confirmed_at | Timestamp of explicit owner assertion that the verified primary phone is WhatsApp-enabled; mutually exclusive with separate-number verification |
| password_hash | Nullable for OAuth-only account; Argon2id when password is set |
| is_adult_confirmed | Required true before account activation |
| consent_version | Current accepted terms/privacy version for quick account-state checks; immutable consent history is in `consent_records` |
| role | Owner or staff/admin role; owner cannot self-promote |
| status | Account lifecycle state |
| created_at, updated_at | UTC timestamps |
| deleted_at | Only if required for a documented deletion/tombstone workflow; do not use soft deletion as a substitute for promised real deletion |

### 3.2 oauth_identities

| Field | Purpose / rule |
|---|---|
| id | UUID primary key |
| user_id | FK to users |
| provider | `google` or `apple` |
| provider_subject | Stable provider subject (`sub`); unique per provider |
| provider_email | Nullable, store only as permitted and verified |
| provider_email_verified | Verification claim from validated provider token |
| created_at, updated_at | UTC timestamps |

Unique constraint: `(provider, provider_subject)`. Never link accounts solely by matching provider emails, even when verified. Linking requires an authenticated existing account, fresh re-authentication where appropriate, and explicit user confirmation. Store Apple authorization/revocation material only as required, encrypted and access-restricted; define exact token lifecycle during implementation.

### 3.3 refresh_sessions

| Field | Purpose / rule |
|---|---|
| id | UUID primary key |
| user_id | FK to users |
| token_hash | Hash of refresh token; never plaintext |
| token_family_id | Groups rotations for reuse detection |
| expires_at | Expiry timestamp |
| revoked_at | Nullable |
| replaced_by_session_id | Optional link to rotated session |
| created_at, last_used_at | Session timestamps |

Rotation must be transactional. Reuse detection revokes the affected token family/session according to the security design.

### 3.4 contact_verification_challenges / phone_verification_challenges (Migration 008)

| Field | Purpose / rule |
|---|---|
| id | UUID primary key |
| user_id | FK to users (CASCADE) |
| phone_number | E.164 normalized phone number |
| is_whatsapp_enabled | Boolean confirmation of WhatsApp capability |
| otp_hash | Keyed HMAC-SHA256 of challenge ID, user ID, phone, and OTP; constant-time comparison |
| attempts | Failed verification attempts; locked out at max 5 |
| max_attempts | Maximum allowed attempts (default: 5) |
| consumer_state | `active`, `consumed`, `revoked`, or `expired` |
| expires_at | 10-minute expiry |
| consumed_at / revoked_at | Lifecycle state transition timestamps |
| created_at, last_sent_at | UTC timestamps with 60-second resend cooldown |

OTP is single-use and short-lived (10 minutes), maximum 5 attempts, with a 60-second resend cooldown enforced via `last_sent_at`. A new challenge invalidates prior active challenges for the same user. Dispatched via configurable `SMSProvider`.


### 3.5 consent_records

| Field | Purpose / rule |
|---|---|
| id | UUID primary key |
| user_id | FK to users |
| purpose | Allow-listed consent purpose (terms, privacy, mandatory public recovery-contact disclosure, etc.) |
| policy_version | Exact version presented |
| decision | `granted` or `withdrawn` |
| occurred_at | UTC timestamp |
| source | Allow-listed source such as mobile app or web |
| related_tag_id | Nullable FK when recording tag-specific public-contact disclosure acknowledgement |
| metadata | Minimal, non-sensitive audit context |

Append-only history. Do not overwrite prior consent records when a policy version changes. Record mandatory public phone/WhatsApp visibility acknowledgement before tag activation.

### 3.6 pets

| Field | Purpose / rule |
|---|---|
| id | UUID primary key |
| owner_id | FK to users |
| name | Pet name |
| breed | Nullable |
| age_display | Nullable approximate age/display value; do not collect date of birth unless separately approved |
| gender | Nullable |
| coat_colour | Nullable |
| medical_information | Sensitive; private by default |
| care_instructions | Sensitive; private by default |
| temperament | Nullable |
| feeding_warnings | Sensitive; private by default |
| collar_colour | Nullable |
| distinguishing_features | Nullable |
| responds_to_names | Nullable list/text |
| status | Normal, lost or found (exact enum to define) |
| lost_message / recovery_instructions | Owner-approved finder-facing content; only shown according to lost-mode rules |
| created_at, updated_at | UTC timestamps |

Each pet belongs to one owner. Every pet read/update/delete must verify that the authenticated owner owns the pet.

### 3.7 pet_field_visibility

| Field | Purpose / rule |
|---|---|
| id | UUID primary key |
| pet_id | FK to pets |
| field_key | Allow-listed field identifier |
| is_public | Boolean |
| updated_at | UTC timestamp |

Unique constraint: `(pet_id, field_key)`. Sensitive fields default to false. Do not allow arbitrary client-provided field names to become public. The owner's verified primary phone and WhatsApp contact are mandatory public recovery fields. Same-as-phone WhatsApp is an explicit owner assertion, not independent platform verification; a different WhatsApp number requires its own OTP verification. Record public-visibility acknowledgement in `consent_records` before activation. Emergency contacts remain private by default.

### 3.8 pet_emergency_contacts

| Field | Purpose / rule |
|---|---|
| id | UUID primary key |
| pet_id | FK to pets |
| display_name | Contact display name |
| relationship | Optional |
| phone/email | Only the minimum contact details needed |
| visibility | Private by default |
| consent_recorded_at / consent_note | Record the product's consent expectation without pretending this replaces legal review |
| created_at, updated_at | UTC timestamps |

Emergency contacts are third parties' personal data. Limit collection, access and retention. Keep them private in the MVP public projection; do not expose them.

### 3.9 pet_photos

| Field | Purpose / rule |
|---|---|
| id | UUID primary key |
| pet_id | FK to pets |
| object_key | Private S3-compatible storage key |
| content_type | Validated image MIME type |
| byte_size | Enforced size limit |
| is_primary | Boolean; at most one primary photo per pet (partial unique index) |
| created_at | UTC timestamp |

Enforce at most one `is_primary=true` photo per pet with a partial unique index. Uploads use presigned URLs. Validate actual content, not only client MIME headers. Strip EXIF metadata, including GPS, before the object is made available.

### 3.10 tags

| Field | Purpose / rule |
|---|---|
| id | UUID primary key |
| serial_lookup_hmac | HMAC of normalized serial using a versioned key; unique |
| hmac_key_version | Identifies key version for rotation |
| activation_pin_hash | Hash of activation PIN; nullable and cleared after successful one-time claim |
| state | `in_stock`, `sold`, `claimed`, `disabled`, or `revoked`; `revoked` is terminal. Pet assignment is independent in `tag_assignments`. |
| failed_pin_attempts | Counter for activation attempts |
| pin_locked_until | Nullable lockout timestamp |
| pin_consumed_at | Nullable timestamp; set on successful claim |
| created_at, updated_at | UTC timestamps |

Serial: eight random characters from a no-look-alike base32 alphabet plus one check character. Generate with a cryptographically secure random source. Do not store a plaintext serial in ordinary application tables or logs. Factory export is a controlled one-time process; plaintext serial/PIN material must not be retained unnecessarily.

### 3.11 tag_assignments

| Field | Purpose / rule |
|---|---|
| id | UUID primary key |
| tag_id | FK to tags |
| pet_id | FK to pets |
| assigned_at | UTC timestamp |
| unassigned_at | Nullable UTC timestamp |
| assigned_by_user_id | FK to users, where applicable |

Keep assignment history. Enforce at most one active assignment per tag. Claiming and assigning must be transactional and must prevent cross-owner assignment.

### 3.12 tag_claims

| Field | Purpose / rule |
|---|---|
| id | UUID primary key |
| tag_id | FK to tags |
| owner_user_id | FK to users; current claimant/owner |
| claimed_at | UTC timestamp |
| released_at | Nullable; close only through an explicitly authorized, audited release workflow |
| claim_status | `current` or `released` |

Keep ownership history separately from pet assignment. Enforce at most one current claim per tag with a partial unique index. A claimed tag can be unassigned from a pet while remaining owned by the user. Claims and assignment changes are transactional. A released tag returns to a staff-controlled inventory state only through an audited process.

### 3.13 tag_claim_attempts

| Field | Purpose / rule |
|---|---|
| id | UUID primary key |
| tag_id / serial_lookup_hmac | Reference without storing raw serial |
| attempt_result | Success/failure category |
| created_at | UTC timestamp |

Apply lockout after five incorrect PIN attempts. Avoid storing submitted PINs or raw serial values.

### 3.14 finder_sessions

| Field | Purpose / rule |
|---|---|
| id | UUID or opaque identifier |
| tag_id | FK to validated tag |
| token_hash / signed-token identifier | Do not persist bearer token plaintext |
| expires_at | 15 minutes from creation |
| created_at | UTC timestamp |
| consumed_at / revoked_at | Optional lifecycle fields |

A finder session is short-lived and only authorizes the finder workflow for the validated tag. It does not grant owner access.

### 3.15 scan_events

| Field | Purpose / rule |
|---|---|
| id | UUID primary key |
| tag_id | FK to tag |
| pet_id | FK to the pet at scan time; preserve this historical association even if the tag is later reassigned |
| finder_session_id | FK to finder session |
| location_provenance | `gps` or `none` at MVP launch; `ip` disabled |
| coarse_area | Server-derived area representation with radius >= 5 km; no raw coordinates |
| generalized_latitude | Latitude snapped to grid center (~0.05°); raw GPS is immediately discarded |
| generalized_longitude | Longitude snapped to grid center; raw GPS is immediately discarded |
| uncertainty_radius_meters | Radius in meters strictly covering original position and accuracy; minimum 5,000 m |
| location_consent_status | `granted`, `denied` or `not_requested` |
| disclosure_version | Exact disclosure version presented |
| location_consent_at | Nullable UTC timestamp when finder grants or denies location consent; null when not requested |
| ip_hash | Versioned keyed HMAC only when needed for short-lived abuse correlation; no raw IP |
| user_agent_hash | Versioned keyed HMAC only when needed; no raw user-agent if not needed |
| idempotency_key | Used to prevent duplicate event creation |
| created_at | UTC timestamp |

Never persist raw GPS coordinates or raw IP addresses. Do not interpret a scan area as a live location. Owner history exposes only the approved coarse area. Retention is proposed at 12 months pending legal confirmation; owners may delete history sooner.

### 3.16 device_tokens

| Field | Purpose / rule |
|---|---|
| id | UUID primary key |
| user_id | FK to users |
| platform | iOS or Android |
| token | FCM device token; protect as sensitive operational data |
| last_seen_at | UTC timestamp |
| disabled_at | Nullable timestamp |

Unique constraints should prevent duplicate active registration where practical. Remove or disable invalid tokens reported by FCM.

### 3.16 notifications

| Field | Purpose / rule |
|---|---|
| id | UUID primary key |
| owner_id | FK to users (recipient owner) |
| pet_id | FK to pets |
| tag_id | FK to tags |
| scan_event_id | FK to triggering scan event |
| title | Short display title (e.g. "Tag Scanned: Bella") |
| message | Notification body |
| coarse_location | Nullable coarse area string |
| location_shared | Boolean flag indicating whether GPS consent was granted |
| is_read | Boolean read flag (default false) |
| read_at | Nullable UTC timestamp when owner marked read |
| created_at | UTC timestamp |

Index on `(owner_id, is_read, created_at)` for unread-badge counts and fast dashboard polling.

### 3.17 notification_outbox

| Field | Purpose / rule |
|---|---|
| id | UUID primary key |
| user_id | FK to recipient |
| scan_event_id | FK to triggering scan |
| notification_type | Allow-listed event type |
| payload | Minimal payload; avoid sensitive pet data |
| status | Pending, processing, sent, failed |
| attempts | Retry counter |
| next_attempt_at | Backoff scheduling |
| created_at, sent_at | UTC timestamps |

Create outbox records transactionally with the event that triggers them. Retry with bounded exponential backoff and failure tracking. Merge/de-duplicate to at most one push per tag per two minutes.

### 3.18 audit_events

| Field | Purpose / rule |
|---|---|
| id | UUID primary key |
| actor_user_id | Staff/admin actor, nullable for system events |
| action | Allow-listed action name |
| target_type / target_id | Referenced object |
| metadata | Minimal non-sensitive context |
| created_at | UTC timestamp |

Audit staff actions such as tag batch creation, factory export, disable/revoke and administrative changes. Never put secrets, PINs, raw serials or unnecessary personal data in audit metadata.

## 4. Important constraints and indexes

- Unique normalized user email according to account policy.
- Unique `(provider, provider_subject)` for OAuth identities.
- Unique `serial_lookup_hmac` for tags.
- At most one current owner claim per tag and at most one active pet assignment per tag (separate partial unique indexes).
- Foreign keys for all ownership and relationship links.
- Index owner-scoped pet queries (`pets.owner_id`).
- Index tag scan history (`scan_events.tag_id, created_at`).
- Index retention queries (`scan_events.created_at`, notification creation timestamp).
- Index pending outbox work (`status, next_attempt_at`).
- Index session expiry and revocation lookup.
- Use transactions for tag claim/assignment, refresh rotation and scan/outbox creation.

## 5. Privacy and deletion considerations

- Public pet responses must be generated from an explicit allow-list projection.
- Sensitive pet fields, emergency contacts and address are private by default.
- Account deletion must delete or anonymize associated personal data as promised, including object storage and provider tokens. Define any legally required retention exceptions with counsel.
- Scan history can be deleted by the owner sooner than the proposed 12-month automatic retention.
- Retention period and privacy-policy language remain legal-confirmation items.
- Do not claim the schema alone provides compliance; operational controls, consent wording, contracts and legal review are also required.

## 6. Decisions still requiring confirmation

- Whether approximate age display is acceptable as the MVP representation; no DOB by default.
- Confirm whether approximate age display is acceptable; do not collect DOB by default.
- Exact deletion treatment for audit records and legally required records.
- Exact retention schedule after legal review.
- Production object-storage provider and region.
- Key-management provider, rotation cadence and recovery procedure.


## 7. State and verification invariants

- Tag inventory/claim state is separate from pet assignment. `in_stock → sold → claimed`; a claimed tag may have zero or one current pet assignment. Unassigning does not release ownership. `disabled` blocks finder validation but preserves ownership/history. `revoked` is terminal.
- Staff controls sale/inventory corrections; owners cannot self-claim another owner's tag or change inventory state.
- A tag can be claimed only after the owner's primary phone is verified, WhatsApp is separately verified or explicitly confirmed same-as-phone, and the owner acknowledges the mandatory public visibility disclosure.
- A different WhatsApp number is independently OTP-verified. Same-as-phone is recorded as an owner assertion; do not describe it as WhatsApp-platform verification.
- Consent history is append-only. `users.consent_version` is only a current-state convenience field.
- A successful finder validation creates the scan event and notification outbox record immediately with location `not_requested` / provenance `none`. Later consent/location updates the scan event; notification does not depend on location permission.
- `pet_photos` has at most one primary photo per pet. If the primary is deleted, the owner may select another; do not silently infer a new primary unless implementation policy explicitly does so.
