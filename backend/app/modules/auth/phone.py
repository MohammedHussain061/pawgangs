"""Phone number validation, normalization, URL formatting, and OTP security utilities."""

import hashlib
import hmac
import re
import secrets
import urllib.parse
import uuid

from app.core.config import settings

# Strict E.164 pattern: '+' followed by 1-3 digit country code and subscriber number (total 8 to 15 digits)
E164_REGEX = re.compile(r"^\+[1-9]\d{7,14}$")


def normalize_e164(phone: str) -> str:
    """Normalize and validate a phone number according to the ITU-T E.164 standard.

    Rules:
    - Strips whitespace, hyphens, parentheses, and dots.
    - Replaces international dialing prefix '00' with '+'.
    - Must start with '+' and contain between 8 and 15 digits.
    - Raises ValueError on invalid format.
    """
    cleaned = re.sub(r"[\s\-\(\)\.]", "", phone.strip())
    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]

    if not cleaned.startswith("+"):
        raise ValueError(
            "Phone number must include an international country code starting with '+' (e.g. +919876543210 or +15551234567)"
        )

    if not E164_REGEX.match(cleaned):
        raise ValueError(
            "Invalid E.164 phone number format. Expected '+' followed by 8 to 15 digits."
        )

    return cleaned


def generate_whatsapp_url(normalized_phone: str, pet_name: str | None = None) -> str:
    """Generate a safe, correctly formatted WhatsApp click-to-chat URL.

    WhatsApp wa.me links require country code + subscriber digits with NO '+' or punctuation.
    """
    digits = normalized_phone.lstrip("+")
    msg = f"Hi, I found your pet {pet_name} via Furever tag!" if pet_name else "Hi, I found your pet via Furever tag!"
    encoded_msg = urllib.parse.quote(msg)
    return f"https://wa.me/{digits}?text={encoded_msg}"


def generate_tel_url(normalized_phone: str) -> str:
    """Generate an RFC 3966 telephone URI for click-to-call buttons."""
    return f"tel:{normalized_phone}"


def generate_phone_otp() -> str:
    """Generate a genuine 6-digit numeric OTP code using a CSPRNG."""
    return f"{secrets.randbelow(1_000_000):06d}"


def compute_phone_otp_hash(
    challenge_id: uuid.UUID | str,
    user_id: uuid.UUID | str,
    phone_number: str,
    otp_code: str,
) -> str:
    """Compute HMAC-SHA256 digest binding challenge ID, user ID, phone number, and OTP.

    Guarantees:
    - Secret key derived from settings.OTP_HMAC_KEY.
    - Cannot be precomputed or reused across challenges or users.
    - Plaintext OTP is never persisted.
    """
    key = settings.OTP_HMAC_KEY.encode()
    message = f"phone:{challenge_id}:{user_id}:{phone_number}:{otp_code}".encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def verify_phone_otp_hash(
    challenge_id: uuid.UUID | str,
    user_id: uuid.UUID | str,
    phone_number: str,
    otp_code: str,
    expected_hash: str,
) -> bool:
    """Perform constant-time comparison of OTP digest."""
    computed = compute_phone_otp_hash(challenge_id, user_id, phone_number, otp_code)
    return hmac.compare_digest(computed, expected_hash)
