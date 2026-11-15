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

### Common error envelope
```json
{
  "error": "ERR_CODE",
  "message": "Human-readable description",
  "details": null,
  "request_id": "opaque-request-id"
}
```
Use stable error codes. Do not disclose whether a serial exists, is unassigned, disabled or revoked. Unknown, disabled, unassigned and revoked serials receive the same neutral finder response and similar processing time.

Common status classes: `400` malformed input, `401` missing/invalid authentication, `403` insufficient permission, `404` owner-scoped resource absent, `409` state/conflict, `422` validation failure, `429` rate limit, `503` required security dependency unavailable. Do not return internal exception text.

### Idempotency and pagination
- State-changing requests that may be retried accept an `Idempotency-Key`; persist and scope it to actor and operation.
- List endpoints use cursor pagination with bounded page size.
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
| `GET /account` | Owner | Return authenticated owner's account profile and contact verification state. |
| `PATCH /account` | Owner | Update permitted account fields; changing a contact immediately clears its previous verification status. |
| `POST /account/export` | Owner | Create an authenticated export job; return job identifier/status, not an unbounded synchronous dump. |
| `GET /account/export/{export_id}` | Owner | Fetch completed export through a short-lived authorized download. |
| `DELETE /account` | Owner + fresh re-authentication | Start real account deletion; revoke sessions and provider tokens, delete/anonymize data and objects according to approved legal exceptions. |

## 3. Phone and WhatsApp verification

Both the primary phone and WhatsApp contact are mandatory public recovery fields on every validated recovery profile. They must be verified and the owner must acknowledge their public visibility before tag activation.

| Method and path | Auth | Purpose / contract |
|---|---|---|
| `POST /account/contacts/phone/challenges` | Owner | Start SMS OTP challenge for primary phone. Input: E.164 phone number. |
| `POST /account/contacts/phone/verify` | Owner | Verify OTP; set `phone_verified_at` for the exact current number. |
| `POST /account/contacts/whatsapp/challenges` | Owner | Start OTP challenge when WhatsApp number differs from primary phone. |
| `POST /account/contacts/whatsapp/verify` | Owner | Verify the separate WhatsApp number by OTP. |
| `POST /account/contacts/whatsapp/same-as-phone/confirm` | Owner | Explicitly confirm the verified primary phone is also the owner's WhatsApp-enabled number. This is a user assertion, not independent WhatsApp-platform verification. |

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
| `GET /pets` | Owner | List only the authenticated owner's pets. |
| `POST /pets` | Owner | Create pet; validate allow-listed fields. |
| `GET /pets/{pet_id}` | Owner | Read an owned pet and its private owner view. |
| `PATCH /pets/{pet_id}` | Owner | Update owned pet fields; never allow owner_id changes. |
| `DELETE /pets/{pet_id}` | Owner | Delete/archive according to tag/scan referential rules; no silent deletion of historical scan association. |
| `GET /pets/{pet_id}/visibility` | Owner | Return supported visibility keys and values. |
| `PUT /pets/{pet_id}/visibility` | Owner | Replace/update only allow-listed eligible fields. Mandatory phone/WhatsApp contacts cannot be hidden. Sensitive fields default private. |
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
| `POST /finder/validate` | Anonymous + valid Turnstile | Input: printed serial, Turnstile token, idempotency key. Validate format/check character before DB lookup; apply rate limits. On success create 15-minute finder session, scan event with `location_consent_status=not_requested` and `location_provenance=none`, and notification outbox record in the same transaction. Return session token and allow-listed public recovery profile. |
| `POST /finder/sessions/{session_id}/location-consent` | Finder session | Record disclosure version and `granted` or `denied`. If granted, accept browser coordinates once, snap server-side to coarse area radius >=5 km, discard raw coordinates immediately. If denied, keep provenance `none`. |
| `GET /finder/sessions/{session_id}/profile` | Finder session | Return current authorized allow-list recovery profile, mandatory verified primary phone and WhatsApp contact, no private fields. |
| `GET /scans` | Owner | Cursor-paginated scan history for authenticated owner's pets/tags only; show coarse area and timestamp, never live tracking. |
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
| `POST /devices` | Owner | Register FCM device token and platform. |
| `DELETE /devices/{device_id}` | Owner | Remove own device token. |
| `GET /notifications` | Owner | List own notification history, cursor-paginated. |
| `PATCH /notifications/{notification_id}/read` | Owner | Mark own notification read. |
| `PATCH /account/notification-preferences` | Owner | Update supported preferences without disabling mandatory security/recovery events unless product policy explicitly permits. |

Notification intent is written to an outbox in the same transaction as successful scan validation. Delivery uses bounded retry/backoff and failure tracking. At most one push per tag per two minutes; merge updates in that window. A successful scan notification is queued regardless of location permission.

## 8. OAuth and account linking

1. Mobile client uses provider authorization-code flow with PKCE, cryptographically random `state`, and one-time `nonce`. A dedicated authenticated linking endpoint completes account linking after fresh re-authentication and explicit confirmation.
2. Backend validates code/token material, JWKS signature, `iss`, `aud`, `exp`, `nonce`, expected client/application and single-use state/nonce lifecycle.
3. First sign-in creates a pending account; 18+ confirmation, required consent and email/contact requirements must be completed before activation.
4. If provider identity/email may correspond to an existing account, never silently link. Linking requires an authenticated existing account, fresh re-authentication where appropriate, and explicit user confirmation.
5. A provider's verified email claim alone never authorizes account linking.
6. Handle Apple private relay. Trigger Apple token revocation on account deletion where applicable.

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
