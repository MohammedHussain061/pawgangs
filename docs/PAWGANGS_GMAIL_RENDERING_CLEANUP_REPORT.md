# Pawgangs — Gmail Rendering Cleanup & Email Header Logo Correction Report

**Date:** 2026-12-06
**Repository:** `D:\Furrever`
**Branch:** `auth-checkout`

---

## 1. Why the Previous Email-Header Logo Did Not Match the References
The previous `_render_paw_badge()` implementation in `backend/app/modules/email/templates.py` attempted to draw the paw print using nested HTML `<table>` cells (`4px x 5px` / `5px x 6px` / `14px x 10px`) filled with `&nbsp;` and `border-radius:999px`. In Gmail and other email clients, empty `&nbsp;` table cells with `font-size:1px` collapse or distort into a cramped cluster of misaligned dots rather than the smooth, organic paw badge shown in the reference artwork.

## 2. Inspection & Interpretation of Supplied References
Both original reference assets were located and inspected in `backend/app/modules/email/assets/` without modification:
- **`pawgangs-logo-ref1.png`** (`D:\Furrever\backend\app\modules\email\assets\pawgangs-logo-ref1.png`, `54x53` PNG): Shows the circular soft-peach badge (`#F8B897`) on the warm cream header background, containing a centered deep-indigo (`#252E7A`) paw print with four distinct, curved-arch oval toe pads and one larger rounded central palm pad.
- **`pawgangs-logo-ref2.png`** (`D:\Furrever\backend\app\modules\email\assets\pawgangs-logo-ref2.png`, `251x118` PNG): Shows the complete two-tier header lockup — solid deep-indigo top bar (`#3B3E79`) above the warm cream (`#F7EBD3`) logo band, with the circular peach paw badge on the left and the lowercase bold `pawgangs` (`#252E7A`) wordmark followed by a peach accent period (`.`, `#F8B897`) on the right.

Together, the two references confirm that `pawgangs-logo-ref1.png` is the exact paw badge symbol to pair with the `pawgangs.` wordmark inside the two-tier header.

## 3. Exact Logo Correction Made
- Removed the nested-table paw construction from `_render_paw_badge()` in `backend/app/modules/email/templates.py`.
- Replaced it with a single inline-CID `<img>` referencing `PAW_BADGE_ASSET_PATH` (`backend/app/modules/email/assets/pawgangs-logo-ref1.png`):
  ```html
  <img src="cid:pawgangs-paw-badge" width="44" height="43" alt="Pawgangs paw logo"
       style="display:block;width:44px;height:43px;border:0;outline:none;text-decoration:none;border-radius:999px;" />
  ```
- Preserved `44x43` proportions matching the `54x53` source PNG aspect ratio, paired with the `pawgangs.` wordmark (`#252E7A` + `#F8B897` period), with zero duplicate symbols or wordmarks.

## 4. Chosen Email Image-Delivery Method & Compatibility
- **Method:** RFC 2387 CID inline image embedding (`cid:pawgangs-paw-badge`) backed by `backend/app/modules/email/assets/pawgangs-logo-ref1.png` (no external hosting, no invented URLs, no fragile base64 data-URI in `<img src>`).
- **SMTP (`SmtpEmailProvider`):** Attaches the PNG via `html_part.add_related(..., maintype="image", subtype="png", cid="<pawgangs-paw-badge>", disposition="inline", filename="pawgangs-logo-ref1.png")`, producing a `multipart/related` MIME structure so Gmail renders the image inline rather than as a downloadable attachment.
- **SendGrid (`SendGridEmailProvider`):** Includes the PNG in `payload["attachments"]` with `"disposition": "inline"` and `"content_id": "pawgangs-paw-badge"`.

## 5. Root Cause of Gmail's `[...]` Indicator
- `_render_email_shell()` previously injected a hidden `<div>` containing 40 repeated `&nbsp;&zwnj;` pairs (`80` characters of invisible whitespace/ZWNJ padding) at the top of `<body>` alongside a dual-div hidden preheader hack. Gmail's content-trimming heuristic flags oversized hidden/whitespace-padding blocks at the top of the message body and collapses/surfaces `[...]`.
- **Fix:** Removed the `&nbsp;&zwnj;` padding `<div>` completely and kept a single minimal hidden preheader `<div>` (`display:none;max-height:0;overflow:hidden;mso-hide:all;`). Also replaced OTP-containing preheaders in `build_verification_otp_email` and `build_password_reset_otp_email` with generic, non-sensitive preview text so OTPs and reset tokens are never exposed in inbox snippets.

