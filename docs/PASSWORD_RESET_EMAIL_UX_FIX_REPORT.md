# Pawgangs — Password Reset Email UX Fix Report

**Date:** 2026-12-06
**Repository:** `D:\Furrever`
**Branch:** `auth-checkout`

## 1. Issues Identified & Fixed

1. **Unbranded HTML & Raw URL Exposure:** `SmtpEmailProvider.send_password_reset_email` previously rendered unbranded HTML and printed the raw reset URL (`Link:<br>{target_url}`) inside the HTML body, while `SendGridEmailProvider.send_password_reset_email` hardcoded `http://localhost:8000/reset-password.html` as its fallback.
2. **Production `localhost` Guard:** `Settings.production_readiness_issues()` checked `https://` on `FRONTEND_BASE_URL` but did not explicitly flag `localhost` / `127.0.0.1`.

## 2. Exact Changes

- **[templates.py](file:///D:/Furrever/backend/app/modules/email/templates.py):** Added `build_password_reset_email(reset_url, expires_minutes=15)` using the Pawgangs indigo/peach/cream design system, heading `"Let's reset your password"`, friendly copy, `"Reset my password"` CTA button, 15-minute single-use expiry notice, and security footer. The raw reset URL is placed only in the CTA `href` in HTML and in the plain-text fallback.
- **[provider.py](file:///D:/Furrever/backend/app/modules/email/provider.py):** Updated both `SmtpEmailProvider.send_password_reset_email` and `SendGridEmailProvider.send_password_reset_email` to use `build_password_reset_email` and configured `frontend_base_url` (from `settings.FRONTEND_BASE_URL`), removing the hardcoded `http://localhost:8000/reset-password.html` fallback.
- **[config.py](file:///D:/Furrever/backend/app/core/config.py):** Updated `production_readiness_issues()` to reject `localhost` and `127.0.0.1` in `FRONTEND_BASE_URL`.

## 3. Security Preservation

- Preserved `/sign-in?mode=reset` token/fragment flow, SHA-256 token hashing, 15-minute expiry, single-use `FOR UPDATE` consumption, Argon2id hashing, fail-closed `revoke_all_user_sessions`, IP/account rate limits, OAuth-only/pending suppression, and generic enumeration-resistant responses.
- Reset tokens and OTPs are never logged.

## 4. Test Results

- `pytest tests/unit/test_email_provider.py tests/unit/test_auth_and_scan_notifications.py -v` (`DB_SSL_MODE=disable`): **PASS — 29 passed, 0 failed, 0 skipped** (`94.85s`).
  - Verified `"Reset your Pawgangs password"` subject, `"Reset my password"` CTA, no raw URL in primary HTML text, configured `FRONTEND_BASE_URL` usage, and `localhost` rejection in `production_readiness_issues()`.
