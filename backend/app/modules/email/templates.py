"""Unified Pawgangs transactional email design system and HTML/plain-text builders.

Exact brand palette:
- Top accent bar:        #3B3E79
- Deep indigo paw icon:  #252E7A
- Wordmark:              #252E7A
- Accent period:         #F8B897
- Paw badge background:  #F8B897
- Warm cream header:     #F7EBD3
- Outer canvas:          #FDF8EE
- Main content card:     #FFFDF9
- Header divider:        #E6D6B8
- Primary CTA:           #3B3E79
"""

from html import escape
from pathlib import Path

EMAIL_ASSETS_DIR = Path(__file__).resolve().parent / "assets"
PAW_BADGE_CID = "pawgangs-paw-badge"
PAW_BADGE_ASSET_PATH = EMAIL_ASSETS_DIR / "pawgangs-official-logo-email-transparent-512.png"

TOP_BAR_HEX = "#3B3E79"
PAW_INK_HEX = "#252E7A"
WORDMARK_HEX = "#252E7A"
ACCENT_PEACH_HEX = "#F8B897"
HEADER_CREAM_HEX = "#F7EBD3"
OUTER_CANVAS_HEX = "#FDF8EE"
CARD_SURFACE_HEX = "#FFFDF9"
BORDER_TAN_HEX = "#E6D6B8"
PRIMARY_CTA_HEX = "#3B3E79"
CTA_TEXT_HEX = "#FFFFFF"
BODY_TEXT_HEX = "#2D2A32"
BODY_STRONG_HEX = "#1F1D24"
MUTED_TEXT_HEX = "#5E5966"
CALLOUT_BG_HEX = "#FCF8EE"
CALLOUT_TEXT_HEX = "#4A4652"
FOOTER_BG_HEX = "#F7EBD3"

FONT_DISPLAY = (
    "'Plus Jakarta Sans', 'DM Sans', 'Inter', -apple-system, BlinkMacSystemFont, "
    "'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
)
FONT_BODY = (
    "'Plus Jakarta Sans', 'DM Sans', 'Inter', -apple-system, BlinkMacSystemFont, "
    "'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
)


def _render_paw_badge() -> str:
    """Render the official square Pawgangs logo via inline CID image."""
    return (
        f"<img src=\"cid:{PAW_BADGE_CID}\" "
        "width=\"40\" height=\"40\" alt=\"Pawgangs official logo\" "
        "style=\"display:block;width:40px;height:40px;border:0;outline:none;text-decoration:none;border-radius:999px;\" />"
    )


def _render_unified_header() -> str:
    """Render the two-tier Pawgangs email header: solid #3B3E79 top bar + #F7EBD3 logo band."""
    return (
        # Tier 1: Solid #3B3E79 top accent bar (42px), zero text/icons/decorations
        "<tr>"
        f"<td style=\"background-color:{TOP_BAR_HEX};height:42px;line-height:42px;font-size:1px;border-top-left-radius:15px;border-top-right-radius:15px;\">&nbsp;</td>"
        "</tr>"
        # Tier 2: Warm cream #F7EBD3 logo band with #E6D6B8 bottom divider
        "<tr>"
        f"<td style=\"background-color:{HEADER_CREAM_HEX};padding:24px 28px;border-bottom:1px solid {BORDER_TAN_HEX};\">"
        "<table role=\"presentation\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\">"
        "<tr>"
        f"<td valign=\"middle\" align=\"center\" style=\"vertical-align:middle;padding:0;\">{_render_paw_badge()}</td>"
        "<td style=\"width:10px;font-size:1px;line-height:1px;\">&nbsp;</td>"
        f"<td valign=\"middle\" style=\"vertical-align:middle;font-family:{FONT_DISPLAY};font-size:27px;line-height:1;font-weight:800;letter-spacing:-0.02em;color:{WORDMARK_HEX};\">"
        f"pawgangs<span style=\"color:{ACCENT_PEACH_HEX};\">.</span>"
        "</td>"
        "</tr>"
        "</table>"
        "</td>"
        "</tr>"
    )


