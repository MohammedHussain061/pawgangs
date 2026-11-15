# Furever Backend Architecture

**Status:** Phase 0 design baseline
**Scope:** Backend, database, API contracts, tests and deployment infrastructure. The owner mobile app and finder UI are developed separately.

## 1. Architecture overview

Furever uses a **modular monolith**: one FastAPI application with clearly separated domain modules, one PostgreSQL database, Redis for short-lived state and rate limiting, and S3-compatible object storage for pet photos.

Do not introduce microservices, Kubernetes, Kafka or a separate worker platform without a demonstrated requirement and explicit approval.

```text
Owner mobile app (React Native / Expo)       Finder web page
                 |                                  |
                 +--------------- HTTPS ------------+
                                  |
                         Cloudflare / TLS
                                  |
                         FastAPI application
                           /api/v1 routes
                                  |
          +-----------------------+-----------------------+
          |                       |                       |
     PostgreSQL                 Redis              S3-compatible
  durable records,              rate limits,        pet photos
  relationships, events         short-lived state
          |
  Notification outbox
          |
  Notification worker/process --> Firebase Cloud Messaging
```

The diagram is logical, not a commitment to separate deployable services. The API and background processing may run in the same deployment initially, provided work is safely retried and does not block request handling.

## 2. Technology baseline

- Python 3.12+
- FastAPI and Pydantic v2
- PostgreSQL
- SQLAlchemy 2.x and Alembic
- Redis
- JWT access tokens and rotating refresh tokens
- Argon2id password hashing
- S3-compatible object storage; MinIO for local development
- Firebase Cloud Messaging (FCM) for push notifications
- Cloudflare Turnstile for finder bot protection
- Pytest
- Docker and Docker Compose

Dependencies must be justified. Prefer the smallest maintainable implementation.

## 3. Suggested project structure

```text
furever/
├── app/
│   ├── main.py
│   ├── core/                 # settings, security primitives, errors, logging
│   ├── api/
│   │   └── v1/
│   │       ├── router.py
│   │       └── endpoints/
│   ├── modules/
│   │   ├── auth/
│   │   ├── users/
│   │   ├── pets/
│   │   ├── privacy/
│   │   ├── tags/
│   │   ├── finder/
│   │   ├── scans/
│   │   ├── notifications/
│   │   ├── admin/
│   │   └── audit/
│   ├── infrastructure/       # database, redis, object storage, FCM adapters
│   └── workers/              # outbox delivery and retention jobs
├── migrations/
├── tests/
│   ├── unit/
│   ├── integration/
│   └── security/
├── docs/
├── scripts/
├── pyproject.toml
├── Dockerfile
├── compose.yaml
├── .env.example
└── README.md
```

This is a proposed structure, not a requirement to create empty modules in advance. Create modules when their phase is approved.

## 4. Module responsibilities and boundaries

| Module | Responsibility |
|---|---|
| Auth and users | Registration, email verification, OAuth identity linking, sessions, account lifecycle |
| Pets | Owner-scoped pet CRUD and pet status |
| Privacy | Per-field visibility and explicit public-profile allow-list projection |
| Tags | Serial/PIN generation, inventory, claim, assignment, disable and revoke |
| Finder | Turnstile verification, serial validation, short-lived finder sessions |
| Scans | Consent, scan events, coarse location, history and retention |
| Notifications | Device tokens, outbox, FCM delivery, retries and de-duplication |
| Admin and audit | Staff roles, batch tag creation, factory export and staff-action audit |
| Infrastructure | Database, Redis, object storage, external provider adapters |

Route handlers should validate input, invoke application services and shape responses. Business rules belong in module services, not route handlers. Enforce object-level authorization on every owner resource.

## 5. Core workflows

### 5.1 Owner onboarding and authentication

1. Register using email/password or a supported OAuth provider.
2. Require 18+ confirmation and record the applicable consent version before activating the account.
3. Verify email before account linking.
4. Hash passwords with Argon2id.
5. Issue short-lived access tokens and rotating refresh tokens.
6. Detect refresh-token reuse and revoke the affected token family/session.
7. On account deletion, delete account data according to the approved deletion policy and trigger Apple token revocation where applicable. Note: `consent_records` are append-only audit records (protected by database trigger `trg_consent_records_immutable` and foreign key `ON DELETE RESTRICT`), which currently prevents hard deletion (`DELETE FROM users`) of associated user rows. The final account-deletion and consent-retention policy is a Phase 2C decision pending legal confirmation.

OAuth identity is a separate provider identity linked to an internal user. Never link accounts solely because provider emails match, even when the provider reports the email as verified. Linking requires an authenticated existing account, fresh re-authentication where appropriate, and explicit user confirmation.

### 5.2 Pet profile and privacy

1. An authenticated owner creates and manages multiple independent pet profiles.
2. Each profile field with public/private behaviour has an explicit visibility setting.
3. Sensitive fields (medical/care details, emergency contacts and address) default to private.
4. Finder responses are constructed from an explicit allow-list projection. Never serialize a database model and attempt to remove private fields afterward.
5. Photo uploads use short-lived presigned URLs, validate content type and size, and strip EXIF metadata before durable storage.

### 5.3 Tag production, claim and assignment

