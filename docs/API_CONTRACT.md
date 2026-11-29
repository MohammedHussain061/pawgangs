# Furever Backend API Contract

**Status:** Phase 0 contract baseline. Payload examples are representative; exact Pydantic schemas and SQL details are implemented and tested in the approved phase. All routes use `/api/v1`, HTTPS, JSON unless noted, and UUIDs for internal resource identifiers.

## 1. Common conventions

### Authentication and authorization
- Owner routes require `Authorization: Bearer <access_token>`.
- Staff/admin routes require an authenticated staff/admin role. Owners cannot self-promote.
- Finder routes are anonymous and use `Authorization: Bearer <finder_session_token>` with the short-lived, opaque/signed finder-session token returned by successful serial validation. The token expires after 15 minutes and is scoped to that validated tag.
- Every owner-owned resource is checked against the authenticated owner in the service layer. Never trust an `owner_id` supplied by the client.
- Admin inventory routes must be separately authorized and audited.
- Private responses use `Cache-Control: no-store`.

### Common error envelope (RFC 9457 Problem Details)
All error responses strictly follow the RFC 9457 `application/problem+json` standard:
```json
{
  "type": "https://errors.furever.pet/problems/not-found",
  "title": "Not Found",
  "status": 404,
  "detail": "Pet profile not found",
  "instance": "/api/v1/pets/00000000-0000-0000-0000-000000000000",
  "request_id": "c1f7b09e-7164-47b2-b43e-f24f8d689531",
  "errors": null
}
```
For `422 Unprocessable Content` validation errors, an `errors` array provides granular field-level failure details:
```json
{
  "type": "https://errors.furever.pet/problems/unprocessable-content",
  "title": "Unprocessable Content",
  "status": 422,
  "detail": "Request validation failed: Field required",
  "instance": "/api/v1/auth/login",
  "request_id": "c1f7b09e-7164-47b2-b43e-f24f8d689531",
  "errors": [
    {
      "loc": ["body", "password"],
      "msg": "Field required",
      "type": "missing"
    }
  ]
}
```
Use stable problem type URIs. Do not disclose whether a serial exists, is unassigned, disabled or revoked. Unknown, disabled, unassigned and revoked serials receive the same neutral finder response and constant-time processing.

Common status classes: `400` malformed input, `401` missing/invalid/revoked authentication, `403` insufficient permission or suspended account, `404` owner-scoped resource absent, `409` state/conflict, `422` validation failure, `429` rate limit, `503` required security dependency unavailable. Do not return internal exception text or stack traces.

### Idempotency and pagination
- State-changing requests that may be retried accept an `Idempotency-Key`; persist and scope it to actor and operation.
- List endpoints (`GET /pets`, `GET /scans`, `GET /notifications`) support limit/offset pagination with bounded page sizes (`limit` defaults to 50, maximum 100; `offset` defaults to 0).
- Timestamps are ISO-8601 UTC.
- Never return secrets, raw OTPs, activation PINs, raw serials after the claim flow, raw GPS, raw IP, or provider access tokens.

## 2. Authentication and account

| Method and path | Auth | Purpose / contract |
|---|---|---|
| `POST /auth/register` | Anonymous | Create pending owner account. Input: email, password, `is_adult_confirmed=true`, current consent version. Does not activate until required email/adult/consent checks pass. |
| `POST /auth/email/verification-challenges` | Anonymous / pending account | Send email verification challenge; response reveals no account enumeration. |
| `POST /auth/email/verify` | Anonymous | Consume single-use email token; set `email_verified_at`. |
| `POST /auth/login` | Anonymous | Verify credentials; issue 15-minute access token and rotating 30-day refresh token. |
| `POST /auth/oauth/google` | Anonymous | Exchange/verify authorization-code flow material; validate signature/JWKS, issuer, audience, expiry, nonce, PKCE and expected client. |
| `POST /auth/oauth/apple` | Anonymous | Same validation requirements; handle Apple private relay and first-sign-in name/email. |
| `POST /auth/oauth/{provider}/link` | Authenticated existing owner + fresh re-authentication | Explicitly link a validated provider identity only after confirmation; provider email match alone is never sufficient. |
| `POST /auth/refresh` | Refresh token | Rotate refresh token transactionally. Reuse of a rotated token revokes its token family/session and requires re-authentication. |
| `POST /auth/logout` | Authenticated | Revoke current refresh session; optional all-session revocation only through an explicit parameter/route. |
| `POST /auth/password/reset-challenges` | Anonymous | Request password-reset email; generic response prevents account enumeration. |
| `POST /auth/password/reset` | Anonymous | Consume single-use reset token and set new Argon2id password. |
| `GET /auth/me` | Owner | Return authenticated owner's profile, including `has_password`, `phone_number`, `is_whatsapp_enabled`, `public_disclosure_acknowledged_at`, and `linked_providers`. |
| `PATCH /auth/me` | Owner | Update permitted owner account settings (e.g. `is_whatsapp_enabled`). |
| `POST /auth/password/change` | Owner | Authenticated password change with Argon2id; validates complexity and revokes all other concurrent sessions. |
| `DELETE /auth/oauth/{provider}` | Owner | Safely unlink OAuth provider identity; blocks unlinking if provider is the sole authentication method. |
| `POST /auth/sessions/logout-all` | Owner | Global session revocation; revokes all refresh sessions in DB, blacklists active SIDs in Redis, and clears cookies. |
| `POST /auth/web/logout-all` | Owner (Web cookie) | Web alias for global session revocation and cookie clearance. |
| `GET /account` | Owner | Return authenticated owner's account profile and contact verification state. |
| `PATCH /account` | Owner | Update permitted account fields; changing a contact immediately clears its previous verification status. |
| `POST /auth/web/login` | Anonymous | Authenticate owner and set secure HttpOnly `access_token` and `refresh_token` cookies for browser sessions. |

