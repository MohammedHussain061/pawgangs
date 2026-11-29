# Furever Backend Development Checklist

**Phase 0: Discovery and documents**
- [x] Inspect repository and environment
- [x] Record Python, Git and Docker versions; Docker hello-world verified.
- [x] Review Ponytail and REA instructions
- [x] docs/PRD.md (re-reviewed after critical alignment)
- [x] docs/ARCHITECTURE.md (re-reviewed after critical alignment)
- [x] docs/DATA_MODEL.md (re-reviewed after critical alignment)
- [x] docs/API_CONTRACT.md (re-reviewed after critical alignment)
- [x] docs/SECURITY.md (re-reviewed after critical alignment)
- [x] docs/DELIVERY_PLAN.md (re-reviewed after critical alignment)
- [x] docs/TODO.md created from master checklist
- [x] Open questions and assumptions list
- [x] Re-review complete API endpoint contract (auth, contacts, pets/privacy/photos, tags/admin, finder/scans, notifications, account)
- [x] Re-review tag claim ownership separately from pet assignment
- [x] Re-review contact OTP, same-as-phone WhatsApp confirmation and disclosure acknowledgement
- [x] Re-review append-only consent history and primary pet photo constraint
- [x] Cross-document consistency audit and sign-off

**Phase 1: Foundation**
- [x] Modular project structure, pyproject.toml, lint (ruff), types (mypy), pytest config
- [x] Verify PostgreSQL and Redis availability through Docker Compose health checks
- [x] Docker Compose: api, postgres, redis, S3-compatible dev storage (LocalStack 2.3.0 used temporarily; MinIO migration deferred — MinIO image requires Docker login on this host)
- [x] Settings from environment, .env.example, no secrets in git
- [x] Alembic configured, migrations 001 through 006 apply cleanly; migration 006 idempotently ensures `ix_refresh_sessions_sid` index; rollback/downgrade verified on clean database
- [x] /api/v1 router infrastructure created (APIRouter with prefix), request IDs, structured logging without PII; versioned business endpoints deferred to Phase 2+
- [x] /health (liveness, no deps) and /ready (readiness, checks Postgres+Redis with 5s/3s timeouts) endpoints
- [x] CI pipeline: lint (ruff), types (mypy), tests (pytest); dependency audit not yet configured

**Phase 2: Authentication and users**

- [x] Registration with 18+ confirmation and consent version (implemented in `app/modules/auth/router.py:register`, anti-enumeration enforced with identical responses and Argon2id dummy hash timing parity; verified in `test_auth_router.py` and `test_auth_integration.py`)
- [x] Genuine 6-digit numeric OTP email verification (implemented in `app/modules/email/verification.py` using CSPRNG, delivered via `EmailProvider` with no plaintext logging, keyed `otp_hash` HMAC binding `challenge_id` + `user_id`, single-use consumption, 5-attempt transactional revocation; activates account cleanly without generating dangling refresh sessions, requiring explicit login; verified in `test_otp_verification.py`)
- [x] argon2id password hashing, timing parity, and non-blocking event-loop offloading (implemented in `app/modules/auth/security.py:hash_password`, `async_hash_password`, `async_verify_password` using `asyncio.to_thread` with 64 MiB memory, time cost 3, parallelism 4; verified in `test_auth_security.py` and `test_async_hashing_event_loop_responsiveness`)
- [x] Login with short-lived JWT access token and rotating opaque 256-bit refresh token with reuse detection revoking entire family (implemented in `app/modules/auth/services.py` and `app/infrastructure/token_rotation.py` with serialized FOR UPDATE race condition protection and family revocation; verified in `test_token_rotation.py`)
- [x] Device-specific logout by stable session ID (`sid`) (implemented in `app/infrastructure/logout.py`, verified in `test_device_specific_logout`)
- [x] Change password, password reset: Full forgot-password and reset-password flow implemented.
  - Endpoints: `POST /api/v1/auth/password/forgot` (and alias `/api/v1/auth/password/reset-challenges`), `POST /api/v1/auth/password/reset`.
  - Security: Cryptographic 32-byte token stored as SHA-256 hash in `password_reset_challenges` table (Migration 011), 15-minute expiration, atomic consumption via `SELECT ... FOR UPDATE`.
  - Anti-Enumeration & Google OAuth Protection: Constant-time generic response for all requests; Google OAuth-only accounts (`hashed_password IS NULL`) strictly suppressed from reset email dispatch and never converted; invalidates older active challenges on request.
  - Revocation & Policy: Atomic single-use consumption, Argon2id hashing for new password, min 12 to 128 characters, common password blocklist, instant revocation of all active sessions in `refresh_sessions` and Redis access token blocklist by `sid`.
  - Frontend: `forgot-password.html` and `reset-password.html` with in-fragment token (`#token=...`) immediately scrubbed from URL bar upon load; eye toggles and error handling; `login.html` `#forgot` link wired up.
  - Tests: 19 unit & integration tests (`tests/unit/test_password_reset.py`, `tests/integration/test_password_reset_integration.py`) and Playwright Chrome verification. All 224 project tests passing.
- [x] Redis-backed atomic rate limiting with fail-closed security (implemented in `app/infrastructure/rate_limiter.py` via atomic Lua scripts, HMAC keys without PII, Cloudflare trusted proxy IP extraction, registration 3/IP/hr, login 5/IP/15m & 10/account/15m, challenge 3/IP/15m & 60s cooldown, verify 10/IP/15m; verified in `test_rate_limiting.py`)
- [x] Database-level consent immutability and challenge constraints (PostgreSQL trigger `trg_consent_records_immutable` blocking UPDATE/DELETE, and check constraint `ck_challenge_state_timestamps` in migration 004; verified in `test_consent_records_immutable_trigger` and `test_challenge_state_timestamp_constraint`)
- [x] Security response headers (`Cache-Control: no-store, private` and `Pragma: no-cache` middleware on all `/api/v1/auth/*` routes; verified in `test_auth_cache_control_headers`)
- [x] Production secrets and multi-worker configuration (Settings validators enforce non-dev, >=32-char keys in production; verified in `test_config.py`)
- [ ] Account deletion (real deletion) and data export (Phase 2C decision pending legal confirmation: consent records are append-only and currently prevent hard deletion of associated user rows)
- [ ] Separate staff/admin roles (an owner can never self-promote)
- [x] OAuth login: POST /api/v1/auth/oauth/google and /apple. Verify ID token (signature via provider JWKS, iss, aud, exp, nonce). Rate limited.
- [x] Web OAuth authorization code flow with PKCE, state/nonce replay prevention in Redis, and HttpOnly session cookies.
- [x] Account linking requires authenticated existing account, fresh re-authentication where appropriate and explicit confirmation; provider email verification alone never authorizes linking
- [x] First OAuth sign-in creates active user account with linked OAuthIdentity; collision prevention redirects with `account_exists_link_required` error
- [x] Store Apple name and email on first sign-in; handle private relay emails
- [x] Tests: forged/expired token, wrong audience, replayed nonce, verified-email-only linking attempt, Playwright browser acceptance (19 unit/integration tests + Playwright browser acceptance)

- [x] Tests: authentication and security audit remediation (73 tests passed across unit and integration suites against isolated test database `furever_test`, 0 failures, ruff and mypy 100% clean)
- [x] Full-stack authentication, 15–128 char no-whitespace password policy (with `<15`-char & whitespace legacy login compatibility), Google Identity Services OAuth (Apple kept Coming Soon), persistent `furever_local_dev` (`017`) DB alignment, and restart persistence verification (`docs/AUTH_AND_DB_VERIFICATION_REPORT.md`: 2/2 Playwright E2E, 86/86 auth unit+integration, 28/28 OAuth/config unit, 56/56 Vitest)


