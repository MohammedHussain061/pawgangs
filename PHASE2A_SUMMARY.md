# Phase 2A — Architecture, Implementation & Verification Summary

This document captures the architecture, security model, and verified state for Phase 2A of the Furever backend (`D:\Furrever`).

---

## 1. Migration Chain

The Alembic migration chain spans from baseline through migration 006:

```
38b4f768b1e7 (baseline: items, species, breed, pets)
    ↓
002_create_auth_tables (users, refresh_sessions, email_verification_challenges)
    ↓
003_create_consent_records (consent_records with append-only DB trigger)
    ↓
004_challenge_otp_and_constraints (6-digit OTP hash, ck_challenge_state_timestamps)
    ↓
005_drop_stale_sid_unique_constraint (safely dropped refresh_sessions_sid_key)
    ↓
006_add_ix_refresh_sessions_sid (CREATE INDEX IF NOT EXISTS ix_refresh_sessions_sid)
```

- **Migration 002**: Initial auth schema with case-insensitive `lower(email)` unique index, token state constraints.
- **Migration 003**: Append-only `consent_records` table with PostgreSQL trigger `trg_consent_records_immutable` blocking `UPDATE` and `DELETE`.
- **Migration 004**: Replaced raw HMAC challenge verification with CSPRNG 6-digit numeric OTP; added `otp_hash VARCHAR(255)`, `consumed_at`, `revoked_at`, and constraint `ck_challenge_state_timestamps`.
- **Migration 005**: Safely dropped `refresh_sessions_sid_key` constraint using `ALTER TABLE refresh_sessions DROP CONSTRAINT IF EXISTS refresh_sessions_sid_key`.
- **Migration 006**: Added non-unique index `ix_refresh_sessions_sid` on `refresh_sessions(sid)` using `CREATE INDEX IF NOT EXISTS ix_refresh_sessions_sid ON refresh_sessions (sid)`.

---

## 2. Refresh Token State Model & Session Lifecycle

### 2.1 Three-State Constraint

In `refresh_sessions`, session state is enforced via:
- `consumer_state`: `'active'`, `'consumed'`, or `'revoked'`
- Database constraint:
```sql
CHECK (
  (consumer_state = 'active' AND consumed_at IS NULL AND revoked_at IS NULL) OR
  (consumer_state = 'consumed' AND consumed_at IS NOT NULL AND revoked_at IS NULL) OR
  (consumer_state = 'revoked' AND revoked_at IS NOT NULL)
)
```

`revoked_at` is set only upon explicit logout or token family revocation. Legitimate rotation transitions an active session to `'consumed'` with `consumed_at = NOW()`.

### 2.2 Token Rotation (`app/infrastructure/token_rotation.py`)

1. **Serialization**: `SELECT ... FOR UPDATE` locks the active refresh session row during rotation.
2. **Atomic Transition**:
   - The presenting session is updated to `consumer_state = 'consumed'`, `consumed_at = NOW()`.
   - A replacement session is inserted with a fresh 256-bit cryptographically secure opaque token, inheriting the parent `sid` and `absolute_expires_at` (`LEAST(NOW() + INTERVAL '30 days', absolute_expires_at)`).
3. **Reuse Detection**:
   - If a token already in `'consumed'` state is presented, the system detects a replay attack.
   - All sessions sharing the same `family_id` (or user/sid family) are revoked atomically (`consumer_state = 'revoked'`, `revoked_at = NOW()`).
   - Transaction commits and returns HTTP 401 (`TOKEN_FAMILY_REVOKED`).
4. **Session Identifier (`sid`) Semantics**:
   - `sid` represents a persistent device/client session family.
   - Multiple rows share the same `sid` across sequential token rotations.
   - `refresh_sessions.sid` is indexed via `ix_refresh_sessions_sid` (non-unique) for fast lookup.

### 2.3 Device-Specific Logout (`app/infrastructure/logout.py`)

- Logout requires an authenticated access token containing the `sid` claim.
- Calling `/api/v1/auth/logout` revokes all active refresh sessions matching `(user_id, sid)`.
- Other devices/sessions for the user (with distinct `sid` values) remain unaffected.

---

## 3. Password Hashing & Async Event Loop Offloading

File: `app/modules/auth/security.py`

- **Algorithm**: Argon2id (`memory_cost=65536` [64 MiB], `time_cost=3`, `parallelism=4`).
- **Async Offloading**: To prevent high-cost Argon2id hashing from blocking the Python asyncio event loop during concurrent HTTP requests, compute-heavy operations are offloaded using `asyncio.to_thread`:
  - `hash_password_async(password: str) -> str`
  - `verify_password_async(password: str, hashed_password: str) -> bool`