## 2.1 Public website routes and client configuration

| Method and path | Auth | Purpose / contract |
|---|---|---|
| `GET /` | Anonymous | Serve landing / sign-in interface (`index.html`). |
| `GET /login`, `/login.html` | Anonymous | Serve owner sign-in webpage (`login.html`). |
| `GET /settings`, `/settings.html` | Owner (Web cookie / Bearer) | Serve interactive owner account settings webpage (`settings.html`). |
| `GET /found`, `/found.html` | Anonymous | Serve universal public finder interface (`found.html`) for QR/NFC tag scans. |
| `GET /dashboard`, `/dashboard.html` | Owner (Web cookie / Bearer) | Serve interactive pet recovery owner dashboard (`dashboard.html`). |
| `GET /config/maps` | Anonymous | Return safe browser-side Google Maps client configuration (`maps_browser_key`) without exposing server geocoding keys or backend secrets. |
| `POST /account/export` | Owner | Create an authenticated export job; return job identifier/status, not an unbounded synchronous dump. |
| `GET /account/export/{export_id}` | Owner | Fetch completed export through a short-lived authorized download. |
| `DELETE /account` | Owner + fresh re-authentication | Start real account deletion; revoke sessions and provider tokens, delete/anonymize data and objects according to approved legal exceptions. |

## 3. Phone and WhatsApp verification

Both the primary phone and WhatsApp contact are mandatory public recovery fields on every validated recovery profile. They must be verified and the owner must acknowledge their public visibility before tag activation.

| Method and path | Auth | Purpose / contract |
|---|---|---|
| `POST /auth/phone/challenge` | Owner | Start SMS OTP challenge for primary phone. Input: E.164 phone number, `is_whatsapp_enabled` flag (must be true). Enforces 60s cooldown and rate limits. |
| `POST /auth/phone/verify` | Owner | Verify 6-digit OTP; sets `phone_verified_at`, binds recovery phone to owner account, and resets prior public disclosure consent. |
| `POST /auth/phone/resend` | Owner | Resend fresh OTP subject to 60s cooldown. |
| `POST /auth/phone/acknowledge-disclosure` | Owner | Acknowledge public display consent for verified phone & WhatsApp contacts; sets `public_disclosure_acknowledged_at`. Required before contacts appear on finder profile. |
| `POST /tags/claim` | Owner | Claim physical tag. Requires verified primary phone and mandatory explicit `public_disclosure_acknowledged=true`. |
| `GET /finder/{serial}` | Anonymous | Public finder lookup. On valid serial, immediately creates a persistent `ScanEvent`, an in-dashboard owner notification, and transactional outbox jobs for Email, SMS, and WhatsApp (subject to 2-minute throttling window). Returns `scan_id` and allow-listed public recovery profile including verified owner's `primary_phone`, `tel_url`, and `whatsapp_url`. |
| `POST /finder/{serial}/scan` | Anonymous | Record finder location consent. Accepts optional `scan_id` returned by `GET /finder/{serial}`. If `scan_id` is provided, updates the existing scan event with generalized coordinates (>= 5 km coarse area) and updates the in-dashboard notification without creating duplicate rows. If consent is denied, retains scan event with `location_provenance=none`. |


