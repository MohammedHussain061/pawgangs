# Furever Backend Architecture

**Status:** Phase 0 design baseline
**Scope:** Backend, database, API contracts, tests and deployment infrastructure. The owner mobile app and finder UI are developed separately.

## 1. Architecture overview

Furever uses a **modular monolith**: one FastAPI application with clearly separated domain modules, one PostgreSQL database with hardened connection pooling, Redis for rate limiting, session caching, and token revocation blocklists, and S3-compatible object storage for pet photos.

```text
Owner Web / Finder Web / Future Mobile
                 |
                 +--------------- HTTPS ------------+
                                  |
                         Cloudflare / TLS
                                  |
                         FastAPI Application
                           /api/v1 routes
                                  |
          +-----------------------+-----------------------+
          |                       |                       |
     PostgreSQL                 Redis               S3-Compatible
  durable records,         rate limiting,        pet photos & avatars
  relationships,          revocation blocklist,   (5MB max, MIME/magic-byte
  transactional outbox     geocoding cache         validated, presigned URLs)
          |                       |
  Notification Outbox             |
  (SKIP LOCKED polling)           |
          |                       |
  Notification Worker (Standalone / In-Process)
          +--> SendGrid / SMTP (Email Alerts)
          +--> Twilio (Urgent SMS Alerts)
          +--> Twilio / WhatsApp Business (Urgent WhatsApp Alerts)
          +--> In-Dashboard Notifications (Real-time polling)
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

### 5.4 Finder validation, immediate scan registration, and location permission

1. Finder opens the common QR/NFC destination (`/found`) and manually enters the printed serial.
2. Verify Turnstile and apply rate limits. Validate serial format and check character before a database lookup.
3. Unknown, disabled, unassigned and revoked serials return the same neutral response with similar timing without creating scan records or notifications.
4. **Immediate Scan Registration**: On valid serial resolution, immediately create a persistent `ScanEvent` (`location_provenance='none'`, `coarse_area='Location not shared'`, `location_consent_status='not_requested'`), persistent in-dashboard `Notification` ("Location pending or not shared"), and transactional `NotificationOutbox` jobs (Email, SMS, WhatsApp) within the same database transaction. Return `scan_id` and allow-listed public recovery profile.
5. **Decoupled Location Permission**: After profile resolution, prompt the finder for approximate location consent.
   - If granted: Mathematically generalize coordinates server-side to a coarse geographic grid (~0.05° cells, >= 5,000 m uncertainty radius). Update the **same** `ScanEvent` (`location_provenance='gps'`, `coarse_area=coarse_label`, `generalized_latitude`, `generalized_longitude`, `uncertainty_radius_meters`) and update the associated in-dashboard `Notification`. Zero duplicate scan events or duplicate notifications are created.
   - If denied: Update `ScanEvent.location_consent_status='denied'`. Retain `location_provenance='none'` and `coarse_area='Location not shared'`. No secondary notification is created.
   - If ignored/closed: The immediate scan and notifications already recorded remain durable and intact.
6. IP-based fallback is **disabled at MVP launch**. If GPS is denied, provenance is `none`.
7. Never persist raw GPS or raw IP. Discard raw coordinates immediately after generalization.
8. Finder receives the owner-approved public projection, which includes the owner's verified primary phone number and WhatsApp contact as required public recovery fields. Sensitive care/medical details default to private.

A scan location is a historical scan area, not the pet's live location. No continuous tracking. In the owner dashboard, the location is rendered via Google Maps JavaScript API with an explicit Circle overlay (using `uncertainty_radius_meters` from the backend) and labeled "Approximate last scan area" (no precise finder pin).

### 5.5 Multi-channel notifications

Persist notification intent across multiple channels as part of the scan event database transaction:
1. **In-Dashboard Persistent Notifications** (`Notification` model): Immediately created for every valid scan, tracking unread state and coarse location. Initial message: "Someone checked [Pet]'s tag. Location pending or not shared." Updated dynamically if coarse location is subsequently provided.
2. **Multi-Channel External Outbox** (`NotificationOutbox` model):
   - Email: Scheduled for owner's registered email.
   - SMS: Scheduled for owner's verified primary phone number (if verified and configured).
   - WhatsApp: Scheduled for owner's verified primary phone number (if verified and WhatsApp enabled).
3. **Channel Isolation & Resilience**: Each outbox row is processed independently with `SELECT ... FOR UPDATE SKIP LOCKED`. A failure in one channel (e.g. SMS provider down) never prevents delivery across other channels (in-dashboard, WhatsApp, Email).
4. **Flood Protection**: External alerts are throttled to at most one message cycle per tag per two-minute window. Scans within the window create in-app dashboard notification history but suppress redundant external floods.
5. **Background Outbox Worker** (`process_outbox_queue`): Processes pending tasks with bounded exponential backoff retries (30s * 2^(attempts-1)) and maximum attempt lockout (5 attempts). Unconfigured providers fail safely (return False) without fabricating delivery.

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

### 7.1 Operational Runbook (Local Docker Compose vs. Production)

> **Distinction:** Local development runs PostgreSQL 15 (`db`), Redis 7 (`redis`), LocalStack S3 (`minio`), `api`, and `worker` via `compose.yaml`. Production uses managed Supabase PostgreSQL (TLS + PgBouncer `DB_POOL_MODE=transaction`), TLS Redis (`rediss://`), explicit `ALLOWED_HOSTS`/`CORS_ALLOWED_ORIGINS`, `ENVIRONMENT=production`, and `ENABLE_IN_PROCESS_OUTBOX_WORKER=false` (with `worker` running standalone).