**Phase 3: Pets, profiles, privacy**
- [x] Multi-pet CRUD with strict object-level authorization (`app/modules/pets/router.py`, verified in `test_pet_router.py`)
- [x] All profile fields from Section 2 (name, species, breed, medical, care, temperament, feeding warnings, etc.)
- [x] Per-field visibility settings with private-by-default for sensitive fields (`app/modules/pets/models.py:PetFieldVisibility`)
- [x] Primary phone OTP verification; changing number clears verification and invalidates prior public disclosure consent; mandatory public display disclosure acknowledged before tag activation (`app/modules/auth/phone_service.py`, `app/modules/auth/phone.py`, verified in `test_phone_security.py`, `test_phone_verification_flow.py`, `test_website_api_acceptance.py`)
- [x] WhatsApp same-as-phone mandatory confirmation (`is_whatsapp_enabled`); mandatory public display disclosure recorded before tag activation (`users.public_disclosure_acknowledged_at`); renewal endpoint `POST /api/v1/auth/phone/acknowledge-disclosure`
- [x] Latest scan event inspection (`last_scanned_at` and `last_scanned_location` on `PetResponse`), strictly enforcing latest scan query, returning coarse area when GPS consent granted or "Location not shared" when denied/unavailable, guaranteeing stale locations are never presented for newer scans

- [x] Lost/found status toggle endpoint (`POST /api/v1/pets/{pet_id}/lost`)
- [x] Owner Account Settings: Profile status (`GET /api/v1/auth/me`), preference updates (`PATCH /api/v1/auth/me`), Argon2id password change with concurrent session revocation (`POST /api/v1/auth/password/change`), anti-lockout OAuth unlinking (`DELETE /api/v1/auth/oauth/{provider}`), and global session revocation (`POST /api/v1/auth/sessions/logout-all`). Frontend interface in `settings.html` and `dashboard.html` navigation.
- [ ] Photo upload: presigned URL, type and size validation, EXIF stripping, S3-compatible storage; at most one primary photo per pet
- [x] Public profile projection using explicit allow-list (`app/modules/finder/services.py:resolve_finder_profile`)
- [x] Tests: one owner cannot read or change another owner's pets (IDOR), privacy projection never leaks private fields (`test_pet_router.py`, `test_finder_router.py`)

**Phase 4 (Website First Milestone): Complete Website Integration & Acceptance**
- [x] Finder Webpage (`/found` and `found.html`): universal QR entrypoint, serial input with `?serial=` auto-fill, explicit location consent, direct `tel:` and `https://wa.me/` recovery contact buttons, no-dead-ends fallback.
- [x] Owner Dashboard (`/dashboard` and `dashboard.html`): session authentication check, overview metrics, pet management list with lost/found modal toggle, tag management with claim modal and mandatory public disclosure acknowledgement, tag-to-pet assignment modal.
- [x] In-Dashboard Notifications: real-time unread count polling every 20s, full notification history, read state toggles (`PATCH /api/v1/notifications/{id}/read`).
- [x] Google Maps Last-Scanned Area frontend: Maps JavaScript API dynamic loading via safe `/api/v1/config/maps` endpoint, coarse circle overlay (`uncertainty_radius_meters`), clean "Location not shared" empty state without raw pin leakage.
- [x] Web Session Authentication: `/api/v1/auth/web/login` issuing HttpOnly `access_token` and `refresh_token` cookies with SameSite protection for seamless browser sessions.
- [x] Web routes mounted in FastAPI (`app/main.py`) serving `/`, `/login`, `/found`, `/dashboard` with both clean URL and `.html` compatibility.
- [x] CSRF defense-in-depth on cookie-authenticated mutating endpoints (Origin/Referer whitelist and `Sec-Fetch-Site: cross-site` 403 rejection in `app/modules/auth/security.py`).
- [x] Notification worker concurrency-safety with `FOR UPDATE SKIP LOCKED` (`app/modules/notifications/services.py`), lifespan background worker loop, and standalone script (`scripts/notification_worker.py`).
- [x] Real Google Chrome CDP automated browser acceptance testing across `/found`, `/dashboard`, and `/login.html` with zero console errors.
- [x] Unit test suite covering frontend HTML serving, safe config API, authenticated cookie flows, CSRF origin verification, and worker concurrency (124/124 tests passed).
- [x] Live PostgreSQL & Redis integration verification against isolated test database `furever_test`; development database `furever` strictly protected and untouched.
- [x] Sequential verification of Alembic migrations 006 -> 007 -> 008 -> 009 with `alembic check` clean (`No new upgrade operations detected`).
- [x] Live database recovery journey acceptance verified end-to-end (`tests/integration/test_live_recovery_acceptance.py`): pet creation, tag claim with disclosure, assignment, lost mode, public finder resolution, coarse GPS scan persistence, outbox worker processing, and location-denied isolation.
- [x] Multi-worker outbox queue concurrency verified: `FOR UPDATE SKIP LOCKED` row locking guarantees zero duplicate notification emails across concurrent worker processes.
- [x] Full test suite 100% unblocked and green: 153 passed (124 unit, 29 integration), 0 failed, 0 blocked, 0 skipped.
- [x] Live Google Maps browser verification completed: Maps JS API authenticated, 17 real vector tiles rendered, 5,000m uncertainty circle rendered without raw GPS pins, all 3 privacy states verified (location shared, location denied, and no scans recorded) in Chromium with 0 console and 0 authorization errors.
- [x] Immediate scan registration & decoupled location permission implemented: Valid serial submission triggers immediate persistent `ScanEvent`, in-dashboard `Notification` ("Location pending or not shared"), and multi-channel outbox jobs (Email, SMS, WhatsApp) BEFORE location consent is requested.
- [x] Location permission updating decoupled: Granting location updates the existing scan event with generalized coarse coordinates (>= 5,000 m radius) and updates the in-dashboard notification with zero duplicate scans or notifications created. Denying location retains the scan event with `location_provenance=none`.
- [x] Multi-channel notification outbox: Email, SMS, and WhatsApp alerts delivered independently with strict channel isolation (`SELECT ... FOR UPDATE SKIP LOCKED`), 2-minute tag flood throttling, and safe fallback when providers are unconfigured.
- [x] Comprehensive test suite for immediate scan registration and multi-channel alerts added (`tests/unit/test_immediate_scan_and_notifications.py`): all 10 acceptance criteria passing.
- [x] Complete Live SMS & WhatsApp Notification Delivery & Status Tracking:
  - Database Migration 012 applied to `furever_demo` and `furever_test`: adds `sms_alerts_enabled`, `sms_alerts_enabled_at`, `whatsapp_alerts_enabled`, `whatsapp_alerts_enabled_at` to `users`, and `provider_message_id`, `delivered_at` to `notification_outbox`.
  - Explicit consent model: SMS and WhatsApp urgent alerts require independent, explicit owner opt-in separate from public contact disclosure; phone number changes immediately revoke alert consent.
  - WhatsApp Meta HSM Content Template integration: ContentSid + variables `{"1": pet.name, "2": scan_time, "3": dashboard_url}` for out-of-session business-initiated alerts.
  - Twilio Webhook Router (`POST /api/v1/webhooks/twilio/message-status`) with strict `X-Twilio-Signature` HMAC-SHA1 validation and monotonic state progression (`queued` -> `sent` -> `delivered`).
  - Frontend message accuracy: replaced misleading "Owner Alert Sent" with "✓ Scan Recorded" on `found.html`; added channel delivery status badges on `dashboard.html`; added independent SMS and WhatsApp alert toggles on `settings.html`.
  - Regulatory compliance audit: India TRAI/DLT Principal Entity and Header (Sender ID) registration documented; Meta 24-hr customer service window template requirements documented.
  - Test suite: unit tests (`test_twilio_webhook_and_consent.py`), live DB acceptance tests, full suite green with 253 passed tests, 100% ruff and mypy clean.

**Phase 4: Tag inventory and assignment**
- [ ] Serial generator (CSPRNG, no-look-alike base32, check character)
- [ ] Keyed HMAC lookup storage; key rotation documented
- [ ] Activation PIN generation, hashed storage, lock after 5 wrong tries
- [ ] Admin: create batch, one-time factory CSV export (serials and PINs), audit logged
- [ ] Separate tag inventory/claim states (in_stock, sold, claimed, disabled, revoked) from pet assignment history; claimed-but-unassigned is valid
- [ ] Disable and revoke a tag; revoked is terminal
- [ ] Audit log for every staff action
- [ ] Tests: generator properties, claim race conditions, PIN lockout

