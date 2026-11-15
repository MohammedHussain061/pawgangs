# Furever Backend Security Document

## Threat Model
- **Authentication bypass:** OAuth token forgery, JWT signing-key compromise, refresh-token replay.
- **Data exposure:** Pet profiles, emergency contacts, contact details and location data.
- **Abuse:** Serial enumeration, brute-force tag validation/claim attempts, notification spam and OTP abuse.
- **Account takeover:** Credential stuffing, password-reset abuse, contact-number takeover and OAuth identity confusion.
- **Privacy violations:** Location tracking, IP address exposure, public-contact disclosure failures and unauthorized object access.

## Authentication Security
- Passwords use Argon2id.
- Access JWT lifetime: 15 minutes. Refresh token lifetime: 30 days proposed; rotate on every valid refresh.
- Store refresh-token hashes only. Reuse of a rotated token revokes the affected token family/session and requires re-authentication.
- Require 18+ confirmation and the current consent version before owner-account activation. Finders remain anonymous.
- Account deletion revokes sessions and provider tokens where supported; legally required retention exceptions remain subject to legal approval.

## OAuth Security
- Validate provider ID-token signature using provider JWKS and validate `iss`, `aud`, `exp`, `nonce`, expected client and single-use authorization state/nonce/PKCE lifecycle.
- A provider's verified email claim alone NEVER authorizes account linking.
- Linking requires an authenticated existing account, fresh re-authentication where appropriate, and explicit user confirmation.
- Rate-limit OAuth endpoints; reject replayed authorization material.
- Handle Apple private relay and revoke Apple tokens on account deletion where applicable.

## Finder and Tag Abuse Controls
- Finder serial attempts: maximum 5 per IP per 10 minutes and 20 per IP per day.
- Require Cloudflare Turnstile after 3 failed serial attempts.
- Temporarily lock a device after 10 failed serial attempts per device per hour.
- Alert when the wrong-serial rate reaches 3× the established baseline; baseline and alert window must be defined in monitoring configuration before release.
- Redis-backed limits fail closed if Redis is unavailable; do not bypass limits during outage.
- Validate serial format and check character before database lookup. Return neutral, similar-timing responses for unknown, disabled, unassigned and revoked serials.
- Activation PIN: lock after 5 incorrect attempts; never log submitted PINs.
- Contact OTPs: proposed 10-minute expiry, maximum 5 attempts, 60-second resend cooldown, plus per-account/destination/IP throttles. Provider and production limits must be confirmed before release.
- Turnstile is bot verification, not a Web Application Firewall. Configure WAF/edge rules separately if selected.

## Contact Verification and Public Disclosure
- Primary phone must be OTP-verified before tag activation.
- A different WhatsApp number must be separately OTP-verified. If WhatsApp uses the same number, require explicit owner confirmation that it is WhatsApp-enabled; this is not independent WhatsApp-platform verification.
- Store OTP hashes only; enforce single-use, expiry, attempt and resend limits. Changing a contact clears its verification state.
- Both verified/confirmed recovery contacts are mandatory public fields on validated recovery profiles. Show a clear disclosure and record its version, timestamp and owner acknowledgement before tag activation.
- Never expose emergency contacts in the MVP public finder response.

## Data Protection
- Browser geolocation only after explicit disclosure and consent. Coarse area radius must be at least 5 km.
- IP-based location fallback is disabled at MVP launch. If GPS is declined or not requested, location provenance is `none`.
- Never persist raw GPS coordinates or raw IP addresses. Use versioned keyed HMAC only for short-lived abuse correlation where necessary; define a short retention period and key rotation.
- Medical/care details, emergency contacts and address are private by default.
- Use explicit allow-list public projections and `Cache-Control: no-store` for private responses.
- Validate uploaded file content and size; strip EXIF/GPS metadata before storage.
- Logs contain no passwords, tokens, OTPs, activation PINs, raw serials, raw location or unnecessary personal data.

## Key Management
- Tag serial lookup uses a keyed HMAC with key versioning and documented rotation.
- Store secrets in the approved provider secret manager or protected environment configuration; never commit keys.
- Limit key access to the application/runtime identity. Document rotation and recovery before production.

## Retention and Deletion
- Scan/notification retention of 12 months is proposed and pending legal confirmation. Owners may delete scan history sooner.
- Do not implement or enable automatic expiry/retention scheduler until the period, deletion rules and legal exceptions are confirmed and approved.
- Account deletion must remove/anonymize personal data and stored objects as promised, revoke sessions/provider tokens, and preserve only legally approved exceptions. Define those exceptions with counsel.
- Data export is an authenticated JSON export.

## Incident Response
- On key compromise, rotate affected keys and invalidate impacted sessions/tokens.
- Maintain a documented incident triage, containment, notification and recovery runbook. Legal notification obligations require counsel review.
- Abuse response may escalate rate limits, temporary blocks and account suspension with audit records.

## Compliance and Open Legal Items
- India DPDP Act is relevant to India operations; obtain qualified legal review for notices, consent, retention and deletion.
- GDPR applicability depends on whether EU users are targeted/served; obtain legal advice.
- Owners confirm they are 18 or older; no COPPA 13+ parental-consent flow is in MVP.
- Confirm retention period, privacy wording, account-deletion exceptions, data residency and contact-verification disclosures before production.
