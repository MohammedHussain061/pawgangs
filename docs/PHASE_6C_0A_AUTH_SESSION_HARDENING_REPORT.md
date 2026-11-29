# Furever — Phase 6C-0A: Authentication & Session Concurrency Hardening Report

**Date:** 2026-11-27  
**Scope:** Refresh-token lock ordering, session-creation serialization, and fail-closed Redis revocation primitives (no account deletion or cancellation endpoints implemented)  
**Actual Database Revisions Observed:**
- `furever_test`: **`016`** (no migrations created or executed)
- `furever_demo`: **`015`** (untouched)

---

## 1. Exact Files Modified & Created

- **Modified:** `backend/app/infrastructure/logout.py` — refined `revoke_session_by_sid()`, added `SessionRevocationError`, `ACCESS_TOKEN_REVOCATION_TTL_SECONDS = 960`, `revoke_access_token_sid()`, `is_session_revoked()`, and `revoke_all_user_sessions()`.
- **Modified:** `backend/app/infrastructure/token_rotation.py` — updated `rotate_refresh_token()` lock ordering to `users FOR SHARE` -> `refresh_sessions FOR UPDATE` with post-lock revalidation.
- **Modified:** `backend/app/modules/auth/services.py` — serialized `create_session_for_user()` under `users FOR SHARE` through `commit()`; switched `USER_INACTIVE` refresh rejection and `logout_user()` to fail-closed `revoke_access_token_sid()` / `revoke_session_by_sid()`.
- **Modified:** `backend/app/modules/auth/security.py` — routed `get_current_user()` Redis blocklist checks through `is_session_revoked()` (preserving `401`/`403`/`503` fail-closed behaviour and existing JWT claims).
- **Modified:** `backend/app/modules/auth/router.py` — updated `/refresh`, `/logout`, `/web/logout`, `/sessions/logout-all`, and `/web/logout-all` to use `revoke_all_user_sessions()` / fail-closed `SessionRevocationError` -> `HTTP 503`.
- **Created:** `backend/tests/integration/test_phase_6c0a_auth_session_hardening.py` — 6 PostgreSQL & Redis integration tests covering all required concurrency, lock-ordering, session-SID distinction, non-resurrection, and fail-closed guarantees.

---

## 2. Lock Order Before and After

### Refresh-Token Rotation (`rotate_refresh_token`)
- **Before:**
  1. `SELECT ... FROM refresh_sessions WHERE token_hash = :old_hash FOR UPDATE`
  2. `SELECT status FROM users WHERE id = :user_id FOR SHARE`
  *(Created AB-BA deadlock risk against future account deactivation holding `users FOR UPDATE` and revoking `refresh_sessions`.)*
- **After:**
  1. Non-locking lookup of `refresh_sessions` (`id`, `user_id`, `token_family_id`, `sid`) by `token_hash`.
  2. `SELECT status FROM users WHERE id = :user_id FOR SHARE` (first lock acquired).
  3. Verify user exists and `status == "active"`; otherwise revoke `active` `refresh_sessions`, commit, and return `USER_INACTIVE`.
  4. `SELECT ... FROM refresh_sessions WHERE id = :session_id AND token_hash = :old_hash AND user_id = :user_id FOR UPDATE` (second lock acquired).
  5. Revalidate ownership, hash, `consumer_state` (preserving `handle_consumed_token_reuse()`), and expiry; reject safely (`TOKEN_NOT_FOUND`) if the session disappeared or changed between peek and row lock.

### User-Wide Session Revocation (`revoke_all_user_sessions`)
- Acquires `SELECT id FROM users WHERE id = :user_id FOR SHARE` (compatible with caller `FOR UPDATE`) before revoking `refresh_sessions`.

---

## 3. Session-Creation Paths Inspected & Hardened

Inspected all session creation callers across `app/modules/auth/`:
1. **Password login:** `login_user()` (`auth/services.py`) -> calls `create_session_for_user(db, user)`
2. **Google OAuth web callback:** `oauth_google_callback` (`auth/router.py:930`) -> calls `create_session_for_user(db, user)`
3. **Apple OAuth web callback:** `oauth_apple_callback` (`auth/router.py:1066`) -> calls `create_session_for_user(db, user)`
4. **Google OAuth API exchange:** `api_oauth_google` (`auth/router.py:1161`) -> calls `create_session_for_user(db, user)`
5. **Apple OAuth API exchange:** `api_oauth_apple` (`auth/router.py:1226`) -> calls `create_session_for_user(db, user)`

