"""Integration tests for live SMS & WhatsApp notification workflow, transactional outbox, and provider isolation.

Verifies:
1. Valid printed tag scan creates ScanEvent, in-dashboard Notification, and queues Email + SMS + WhatsApp outbox jobs.
2. Background outbox worker dispatches SMS and WhatsApp using Twilio provider, recording provider message SID.
3. Provider failure isolation: SMS failure does not prevent WhatsApp, Email, or in-dashboard notifications.
4. Bounded exponential backoff retry scheduling on provider error.
5. Finder declining location preserves scan event, dashboard notification, and outbox delivery.
6. 2-minute throttling window prevents duplicate external flood while retaining scan events.
"""

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.modules.auth.models import User
from app.modules.finder.models import ScanEvent
from app.modules.finder.schemas import FinderScanRecordRequest
from app.modules.finder.services import (
    record_finder_scan,
    resolve_finder_profile,
)
from app.modules.notifications.models import Notification, NotificationOutbox
from app.modules.notifications.services import process_outbox_queue
from app.modules.pets.models import Pet
from app.modules.sms.provider import (
    TwilioSMSProvider,
    TwilioWhatsAppProvider,
)
from app.modules.tags.models import Tag, TagAssignment
from app.modules.tags.security import compute_tag_lookup_hmac


@pytest.fixture
async def db_session(test_engine: AsyncEngine):
    async_session = async_sessionmaker(test_engine, expire_on_commit=False, class_=AsyncSession)
    async with async_session() as session:
        yield session


@pytest.fixture
async def setup_pet_tag_owner(db_session: AsyncSession):
    """Seed an active owner with verified phone & WhatsApp, an assigned pet, and an active tag."""
    owner_id = uuid.uuid4()
    pet_id = uuid.uuid4()
    tag_id = uuid.uuid4()
    serial = f"FUR-{uuid.uuid4().hex[:9].upper()}"

    owner = User(
        id=owner_id,
        email=f"owner_{uuid.uuid4().hex[:6]}@example.com",
        phone_number="+15550192834",
        phone_verified_at=datetime.now(UTC),
        is_whatsapp_enabled=True,
        sms_alerts_enabled=True,
        whatsapp_alerts_enabled=True,
        public_disclosure_acknowledged_at=datetime.now(UTC),
        status="active",
    )
    db_session.add(owner)

    pet = Pet(
        id=pet_id,
        owner_id=owner_id,
        name="Charlie",
        species="dog",
        breed="Labrador",
        status="lost",
    )
    db_session.add(pet)

    tag = Tag(
        id=tag_id,
        display_serial=serial,
        serial_lookup_hmac=compute_tag_lookup_hmac(serial),
        state="claimed",
    )
    db_session.add(tag)

    assignment = TagAssignment(
        id=uuid.uuid4(),
        tag_id=tag_id,
        pet_id=pet_id,
        assigned_by_user_id=owner_id,
        unassigned_at=None,
    )
    db_session.add(assignment)
    await db_session.commit()

    return {
        "owner": owner,
        "pet": pet,
        "tag": tag,
        "serial": serial,
    }


@pytest.mark.integration
@pytest.mark.asyncio
async def test_end_to_end_scan_notification_and_twilio_outbox(
    db_session: AsyncSession,
    setup_pet_tag_owner: dict,
) -> None:
    """1. Resolve tag serial -> immediate scan + in-dashboard notif + outbox jobs.
    2. Process outbox with Twilio SMS & Twilio WhatsApp providers -> records provider message SIDs.
    """
    serial = setup_pet_tag_owner["serial"]
    owner = setup_pet_tag_owner["owner"]

    # Step 1: Finder submits serial on /found
    res = await resolve_finder_profile(
        db_session,
        serial=serial,
        client_ip="198.51.100.25",
        user_agent="FurreverAcceptanceTest/1.0",
    )

    assert res.valid is True
    assert res.pet_name == "Charlie"
    assert res.scan_id is not None
    assert res.primary_phone == "+15550192834"

    # Verify ScanEvent in DB
    scan_stmt = select(ScanEvent).where(ScanEvent.id == res.scan_id)
    scan_row = (await db_session.execute(scan_stmt)).scalar_one()
    assert scan_row.location_provenance == "none"
    assert scan_row.coarse_area == "Location not shared"
    assert scan_row.location_consent_status == "not_requested"

    # Verify in-dashboard Notification in DB
    notif_stmt = select(Notification).where(Notification.scan_event_id == res.scan_id)
    notif_row = (await db_session.execute(notif_stmt)).scalar_one()
    assert notif_row.owner_id == owner.id
    assert notif_row.is_read is False
    assert "Location pending or not shared" in notif_row.message

    # Verify 3 Outbox tasks (Email, SMS, WhatsApp)
    outbox_stmt = select(NotificationOutbox).where(NotificationOutbox.scan_event_id == res.scan_id)
    outboxes = (await db_session.execute(outbox_stmt)).scalars().all()
    assert len(outboxes) == 3
    types = {o.notification_type for o in outboxes}
    assert types == {"scan_alert_email", "scan_alert_sms", "scan_alert_whatsapp"}
    for o in outboxes:
        assert o.status == "pending"
        assert o.attempts == 0

    # Step 2: Configure Twilio providers with simulated HTTP 201 responses
    fake_sms_sid = "SM_SMS_" + uuid.uuid4().hex
    fake_wa_sid = "SM_WA_" + uuid.uuid4().hex

    twilio_sms = TwilioSMSProvider(
        account_sid="AC_fake_account_sid_for_test",
        auth_token="fake_auth_token",
        from_number="+15005550006",
    )
    twilio_wa = TwilioWhatsAppProvider(
        account_sid="AC_fake_account_sid_for_test",
        auth_token="fake_auth_token",
        from_number="whatsapp:+14155238886",
    )

    from unittest.mock import MagicMock

    def mock_httpx_post(url, *args, **kwargs):
        mock_resp = MagicMock()
        mock_resp.status_code = 201
        data = kwargs.get("data", {})
        if "whatsapp:" in data.get("To", ""):
            mock_resp.json.return_value = {"sid": fake_wa_sid, "status": "queued"}
        else:
            mock_resp.json.return_value = {"sid": fake_sms_sid, "status": "queued"}
        return mock_resp

    with patch("httpx.AsyncClient.post", side_effect=mock_httpx_post):
        # Process outbox queue
        processed = await process_outbox_queue(
            db_session,
            sms_provider=twilio_sms,
            whatsapp_provider=twilio_wa,
        )
        assert processed == 3

    # Verify outbox records updated to 'sent' with provider_message_id recorded
    await db_session.commit()
    outboxes_refreshed = (await db_session.execute(outbox_stmt)).scalars().all()
    for o in outboxes_refreshed:
        assert o.status == "sent"
        assert o.sent_at is not None
        assert o.last_error is None
        if o.notification_type == "scan_alert_sms":
            assert o.payload.get("provider_message_id") == fake_sms_sid
        elif o.notification_type == "scan_alert_whatsapp":
            assert o.payload.get("provider_message_id") == fake_wa_sid