- Synchronous wrappers `hash_password` and `verify_password` remain available for non-async contexts and test helpers.

---

## 4. Email Verification & OTP Challenge Lifecycle

File: `app/modules/email/verification.py`

1. **OTP Generation & Delivery**:
   - A genuine 6-digit CSPRNG numeric code (`secrets.choice("0123456789")`) is generated.
   - Plaintext OTP is dispatched exclusively via `EmailProvider` (in-memory for tests, transactional provider for production).
   - Only a keyed HMAC-SHA256 (`otp_hash`) is persisted in PostgreSQL; plaintext OTP is never logged or stored.
2. **Attempt Limiting & Revocation**:
   - `SELECT ... FOR UPDATE` locks the challenge row.
   - Maximum 5 failed attempts allowed.
   - On the 5th failed attempt, the challenge is immediately revoked (`consumer_state = 'revoked'`, `revoked_at = NOW()`). Subsequent attempts are rejected.
3. **Activation & Post-Verification Auth Contract**:
   - On successful 6-digit OTP verification:
     - The challenge is marked consumed (`consumer_state = 'consumed'`, `consumed_at = NOW()`).
     - The associated pending user is activated (`status = 'active'`, `email_verified_at = NOW()`).
   - **No Orphaned Sessions**: Email verification does **not** create a refresh session or issue auth tokens.
   - **Explicit Login**: Users must authenticate explicitly via `/api/v1/auth/login` to establish their session and receive access/refresh tokens.

---

## 5. Network Security, Rate Limiting & Privacy

- **Cloudflare Trusted Proxy** (`app/infrastructure/cloudflare.py`):
  - Validates remote IP against official Cloudflare CIDR blocks.
  - Forwarded headers (`CF-Connecting-IP`, `X-Forwarded-For`) are sanitized and only accepted from verified trusted proxies.
  - Direct, untrusted connections fall back safely to the direct socket IP.
- **Atomic Rate Limiter** (`app/infrastructure/rate_limiter.py`):
  - Redis sliding-window Lua script ensures atomic counter evaluation and TTL expiration.
  - Fail-closed behavior: Redis unavailability triggers HTTP 503 (`Authentication service temporarily unavailable`), preventing unmetered brute-force attacks.
- **Privacy & Key Construction**:
  - Redis rate-limiting keys are constructed using HMAC-SHA256 hashes (`rl:ip:<hmac>`, `rl:acct:<hmac>`).
  - Raw IP addresses and user email addresses are never stored in Redis keys.
- **Enumeration Protection**:
  - `/api/v1/auth/register` and `/api/v1/auth/email/verification-challenges` return uniform response structures, HTTP status codes, and timing to prevent account enumeration.

---

## 6. Test Suite and Quality Verification

All 73 tests across 12 test modules pass cleanly:

| Test Suite | Tests | Scope |
| :--- | :---: | :--- |
| `tests/unit/test_auth_security.py` | 14 | JWT keys, Argon2id async/sync hashing, claims validation |
| `tests/unit/test_auth_router.py` | 13 | Request validation, enumeration defense, route handlers |
| `tests/unit/test_config.py` | 8 | Pydantic settings, environment overrides, production checks |
| `tests/unit/test_cloudflare_proxy.py` | 5 | CIDR parsing, trusted proxy IP resolution, spoofing defenses |
| `tests/unit/test_main.py` | 5 | Liveness, Request ID middleware, route isolation |
| `tests/unit/test_lifespan.py` | 1 | Redis connection lifecycle on shutdown |
| `tests/integration/test_auth_integration.py` | 9 | End-to-end registration, login, logout, me endpoint |
| `tests/integration/test_rate_limiting.py` | 9 | Redis rate limiting, concurrency atomicity, privacy HMAC, fail-closed |
| `tests/integration/test_token_rotation.py` | 4 | Rotation, reuse detection, device logout, cache-control |
| `tests/integration/test_otp_verification.py` | 4 | 6-digit OTP, attempt limits, immutable consent trigger, check constraints |
| `tests/integration/test_readiness.py` | 2 | Dependency health checks, error formatting |
| **Total** | **73** | **100% Pass** |

- **Type Checking (Mypy)**: 0 issues across 48 source files (`disallow_untyped_defs = true`).
- **Type Checking (Pyright / Pylance)**: 0 errors, 0 warnings, 0 informations.
- **Linting (Ruff)**: All checks passed.
