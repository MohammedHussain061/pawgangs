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
- [ ] Change password, password reset (deferred beyond Phase 2A)
- [x] Redis-backed atomic rate limiting with fail-closed security (implemented in `app/infrastructure/rate_limiter.py` via atomic Lua scripts, HMAC keys without PII, Cloudflare trusted proxy IP extraction, registration 3/IP/hr, login 5/IP/15m & 10/account/15m, challenge 3/IP/15m & 60s cooldown, verify 10/IP/15m; verified in `test_rate_limiting.py`)
- [x] Database-level consent immutability and challenge constraints (PostgreSQL trigger `trg_consent_records_immutable` blocking UPDATE/DELETE, and check constraint `ck_challenge_state_timestamps` in migration 004; verified in `test_consent_records_immutable_trigger` and `test_challenge_state_timestamp_constraint`)
- [x] Security response headers (`Cache-Control: no-store, private` and `Pragma: no-cache` middleware on all `/api/v1/auth/*` routes; verified in `test_auth_cache_control_headers`)
- [x] Production secrets and multi-worker configuration (Settings validators enforce non-dev, >=32-char keys in production; verified in `test_config.py`)
- [ ] Account deletion (real deletion) and data export (Phase 2C decision pending legal confirmation: consent records are append-only and currently prevent hard deletion of associated user rows)
- [ ] Separate staff/admin roles (an owner can never self-promote)
- [ ] OAuth login: POST /api/v1/auth/oauth/google and /apple. Verify ID token (signature via provider JWKS, iss, aud, exp, nonce). Rate limited.
- [ ] Account linking requires authenticated existing account, fresh re-authentication where appropriate and explicit confirmation; provider email verification alone never authorizes linking
- [ ] First OAuth sign-in requires 18+ confirmation and consent version before account is active
- [ ] Store Apple name and email on first sign-in; handle private relay emails
- [ ] Apple token revocation on account deletion
- [ ] Tests: forged/expired token, wrong audience, replayed nonce, verified-email-only linking attempt

- [x] Tests: authentication and security audit remediation (73 tests passed across unit and integration suites against isolated test database `furever_test`, 0 failures, ruff and mypy 100% clean)


**Phase 3: Pets, profiles, privacy**
- [ ] Multi-pet CRUD with strict object-level authorization
- [ ] All profile fields from Section 2
- [ ] Per-field visibility settings with private-by-default for sensitive fields
- [ ] Emergency contacts (private by default)
- [ ] Primary phone OTP verification; changing number clears verification; mandatory public display disclosure acknowledged before tag activation
- [ ] WhatsApp same-as-phone explicit confirmation or separate-number OTP verification; mandatory public display disclosure recorded before tag activation
- [ ] Lost/found status
- [ ] Photo upload: presigned URL, type and size validation, EXIF stripping, S3-compatible storage; at most one primary photo per pet
- [ ] Public profile projection using explicit allow-list
- [ ] Tests: one owner cannot read or change another owner's pets (IDOR), privacy projection never leaks private fields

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
- [ ] Location disclosure text with a version, and recorded consent status (`granted`, `denied`, `not_requested`)
- [ ] Browser location submission, snapped server-side to a coarse area (5 km or more)
- [x] IP-based location fallback disabled at MVP launch; GPS denied means provenance `none` (documented decision; no IP-location implementation)
- [ ] Idempotent scan creation with de-duplication window
- [ ] Owner scan history showing last-known area, not live tracking
- [ ] Owner-initiated scan-history deletion with approved legal exceptions; do not implement automated expiry in this phase
- [ ] Versioned keyed HMAC for IP/user-agent abuse correlation only where necessary; no raw values stored; define short retention and key rotation
- [ ] Tests: consent required and no raw GPS persisted; verify successful validation queues owner notification even when location is denied

**Phase 7: Public recovery profile and app links**
- [ ] Recovery profile response from the allow-list projection
- [ ] Display the verified owner phone number and WhatsApp contact on every validated recovery profile; disclose this public visibility before tag activation
- [ ] Lost-mode behaviour as decided in PRD
- [ ] Apple and Android app-link association files served (placeholders until app identifiers exist)
- [ ] Tests: finder never receives a hidden field

**Phase 8: Notifications**
- [ ] Device token registration and cleanup of invalid tokens
- [ ] FCM sending with retries, backoff and failure tracking
- [ ] De-duplication (max 1 push per tag per 2 minutes, merged updates)
- [ ] Email fallback hook
- [ ] Tests with fake FCM provider, including failure and retry cases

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

**Deferred (needs approval)**
- NFC-specific logic, continuous tracking, community, payments, masked calling, analytics
- Retention scheduler and automated expiry (until retention policy is legally confirmed and approved)

**Open questions (keep updated)**
- Hosting target, region and budget
- SMS/email delivery provider, sender registration and recurring costs
- Retention period and wording for the privacy policy (confirm with a lawyer)
- OAuth provider configuration (Google, Apple) and callback URLs
- Provider token revocation credentials and account-deletion integration details
- Rate-limit thresholds for OAuth endpoints (consistent with existing auth endpoints)

---

*Last updated: 2026-11-15*