Challenge rules:
- Store only a keyed HMAC of challenge ID + OTP using a server secret; compare in constant time and never store plaintext.
- OTP is single-use, short-lived (10 minutes proposed), limited attempts (5 proposed), with resend cooldown (60 seconds proposed) and per-account/per-destination/IP throttles.
- Expired, consumed or over-attempt challenges fail generically.
- A new challenge invalidates prior active challenges for the same purpose/destination.
- Changing a number clears its verification timestamp and any prior same-as-phone WhatsApp confirmation.
- SMS provider is not selected. Implement a provider-neutral adapter; production provider, delivery cost and sender registration require client approval. Do not silently select or incur charges.

## 4. Pets, privacy and photos

| Method and path | Auth | Purpose / contract |
|---|---|---|
| `GET /pets` | Owner | List only the authenticated owner's pets. Supports `limit` (default 50, max 100) and `offset` (default 0). |
| `POST /pets` | Owner | Create pet; validate allow-listed fields. |
| `GET /pets/{pet_id}` | Owner | Read an owned pet and its private owner view. |
| `GET /pets/{pet_id}/last-scan` | Owner | Read detailed latest scan geospatial data for map rendering with Google Maps Circle overlay (generalized coordinates, uncertainty radius >= 5,000 m). Explicitly returns location_unavailable=true when location denied. |
| `PATCH /pets/{pet_id}` | Owner | Update owned pet fields; never allow owner_id changes. |
| `DELETE /pets/{pet_id}` | Owner | Delete/archive according to tag/scan referential rules; no silent deletion of historical scan association. |
| `GET /pets/{pet_id}/visibility` | Owner | Return supported visibility keys and values. |
| `PUT /pets/{pet_id}/visibility` | Owner | Replace/update only allow-listed eligible fields. Mandatory phone/WhatsApp contacts cannot be hidden. Sensitive fields default private. |
| `POST /pets/{pet_id}/photo` | Owner | Upload avatar image (max 5MB; validated JPEG/PNG/WEBP magic bytes). Stores in asset storage. |
| `POST /pets/{pet_id}/photo/presigned-url` | Owner | Generate presigned upload URL for direct client-to-storage upload (S3/MinIO/Local). |
| `POST /pets/{pet_id}/photos/upload-intents` | Owner | Create short-lived presigned upload intent for validated size/type. |
| `POST /pets/{pet_id}/photos/{photo_id}/complete` | Owner | Verify uploaded object, inspect actual content, strip EXIF before making available. |
| `GET /pets/{pet_id}/photos` | Owner | List owned pet photos and primary-photo state. |
| `PATCH /pets/{pet_id}/photos/{photo_id}` | Owner | Set/unset primary photo; enforce at most one primary photo per pet transactionally. |
| `DELETE /pets/{pet_id}/photos/{photo_id}` | Owner | Delete photo object and metadata; choose a new primary photo or leave none. |

Pet fields include the PRD fields. The age representation (approximate age versus date of birth) remains an explicit product decision; do not collect date of birth by default. Public responses use a separate explicit allow-list projection, never a serialized ORM model.

## 5. Tags and assignment

| Method and path | Auth | Purpose / contract |
|---|---|---|
| `GET /tags` | Owner | List tags claimed by the authenticated owner and current assignment. |
| `POST /tags/claim` | Owner | Claim using serial + activation PIN. Requires verified primary phone, verified/confirmed WhatsApp contact, 18+ confirmation and acknowledgement of mandatory public contact visibility. |
| `POST /tags/{tag_id}/assignments` | Owner | Assign an owned claimed tag to one of the same owner's pets. |
| `DELETE /tags/{tag_id}/assignments/current` | Owner | Unassign current pet; preserve assignment history. Tag remains claimed by the owner. |
| `POST /tags/{tag_id}/disable` | Owner | Disable an owned tag; finder cannot resolve it. |
| `POST /tags/{tag_id}/revoke` | Owner with confirmation | Permanently revoke an owned tag; terminal state, cannot be reactivated through owner APIs. |
| `POST /admin/tags/batches` | Staff/admin | Generate inventory batch using CSPRNG serials and per-tag activation PINs. Audit action. |
| `POST /admin/tags/batches/{batch_id}/factory-export` | Staff/admin | One-time protected export of serial/PIN material; require re-authentication, audit, no server-side plaintext retention beyond controlled generation/export. |
| `PATCH /admin/tags/{tag_id}/inventory-state` | Staff/admin | Record sale/stock corrections with reason and audit event. |
| `POST /admin/tags/{tag_id}/disable` | Staff/admin | Administrative disable with reason and audit event. |
| `POST /admin/tags/{tag_id}/revoke` | Staff/admin | Administrative terminal revoke with reason and audit event. |

