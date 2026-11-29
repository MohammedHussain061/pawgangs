from app.modules.tags.security import (
    compute_tag_lookup_hmac,
    generate_tag_serial,
    hash_activation_pin,
    normalize_serial,
    validate_serial_format,
    verify_activation_pin,
)


def test_generate_tag_serial_format() -> None:
    serial = generate_tag_serial()
    assert len(serial) == 9
    assert validate_serial_format(serial) is True
    # Test with prefix
    assert validate_serial_format(f"FUR-{serial}") is True


def test_validate_serial_format() -> None:
    # Valid generated demo serials
    assert validate_serial_format("FUR-8K2M4P9XX") is True
    assert validate_serial_format("8K2M4P9XX") is True
    assert validate_serial_format("FUR-3N7Q9W2YF") is True
    assert validate_serial_format("3N7Q9W2YF") is True

    # Case insensitive normalization
    assert validate_serial_format("fur-8k2m4p9xx") is True

    # Invalid characters ('0', '1', 'I', 'L', 'O', 'U' are not in BASE30)
    assert validate_serial_format("FUR-1K2M4P9XX") is False
    assert validate_serial_format("FUR-0K2M4P9XX") is False

    # Checksum mismatch
    assert validate_serial_format("FUR-8K2M4P9XY") is False

    # Invalid lengths
    assert validate_serial_format("SHORT") is False
    assert validate_serial_format("FUR-TOOLONG123") is False


def test_normalize_serial() -> None:
    assert normalize_serial("  fur-8k2m4p9xx  ") == "8K2M4P9XX"
    assert normalize_serial("FUR8K2M4P9XX") == "8K2M4P9XX"
    assert normalize_serial("8K2M4P9XX") == "8K2M4P9XX"


def test_compute_tag_lookup_hmac() -> None:
    serial = "FUR-8K2M4P9XX"
    hmac_1 = compute_tag_lookup_hmac(serial)
    hmac_2 = compute_tag_lookup_hmac("8k2m4p9xx")

    assert isinstance(hmac_1, str)
    assert len(hmac_1) == 64  # SHA-256 hex digest
    assert hmac_1 == hmac_2  # Normalized serials produce identical HMAC


def test_pin_hashing_and_verification() -> None:
    pin = "1234"
    wrong_pin = "9999"

    hashed = hash_activation_pin(pin)
    assert isinstance(hashed, str)
    assert hashed != pin
    assert len(hashed) == 64

    assert verify_activation_pin(pin, hashed) is True
    assert verify_activation_pin(wrong_pin, hashed) is False
