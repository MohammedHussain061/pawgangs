"""Unit tests for in-dashboard notifications, 2-minute throttling, and transactional outbox processing."""

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.modules.auth.models import User
from app.modules.email.provider import InMemoryEmailProvider
from app.modules.finder.models import ScanEvent
from app.modules.notifications.models import Notification, NotificationOutbox
from app.modules.notifications.services import (
    create_scan_notification_and_outbox,
    mark_notification_as_read,
    process_outbox_queue,
)
from app.modules.pets.models import Pet
from app.modules.tags.models import Tag


class TestNotificationsFlow:
    @pytest.mark.asyncio
    async def test_create_scan_notification_and_outbox_success(self) -> None:
        owner_id = uuid.uuid4()
        pet_id = uuid.uuid4()
        tag_id = uuid.uuid4()
        scan_id = uuid.uuid4()

        owner = User(id=owner_id, email="owner@example.com")
        pet = Pet(id=pet_id, owner_id=owner_id, name="Bella")
        tag = Tag(id=tag_id, display_serial="FUR-8K2M4P9XX")
        scan = ScanEvent(
            id=scan_id,
            tag_id=tag_id,
            pet_id=pet_id,
            location_provenance="gps",
            coarse_area="Mumbai (approx. 5 km area)",
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        mock_throttle_res = MagicMock()
        mock_throttle_res.scalar_one_or_none.return_value = None  # No existing outbox within 2 mins
        mock_db.execute.return_value = mock_throttle_res

        notif, outboxes = await create_scan_notification_and_outbox(
            mock_db,
            scan=scan,
            pet=pet,
            tag=tag,
            owner=owner,
        )
        outbox = outboxes[0] if outboxes else None

        assert notif is not None
        assert notif.owner_id == owner_id
        assert notif.title == "Tag Scanned: Bella"
        assert notif.location_shared is True
        assert notif.is_read is False

        assert outbox is not None
        assert outbox.owner_id == owner_id
        assert outbox.recipient == "owner@example.com"
        assert outbox.status == "pending"
        assert outbox.payload["tag_serial"] == "FUR-8K2M4P9XX"

    @pytest.mark.asyncio
    async def test_email_outbox_2minute_throttling(self) -> None:
        owner_id = uuid.uuid4()
        pet_id = uuid.uuid4()
        tag_id = uuid.uuid4()
        scan_id = uuid.uuid4()

        owner = User(id=owner_id, email="owner@example.com")
        pet = Pet(id=pet_id, owner_id=owner_id, name="Bella")
        tag = Tag(id=tag_id, display_serial="FUR-8K2M4P9XX")
        scan = ScanEvent(
            id=scan_id,
            tag_id=tag_id,
            pet_id=pet_id,
            location_provenance="none",
            coarse_area="Location not shared",
        )

        existing_recent_outbox = NotificationOutbox(
            id=uuid.uuid4(),
            owner_id=owner_id,
            scan_event_id=uuid.uuid4(),
            tag_id=tag_id,
            recipient=owner.email,
            payload={},
            created_at=datetime.now(UTC) - timedelta(seconds=30),
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        mock_throttle_res = MagicMock()
        # Simulated existing recent outbox found within 2 minutes
        mock_throttle_res.scalar_one_or_none.return_value = existing_recent_outbox
        mock_db.execute.return_value = mock_throttle_res

        notif, outboxes = await create_scan_notification_and_outbox(
            mock_db,
            scan=scan,
            pet=pet,
            tag=tag,
            owner=owner,
        )
        outbox = outboxes[0] if outboxes else None

        # In-dashboard notification is STILL created
        assert notif is not None
        assert notif.title == "Tag Scanned: Bella"
        assert notif.location_shared is False

        # But duplicate email outbox task is throttled to prevent inbox spam
        assert outbox is None

    @pytest.mark.asyncio
    async def test_mark_notification_as_read_and_idor_protection(self) -> None:
        owner_id = uuid.uuid4()
        other_owner_id = uuid.uuid4()
        notif_id = uuid.uuid4()

        notif = Notification(
            id=notif_id,
            owner_id=owner_id,
            pet_id=uuid.uuid4(),
            tag_id=uuid.uuid4(),
            scan_event_id=uuid.uuid4(),
            title="Scan alert",
            message="Your tag was scanned",
            is_read=False,
            created_at=datetime.now(UTC),
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        r_found = MagicMock()
        r_found.scalar_one_or_none.return_value = notif
        r_not_found = MagicMock()
        r_not_found.scalar_one_or_none.return_value = None

        # Case 1: Owner marks own notification as read
        mock_db.execute.return_value = r_found
        resp = await mark_notification_as_read(mock_db, notification_id=notif_id, owner_id=owner_id)
        assert resp.is_read is True
        assert resp.read_at is not None

        # Case 2: Other owner attempts IDOR unauthorized mark as read
        mock_db.execute.return_value = r_not_found
        with pytest.raises(HTTPException) as exc_info:
            await mark_notification_as_read(mock_db, notification_id=notif_id, owner_id=other_owner_id)
        assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_process_outbox_queue_success(self) -> None:
        outbox_task = NotificationOutbox(
            id=uuid.uuid4(),
            owner_id=uuid.uuid4(),
            scan_event_id=uuid.uuid4(),
            tag_id=uuid.uuid4(),
            recipient="owner@example.com",
            payload={
                "pet_name": "Bella",
                "scan_time": "2026-11-18T16:30:00Z",
                "coarse_location": "Bandra, Mumbai",
                "dashboard_url": "http://localhost:3000/dashboard",
            },
            status="pending",
            attempts=0,
            max_attempts=5,
            next_attempt_at=datetime.now(UTC),
            created_at=datetime.now(UTC),
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        r = MagicMock()
        r.scalars.return_value.all.return_value = [outbox_task]
        r_active = MagicMock()
        r_active.scalar_one_or_none.return_value = "active"
        mock_db.execute.side_effect = [r, r_active]

        fake_email_provider = InMemoryEmailProvider()

        delivered_count = await process_outbox_queue(
            mock_db,
            email_provider=fake_email_provider,
        )

        assert delivered_count == 1
        assert outbox_task.status == "sent"
        assert outbox_task.sent_at is not None
        assert outbox_task.attempts == 1
        assert len(fake_email_provider.sent_challenges) == 1

    @pytest.mark.asyncio
    async def test_process_outbox_queue_backoff_and_lockout(self) -> None:
        outbox_task = NotificationOutbox(
            id=uuid.uuid4(),
            owner_id=uuid.uuid4(),
            scan_event_id=uuid.uuid4(),
            tag_id=uuid.uuid4(),
            recipient="failing@example.com",
            payload={"pet_name": "Bella"},
            status="pending",
            attempts=4,  # Next failure will reach max_attempts = 5
            max_attempts=5,
            next_attempt_at=datetime.now(UTC),
            created_at=datetime.now(UTC),
        )

        mock_db = AsyncMock()
        mock_db.add = MagicMock()
        r = MagicMock()
        r.scalars.return_value.all.return_value = [outbox_task]
        r_active = MagicMock()
        r_active.scalar_one_or_none.return_value = "active"
        mock_db.execute.side_effect = [r, r_active]

        failing_email_provider = AsyncMock()
        failing_email_provider.send_scan_alert_email.return_value = False

        delivered_count = await process_outbox_queue(
            mock_db,
            email_provider=failing_email_provider,
        )

        assert delivered_count == 0
        assert outbox_task.attempts == 5
        assert outbox_task.status == "failed"
        assert "Email provider returned False" in (outbox_task.last_error or "")
