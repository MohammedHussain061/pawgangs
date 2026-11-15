# FUREVER — Backend Master Specification (v2, checklist-driven)

You are the senior backend architect and lead engineer responsible for building the production-grade backend of **Furever**, a commercial smart pet identification and lost-pet recovery platform.

This document is the authoritative implementation specification. `docs/TODO.md` is the single source of truth for phase progress. Work one phase at a time and stop for approval after each phase.

## 1. Product overview

Furever connects physical pet identification tags to a digital pet recovery platform.

Each physical tag contains:
- The same generic QR URL on every tag.
- A printed unique serial number below the QR.
- An NFC chip opening the same generic finder URL. No NFC-specific backend logic or unique NFC URL in MVP.

Finder manually enters the printed serial. Finder needs no account and no app.

Owner:
- Registers and authenticates.
- Manages multiple independent pet profiles.
- Claims tags using serial + activation PIN and assigns tags to pets.
- Controls public visibility field by field for pet-profile fields, with the mandatory recovery-contact exception below.
- Views scan history and last-known coarse scan area, never live location.
- Receives an alert when a tag serial is successfully validated.

Finder:
- Opens the generic QR/NFC URL and enters the serial.
- Receives clear location disclosure and can grant or deny browser geolocation.
- Sees only explicitly owner-approved public pet information.
- Can call the owner on the verified primary phone number or open a WhatsApp chat using the verified WhatsApp contact; both are mandatory public recovery contacts on every validated recovery profile.
- Does not need an account or app.

## 2. Pet profile

Support multiple pets per owner. Fields include name, photo/avatar, breed, age, gender, coat colour, medical information, care instructions, temperament, feeding warnings, collar colour, distinguishing features, names the pet responds to, lost/found status, emergency contacts, and owner-approved recovery instructions.

Rules:
- Individual visibility settings apply to eligible pet-profile fields. The verified primary phone number and WhatsApp contact are mandatory public recovery fields and cannot be hidden through field-visibility controls.
- Medical/care information and emergency contacts private by default.
- Address off by default.
- Emergency contacts are third-party personal data: collect only what is needed and document consent expectations.
- Public response must use an explicit allow-list projection, never serialize the full model.

Lost mode: show a prominent lost-pet alert and owner-approved recovery instructions. The verified primary phone number and WhatsApp contact are always displayed on a validated recovery profile; disclose this public visibility clearly before tag activation. Emergency contacts, medical/care details and other private fields remain protected unless explicitly approved for public display.

## 3. Finder and tag workflow

1. Finder opens generic URL and enters printed serial.
2. Verify Turnstile and apply rate limits.
3. Validate serial format and check character before database lookup.
4. Validate tag state/assignment.
5. Unknown, disabled, unassigned and revoked tags return the same neutral response with similar timing.
6. Create a signed finder session lasting 15 minutes.
7. Display location disclosure and request consent.
8. Browser GPS is collected only after explicit consent.
9. **IP-based location fallback is disabled at MVP launch.** If GPS is declined/denied, provenance is `none`.
10. Snap location server-side to a coarse area with radius at least 5 km. Never persist raw GPS or raw IP.
11. Record scan and notify owner when serial is validated, even if location is declined.
12. Return only authorized public pet information.

No continuous GPS tracking. A scan area is not a live pet location.

## 4. Technical stack

- Python 3.12+
- FastAPI, Pydantic v2
- PostgreSQL, SQLAlchemy 2.x, Alembic
- Redis
- JWT access tokens and secure rotating refresh tokens
- Argon2id password hashing
- S3-compatible object storage (MinIO for local development)
- Firebase Cloud Messaging
- Cloudflare Turnstile
- Pytest
- Docker and Docker Compose

REST APIs under `/api/v1`, OpenAPI documentation, consistent error response. Use a modular monolith. No microservices, Kubernetes, Kafka or unnecessary abstractions without demonstrated need.

## 5. Architecture boundaries

Separate modules for auth/users, pets, privacy/public projection, tags, finder sessions, scan/location, notifications, admin/audit and shared infrastructure. Business logic stays out of route handlers. Enforce strict object-level authorization for every owner resource.

## 6. Security and reliability requirements

