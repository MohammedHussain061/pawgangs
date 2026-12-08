# Pawgangs — Official Email Logo Replacement Report

**Date:** 2026-12-08
**Repository:** `D:\Furrever`
**Branch:** `auth-checkout`

---

## 1. Previous Logo Implementation & Affected Templates
- Previously, `_render_paw_badge()` in `backend/app/modules/email/templates.py` generated an approximate paw badge using nested HTML `<table>` cells (`#F8B897` peach circle + `#252E7A` `&nbsp;` table pads) whenever `EMAIL_PAW_BADGE_URL` was unset.
- All four transactional email templates share `_render_unified_header()` -> `_render_paw_badge()`:
  1. `build_verification_otp_email` (Registration / email verification OTP)
  2. `build_password_reset_otp_email` (Password-reset OTP)
  3. `build_password_reset_email` (Forgot-password reset link)
  4. `build_scan_alert_email` (Pet-tag scan alert)

## 2. New Official Asset Location & Dimensions
- **Asset path:** `D:\Furrever\backend\app\modules\email\assets\pawgangs-official-logo-email-512.png`
- **Dimensions & format:** `512x512` square PNG (`347,312` bytes), converted losslessly from the supplied official image (`media_1796731330722_0334e3a2.jpg`) while preserving its exact artwork, square aspect ratio, colors, and black background.

## 3. Exact Files Changed
- `backend/app/modules/email/assets/pawgangs-official-logo-email-512.png` *(created)*
- `backend/app/modules/email/templates.py` *(modified)*:
  - Updated `PAW_BADGE_ASSET_PATH` to `EMAIL_ASSETS_DIR / "pawgangs-official-logo-email-512.png"`.
  - Replaced `_render_paw_badge()` (and retired `_resolve_https_badge_url()` + the old nested-table paw HTML) with `<img src="cid:pawgangs-paw-badge" width="40" height="40" alt="Pawgangs official logo" style="display:block;width:40px;height:40px;border:0;outline:none;text-decoration:none;border-radius:999px;" />`.
- `backend/tests/unit/test_email_provider.py` *(modified)*:
  - Updated `test_all_transactional_templates_share_unified_two_tier_header`, `test_smtp_and_sendgrid_embed_official_paw_logo_cid_inline`, and `test_all_templates_embed_official_cid_logo_and_preserve_plain_text`.
- `backend/app/modules/email/provider.py`, frontend/website files, `.env`, `.env.cloud`, auth logic, and DB schemas were **not** modified.

## 4. How Inline Image Rendering Works
- HTML templates reference `cid:pawgangs-paw-badge` without external URLs or embedded base64 data URIs.
- `SmtpEmailProvider._send_mail()` -> `_build_smtp_message()` -> `_attach_inline_paw_badge()` (`backend/app/modules/email/provider.py`) reads `PAW_BADGE_ASSET_PATH` (`_load_paw_badge_bytes()`) and attaches it via `html_part.add_related(..., maintype="image", subtype="png", cid="<pawgangs-paw-badge>", disposition="inline", filename="pawgangs-official-logo-email-512.png")`, producing `multipart/alternative` -> `[text/plain, multipart/related(text/html, image/png)]`.
- `SendGridEmailProvider._send_mail()` attaches the same PNG with `"disposition": "inline"` and `"content_id": "pawgangs-paw-badge"`.

## 5. Tests Executed & Actual Results
- `pytest tests/unit/test_email_provider.py tests/unit/test_auth_and_scan_notifications.py -v` (`DB_SSL_MODE=disable`): **42 passed, 1 warning in 135.61s (0:02:15)** (exit `0`; `StarletteDeprecationWarning` on `httpx`/`starlette.testclient`).
- `python -m ruff check app/modules/email/templates.py app/modules/email/provider.py tests/unit/test_email_provider.py`: **All checks passed!**.
- `python -m compileall -q app`: **Passed** (exit `0`).

## 6. Docker Asset Inclusion Verification
- `backend/Dockerfile` executes `COPY --chown=appuser:appuser app ./app` and `COPY --chown=appuser:appuser . .`.
- `backend/.dockerignore` does **not** exclude `*.png` or `assets/` (`PNG_IGNORED=False`).
- Note: Running Docker containers (`pawgangs-cloud-api-1`, etc.) were **not** rebuilt or restarted per task restrictions; a rebuild is required when deploying this logo update.

## 7. Remaining Limitations
- Live Gmail inbox rendering of the new `512x512` inline CID PNG (`347,312` bytes) has **not** been tested yet (no real emails were sent and cloud containers were not restarted).
- Note from earlier Dec 6 testing: inline `multipart/related` CID PNGs previously correlated with delayed/filtered Gmail delivery on `smtp.gmail.com:587`; once deployed/rebuilt, perform one controlled inbox check in Gmail.

---

## 8. Phase 1.1 — Asset Authenticity Validation & Local Mailpit Preview (2026-12-08)