**Phase 5: Finder validation and sessions**
- [ ] Finder verify endpoint with Turnstile verification
- [ ] Redis rate limits with the numbers in Section 6; fail closed
- [ ] Format and check-character validation before any database read
- [ ] Neutral, uniform response for unknown, disabled, unassigned and revoked tags
- [ ] 15-minute signed finder session
- [ ] Cache-Control: no-store on all private finder responses
- [ ] Tests: enumeration, brute force, timing similarity, lockouts

**Phase 6: Scan events and location**
- [x] Location disclosure text with a version, and recorded consent status (`granted`, `denied`, `not_requested`)
- [x] Browser location submission, mathematically generalized server-side to coarse area (minimum 5,000 m uncertainty radius, strictly enclosing original position, raw GPS discarded immediately; `app/modules/finder/geospatial.py`)
- [x] IP-based location fallback disabled at MVP launch; GPS denied means provenance `none` (documented decision; no IP-location implementation)
- [x] Idempotent scan creation with de-duplication window (`idempotency_key` enforcement)
- [x] Owner scan history showing last-known area, not live tracking (`GET /api/v1/scans`)
- [x] Owner last-scan geospatial API (`GET /api/v1/pets/{pet_id}/last-scan`) with generalized coordinates, uncertainty radius for Maps Circle overlay, and explicit location-unavailable handling
- [ ] Owner-initiated scan-history deletion with approved legal exceptions; do not implement automated expiry in this phase
- [x] Versioned keyed HMAC for IP/user-agent abuse correlation only where necessary; no raw values stored; define short retention and key rotation
- [x] Tests: consent required and no raw GPS persisted; verify successful validation queues owner notification even when location is denied (`test_geospatial.py`, `test_last_scan_api.py`)

**Phase 7: Public recovery profile and app links**
- [x] Recovery profile response from the allow-list projection
- [x] Display the verified owner phone number and WhatsApp contact on every validated recovery profile; disclose this public visibility before tag activation
- [x] Lost-mode behaviour as decided in PRD
- [ ] Apple and Android app-link association files served (placeholders until app identifiers exist)
- [x] Tests: finder never receives a hidden field

**Phase 8: Notifications**
- [x] In-dashboard persistent notifications (`GET /api/v1/notifications`, `GET /api/v1/notifications/unread-count`, `PATCH /api/v1/notifications/{id}/read`, `POST /api/v1/notifications/{id}/read`)
- [x] Transactional notification outbox (`notification_outbox`) created in same transaction as scan event
- [x] Notification flood protection: maximum 1 email/SMS/WhatsApp alert per tag per 2-minute window; merges repeated notifications; scan history and in-app alerts are always preserved
- [x] Background outbox processor with exponential backoff retries and failure lockout (`process_outbox_queue`)
- [x] Multi-channel notifications: Email (`SendGridEmailProvider`), SMS (`TwilioSMSProvider`), and WhatsApp (`TwilioWhatsAppProvider`) with independent channel isolation, provider message SID recording, and PII masking
- [x] Provider failure isolation and safe fallbacks when credentials are unconfigured
- [ ] Device token registration and cleanup of invalid tokens (deferred to mobile phase)
- [ ] FCM sending with retries, backoff and failure tracking (deferred to mobile phase)
- [x] Tests with in-memory provider, Twilio mocking, outbox processing, and failure/backoff cases (`test_notifications_flow.py`, `test_immediate_scan_and_notifications.py`, `test_live_notification_workflow.py`)

**Phase 9: Hardening and verification**
- [ ] Security headers, strict CORS, request size limits
- [ ] Full authorization test matrix, privacy boundary tests, abuse tests
- [ ] Dependency and secret scanning
- [ ] Load test: 50 requests per second on finder verify, p95 under 500 ms
- [ ] Log review: no secrets or unnecessary personal data
- [ ] Threat model re-checked against what was actually built
- [ ] List of known risks and what remains unverified

**Phase 10: Deployment and operations**
- [ ] Production Dockerfile (non-root, healthchecks)
- [ ] Deployment target and region decided (data stays in India if possible)
- [ ] Reverse proxy or Cloudflare with WAF and rate rules
- [ ] Backups configured and a restore drill completed
- [ ] Monitoring: error tracking, uptime checks, alerts
- [ ] Runbook: deploy, rollback, key rotation, incident response
- [ ] Release checklist and handover documentation

**Phase 4.5: Backend Hardening & Engineering Excellence Sprint**
- [x] Multi-worker JWT key ring with versioned key persistence and rotation (`app/modules/auth/security.py:JWTKeyRing`, `app/core/config.py:JWT_KEYS`, `JWT_ACTIVE_KEY_ID`).
- [x] Access token revocation blocklist via Redis (`revoked:token:{sid}`) with TTL matching token expiry, and user suspension enforcement (`revoked:user:{user_id}`).
- [x] Database engine connection pool lifecycle hardening (`pool_size=20`, `max_overflow=10`, `pool_recycle=1800`, `pool_pre_ping=True`, explicit session rollback on exception in `app/infrastructure/db.py:get_db`).
- [x] RFC 9457 Problem Details centralized exception handling (`app/core/errors.py`, `app/main.py`) with `application/problem+json` format for `StarletteHTTPException`, `HTTPException`, `RequestValidationError`, and unhandled server exceptions.
- [x] Finder endpoint clean REST semantics: explicit mutative `POST /api/v1/finder/{serial}/resolve` registering immediate scan & notifications, and idempotent read-only `GET /api/v1/finder/{serial}` with `?immediate_scan=false`.
- [x] Production provider adapters with HTTP clients (`httpx.AsyncClient`), timeouts (5s connect, 10s read), bounded retries with exponential backoff: `TwilioSMSProvider`, `TwilioWhatsAppProvider`, `SendGridEmailProvider`.
- [x] Structured JSON logging with `ContextVar` propagation across async tasks (`request_id_ctx`, `user_id_ctx`, `client_ip_ctx`) in `app/core/logging.py`.
- [x] Operational diagnostics telemetry endpoint: `GET /metrics` reporting uptime, database connection pool statistics, notification outbox queue depth, and Redis health.
- [x] Standalone notification worker decoupling: `scripts/notification_worker.py` and dedicated `worker` service in `compose.yaml`.
- [x] Bounded geospatial caching with Redis (TTL 24h) and non-blocking `httpx.AsyncClient` reverse-geocoding in `app/modules/finder/geospatial.py`.
- [x] S3-compatible asset storage provider abstraction (`app/modules/storage`) supporting pet avatar uploads, presigned URLs, 5MB size limit, and strict image magic-byte verification (JPEG, PNG, WebP).
- [x] Limit/offset pagination across collection endpoints: `GET /pets`, `GET /scans`, `GET /notifications`.
- [x] Comprehensive test suites added: `test_wave1_hardening.py`, `test_wave3_operational.py`, `test_wave4_storage_and_pagination.py` (all passing).

**Phase 5: Website Demo Readiness, End-to-End Acceptance & Stabilization**
- [x] Zero-console-error browser acceptance across all website pages (`/`, `/login.html`, `/dashboard.html`, `/found.html`, `/settings.html`, `/forgot-password.html`, `/reset-password.html`).
- [x] Responsive layout verification across 4 target viewports: Desktop (1440 × 900), Laptop (1280 × 720), Tablet (768 × 1024), Mobile (390 × 844) with full-page visual artifacts.
- [x] Synchronized `index.html` with `login.html`: wired `forgot-password.html` link, activated OAuth provider redirects (`/auth/oauth/{provider}/authorize`), and mounted OAuth error query param banners (`checkUrlParams`).
- [x] Mounted `StaticFiles` at `/uploads` in `app/main.py` ensuring uploaded pet avatars from local asset storage are served directly.
- [x] Verified full owner recovery journey: authentication, dashboard metrics (pets, tags, lost status, unread alerts), pet list, smart tag list, real-time unread alert polling, and Google Maps last scan inspection with 5 km uncertainty circle.
- [x] Verified finder journey: universal `/found` QR entrypoint, manual serial lookup, location consent modal, privacy-preserving coarse area fallback, pet profile resolution, direct `tel:` and WhatsApp links, and accurate "✓ Scan Recorded" acknowledgement.
- [x] Account settings verification: profile status, verified phone badge, public disclosure consent status, independent urgent scan alert preferences (SMS & WhatsApp), and anti-lockout OAuth unlinking protection.
- [x] Quality gates: Ruff 100% clean, Mypy 100% clean across 57 source files, Pyrefly 0 errors across app and tests, full pytest test suite passing.
- [x] Demo environment integrity: `furever_demo` database clean at Migration 012 with verified backup, `furever` development database untouched at Revision 005.

