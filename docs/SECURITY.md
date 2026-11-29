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
- **CSRF Defense-in-Depth for Ambient Cookie Authentication:**
  - Standard Bearer token authentication remains immune to ambient browser CSRF (used by API and mobile clients).
  - For browser clients authenticated via ambient cookies (`access_token` and `refresh_token` set with `HttpOnly` and `SameSite=lax`), state-changing requests (`POST`, `PUT`, `PATCH`, `DELETE`) enforce strict Origin and `Sec-Fetch-Site` validation.
  - Cross-site requests (`Sec-Fetch-Site: cross-site`) are blocked immediately with `403 Forbidden`.
  - The request `Origin` (or `Referer` fallback) is validated against trusted origins (the server host, loopback/localhost interfaces). Untrusted external origins are rejected with `403 Forbidden`. CORS origins explicitly disallow `"null"`.

## OAuth Security
- **Strict Anti-Account-Takeover Rule**: Never link accounts solely because provider emails match, even when the provider reports the email as verified. If an unlinked OAuth sign-in arrives with an email matching an existing local password account, the request is rejected with `OAuthAccountCollisionError` and redirected to `/login.html?error=account_exists_link_required&email={email}` requiring password authentication.
- **Explicit Linking with Password Re-Authentication**: Linking an OAuth identity to an existing account via `POST /api/v1/auth/oauth/{provider}/link` requires the user's current password for re-authentication.
- **Provider JWKS & PKCE Verification**: Validates Google/Apple ID-token signatures against official provider JWKS (`googleapis.com/oauth2/v3/certs` and `appleid.apple.com/auth/keys`), and verifies `iss`, `aud`, `exp`, and `nonce`. Google authorization requires S256 PKCE code challenges.
- **Single-Use State & Replay Protection**: OAuth `state` tokens (32-byte cryptographic random) are stored in Redis under `oauth:state:{state}` with a 600s TTL and atomically consumed/deleted on first callback, preventing replay attacks.
- **Dynamic ES256 Apple Client Secrets**: Apple client secrets are generated on-the-fly as short-lived (300s) ES256 JWTs using Apple Developer Team ID, Key ID, and the .p8 private key.
- **Open-Redirect Protection**: Web OAuth callback redirects are validated against `ALLOWED_OAUTH_REDIRECT_ORIGINS` to prevent arbitrary open redirects.
- **Apple Private Relay & First-Sign-In Privacy**: Handles Apple private relay addresses (`@privaterelay.appleid.com`) as verified emails and captures the one-time user name payload sent by Apple on first consent.
- **Rate-Limiting**: Authorize endpoints are rate-limited to 10 requests per IP per 10 minutes (`rl:oauth_auth:ip:{hmac_ip}`).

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
- Primary phone must be OTP-verified before tag activation (enforced at `POST /api/v1/tags/claim`).
- A different WhatsApp number must be separately OTP-verified. If WhatsApp uses the same number, require explicit owner confirmation that it is WhatsApp-enabled; this is not independent WhatsApp-platform verification.
- Store OTP hashes only using keyed HMAC-SHA256 bound to `(challenge_id, user_id, phone, otp)`; enforce single-use, 10-minute expiry, max 5 attempts lockout, and 60-second resend cooldown. Changing a contact clears its verification state and resets `public_disclosure_acknowledged_at` to null, instantly revoking public finder exposure until explicitly re-acknowledged via `/auth/phone/acknowledge-disclosure`.
- Both verified/confirmed recovery contacts (`primary_phone`, `tel_url`, and `whatsapp_url`) are mandatory public fields on validated recovery profiles. The owner must explicitly acknowledge public contact disclosure before tag activation (`public_disclosure_acknowledged=true`), recorded in `users.public_disclosure_acknowledged_at`.
- Never expose emergency contacts, unverified phone numbers, or private owner email addresses in the public finder response.
- Latest scan location retrieval strictly queries the latest scan event, showing coarse area only when GPS was consented, and returning "Location not shared" when denied/unavailable, guaranteeing older locations are never displayed for newer scans.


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