### 8.1 Asset Authenticity & File-Size Discrepancy Investigation
- **Original supplied file:** `C:\Users\Rida\.gemini\antigravity\brain\ba09e756-0805-46a2-b1b8-0654a8d89574\.user_uploaded\media_1796731330722_0334e3a2.jpg` (`53,036` bytes, `512x512`, `Format24bppRgb` JPEG).
- **Repository asset:** `D:\Furrever\backend\app\modules\email\assets\pawgangs-official-logo-email-512.png` (`347,312` bytes, `512x512`, `Format24bppRgb` PNG, SHA-256 `de8806d7892b1f424dba5d6f5dbc10469bf96025606cbd0d038fcab5e9922267`).
- **Pixel-by-pixel comparison (`.NET System.Drawing.Bitmap`):**
  - `Pixel diff count: 0 / 262,144`
  - `Max channel diff: 0`
  - Top-left RGBA: `(0, 0, 0, 255)`; center RGBA: `(0, 14, 43, 255)`.
- **File-size discrepancy explanation:** The size difference (`53,036` bytes vs. `347,312` bytes) is solely due to container format: the original upload is a lossy JPEG, whereas the email asset is a lossless 24-bit RGB PNG preserving the exact decoded `512x512` pixel matrix, artwork, colors, proportions, and black background without re-compression loss. No asset modification was required.

### 8.2 Implementation Review
- `backend/app/modules/email/templates.py`: Confirmed all four transactional builders (`build_password_reset_email`, `build_verification_otp_email`, `build_password_reset_otp_email`, `build_scan_alert_email`) route through `_render_email_shell()` -> `_render_unified_header()` -> `_render_paw_badge()`, emitting `<img src="cid:pawgangs-paw-badge" width="40" height="40" alt="Pawgangs official logo" style="display:block;width:40px;height:40px;border:0;outline:none;text-decoration:none;border-radius:999px;" />`.
- `backend/app/modules/email/provider.py`: Confirmed `SmtpEmailProvider._build_smtp_message()` -> `_attach_inline_paw_badge()` attaches `PAW_BADGE_ASSET_PATH` as `image/png` inline CID `<pawgangs-paw-badge>`, and `SendGridEmailProvider._send_mail()` attaches the same PNG inline with `content_id="pawgangs-paw-badge"`.
- `backend/tests/unit/test_email_provider.py`: Confirmed coverage across all four templates and both SMTP/SendGrid providers.

### 8.3 Local Mailpit Preview Results
- **Local API safety & rebuild:** `furrever-api-1` had previously inherited Gmail SMTP settings from `.env`. Without modifying `.env` or `.env.cloud` and without touching `pawgangs-cloud-*`, `furrever-worker-1`, `furrever-mailpit-1`, `furrever-db-1`, `furrever-redis-1`, or `furrever-minio-1`, **only** `furrever-api-1` was rebuilt and recreated (`docker compose -p furrever -f compose.yaml up -d --build --no-deps api`) with process-level Mailpit overrides (`SMTP_HOST=mailpit`, `SMTP_PORT=1025`, `SMTP_USE_TLS=false`, `SMTP_FROM_EMAIL=noreply@pawgangs.local`).
- **Verified inside `furrever-api-1`:** `ENVIRONMENT='development'`, `EMAIL_PROVIDER='smtp'`, `SMTP_HOST='mailpit'`, `SMTP_PORT='1025'`, `SMTP_USE_TLS='false'`, and `/app/app/modules/email/assets/pawgangs-official-logo-email-512.png` (`347,312` bytes).
- **Local test emails dispatched to Mailpit (`logo-preview@example.com`, no external email sent):**
  1. Registration OTP (`2wvKrLRvehuzxhtmdF9FdX` — `Verify your Pawgangs account`)
  2. Password-reset link (`0xita4fRCk0o7iW5t30nNs` — `Reset your Pawgangs password`)
- **Mailpit API & MIME verification (`http://localhost:8025`):**
  - Both messages contain inline attachment `('pawgangs-official-logo-email-512.png', 'image/png', 'pawgangs-paw-badge', 347312, '2.2')` whose bytes match the repo PNG SHA-256 (`de8806d7892b1f424dba5d6f5dbc10469bf96025606cbd0d038fcab5e9922267`).
  - Both HTML bodies pass structural checks: `src="cid:pawgangs-paw-badge"`, `width="40" height="40"`, `border-radius:999px;`, `vertical-align:middle;` next to `pawgangs.`, `<meta name="viewport" content="width=device-width, initial-scale=1.0">`, `max-width:600px;width:100%;`, and no old HTML-table paw fallback.
- **Browser screenshot limitation:** Automated Chrome DevTools visual inspection (`browser` subagent) could not connect (`Could not find DevToolsActivePort for chrome at C:\Users\Rida\AppData\Local\Google\Chrome\User Data\DevToolsActivePort`), so live desktop/mobile browser screenshots were not captured automatically. Both emails remain available in local Mailpit (`http://localhost:8025`) for immediate visual review or automated screenshot capture once Chrome remote debugging is enabled.

### 8.4 Exact Files Changed in Phase 1.1
- `docs/PAWGANGS_OFFICIAL_EMAIL_LOGO_REPLACEMENT_REPORT.md` *(updated with Phase 1.1 results)*
- No code, asset, `.env`, `.env.cloud`, or frontend files were modified in Phase 1.1.
