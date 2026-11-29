# Pawgangs — Master Authentication, Google OAuth, Database Alignment & Full-Stack Verification Report

**Date:** 2026-11-28  
**Scope:** End-to-end remediation and verification of password registration/login/recovery/change policies, Google Identity Services OAuth integration (with Apple retained as disabled *Coming Soon*), persistent local PostgreSQL database (`furever_local_dev` at Alembic `017`), email verification policy investigation, and full-stack regression testing.

---

## A. Changes

### Files Inspected
- `backend/app/modules/auth/schemas.py`, `oauth.py`, `router.py`, `services.py`, `security.py`, `models.py`
- `backend/app/api/v1/config_router.py`, `backend/app/core/config.py`, `compose.yaml`, `.env.example`
- `frontend/src/routes/sign-in.tsx`, `frontend/src/components/dashboard/AccountSettingsPanel.tsx`, `frontend/src/lib/api/auth.ts`, `frontend/src/lib/api/index.ts`
- `backend/tests/unit/test_auth_router.py`, `test_password_reset.py`, `test_oauth_security.py`, `test_config.py`
- `backend/tests/integration/test_auth_integration.py`, `test_oauth_integration.py`

### Defects Found & Fixes Implemented
1. **Whitespace in Password Creation / Reset / Change:** `_validate_new_password()` in `backend/app/modules/auth/schemas.py`, `frontend/src/routes/sign-in.tsx`, and `frontend/src/components/dashboard/AccountSettingsPanel.tsx` previously permitted spaces/whitespace. Updated all three to reject any whitespace (`any(ch.isspace() for ch in v)` / `/\s/`) with `"Password must contain 15–128 characters and cannot contain spaces or whitespace characters."`, while leaving `LoginRequest`, `WebLoginRequest`, `OAuthLinkRequest`, and the Sign In form untouched so legacy `<15`-char and whitespace-containing passwords remain valid.
2. **Google OAuth Architecture & Consent Gaps:**
   - `backend/app/modules/auth/oauth.py`: Removed `"access_type": "offline"` from `get_google_authorization_url()`; tightened `verify_google_id_token()` to reject missing/empty `sub`, missing `email`, and `email_verified != True`; added `OAuthConsentRequiredError` and `ConsentRecord` creation inside `authenticate_or_link_oauth_user()` when `require_consent_for_new_user=True`.
   - `backend/app/modules/auth/schemas.py` & `router.py`: Added `GoogleCredentialRequest` and `POST /api/v1/auth/oauth/google/credential` to verify Google Identity Services ID tokens, enforce rate limits (`10/600s` per IP), enforce consent for new users (`422`), reject unlinked local account email collisions (`409`), reject invalid/unverified tokens (`401`), create a Pawgangs `RefreshSession`, and issue `HttpOnly` `access_token` and `refresh_token` cookies.
   - `backend/app/api/v1/config_router.py`: Exposed `google_client_id` and enabled `google_enabled` when `GOOGLE_OAUTH_CLIENT_ID` is configured (without exposing secrets).
   - `frontend/src/lib/api/auth.ts` & `frontend/src/routes/sign-in.tsx`: Added `loginWithGoogleCredential()`; activated the Google button (removing `(coming soon)`), wired Google Identity Services (`https://accounts.google.com/gsi/client`) via `VITE_GOOGLE_CLIENT_ID` or `oauthConfig.google_client_id`, enforced 18+ and Terms/Privacy consent before Google Sign-Up, and implemented graceful inline error handling when Google OAuth credentials are not configured. Kept the Apple button permanently disabled with `Sign in with Apple — Coming Soon`.
3. **Local Development Database Alignment:** `compose.yaml` previously defaulted `api` and `worker` to `furever_demo` (`015`), which lacked `016`/`017` ORM columns. Created persistent database `furever_local_dev`, migrated it to Alembic `017`, and updated `compose.yaml` defaults (`api` & `worker`) to target `furever_local_dev` while leaving `furever_test` (`017`) and `furever_demo` (`015`) untouched.