1. Generate a cryptographically random serial: eight characters from a no-look-alike base32 alphabet plus one check character.
2. Generate an activation PIN for each tag; store only a password-hash representation.
3. Store a keyed HMAC lookup value for serial lookup; do not store a plain serial as the lookup key.
4. Admin batch creation produces a one-time factory CSV export. Protect and audit this operation; never log or retain plaintext PINs unnecessarily.
5. Owner claims with serial plus PIN. Lock the tag after five incorrect PIN attempts.
6. A claimed tag can be assigned to one of that owner's pets. Enforce state transitions and uniqueness transactionally.

### 5.4 Finder validation and scan

1. Finder opens the common QR/NFC destination and manually enters the printed serial.
2. Verify Turnstile and apply rate limits. Validate serial format and check character before a database lookup.
3. Unknown, disabled, unassigned and revoked serials return the same neutral response with similar timing.
4. Successful validation creates a signed finder session lasting 15 minutes.
5. Explain location use and request browser geolocation consent. No location is collected before consent.
6. IP-based fallback is **disabled at MVP launch**. If GPS is denied, provenance is `none`.
7. Snap coordinates server-side to a coarse area with radius of at least 5 km. Never persist raw GPS or raw IP.
8. On successful serial validation, immediately create the scan event (`not_requested`, provenance `none`) and notification outbox record in the same transaction. Later location consent may update the scan event; notification does not wait for or depend on location permission.
9. Finder receives the owner-approved public projection, which includes the owner's verified primary phone number and WhatsApp contact as required public recovery fields. Emergency contacts remain private by default.

A scan location is a historical scan area, not the pet's live location. No continuous tracking.

### 5.5 Notifications

Persist notification intent in an outbox as part of the relevant database transaction. A worker delivers FCM messages with bounded retries, backoff and failure tracking. Enforce no more than one push per tag per two minutes; merge updates within that window. Use an email fallback hook, not an unapproved email product expansion.

## 6. Data and security boundaries

- PostgreSQL is the source of truth for durable application records.
- Redis is ephemeral infrastructure. If Redis is unavailable, finder validation rate limiting fails closed.
- Object storage contains pet photos only; objects are private by default and delivered through controlled URLs.
- Never log passwords, tokens, activation PINs, raw GPS, raw IP addresses or unnecessary personal data.
- Private responses use `Cache-Control: no-store`.
- Use database transactions, foreign keys, uniqueness constraints and idempotency controls for tag claims and scan creation.
- Consent records: strictly append-only audit records. Database trigger `trg_consent_records_immutable` and `ON DELETE RESTRICT` foreign key prevent UPDATE or DELETE. Physical hard deletion of user rows with existing consent records is currently blocked at the database level. Final policy governing user data erasure/tombstoning and consent audit retention is deferred to Phase 2C pending legal confirmation.
- Store location provenance as `gps` or `none` at MVP launch. Keep `ip` reserved only if the policy is explicitly changed later.
- Use a keyed HMAC with a versioned, rotatable secret for short-lived IP/user-agent abuse correlation only where needed; never retain raw values and define correlation-data retention.

## 7. Deployment baseline

Proposed MVP deployment: one India-region VPS (DigitalOcean Bangalore is the current proposal, subject to client approval), Docker Compose, Cloudflare in front, PostgreSQL, Redis and API. MinIO is for local development, not automatically the production photo-storage choice.

The single-server design has an availability and recovery risk. It is a cost-conscious MVP architecture, not an uptime guarantee. Client must approve provider, region, storage, budget and recurring charges.

Operational requirements:
- Non-root production container and health checks.
- TLS, strict CORS, security headers and request-size limits.
- Nightly database dumps, weekly VPS snapshots and an offsite backup copy.
- A documented restore drill before release and recurring restore tests.
- Monitoring, error reporting, uptime alerts and operational runbook.
- Secrets supplied through environment/secret management; never committed.

## 8. Quality gates

- Unit and integration tests for module rules and database constraints.
- IDOR tests across all owner-owned resources.
- Public projection tests proving private fields never leak.
- Serial enumeration, brute-force, timing and lockout tests.
- PIN lockout and claim-race tests.
- Consent and no-raw-location persistence tests.
- Notification retry and de-duplication tests using a fake provider.
- Dependency and secret scanning.
- Load test target: 50 finder-verification requests/second with p95 below 500 ms in the agreed test environment. This is a test target, not a production guarantee.

## 9. Explicitly out of scope for this architecture

No NFC-specific backend logic or unique NFC URLs, continuous tracking, community features, payments, masked calling, advanced analytics, microservices, Kubernetes or Kafka unless separately approved.


## Tag lifecycle and ownership invariant
Tag inventory/claim state and pet assignment are separate. Default progression is `in_stock → sold → claimed`; a claimed tag may be unassigned or assigned to one pet owned by its claimant. Unassigning preserves tag ownership. `disabled` blocks finder validation; `revoked` is terminal. Staff controls inventory/sale corrections; owner operations cannot alter inventory state. Every transition is authorized, transactional and audited.

## Contact and consent invariant
A primary phone must be OTP-verified. A different WhatsApp number must be OTP-verified; if it is the same number, the owner explicitly confirms it is WhatsApp-enabled (not independent WhatsApp-platform verification). Record versioned, append-only acknowledgement of mandatory public phone/WhatsApp visibility before tag activation. A provider-neutral SMS adapter is used until a paid provider is approved.
