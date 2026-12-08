# Pawgangs — Password Reset E2E Recipient & Gmail Preview Fix Report

**Date:** 2026-12-06
**Repository:** `D:\Furrever`
**Branch:** `auth-checkout`

---

## Part A — Trace of `user.name+alias@example.in`

### 1. Root Cause of the Previous E2E Recipient
During the earlier manual password-reset E2E check (`POST /api/v1/auth/password/forgot`), the test script queried the local `furever_local_dev` database with:

```sql
SELECT email FROM users WHERE status = 'active' AND hashed_password IS NOT NULL LIMIT 1
```

Because the first matching active user row in `furever_local_dev` was a synthetic verification user with email `user.name+alias@example.in` (originally created during auth/DB verification), the `POST /api/v1/auth/password/forgot` request normalized that address (`func.lower(User.email)` in `backend/app/modules/auth/services.py::request_password_reset`), created a `PasswordResetChallenge`, and dispatched `send_password_reset_email(to_email=user.email, ...)` via `SmtpEmailProvider` to `smtp.gmail.com:587`. Gmail SMTP accepted the message at the protocol level, while inbox delivery to `@example.in` was impossible because `example.in` is a synthetic placeholder domain.

### 2. Repository-Wide Classification of Placeholder Occurrences
Searched `D:\Furrever\backend`, `D:\Furrever\docs`, and `D:\Furrever\scripts` for `user.name+alias@example.in`, `example.in`, and `example.com`:

- **Production application & email code (`backend/app/**`):** `0` occurrences of `user.name+alias@example.in`, `example.in`, or `example.com`.
- **Reusable scripts (`scripts/`, `backend/scripts/`):** `0` occurrences of `user.name+alias@example.in` or `example.in`. No reusable E2E password-reset script existed in `scripts/` or `backend/scripts/`.
- **Unit & integration tests (`backend/tests/**`):** All occurrences of `@example.in` / `@example.com` (including `backend/tests/unit/test_email_provider.py`, `backend/tests/unit/test_commerce_razorpay_and_mock.py`, `backend/tests/unit/test_guest_order_authorization.py`, `backend/tests/unit/test_production_hardening.py`, `backend/tests/integration/*.py`) are isolated unit/integration test fixtures that mock or intercept outbound email dispatch and never contact live SMTP servers.
- **Documentation (`docs/`):**
  - `docs/AUTH_AND_DB_VERIFICATION_REPORT.md` (line 60): historical record of `User.Name+alias@example.in` sign-up verification.
  - `docs/PAWGANGS_API_RECREATION_AND_EMAIL_E2E_TEST_REPORT.md` (lines 46–47): historical record of the `user.name+alias@example.in` E2E run.
  - `docs/ACCOUNT_SETTINGS_IMPLEMENTATION.md`, `docs/PASSWORD_RESET_IMPLEMENTATION.md`, `docs/SENDGRID_LIVE_VERIFICATION.md`: API/example payload documentation using `@example.com`.

---

## Part B — E2E Testing Procedure Guardrails

- **Live Gmail testing rule:** Never select an arbitrary `LIMIT 1` row from `users` for live SMTP/Gmail E2E tests. Always target an explicit real Gmail mailbox or Gmail `+alias` (e.g., via an environment variable such as `PAWGANGS_E2E_EMAIL`) belonging to an active user, and reject synthetic placeholder domains (`example.com`, `example.in`, `example.org`, `example.net`).
- **Automated test safety:** Automated unit tests remain fully mocked/isolated and do not send live emails.

---

## Part C — Gmail Inbox Preview Text Fix (`backend/app/modules/email/templates.py`)

1. **Isolated hidden preheader with whitespace padding (`_render_email_shell`):**
   - Replaced the bare `<span>` preheader with a dedicated hidden preheader `<div>` (`display:none;font-size:1px;line-height:1px;max-height:0px;max-width:0px;opacity:0;overflow:hidden;mso-hide:all;`) followed by a second hidden `<div>` containing 40 `&nbsp;&zwnj;` pairs (`&nbsp;&zwnj;` * 40) before the visible `pawgangs.` wordmark table.
   - This prevents Gmail from concatenating the visible `pawgangs.` header wordmark onto the snippet (`pawgangs.Let's reset your password...`).
2. **Purpose-specific preheaders:**
   - `build_password_reset_email`: updated preheader to `"Let's reset your Pawgangs password. Use the secure button below to continue."`
   - `build_verification_otp_email`: retains `"Your Pawgangs verification code is {otp_code} (expires in {expires_minutes} minutes)."` with the new `&nbsp;&zwnj;` padding.
   - `build_password_reset_otp_email`: retains `"Your Pawgangs password reset code is {otp_code} (expires in {expires_minutes} minutes)."` with the new `&nbsp;&zwnj;` padding.
   - Visible `pawgangs.` wordmark, two-tier header, colors, paw badge, footer, and CTA remain unchanged.

---

## Part D — SMTP Acceptance Log Accuracy (`backend/app/modules/email/provider.py`)

- Updated `SmtpEmailProvider._send_mail()` (line 408) from:
  ```python
  logger.info("SMTP: Email delivered to %s via %s:%s", to_email, self.host, self.port)
  ```
  to:
  ```python
  logger.info("SMTP: Email accepted by %s:%s for %s", self.host, self.port, to_email)
  ```
- This accurately reflects SMTP server acceptance (`send_message` completion) without claiming end-to-end inbox delivery, and logs no passwords, OTPs, or reset tokens.

---

## Part E — Verification Results

1. **Unit Tests (`tests/unit/test_email_provider.py` + `tests/unit/test_auth_and_scan_notifications.py`):**
   - Added `test_email_preheader_is_isolated_with_padding` and `test_smtp_send_mail_logs_acceptance_not_delivery` in `backend/tests/unit/test_email_provider.py`.
   - Executed with `$env:DB_SSL_MODE = "disable"` and `$env:DATABASE_URL = "postgresql+asyncpg://postgres:postgres@localhost:5432/furever"`:
     - **34 passed in 165.74s** (0 failed, 0 skipped).
2. **Ruff Lint (`python -m ruff check app/modules/email/provider.py app/modules/email/templates.py tests/unit/test_email_provider.py`):**
   - **All checks passed!** (exit code `0`).
3. **Bytecode Compilation (`python -m compileall -q app`):**
   - **Passed** (exit code `0`).