Tag ownership and pet assignment are separate:
- `in_stock → sold → claimed` is inventory/claim progression. Staff records sale; owner claims a sold tag using serial + PIN. A deployment may allow an explicitly configured direct-to-customer claim from `in_stock` only if the commercial fulfilment process requires it; default is sold-before-claim.
- `claimed` means owned by a user and may have no pet assignment.
- Assignment is a separate history relation: zero or one current pet per tag. Reassignment closes the previous row and creates a new row in one transaction.
- `disabled` blocks finder use but preserves owner/history; authorized owner/staff may re-enable only if policy permits and action is audited.
- `revoked` is terminal and cannot be reactivated.
- Finder-valid requires claimed tag + current assignment + non-disabled/non-revoked state.
- Every transition checks actor authorization, expected prior state and concurrency; record actor/time/reason.

## 6. Finder, scans and location

| Method and path | Auth | Purpose / contract |
|---|---|---|
| `POST /finder/{serial}/resolve` | Anonymous | Explicit mutative finder resolution. Input: printed serial. Validates serial, immediately registers persistent scan event, dispatches multi-channel alerts (SMS, WhatsApp, email, dashboard) to owner, and returns approved public recovery profile with `scan_id`. Rate limited per IP. |
| `GET /finder/{serial}` | Anonymous | Read-only / idempotent public profile query. Supports `?immediate_scan=false` for read-only lookups. Rate limited per IP. |
| `POST /finder/{serial}/scan` | Anonymous | Decoupled coarse location update. Accepts browser location only when consent is granted (`location_consent='granted'`); snaps server-side to >=5,000m uncertainty circle. Never persists raw GPS or raw IP. Updates the existing scan in-place. |
| `GET /scans` | Owner | Scan history for authenticated owner's pets/tags only. Supports `limit` (default 50, max 100) and `offset` (default 0). |
| `GET /scans/{scan_id}` | Owner | Read one owned scan event after object-level authorization. |
| `DELETE /scans/{scan_id}` | Owner | Delete owner's scan-history record where allowed; preserve only legally approved minimal records if required and disclosed. |

Location rules:
- Display the location disclosure before requesting geolocation.
- Consent values: `granted`, `denied`, `not_requested`; record disclosure version and timestamp.
- No raw GPS or raw IP persistence. IP-based location fallback is disabled.
- A successful serial validation creates the scan and owner notification even if location is denied or never requested. The location-consent endpoint records the later choice and, only when granted, accepts a one-time location update.
- Location is historical coarse scan area, not live pet tracking.

## 7. Notifications and devices

| Method and path | Auth | Purpose / contract |
|---|---|---|
| `GET /notifications` | Owner | List own in-dashboard notification history, ordered newest to oldest. Includes `delivery_channels` array showing status per external channel (email, sms, whatsapp). |
| `GET /notifications/unread-count` | Owner | Return integer count of unread notifications for dashboard polling/badge. |
| `PATCH /notifications/{notification_id}/read` | Owner | Mark own notification as read with ownership verification. |
| `POST /notifications/{notification_id}/read` | Owner | Mark own notification as read (POST compatibility). |
| `POST /webhooks/twilio/message-status` | Twilio Webhook (HMAC-SHA1 Signature) | Ingest asynchronous delivery status updates for SMS and WhatsApp dispatches (`queued`, `sent`, `delivered`, `undelivered`, `failed`, `read`). Enforces monotonic state transitions and sets `delivered_at`. |
| `POST /devices` | Owner | Register FCM device token and platform (mobile phase). |
| `DELETE /devices/{device_id}` | Owner | Remove own device token. |
| `PATCH /account/notification-preferences` | Owner | Update supported preferences without disabling mandatory security/recovery events unless product policy explicitly permits. |

Notification intent is written to an outbox in the same transaction as successful scan validation.
- **Delivery Channels**:
  - `email`: Delivered via SendGrid adapter (or logging provider in dev). Always queued for registered owner email.
  - `sms`: Delivered via Twilio SMS REST API (or logging provider in dev) ONLY if owner has verified `primary_phone` AND explicitly opted in (`sms_alerts_enabled=true`).
  - `whatsapp`: Delivered via Twilio WhatsApp API (or logging provider in dev) ONLY if owner has verified phone, `is_whatsapp_enabled=true`, AND explicitly opted in (`whatsapp_alerts_enabled=true`). Dispatches outside 24-hr customer service window use pre-approved Content Templates (`ContentSid` + `ContentVariables`).