def _render_email_shell(
    *,
    preheader: str,
    heading: str,
    body_html: str,
    footer_note: str,
) -> str:
    """Wrap email content in the unified Pawgangs responsive table layout."""
    safe_preheader = escape(preheader)
    safe_heading = escape(heading)
    safe_footer = escape(footer_note)
    return (
        "<!DOCTYPE html>"
        "<html lang=\"en\">"
        "<head>"
        "<meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\">"
        "<meta name=\"color-scheme\" content=\"light only\">"
        "<meta name=\"supported-color-schemes\" content=\"light only\">"
        f"<title>{safe_heading}</title>"
        "<style>:root{color-scheme:light only;supported-color-schemes:light only;}</style>"
        "</head>"
        f"<body style=\"margin:0;padding:0;background-color:{OUTER_CANVAS_HEX};font-family:{FONT_BODY};color:{BODY_TEXT_HEX};-webkit-font-smoothing:antialiased;\">"
        f"<div style=\"display:none;max-height:0;overflow:hidden;mso-hide:all;\">{safe_preheader}</div>"
        f"<table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" style=\"background-color:{OUTER_CANVAS_HEX};padding:24px 12px;\">"
        "<tr><td align=\"center\">"
        f"<table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" style=\"max-width:600px;width:100%;background-color:{CARD_SURFACE_HEX};border:1px solid {BORDER_TAN_HEX};border-radius:16px;border-collapse:separate;\">"
        + _render_unified_header()
        + f"<tr><td style=\"padding:28px 28px 32px;font-family:{FONT_BODY};font-size:15px;line-height:1.6;letter-spacing:normal;color:{BODY_TEXT_HEX};word-wrap:break-word;overflow-wrap:break-word;\">"
        f"<h1 style=\"margin:0 0 18px;font-family:{FONT_DISPLAY};font-size:24px;line-height:1.28;letter-spacing:-0.01em;color:{WORDMARK_HEX};font-weight:700;\">{safe_heading}</h1>"
        f"{body_html}"
        "</td></tr>"
        f"<tr><td style=\"background-color:{FOOTER_BG_HEX};border-top:1px solid {BORDER_TAN_HEX};border-bottom-left-radius:15px;border-bottom-right-radius:15px;padding:22px 28px 28px;font-family:{FONT_BODY};font-size:13px;line-height:1.55;letter-spacing:normal;color:{MUTED_TEXT_HEX};word-wrap:break-word;overflow-wrap:break-word;\">"
        f"<p style=\"margin:0 0 8px;\">{safe_footer}</p>"
        f"<p style=\"margin:0;font-size:12px;line-height:1.5;color:{MUTED_TEXT_HEX};\">Sent with care by Pawgangs</p>"
        "</td></tr>"
        "</table>"
        "</td></tr>"
        "</table>"
        "</body>"
        "</html>"
    )


def _render_primary_cta(label: str, url: str) -> str:
    """Render an accessible, high-contrast Pawgangs #3B3E79 CTA button."""
    safe_label = escape(label)
    safe_url = escape(url)
    return (
        "<table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" style=\"margin:24px 0;\">"
        "<tr><td align=\"center\">"
        f"<a href=\"{safe_url}\" style=\"display:inline-block;background-color:{PRIMARY_CTA_HEX};color:{CTA_TEXT_HEX};text-decoration:none;font-family:{FONT_DISPLAY};font-weight:700;font-size:15px;line-height:1.2;letter-spacing:0.01em;padding:14px 30px;border-radius:10px;\">{safe_label}</a>"
        "</td></tr>"
        "</table>"
    )


def _render_otp_box(label: str, otp_code: str, expiry_note: str) -> str:
    """Render a high-readability OTP box on warm cream surface."""
    safe_label = escape(label)
    safe_otp = escape(otp_code)
    safe_expiry = escape(expiry_note)
    return (
        f"<div style=\"margin:22px 0;padding:22px 20px;text-align:center;background-color:{CALLOUT_BG_HEX};border:1px solid {BORDER_TAN_HEX};border-radius:10px;\">"
        f"<p style=\"margin:0 0 10px;font-family:{FONT_BODY};font-size:11px;line-height:1.3;text-transform:uppercase;letter-spacing:0.12em;color:{MUTED_TEXT_HEX};font-weight:700;\">{safe_label}</p>"
        f"<p style=\"margin:0;font-family:{FONT_DISPLAY};font-size:32px;line-height:1.2;font-weight:800;letter-spacing:4px;font-variant-numeric:tabular-nums;color:{WORDMARK_HEX};\">{safe_otp}</p>"
        f"<p style=\"margin:10px 0 0;font-family:{FONT_BODY};font-size:13px;line-height:1.5;letter-spacing:normal;color:{CALLOUT_TEXT_HEX};\">{safe_expiry}</p>"
        "</div>"
    )


