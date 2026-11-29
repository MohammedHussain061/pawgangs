"""Live PostgreSQL and Redis end-to-end recovery acceptance test suite.

Verifies:
1. Owner creates pet in real PostgreSQL database.
2. Owner claims and assigns tag using real database transactions.
3. Finder enters valid printed serial and resolves the public pet profile.
4. Finder submits scan (GPS location granted):
   - Scan persisted in PostgreSQL scan_events.
   - Owner in-dashboard notification persisted in PostgreSQL notifications.
   - Transactional notification outbox row persisted in notification_outbox.
5. Notification worker processes outbox row safely and transitions status to 'sent'.
6. Owner dashboard displays latest scan with generalized coarse area.
7. Finder submits scan with location denied:
   - Scan persisted with location_provenance='none'.
   - Notification created with location_shared=False.
   - Owner dashboard displays 'Location not shared' without falling back to stale scans.
8. Concurrency safety:
   - Multiple concurrent worker executions cannot double-process pending outbox rows
     due to PostgreSQL FOR UPDATE SKIP LOCKED row locking.
"""

import asyncio
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.modules.auth.models import User
from app.modules.email.provider import InMemoryEmailProvider
from app.modules.finder.models import ScanEvent
from app.modules.finder.schemas import FinderScanRecordRequest
from app.modules.finder.services import (
    record_finder_scan,
    resolve_finder_profile,
)
from app.modules.notifications.models import Notification, NotificationOutbox
from app.modules.notifications.services import (
    get_owner_unread_count,
    list_owner_notifications,
    process_outbox_queue,
)
from app.modules.pets.models import Pet, PetFieldVisibility
from app.modules.pets.schemas import PetCreateRequest
from app.modules.pets.services import (
    create_pet,
    get_pet_last_scan_detail,
    update_lost_mode,
)
from app.modules.sms.provider import InMemoryWhatsAppProvider, set_whatsapp_provider
from app.modules.tags.models import Tag, TagClaim
from app.modules.tags.security import compute_tag_lookup_hmac, hash_activation_pin
from app.modules.tags.services import (
    assign_tag_to_pet,
    claim_tag,
)


@pytest.fixture
def session_factory(test_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)


@pytest.fixture
def test_sms() -> InMemoryWhatsAppProvider:
    provider = InMemoryWhatsAppProvider()
    set_whatsapp_provider(provider)
    return provider


@pytest.fixture
def test_email() -> InMemoryEmailProvider:
    return InMemoryEmailProvider()


