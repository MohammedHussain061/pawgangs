"""Tag serial generation, check character validation, and HMAC lookup security."""

import hashlib
import hmac
import secrets

from app.core.config import settings

# 30-character no-look-alike alphabet (excludes 0, 1, I, L, O, U)
BASE30_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"
ALPHABET_INDEX = {char: idx for idx, char in enumerate(BASE30_ALPHABET)}


def calculate_check_char(core_serial: str) -> str:
    """Compute check character for an 8-character core serial using modulo-30 checksum."""
    total = sum(ALPHABET_INDEX[c] * (i + 1) for i, c in enumerate(core_serial))
    return BASE30_ALPHABET[total % len(BASE30_ALPHABET)]


def generate_tag_serial() -> str:
    """Generate a 9-character tag serial: 8 CSPRNG chars + 1 check character.

    Format example: "8K2M4P9X7" (often formatted with prefix "FUR-8K2M4P9X7").
    """
    core = "".join(secrets.choice(BASE30_ALPHABET) for _ in range(8))
    check = calculate_check_char(core)
    return f"{core}{check}"


def normalize_serial(serial: str) -> str:
    """Normalize input serial: uppercase, strip whitespace and optional 'FUR-' prefix."""
    s = serial.strip().upper()
    if s.startswith("FUR-"):
        s = s[4:]
    elif s.startswith("FUR"):
        s = s[3:]
    return s


def validate_serial_format(serial: str) -> bool:
    """Validate serial length, character set, and check character."""
    s = normalize_serial(serial)
    if len(s) != 9:
        return False
    if not all(c in ALPHABET_INDEX for c in s):
        return False
    core, check = s[:8], s[8]
    return calculate_check_char(core) == check


def compute_tag_lookup_hmac(serial: str) -> str:
    """Compute HMAC-SHA256 of normalized serial for indexed database lookup.

    Prevents storing or searching plaintext tag serials in raw query logs.
    """
    norm = normalize_serial(serial)
    key = settings.RATE_LIMIT_HMAC_KEY.encode("utf-8")
    return hmac.new(key, f"tag:{norm}".encode(), hashlib.sha256).hexdigest()


def hash_activation_pin(pin: str) -> str:
    """Hash the numeric activation PIN using HMAC-SHA256 with key."""
    norm_pin = pin.strip()
    key = settings.OTP_HMAC_KEY.encode("utf-8")
    return hmac.new(key, norm_pin.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_activation_pin(pin: str, pin_hash: str) -> bool:
    """Verify an activation PIN in constant time."""
    computed = hash_activation_pin(pin)
    return hmac.compare_digest(computed, pin_hash)