**Frontend Modernization — Phase 1: Frontend API Infrastructure**
- [x] Live OpenAPI 3.1 verification: retrieved `http://localhost:8000/openapi.json` and verified all 53 registered endpoints.
- [x] TypeScript API contract generation: generated 3,979 lines in `frontend/src/lib/api/types.ts` via `openapi-typescript` v7.13.0 with reproducible script `npm run generate:api-types`.
- [x] Base URL environment configuration: created `frontend/.env.example` and git-ignored `frontend/.env.local` pointing to `http://localhost:8000/api/v1` with runtime validation in `src/lib/api/config.ts`.
- [x] Typed HTTP client layer: implemented `src/lib/api/client.ts` supporting GET/POST/PUT/PATCH/DELETE, JSON bodies, multipart FormData uploads, credentials: "include", query param serialization, timeouts, and signal cancellation.
- [x] RFC 9457 Problem Details error translation: built `src/lib/api/errors.ts` parsing backend problem responses and Pydantic validation errors into semantic `ApiError` instances.
- [x] SSR request-scoped cookie forwarding: implemented `src/lib/api/server.ts` providing concurrency-safe `createServerApiClient` for TanStack Start SSR loaders without cross-user leakage.
- [x] TanStack Query setup: implemented `src/lib/api/query-client.ts` (`createAppQueryClient`) with per-request cache isolation, non-idempotent mutation protection (retry: false), and smart retry skipping 4xx client errors.
- [x] Verification: Vitest 14/14 tests passing across 3 test files, strict `tsc --noEmit` 0 errors, and clean Vite/Nitro production builds.

**Frontend Modernization — Phase 2: Real Authentication & Protected Routes**
- [x] Typed authentication service: implemented `src/lib/api/auth.ts` providing `loginUser`, `registerUser`, `refreshSession`, `getCurrentUser`, and `logoutUser`.
- [x] Registration interface integration: connected `frontend/src/routes/sign-in.tsx?mode=register` to `POST /api/v1/auth/register` with email, password (min 12 chars), mandatory 18+ adult confirmation (`is_adult_confirmed: true`), and consent versioning (`consent_version: "v1.0"`).
- [x] Web cookie login integration: connected `frontend/src/routes/sign-in.tsx` to `POST /api/v1/auth/web/login` with credentials, `remember_me` handling, and HttpOnly cookie reception (`access_token` and `refresh_token`).
- [x] Session refresh deduplication: implemented mutex-backed `refreshSession()` collapsing concurrent 401 triggers into a single `POST /api/v1/auth/web/refresh` request.
- [x] Automatic session recovery: `getCurrentUser()` automatically attempts silent session refresh on 401 before redirecting.
- [x] Protected routes with TanStack Router: implemented `beforeLoad` authentication guard in `frontend/src/routes/dashboard.tsx` redirecting unauthenticated visitors to `/sign-in` with open-redirect safe `redirect` query parameter.
- [x] Logout integration: wired Sign Out action in `frontend/src/routes/dashboard.tsx` to `POST /api/v1/auth/web/logout`, clearing server-side refresh sessions and flushing client query caches.
- [x] Automated testing: added 13 Vitest unit tests in `src/lib/api/auth.test.ts` covering login, registration, validation, rate limiting, refresh deduplication, and logout.
- [x] Live backend verification: verified against running FastAPI backend at `http://localhost:8000/api/v1` and `furever_demo` database (demo owner: `demo.owner@furever.com`).

**Frontend Modernization — Phase 2.1: Authentication Verification & Hardening**
- [x] Complete email OTP verification flow: implemented typed `verifyEmailOtp` and `requestEmailVerificationChallenge` in `frontend/src/lib/api/auth.ts` connecting to `POST /api/v1/auth/email/verify` and `POST /api/v1/auth/email/verification-challenges`.
- [x] Verification interface in `sign-in.tsx`: added `mode="verify"` supporting 6-digit numeric OTP code input, `challenge_id` parameter prefill/entry, 60s resend cooldown countdown, semantic error display, and immediate transition to login upon activation.
- [x] Unverified user login prompt: added automated detection for unverified accounts in login flow, displaying a direct link to the OTP verification screen with prefilled email.
- [x] Open-redirect protection: implemented `sanitizeRedirectUrl()` strictly validating path formats and rejecting protocol-relative URLs (`//evil.com`), external schemes (`http:`, `https:`), backslash bypasses (`/\evil.com`), control characters, and dangerous schemes (`javascript:`, `data:`). Added 6 dedicated unit tests in `src/lib/api/auth.test.ts`.
- [x] Concurrency-safe SSR authentication: implemented `frontend/src/lib/api/auth-server.ts` leveraging TanStack Start `createServerFn` to safely access incoming request cookies via `getRequestHeader("cookie")` and delegate to `createServerApiClient()`. Cookies are bound strictly to backend origin `http://localhost:8000/api/v1` with zero cross-request leakage.
- [x] Full Playwright browser acceptance testing (`scripts/verify_phase_2_1_auth_playwright.py`): verified all 10 authentication lifecycle steps against live services.
- [x] Quality & regression gates: 37/37 Vitest tests passing in frontend, strict TypeScript typecheck clean (0 errors), Vite/Nitro production build passing, and 40/40 backend auth pytest tests passing.

**Frontend Modernization — Phase 2.2: Google & Apple OAuth Integration**
- [x] Public OAuth availability inspection & endpoint: added `GET /api/v1/config/oauth` in `backend/app/api/v1/config_router.py` returning safe boolean flags (`google_enabled`, `apple_enabled`) without exposing secrets.
- [x] Frontend OAuth integration service: implemented `getOAuthConfig`, `getOAuthAuthorizationUrl`, `initiateOAuthLogin`, and `formatOAuthErrorMessage` in `frontend/src/lib/api/auth.ts` and `client.ts`.
- [x] Social login buttons in `frontend/src/routes/sign-in.tsx`:
  - Dynamically wired Google and Apple sign-in buttons with loading states (`aria-busy`), duplicate click prevention, and tooltips.
  - Gracefully renders "(coming soon)" disabled state with explanatory tooltips when provider credentials are unconfigured in the active environment.
- [x] OAuth error & cancellation feedback: added query parameter parsing (`?error=...`, `?email=...`) in `sign-in.tsx` routing. Renders semantic `[role="alert"]` alerts for user cancellation (`access_denied`), collision (`account_exists_link_required` with email prefill), expired sessions (`state_expired`), and unconfigured providers.
- [x] Backend redirect hardening: updated `_get_error_redirect` in `backend/app/modules/auth/router.py` ensuring error responses redirect cleanly back to `http://localhost:3000/sign-in` when originating from the frontend while preserving `/login.html` legacy fallback.
- [x] Automated frontend test suite: created `frontend/src/lib/api/oauth.test.ts` covering URL generation, redirect sanitization, config querying, error code translations, and browser redirection initiation (14/14 tests passing; total frontend tests: 51/51 passing).
- [x] Automated browser acceptance test: created and executed `scripts/verify_phase_2_2_oauth_playwright.py` verifying button rendering, authorization flow invocation, error alerts, genuine session cookie dashboard access, reload persistence, sign-out revocation, and unauthenticated redirection.
- [x] Classification of OAuth providers:
  - Google: **Implemented but awaiting credentials** (infrastructure complete, awaiting rotated production client secret).
  - Apple: **Implemented but awaiting credentials** (infrastructure complete, awaiting Apple Developer portal Services ID, Team ID, Key ID, and private key).