@pytest.mark.integration
class TestLiveRecoveryAcceptance:
    @pytest.mark.asyncio
    async def test_full_owner_and_finder_journey_live_db(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        test_sms: InMemoryWhatsAppProvider,
        test_email: InMemoryEmailProvider,
    ) -> None:
        """Execute full owner-and-finder lifecycle against real PostgreSQL."""
        owner_id = uuid.uuid4()
        now = datetime.now(UTC)

        # 1. Seed Owner with verified phone and acknowledged public disclosure
        async with session_factory() as db:
            owner = User(
                id=owner_id,
                email="live_owner@furever.test",
                hashed_password="live_hashed_password_123",
                status="active",
                phone_number="+919876543210",
                phone_verified_at=now,
                is_whatsapp_enabled=True,
                sms_alerts_enabled=True,
                whatsapp_alerts_enabled=True,
                public_disclosure_acknowledged_at=now,
            )
            db.add(owner)

            # Pre-stock a physical Tag
            display_serial = "FUR-8K2M4P9X7"
            raw_pin = "1234"
            tag = Tag(
                id=uuid.uuid4(),
                display_serial=display_serial,
                serial_lookup_hmac=compute_tag_lookup_hmac(display_serial),
                hmac_key_version="v1",
                activation_pin_hash=hash_activation_pin(raw_pin),
                state="in_stock",
            )
            db.add(tag)
            await db.commit()
            tag_id = tag.id

        # 2. Owner creates Pet
        pet_req = PetCreateRequest(
            name="Bella",
            species="Dog",
            breed="Golden Retriever",
            temperament="Friendly, loves treats",
            medical_information="Needs daily eye drops",
        )
        async with session_factory() as db:
            pet_resp = await create_pet(db, owner_id=owner_id, data=pet_req)
            pet_id = pet_resp.id
            assert pet_resp.name == "Bella"
            assert pet_resp.species == "dog"

        # Verify pet and visibility rows in PostgreSQL
        async with session_factory() as db:
            db_pet = await db.get(Pet, pet_id)
            assert db_pet is not None
            assert db_pet.owner_id == owner_id

            vis_rows = (
                await db.scalars(
                    select(PetFieldVisibility).where(PetFieldVisibility.pet_id == pet_id)
                )
            ).all()
            assert len(vis_rows) > 0
            # Medical info must be private by default
            med_vis = next((v for v in vis_rows if v.field_key == "medical_information"), None)
            assert med_vis is not None
            assert med_vis.is_public is False

        # 3. Owner claims the Tag with explicit disclosure acknowledgement
        async with session_factory() as db:
            claimed_tag = await claim_tag(
                db=db,
                owner_id=owner_id,
                serial=display_serial,
                pin=raw_pin,
                public_disclosure_acknowledged=True,
            )
            assert claimed_tag.id == tag_id
            assert claimed_tag.state == "claimed"

        # Verify tag_claims in PostgreSQL
        async with session_factory() as db:
            claim_rec = await db.scalar(
                select(TagClaim).where(TagClaim.tag_id == tag_id, TagClaim.claim_status == "current")
            )
            assert claim_rec is not None
            assert claim_rec.owner_user_id == owner_id

        # 4. Owner assigns Tag to Pet and sets Lost Mode
        async with session_factory() as db:
            assigned = await assign_tag_to_pet(db, owner_id=owner_id, tag_id=tag_id, pet_id=pet_id)
            assert assigned.pet_id == pet_id

            lost_pet = await update_lost_mode(
                db,
                pet_id=pet_id,
                owner_id=owner_id,
                pet_status="lost",
                lost_message="Please help! She is lost near Central Park.",
            )
            assert lost_pet.status == "lost"

        # 5. Finder enters printed serial and resolves public profile
        async with session_factory() as db:
            finder_profile = await resolve_finder_profile(db, serial=display_serial)
            assert finder_profile.pet_name == "Bella"
            assert finder_profile.species == "dog"
            assert finder_profile.status == "lost"
            assert finder_profile.lost_message == "Please help! She is lost near Central Park."
            # Medical info is private by default -> must not be exposed in public details
            assert "medical_information" not in finder_profile.public_details
            # Verified recovery contacts must be present
            assert finder_profile.primary_phone == "+919876543210"
            assert finder_profile.tel_url == "tel:+919876543210"
            assert finder_profile.whatsapp_url is not None
            assert "919876543210" in finder_profile.whatsapp_url

        # 6. Finder submits scan with GPS location consent GRANTED
        scan_req_gps = FinderScanRecordRequest(
            location_consent="granted",
            latitude=19.0760,
            longitude=72.8777,
            accuracy_meters=15.0,
        )
        async with session_factory() as db:
            gps_scan_resp = await record_finder_scan(
                db,
                serial=display_serial,
                request=scan_req_gps,
                client_ip="203.0.113.42",
                user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)",
            )
            assert gps_scan_resp.recorded is True

        # 7. Verify persistence in PostgreSQL: scan_events, notifications, notification_outbox
        async with session_factory() as db:
            # Verify scan_events row
            saved_scan = await db.scalar(
                select(ScanEvent).where(ScanEvent.pet_id == pet_id).order_by(ScanEvent.created_at.desc())
            )
            assert saved_scan is not None
            gps_scan_id = saved_scan.id
            assert saved_scan.location_provenance == "gps"
            assert saved_scan.generalized_latitude is not None
            assert saved_scan.generalized_longitude is not None
            assert saved_scan.uncertainty_radius_meters is not None
            assert saved_scan.uncertainty_radius_meters >= 5000
            # Raw IP is NOT saved in plaintext; only ip_hash
            assert saved_scan.ip_hash is not None

            # Verify in-dashboard notifications row
            saved_notif = await db.scalar(
                select(Notification).where(Notification.scan_event_id == gps_scan_id)
            )
            assert saved_notif is not None
            assert saved_notif.owner_id == owner_id
            assert saved_notif.pet_id == pet_id
            assert saved_notif.tag_id == tag_id
            assert saved_notif.is_read is False
            assert saved_notif.location_shared is True

            # Verify notification_outbox row
            saved_outbox = await db.scalar(
                select(NotificationOutbox).where(NotificationOutbox.scan_event_id == gps_scan_id)
            )
            assert saved_outbox is not None
            assert saved_outbox.status == "pending"
            assert saved_outbox.recipient == "live_owner@furever.test"
            outbox_id = saved_outbox.id

        # 8. Notification Worker processes the outbox queue (Email, SMS, WhatsApp)
        async with session_factory() as db:
            sent_count = await process_outbox_queue(db, email_provider=test_email, limit=10)
            assert sent_count == 3

        # Verify outbox state transitioned to 'sent' in PostgreSQL
        async with session_factory() as db:
            updated_outbox = await db.get(NotificationOutbox, outbox_id)
            assert updated_outbox is not None
            assert updated_outbox.status == "sent"
            assert updated_outbox.sent_at is not None
            assert len(test_email.sent_challenges) == 1
            sent_alert = next(iter(test_email.sent_challenges.values()))
            assert sent_alert["to_email"] == "live_owner@furever.test"
            assert sent_alert["pet_name"] == "Bella"

        # 9. Owner dashboard displays latest scan
        async with session_factory() as db:
            last_scan_info = await get_pet_last_scan_detail(db, pet_id=pet_id, owner_id=owner_id)
            assert last_scan_info is not None
            assert last_scan_info.scan_id == gps_scan_id
            assert last_scan_info.location_shared is True
            assert last_scan_info.location_unavailable is False
            assert last_scan_info.generalized_latitude is not None
            assert last_scan_info.uncertainty_radius_meters is not None
            assert last_scan_info.uncertainty_radius_meters >= 5000

            # In-dashboard notification check
            notifs = await list_owner_notifications(db, owner_id=owner_id)
            assert len(notifs) >= 1
            assert notifs[0].id == saved_notif.id

            unread = await get_owner_unread_count(db, owner_id=owner_id)
            assert unread.unread_count >= 1

        # 10. Finder submits scan with location DENIED
        scan_req_denied = FinderScanRecordRequest(
            location_consent="denied",
        )
        async with session_factory() as db:
            denied_resp = await record_finder_scan(
                db,
                serial=display_serial,
                request=scan_req_denied,
                client_ip="203.0.113.43",
                user_agent=None,
            )
            assert denied_resp.recorded is True

        # Verify denied scan in PostgreSQL and Owner view
        async with session_factory() as db:
            denied_scan = await db.scalar(
                select(ScanEvent).where(ScanEvent.pet_id == pet_id).order_by(ScanEvent.created_at.desc())
            )
            assert denied_scan is not None
            denied_scan_id = denied_scan.id
            assert denied_scan.location_provenance == "none"
            assert denied_scan.coarse_area == "Location not shared"
            assert denied_scan.generalized_latitude is None

            # Crucial: Owner dashboard must reflect the NEWER denied scan and NOT present older location!
            newer_last_scan = await get_pet_last_scan_detail(db, pet_id=pet_id, owner_id=owner_id)
            assert newer_last_scan is not None
            assert newer_last_scan.scan_id == denied_scan_id
            assert newer_last_scan.location_shared is False
            assert newer_last_scan.location_unavailable is True
            assert newer_last_scan.coarse_area == "Location not shared"
            assert newer_last_scan.generalized_latitude is None

    @pytest.mark.asyncio
    async def test_notification_worker_concurrency_locking(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        test_email: InMemoryEmailProvider,
    ) -> None:
        """Verify that concurrent workers do not double-process rows due to FOR UPDATE SKIP LOCKED."""
        now = datetime.now(UTC)

        # Create 5 pending outbox rows
        outbox_ids = []
        async with session_factory() as db:
            # Need valid FKs: create an active user, pet, tag, scan_event in dependency order
            user = User(id=uuid.uuid4(), email=f"user_{uuid.uuid4().hex[:8]}@test.com", hashed_password="pw", status="active")
            tag = Tag(id=uuid.uuid4(), display_serial=f"FUR-{uuid.uuid4().hex[:8].upper()}", serial_lookup_hmac=uuid.uuid4().hex, state="claimed")
            db.add(user)
            db.add(tag)
            await db.flush()

            pet = Pet(id=uuid.uuid4(), owner_id=user.id, name="Shadow", species="Dog")
            db.add(pet)
            await db.flush()

            scan = ScanEvent(id=uuid.uuid4(), tag_id=tag.id, pet_id=pet.id)
            db.add(scan)
            await db.flush()

            for i in range(5):
                out = NotificationOutbox(
                    id=uuid.uuid4(),
                    owner_id=user.id,
                    scan_event_id=scan.id,
                    tag_id=tag.id,
                    notification_type="scan_alert_email",
                    recipient=user.email,
                    payload={"pet_name": "Shadow", "serial": tag.display_serial, "scan_time": now.isoformat()},
                    status="pending",
                    next_attempt_at=now,
                )
                db.add(out)
                outbox_ids.append(out.id)
            await db.commit()

        # Run 3 concurrent worker tasks using separate database sessions
        async def worker_job() -> int:
            async with session_factory() as db:
                return await process_outbox_queue(db, email_provider=test_email, limit=10)

        results = await asyncio.gather(worker_job(), worker_job(), worker_job())
        total_processed = sum(results)

        # Exactly 5 rows processed in total across all 3 workers
        assert total_processed == 5

        # Verify all 5 rows are 'sent' in PostgreSQL with zero duplicates
        async with session_factory() as db:
            result = await db.execute(
                select(NotificationOutbox).where(NotificationOutbox.id.in_(outbox_ids))
            )
            rows = result.scalars().all()
            assert len(rows) == 5
            for row in rows:
                assert row.status == "sent"
                assert row.sent_at is not None