def _render_notice_box(title: str, message: str) -> str:
    """Render a warm neutral security/guidance callout box."""
    safe_title = escape(title)
    safe_message = escape(message)
    return (
        f"<div style=\"margin:18px 0 0;padding:16px 20px;background-color:{CALLOUT_BG_HEX};border:1px solid {BORDER_TAN_HEX};border-radius:10px;font-family:{FONT_BODY};font-size:13px;line-height:1.55;color:{CALLOUT_TEXT_HEX};\">"
        f"<p style=\"margin:0 0 4px;font-weight:700;color:{WORDMARK_HEX};\">{safe_title}</p>"
        f"<p style=\"margin:0;\">{safe_message}</p>"
        "</div>"
    )


def build_password_reset_email(
    *,
    reset_url: str,
    expires_minutes: int = 15,
) -> tuple[str, str, str]:
    """Return (subject, plain_text, html) for password reset link email."""
    subject = "Reset your Pawgangs password"
    text = (
        "Hi there,\n\n"
        "We received a request to reset the password for your Pawgangs account.\n\n"
        "No worries! Open the link below to choose a new password and get back into your account:\n"
        f"{reset_url}\n\n"
        f"For your security, this link expires in {expires_minutes} minutes and can only be used once.\n"
        "Please don't share your password-reset link with anyone.\n\n"
        "Didn't request a password reset? No action is needed. You can safely ignore this email, "
        "and your password will remain unchanged.\n\n"
        "Warmly,\n"
        "Pawgangs\n"
    )
    body_html = (
        "<p style=\"margin:0 0 12px;line-height:1.6;\">Hi there,</p>"
        "<p style=\"margin:0 0 12px;line-height:1.6;\">We received a request to reset the password for your Pawgangs account.</p>"
        "<p style=\"margin:0;line-height:1.6;\">No worries! Click the button below to choose a new password and get back into your account.</p>"
        + _render_primary_cta("Reset my password", reset_url)
        + f"<p style=\"margin:0;font-size:14px;color:{MUTED_TEXT_HEX};text-align:center;\">For your security, this link expires in <strong>{expires_minutes} minutes</strong> and can only be used once.</p>"
        + _render_notice_box(
            "Keep your account safe",
            "Please don't share your password-reset link with anyone. Pawgangs will never ask for it.",
        )
    )
    html = _render_email_shell(
        preheader="Reset your Pawgangs password using the secure link inside.",
        heading="Let's reset your password",
        body_html=body_html,
        footer_note="Didn't request a password reset? No action is needed. You can safely ignore this email. Your password will remain unchanged.",
    )
    return subject, text, html


def build_verification_otp_email(
    *,
    otp_code: str,
    challenge_id: str,
    verify_url: str,
    expires_minutes: int = 10,
) -> tuple[str, str, str]:
    """Return (subject, plain_text, html) for account creation email OTP."""
    subject = "Verify your Pawgangs account"
    text = (
        "Welcome to Pawgangs!\n\n"
        "We're excited to have you here! Before you get started, let's verify your email address.\n\n"
        f"Your 6-digit verification code is: {otp_code}\n"
        f"This code expires in {expires_minutes} minutes.\n\n"
        "How to verify:\n"
        f"1. Open the verification page: {verify_url}\n"
        "2. Enter the 6-digit code above to activate your Pawgangs account.\n\n"
        "If you didn't create a Pawgangs account, you can safely ignore this email.\n\n"
        "Warmly,\n"
        "Pawgangs\n"
    )
    body_html = (
        "<p style=\"margin:0 0 12px;line-height:1.6;\">We're excited to have you here!</p>"
        "<p style=\"margin:0;line-height:1.6;\">Before you get started, let's verify your email address. Click the button below and enter the verification code to activate your Pawgangs account.</p>"
        + _render_otp_box(
            "Verification code",
            otp_code,
            f"Expires in {expires_minutes} minutes",
        )
        + _render_primary_cta("Verify your email address", verify_url)
        + _render_notice_box(
            "Keep your code private",
            "Enter this 6-digit code on the Pawgangs verification page. Please don't share it with anyone.",
        )
    )
    html = _render_email_shell(
        preheader="Verify your email address to activate your Pawgangs account.",
        heading="Welcome to Pawgangs!",
        body_html=body_html,
        footer_note="If you didn't create a Pawgangs account, you can safely ignore this email.",
    )
    return subject, text, html


