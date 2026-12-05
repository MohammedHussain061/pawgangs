# Pawgangs — Backend Security Audit

**Date:** 2026-12-05  
**Branch:** `auth-checkout`

---

## 1. Authentication & Session Security
- **JWT & Sessions:** `create_access_token` / `get_current_user` (`app/modules/auth/security.py`) validate `kid` headers, signature, expiry, and active Redis/DB session state (`sid`), failing closed on Redis outage.
- **Password Hashing & Reset:** Uses `argon2-cffi`; password reset & OTP flows apply HMAC-SHA256 hashing and rate limiting.
- **OAuth & CSRF:** `validate_cookie_origin()` enforces origin checks on cookie-authenticated state-changing endpoints; `ALLOWED_OAUTH_REDIRECT_ORIGINS` restricts OAuth redirects.

## 2. Authorization & IDOR
- **Pets & Scans:** `get_pet`, `list_pets`, `get_pet_last_scan_detail`, and `list_owner_scans` filter strictly by `owner_id == current_user.user_id` (`404` on mismatch).
- **Tags:** `verify_tag_ownership`, `assign_tag_to_pet`, and `unassign_tag` enforce `require_active_owner` and `TagClaim.owner_user_id == owner_id` with `FOR UPDATE` / `FOR SHARE` row locks.
- **Orders & Guest Orders:** Authenticated orders enforce `Order.user_id == user_id`; guest orders validate `guest_access_token_hash` via constant-time `hmac.compare_digest` over SHA-256 hex digests, stored in `HttpOnly`, `SameSite=Lax` cookies scoped to `/api/v1/orders/{order_id}`.
- **Uploads (`app/main.py`):** Path traversal (`relative_to`) is strictly blocked (`403`). `pets/{id}/` and `users/{id}/` enforce owner checks. **Informational finding:** Fallback branch #6 (`/uploads/private/...`) allows any authenticated user rather than denying unknown prefixes by default (preserved to keep existing `test_upload_authorization.py` contract intact).

## 3. Input Validation & Injection
- All queries use SQLAlchemy parameterized statements or bound `text(:param)` queries; zero string-interpolated SQL or unsafe `eval`/`pickle`/`yaml.load` calls exist in `app/`.
- Commerce `OrderCreateRequest` & `ShippingAddress` validate international postal codes, ISO country codes, and Indian phone numbers via Pydantic v2.

## 4. Rate Limiting & Proxy Trust
- `app/infrastructure/cloudflare.py` trusts `CF-Connecting-IP` / `X-Forwarded-For` **only** when the peer IP belongs to `TRUSTED_PROXY_CIDRS` (Cloudflare IPv4/IPv6 + optional `TRUSTED_PROXY_CIDRS` env).
- `app/infrastructure/rate_limiter.py` uses atomic Redis Lua scripts (`RATE_LIMIT_LUA`, `COOLDOWN_LUA`) with HMAC-derived keys and fail-closed `HTTP 503` on Redis outage.
- **Remediation Implemented (Medium):** Added Redis-backed IP rate limiting (`20/60s` create, `60/60s` read) to unauthenticated guest requests on `POST /api/v1/orders` and `GET /api/v1/orders/{order_id}` in `app/modules/commerce/router.py`.

## 5. Sensitive Data Protection
- **Remediation Implemented (Medium):** Added `redact_sensitive_text()` in `app/core/logging.py` used by `StructuredJsonFormatter` to redact `Bearer` tokens and `key`/`token`/`secret`/`password`/`authorization`/`signature` values in log messages and exception tracebacks.
- Raw GPS coordinates and raw IPs are never returned in owner-facing APIs or stored in `scan_events`.