**Commerce Phase — Database Schema Extension Only**
- [x] Verified pre-migration backup: created and verified `data/backups/furever_demo_backup_pre_commerce_012.dump` (61,775 bytes, 52 database items).
- [x] SQLAlchemy commerce models: created `backend/app/modules/commerce/models.py` defining `Product`, `ProductVariant`, `Cart`, `CartItem`, `Order`, `OrderItem`, `Payment`, and `PaymentWebhookEvent`.
- [x] Integer minor units currency convention: monetary amounts represented strictly as `BigInteger` with `>= 0` check constraints (`price_minor_units`, `subtotal_minor_units`, `shipping_minor_units`, `discount_minor_units`, `tax_minor_units`, `total_minor_units`, `amount_minor_units`).
- [x] Active cart partial unique index: implemented `uq_active_cart_per_user` on `carts(user_id) WHERE status = 'active'` ensuring at most one active cart per user.
- [x] Purchase-time snapshot immutability: `order_items` stores frozen product name, SKU, selected size/colour, quantity, and unit price with foreign keys configured to `ON DELETE SET NULL`.
- [x] Legal financial audit protection: configured `ON DELETE RESTRICT` on `orders.user_id` preventing hard deletion of customers with order history.
- [x] Webhook idempotency ledger: configured `uq_payment_webhook_provider_event` on `payment_webhook_events(provider, provider_event_id)` preventing duplicate webhook processing.
- [x] Alembic migration `013_create_commerce_tables.py`: verified clean bidirectional migration (`012 -> 013 -> 012 -> 013`) on `furever_test` and upgraded `furever_demo` to revision `013`.
- [x] Database schema integration test suite: implemented `backend/tests/integration/test_commerce_schema.py` (11/11 tests passing).
- [x] Quality & regression checks: Ruff 100% clean, Mypy 100% clean, 35/35 core backend unit and integration tests passing.
- [x] Strict scope enforcement: zero frontend modifications, zero API route additions, and existing demo data (`furever_demo`, `demo.owner@furever.com`) 100% preserved.

**Commerce Phase — Backend Implementation Phase 1: Commerce API & Services**
- [x] Pre-implementation DB backup: `data/backups/furever_demo_backup_pre_commerce_api_013.dump` (87,288 bytes, verified).
- [x] Product media metadata migration `014_add_product_media_metadata.py`: added `tagline`, `image_url`, `gallery_urls`, and `highlights` to `products`; verified bidirectional migration on `furever_test` and upgraded `furever_demo` to `014`.
- [x] Product catalogue APIs: implemented `GET /api/v1/products` and `GET /api/v1/products/{slug}` filtering `is_published=True` & `is_active=True` with variants, sizes, colours, and minor-unit pricing.
- [x] Idempotent catalog seed (`backend/app/modules/commerce/seed.py`): seeded 3 collars (`powder-blue`, `blush-pink`, `charcoal`) and 12 size variants (`XS`–`L`) as unpublished drafts (`is_published=False`) pending SKU, stock, and hosted image confirmation.
- [x] Authenticated shopping cart APIs: implemented `GET/DELETE /api/v1/cart`, `POST /api/v1/cart/items`, `PATCH/DELETE /api/v1/cart/items/{item_id}` with ownership isolation and server-side totals.
- [x] Orders & concurrency-safe inventory: implemented `POST/GET /api/v1/orders` and `GET /api/v1/orders/{order_id}` with idempotency keys, immutable `OrderItem` snapshots, `SELECT ... FOR UPDATE` (`populate_existing=True`) stock locking, and explicit `422` block when shipping/tax rules are unconfigured.
- [x] Provider-independent payment & webhook abstraction: implemented `PaymentProvider` ABC, `UnconfiguredPaymentProvider` (503 default), test-only `FakeTestPaymentProvider`, `POST/GET /api/v1/orders/{order_id}/payments`, and `POST /api/v1/webhooks/payments/{provider_name}` with HMAC verification, replay dedup, and monotonic transitions.
- [x] Quality & test gates: Ruff clean, Mypy clean (9 source files), and 59/59 pytest tests passing (9 new commerce API/contract tests, 11 schema tests, 39 existing backend regression tests).

**Commerce / Infrastructure Phase 2 — Supabase PostgreSQL Integration**
- [x] Engine & SSL support (`backend/app/infrastructure/db.py`, `app/core/config.py`): added `prepare_asyncpg_connection()` stripping libpq-only `sslmode`/`sslrootcert` query params, preserving URL-encoded password characters, auto-enabling SSL for `.supabase.co`/`.supabase.com`, supporting `DB_SSL_MODE` & `DB_SSL_CA_FILE`, and lowering default pool limits to `DB_POOL_SIZE=5`, `DB_MAX_OVERFLOW=5`.
- [x] Alembic asyncpg SSL & password-safe config (`backend/migrations/env.py`): integrated `prepare_asyncpg_connection()` and `%`-escaping for `sqlalchemy.url`.
- [x] Docker Compose & env staging (`compose.yaml`, `.env.example`): wired `api` and `worker` to share `${DATABASE_URL}` and SSL/pool env vars while preserving local Postgres fallback; documented placeholder Supabase URLs in `.env.example`.
- [x] Verification & tests (`backend/tests/unit/test_db_supabase.py`): 24/24 targeted tests passing (`test_db_supabase.py`, `test_config.py`, `test_readiness.py`, `test_commerce_api.py`), Ruff & Mypy clean.
- [ ] Remote Supabase migration & live SSL check: **staged / blocked** awaiting Supabase `DATABASE_URL` credentials in Git-ignored `.env` / `.env.supabase` (local `furever_demo` and `furever_test` remain intact at revision `014`).

**Backend Implementation Phase 3 — Pet Deletion API**
- [x] Soft-delete migration `015_add_pet_deleted_at.py`: added nullable `deleted_at` and `ix_pets_owner_deleted` to `pets` (verified bidirectional on `furever_test`; upgraded `furever_demo` to `015`).
- [x] `DELETE /api/v1/pets/{pet_id}` (`backend/app/modules/pets/router.py`, `services.py`): enforces auth & ownership (`404` IDOR/missing/already-deleted), blocks deletion with `409 Conflict` when a smart tag is actively assigned, preserves `scan_events`, `notifications`, and `tag_claims`, and rolls back cleanly on failure.
- [x] Verification: Ruff clean, Mypy clean (5 files), 7/7 new tests in `tests/integration/test_pet_deletion.py` and 38/38 combined pet/tag/finder/upload tests passing.

**Backend Implementation Phase 4 — User Data Export API**
- [x] `GET /api/v1/account/data-export` (`backend/app/modules/account/`): authenticated downloadable JSON export (`Cache-Control: no-store, private`, `Content-Disposition: attachment`) covering account, OAuth providers, consents, active & soft-deleted pets, visibility settings, media metadata, tags/assignments, generalized scans, notifications/deliveries, carts, orders, payments, and shipping addresses.
- [x] Security & privacy exclusions: excludes password hashes, OTP/session/reset tokens, tag PIN hashes/HMACs, IP/UA hashes, raw webhook payloads, and other users' data; ignores caller-supplied `user_id` params.
- [x] Verification: Ruff clean, Mypy clean (5 files), 4/4 new export tests in `tests/integration/test_user_data_export.py` and 49/49 combined export/pet/commerce/auth/tag/finder/notification tests passing.

