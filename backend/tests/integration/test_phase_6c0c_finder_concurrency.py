"""Phase 6C-0C PostgreSQL integration tests: Finder resolution & scan concurrency hardening."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.modules.auth.models import User
from app.modules.finder.models import ScanEvent
from app.modules.finder.schemas import FinderScanRecordRequest
from app.modules.finder.services import (
    record_finder_scan,
    resolve_finder_profile,
)
from app.modules.notifications.models import Notification, NotificationOutbox
from app.modules.pets.models import Pet, PetFieldVisibility
from app.modules.pets.services import delete_pet
from app.modules.tags.models import Tag, TagAssignment, TagClaim
from app.modules.tags.security import compute_tag_lookup_hmac
from app.modules.tags.services import assign_tag_to_pet, unassign_tag_from_pet


async def _seed_finder_bundle(
    session: AsyncSession,
    *,
    owner_status: str = "active",
    pet_deleted_at: datetime | None = None,
    tag_state: str = "claimed",
    with_assignment: bool = True,
    with_medical_private: bool = False,
) -> dict:
    """Seed User, Pet, Tag, TagClaim, TagAssignment in furever_test."""
    suffix = uuid.uuid4().hex[:8]
    serial = f"PL-{suffix.upper()}"
    owner = User(
        id=uuid.uuid4(),
        email=f"finder_{suffix}@example.com",
        status=owner_status,
        phone_number="+919876543210",
        phone_verified_at=datetime.now(UTC),
        is_whatsapp_enabled=True,
        public_disclosure_acknowledged_at=datetime.now(UTC),
    )
    pet = Pet(
        id=uuid.uuid4(),
        owner_id=owner.id,
        name=f"Buddy_{suffix}",
        species="dog",
        breed="Labrador",
        medical_information="Allergic to chicken" if with_medical_private else None,
        status="lost",
        lost_message="Lost near park",
        deleted_at=pet_deleted_at,
    )
    tag = Tag(
        id=uuid.uuid4(),
        display_serial=serial,
        serial_lookup_hmac=compute_tag_lookup_hmac(serial),
        state=tag_state,
    )

    session.add(owner)
    await session.flush()
    session.add_all([pet, tag])
    await session.flush()

    if with_medical_private:
        session.add(
            PetFieldVisibility(
                id=uuid.uuid4(),
                pet_id=pet.id,
                field_key="medical_information",
                is_public=False,
            )
        )

    claim = TagClaim(
        id=uuid.uuid4(),
        tag_id=tag.id,
        owner_user_id=owner.id,
        claim_status="current",
    )
    session.add(claim)

    assignment = None
    if with_assignment:
        assignment = TagAssignment(
            id=uuid.uuid4(),
            tag_id=tag.id,
            pet_id=pet.id,
            assigned_by_user_id=owner.id,
            unassigned_at=None,
        )
        session.add(assignment)

    await session.commit()
    return {
        "owner": owner,
        "pet": pet,
        "tag": tag,
        "serial": serial,
        "claim": claim,
        "assignment": assignment,
    }


# ---------------------------------------------------------------------------
# 1. Resolution Tests
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_finder_resolution_active_and_rejected_states(
    test_engine: AsyncEngine,
) -> None:
    """Active owner resolves with scan/notification/outbox + privacy; pending_deletion/deleted/soft-deleted/unclaimed reject neutrally with 0 writes."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        b_active = await _seed_finder_bundle(db, owner_status="active", with_medical_private=True)
        b_pdel = await _seed_finder_bundle(db, owner_status="pending_deletion")
        b_del = await _seed_finder_bundle(db, owner_status="deleted")
        b_pet_del = await _seed_finder_bundle(
            db, owner_status="active", pet_deleted_at=datetime.now(UTC)
        )
        b_unclaimed = await _seed_finder_bundle(
            db, owner_status="active", tag_state="in_stock", with_assignment=False
        )

    raw_ip = "203.0.113.42"
    async with sf() as db:
        ok = await resolve_finder_profile(
            db, serial=b_active["serial"], client_ip=raw_ip, user_agent="TestUA"
        )
        assert ok.valid is True
        assert ok.scan_id is not None
        assert ok.pet_name == b_active["pet"].name
        assert "medical_information" not in ok.public_details

        # All invalid/inactive states return neutral invalid responses without writes
        for bundle in (b_pdel, b_del, b_pet_del, b_unclaimed):
            rej = await resolve_finder_profile(
                db, serial=bundle["serial"], client_ip=raw_ip
            )
            assert rej.valid is False
            assert rej.scan_id is None
            assert rej.primary_phone is None

        # Verify rejected bundles never leak owner status via differing messages among inactive/deleted
        r_pdel = await resolve_finder_profile(db, serial=b_pdel["serial"])
        r_del = await resolve_finder_profile(db, serial=b_del["serial"])
        r_pdel_pet = await resolve_finder_profile(db, serial=b_pet_del["serial"])
        assert r_pdel.message == r_del.message == r_pdel_pet.message

    async with sf() as check_db:
        scans = (await check_db.execute(select(ScanEvent))).scalars().all()
        notifs = (await check_db.execute(select(Notification))).scalars().all()
        outboxes = (await check_db.execute(select(NotificationOutbox))).scalars().all()
        assert len(scans) == 1
        assert scans[0].pet_id == b_active["pet"].id
        assert scans[0].ip_hash is not None
        assert scans[0].ip_hash != raw_ip
        assert len(notifs) == 1
        assert len(outboxes) >= 1


