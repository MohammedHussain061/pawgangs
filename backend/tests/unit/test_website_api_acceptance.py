"""Website API acceptance tests demonstrating complete end-to-end owner and finder journeys.

Flows tested:
1. Owner registration/login -> Phone verification -> Create pet -> Claim tag (with mandatory disclosure) -> Assign tag -> Mark pet lost.
2. Finder -> Enter printed serial -> Resolve correct pet -> See verified phone & WhatsApp link -> Record scan with coarse location.
3. Owner -> Inspect pet summary & scan history -> See latest scan timestamp & approximate location.
4. Finder -> Scan with location denied -> Owner sees latest timestamp & 'Location not shared' (never older location).
5. Contact update -> Verification invalidated -> Disclosure invalidated -> Contacts hidden from finder until renewed.
"""

import uuid
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.modules.auth.models import PhoneVerificationChallenge, User
from app.modules.auth.phone import compute_phone_otp_hash
from app.modules.auth.phone_service import (
    acknowledge_public_disclosure,
    request_phone_challenge,
    verify_phone_challenge,
)
from app.modules.finder.models import ScanEvent
from app.modules.finder.schemas import FinderScanRecordRequest
from app.modules.finder.services import (
    list_owner_scans,
    record_finder_scan,
    resolve_finder_profile,
)
from app.modules.pets.models import Pet, PetFieldVisibility
from app.modules.pets.services import (
    create_pet,
    get_pet_last_scan,
    update_lost_mode,
)
from app.modules.sms.provider import (
    InMemoryWhatsAppProvider,
    LoggingWhatsAppProvider,
    set_whatsapp_provider,
)
from app.modules.tags.models import Tag, TagAssignment
from app.modules.tags.security import hash_activation_pin
from app.modules.tags.services import (
    assign_tag_to_pet,
    claim_tag,
)


@pytest.fixture
def test_sms():
    provider = InMemoryWhatsAppProvider()
    set_whatsapp_provider(provider)
    yield provider
    set_whatsapp_provider(LoggingWhatsAppProvider())