**Backend Implementation Phase 6A — Security Hardening Prerequisites**
- [x] Refresh-token rotation hardening (`backend/app/infrastructure/token_rotation.py`, `app/modules/auth/services.py`): `rotate_refresh_token()` checks `User.status` with `FOR SHARE`, revokes active sessions on missing/non-active users, and `refresh_access_token()` writes Redis `revoked:token:{sid}` and rejects with `ValueError("Account is not active")`.
- [x] Finder resolution hardening (`backend/app/modules/finder/services.py`): excludes soft-deleted pets (`deleted_at IS NOT NULL`) and non-active/missing owners with neutral response before creating `ScanEvent`/`Notification` rows, and fixes exhausted SQLAlchemy `Result` cursor bug on duplicate-assignment check.
- [x] Notification outbox worker revalidation (`backend/app/modules/notifications/services.py`): `process_outbox_queue()` revalidates `User.status == "active"` per task before dispatch and suppresses/redacts ineligible rows without PII logs.
- [x] Storage deletion hardening (`backend/app/modules/storage/provider.py`): added `StorageDeletionError`, key/URL validation, local path-traversal containment, explicit `S3StorageProvider.delete_file()` failure when unconfigured (`client is None`), and idempotent 404/`NoSuchKey` handling.
- [x] Verification (`backend/tests/integration/test_phase_6a_security_hardening.py` + regression suites): Ruff clean, Mypy clean (5 source files), 90/90 pytest tests passing, report written to `docs/PHASE_6A_SECURITY_HARDENING_REPORT.md` (Alembic remains at `015`).

**Backend Implementation Phase 6A.1 — Notification Dispatch Concurrency & Deletion-Safety Hardening**
- [x] Two-phase claim & per-task `FOR SHARE` owner coordination (`backend/app/modules/notifications/services.py`): claims due rows with `FOR UPDATE SKIP LOCKED` into `"processing"` (`PROCESSING_LEASE_SECONDS = 120`) and commits before acquiring `SELECT status FROM users WHERE id = :owner_id FOR SHARE` per task, preventing AB-BA deadlocks with Phase 6C `users FOR UPDATE` deactivation and serializing dispatch vs deactivation.
- [x] Terminal cancellation semantics (`backend/app/modules/notifications/models.py`, `schemas.py`, `services.py`): introduced terminal `"cancelled"` status (no migration required) for deactivated/missing owners while preserving `"failed"` strictly for exhausted provider retries and resetting `"pending"` on backoff retries.
- [x] S3 deletion contract review (`backend/app/modules/storage/provider.py`): documented idempotent `False` (already absent) vs `StorageDeletionError` (unconfigured/remote error) contract on `StorageProvider.delete_file()`.
- [x] Verification (`backend/tests/integration/test_phase_6a1_notification_concurrency.py` + regression suites): Ruff clean, Mypy clean (4 source files), 100/100 pytest tests passing on `furever_test`, report written to `docs/PHASE_6A1_NOTIFICATION_CONCURRENCY_REPORT.md` (Alembic remains at `015`).

**Backend Implementation Phase 6B — Account Deletion Schema & Database Migration**
- [x] User lifecycle columns (`backend/app/modules/auth/models.py`, `migrations/versions/016_account_deletion_schema.py`): added nullable `TIMESTAMPTZ` columns `deletion_requested_at`, `scheduled_purge_at`, and `deleted_at` to `users`.
- [x] `AccountDeletionAudit` table & model (`account_deletion_audits`): created pseudonymous audit table with `ON DELETE RESTRICT` FK to `users.id`, lifecycle/timestamp `CHECK` constraints, `ix_account_deletion_audits_user_id`, partial purge index `ix_account_deletion_audits_pending_purge`, and partial unique index `uq_account_deletion_audits_one_pending_per_user`.
- [x] Backup, reversibility & verification: created/verified `data/backups/furever_test_pre_016.dump`, verified `015 -> 016 -> 015 -> 016` on disposable `furever_mig_check`, upgraded `furever_test` to `016` (`furever_demo` untouched at `015`), Ruff clean, Mypy clean (`1` source file), `100/100` pytest tests passing (`test_phase_6b_schema_migration.py` + regression suites), and report written to `docs/PHASE_6B_SCHEMA_MIGRATION_REPORT.md`.

**Phase 6C — Pre-Implementation Assessment (Read-Only)**
- [x] Completed read-only architecture, concurrency, legal/retention, and implementation-planning assessment in `docs/PHASE_6C_PRE_IMPLEMENTATION_ASSESSMENT.md` (no code, migrations, or databases modified).
- [x] Completed read-only Phase 6C technical design correction review in `docs/PHASE_6C_TECHNICAL_DESIGN_CORRECTIONS.md` covering access-token non-resurrection, account-status enforcement (`serve_uploaded_file`, `record_finder_scan`, `require_active_user`), `rotate_refresh_token` lock-order fix, durable two-phase media cleanup, and independent HMAC deletion-ledger design.

**Backend Implementation Phase 6C-0A — Authentication & Session Concurrency Hardening**
- [x] Lock-order alignment (`backend/app/infrastructure/token_rotation.py`): updated `rotate_refresh_token()` to peek session metadata unlocked, acquire `users FOR SHARE` first, verify active user, then acquire `refresh_sessions FOR UPDATE` second and revalidate safely.
- [x] Session-creation serialization (`backend/app/modules/auth/services.py`): hardened `create_session_for_user()` (covering password login + Google/Apple OAuth) to hold `users FOR SHARE` and verify `status == "active"` through `commit()`.
- [x] Fail-closed Redis revocation primitives (`backend/app/infrastructure/logout.py`, `app/modules/auth/security.py`, `router.py`): added `revoke_access_token_sid()`, `is_session_revoked()`, and `revoke_all_user_sessions()` (`960s` TTL covering `active` + recently consumed SIDs; never clearing `revoked:token:{sid}` on restoration; propagating `SessionRevocationError` -> `HTTP 503`).
- [x] Verification (`backend/tests/integration/test_phase_6c0a_auth_session_hardening.py` + regression suite on `furever_test`): `98/98` tests passing, Mypy clean (5 source files), Ruff clean on 4 modified source files + new test file (6 pre-existing OAuth redirect `S110`/`BLE001` lints in `router.py`), report written to `docs/PHASE_6C_0A_AUTH_SESSION_HARDENING_REPORT.md` (`furever_test=016`, `furever_demo=015`).

**Backend Implementation Phase 6C-0B — Active-Account Request Enforcement & Media Access Hardening**
- [x] Active-account DB enforcement (`backend/app/modules/auth/security.py`): `get_current_user()` and `get_optional_user()` validate JWT + fail-closed Redis revocation + PostgreSQL `User.status == "active"` under `users FOR SHARE` on the shared request-scoped `AsyncSession` (`401`/`403`/`503`).
- [x] Cart mutation lock retention (`backend/app/modules/commerce/services.py`): added `commit=False` savepoint mode to `get_or_create_active_cart()` for `add_cart_item()` and `clear_cart()` so `users FOR SHARE` is retained through the outer `commit()`.
- [x] Media authorization hardening (`backend/app/main.py`): hardened `serve_uploaded_file()` with `relative_to()`, `Pet.deleted_at.is_(None)` + `User.status == "active"` join, and `404` rejection for missing/deleted/inactive-owner pets.
- [x] Verification (`backend/tests/integration/test_phase_6c0b_active_account_media.py` + regressions on `furever_test`): `74/74` tests passing (32/32 targeted suite), Ruff clean, Mypy clean (3 source files), report written to `docs/PHASE_6C_0B_ACTIVE_ACCOUNT_MEDIA_HARDENING_REPORT.md` (`furever_test=016`, `furever_demo=015`).

**Backend Implementation Phase 6C-0C — Finder Resolution & Scan Concurrency Hardening**
- [x] `resolve_finder_profile()` hardening (`backend/app/modules/finder/services.py`): acquires `users FOR SHARE` before post-lock revalidation (`pets`, `tags`, `tag_assignments`) and retains the lock atomically through `ScanEvent`/`Notification`/`NotificationOutbox` `commit()`.
- [x] `record_finder_scan()` hardening (`backend/app/modules/finder/services.py`): runs coordinate generalization and external geocoding unlocked before acquiring `users FOR SHARE`, revalidating owner/pet/tag/assignment consistency and scoping `ScanEvent` updates by both `tag_id` and `pet_id`.
- [x] Verification (`backend/tests/integration/test_phase_6c0c_finder_concurrency.py` + regressions on `furever_test`): `85/85` tests passing, Ruff clean, Mypy clean (`1` source file), report written to `docs/PHASE_6C_0C_FINDER_CONCURRENCY_HARDENING_REPORT.md` (`furever_test=016`, `furever_demo=015`).