**Hardening applied in `create_session_for_user()`:**
- Acquires `SELECT ... FROM users WHERE id = :uid FOR SHARE`, revalidates `locked_user is not None and locked_user.status == "active"`, generates fresh `token_family_id = uuid.uuid4()` and `sid = uuid.uuid4()`, inserts `RefreshSession`, and holds the `FOR SHARE` lock until `await db.commit()`.
- Argon2id password verification runs before acquiring `FOR SHARE` so CPU hashing does not hold row locks.

---

## 4. Redis Revocation Behaviour & Failure Handling

- **JWT claims preserved unchanged:** `sub`, `sid`, `exp`, `iat`, `kid`, `typ`. (`RefreshSession.sid` is inherited across token rotations within a session family; new logins via `create_session_for_user()` always generate a distinct `sid`.)
- **TTL covers access-token lifetime + skew:** `ACCESS_TOKEN_REVOCATION_TTL_SECONDS = 960` (`900s` max access token lifetime + `60s` clock skew).
- **Active + recently-consumed SIDs invalidated:** `revoke_all_user_sessions()` collects both revoked `active` `sid`s and distinct `sid`s from `consumed` `RefreshSession` rows within the `960s` lookback window so pre-rotation access tokens sharing a family `sid` are also invalidated.
- **No SID key clearing:** Individual `revoked:token:{sid}` keys are never deleted; new logins issue new `sid` values, so old tokens cannot be resurrected even if account status is restored later.
- **Non-atomicity & failure ordering:** PostgreSQL and Redis do not share a two-phase commit. Revocation helpers update PostgreSQL under lock, perform Redis `SET revoked:token:{sid}` with `fail_closed=True`, and propagate `SessionRevocationError` (`HTTP 503`) while rolling back PostgreSQL if Redis fails. If PostgreSQL commit fails after Redis writes succeed, short-lived `revoked:token:{sid}` keys remain harmless (requiring a fresh login with a new `sid`).

---

## 5. Verification Results (`furever_test`)

### Tests Executed
Command:
```text
..\.venv\Scripts\pytest.exe tests/integration/test_phase_6c0a_auth_session_hardening.py tests/integration/test_token_rotation.py tests/integration/test_phase_6a_security_hardening.py tests/integration/test_phase_6a1_notification_concurrency.py tests/integration/test_oauth_integration.py tests/integration/test_account_settings_integration.py tests/unit/test_redis_revocation_fail_closed.py tests/unit/test_account_settings.py tests/unit/test_password_reset.py tests/unit/test_auth_security.py tests/unit/test_auth_router.py tests/unit/test_web_auth.py -v
```
Result: **`98 passed, 2 warnings in 352.69s (0:05:52)`** (0 failed, 0 skipped; 2 warnings are pre-existing `AsyncMock` `response.delete_cookie` coroutines in `test_logout_all_sessions`).

All 6 new integration tests in `tests/integration/test_phase_6c0a_auth_session_hardening.py` passed:
1. `test_refresh_rotation_acquires_user_for_share_before_session_for_update` — PASSED
2. `test_refresh_rotation_handles_session_disappearing_between_peek_and_lock` — PASSED
3. `test_session_creation_serializes_against_concurrent_user_deactivation` — PASSED
4. `test_revoked_access_token_stays_invalid_across_reactivation_and_new_login_gets_distinct_sid` — PASSED
5. `test_redis_failures_fail_closed_on_revocation_and_logout` — PASSED
6. `test_reuse_detection_and_logout_endpoints_regression` — PASSED

### Ruff & Mypy Results
- **Mypy (`mypy.exe` on all 5 modified source files):** `Success: no issues found in 5 source files`
- **Ruff (`ruff.exe check`):**
  - `All checks passed!` on `app/infrastructure/logout.py`, `app/infrastructure/token_rotation.py`, `app/modules/auth/services.py`, `app/modules/auth/security.py`, and `tests/integration/test_phase_6c0a_auth_session_hardening.py`.
  - `app/modules/auth/router.py`: 0 lint errors in Phase 6C-0A changes; 6 pre-existing lint errors (`S110`/`BLE001` at untouched lines `908`, `1035`, `1132` in OAuth error redirects).

---

## 6. Remaining Concurrency Risks (Addressed in Subsequent Units / Phase 6C)

1. **`get_current_user()` DB status & `/uploads` & Finder enforcement:** Deferred to Phase 6C-0B / Phase 6C (adding `require_active_user` DB checks, `serve_uploaded_file` deleted-pet/inactive-owner filtering, and `users FOR SHARE` in `resolve_finder_profile()` / `record_finder_scan()`).
2. **`furever_demo` schema compatibility:** `furever_demo` remains at revision `015`; application code built on revision `016` `User` columns must not run against `furever_demo` until it is upgraded to `016`.
