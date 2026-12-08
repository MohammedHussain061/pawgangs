# Pawgangs — Email OTP Verification UX Fix Report

**Date:** 2026-12-06
**Repository:** `D:\Furrever`
**Active Frontend:** `D:\Furrever\frontend-upstream`
**Backend:** `D:\Furrever\backend`

## 1. Root Cause

1. **Visible Internal Challenge ID in Verification Email:** `build_verification_otp_email` (`backend/app/modules/email/templates.py`) rendered `Verification Challenge ID: <uuid>` in plain text and `Challenge ID: <code><uuid></code>` in HTML, exposing internal challenge identifiers to users even though the `"Verify your email address"` CTA already carried `?mode=verify&challenge_id=<uuid>`.
2. **Frontend Verification UX Gaps (`frontend-upstream/src/routes/sign-in.tsx`):**
   - Before clicking the email CTA link, `/sign-in?mode=verify` displayed a dead-end `"No verification challenge found"` message alongside the OTP input and disabled button.
   - `challenge_id` was only read from URL search params on render and not persisted in `sessionStorage`, so refreshing or navigating without query params could lose the verification context.
   - The `"Verify email"` button was only disabled on `!challenge_id || isLoading` rather than also enforcing 6-digit numeric OTP validation (`/^\d{6}$/`).
   - Resending the verification email failed if `email` state was empty (for example, after opening the email link in a fresh tab) and did not clear stale challenge context.

## 2. Files Modified / Created

- **[templates.py](file:///D:/Furrever/backend/app/modules/email/templates.py):** Removed the visible `Challenge ID` line from both plain-text and HTML bodies of `build_verification_otp_email`, while preserving the `"Verify your email address"` CTA pointing to `/sign-in?mode=verify&challenge_id=<challenge_id>`, prominent 6-digit OTP, and 10-minute expiry notice.
- **[sign-in.tsx](file:///D:/Furrever/frontend-upstream/src/routes/sign-in.tsx):**
  - Automatically initializes `activeChallengeId` from URL `challenge_id` and persists it in `sessionStorage` (`pawgangs_verify_challenge_id` / `pawgangs_verify_email`) so refreshing preserves verification context.
  - Replaced the `"No verification challenge found"` dead-end with a `"Check your email to continue"` state when awaiting the email link.
  - Enforced 6-digit numeric OTP validation (`disabled={isLoading || !activeChallengeId || !isOtpValid}`).
  - Added user-friendly error handling for `INVALID_OTP` and `CHALLENGE_NOT_FOUND_OR_EXPIRED` (clearing stale challenge context on expiry/success) and added an email input in the resend section so resending works even in a fresh tab.
- **[test_email_provider.py](file:///D:/Furrever/backend/tests/unit/test_email_provider.py)** & **[test_auth_and_scan_notifications.py](file:///D:/Furrever/backend/tests/unit/test_auth_and_scan_notifications.py):** Added backend regression assertions verifying no visible `Challenge ID` in email bodies, CTA link format, invalid/expired/reuse rejection, and single-use account activation.
- **[sign-in.verify.test.tsx](file:///D:/Furrever/frontend-upstream/src/test/sign-in.verify.test.tsx)** *(created)*: Added frontend tests covering automatic challenge initialization, 6-digit Verify button enablement, `sessionStorage` refresh persistence, invalid/expired error handling, and resend flow.

## 3. New Verification Flow

1. User registers on `/sign-in?mode=register`; backend creates a pending user and sends the `"Verify your Pawgangs account"` email containing the 6-digit OTP, 10-minute expiry, and `"Verify your email address"` CTA (`/sign-in?mode=verify&challenge_id=...`) with no visible Challenge ID.
2. Frontend navigates to `/sign-in?mode=verify`, stores the email for resend convenience, and instructs the user to click the email button.
3. Clicking the email CTA opens `/sign-in?mode=verify&challenge_id=...`; `SignInPage` automatically initializes and persists `activeChallengeId` in `sessionStorage`.
4. User enters 6 numeric digits, enabling `"Verify email"`.
5. Submitting calls `POST /auth/email/verify` with `{ challenge_id, otp }`; backend validates the keyed HMAC digest, expiry, 5-attempt limit, and single-use state before activating the account, then frontend clears `sessionStorage` and navigates to `/sign-in`.

## 4. Security Considerations

- Backend challenge validation (`challenge_id` + keyed HMAC-SHA256 OTP digest, 10-minute expiry, `FOR UPDATE` locking, max 5 attempts, single-use consumption, and rate limits/cooldowns) remains completely intact.
- Account activation still occurs strictly inside `verify_otp_and_activate` after valid OTP verification.
- Internal `challenge_id` is never displayed in the email body or requested from the user, and OTPs are never logged.

## 5. Tests Executed & Results

- **Backend (`D:\Furrever\backend`, mocked `smtplib.SMTP` & `AsyncSession`, `DB_SSL_MODE=disable`):**
  - `pytest tests/unit/test_email_provider.py tests/unit/test_auth_and_scan_notifications.py -v`: **PASS** — **28 passed, 0 failed, 0 skipped** (`104.89s`).
- **Frontend (`D:\Furrever\frontend-upstream`):**
  - `npx tsc --noEmit`: **PASS** (exit code `0`)
  - `npm test -- --maxWorkers=1`: **PASS** — **18 test files passed, 125 tests passed, 0 failed, 0 skipped** (`23.13s`)
  - `npm run build`: **PASS** (`vite build` + Nitro build, exit code `0`)