---

## B. Password Policy

| Operation | Length | Whitespace | Composition / Blocklist | Legacy Compatibility |
|---|---|---|---|---|
| **Registration (`RegisterRequest` + Sign Up UI)** | `15..128` chars | Rejected (spaces, tabs, newlines, NBSP/Unicode whitespace) | No mandatory upper/lower/digit/symbol mix; rejects `COMMON_WEAK_PASSWORDS` and `<4` unique chars; never trimmed/truncated | N/A |
| **Reset Password (`ResetPasswordRequest` + Reset UI)** | `15..128` chars | Rejected | Same blocklist + exact confirmation match; revokes all active `refresh_sessions` and Redis `sid`s | N/A |
| **Change Password (`ChangePasswordRequest` + Settings UI)** | `15..128` chars | Rejected | Verifies current password (`async_verify_password`); same blocklist + exact confirmation; revokes active sessions | Current password accepts `<15` chars / whitespace |
| **Login (`LoginRequest`, `WebLoginRequest`, Sign In UI)** | `1..128` chars (non-empty) | **Allowed** | No creation-strength checks; never trimmed or modified | `<15`-char (`legacy10pw`) and whitespace (`legacy pass word`) accounts verified working in PostgreSQL + Chromium |

---

## C. Google OAuth

- **Architecture:** Supports Google Identity Services ID-token verification (`https://accounts.google.com/gsi/client` -> `POST /api/v1/auth/oauth/google/credential`) as well as the existing PKCE authorization-code flow (`/oauth/google/authorize`, `/oauth/google/callback`, without `access_type=offline`).
- **Backend Verification:** `verify_google_id_token()` verifies RS256 cryptographic signature via Google JWKS (`https://www.googleapis.com/oauth2/v3/certs`), issuer (`https://accounts.google.com`, `accounts.google.com`), audience (`GOOGLE_OAUTH_CLIENT_ID`), expiration (`leeway=10`), optional nonce, non-empty `sub`, non-empty `email`, and `email_verified == True`.
- **Account Creation & Linking:** Existing `OAuthIdentity` logs in (`authenticated`); matching unlinked local email raises `OAuthAccountCollisionError` (`409` — never auto-linked); new Google user requires `is_adult_confirmed=True` + `consent_version` (`ConsentRecord` persisted) and sets `hashed_password=None` so password login cannot be used unless explicitly linked/set.
- **Session Integration:** Issues the exact same Pawgangs `RefreshSession` + `HttpOnly` `access_token` & `refresh_token` cookies via `create_session_for_user()` and `_set_auth_cookies()`.
- **Environment Configuration (`GOOGLE_OAUTH_CLIENT_ID`, `VITE_GOOGLE_CLIENT_ID`):**
  - **Local dev:** Authorized JavaScript origin `http://localhost:8787` (Wrangler) / `http://localhost:3000` (Vite); redirect URI `http://localhost:8000/api/v1/auth/oauth/google/callback` (if using PKCE).
  - **Staging / Production:** Set `GOOGLE_OAUTH_CLIENT_ID` on FastAPI, `VITE_GOOGLE_CLIENT_ID` on Vite/Cloudflare build, and register staging/production origins in Google Cloud Console OAuth Consent Screen (external, `openid email profile` scopes only).
  - **Current Environment Status:** Neither `GOOGLE_OAUTH_CLIENT_ID` nor `VITE_GOOGLE_CLIENT_ID` is supplied in this environment (`/api/v1/config/oauth` returns `{"google_enabled": false, "google_client_id": null, "apple_enabled": false}`). Clicking Google Sign-In fails gracefully with `"Google Sign-In is not configured on this environment. Please sign in with your email and password."`