**Backend Implementation Phase 6C-0E — Tag Assignment & Service-Layer Concurrency Hardening**
- [x] Direct service-layer active-owner enforcement (`backend/app/modules/auth/security.py`, `app/modules/pets/services.py`, `app/modules/tags/services.py`): added `require_active_owner()` (`users FOR SHARE`) at the start of `create_pet`, `update_pet`, `update_lost_mode`, `delete_pet`, `claim_tag`, `assign_tag_to_pet`, and `unassign_tag_from_pet`.
- [x] Global lock ordering & Finder `TagAssignment FOR SHARE` retention (`app/modules/finder/services.py`, `app/modules/pets/services.py`, `app/modules/tags/services.py`): aligned row locks to `users -> pets -> tags -> tag_claims -> tag_assignments -> notification_outbox` and retained active `TagAssignment FOR SHARE` in Finder through commit.
- [x] Partial unique indexes & migration `017` (`app/modules/tags/models.py`, `migrations/versions/017_enforce_active_tag_uniqueness.py`): added `uq_tag_assignments_one_active_per_tag` and `uq_tag_claims_one_current_per_tag`, backed up `data/backups/furever_test_pre_017.dump`, verified `016 <-> 017` on disposable `furever_mig_check`, and upgraded `furever_test` to `017` (`furever_demo` untouched at `015`).
- [x] Verification (`backend/tests/integration/test_phase_6c0e_tag_assignment_concurrency.py` + full regression suite on `furever_test`): Ruff clean, Mypy clean (`6` source files), `99/99` tests passing, and report written to `docs/PHASE_6C_0E_TAG_ASSIGNMENT_CONCURRENCY_REPORT.md`.

**Backend Implementation Phase 6C-0F — Password Change & Reset Session Revocation Consistency**
- [x] Canonical fail-closed revocation (`backend/app/infrastructure/logout.py`, `app/modules/auth/services.py`, `app/modules/auth/router.py`): added `exclude_sid` to `revoke_all_user_sessions()`, updated `change_password()` (preserving `current_user.sid`) and `reset_password_with_token()` (revoking all active + recently-consumed SIDs) to use `960s` TTL and propagate `SessionRevocationError` -> `HTTP 503` with `await db.rollback()`.
- [x] Verification (`backend/tests/integration/test_phase_6c0f_password_session_revocation.py` + auth/reset/session regressions on `furever_test`): Mypy clean (`3` source files), Ruff clean on `logout.py`/`services.py`/tests (6 pre-existing OAuth redirect lints in `router.py`), `77/77` tests passing (`furever_test=017`, `furever_demo=015`), and report written to `docs/PHASE_6C_0F_PASSWORD_SESSION_REVOCATION_REPORT.md`.

**Phase 6C-0G — Consolidated Account Lifecycle Readiness Audit (Read-Only)**
- [x] Completed strictly read-only audit across Phases 6C-0A through 6C-0F (`docs/PHASE_6C_0G_ACCOUNT_LIFECYCLE_READINESS_AUDIT.md`): verdict **CONDITIONALLY READY** (`0` CRITICAL/HIGH blockers; `2` MEDIUM and `2` LOW findings documented; `furever_test=017`, `furever_demo=015` untouched).

**Release Blocker Batch 1 — WhatsApp-Only Delivery, Supabase Pooler, Maps & Storage Readiness**
- [x] WhatsApp-only notification & OTP (`backend/app/modules/notifications/services.py`, `app/modules/sms/provider.py`, `app/modules/auth/phone_service.py`, `app/core/config.py`): un-nested `scan_alert_whatsapp` from `sms_alerts_enabled`; switched `request_phone_challenge()` to `WhatsAppProvider.send_verification_otp()` using `TWILIO_WHATSAPP_AUTH_CONTENT_SID` with `503` + challenge revocation on failure.
- [x] Supabase pooler, Maps & storage hardening (`app/infrastructure/db.py`, `migrations/env.py`, `app/core/config.py`, `app/modules/storage/provider.py`, `app/main.py`, `compose.yaml`, `.env.example`): added `DB_POOL_MODE=transaction` (`statement_cache_size=0`), `Settings.production_readiness_issues()`, explicit `StorageUploadError` on unconfigured S3 uploads, and `./data/uploads` volume mount.
- [x] Verification (`backend/tests/integration/test_release_blocker_batch_1.py` + targeted regressions on `furever_test`): Ruff clean, Mypy clean (`9` source files), `86/86` tests passing (`furever_test=017`, `furever_demo=015`), report written to `docs/PHASE_RELEASE_BLOCKER_BATCH_1_REPORT.md`.
- [ ] Remaining external/non-backend launch blockers: wire `pawww-pet-care-market-main` to FastAPI APIs + Google Maps JS `Circle`, provision Supabase (8 GB) + Redis + HTTPS hosting, configure live Twilio WhatsApp + rotated Google Maps/OAuth credentials, and run live WhatsApp/OAuth/physical QR-NFC sign-off checks.

**Phase 2 — Supabase Cloud Production Database & Deployment Preparation**
- [x] Pre-migration DB & backup verification: inventoried exact row counts (`furever_demo` at `015` has 16 users / 4 pets / 2 tags / 9 scans / 3 draft products / 12 variants / 17 local PNGs; `furever_test` at `017` has 0 rows), verified `pg_restore` into disposable `furever_restore_check`, and documented clean-init cutover strategy.
- [x] Production API/Redis/CORS hardening (`backend/app/core/config.py`, `app/main.py`, `app/infrastructure/redis.py`, `.env.example`): added `CORS_ALLOWED_ORIGINS` (disabling dev localhost origins/regex in production), Redis `socket_timeout`/`health_check_interval` for `rediss://`, Ruff/Mypy clean, `21/21` targeted tests passing, report written to `docs/PHASE_2_SUPABASE_PRODUCTION_MIGRATION_REPORT.md`.

**Phase 3 — Supabase Production Database Provisioning & Controlled Migration**
- [x] Provisioning preflight gate (`docs/PHASE_3_SUPABASE_PRODUCTION_MIGRATION_REPORT.md`): verified `D:\Furrever\.env.supabase` does not exist (`False`), `.gitignore` covers `.env.*`, Alembic head is `017 (head)`, and `furever_test=017` / `furever_demo=015` remain untouched.
- [ ] Blocked pending operator provisioning: create Supabase PostgreSQL project (~8 GB), populate Git-ignored `D:\Furrever\.env.supabase` (`DATABASE_URL`, `DB_POOL_MODE`, `DB_SSL_MODE=verify-full`, `DB_SSL_CA_FILE`), run `alembic upgrade head` (`017`), verify remote schema/backups, and execute live smoke tests.

---

**Phase 6D-0B — Backend Production Configuration & Deployment Readiness**
- [x] Added `ALLOWED_HOSTS: list[str] = ["*"]` setting to `config.py` (explicit domain list in production).
- [x] Added `TrustedHostMiddleware` (opt-in; only installed when `ALLOWED_HOSTS != ["*"]`) to `main.py`.
- [x] Added `add_security_headers` HTTP middleware (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `X-XSS-Protection`, `HSTS` in production) to `main.py`.
- [x] Added structured startup config summary log to `lifespan()`: environment, pool mode, storage, WhatsApp provider, in-process worker flag, production readiness issue count. Each issue individually logged at WARNING.
- [x] Hardened `Dockerfile`: `pip install .` (no dev deps in production image), `HEALTHCHECK` directive on `/health`.
- [x] Added `healthcheck` block to `compose.yaml` `api` service.
- [x] Confirmed already correct (no changes needed): `pool_pre_ping=True`, `pool_recycle=1800`, Redis timeouts, `/ready` bounded waits, `/health` liveness, `X-Request-ID`, `CORS`, outbox worker cancellation, `USER appuser`, `restart: unless-stopped`, `ENABLE_IN_PROCESS_OUTBOX_WORKER=false` in compose, structured JSON logging.
- [x] Verification: Ruff clean, Mypy clean (2 source files), 22/22 tests passed (`furever_test=017`, `furever_demo=015` unchanged). Report: `docs/PHASE_6D_0B_PRODUCTION_DEPLOYMENT_READINESS_REPORT.md`.

