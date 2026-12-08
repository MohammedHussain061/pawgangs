# Pawgangs — Transactional Email Rendering & Password Privacy Fix Report

**Date:** 2026-12-06
**Repository:** `D:\Furrever`
**Branch:** `auth-checkout`

## 1. Root Cause of Outdated Email Rendering

1. **Stale Container Images:** Inspection of `furrever-api-1` and `furrever-worker-1` (`docker compose exec api ...`) showed the running containers had `BRAND_INK: MISSING` and `HAS_BUILD_PW_RESET: False` because their images had been built before `backend/app/modules/email/templates.py` was redesigned to the Pawgangs indigo (`#4a4a8a`), peach (`#fdbd9b`), and warm cream (`#fef6e7`) theme.
2. **Legacy Dispatch Paths Fixed Earlier:** `SmtpEmailProvider.send_password_reset_email` and `SendGridEmailProvider.send_password_reset_email` previously rendered inline legacy HTML with raw URLs and a hardcoded `http://localhost:8000/reset-password.html` fallback. Both now route through `build_password_reset_email` in `templates.py` and configured `FRONTEND_BASE_URL`, while `Settings.production_readiness_issues()` rejects `localhost` / `127.0.0.1` in production.

## 2. Root Cause of Password & Email Display After Reset

- **Shared React State Across `/sign-in` Modes (`frontend-upstream/src/routes/sign-in.tsx`):**
  - `SignInPage` renders both `mode="reset"` and the default sign-in form using the same `useState` hooks (`email`, `password`, `confirmPassword`, `showPw`, `showConfirmPw`).
  - After `resetPassword(...)` succeeded, `handleReset` called `navigate({ to: "/sign-in" })` without clearing `password`, `confirmPassword`, `resetToken`, `email`, or `showPw`.
  - Because the route remained `/sign-in`, `SignInPage` stayed mounted and immediately displayed the newly entered password (even in plaintext if `showPw` was toggled) and email inside the sign-in form inputs.

## 3. Security & UX Fixes Implemented

- **[sign-in.tsx](file:///D:/Furrever/frontend-upstream/src/routes/sign-in.tsx):**
  - Cleared `password`, `confirmPassword`, `resetToken`, `email`, `showPw`, `showConfirmPw`, and `errorMsg` immediately upon successful password reset in `handleReset`.
  - Added a `useEffect` on `mode` transitions to clear sensitive `password`, `confirmPassword`, `showPw`, `showConfirmPw` (and `resetToken` / `email` when leaving those modes) so credentials never leak across auth views.
  - Updated the success toast to: `"Your password has been updated successfully. You can now sign in with your new password."`
  - Fixed reset-form expiry text from `"1 hour"` to `"15 minutes"` to match backend `PasswordResetChallenge` TTL.
  - Preserved native `autoComplete="email"` and `autoComplete="current-password"` so browser password managers continue working normally.
- **[sign-in.reset-privacy.test.tsx](file:///D:/Furrever/frontend-upstream/src/test/sign-in.reset-privacy.test.tsx)** *(created)*: Added end-to-end UI regression test for `reset -> redirect -> sign-in`, verifying cleared inputs, masked password field, generic toast, intact `autoComplete` attributes, and zero password leakage in DOM, `localStorage`, `sessionStorage`, or URL.
- **[test_auth_and_scan_notifications.py](file:///D:/Furrever/backend/tests/unit/test_auth_and_scan_notifications.py):** Added `test_password_reset_response_and_logs_never_expose_password` verifying response body contains only `{"message": ...}`, logs redact password and token, `hashed_password` uses `$argon2id$`, and `revoke_all_user_sessions` is invoked.

## 4. Container Rebuild & Verification

- Rebuilt and recreated `api` and `worker` containers without touching persistent DB/Redis/MinIO volumes (`docker compose up -d --build --force-recreate api worker`).
- Verified inside both `api` and `worker`:
  - `API: http://localhost:8080 #4a4a8a True SmtpEmailProvider`
  - `WORKER: http://localhost:8080 #4a4a8a True SmtpEmailProvider`

## 5. Automated Test & Live Email Delivery Results

- **Backend (`pytest tests/unit/test_email_provider.py tests/unit/test_auth_and_scan_notifications.py -v`, `DB_SSL_MODE=disable`):** **PASS — 30 passed, 0 failed, 0 skipped** (`118.57s`).
- **Frontend (`D:\Furrever\frontend-upstream`):**
  - `npx tsc --noEmit`: **PASS** (exit code `0`)
  - `npm test -- --maxWorkers=1`: **PASS — 19 test files passed, 126 tests passed, 0 failed, 0 skipped** (`47.17s`)
  - `npm run build`: **PASS** (exit code `0`)
- **Live Gmail SMTP Submission from Rebuilt `api` Container (`pawgangs4@gmail.com` via `smtp.gmail.com:587`):**
  - `send_verification_email`: **PASS** (`True`)
  - `send_password_reset_otp_email`: **PASS** (`True`)
  - `send_password_reset_email`: **PASS** (`True`)
  - Note: Visual rendering in the recipient inbox client itself should be confirmed by opening the 3 delivered messages in `pawgangs4@gmail.com`.
