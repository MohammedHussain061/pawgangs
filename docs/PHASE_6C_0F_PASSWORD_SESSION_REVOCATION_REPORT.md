# Furever — Phase 6C-0F: Password Change & Reset Session Revocation Consistency Report

**Date:** 2026-11-27  
**Scope:** Resolving the MEDIUM authentication-security finding from Phase 6C-0D (`change_password()` and `reset_password_with_token()` fail-closed session revocation)  
**Database Revisions Observed:** `furever_test` = **`017`** (head), `furever_demo` = **`015`** (untouched; no migrations created or executed)

---

## 1. Exact Files Modified and Created

### Modified Application Files
- `backend/app/infrastructure/logout.py` — extended `revoke_all_user_sessions()` with optional `exclude_sid: uuid.UUID | str | None = None` so `change_password()` can reuse the canonical helper while preserving `current_user.sid`.
- `backend/app/modules/auth/services.py` — updated `reset_password_with_token()` to revoke all active and recently-consumed sessions via `revoke_all_user_sessions(db, user_id=user.id, redis_conn=redis_conn, fail_closed=True)` before `await db.commit()`, rolling back and propagating `SessionRevocationError` on Redis failure.
- `backend/app/modules/auth/router.py` — updated `reset_password()` to map `SessionRevocationError` to `HTTP 503`, and updated `change_password()` to use `revoke_all_user_sessions(..., exclude_sid=current_user.sid, fail_closed=True)` with `HTTP 503` + `await db.rollback()` on `SessionRevocationError`.

### Created & Updated Test Files
- **Created:** `backend/tests/integration/test_phase_6c0f_password_session_revocation.py` (6 integration tests exercising real PostgreSQL and Redis).
- **Updated (TTL expectation aligned from `900` to `960`):**
  - `backend/tests/unit/test_account_settings.py`
  - `backend/tests/unit/test_password_reset.py`

---

## 2. Existing Behavior and Identified Failure Modes

### Before Phase 6C-0F
1. **`change_password()` (`backend/app/modules/auth/router.py`):**
   - Intended semantics: update password and revoke all **other** active sessions (`RefreshSession.sid != current_user.sid`) while keeping `current_user.sid` active.
   - Failure modes:
     - Queried `RefreshSession` (`consumer_state == "active"`) directly instead of `revoke_all_user_sessions()`, omitting recently-consumed SIDs (`consumer_state = 'consumed'` within the 960s validity window) whose access tokens could still be valid.
     - Wrote `redis_conn.set(f"revoked:token:{session.sid}", "1", ex=900)` (900s TTL instead of the canonical `960s` access-token + clock-skew TTL).
     - Caught and swallowed `(redis.RedisError, OSError)` with `logger.debug(...)` before calling `await db.commit()`, allowing password changes to commit while other active access tokens remained usable.
2. **`reset_password_with_token()` (`backend/app/modules/auth/services.py` & `router.py`):**
   - Intended semantics: consume single-use reset token, update password, and revoke **all** sessions for the user.
   - Failure modes:
     - Queried only `consumer_state == "active"` sessions (missing recently-consumed SIDs within `960s`).
     - Wrote `redis_conn.set(f"revoked:token:{session.sid}", "1", ex=900)`.
     - Caught and swallowed `Exception` with `logger.debug(...)` before `await db.commit()`, allowing reset tokens to be consumed and passwords changed while existing access tokens stayed valid.
     - `reset_password()` in `router.py` did not translate `SessionRevocationError` into `HTTP 503`.

---

## 3. Implementation and Transaction-Ordering Decisions

- **Reused canonical `revoke_all_user_sessions()`** (`backend/app/infrastructure/logout.py`) with `ACCESS_TOKEN_REVOCATION_TTL_SECONDS = 960` (`900s` access-token TTL + `60s` clock skew) and `fail_closed=True`.
- **Added `exclude_sid` parameter to `revoke_all_user_sessions()`:** preserves `current_user.sid` in both the `active` `UPDATE ... RETURNING sid` and the `consumed` lookback `SELECT DISTINCT sid` when invoked by `change_password()`, while keeping default `exclude_sid=None` identical for `logout_all_sessions()` and `reset_password_with_token()`.
- **Global lock order preserved (`users -> refresh_sessions`):**
  - `change_password()`: `get_current_user` acquires `users FOR SHARE` -> `select(User).with_for_update()` acquires `users FOR UPDATE` -> `revoke_all_user_sessions()` executes `SELECT id FROM users ... FOR SHARE` (re-entering lock safely) -> `UPDATE refresh_sessions ...` -> Redis `revoked:token:{sid}` writes -> `await db.commit()`.
  - `reset_password_with_token()`: `PasswordResetChallenge FOR UPDATE` -> `User FOR UPDATE` -> `revoke_all_user_sessions()` (`users -> refresh_sessions`) -> Redis `revoked:token:{sid}` writes -> `await db.commit()`.