**Phase 6D-1A — Deployment Packaging & Operational Verification**
- [x] Fixed runtime dependency packaging (`backend/pyproject.toml`): moved `httpx>=0.28.0` from `dev` optional extras to core `dependencies` so production Docker image (`pip install .`) boots cleanly without dev dependencies.
- [x] Fixed Compose DB networking & worker lifecycle (`compose.yaml`): switched `api` and `worker` `DATABASE_URL` to `${COMPOSE_DATABASE_URL:-postgresql+asyncpg://postgres:postgres@db:5432/furever_demo}` (preventing host `.env` `localhost:5432` from overriding container-to-`db` networking), added `worker` Redis healthcheck, and added `stop_grace_period: 35s` matching `SHUTDOWN_TIMEOUT=30.0`.
- [x] Verified Docker build, Compose runtime, API `/health` + `/ready` + security headers + `alembic current` (`015` in demo), invalid prod config fail-safe, worker graceful `SIGTERM` shutdown & restart, media persistence across `api` restart, and `pg_dump` -> isolated `pg_restore` (`017`, `25` tables) -> `DROP DATABASE`.
- [x] Updated `docs/ARCHITECTURE.md` Section 7.1 with operational runbook (local Docker Compose vs. production).
- [x] Verification: Ruff clean, Mypy clean (`3` files), 43/43 unit/6D-0B/readiness tests + 9/9 Batch 1 tests passed (`furever_test=017`, `furever_demo=015` unchanged).

**Phase 6D-1B — Deployment Verification Gaps & Environment Safety**
- [x] Worker heartbeat healthcheck (`backend/scripts/notification_worker.py`, `compose.yaml`): added loop-progress heartbeat file + Redis + PostgreSQL `SELECT 1` `check_worker_health()`, verified healthy (`True`) and stale (`False`) in live container and unit tests (`test_worker_health.py`).
- [x] Live worker job & real upload verification: verified `furrever-worker-1` claimed/processed `scan_alert_whatsapp` (`LoggingWhatsAppProvider`, no Twilio call) and scheduled 30s retry on controlled failure; verified `POST /api/v1/pets/{pet_id}/photo` (200 valid PNG, 422 invalid MIME, 422 >5 MiB, 401 unauth, 200 auth persisted across `api` restart) against `furever_test` (`017`).
- [x] Production DB fail-closed (`backend/app/core/config.py`): rejected any `postgres:postgres@` credentials and `/furever_demo` in `ENVIRONMENT=production`.
- [x] Public domain consistency: updated public-facing host examples/fixtures to `pawgangs.com` / `api.pawgangs.com`.
- [x] Verification: Compose valid, Ruff clean, Mypy clean (`2` source files), `46/46` tests passed (`furever_test=017`, `furever_demo=015` unchanged). Report: `docs/PHASE_6D_1B_DEPLOYMENT_GAPS_ENV_SAFETY_REPORT.md`.

**Phase 6D-2 — Final Backend Release Review & Release Candidate Preparation**
- [x] Disposable `furever_demo` migration verification: restored into `furever_demo_rc_6d2`, upgraded `015 -> 017 (head)`, verified 25 tables, existing demo rows, and all 3 partial unique indexes, then dropped disposable DB (`furever_test=017` and `furever_demo=015` untouched).
- [x] Regression & static checks: `88/88` unit tests passed, `57/57` integration workflow tests passed, Ruff clean, Mypy clean (`3` source files), Compose config valid, `COMMERCE_CHECKOUT_ENABLED=False` / `PAYMENT_PROVIDER="unconfigured"` confirmed.
- [x] Release Candidate packaged: `docs/RELEASE_CANDIDATE_BACKEND.md` and `docs/PHASE_6D_2_FINAL_RELEASE_REVIEW_REPORT.md` (0 P0/P1 blockers; external Supabase/Maps/Twilio/Razorpay/frontend integrations remain deferred).

**Phase 7 — Complete Frontend Implementation, Backend Integration & Product Release**
- [x] Built typed frontend API integration layer (`pets.ts`, `tags.ts`, `finder.ts`, `notifications.ts`, `commerce.ts`) and 401 auto-refresh in `client.ts` / `auth.ts`.
- [x] Wired `/sign-in` (registration confirmation, forgot/reset password, `/terms`, `/privacy`), `/dashboard` (real Pets CRUD, photo upload, Tag claim/assign/unassign, Lost mode, Visibility switches, Last scan, Scan history, Notifications, Account settings), `/find` + `/tag/$serial` (real finder resolution + privacy-safe geolocation), and `/collars` + `/collars/$slug` + `CartSheet` + `/orders/$orderId` (checkout safely disabled).
- [x] Completed public-facing **Pawgangs** rebrand across routes, components, metadata, and legal pages (preserving internal `furrever` identifiers).
- [x] Verification: `tsc --noEmit` exit `0`, `npm run build` passed (client + SSR + Nitro), `54/54` Vitest tests passed, live SSR routes verified (`200` public, `307` `/dashboard` auth redirect). Report: `docs/PHASE_7_COMPLETE_IMPLEMENTATION_REPORT.md`.

**Phase 8 — Complete System-Wide Audit, Remediation, E2E Verification & Production Readiness**
- [x] Fixed P1 backend cart reload identity-map bug (`backend/app/modules/commerce/services.py`: added `populate_existing=True` to `_load_active_cart()`) + added regression test (`backend/tests/integration/test_commerce_api.py`).
- [x] Fixed P1 frontend finder geolocation consent semantics (`frontend/src/components/finder/FinderRecoveryView.tsx` + `FinderRecoveryView.test.tsx`), removed fake footer newsletter toast & added legal links (`SiteFooter.tsx`), wired auth-aware header navigation (`SiteHeader.tsx`), fixed ESLint `no-control-regex` (`lib/api/auth.ts`), and narrowed silent OAuth error-callback catches (`backend/app/modules/auth/router.py`).
- [x] Verified live E2E Customer Journeys 1–10 against rebuilt Docker `api` + `furever_test` (`017`) + Redis with clean teardown (`E2E_CLEANUP_COMPLETE`), and confirmed all 5 Docker Compose services `(healthy)` (`furever_test=017`, `furever_demo=015` untouched).
- [x] Final verification: Ruff `All checks passed!`, Mypy `Success: no issues found in 68 source files`, Pytest `428 passed, 2 warnings` (`tests/`), `tsc --noEmit` exit `0`, targeted ESLint exit `0`, Vitest `56/56` passed (`7/7` files), Nitro production build exit `0` (`RAYON_NUM_THREADS=1`), and live SSR route check passed. Report: `docs/PHASE_8_SYSTEM_VERIFICATION_AND_PRODUCTION_READINESS_REPORT.md` (Verdict: **CONDITIONAL GO**; Supabase, Maps keys, live Twilio WhatsApp, Razorpay, and Cloudflare prod deployment remain deferred).

**Final Production Quality Closure**
- [x] Reconciled 19-section weighted scorecard (`7.57` initial -> `8.10` intermediate -> **`9.03`** final, 100% assessed) in `docs/FINAL_PRODUCTION_QUALITY_CLOSURE_REPORT.md`.
- [x] Workstreams A–J completed: `17/17` NFC Playwright tests on disposable `furever_e2e_closure` (`017`), WebP + SSR + CLS optimization (`309 KB` total weight, median Perf `87` / best `90`, TBT `138 ms`, CLS `0`, INP `80 ms`), `vite@8.4.0` + `zod@4.6.7` + `pip 26.3` (`0` npm audit vulns), isolated `pg_restore` proof (`4.61s`/`4.43s`, `docs/operations/BACKUP_AND_DISASTER_RECOVERY.md` updated), LocalStack S3 CRUD/failure verification, `3/3` Cloudflare Wrangler (`workerd`) tests, `5/5` WCAG 2.2 AA `axe-core` tests, `/metrics` `401` auth enforcement + `test_metrics_endpoint` update (`furever_test=017`, `furever_demo=015` preserved).

*Last updated: 2026-11-28*
