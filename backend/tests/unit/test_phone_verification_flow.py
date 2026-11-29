"""Unit tests for owner phone verification lifecycle, tag activation gate, and finder contacts."""

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.modules.auth.models import PhoneVerificationChallenge, User
from app.modules.auth.phone import (
    compute_phone_otp_hash,
)
from app.modules.auth.phone_service import (
    request_phone_challenge,
    resend_phone_challenge,
    verify_phone_challenge,
)
from app.modules.finder.services import resolve_finder_profile
from app.modules.pets.models import Pet
from app.modules.sms.provider import (
    InMemoryWhatsAppProvider,
    LoggingWhatsAppProvider,
    set_whatsapp_provider,
)
from app.modules.tags.models import Tag, TagAssignment
from app.modules.tags.security import hash_activation_pin
from app.modules.tags.services import claim_tag


@pytest.fixture
def in_memory_sms():
    provider = InMemoryWhatsAppProvider()
    set_whatsapp_provider(provider)
    yield provider
    set_whatsapp_provider(LoggingWhatsAppProvider())


class TestPhoneVerificationService:
    @pytest.mark.asyncio
    async def test_request_phone_challenge_success(self, in_memory_sms: InMemoryWhatsAppProvider) -> None:
        user_id = uuid.uuid4()
        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        mock_db.execute.return_value = mock_result

        response = await request_phone_challenge(
            mock_db,
            user_id=user_id,
            phone_input="+919876543210",
            is_whatsapp_enabled=True,
        )

        assert response.challenge_id is not None
        assert response.masked_phone == "+91*****3210"
        assert response.cooldown_seconds == 60
        assert mock_db.add.called
        assert mock_db.commit.called

        # Verify SMS dispatch
        assert len(in_memory_sms.sent_messages) == 1
        assert in_memory_sms.sent_messages[0]["to_phone"] == "+919876543210"
        assert len(in_memory_sms.sent_messages[0]["otp_code"]) == 6

    @pytest.mark.asyncio
    async def test_request_phone_challenge_invalid_number_raises_422(self) -> None:
        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        with pytest.raises(HTTPException) as exc_info:
            await request_phone_challenge(
                mock_db,
                user_id=uuid.uuid4(),
                phone_input="not-a-phone",
                is_whatsapp_enabled=True,
            )
        assert exc_info.value.status_code == 422

    @pytest.mark.asyncio
    async def test_request_phone_challenge_resend_cooldown_raises_429(self) -> None:
        user_id = uuid.uuid4()
        now = datetime.now(UTC)
        recent_challenge = PhoneVerificationChallenge(
            id=uuid.uuid4(),
            user_id=user_id,
            phone_number="+919876543210",
            consumer_state="active",
            last_sent_at=now - timedelta(seconds=20),  # Sent 20s ago (< 60s cooldown)
            expires_at=now + timedelta(minutes=10),
            otp_hash="mock",
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [recent_challenge]
        mock_db.execute.return_value = mock_result

        with pytest.raises(HTTPException) as exc_info:
            await request_phone_challenge(
                mock_db,
                user_id=user_id,
                phone_input="+919876543210",
                is_whatsapp_enabled=True,
            )
        assert exc_info.value.status_code == 429
        assert "Please wait" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_verify_phone_challenge_success(self) -> None:
        user_id = uuid.uuid4()
        challenge_id = uuid.uuid4()
        phone = "+919876543210"
        otp = "654321"
        now = datetime.now(UTC)

        challenge = PhoneVerificationChallenge(
            id=challenge_id,
            user_id=user_id,
            phone_number=phone,
            is_whatsapp_enabled=True,
            consumer_state="active",
            attempts=0,
            max_attempts=5,
            expires_at=now + timedelta(minutes=10),
            otp_hash=compute_phone_otp_hash(challenge_id, user_id, phone, otp),
            created_at=now,
            last_sent_at=now,
        )

        user = User(
            id=user_id,
            email="owner@example.com",
            hashed_password="hash",
            status="active",
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        # First execute returns challenge, second execute returns user
        mock_res_challenge = MagicMock()
        mock_res_challenge.scalar_one_or_none.return_value = challenge
        mock_res_user = MagicMock()
        mock_res_user.scalar_one.return_value = user
        mock_db.execute.side_effect = [mock_res_challenge, mock_res_user]

        result = await verify_phone_challenge(
            mock_db,
            user_id=user_id,
            challenge_id=challenge_id,
            otp_code=otp,
        )

        assert result.verified is True
        assert result.phone_number == phone
        assert challenge.consumer_state == "consumed"
        assert challenge.consumed_at is not None
        assert user.phone_number == phone
        assert user.phone_verified_at is not None
        assert user.is_whatsapp_enabled is True
        assert mock_db.commit.called

    @pytest.mark.asyncio
    async def test_verify_phone_challenge_incorrect_otp(self) -> None:
        user_id = uuid.uuid4()
        challenge_id = uuid.uuid4()
        phone = "+919876543210"
        correct_otp = "654321"
        now = datetime.now(UTC)

        challenge = PhoneVerificationChallenge(
            id=challenge_id,
            user_id=user_id,
            phone_number=phone,
            is_whatsapp_enabled=True,
            consumer_state="active",
            attempts=1,
            max_attempts=5,
            expires_at=now + timedelta(minutes=10),
            otp_hash=compute_phone_otp_hash(challenge_id, user_id, phone, correct_otp),
            created_at=now,
            last_sent_at=now,
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        mock_res = MagicMock()
        mock_res.scalar_one_or_none.return_value = challenge
        mock_db.execute.return_value = mock_res

        with pytest.raises(HTTPException) as exc_info:
            await verify_phone_challenge(
                mock_db,
                user_id=user_id,
                challenge_id=challenge_id,
                otp_code="000000",
            )

        assert exc_info.value.status_code == 400
        assert challenge.attempts == 2
        assert "3 attempt(s) remaining" in exc_info.value.detail
        assert mock_db.commit.called

    @pytest.mark.asyncio
    async def test_verify_phone_challenge_max_attempts_lockout(self) -> None:
        user_id = uuid.uuid4()
        challenge_id = uuid.uuid4()
        phone = "+919876543210"
        now = datetime.now(UTC)

        challenge = PhoneVerificationChallenge(
            id=challenge_id,
            user_id=user_id,
            phone_number=phone,
            is_whatsapp_enabled=True,
            consumer_state="active",
            attempts=4,  # 5th failed attempt will lock out
            max_attempts=5,
            expires_at=now + timedelta(minutes=10),
            otp_hash=compute_phone_otp_hash(challenge_id, user_id, phone, "111111"),
            created_at=now,
            last_sent_at=now,
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        mock_res = MagicMock()
        mock_res.scalar_one_or_none.return_value = challenge
        mock_db.execute.return_value = mock_res

        with pytest.raises(HTTPException) as exc_info:
            await verify_phone_challenge(
                mock_db,
                user_id=user_id,
                challenge_id=challenge_id,
                otp_code="999999",
            )

        assert exc_info.value.status_code == 403
        assert challenge.consumer_state == "revoked"
        assert "Maximum verification attempts exceeded" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_resend_phone_challenge_subject_to_cooldown(self, in_memory_sms: InMemoryWhatsAppProvider) -> None:
        user_id = uuid.uuid4()
        challenge_id = uuid.uuid4()
        now = datetime.now(UTC)

        # 1. Recent challenge within cooldown (< 60s)
        recent_challenge = PhoneVerificationChallenge(
            id=challenge_id,
            user_id=user_id,
            phone_number="+919876543210",
            consumer_state="active",
            last_sent_at=now - timedelta(seconds=15),
            expires_at=now + timedelta(minutes=10),
            otp_hash="mock",
        )
        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        mock_res = MagicMock()
        mock_res.scalar_one_or_none.return_value = recent_challenge
        mock_db.execute.return_value = mock_res

        with pytest.raises(HTTPException) as exc_info:
            await resend_phone_challenge(mock_db, user_id=user_id, challenge_id=challenge_id)
        assert exc_info.value.status_code == 429

        # 2. Eligible challenge (> 60s cooldown passed)
        eligible_challenge = PhoneVerificationChallenge(
            id=challenge_id,
            user_id=user_id,
            phone_number="+919876543210",
            is_whatsapp_enabled=True,
            consumer_state="active",
            last_sent_at=now - timedelta(seconds=70),
            expires_at=now + timedelta(minutes=8),
            otp_hash="mock",
        )
        mock_res.scalar_one_or_none.return_value = eligible_challenge
        mock_res.scalars.return_value.all.return_value = []

        resend_resp = await resend_phone_challenge(mock_db, user_id=user_id, challenge_id=challenge_id)
        assert resend_resp.challenge_id is not None
        assert eligible_challenge.consumer_state == "revoked"
        assert len(in_memory_sms.sent_messages) == 1



class TestTagActivationEnforcement:
    @pytest.mark.asyncio
    async def test_claim_tag_fails_when_owner_has_no_verified_phone(self) -> None:
        owner_id = uuid.uuid4()
        # Owner with unverified phone
        owner = User(
            id=owner_id,
            email="owner@example.com",
            hashed_password="hash",
            status="active",
            phone_number=None,
            phone_verified_at=None,
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        mock_res = MagicMock()
        mock_res.scalar_one_or_none.return_value = owner
        mock_db.execute.return_value = mock_res

        with pytest.raises(HTTPException) as exc_info:
            await claim_tag(
                mock_db,
                owner_id=owner_id,
                serial="FUR-8K2M4P9XX",
                pin="123456",
                public_disclosure_acknowledged=True,
            )

        assert exc_info.value.status_code == 400
        assert "must verify a primary phone number before activating a tag" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_claim_tag_fails_when_disclosure_not_acknowledged(self) -> None:
        owner_id = uuid.uuid4()
        # Owner with verified phone, but public disclosure NOT acknowledged
        owner = User(
            id=owner_id,
            email="owner@example.com",
            hashed_password="hash",
            status="active",
            phone_number="+919876543210",
            phone_verified_at=datetime.now(UTC),
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        mock_res = MagicMock()
        mock_res.scalar_one_or_none.return_value = owner
        mock_db.execute.return_value = mock_res

        with pytest.raises(HTTPException) as exc_info:
            await claim_tag(
                mock_db,
                owner_id=owner_id,
                serial="FUR-8K2M4P9XX",
                pin="123456",
                public_disclosure_acknowledged=False,
            )

        assert exc_info.value.status_code == 400
        assert "must acknowledge that your verified primary phone and WhatsApp contact will be publicly visible" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_claim_tag_succeeds_with_verified_phone_and_disclosure(self) -> None:
        owner_id = uuid.uuid4()
        now = datetime.now(UTC)
        owner = User(
            id=owner_id,
            email="owner@example.com",
            hashed_password="hash",
            status="active",
            phone_number="+919876543210",
            phone_verified_at=now,
        )

        tag = Tag(
            id=uuid.uuid4(),
            display_serial="FUR-8K2M4P9XX",
            serial_lookup_hmac="mock-hmac",
            activation_pin_hash=hash_activation_pin("123456"),
            state="in_stock",
            failed_pin_attempts=0,
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        mock_res_owner = MagicMock()
        mock_res_owner.scalar_one_or_none.return_value = owner
        mock_res_tag = MagicMock()
        mock_res_tag.scalar_one_or_none.return_value = tag
        mock_res_claims = MagicMock()
        mock_res_claims.scalars.return_value.all.return_value = []
        mock_db.execute.side_effect = [mock_res_owner, mock_res_tag, mock_res_claims]

        claimed_tag = await claim_tag(
            mock_db,
            owner_id=owner_id,
            serial="FUR-8K2M4P9XX",
            pin="123456",
            public_disclosure_acknowledged=True,
        )

        assert claimed_tag.state == "claimed"
        assert claimed_tag.pin_consumed_at is not None
        assert owner.public_disclosure_acknowledged_at is not None
        assert mock_db.commit.called


class TestPublicFinderContacts:
    @pytest.mark.asyncio
    async def test_resolve_finder_profile_exposes_verified_phone_and_whatsapp(self) -> None:
        owner_id = uuid.uuid4()
        pet_id = uuid.uuid4()
        tag_id = uuid.uuid4()
        now = datetime.now(UTC)

        tag = Tag(
            id=tag_id,
            display_serial="FUR-8K2M4P9XX",
            serial_lookup_hmac="mock",
            state="claimed",
        )
        assignment = TagAssignment(
            id=uuid.uuid4(),
            tag_id=tag_id,
            pet_id=pet_id,
            assigned_at=now,
            assigned_by_user_id=owner_id,
        )
        pet = Pet(
            id=pet_id,
            owner_id=owner_id,
            name="Bella",
            species="Dog",
            breed="Golden Retriever",
            status="lost",
            lost_message="Please help me find Bella!",
        )
        owner = User(
            id=owner_id,
            email="private.owner@example.com",
            hashed_password="hash",
            status="active",
            phone_number="+919876543210",
            phone_verified_at=now,
            public_disclosure_acknowledged_at=now,
            is_whatsapp_enabled=True,
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        # 1. tag, 2. assign, 3. pet, 4. vis, 5. lock owner, 6. recheck pet, 7. recheck tag, 8. recheck assign, 9. throttle
        r1, r2, r3, r4, r5, r6 = MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock()
        r1.scalar_one_or_none.return_value = tag
        r2.scalar_one_or_none.return_value = assignment
        r3.scalar_one_or_none.return_value = pet
        r4.scalars.return_value.all.return_value = []
        r5.scalar_one_or_none.return_value = owner
        r6.scalar_one_or_none.return_value = None
        mock_db.execute.side_effect = [r1, r2, r3, r4, r5, r3, r1, r2, r6]

        profile = await resolve_finder_profile(mock_db, serial="FUR-8K2M4P9XX")

        assert profile.valid is True
        assert profile.pet_name == "Bella"
        assert profile.status == "lost"
        assert profile.lost_message == "Please help me find Bella!"
        assert profile.primary_phone == "+919876543210"
        assert profile.tel_url == "tel:+919876543210"
        assert profile.whatsapp_url == "https://wa.me/919876543210?text=Hi%2C%20I%20found%20your%20pet%20Bella%20via%20Furever%20tag%21"

    @pytest.mark.asyncio
    async def test_resolve_finder_profile_unverified_owner_hides_contacts(self) -> None:
        owner_id = uuid.uuid4()
        pet_id = uuid.uuid4()
        tag_id = uuid.uuid4()
        now = datetime.now(UTC)

        tag = Tag(id=tag_id, display_serial="FUR-8K2M4P9XX", serial_lookup_hmac="mock", state="claimed")
        assignment = TagAssignment(id=uuid.uuid4(), tag_id=tag_id, pet_id=pet_id, assigned_at=now, assigned_by_user_id=owner_id)
        pet = Pet(id=pet_id, owner_id=owner_id, name="Milo", species="Cat", status="normal")
        owner = User(id=owner_id, email="owner@example.com", hashed_password="hash", status="active", phone_number="+919876543210", phone_verified_at=None)

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        r1, r2, r3, r4, r5, r6 = MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock()
        r1.scalar_one_or_none.return_value = tag
        r2.scalar_one_or_none.return_value = assignment
        r3.scalar_one_or_none.return_value = pet
        r4.scalars.return_value.all.return_value = []
        r5.scalar_one_or_none.return_value = owner
        r6.scalar_one_or_none.return_value = None
        mock_db.execute.side_effect = [r1, r2, r3, r4, r5, r3, r1, r2, r6]

        profile = await resolve_finder_profile(mock_db, serial="FUR-8K2M4P9XX")

        assert profile.valid is True
        assert profile.pet_name == "Milo"
        # Unverified owner: primary phone and whatsapp must NEVER be exposed
        assert profile.primary_phone is None
        assert profile.tel_url is None
        assert profile.whatsapp_url is None