class TestWebsiteAPIAcceptance:
    @pytest.mark.asyncio
    async def test_complete_owner_and_finder_journey(self, test_sms: InMemoryWhatsAppProvider) -> None:
        owner_id = uuid.uuid4()
        now = datetime.now()

        # Step 1: Owner account created
        owner = User(
            id=owner_id,
            email="owner@furever.test",
            hashed_password="hash",
            status="active",
            phone_number=None,
            phone_verified_at=None,
            public_disclosure_acknowledged_at=None,
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        r_owner = MagicMock()
        r_owner.scalar_one.return_value = owner
        r_owner.scalar_one_or_none.return_value = owner
        r_owner.scalars.return_value.all.return_value = []
        mock_db.execute.return_value = r_owner

        # Step 2: Owner requests phone verification challenge
        challenge_resp = await request_phone_challenge(
            mock_db,
            user_id=owner_id,
            phone_input="+919876543210",
            is_whatsapp_enabled=True,
        )
        assert challenge_resp.challenge_id is not None
        assert len(test_sms.sent_messages) == 1
        otp_sent = test_sms.sent_messages[0]["otp_code"]

        # Step 3: Owner verifies phone OTP
        challenge = PhoneVerificationChallenge(
            id=challenge_resp.challenge_id,
            user_id=owner_id,
            phone_number="+919876543210",
            is_whatsapp_enabled=True,
            consumer_state="active",
            attempts=0,
            max_attempts=5,
            expires_at=now + timedelta(minutes=10),
            otp_hash=compute_phone_otp_hash(
                challenge_resp.challenge_id, owner_id, "+919876543210", otp_sent
            ),
            created_at=now,
            last_sent_at=now,
        )
        r_ch = MagicMock()
        r_ch.scalar_one_or_none.return_value = challenge
        mock_db.execute.side_effect = [r_ch, r_owner]

        verify_resp = await verify_phone_challenge(
            mock_db,
            user_id=owner_id,
            challenge_id=challenge_resp.challenge_id,
            otp_code=otp_sent,
        )
        assert verify_resp.verified is True
        assert owner.phone_verified_at is not None
        assert owner.phone_number == "+919876543210"

        # Step 4: Owner creates Pet
        from app.modules.pets.schemas import PetCreateRequest

        pet_data = PetCreateRequest(
            name="Bella",
            species="Dog",
            breed="Golden Retriever",
        )
        mock_db.execute.side_effect = None
        mock_db.execute.return_value = r_owner

        pet = await create_pet(mock_db, owner_id=owner_id, data=pet_data)
        assert pet.name == "Bella"
        assert pet.status == "normal"

        # Step 5: Owner claims physical tag with mandatory disclosure acknowledgement
        tag_id = uuid.uuid4()
        serial = "FUR-8K2M4P9XX"
        tag = Tag(
            id=tag_id,
            display_serial=serial,
            serial_lookup_hmac="mock-hmac",
            activation_pin_hash=hash_activation_pin("123456"),
            state="in_stock",
            failed_pin_attempts=0,
        )

        r_tag = MagicMock()
        r_tag.scalar_one_or_none.return_value = tag
        r_claims_empty = MagicMock()
        r_claims_empty.scalars.return_value.all.return_value = []
        mock_db.execute.side_effect = [r_owner, r_tag, r_claims_empty]

        claimed_tag = await claim_tag(
            mock_db,
            owner_id=owner_id,
            serial=serial,
            pin="123456",
            public_disclosure_acknowledged=True,
        )
        assert claimed_tag.state == "claimed"
        assert owner.public_disclosure_acknowledged_at is not None

        # Step 6: Owner assigns tag to Pet
        r_pet_check = MagicMock()
        r_pet_check.scalar_one_or_none.return_value = pet
        r_tag_check = MagicMock()
        r_tag_check.scalar_one_or_none.return_value = claimed_tag
        r_claim_check = MagicMock()
        r_claim_check.scalar_one_or_none.return_value = MagicMock()
        r_prev_assign = MagicMock()
        r_prev_assign.scalars.return_value.all.return_value = []
        mock_db.execute.side_effect = [
            r_owner,
            r_pet_check,
            r_tag_check,
            r_claim_check,
            r_prev_assign,
        ]

        assignment = await assign_tag_to_pet(
            mock_db,
            owner_id=owner_id,
            tag_id=tag_id,
            pet_id=pet.id,
        )
        assert assignment.pet_id == pet.id

        # Step 7: Owner marks Pet as Lost
        r_pet_update = MagicMock()
        r_pet_update.scalar_one_or_none.return_value = pet
        mock_db.execute.side_effect = [r_owner, r_pet_update]

        updated_pet = await update_lost_mode(
            mock_db,
            pet_id=pet.id,
            owner_id=owner_id,
            pet_status="lost",
            lost_message="Lost near Central Park. Reward offered!",
        )
        assert updated_pet.status == "lost"
        assert updated_pet.lost_message == "Lost near Central Park. Reward offered!"

        # Step 8: Finder scans tag -> Resolves public recovery profile
        r_find_tag = MagicMock()
        r_find_tag.scalar_one_or_none.return_value = claimed_tag
        r_find_assign = MagicMock()
        r_find_assign.scalar_one_or_none.return_value = assignment
        r_find_pet = MagicMock()
        r_find_pet.scalar_one_or_none.return_value = updated_pet
        r_find_vis = MagicMock()
        r_find_vis.scalars.return_value.all.return_value = [
            PetFieldVisibility(pet_id=pet.id, field_key="breed", is_public=True)
        ]
        r_find_owner = MagicMock()
        r_find_owner.scalar_one_or_none.return_value = owner

        r_throttle = MagicMock()
        r_throttle.scalar_one_or_none.return_value = None

        mock_db.execute.side_effect = [
            r_find_tag,
            r_find_assign,
            r_find_pet,
            r_find_vis,
            r_find_owner,
            r_find_pet,
            r_find_tag,
            r_find_assign,
            r_throttle,
        ]

        finder_profile = await resolve_finder_profile(mock_db, serial=serial)
        assert finder_profile.valid is True
        assert finder_profile.pet_name == "Bella"
        assert finder_profile.status == "lost"
        assert finder_profile.primary_phone == "+919876543210"
        assert finder_profile.tel_url == "tel:+919876543210"
        assert finder_profile.whatsapp_url == "https://wa.me/919876543210?text=Hi%2C%20I%20found%20your%20pet%20Bella%20via%20Furever%20tag%21"

        # Step 9: Finder shares approximate location (coarse >= 5 km)
        scan_req = FinderScanRecordRequest(
            scan_id=finder_profile.scan_id,
            location_consent="granted",
            approximate_area="Seattle, WA - Capitol Hill area (approx. 5 km)",
            idempotency_key="scan-12345",
        )
        r_owner_status = MagicMock()
        r_owner_status.scalar_one_or_none.return_value = "active"
        r_idem = MagicMock()
        r_idem.scalar_one_or_none.return_value = None
        r_recent_scan = MagicMock()
        r_recent_scan.scalar_one_or_none.return_value = None
        mock_db.execute.side_effect = [
            r_find_tag,
            r_find_assign,
            r_find_pet,
            r_owner_status,
            r_idem,
            r_find_owner,
            r_find_pet,
            r_find_tag,
            r_find_assign,
            r_idem,
            r_recent_scan,
            r_recent_scan,
            r_throttle,
        ]

        scan_result = await record_finder_scan(
            mock_db,
            serial=serial,
            request=scan_req,
            client_ip="198.51.100.42",
            user_agent="Mozilla/5.0",
        )
        assert scan_result.recorded is True

        # Step 10: Owner checks Pet last scanned location
        scan_event_1 = ScanEvent(
            id=uuid.uuid4(),
            tag_id=tag_id,
            pet_id=pet.id,
            location_provenance="gps",
            coarse_area="Seattle, WA - Capitol Hill area (approx. 5 km)",
            location_consent_status="granted",
            created_at=now,
        )
        r_scan_latest = MagicMock()
        r_scan_latest.scalar_one_or_none.return_value = scan_event_1
        mock_db.execute.side_effect = [r_scan_latest]

        last_scan_at, last_scan_loc = await get_pet_last_scan(mock_db, pet.id)
        assert last_scan_at == now
        assert last_scan_loc == "Seattle, WA - Capitol Hill area (approx. 5 km)"

        # Step 11: Subsequent scan where finder denies location -> Older location is NOT reused
        later_time = now + timedelta(hours=2)
        scan_event_2 = ScanEvent(
            id=uuid.uuid4(),
            tag_id=tag_id,
            pet_id=pet.id,
            location_provenance="none",
            coarse_area=None,
            location_consent_status="denied",
            created_at=later_time,
        )
        r_scan_latest_2 = MagicMock()
        r_scan_latest_2.scalar_one_or_none.return_value = scan_event_2
        mock_db.execute.side_effect = [r_scan_latest_2]

        last_scan_at_2, last_scan_loc_2 = await get_pet_last_scan(mock_db, pet.id)
        assert last_scan_at_2 == later_time
        # Invariant: Older scan location is NEVER shown as though it belongs to the latest scan
        assert last_scan_loc_2 == "Location not shared"

        # Step 12: Owner reviews scan history
        r_owner_scans = MagicMock()
        r_owner_scans.all.return_value = [
            (scan_event_2, "Bella"),
            (scan_event_1, "Bella"),
        ]
        mock_db.execute.side_effect = [r_owner_scans]

        history = await list_owner_scans(mock_db, owner_id=owner_id)
        assert len(history) == 2
        assert history[0].location_consent_status == "denied"
        assert history[0].coarse_area is None
        assert history[1].location_consent_status == "granted"
        assert history[1].coarse_area == "Seattle, WA - Capitol Hill area (approx. 5 km)"

    @pytest.mark.asyncio
    async def test_contact_update_invalidates_disclosure_consent(self) -> None:
        """When an owner updates/verifies a new phone number, prior disclosure acknowledgement is invalidated."""
        owner_id = uuid.uuid4()
        now = datetime.now()

        owner = User(
            id=owner_id,
            email="owner@furever.test",
            hashed_password="hash",
            status="active",
            phone_number="+15551112222",
            phone_verified_at=now - timedelta(days=30),
            public_disclosure_acknowledged_at=now - timedelta(days=30),
        )

        challenge_id = uuid.uuid4()
        new_phone = "+15559998888"
        otp = "777888"
        challenge = PhoneVerificationChallenge(
            id=challenge_id,
            user_id=owner_id,
            phone_number=new_phone,
            is_whatsapp_enabled=True,
            consumer_state="active",
            attempts=0,
            max_attempts=5,
            expires_at=now + timedelta(minutes=10),
            otp_hash=compute_phone_otp_hash(challenge_id, owner_id, new_phone, otp),
            created_at=now,
            last_sent_at=now,
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        r_ch = MagicMock()
        r_ch.scalar_one_or_none.return_value = challenge
        r_owner = MagicMock()
        r_owner.scalar_one.return_value = owner
        mock_db.execute.side_effect = [r_ch, r_owner]

        # Verify new number
        await verify_phone_challenge(
            mock_db,
            user_id=owner_id,
            challenge_id=challenge_id,
            otp_code=otp,
        )

        # Invariant: Phone is updated, but public disclosure is invalidated until renewed
        assert owner.phone_number == new_phone
        assert owner.public_disclosure_acknowledged_at is None

        # Finder profile for this pet must suppress contacts until disclosure is renewed
        tag = Tag(id=uuid.uuid4(), display_serial="FUR-NEWPHONE1", serial_lookup_hmac="mock", state="claimed")
        assignment = TagAssignment(id=uuid.uuid4(), tag_id=tag.id, pet_id=uuid.uuid4(), assigned_at=now, assigned_by_user_id=owner_id)
        pet = Pet(id=assignment.pet_id, owner_id=owner_id, name="Buddy", species="Dog", status="normal")

        r1, r2, r3, r4, r5, r6 = MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock()
        r1.scalar_one_or_none.return_value = tag
        r2.scalar_one_or_none.return_value = assignment
        r3.scalar_one_or_none.return_value = pet
        r4.scalars.return_value.all.return_value = []
        r5.scalar_one_or_none.return_value = owner
        r6.scalar_one_or_none.return_value = None
        mock_db.execute.side_effect = [r1, r2, r3, r4, r5, r3, r1, r2, r6]

        profile = await resolve_finder_profile(mock_db, serial="FUR-NEWPHONE1")
        assert profile.valid is True
        # Contacts suppressed because disclosure was invalidated upon phone change
        assert profile.primary_phone is None
        assert profile.tel_url is None
        assert profile.whatsapp_url is None

        # Owner re-acknowledges disclosure
        mock_db.execute.side_effect = None
        r_owner.scalar_one_or_none.return_value = owner
        mock_db.execute.return_value = r_owner
        ack_res = await acknowledge_public_disclosure(mock_db, user_id=owner_id)
        assert ack_res["status"] == "acknowledged"
        assert owner.public_disclosure_acknowledged_at is not None
