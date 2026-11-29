"""Unit tests for phone normalization, WhatsApp/tel link formatting, and phone OTP security."""

import uuid

import pytest

from app.modules.auth.phone import (
    compute_phone_otp_hash,
    generate_phone_otp,
    generate_tel_url,
    generate_whatsapp_url,
    normalize_e164,
    verify_phone_otp_hash,
)
from app.modules.sms.provider import (
    InMemorySMSProvider,
    LoggingSMSProvider,
    mask_phone_number,
    set_sms_provider,
)


class TestPhoneNormalization:
    def test_normalize_valid_e164_standard(self) -> None:
        assert normalize_e164("+919876543210") == "+919876543210"
        assert normalize_e164("+15551234567") == "+15551234567"
        assert normalize_e164("+442079460958") == "+442079460958"

    def test_normalize_strips_punctuation_and_whitespace(self) -> None:
        assert normalize_e164("+1 (555) 019-2834") == "+15550192834"
        assert normalize_e164(" +91 98765-43210 ") == "+919876543210"
        assert normalize_e164("+44.20.7946.0958") == "+442079460958"

    def test_normalize_international_prefix_00(self) -> None:
        assert normalize_e164("0015551234567") == "+15551234567"
        assert normalize_e164("00919876543210") == "+919876543210"

    def test_normalize_missing_plus_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="international country code"):
            normalize_e164("9876543210")

    def test_normalize_too_short_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="Invalid E.164"):
            normalize_e164("+12345")

    def test_normalize_too_long_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="Invalid E.164"):
            normalize_e164("+123456789012345678")

    def test_normalize_invalid_characters_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="Invalid E.164"):
            normalize_e164("+1555ABC4567")


class TestRecoveryUrls:
    def test_generate_tel_url(self) -> None:
        assert generate_tel_url("+919876543210") == "tel:+919876543210"
        assert generate_tel_url("+15551234567") == "tel:+15551234567"

    def test_generate_whatsapp_url_format(self) -> None:
        # wa.me format requires no '+' prefix or punctuation
        url = generate_whatsapp_url("+919876543210", pet_name="Bella")
        assert url.startswith("https://wa.me/919876543210?text=")
        assert "Bella" in url
        assert "+" not in url.split("?")[0]  # path should be digits only

    def test_generate_whatsapp_url_without_pet_name(self) -> None:
        url = generate_whatsapp_url("+15551234567")
        assert url == "https://wa.me/15551234567?text=Hi%2C%20I%20found%20your%20pet%20via%20Furever%20tag%21"


class TestPhoneOtpSecurity:
    def test_generate_phone_otp_format(self) -> None:
        for _ in range(20):
            otp = generate_phone_otp()
            assert len(otp) == 6
            assert otp.isdigit()

    def test_compute_and_verify_phone_otp_hash_match(self) -> None:
        cid = uuid.uuid4()
        uid = uuid.uuid4()
        phone = "+919876543210"
        otp = "739201"

        expected_hash = compute_phone_otp_hash(cid, uid, phone, otp)
        assert isinstance(expected_hash, str)
        assert len(expected_hash) == 64

        assert verify_phone_otp_hash(cid, uid, phone, otp, expected_hash) is True
        assert verify_phone_otp_hash(cid, uid, phone, "000000", expected_hash) is False
        assert verify_phone_otp_hash(cid, uid, "+15551234567", otp, expected_hash) is False

    def test_hash_uniqueness_across_challenges_and_users(self) -> None:
        uid1 = uuid.uuid4()
        uid2 = uuid.uuid4()
        cid1 = uuid.uuid4()
        cid2 = uuid.uuid4()
        phone = "+919876543210"
        otp = "123456"

        hash1 = compute_phone_otp_hash(cid1, uid1, phone, otp)
        hash2 = compute_phone_otp_hash(cid2, uid1, phone, otp)
        hash3 = compute_phone_otp_hash(cid1, uid2, phone, otp)

        assert hash1 != hash2
        assert hash1 != hash3


class TestSMSProvider:
    def test_mask_phone_number(self) -> None:
        assert mask_phone_number("+919876543210") == "+91*****3210"
        assert mask_phone_number("+15551234567") == "+15*****4567"
        assert mask_phone_number("123") == "***"

    @pytest.mark.asyncio
    async def test_in_memory_sms_provider(self) -> None:
        provider = InMemorySMSProvider()
        set_sms_provider(provider)

        success = await provider.send_verification_otp(
            to_phone="+919876543210",
            challenge_id="test-challenge-1",
            otp_code="654321",
        )
        assert success is True
        assert len(provider.sent_messages) == 1
        assert provider.sent_messages[0]["to_phone"] == "+919876543210"
        assert provider.sent_messages[0]["otp_code"] == "654321"

        # Restore logging provider
        set_sms_provider(LoggingSMSProvider())
