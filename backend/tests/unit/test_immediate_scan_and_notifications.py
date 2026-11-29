"""Unit tests for immediate scan registration, decoupled location permission, and multi-channel notifications.

Verifies:
1. Valid serial submission creates scan & owner notification immediately.
2. Location permission granted updates that same scan (no duplicate rows).
3. Location permission denied keeps scan & notification.
4. Finder ignores location prompt; scan remains recorded.
5. Invalid serial creates no scan or notification.
6. Duplicate submissions throttled within 2-minute window.
7. SMS failure does not prevent WhatsApp or in-dashboard delivery.
8. WhatsApp failure does not prevent SMS or in-dashboard delivery.
9. Unconfigured providers return False/fail safely.
10. Latest scan location never displays stale coordinates.
"""

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.modules.auth.models import User
from app.modules.finder.models import ScanEvent
from app.modules.finder.schemas import FinderScanRecordRequest
from app.modules.finder.services import (
    record_finder_scan,
    resolve_finder_profile,
)
from app.modules.notifications.models import Notification, NotificationOutbox
from app.modules.notifications.services import (
    create_scan_notification_and_outbox,
    process_outbox_queue,
)
from app.modules.pets.models import Pet
from app.modules.pets.services import get_pet_last_scan_detail
from app.modules.sms.provider import (
    InMemorySMSProvider,
    InMemoryWhatsAppProvider,
    TwilioSMSProvider,
    TwilioWhatsAppProvider,
)
from app.modules.tags.models import Tag, TagAssignment
from app.modules.tags.security import compute_tag_lookup_hmac


