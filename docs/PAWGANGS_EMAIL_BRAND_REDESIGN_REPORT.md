# Pawgangs — Transactional Email Brand Redesign Report

**Date:** 2026-12-06
**Repository:** `D:\Furrever`
**Branch:** `auth-checkout`

## 1. Design Decisions & Brand Alignment

- **Source of Truth:** `D:\Furrever\frontend-upstream\src\styles.css`, `src\routes\__root.tsx`, `src\components\site\Logo.tsx`, `src\components\ui\button.tsx`.
- **Palette Applied (Indigo + Peach on Warm Cream, zero pink):**
  - Indigo header & primary CTA: `#4a4a8a` (`#fefaf1` text)
  - Warm peach logo mark & wordmark dot: `#fdbd9b` (`#3a3a76` glyph)
  - Warm cream outer canvas: `#fef6e7`
  - Elevated card surface: `#fffdf9` with `#e8d9be` border
  - Body text: `#44484a`; muted/footer text: `#5d6569`; soft notice box: `#f8ecd8`
- **Typography:** `Manrope` for headings and wordmark (`pawgangs.`), `Figtree` for body text, with system-UI fallbacks (`-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif`).
- **Email-Client Compatibility:** Table-based responsive layout (`max-width:560px`, `width:100%`), inline CSS only (no external stylesheets or JS), `aria-label` on logo badge instead of inline `<svg>` (which Gmail strips), and complete plain-text fallbacks.

## 2. Shared Template Architecture ([templates.py](file:///D:/Furrever/backend/app/modules/email/templates.py))

Reusable rendering helpers shared across all transactional templates:
- `_render_email_shell` — outer cream canvas, rounded card, indigo `pawgangs.` header, heading, body slot, and warm muted footer.
- `_render_primary_cta` — centered `#4a4a8a` button with `12px` radius and `#fefaf1` label.
- `_render_otp_box` — `#fef6e7` surface with `#e8d9be` border and large spaced `#4a4a8a` digits.
- `_render_notice_box` — `#f8ecd8` security/guidance notice block.

## 3. Copy & Tone

- **Password Reset Link (`build_password_reset_email`):** `"Let's reset your password"`, friendly reassuring copy, `"Reset my password"` CTA, 15-minute single-use notice, `"Please don't share your password-reset link with anyone."`, and non-alarming ignore footer.
- **Password Reset OTP (`build_password_reset_otp_email`):** `"Let's reset your password"`, `"Your Pawgangs password reset code"` subject, 6-digit OTP box, 15-minute single-use notice.
- **Registration Verification (`build_verification_otp_email`):** `"Welcome to Pawgangs!"`, `"Verify your Pawgangs account"` subject, 6-digit OTP box (10-minute expiry), `"Verify your email address"` CTA, zero internal Challenge IDs shown.

## 4. Files Modified

- [templates.py](file:///D:/Furrever/backend/app/modules/email/templates.py)
- [provider.py](file:///D:/Furrever/backend/app/modules/email/provider.py)
- [config.py](file:///D:/Furrever/backend/app/core/config.py)
- [test_email_provider.py](file:///D:/Furrever/backend/tests/unit/test_email_provider.py)

## 5. Verification & Previews

- **Backend unit tests (`pytest tests/unit/test_email_provider.py tests/unit/test_auth_and_scan_notifications.py -v`, mocked SMTP/DB, `DB_SSL_MODE=disable`):** **PASS — 29 passed, 0 failed, 0 skipped** (`94.85s`).
- **Playwright HTML Preview Screenshots (rendered & visually inspected):**
  - `email_password_reset_desktop.png` / `email_password_reset_mobile.png`
  - `email_verification_desktop.png` / `email_verification_mobile.png`
- **Live inbox delivery in this session:** **NOT TESTED** (automated tests used mocked SMTP).