# ---------------------------------------------------------------------------
# 2. Scan Recording + Geocoding-Window Races + Privacy
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_scan_recording_active_and_no_stale_location_reuse_and_privacy(
    test_engine: AsyncEngine,
) -> None:
    """Valid owner can record scan with >=5km generalized GPS; subsequent denied scan never reuses stale location."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        bundle = await _seed_finder_bundle(db, owner_status="active")

    raw_lat = 47.6062
    raw_lon = -122.3321
    raw_ip = "198.51.100.77"

    async with sf() as db:
        res1 = await resolve_finder_profile(db, serial=bundle["serial"], client_ip=raw_ip)
        assert res1.valid is True
        assert res1.scan_id is not None

        with patch(
            "app.modules.finder.services.reverse_geocode_coarse_area",
            new=AsyncMock(return_value="Seattle, WA (approx. 5 km area)"),
        ):
            rec1 = await record_finder_scan(
                db,
                serial=bundle["serial"],
                request=FinderScanRecordRequest(
                    scan_id=res1.scan_id,
                    location_consent="granted",
                    latitude=raw_lat,
                    longitude=raw_lon,
                    accuracy_meters=15.0,
                ),
                client_ip=raw_ip,
                user_agent="FinderBrowser",
            )
            assert rec1.recorded is True

    # Force a fresh second scan (> 2m fallback avoided via explicit future scan / second resolve)
    async with sf() as db:
        # Backdate first scan so fallback lookup doesn't match and test denied second scan
        await db.execute(
            ScanEvent.__table__.update().values(created_at=datetime.now(UTC) - timedelta(minutes=5))
        )
        await db.commit()

        res2 = await resolve_finder_profile(db, serial=bundle["serial"], client_ip=raw_ip)
        assert res2.scan_id is not None and res2.scan_id != res1.scan_id
        rec2 = await record_finder_scan(
            db,
            serial=bundle["serial"],
            request=FinderScanRecordRequest(
                scan_id=res2.scan_id,
                location_consent="denied",
            ),
            client_ip=raw_ip,
            user_agent="FinderBrowser",
        )
        assert rec2.recorded is True

    async with sf() as check_db:
        s1 = (
            await check_db.execute(select(ScanEvent).where(ScanEvent.id == res1.scan_id))
        ).scalar_one()
        s2 = (
            await check_db.execute(select(ScanEvent).where(ScanEvent.id == res2.scan_id))
        ).scalar_one()

        # First scan: generalized >= 5km, never raw GPS or raw IP
        assert s1.location_provenance == "gps"
        assert s1.generalized_latitude != raw_lat
        assert s1.generalized_longitude != raw_lon
        assert s1.uncertainty_radius_meters is not None and s1.uncertainty_radius_meters >= 5000
        assert s1.ip_hash != raw_ip

        # Second scan: never reuses stale Seattle location from s1
        assert s2.location_provenance == "none"
        assert s2.coarse_area == "Location not shared"
        assert s2.generalized_latitude is None
        assert s2.generalized_longitude is None


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize("race_kind", ["owner_deactivated", "pet_deleted", "tag_reassigned"])
async def test_record_scan_rejects_changes_during_external_geocoding_without_holding_locks(
    test_engine: AsyncEngine,
    race_kind: str,
) -> None:
    """DB locks are NOT held during external geocoding; owner deactivation, pet soft-delete, or tag reassignment during geocoding aborts the scan."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        bundle = await _seed_finder_bundle(db, owner_status="active")
        other_pet = Pet(
            id=uuid.uuid4(),
            owner_id=bundle["owner"].id,
            name="OtherPet",
            species="cat",
        )
        db.add(other_pet)
        await db.commit()

    entered_geocode = asyncio.Event()
    release_geocode = asyncio.Event()

    async def slow_geocode(*_args, **_kwargs) -> str:
        entered_geocode.set()
        await release_geocode.wait()
        return "Seattle, WA (approx. 5 km area)"

    async def run_scan() -> None:
        async with sf() as scan_db:
            await record_finder_scan(
                scan_db,
                serial=bundle["serial"],
                request=FinderScanRecordRequest(
                    location_consent="granted",
                    latitude=47.6062,
                    longitude=-122.3321,
                ),
                client_ip="198.51.100.1",
                user_agent="TestUA",
            )

    with patch("app.modules.finder.services.reverse_geocode_coarse_area", side_effect=slow_geocode):
        scan_task = asyncio.create_task(run_scan())
        await entered_geocode.wait()

        # Verify zero DB locks are held on users during external geocoding, and apply concurrent mutation
        async with sf() as mut_db:
            locked_user = (
                await mut_db.execute(
                    select(User)
                    .where(User.id == bundle["owner"].id)
                    .with_for_update(nowait=True)
                )
            ).scalar_one()

            if race_kind == "owner_deactivated":
                locked_user.status = "pending_deletion"
                await mut_db.commit()
            elif race_kind == "pet_deleted":
                await mut_db.commit()
                # Unassign first or mark deleted directly via delete_pet after unassigning or setting deleted_at
                async with sf() as del_db:
                    p = (
                        await del_db.execute(select(Pet).where(Pet.id == bundle["pet"].id))
                    ).scalar_one()
                    p.deleted_at = datetime.now(UTC)
                    await del_db.commit()
            elif race_kind == "tag_reassigned":
                await mut_db.commit()
                async with sf() as tag_db:
                    await assign_tag_to_pet(
                        tag_db,
                        owner_id=bundle["owner"].id,
                        tag_id=bundle["tag"].id,
                        pet_id=other_pet.id,
                    )

        release_geocode.set()
        with pytest.raises(HTTPException) as exc_info:
            await scan_task
        assert exc_info.value.status_code == 404

    async with sf() as check_db:
        assert len((await check_db.execute(select(ScanEvent))).scalars().all()) == 0
        assert len((await check_db.execute(select(Notification))).scalars().all()) == 0
        assert len((await check_db.execute(select(NotificationOutbox))).scalars().all()) == 0


