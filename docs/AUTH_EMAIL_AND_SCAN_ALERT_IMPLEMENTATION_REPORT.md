# Pawgangs — Authentication Emails & Pet Scan Notifications Report (Final Audit)

**Date:** 2026-12-06
**Repository:** `D:\Furrever`
**Branch:** `auth-checkout`

## 1. Existing Implementation & Final Audit Findings

1. **Account Creation — Email OTP (`PASS`):**
   - `register_user` -> `create_challenge` -> `verify_otp_and_activate` enforces CSPRNG 6-digit OTPs, keyed HMAC-SHA256 digests (`compute_otp_hash`), 10-minute expiry, 5-attempt lockout, single-use consumption, and IP/account rate limits + 60s resend cooldown (`/auth/email/challenges`).
   - `SmtpEmailProvider.send_verification_email` renders the branded, responsive HTML + plain-text template (`"Verify your Pawgangs account"`) via `build_verification_otp_email`.
2. **Forgot Password — Email OTP (`PASS`):**
   - `POST /auth/password/forgot-otp`, `POST /auth/password/verify-otp`, and `POST /auth/password/reset-otp` implement OTP-based password reset on the existing `PasswordResetChallenge` table (no schema/migration changes) with 15-minute expiry, Redis 5-attempt lockout, 60s cooldown, Argon2id hashing, fail-closed `revoke_all_user_sessions`, and generic enumeration-resistant responses.
   - `SmtpEmailProvider.send_password_reset_otp_email` renders `"Your Pawgangs password reset code"`.
3. **Location Privacy & Static Map Preview (`PASS` after fix):**
   - **Defect found & fixed:** The initial `staticmap.openstreetmap.de` URL failed DNS resolution (`ConnectError [Errno 11001] getaddrinfo failed`) and relied on 2-decimal rounding without re-running grid generalization.
   - **Resolution:** Updated `build_generalized_static_map_url` in [services.py (notifications)](file:///D:/Furrever/backend/app/modules/notifications/services.py) to re-apply `generalize_coordinates(...)` (`0.05°` ~5.5 km grid, `MIN_UNCERTAINTY_RADIUS_METERS = 5000`) and map to a **zoom-12 OpenStreetMap slippy tile** (`https://tile.openstreetmap.org/12/{xtile}/{ytile}.png`), which covers a ~7–9+ km area per tile, contains only integer tile indices (no raw or rounded lat/lng in the URL, no street address, no pin/marker, no Google Maps dependency), and was verified live to return `HTTP 200`, `Content-Type: image/png`, `47,067` bytes (`\x89PNG`).
   - Verified via `haversine_distance_meters` that the `>= 5000 m` generalized circle covers raw points inside the cell, and verified neither `wa_text`, `content_variables`, nor `static_map_url` contains raw GPS coordinates or street addresses.
4. **Dashboard Scan Links (`PASS` after fix):**
   - **Defect found & fixed:** Passing a bare base URL without `/dashboard` could previously produce `/scans` instead of the active frontend route `dashboard.scans.tsx` (`/dashboard/scans`).
   - **Resolution:** Added `build_scan_details_url` in [services.py (notifications)](file:///D:/Furrever/backend/app/modules/notifications/services.py) to normalize `/scans`, `/dashboard`, `/dashboard/`, `/dashboard/scans`, and bare base URLs to `/dashboard/scans`.
5. **Twilio WhatsApp Media Template (`PASS` in code / `BLOCKED` on live Twilio template inspection):**
   - Verified in [provider.py (sms/whatsapp)](file:///D:/Furrever/backend/app/modules/sms/provider.py) and unit tests that:
     - Freeform mode (`content_sid=None`) sends `Body` + `MediaUrl`.
     - Template mode (`content_sid` set) sends `ContentSid` + `ContentVariables` (`1`–`5`) and **never** sends `MediaUrl` alongside `ContentSid`.
   - **Blocker:** `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM_NUMBER`, and `TWILIO_WHATSAPP_CONTENT_SID` are unconfigured/empty in `.env`, so inspecting a live approved Meta/Twilio Content Template for dynamic image header support is **BLOCKED**.

## 2. Files Modified & Created

- **[templates.py](file:///D:/Furrever/backend/app/modules/email/templates.py)** *(created)*
- **[provider.py (email)](file:///D:/Furrever/backend/app/modules/email/provider.py)**
- **[services.py (auth)](file:///D:/Furrever/backend/app/modules/auth/services.py)**, **[schemas.py (auth)](file:///D:/Furrever/backend/app/modules/auth/schemas.py)**, **[router.py (auth)](file:///D:/Furrever/backend/app/modules/auth/router.py)**
- **[services.py (notifications)](file:///D:/Furrever/backend/app/modules/notifications/services.py)** & **[provider.py (sms/whatsapp)](file:///D:/Furrever/backend/app/modules/sms/provider.py)**
- **[test_email_provider.py](file:///D:/Furrever/backend/tests/unit/test_email_provider.py)** & **[test_auth_and_scan_notifications.py](file:///D:/Furrever/backend/tests/unit/test_auth_and_scan_notifications.py)** *(created)*
- **[AUTH_EMAIL_AND_SCAN_ALERT_IMPLEMENTATION_REPORT.md](file:///D:/Furrever/docs/AUTH_EMAIL_AND_SCAN_ALERT_IMPLEMENTATION_REPORT.md)**

## 3. Verification Matrix & Exact Results

| Check | Status | Details |
|---|---|---|
| Automated unit tests (`pytest tests/unit/test_auth_and_scan_notifications.py tests/unit/test_email_provider.py tests/unit/test_notifications_flow.py tests/unit/test_immediate_scan_and_notifications.py -v`) | **PASS** | **39 passed, 0 failed, 0 skipped** (`135.35s`, run after final edits with `DB_SSL_MODE=disable` and local `DATABASE_URL` for `conftest.py` isolation) |
| OSM zoom-12 static map URL reachability (`https://tile.openstreetmap.org/12/2930/1899.png`) | **PASS** | `HTTP 200`, `Content-Type: image/png`, `47,067` bytes (`\x89PNG` signature) |
| Controlled Gmail SMTP delivery (`pawgangs4@gmail.com` via `smtp.gmail.com:587` + STARTTLS) | **PASS** | `PW_LEN_NO_WS: 16`; `GMAIL_REG_OTP_SENT: True`, `GMAIL_RESET_OTP_SENT: True` |
| Live Twilio WhatsApp template inspection & live WhatsApp delivery | **BLOCKED** | `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM_NUMBER`, and `TWILIO_WHATSAPP_CONTENT_SID` are unconfigured in `.env` |
| Full live DB + Redis HTTP E2E flow | **NOT TESTED** | Automated OTP/notification verification used mocked DB/Redis; live Gmail SMTP was tested directly via `SmtpEmailProvider` |

## 4. Remaining Blockers / Manual Actions

1. Configure `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM_NUMBER`, and an approved `TWILIO_WHATSAPP_CONTENT_SID` (with dynamic image header / media variable `{{5}}` mapped to the zoom-12 OSM tile URL and `{{1}}`–`{{4}}` mapped to pet name, scan time, approximate area, and `/dashboard/scans` link) in `.env` when ready for live WhatsApp verification with an authorized test recipient.
