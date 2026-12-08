# Pawgangs — Unified Transactional Email Header & Brand System Report

**Date:** 2026-12-06
**Repository:** `D:\Furrever`
**Branch:** `auth-checkout`

## 1. Complete Transactional Email Template Inventory

| Workflow | Dispatch Method & Builder | Status |
|---|---|---|
| Registration OTP verification | `EmailProvider.send_verification_email` -> `build_verification_otp_email` | **Updated** (shared two-tier header + body across `SmtpEmailProvider` & `SendGridEmailProvider`) |
| Password-reset OTP | `EmailProvider.send_password_reset_otp_email` -> `build_password_reset_otp_email` | **Updated** (shared two-tier header + body) |
| Password-reset link | `EmailProvider.send_password_reset_email` -> `build_password_reset_email` | **Updated** (shared two-tier header + body) |
| Pet-tag scan alert | `EmailProvider.send_scan_alert_email` -> `build_scan_alert_email` | **Updated** (replaced legacy `<h2>Urgent Alert</h2>` across `SmtpEmailProvider` & `SendGridEmailProvider`) |
| Order confirmation | *Not implemented in `commerce` module* | **Not applicable** (no order confirmation email template/dispatch exists in codebase) |
| Shipping & delivery updates | *Not implemented in `commerce` module* | **Not applicable** (no shipping update email template/dispatch exists in codebase) |

## 2. Exact Brand Colors & Shared Two-Tier Header

Implemented in [templates.py](file:///D:/Furrever/backend/app/modules/email/templates.py):
- **Top accent bar:** `#3B3E79` (`height:42px`, full-width, zero text/icons/decorations)
- **Warm cream logo band:** `#F7EBD3` (`padding:26px 32px`, bottom divider `1px solid #E6D6B8`)
- **Paw icon badge:** `40px` circular `#F8B897` background with centered `#252E7A` symmetrical 4-toe + 1-pad paw print (`5px x 6px` inner toes, `4px x 5px` outer toes, `3px` horizontal/vertical separation, `14px x 10px` central palm pad)
- **Wordmark:** lowercase `pawgangs.` (`#252E7A` text + `#F8B897` period, `27px`, weight `800`, `-0.02em` tracking, `Plus Jakarta Sans` / `DM Sans` / `Inter` + system fallbacks)
- **Outer canvas & card:** `#FDF8EE` outer canvas, `#FFFDF9` card (`max-width:600px`, `16px` radius, `#E6D6B8` border), `#252E7A` headings (`line-height:1.28`, `letter-spacing:-0.01em`), `#2D2A32` body copy (`line-height:1.6`), `#3B3E79` primary CTA (`#FFFFFF` text, `padding:14px 30px`, `line-height:1.2`, `letter-spacing:0.01em`), `#FCF8EE` OTP/notice boxes (`letter-spacing:4px` on 6-digit OTP), and `#F7EBD3` table-wrapped footer (`padding:20px 32px 24px`, `table-layout:fixed`, `overflow-wrap:anywhere` for clip-free mobile wrapping).

## 3. Paw Icon Implementation & Email-Client Compatibility

- **Approach:** Pure table-based HTML paw icon (`_render_paw_badge()`) using `#F8B897` circular container and `#252E7A` rounded table cells (4 toe pads + 1 main pad).
- **Compatibility rationale:** Gmail strips inline `<svg>` and `data:image/png;base64,...` URIs, and external images are often blocked by default. A pure table-based paw badge renders reliably across Gmail, Apple Mail, Outlook, and Mailpit with zero external requests and zero image-blocking issues.

## 4. Files Modified

- [templates.py](file:///D:/Furrever/backend/app/modules/email/templates.py)
- [provider.py](file:///D:/Furrever/backend/app/modules/email/provider.py)
- [test_email_provider.py](file:///D:/Furrever/backend/tests/unit/test_email_provider.py)
- [PAWGANGS_UNIFIED_EMAIL_DESIGN_REPORT.md](file:///D:/Furrever/docs/PAWGANGS_UNIFIED_EMAIL_DESIGN_REPORT.md)

## 5. Verification Results

- **Visual Polish Applied (`templates.py`):** Added `font-variant-numeric:tabular-nums` to the 6-digit OTP display (`letter-spacing:4px`) and explicit `line-height:1.6` on body paragraphs across `build_password_reset_email`, `build_verification_otp_email`, and `build_password_reset_otp_email`, preserving the `40px` `#F8B897` paw badge (`#252E7A` 4 toes + 1 central pad), two-tier header, and clip-free `overflow-wrap:anywhere` footer.
- **Backend Unit Tests (`pytest tests/unit/test_email_provider.py tests/unit/test_auth_and_scan_notifications.py -v`, `DB_SSL_MODE=disable`):** **PASS — 31 passed, 0 failed, 0 skipped** (`104.79s`).
- **Local Mailpit Delivery (`127.0.0.1:1025` -> `http://127.0.0.1:8025/api/v1/messages`):** **PASS** (`MAILPIT_FINAL_SEND: True True`; `Verify your Pawgangs account` and `Reset your Pawgangs password` verified in Mailpit).
- **Playwright Desktop (`720px`) & Mobile (`375px`) Rendered Previews (visually inspected):**
  - `final_verify_desktop.png` (`720px`) / `final_verify_mobile.png` (`375px`) — verified 4-toe+1-pad paw proportions, heading/paragraph spacing, `"Verify your email address"` CTA readability, `482910` tabular OTP spacing, and clip-free footer wrapping.
  - Earlier unified previews: `polished_verify_*`, `unified_u_verify_*`, `unified_u_reset_otp_*`, `unified_u_reset_link_*`, `unified_u_scan_alert_*`.
- **Remaining Limitations:** Order confirmation and shipping update emails do not yet exist in `backend/app/modules/commerce`; if added later, they should wrap their body content in `_render_email_shell(...)`.