- **Apple Button Status:** Permanently disabled (`data-testid="apple-signin-button"`, `disabled`, `aria-disabled="true"`) displaying `Sign in with Apple — Coming Soon`.
- **Real vs Mocked Google Verification:** Live Google OAuth against `accounts.google.com` was **not** executed because no client credentials are configured; Google ID-token verification, consent enforcement, collision (`409`), unverified/invalid token rejection (`401`), and cookie issuance were verified with mocked `verify_google_id_token` / `authenticate_or_link_oauth_user` in integration tests and `PyJWT` RSA keypairs in `test_oauth_security.py`.

---

## D. Database

- **New Persistent Local Dev Database:** `furever_local_dev` on PostgreSQL service `furrever-db-1` (container host `db:5432`, volume `./data/db:/var/lib/postgresql/data`).
- **Alembic Revision & ORM Compatibility:** `furever_local_dev` migrated cleanly to `017`; `furrever-api-1` and `furrever-worker-1` confirmed running against `HOST: db PORT: 5432 DB: furever_local_dev ENV: development` with `/health` (`{'status': 'ok'}`), `/ready` (`{'status': 'ready'}`), and `/api/v1/config/oauth` returning `200`.
- **Protected Databases Preserved Untouched:** `furever_test` = `017`, `furever_demo` = `015`.
- **Persistence & Restart Verification (`furever_local_dev`):**
  - Sign Up (`User.Name+alias@example.in`, `correct-horse-!`) created `pending` user with `$argon2id$` hash and `1` immutable `consent_records` row; duplicate sign-up created `0` duplicate rows.
  - Pet creation (`CookiePersistPup`) + `docker restart furrever-api-1` + fresh Chromium context (`390x844`) + page reload preserved user, pet, and session.
  - Legacy accounts (`legacy10@example.org` with `legacy10pw` and `legacyspace@example.org` with `legacy pass word`) signed in cleanly; cross-user `/api/v1/pets/{petId}` returned `403`/`404`.
  - Logout revoked `refresh_sessions` (`3` of `4` sessions `revoked_at IS NOT NULL`) and redirected subsequent `/dashboard` visits to `/sign-in`.
  - Immutability trigger verified directly: `DELETE FROM consent_records ...` raised `ERROR: consent_records is an append-only audit log; UPDATE and DELETE are prohibited`.

---

## E. Security & Email Verification Policy Finding

- **Argon2id & Timing Parity:** `time_cost=3`, `memory_cost=65536`, `parallelism=4` via `asyncio.to_thread`; `DUMMY_ARGON2_HASH` executed on unknown email login and duplicate registration.
- **Cookies, Headers, Rate Limits & Rotation:** `HttpOnly` cookies, `SameSite` policy, `Secure` enforced in production, `Cache-Control: no-store, private` + `Pragma: no-cache` on `/api/v1/auth/*`, Redis Lua rate limiting (`429` verified in Chromium on 6th failed login), refresh family rotation with `SELECT ... FOR UPDATE` and reuse revocation, and full session revocation on password reset/change and logout-all.
- **Email Verification Policy Investigation (Section 7):**
  - In `backend/app/modules/auth/services.py` (`register_user`), password-based registration **always** creates users with `status="pending"` and `email_verified_at=None`, dispatches a 6-digit CSPRNG OTP (`email_verification_challenges`), and `login_user` rejects `status != "active"`.
  - The reason `email_verified_at IS NOT NULL` appeared in the earlier report was solely because the Playwright E2E test explicitly executed `UPDATE users SET status='active', email_verified_at=now()` to simulate completed OTP verification before testing login.
  - Google OAuth (`oauth.py`) sets `email_verified_at=now` only when Google's signed ID token asserts `email_verified == True` (unverified Google emails are now rejected).

---

## F. Test Results (Executed After Final Edits)