- **Worker Concurrency & Reliability**: PostgreSQL `SELECT ... FOR UPDATE SKIP LOCKED` guarantees exactly-once dispatch claim across concurrent worker processes.
- **Provider Isolation & Backoff**: Errors in external SMS or WhatsApp calls never fail the scan transaction or block other channels. Bounded exponential backoff: `30s * 2^(attempts-1)` capped at 5 attempts.
- **Anti-Flood Throttling**: At most one external notification per tag per two-minute window; rapid re-scans are throttled while in-dashboard notifications remain immediately visible.
- **Provider Status Tracking & Webhooks**: On successful dispatch, provider message SID (e.g., `SM...` or `MM...`) is indexed in `notification_outbox.provider_message_id`. Status callbacks from Twilio are signed with `X-Twilio-Signature` and advance delivery status monotonically to `delivered` (recording `delivered_at`).

## 8. OAuth and account linking

1. **Authorization Code Flow with PKCE**:
   - Google: Authorization Code with PKCE (`code_challenge_method=S256`), cryptographically random single-use `state` (32 bytes), and one-time `nonce` (32 bytes) stored in Redis with 600s TTL.
   - Apple: Sign in with Apple using `response_mode=form_post` and ES256 client secret JWTs dynamically signed using the Apple Developer .p8 private key.
2. **Endpoints**:
   - `GET /api/v1/auth/oauth/google/authorize`: Redirects browser to Google consent screen.
   - `GET /api/v1/auth/oauth/google/callback`: Consumes single-use state, exchanges code with PKCE verifier, validates Google JWKS signature, audience, issuer, and nonce; issues HttpOnly cookies and redirects to `/dashboard.html`.
   - `GET /api/v1/auth/oauth/apple/authorize`: Redirects browser to Apple consent screen.
   - `POST /api/v1/auth/oauth/apple/callback`: Receives Apple `form_post`, validates state and Apple JWKS signature; handles Apple private relay (`@privaterelay.appleid.com`) and first-consent user payload.
   - `POST /api/v1/auth/oauth/google`: Direct API endpoint returning `TokenResponse` for API clients.
   - `POST /api/v1/auth/oauth/apple`: Direct API endpoint returning `TokenResponse` for API clients.
   - `POST /api/v1/auth/oauth/{provider}/link`: Dedicated authenticated linking endpoint requiring password re-authentication before linking.
   - `GET /api/v1/auth/oauth/identities`: Returns all linked provider identities for the authenticated account.
3. **Anti-Account-Takeover Collision Protection**:
   - If an OAuth identity is not yet linked, but the email matches an existing local user account, automatic linking is **strictly prohibited**.
   - The user is redirected to `/login.html?error=account_exists_link_required&email={email}` and must authenticate with their password before explicit linking.
4. **Database Table**:
   - `oauth_identities`: stores `(id, user_id, provider, provider_subject, email, email_verified, created_at, updated_at)`.
   - Unique constraints on `(provider, provider_subject)` and `(user_id, provider)`.
5. **Token Revocation & Apple Private Relay**:
   - Apple private relay emails are accepted and marked verified. Token revocation triggers on account deletion where applicable.

## 9. Security and operational invariants

- Access token lifetime 15 minutes; refresh token lifetime 30 days proposed; refresh rotation and family reuse detection are mandatory.
- Activation PIN stored with Argon2id or another reviewed password-hash scheme; lock after 5 incorrect attempts.
- Finder limits: 5 serial attempts per IP per 10 minutes; 20 per IP per day; require Turnstile after 3 failed serial attempts; temporary device lock after 10 failures per device per hour; alert when wrong-serial rate reaches 3× established baseline. Redis failure fails closed.
- Auth/OAuth/contact OTP endpoints have separate configurable rate limits; exact production values are set and tested before release.
- Turnstile is bot verification, not a WAF. WAF/rules are a separate edge control.
- All private data responses use `Cache-Control: no-store`; strict CORS; TLS; request IDs; no secrets/PII in logs.
- Use transactions for claims, assignments, refresh rotation, scan/outbox creation and primary-photo selection.
- Never return raw serial, PIN, OTP, raw GPS, raw IP, password hash, refresh token hash or provider credentials.

## 10. Items intentionally unresolved

- SMS/email delivery provider, sender registration and recurring cost: provider-neutral adapter until client approval.
- Final OAuth credentials, callback URLs and app identifiers: supplied/configured during integration.
- Production hosting, object storage provider/region, budget and taxes: client approval required.
- Retention period, privacy notice, deletion exceptions and legal wording: legal confirmation required; no automatic expiry job until approved.
- Pet age representation: prefer approximate age; client/product confirmation required.
- Exact account-deletion handling for legally required records: legal confirmation required.