## 6. Root Cause of Bottom Clipping / Crowding
- The main 600px card `<table>` had `overflow:hidden` combined with `border-radius:16px`, which in Gmail/WebKit email renderers can clip the bottom border and footer padding at rounded corners.
- The footer also used an unnecessary nested `table-layout:fixed` wrapper table with `24px` bottom padding while the body cell had `28px` bottom padding directly under `_render_notice_box`.
- **Fix:** Removed `overflow:hidden` from the outer card `<table>` (applying explicit `border-top-left-radius:15px;border-top-right-radius:15px` on the top bar `<td>` and `border-bottom-left-radius:15px;border-bottom-right-radius:15px` on the footer `<td>`), removed the unnecessary nested footer table, increased body bottom padding to `32px`, and increased footer padding to `22px 28px 28px` with `word-wrap:break-word;overflow-wrap:break-word;`.

## 7. Files Changed
- `backend/app/modules/email/templates.py`: Replaced table-based paw badge with `cid:pawgangs-paw-badge` `<img>`, removed `&nbsp;&zwnj;` whitespace hack, sanitized OTP/reset preheaders, removed `overflow:hidden` on card `<table>` and unnecessary nested footer table, and increased bottom spacing.
- `backend/app/modules/email/provider.py`: Added `_load_paw_badge_bytes()` and inline CID attachment support to both `SmtpEmailProvider._send_mail` (`add_related(..., disposition="inline")`) and `SendGridEmailProvider._send_mail` (`attachments` with `disposition="inline"`).
- `backend/tests/unit/test_email_provider.py`: Updated header/preheader assertions for all 4 templates and added `test_smtp_and_sendgrid_embed_paw_badge_cid_inline`.

## 8. Test Commands & Actual Results
1. **Docker `api` container check:**
   - `docker compose exec -T api pytest tests/unit/test_email_provider.py tests/unit/test_auth_and_scan_notifications.py -q`
   - Result: Failed to execute (`exec: "pytest": executable file not found in $PATH` in the slim runtime `api` container).
2. **Backend Host `pytest` (with local PostgreSQL env):**
   - `$env:DB_SSL_MODE = "disable"; $env:DATABASE_URL = "postgresql+asyncpg://postgres:postgres@localhost:5432/furever"; pytest tests/unit/test_email_provider.py tests/unit/test_auth_and_scan_notifications.py -v`
   - Result: **35 passed in 115.02s** (0 failed, 0 skipped).
3. **Ruff & Bytecode Compilation:**
   - `python -m ruff check app/modules/email/provider.py app/modules/email/templates.py tests/unit/test_email_provider.py` -> **All checks passed!** (exit `0`).
   - `python -m compileall -q app` -> **Passed** (exit `0`).
4. **Generated HTML Check (all 4 templates):**
   - Verified `verification_otp`, `password_reset_otp`, `password_reset_link`, and `scan_alert` each contain `cid:pawgangs-paw-badge` exactly once, zero `&zwnj;` occurrences, and no `overflow:hidden` on the main card `<table>`.

## 9. Fresh Gmail Rendering Test & SMTP Acceptance Status
- **Status:** **Not sent (blocked on missing explicit recipient).**
- Checked `PAWGANGS_E2E_EMAIL` in the environment: not configured (`PAWGANGS_E2E_EMAIL_SET=no`). Per scope rules, no arbitrary database user or placeholder address was used, and no live email was dispatched.
- **SMTP acceptance:** Not applicable for this run (no live SMTP send executed).

## 10. Remaining Limitations & Manual Verification Required
- Live Gmail inbox rendering (confirming `[...]` disappearance, inline CID logo rendering, and bottom card spacing inside Gmail web/mobile) remains **unverified** until `PAWGANGS_E2E_EMAIL` is provided and a fresh non-sensitive test email is sent and visually inspected in Gmail.
- The Docker `api` container must also be rebuilt/recreated before live E2E testing against the API container so it picks up the updated `templates.py` and `provider.py`.