# ---------------------------------------------------------------------------
# 3. Concurrency Serialization, Rollback Atomicity & Lock-Order Safety
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_finder_resolution_holds_user_for_share_through_commit_and_serializes_with_deactivation(
    test_engine: AsyncEngine,
) -> None:
    """Finder resolution holds users FOR SHARE until scan/outbox commit; deactivation FOR UPDATE waits cleanly."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        bundle = await _seed_finder_bundle(db, owner_status="active")

    entered_notif = asyncio.Event()
    release_notif = asyncio.Event()

    from app.modules.finder import services as finder_services

    orig_create_notif = finder_services.create_scan_notification_and_outbox

    async def blocking_create_notif(db, **kwargs):
        entered_notif.set()
        await release_notif.wait()
        return await orig_create_notif(db, **kwargs)

    async def run_finder():
        async with sf() as f_db:
            return await resolve_finder_profile(f_db, serial=bundle["serial"], client_ip="1.2.3.4")

    with patch.object(finder_services, "create_scan_notification_and_outbox", side_effect=blocking_create_notif):
        finder_task = asyncio.create_task(run_finder())
        await entered_notif.wait()

        # Users row must be locked FOR SHARE by Finder right now
        async with sf() as probe_db:
            with pytest.raises(DBAPIError):
                await probe_db.execute(
                    select(User).where(User.id == bundle["owner"].id).with_for_update(nowait=True)
                )
            await probe_db.rollback()

        deact_committed = asyncio.Event()

        async def run_deactivation():
            async with sf() as d_db:
                u = (
                    await d_db.execute(
                        select(User).where(User.id == bundle["owner"].id).with_for_update()
                    )
                ).scalar_one()
                u.status = "pending_deletion"
                await d_db.execute(
                    NotificationOutbox.__table__.update()
                    .where(
                        NotificationOutbox.owner_id == bundle["owner"].id,
                        NotificationOutbox.status.in_(["pending", "processing"]),
                    )
                    .values(status="cancelled", recipient="[redacted]", payload={})
                )
                await d_db.commit()
                deact_committed.set()

        deact_task = asyncio.create_task(run_deactivation())
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(deact_committed.wait(), timeout=0.2)

        release_notif.set()
        res = await finder_task
        await deact_task

        assert res.valid is True
        assert res.scan_id is not None
        assert deact_committed.is_set()

    # Deactivation committed AFTER Finder -> Finder's outbox was cancelled, and new resolution rejects
    async with sf() as check_db:
        outbox = (await check_db.execute(select(NotificationOutbox))).scalar_one()
        assert outbox.status == "cancelled"

        after_res = await resolve_finder_profile(check_db, serial=bundle["serial"])
        assert after_res.valid is False
        assert after_res.scan_id is None


@pytest.mark.integration
@pytest.mark.asyncio
async def test_finder_rollback_on_notification_failure_leaves_zero_partial_rows(
    test_engine: AsyncEngine,
) -> None:
    """If create_scan_notification_and_outbox raises mid-transaction, ScanEvent rolls back atomically."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        bundle = await _seed_finder_bundle(db, owner_status="active")

    with patch(
        "app.modules.finder.services.create_scan_notification_and_outbox",
        side_effect=RuntimeError("simulated notification db failure"),
    ):
        async with sf() as db:
            with pytest.raises(RuntimeError, match="simulated notification db failure"):
                await resolve_finder_profile(db, serial=bundle["serial"], client_ip="1.2.3.4")

    async with sf() as check_db:
        assert len((await check_db.execute(select(ScanEvent))).scalars().all()) == 0
        assert len((await check_db.execute(select(Notification))).scalars().all()) == 0
        assert len((await check_db.execute(select(NotificationOutbox))).scalars().all()) == 0


@pytest.mark.integration
@pytest.mark.asyncio
async def test_concurrent_finder_pet_deletion_and_tag_unassign_no_deadlock(
    test_engine: AsyncEngine,
) -> None:
    """Concurrent Finder resolutions + tag unassign + pet deletion complete cleanly without deadlocks."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        bundle = await _seed_finder_bundle(db, owner_status="active")

    async def finder_call():
        async with sf() as f_db:
            return await resolve_finder_profile(f_db, serial=bundle["serial"])

    async def unassign_then_delete():
        async with sf() as t_db:
            await unassign_tag_from_pet(
                t_db, owner_id=bundle["owner"].id, tag_id=bundle["tag"].id
            )
            await delete_pet(t_db, pet_id=bundle["pet"].id, owner_id=bundle["owner"].id)

    results = await asyncio.gather(
        finder_call(),
        unassign_then_delete(),
        finder_call(),
    )
    # No exceptions or deadlocks; post-deletion lookup strictly rejects
    async with sf() as check_db:
        post = await resolve_finder_profile(check_db, serial=bundle["serial"])
        assert post.valid is False
        assert isinstance(results[0].valid, bool)