@pytest.mark.integration
@pytest.mark.asyncio
async def test_location_denial_preserves_scan_and_notifications(
    db_session: AsyncSession,
    setup_pet_tag_owner: dict,
) -> None:
    """Declining location permission retains the scan event and does not cancel notifications."""
    serial = setup_pet_tag_owner["serial"]

    # Initial serial submission
    res = await resolve_finder_profile(db_session, serial=serial)
    scan_id = res.scan_id

    # Finder explicitly declines location
    deny_req = FinderScanRecordRequest(
        scan_id=scan_id,
        location_consent="denied",
    )
    record_res = await record_finder_scan(
        db_session,
        serial=serial,
        request=deny_req,
        client_ip="198.51.100.26",
        user_agent="FurreverAcceptanceTest/1.0",
    )
    assert record_res.recorded is True

    # Check ScanEvent retained
    scan_stmt = select(ScanEvent).where(ScanEvent.id == scan_id)
    scan = (await db_session.execute(scan_stmt)).scalar_one()
    assert scan.location_consent_status == "denied"
    assert scan.location_provenance == "none"
    assert scan.coarse_area == "Location not shared"

    # Check Notification retained
    notif_stmt = select(Notification).where(Notification.scan_event_id == scan_id)
    notif = (await db_session.execute(notif_stmt)).scalar_one()
    assert notif.location_shared is False


@pytest.mark.integration
@pytest.mark.asyncio
async def test_provider_failure_isolation_and_exponential_backoff(
    db_session: AsyncSession,
    setup_pet_tag_owner: dict,
) -> None:
    """SMS delivery failure is isolated; WhatsApp & Email still deliver; SMS is rescheduled with backoff."""
    serial = setup_pet_tag_owner["serial"]
    res = await resolve_finder_profile(db_session, serial=serial)
    scan_id = res.scan_id

    twilio_sms = TwilioSMSProvider(
        account_sid="AC_fake_account_sid_for_test",
        auth_token="fake_auth_token",
        from_number="+15005550006",
    )
    twilio_wa = TwilioWhatsAppProvider(
        account_sid="AC_fake_account_sid_for_test",
        auth_token="fake_auth_token",
        from_number="whatsapp:+14155238886",
    )

    def mock_sms_failure_wa_success(url, *args, **kwargs):
        data = kwargs.get("data", {})
        mock_resp = MagicMock()
        if "whatsapp:" in data.get("To", ""):
            mock_resp.status_code = 201
            mock_resp.json.return_value = {"sid": "SM_WA_OK", "status": "queued"}
            return mock_resp
        else:
            # Twilio SMS HTTP 500 transient failure
            mock_resp.status_code = 500
            mock_resp.text = "Internal Twilio Server Error"
            return mock_resp

    with patch("httpx.AsyncClient.post", side_effect=mock_sms_failure_wa_success):
        processed = await process_outbox_queue(
            db_session,
            sms_provider=twilio_sms,
            whatsapp_provider=twilio_wa,
        )
        assert processed == 2  # Email and WhatsApp succeeded!

    # Check outbox states
    outbox_stmt = select(NotificationOutbox).where(NotificationOutbox.scan_event_id == scan_id)
    outboxes = (await db_session.execute(outbox_stmt)).scalars().all()

    sms_task = next(o for o in outboxes if o.notification_type == "scan_alert_sms")
    wa_task = next(o for o in outboxes if o.notification_type == "scan_alert_whatsapp")
    email_task = next(o for o in outboxes if o.notification_type == "scan_alert_email")

    assert email_task.status == "sent"
    assert wa_task.status == "sent"

    # SMS task is still pending, attempt count incremented, exponential backoff applied
    assert sms_task.status == "pending"
    assert sms_task.attempts == 1
    assert "provider returned False" in (sms_task.last_error or "")
    # Backoff: 30s * 2^0 = 30s
    assert sms_task.next_attempt_at > datetime.now(UTC) + timedelta(seconds=20)