- **Build images:** `docker compose -f D:\Furrever\compose.yaml build` (builds `furrever-api` and `furrever-worker` from `backend/Dockerfile` without dev-only packages).
- **Start / stop stack:** `docker compose -f D:\Furrever\compose.yaml up -d` / `docker compose -f D:\Furrever\compose.yaml stop` (never pass `-v` unless intentionally wiping volumes).
- **Check service health:** `docker compose -f D:\Furrever\compose.yaml ps`; API liveness `GET /health` (`200`), dependency readiness `GET /ready` (`200` when DB + Redis respond, `503` otherwise).
- **View API & worker logs:** `docker compose -f D:\Furrever\compose.yaml logs -f api` and `docker compose -f D:\Furrever\compose.yaml logs -f worker`.
- **Restart services:** `docker compose -f D:\Furrever\compose.yaml restart api` or `docker compose -f D:\Furrever\compose.yaml restart worker` (`stop_grace_period: 35s` allows the worker's 30s graceful drain to finish).
- **Run Alembic safely:** Check current revision with `docker exec furrever-api-1 alembic current` (API startup never runs migrations automatically). Run upgrades explicitly against the target `DATABASE_URL` only after taking a backup: `alembic upgrade head`.
- **Create database backup (local):** `docker exec furrever-db-1 pg_dump -U postgres -Fc -d <db_name> -f /tmp/backup.dump` and copy out with `docker cp furrever-db-1:/tmp/backup.dump ./data/backups/backup.dump`.
- **Restore into isolated database:** `docker exec furrever-db-1 psql -U postgres -c "CREATE DATABASE <temp_db>;"` followed by `docker exec furrever-db-1 pg_restore -U postgres -d <temp_db> /tmp/backup.dump`. Verify `alembic_version` and table counts before touching any primary database, then `DROP DATABASE <temp_db>;`.
- **Diagnose common startup failures:**
  - `ValidationError` on startup in `production`: check `DATABASE_URL`/`REDIS_URL` (no `localhost` placeholders), `JWT_SIGNING_KEY` (>=32 chars, no `dev`), `RATE_LIMIT_HMAC_KEY`, and `OTP_HMAC_KEY`.
  - `api` / `worker` cannot reach DB in Compose: ensure `COMPOSE_DATABASE_URL` (or default `db:5432`) points to `db`, not `localhost`.
  - `/ready` returns `503`: check `details.db` and `details.redis` in the JSON body and verify `db`/`redis` container health.
- **Persistent media storage:** Local uploads are stored on the host at `./data/uploads` mounted to `/app/data/uploads` in `api`. Container restarts preserve all uploaded files; container-local paths outside `/app/data/uploads` are ephemeral and must not be used for durable storage. Production uses `STORAGE_PROVIDER=s3`.
- **Rollback a failed deployment:** Tag/retain the previous working image (`docker tag furrever-api:latest furrever-api:prev`), redeploy the prior image tag, and if a schema migration was applied, restore from the pre-migration `pg_dump` backup into an isolated DB first to verify before cutover.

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