def build_password_reset_otp_email(
    *,
    otp_code: str,
    expires_minutes: int = 15,
) -> tuple[str, str, str]:
    """Return (subject, plain_text, html) for OTP-based password reset."""
    subject = "Your Pawgangs password reset code"
    text = (
        "Hi there,\n\n"
        "We received a request to reset the password for your Pawgangs account.\n\n"
        f"Your 6-digit password reset code is: {otp_code}\n"
        f"For your security, this code expires in {expires_minutes} minutes and can only be used once.\n\n"
        "Please don't share this code with anyone.\n"
        "Didn't request a password reset? No action is needed. You can safely ignore this email. "
        "Your password will remain unchanged.\n\n"
        "Warmly,\n"
        "Pawgangs\n"
    )
    body_html = (
        "<p style=\"margin:0 0 12px;line-height:1.6;\">Hi there,</p>"
        "<p style=\"margin:0;line-height:1.6;\">We received a request to reset the password for your Pawgangs account. Enter the one-time code below to choose a new password.</p>"
        + _render_otp_box(
            "Password reset code",
            otp_code,
            f"Expires in {expires_minutes} minutes (single use)",
        )
        + _render_notice_box(
            "Keep your account safe",
            "Please don't share this code with anyone. Pawgangs will never ask for your reset code.",
        )
    )
    html = _render_email_shell(
        preheader="Use your one-time verification code to reset your Pawgangs password.",
        heading="Let's reset your password",
        body_html=body_html,
        footer_note="Didn't request a password reset? No action is needed. You can safely ignore this email. Your password will remain unchanged.",
    )
    return subject, text, html


def build_scan_alert_email(
    *,
    pet_name: str,
    scan_time: str,
    coarse_location: str | None,
    dashboard_url: str,
) -> tuple[str, str, str]:
    """Return (subject, plain_text, html) for pet-tag scan alert email."""
    safe_pet = escape(pet_name)
    safe_time = escape(scan_time)
    loc = coarse_location or "Location not shared"
    safe_loc = escape(loc)
    subject = f"URGENT: {pet_name}'s tag was scanned!"
    text = (
        f"Pawgangs Tag Scan Alert\n\n"
        f"Someone just scanned {pet_name}'s Pawgangs tag.\n\n"
        f"Scan time: {scan_time}\n"
        f"Approximate area: {loc}\n\n"
        f"View scan details on your dashboard:\n{dashboard_url}\n"
    )
    body_html = (
        f"<p style=\"margin:0 0 12px;\">Someone just checked <strong>{safe_pet}</strong>&apos;s Pawgangs tag.</p>"
        f"<div style=\"margin:18px 0;padding:16px 20px;background-color:{CALLOUT_BG_HEX};border:1px solid {BORDER_TAN_HEX};border-radius:10px;font-size:14px;line-height:1.6;\">"
        f"<p style=\"margin:0 0 6px;\"><strong style=\"color:{WORDMARK_HEX};\">Pet:</strong> {safe_pet}</p>"
        f"<p style=\"margin:0 0 6px;\"><strong style=\"color:{WORDMARK_HEX};\">Time:</strong> {safe_time}</p>"
        f"<p style=\"margin:0;\"><strong style=\"color:{WORDMARK_HEX};\">Approximate area:</strong> {safe_loc}</p>"
        "</div>"
        + _render_primary_cta("View scan details", dashboard_url)
        + _render_notice_box(
            "Location privacy",
            "For finder and owner safety, Pawgangs shows only a generalized area (minimum 5 km radius) unless location sharing was declined.",
        )
    )
    html = _render_email_shell(
        preheader=f"{pet_name}'s Pawgangs tag was scanned.",
        heading=f"{pet_name}'s tag was scanned",
        body_html=body_html,
        footer_note="You received this alert because you own this registered Pawgangs pet profile.",
    )
    return subject, text, html