- User and session locks remain held until `await db.commit()` succeeds or `await db.rollback()` executes.

---

## 4. Redis Failure and Database Rollback Behavior

- **Redis unavailable during revocation:** `revoke_access_token_sid(..., fail_closed=True)` raises `SessionRevocationError`. Both `change_password()` and `reset_password_with_token()` call `await db.rollback()` so neither the password hash, the `PasswordResetChallenge` consumption, nor `RefreshSession` rows are committed; the API endpoints return `HTTP 503 Service Unavailable`.
- **Database commit failure after Redis writes succeed:** If `await db.commit()` fails after `revoked:token:{sid}` markers were written to Redis, PostgreSQL rolls back cleanly and the `revoked:token:{sid}` keys are **never** deleted or rolled back. They expire naturally after `960s`, and new logins always mint fresh `sid` UUIDs (preventing token resurrection).

---

## 5. Test Coverage and Exact Results (`furever_test`)

Command:
```text
python -m pytest tests/integration/test_phase_6c0f_password_session_revocation.py tests/integration/test_phase_6c0a_auth_session_hardening.py tests/integration/test_password_reset_integration.py tests/integration/test_account_settings_integration.py tests/integration/test_token_rotation.py tests/unit/test_password_reset.py tests/unit/test_account_settings.py tests/unit/test_redis_revocation_fail_closed.py tests/unit/test_auth_router.py tests/unit/test_auth_security.py -v
```
Result: **`77 passed, 2 warnings in 281.87s (0:04:41)`** (`0` failed, `0` skipped — selected Phase 6C-0F + auth/reset/session/account-settings regression suite, not the full repository test suite).

All 6 new PostgreSQL + Redis tests in `tests/integration/test_phase_6c0f_password_session_revocation.py` passed:
- `test_password_change_revokes_other_active_and_recent_consumed_sessions_with_960s_ttl` — PASSED
- `test_password_reset_revokes_all_active_and_recent_consumed_sessions_with_960s_ttl` — PASSED
- `test_redis_unavailable_during_password_change_fails_closed_without_committing` — PASSED
- `test_redis_unavailable_during_password_reset_fails_closed_without_committing` — PASSED
- `test_db_commit_failure_after_redis_revocation_keeps_sid_blocked_and_rolls_back_db` — PASSED
- `test_service_direct_reset_raises_session_revocation_error_on_redis_failure` — PASSED

---

## 6. Ruff and Mypy Results

- **Ruff (`logout.py`, `services.py`, `test_phase_6c0f_password_session_revocation.py`, `test_account_settings.py`, `test_password_reset.py`):** `All checks passed!`
- **Ruff (`app/modules/auth/router.py`):** `Found 6 errors` — all 6 are pre-existing `S110` / `BLE001` lints in OAuth redirect handlers at lines 908, 1035, and 1132 (`0` new lints in `reset_password` or `change_password`).
- **Mypy (`app/infrastructure/logout.py`, `app/modules/auth/services.py`, `app/modules/auth/router.py`):** `Success: no issues found in 3 source files`

---

## 7. Database Revision Confirmation

- **`furever_test`:** **`017`** (`SELECT version_num FROM alembic_version;`)
- **`furever_demo`:** **`015`** (`SELECT version_num FROM alembic_version;`, untouched)
- **No migrations were created or executed.**
- **No frontend files (`D:\Furrever\frontend`, `pawww-pet-care-market-clean`), Supabase connections, or payment/Razorpay files were modified.**

---

## 8. Remaining Security Limitations

- PostgreSQL and Redis cannot participate in a single distributed ACID commit: a database commit failure after Redis revocation leaves the affected `sid` blocked in Redis for up to `960s` (safe fail-closed behavior; users can re-authenticate to obtain a fresh `sid`).
- Account deletion request, cancellation, and purge finalization endpoints remain unimplemented pending Phase 6C feature implementation.