## Notifications, Concurrency Control, and Delivery Webhooks
- In-dashboard persistent notifications are stored transactionally alongside scan events immediately upon valid tag submission.
- Multi-channel transactional outbox queue records pending alert notifications across Email, SMS, and WhatsApp channels.
- Multi-worker instances query the outbox using PostgreSQL row locking with `FOR UPDATE SKIP LOCKED`, guaranteeing that concurrent worker processes never pick up or dispatch duplicate notifications for the same event.
- Channel and Provider Isolation: Failures in an external provider (such as Twilio SMS or Twilio WhatsApp timeouts or rate limits) are isolated; they never fail the caller transaction, nor do they block other channels (Email, in-dashboard alerts).
- Bounded Exponential Backoff: Transient delivery errors trigger backoff retry scheduling with interval `30s * 2^(attempts-1)` up to a hard cap of 5 attempts before terminal failure recording.
- PII Protection in Logs: Recipient phone numbers are strictly masked in logs (e.g., `+15*****2834`). Raw GPS coordinates, exact street addresses, and raw finder IP addresses are never logged or stored.
- Anti-Flooding Throttle: External delivery channels (Email, SMS, WhatsApp) enforce a 2-minute throttling window per tag to prevent notification floods on rapid re-scans, while in-dashboard notifications remain unthrottled to guarantee that the owner always receives every scan alert in the UI.
- **Twilio Webhook Signature Validation**: Incoming status callbacks from Twilio (`POST /api/v1/webhooks/twilio/message-status`) must include a valid `X-Twilio-Signature` HTTP header. The backend validates the HMAC-SHA1 signature of the full authoritative callback URL concatenated with alphabetically sorted POST parameters using the secret `TWILIO_AUTH_TOKEN`. Requests with missing or mismatched signatures are rejected with `403 Forbidden`.
- **Monotonic Status Transitions**: Outbox rows advance through statuses monotonically (`queued` -> `accepted` -> `sending` -> `sent` -> `delivered` -> `read`). Late or out-of-order webhook callbacks cannot downgrade a terminal or higher-ranking status (e.g. `delivered` will never be reverted to `sent`). `delivered_at` is timestamped upon reaching `delivered` or `read`.
- **India TRAI / DLT Regulatory Compliance for SMS**:
  - Domestic SMS traffic terminating in India (+91) is strictly regulated under the Telecom Commercial Communications Customer Preference Regulations (TCCCPR, 2018).
  - Production SMS requires Principal Entity (PE) registration on an approved Indian telecom DLT portal (e.g., Jio, Airtel, Vodafone Idea, BSNL).
  - Senders must obtain an approved 6-character Alpha Header (Sender ID), e.g., `FURRVR`.
  - Transactional alert content templates must be registered and approved with exact variable placeholders (`{#var#}`).
  - In the Twilio Console, the registered Principal Entity ID (PE ID) and approved Content Template ID must be associated with the Twilio Messaging Service SID (`TWILIO_MESSAGING_SERVICE_SID`).
  - Messages sent without valid DLT bindings or via international long-distance (ILDO) routes face severe carrier blocking, telco filtering, or high per-message surcharges.
- **WhatsApp Meta Business Messaging Policy**:
  - Outbound alerts initiated by the business outside a 24-hour customer service window cannot use arbitrary free-form text.
  - Alerts must use pre-approved Meta HSM Content Templates (`TWILIO_WHATSAPP_CONTENT_SID`) with positional template variables (`content_variables={"1": pet_name, "2": scan_time, "3": dashboard_url}`).
  - Owners must grant explicit, independent opt-in (`whatsapp_alerts_enabled=true`) for automated scan alerts, separate from their consent to display WhatsApp contact links to finders.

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