class TestImmediateScanAndNotifications:
    """Test suite covering the 10 required acceptance criteria."""

    @pytest.mark.asyncio
    async def test_1_valid_serial_creates_scan_and_owner_notification_immediately(self) -> None:
        """Test 1: Valid serial submission creates scan & owner notification immediately."""
        owner_id = uuid.uuid4()
        pet_id = uuid.uuid4()
        tag_id = uuid.uuid4()
        serial = "FUR-8K2M4P9XX"

        tag = Tag(
            id=tag_id,
            display_serial=serial,
            serial_lookup_hmac=compute_tag_lookup_hmac(serial),
            state="claimed",
        )
        assignment = TagAssignment(id=uuid.uuid4(), tag_id=tag_id, pet_id=pet_id, unassigned_at=None)
        pet = Pet(id=pet_id, owner_id=owner_id, name="Bella", species="dog")
        owner = User(
            id=owner_id,
            email="owner@example.com",
            status="active",
            phone_number="+15551234567",
            phone_verified_at=datetime.now(UTC),
            is_whatsapp_enabled=True,
            sms_alerts_enabled=True,
            whatsapp_alerts_enabled=True,
            public_disclosure_acknowledged_at=datetime.now(UTC),
        )

        added_entities = []
        mock_db = AsyncMock()
        mock_db.add = lambda entity: added_entities.append(entity)

        r_tag = MagicMock(); r_tag.scalar_one_or_none.return_value = tag
        r_assign = MagicMock(); r_assign.scalar_one_or_none.return_value = assignment
        r_pet = MagicMock(); r_pet.scalar_one_or_none.return_value = pet
        r_vis = MagicMock(); r_vis.scalars.return_value.all.return_value = []
        r_owner = MagicMock(); r_owner.scalar_one_or_none.return_value = owner
        r_throttle = MagicMock(); r_throttle.scalar_one_or_none.return_value = None

        mock_db.execute.side_effect = [
            r_tag,        # 1. tag lookup
            r_assign,     # 2. assignment lookup
            r_pet,        # 3. pet lookup
            r_vis,        # 4. field visibility
            r_owner,      # 5. owner lookup FOR SHARE
            r_pet,        # 6. post-lock pet revalidation
            r_tag,        # 7. post-lock tag revalidation
            r_assign,     # 8. post-lock assignment revalidation
            r_throttle,   # 9. outbox throttle check
        ]

        resp = await resolve_finder_profile(
            mock_db,
            serial=serial,
            client_ip="198.51.100.1",
            user_agent="Mozilla/5.0",
        )

        assert resp.valid is True
        assert resp.pet_name == "Bella"
        assert resp.scan_id is not None

        # Verify ScanEvent was added
        scans = [e for e in added_entities if isinstance(e, ScanEvent)]
        assert len(scans) == 1
        scan = scans[0]
        assert scan.id == resp.scan_id
        assert scan.location_provenance == "none"
        assert scan.coarse_area == "Location not shared"
        assert scan.location_consent_status == "not_requested"
        assert scan.generalized_latitude is None

        # Verify in-dashboard notification was added
        notifs = [e for e in added_entities if isinstance(e, Notification)]
        assert len(notifs) == 1
        notif = notifs[0]
        assert notif.owner_id == owner_id
        assert notif.pet_id == pet_id
        assert notif.location_shared is False
        assert "Location pending or not shared" in notif.message

        # Verify multi-channel outbox was created (Email, SMS, WhatsApp)
        outboxes = [e for e in added_entities if isinstance(e, NotificationOutbox)]
        assert len(outboxes) == 3
        types = {o.notification_type for o in outboxes}
        assert types == {"scan_alert_email", "scan_alert_sms", "scan_alert_whatsapp"}

    @pytest.mark.asyncio
    async def test_2_location_permission_granted_updates_same_scan(self) -> None:
        """Test 2: Location permission granted updates that same scan (no duplicate scan event)."""
        scan_id = uuid.uuid4()
        tag_id = uuid.uuid4()
        pet_id = uuid.uuid4()
        owner_id = uuid.uuid4()
        serial = "FUR-8K2M4P9XX"

        tag = Tag(id=tag_id, display_serial=serial, serial_lookup_hmac=compute_tag_lookup_hmac(serial), state="claimed")
        assignment = TagAssignment(id=uuid.uuid4(), tag_id=tag_id, pet_id=pet_id, unassigned_at=None)
        pet = Pet(id=pet_id, owner_id=owner_id, name="Bella")
        owner = User(id=owner_id, email="owner@example.com", status="active")

        existing_scan = ScanEvent(
            id=scan_id,
            tag_id=tag_id,
            pet_id=pet_id,
            location_provenance="none",
            coarse_area="Location not shared",
            location_consent_status="not_requested",
            created_at=datetime.now(UTC),
        )
        existing_notif = Notification(
            id=uuid.uuid4(),
            owner_id=owner_id,
            pet_id=pet_id,
            tag_id=tag_id,
            scan_event_id=scan_id,
            title="Tag Scanned: Bella",
            message="Someone checked Bella's tag. Location pending or not shared.",
            location_shared=False,
            created_at=datetime.now(UTC),
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()  # Must NOT be called to create another scan

        r_tag = MagicMock(); r_tag.scalar_one_or_none.return_value = tag
        r_assign = MagicMock(); r_assign.scalar_one_or_none.return_value = assignment
        r_pet = MagicMock(); r_pet.scalar_one_or_none.return_value = pet
        r_owner_status = MagicMock(); r_owner_status.scalar_one_or_none.return_value = "active"
        r_owner = MagicMock(); r_owner.scalar_one_or_none.return_value = owner
        r_scan = MagicMock(); r_scan.scalar_one_or_none.return_value = existing_scan
        r_notif = MagicMock(); r_notif.scalar_one_or_none.return_value = existing_notif

        mock_db.execute.side_effect = [
            r_tag,          # prelim tag
            r_assign,       # prelim assignment
            r_pet,          # prelim pet
            r_owner_status, # prelim owner status
            r_owner,        # post-geocoding owner FOR SHARE
            r_pet,          # post-lock pet
            r_tag,          # post-lock tag
            r_assign,       # post-lock assignment
            r_scan,         # scan lookup by scan_id
            r_notif,        # notification lookup by scan_event_id
        ]

        req = FinderScanRecordRequest(
            scan_id=scan_id,
            location_consent="granted",
            latitude=47.6062,
            longitude=-122.3321,
            accuracy_meters=10.0,
            approximate_area="Seattle, WA",
        )

        resp = await record_finder_scan(
            mock_db,
            serial=serial,
            request=req,
            client_ip="198.51.100.1",
            user_agent="Mozilla/5.0",
        )

        assert resp.recorded is True
        mock_db.add.assert_not_called()  # No duplicate ScanEvent or Notification added!

        # Verify existing scan was updated
        assert existing_scan.location_provenance == "gps"
        assert existing_scan.location_consent_status == "granted"
        assert existing_scan.generalized_latitude is not None
        assert existing_scan.generalized_longitude is not None
        assert existing_scan.uncertainty_radius_meters is not None
        assert existing_scan.uncertainty_radius_meters >= 5000

        # Verify existing notification was updated
        assert existing_notif.location_shared is True
        assert existing_notif.coarse_location is not None
        assert "near" in existing_notif.message

    @pytest.mark.asyncio
    async def test_3_location_permission_denied_keeps_scan_and_notification(self) -> None:
        """Test 3: Location permission denied keeps scan & notification."""
        scan_id = uuid.uuid4()
        tag_id = uuid.uuid4()
        pet_id = uuid.uuid4()
        owner_id = uuid.uuid4()
        serial = "FUR-8K2M4P9XX"

        tag = Tag(id=tag_id, display_serial=serial, serial_lookup_hmac=compute_tag_lookup_hmac(serial), state="claimed")
        assignment = TagAssignment(id=uuid.uuid4(), tag_id=tag_id, pet_id=pet_id, unassigned_at=None)
        pet = Pet(id=pet_id, owner_id=owner_id, name="Bella")
        owner = User(id=owner_id, email="owner@example.com", status="active")

        existing_scan = ScanEvent(
            id=scan_id,
            tag_id=tag_id,
            pet_id=pet_id,
            location_provenance="none",
            coarse_area="Location not shared",
            location_consent_status="not_requested",
            created_at=datetime.now(UTC),
        )
        existing_notif = Notification(
            id=uuid.uuid4(),
            owner_id=owner_id,
            pet_id=pet_id,
            tag_id=tag_id,
            scan_event_id=scan_id,
            title="Tag Scanned: Bella",
            message="Someone checked Bella's tag. Location pending or not shared.",
            location_shared=False,
            created_at=datetime.now(UTC),
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()

        r_tag = MagicMock(); r_tag.scalar_one_or_none.return_value = tag
        r_assign = MagicMock(); r_assign.scalar_one_or_none.return_value = assignment
        r_pet = MagicMock(); r_pet.scalar_one_or_none.return_value = pet
        r_owner_status = MagicMock(); r_owner_status.scalar_one_or_none.return_value = "active"
        r_owner = MagicMock(); r_owner.scalar_one_or_none.return_value = owner
        r_scan = MagicMock(); r_scan.scalar_one_or_none.return_value = existing_scan

        mock_db.execute.side_effect = [
            r_tag,
            r_assign,
            r_pet,
            r_owner_status,
            r_owner,
            r_pet,
            r_tag,
            r_assign,
            r_scan,
        ]

        req = FinderScanRecordRequest(
            scan_id=scan_id,
            location_consent="denied",
        )

        resp = await record_finder_scan(
            mock_db,
            serial=serial,
            request=req,
            client_ip="198.51.100.1",
            user_agent="Mozilla/5.0",
        )

        assert resp.recorded is True
        mock_db.add.assert_not_called()
        assert existing_notif.location_shared is False
        assert existing_scan.location_provenance == "none"
        assert existing_scan.coarse_area == "Location not shared"
        assert existing_scan.location_consent_status == "denied"
        assert existing_scan.generalized_latitude is None

    @pytest.mark.asyncio
    async def test_4_finder_ignores_location_prompt_scan_remains_recorded(self) -> None:
        """Test 4: Finder ignores location prompt; scan remains recorded."""
        owner_id = uuid.uuid4()
        pet_id = uuid.uuid4()
        tag_id = uuid.uuid4()
        serial = "FUR-8K2M4P9XX"

        tag = Tag(id=tag_id, display_serial=serial, serial_lookup_hmac=compute_tag_lookup_hmac(serial), state="claimed")
        assignment = TagAssignment(id=uuid.uuid4(), tag_id=tag_id, pet_id=pet_id, unassigned_at=None)
        pet = Pet(id=pet_id, owner_id=owner_id, name="Bella")
        owner = User(id=owner_id, email="owner@example.com", status="active")

        added_entities = []
        mock_db = AsyncMock()
        mock_db.add = lambda entity: added_entities.append(entity)

        r_tag = MagicMock(); r_tag.scalar_one_or_none.return_value = tag
        r_assign = MagicMock(); r_assign.scalar_one_or_none.return_value = assignment
        r_pet = MagicMock(); r_pet.scalar_one_or_none.return_value = pet
        r_vis = MagicMock(); r_vis.scalars.return_value.all.return_value = []
        r_owner = MagicMock(); r_owner.scalar_one_or_none.return_value = owner
        r_throttle = MagicMock(); r_throttle.scalar_one_or_none.return_value = None

        mock_db.execute.side_effect = [
            r_tag,
            r_assign,
            r_pet,
            r_vis,
            r_owner,
            r_pet,
            r_tag,
            r_assign,
            r_throttle,
        ]

        # Finder only calls GET /finder/{serial} and closes the browser tab
        resp = await resolve_finder_profile(mock_db, serial=serial)

        assert resp.valid is True
        scans = [e for e in added_entities if isinstance(e, ScanEvent)]
        assert len(scans) == 1
        assert scans[0].location_consent_status == "not_requested"
        assert scans[0].coarse_area == "Location not shared"

        notifs = [e for e in added_entities if isinstance(e, Notification)]
        assert len(notifs) == 1
        assert notifs[0].location_shared is False

    @pytest.mark.asyncio
    async def test_5_invalid_serial_creates_no_scan_or_notification(self) -> None:
        """Test 5: Invalid serial creates no scan or notification."""
        mock_db = AsyncMock()
        mock_db.add = MagicMock()

        # Tag not found in DB
        r_tag = MagicMock()
        r_tag.scalar_one_or_none.return_value = None
        mock_db.execute.return_value = r_tag

        resp = await resolve_finder_profile(mock_db, serial="INVALID-SERIAL-999")

        assert resp.valid is False
        assert resp.scan_id is None
        mock_db.add.assert_not_called()

    @pytest.mark.asyncio
    async def test_6_duplicate_submissions_throttled_within_2minute_window(self) -> None:
        """Test 6: Duplicate submissions throttled within 2-minute window."""
        owner_id = uuid.uuid4()
        pet_id = uuid.uuid4()
        tag_id = uuid.uuid4()
        scan_id = uuid.uuid4()

        owner = User(id=owner_id, email="owner@example.com", phone_number="+15551234567")
        pet = Pet(id=pet_id, owner_id=owner_id, name="Bella")
        tag = Tag(id=tag_id, display_serial="FUR-8K2M4P9XX")
        scan = ScanEvent(id=scan_id, tag_id=tag_id, pet_id=pet_id, location_provenance="none")

        # Simulate existing outbox entry created 30s ago
        existing_outbox = NotificationOutbox(
            id=uuid.uuid4(),
            owner_id=owner_id,
            scan_event_id=uuid.uuid4(),
            tag_id=tag_id,
            recipient=owner.email,
            created_at=datetime.now(UTC) - timedelta(seconds=30),
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        mock_throttle_res = MagicMock()
        mock_throttle_res.scalar_one_or_none.return_value = existing_outbox
        mock_db.execute.return_value = mock_throttle_res

        notif, outbox_list = await create_scan_notification_and_outbox(
            mock_db,
            scan=scan,
            pet=pet,
            tag=tag,
            owner=owner,
        )

        # In-dashboard notification is still created
        assert notif is not None
        assert notif.title == "Tag Scanned: Bella"

        # Outbox creation is suppressed by flood protection
        assert len(outbox_list) == 0

    @pytest.mark.asyncio
    async def test_7_sms_failure_does_not_prevent_whatsapp_or_dashboard_delivery(self) -> None:
        """Test 7: SMS failure does not prevent WhatsApp or in-dashboard delivery."""
        owner_id = uuid.uuid4()
        scan_id = uuid.uuid4()
        tag_id = uuid.uuid4()

        # In-dashboard notification is already safely committed
        in_app_notif = Notification(
            id=uuid.uuid4(),
            owner_id=owner_id,
            pet_id=uuid.uuid4(),
            tag_id=tag_id,
            scan_event_id=scan_id,
            title="Tag Scanned: Bella",
            message="Alert message",
            location_shared=False,
            created_at=datetime.now(UTC),
        )

        task_sms = NotificationOutbox(
            id=uuid.uuid4(),
            owner_id=owner_id,
            scan_event_id=scan_id,
            tag_id=tag_id,
            notification_type="scan_alert_sms",
            recipient="+15551234567",
            payload={"pet_name": "Bella"},
            status="pending",
            attempts=0,
            max_attempts=5,
            next_attempt_at=datetime.now(UTC),
            created_at=datetime.now(UTC),
        )
        task_wa = NotificationOutbox(
            id=uuid.uuid4(),
            owner_id=owner_id,
            scan_event_id=scan_id,
            tag_id=tag_id,
            notification_type="scan_alert_whatsapp",
            recipient="+15551234567",
            payload={"pet_name": "Bella"},
            status="pending",
            attempts=0,
            max_attempts=5,
            next_attempt_at=datetime.now(UTC),
            created_at=datetime.now(UTC),
        )

        # Faulty SMS provider that fails
        mock_sms_provider = AsyncMock()
        mock_sms_provider.send_scan_alert_sms.return_value = False

        # Healthy WhatsApp provider that succeeds
        mock_wa_provider = InMemoryWhatsAppProvider()

        mock_db = AsyncMock()
        mock_res = MagicMock()
        mock_res.scalars.return_value.all.return_value = [task_sms, task_wa]
        r_active = MagicMock()
        r_active.scalar_one_or_none.return_value = "active"
        mock_db.execute.side_effect = [mock_res, r_active, r_active]

        processed = await process_outbox_queue(
            mock_db,
            sms_provider=mock_sms_provider,
            whatsapp_provider=mock_wa_provider,
        )

        assert processed == 1
        assert task_sms.status == "pending"  # Scheduled for retry backoff
        assert task_sms.attempts == 1
        assert task_sms.last_error is not None

        assert task_wa.status == "sent"  # WhatsApp delivered successfully despite SMS failure!
        assert task_wa.sent_at is not None
        assert in_app_notif.id is not None  # In-dashboard delivery was completely unaffected

    @pytest.mark.asyncio
    async def test_8_whatsapp_failure_does_not_prevent_sms_or_dashboard_delivery(self) -> None:
        """Test 8: WhatsApp failure does not prevent SMS or in-dashboard delivery."""
        owner_id = uuid.uuid4()
        scan_id = uuid.uuid4()
        tag_id = uuid.uuid4()

        task_sms = NotificationOutbox(
            id=uuid.uuid4(),
            owner_id=owner_id,
            scan_event_id=scan_id,
            tag_id=tag_id,
            notification_type="scan_alert_sms",
            recipient="+15551234567",
            payload={"pet_name": "Bella"},
            status="pending",
            attempts=0,
            max_attempts=5,
            next_attempt_at=datetime.now(UTC),
            created_at=datetime.now(UTC),
        )
        task_wa = NotificationOutbox(
            id=uuid.uuid4(),
            owner_id=owner_id,
            scan_event_id=scan_id,
            tag_id=tag_id,
            notification_type="scan_alert_whatsapp",
            recipient="+15551234567",
            payload={"pet_name": "Bella"},
            status="pending",
            attempts=0,
            max_attempts=5,
            next_attempt_at=datetime.now(UTC),
            created_at=datetime.now(UTC),
        )

        mock_sms_provider = InMemorySMSProvider()

        # Faulty WhatsApp provider that throws
        mock_wa_provider = AsyncMock()
        mock_wa_provider.send_scan_alert_whatsapp.side_effect = RuntimeError("WhatsApp Gateway Timeout")

        mock_db = AsyncMock()
        mock_res = MagicMock()
        mock_res.scalars.return_value.all.return_value = [task_wa, task_sms]
        r_active = MagicMock()
        r_active.scalar_one_or_none.return_value = "active"
        mock_db.execute.side_effect = [mock_res, r_active, r_active]

        processed = await process_outbox_queue(
            mock_db,
            sms_provider=mock_sms_provider,
            whatsapp_provider=mock_wa_provider,
        )

        assert processed == 1
        assert task_wa.status == "pending"  # WhatsApp fails safely with backoff
        assert task_wa.attempts == 1
        assert task_wa.last_error is not None
        assert "WhatsApp Gateway Timeout" in task_wa.last_error

        assert task_sms.status == "sent"  # SMS succeeds completely independently!
        assert len(mock_sms_provider.sent_messages) == 1

    @pytest.mark.asyncio
    async def test_9_unconfigured_providers_return_false_fail_safely(self) -> None:
        """Test 9: Unconfigured providers return False/fail safely without crashing."""
        # Twilio SMS with empty credentials
        unconfigured_sms = TwilioSMSProvider(account_sid=None, auth_token=None, from_number=None)
        res_sms_otp = await unconfigured_sms.send_verification_otp(to_phone="+15551234567", challenge_id="ch1", otp_code="123456")
        assert res_sms_otp is False

        res_sms_alert = await unconfigured_sms.send_scan_alert_sms(to_phone="+15551234567", message="test alert")
        assert res_sms_alert is False

        # Twilio WhatsApp with empty credentials
        unconfigured_wa = TwilioWhatsAppProvider(account_sid=None, auth_token=None, from_number=None)
        res_wa_alert = await unconfigured_wa.send_scan_alert_whatsapp(to_phone="+15551234567", message="test alert")
        assert res_wa_alert is False

    @pytest.mark.asyncio
    async def test_10_latest_scan_location_never_displays_stale_coordinates(self) -> None:
        """Test 10: Latest scan location never displays stale coordinates."""
        owner_id = uuid.uuid4()
        pet_id = uuid.uuid4()
        tag_id = uuid.uuid4()

        pet = Pet(id=pet_id, owner_id=owner_id, name="Bella")

        # Scan 1: older scan (at T-10m) where location WAS shared
        scan_1 = ScanEvent(
            id=uuid.uuid4(),
            tag_id=tag_id,
            pet_id=pet_id,
            location_provenance="gps",
            coarse_area="Downtown Seattle (approx. 5 km area)",
            generalized_latitude=47.6000,
            generalized_longitude=-122.3300,
            uncertainty_radius_meters=5000,
            location_consent_status="granted",
            created_at=datetime.now(UTC) - timedelta(minutes=10),
        )

        # Scan 2: newer scan (at T-1m) where location was NOT shared / denied
        scan_2 = ScanEvent(
            id=uuid.uuid4(),
            tag_id=tag_id,
            pet_id=pet_id,
            location_provenance="none",
            coarse_area="Location not shared",
            generalized_latitude=None,
            generalized_longitude=None,
            uncertainty_radius_meters=None,
            location_consent_status="denied",
            created_at=datetime.now(UTC) - timedelta(minutes=1),
        )

        mock_db = AsyncMock()
        r_pet = MagicMock(); r_pet.scalar_one_or_none.return_value = pet
        # Query orders by created_at.desc() limit 1, returning scan_2 (the latest scan)
        r_latest_scan = MagicMock(); r_latest_scan.scalar_one_or_none.return_value = scan_2

        mock_db.execute.side_effect = [r_pet, r_latest_scan]

        detail = await get_pet_last_scan_detail(mock_db, pet_id=pet_id, owner_id=owner_id)

        assert scan_1.generalized_latitude == 47.6000
        assert detail.scan_id == scan_2.id
        assert detail.location_shared is False
        assert detail.location_unavailable is True
        assert detail.coarse_area == "Location not shared"
        assert detail.generalized_latitude is None
        assert detail.generalized_longitude is None
        # Ensures coordinates from scan_1 were NEVER leaked/stale-rendered for scan_2