- Argon2id for passwords.
- Short-lived JWT access tokens (15 minutes) and rotating refresh tokens (30 days proposed); detect reuse.
- Google and Apple OAuth may be supported. Verify signatures through provider JWKS and validate `iss`, `aud`, `exp`, nonce, expected client and single-use state/PKCE lifecycle. A provider's verified email alone never authorizes account linking; linking requires an authenticated existing account, fresh re-authentication where appropriate, and explicit user confirmation. Require 18+ confirmation and consent version before account activation. Handle Apple private relay. Trigger Apple token revocation on account deletion.
- Serial: 8 random characters from no-look-alike base32 alphabet plus one check character, generated with a CSPRNG; never sequential.
- Store serial lookup using keyed HMAC. Document key management and rotation.
- Activation PIN per box, stored hashed. Lock tag after 5 incorrect PIN attempts.
- Finder abuse limits: 5 serial attempts/IP/10 minutes, 20/IP/day, Turnstile after 3 failed serial attempts, temporary lock after 10 failures/device/hour, alert if wrong-serial rate reaches 3x the established baseline. Redis failure must fail closed. Turnstile is bot verification, not a WAF.
- Validate all incoming data.
- Explicit location consent; coarse area radius >=5 km; never persist raw GPS or raw IP. Versioned keyed HMAC is permitted only for short-lived abuse correlation where necessary.
- Proposed retention: scans and notifications 12 months, pending legal confirmation. Owners can delete scan history sooner. Do not enable automatic expiry or a scheduled cleanup job until the retention period and deletion rules are legally confirmed and approved.
- Private responses use `Cache-Control: no-store`; no public caching of sensitive data.
- Secure logs: no secrets or unnecessary personal data.
- Transactions, integrity constraints and idempotent scan processing.
- Notifications retry with backoff and failure tracking; at most one push per tag per 2 minutes, merge updates.
- Photos: validate type and size, strip EXIF, presigned uploads only.
- Owner confirms 18+; support real account deletion and data export.
- Test authorization, privacy boundaries and abuse scenarios.

Do not call a feature secure merely because it is implemented. Validate with tests or documented checks.

## 7. Development standards and tools

- Type hints, consistent naming, ruff, mypy, pytest.
- Migrations for every schema change.
- `.env.example`, never commit secrets.
- Meaningful automated tests and operational documentation.
- Ponytail is configured in `full` mode. Follow minimal-code philosophy without removing production-critical safeguards.
- REA is only for authorized public website behaviour. No decompilation, private/undocumented API probing, auth bypass, private data access, or copying third-party code/schema/text/assets. Label findings VERIFIED, INFERRED or UNKNOWN.

## 8. Scope control

MVP: owner authentication, multi-pet management, profiles/photos, care and privacy controls, tag inventory/assignment, finder serial validation, public recovery profile, consent/scan events, owner scan history, push notifications, security/testing/deployment.

Deferred unless separately approved: unique NFC URLs/backend logic, continuous tracking, community, payments, masked calling, advanced analytics. Frontend is developed separately; backend scope only.

Commercial constraints: fixed client contract is ₹60,000 for agreed website/app/backend/database/server setup. Do not silently expand scope. Hosting, domain and app-store account fees are client-owned ongoing costs subject to approval. Do not promise uptime on a single VPS. Additional features require separate approval/pricing.

## 9. Current decisions and open questions

Decided:
- DigitalOcean Bangalore VPS is the proposed hosting target; provider, plan and recurring budget require client approval.
- IP-based location fallback disabled at MVP launch.
- Lost mode uses owner-approved alert/instructions; no automatic private-field exposure.
- India DPDP Act is relevant to India operations.
- Owner primary phone and WhatsApp contact are mandatory public recovery fields. Verify primary phone by OTP; a different WhatsApp number also requires OTP, while same-as-phone requires explicit owner confirmation that it is WhatsApp-enabled (not independent WhatsApp-platform verification). Record versioned public-visibility acknowledgement before tag activation.
- 12-month scan/notification retention is proposed, pending legal confirmation; no automatic expiry before approval.
- GDPR applicability depends on whether EU users are targeted/served; obtain legal advice.
- Use a single VPS behind Cloudflare as a cost-conscious MVP proposal, with documented single-server risk.

Open:
- Final hosting plan, region, storage provider and recurring budget approval.
- Legal confirmation of retention, privacy wording, consent and deletion obligations.
- OAuth app credentials, callback URLs and app identifiers.
- Final account-deletion treatment for legally required audit/transaction records.

Do not label estimates as verified prices. The earlier USD 15–20/month hosting figure is an estimate, not a binding quote.

## 10. Progress tracking

`docs/TODO.md` is the only progress checklist. Do not maintain a second set of phase checkboxes in this master specification. Follow the current phase in `docs/TODO.md`, record evidence for completion, and stop for user approval before moving to the next phase.

## 11. Working rules

For every phase:
1. Read `docs/TODO.md` and explain the current-phase approach.
2. Identify dependencies and security concerns.
3. Implement only the approved phase.
4. Run relevant tests/checks.
5. Update TODO with evidence; never tick partial work.
6. Report files, endpoints, migrations, test results, completed items, risks and deferred work.
7. Stop and wait for approval before the next phase.

Do not silently expand scope, rewrite working components unnecessarily, or claim production readiness without evidence. If blocked by a decision, list it as an open question and proceed only with approved unblocked work.

**Initial assignment: Phase 0 only. No application code, package installation, database initialization or destructive commands.**