| Suite | Command | Result |
|---|---|---|
| Full-stack Browser + PostgreSQL Auth E2E | `cd D:\Furrever\frontend; npx playwright test tests/auth-full-stack.spec.ts --project=chromium --workers=1 --reporter=list` | **2 passed** (`24.9s`) against Wrangler (`:8787`) + `furrever-api-1` (`:8000`) + `furever_local_dev` (`017`) + Redis |
| Frontend Lint, Types, Vitest & Build | `cd D:\Furrever\frontend; $env:RAYON_NUM_THREADS="1"; $env:TOKIO_WORKER_THREADS="1"; $env:VITE_API_BASE_URL="http://localhost:8000/api/v1"; npx eslint src/routes/sign-in.tsx src/components/dashboard/AccountSettingsPanel.tsx src/lib/api/auth.ts tests/auth-full-stack.spec.ts && npx tsc --noEmit && npx vitest run --run --maxWorkers=1 && npm run build` | `eslint`: **0 errors**; `tsc --noEmit`: **0 errors**; `vitest`: **7 files / 56 tests passed** (`9.72s`); `vite/nitro build`: **0 errors** (`852ms`) |
| Backend Lint, Types, Auth Unit & Integration (12 files) | `cd D:\Furrever\backend; D:\Furrever\.venv\Scripts\ruff.exe check app tests && D:\Furrever\.venv\Scripts\mypy.exe app --ignore-missing-imports && D:\Furrever\.venv\Scripts\python.exe -m pytest tests/unit/test_auth_router.py tests/unit/test_password_reset.py tests/unit/test_web_auth.py tests/integration/test_auth_integration.py tests/integration/test_oauth_integration.py tests/integration/test_password_reset_integration.py tests/integration/test_phase_6c0a_auth_session_hardening.py tests/integration/test_phase_6c0f_password_session_revocation.py tests/integration/test_rate_limiting.py tests/integration/test_token_rotation.py tests/integration/test_otp_verification.py tests/integration/test_account_settings_integration.py -q --tb=short` | `ruff`: **All checks passed!**; `mypy`: **Success: no issues found in 68 source files**; `pytest`: **86 passed, 1 warning** (`StarletteDeprecationWarning: HTTP_422_UNPROCESSABLE_ENTITY`, `422.32s`) |
| Backend OAuth Security & Config Unit Tests | `cd D:\Furrever\backend; D:\Furrever\.venv\Scripts\python.exe -m pytest tests/unit/test_oauth_security.py tests/unit/test_config.py -q --tb=short` | **28 passed** (`132.70s`) |

---

## G. Remaining Blockers & Status Classification

- **Implemented:** 15–128 char no-whitespace password creation/reset/change policy; legacy `<15`-char and whitespace login compatibility; Google Identity Services ID-token verification endpoint + frontend integration; mandatory OAuth signup consent; Apple Sign-In disabled *Coming Soon*; persistent `furever_local_dev` (`017`) Compose alignment.
- **Locally Tested:** All 12 backend auth/OAuth/reset/rate-limit/rotation/OTP/settings test files (`86 passed`), `test_oauth_security.py` + `test_config.py` (`28 passed`), `ruff`, `mypy`, frontend `eslint`, `tsc`, Vitest (`56 passed`), Nitro production build, and Playwright Chromium E2E against `furrever-api-1` + `furever_local_dev` (`2 passed`).
- **Independently Verified:** PostgreSQL schema/revisions (`furever_local_dev=017`, `furever_test=017`, `furever_demo=015`), `consent_records` immutability trigger, `uq_users_email_case_insensitive`, and `/health` + `/ready` + `/api/v1/config/oauth` runtime responses.
- **Mocked:** Google OAuth token verification (`test_oauth_integration.py`, `test_oauth_security.py`) and simulated OTP activation in Playwright E2E.
- **Deferred:** Live Google OAuth verification with real `GOOGLE_OAUTH_CLIENT_ID` / `VITE_GOOGLE_CLIENT_ID` (awaiting client credentials); Apple Sign-In (intentionally kept disabled *Coming Soon*); `furever_demo` (`015`) left untouched per preservation rules.
- **Failed:** None in the executed post-edit suites.
