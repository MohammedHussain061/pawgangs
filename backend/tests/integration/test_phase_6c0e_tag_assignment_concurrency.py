"""Phase 6C-0E PostgreSQL integration tests: Tag assignment & service-layer concurrency hardening."""

import asyncio
import uuid
from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.modules.auth.models import User
from app.modules.auth.security import require_active_owner
from app.modules.finder.schemas import FinderScanRecordRequest
from app.modules.finder.services import (
    record_finder_scan,
    resolve_finder_profile,
)
from app.modules.notifications.models import Notification, NotificationOutbox
from app.modules.pets.models import Pet
from app.modules.pets.schemas import PetCreateRequest, PetUpdateRequest
from app.modules.pets.services import (
    create_pet,
    delete_pet,
    update_lost_mode,
    update_pet,
)
from app.modules.tags.models import Tag, TagAssignment, TagClaim
from app.modules.tags.security import (
    compute_tag_lookup_hmac,
    generate_tag_serial,
    hash_activation_pin,
)
from app.modules.tags.services import (
    assign_tag_to_pet,
    claim_tag,
    unassign_tag_from_pet,
)


async def _seed_user(
    session: AsyncSession,
    *,
    status: str = "active",
    phone_verified: bool = True,
    public_disclosure: bool = True,
) -> User:
    suffix = uuid.uuid4().hex[:8]
    user = User(
        id=uuid.uuid4(),
        email=f"owner_{suffix}@example.com",
        status=status,
        phone_number="+919876543210" if phone_verified else None,
        phone_verified_at=datetime.now(UTC) if phone_verified else None,
        is_whatsapp_enabled=True,
        public_disclosure_acknowledged_at=datetime.now(UTC) if public_disclosure else None,
    )
    session.add(user)
    await session.commit()
    return user


async def _seed_pet(
    session: AsyncSession,
    owner_id: uuid.UUID,
    *,
    name: str | None = None,
    status: str = "normal",
    deleted_at: datetime | None = None,
) -> Pet:
    suffix = uuid.uuid4().hex[:6]
    pet = Pet(
        id=uuid.uuid4(),
        owner_id=owner_id,
        name=name or f"Pet_{suffix}",
        species="dog",
        breed="Beagle",
        status=status,
        deleted_at=deleted_at,
    )
    session.add(pet)
    await session.commit()
    return pet


async def _seed_unclaimed_tag(
    session: AsyncSession,
    *,
    pin: str = "4821",
) -> tuple[Tag, str]:
    serial = generate_tag_serial()
    tag = Tag(
        id=uuid.uuid4(),
        display_serial=serial,
        serial_lookup_hmac=compute_tag_lookup_hmac(serial),
        activation_pin_hash=hash_activation_pin(pin),
        state="in_stock",
        failed_pin_attempts=0,
    )
    session.add(tag)
    await session.commit()
    return tag, serial


async def _seed_claimed_tag(
    session: AsyncSession,
    owner_id: uuid.UUID,
    *,
    pet_id: uuid.UUID | None = None,
) -> tuple[Tag, str, TagClaim, TagAssignment | None]:
    serial = generate_tag_serial()
    tag = Tag(
        id=uuid.uuid4(),
        display_serial=serial,
        serial_lookup_hmac=compute_tag_lookup_hmac(serial),
        activation_pin_hash=hash_activation_pin("4821"),
        state="claimed",
        failed_pin_attempts=0,
        pin_consumed_at=datetime.now(UTC),
    )
    claim = TagClaim(
        id=uuid.uuid4(),
        tag_id=tag.id,
        owner_user_id=owner_id,
        claim_status="current",
    )
    session.add(tag)
    await session.flush()
    session.add(claim)

    assignment: TagAssignment | None = None
    if pet_id is not None:
        assignment = TagAssignment(
            id=uuid.uuid4(),
            tag_id=tag.id,
            pet_id=pet_id,
            assigned_by_user_id=owner_id,
            unassigned_at=None,
        )
        session.add(assignment)

    await session.commit()
    return tag, serial, claim, assignment


# ---------------------------------------------------------------------------
# 1. Service-Layer Active-Owner Enforcement (Direct Service Calls, No HTTP)
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_require_active_owner_enforces_missing_and_inactive_states(
    test_engine: AsyncEngine,
) -> None:
    """require_active_owner returns active User and raises 404/403 directly without FastAPI."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        active_u = await _seed_user(db, status="active")
        pdel_u = await _seed_user(db, status="pending_deletion")
        del_u = await _seed_user(db, status="deleted")
        susp_u = await _seed_user(db, status="suspended")

    async with sf() as db:
        resolved = await require_active_owner(db, active_u.id)
        assert resolved.id == active_u.id

        with pytest.raises(HTTPException) as exc_404:
            await require_active_owner(db, uuid.uuid4())
        assert exc_404.value.status_code == 404

        for bad_user in (pdel_u, del_u, susp_u):
            with pytest.raises(HTTPException) as exc_403:
                await require_active_owner(db, bad_user.id)
            assert exc_403.value.status_code == 403


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize("inactive_status", ["pending_deletion", "deleted", "suspended"])
async def test_direct_pet_and_tag_services_reject_inactive_and_missing_owners(
    test_engine: AsyncEngine,
    inactive_status: str,
) -> None:
    """All 7 lifecycle services reject inactive/missing owners directly without FastAPI dependencies."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        owner = await _seed_user(db, status="active")
        pet = await _seed_pet(db, owner.id, name="OriginalName")
        unclaimed_tag, unclaimed_serial = await _seed_unclaimed_tag(db, pin="1234")
        claimed_tag_unassigned, _, _, _ = await _seed_claimed_tag(db, owner.id, pet_id=None)
        claimed_tag_assigned, _, _, _ = await _seed_claimed_tag(db, owner.id, pet_id=pet.id)

        # Transition owner out of active directly in DB (bypassing HTTP)
        u_row = (await db.execute(select(User).where(User.id == owner.id))).scalar_one()
        u_row.status = inactive_status
        await db.commit()

    # Every one of the 7 services must fail with 403 for inactive owner
    async with sf() as db:
        with pytest.raises(HTTPException) as e1:
            await create_pet(db, owner_id=owner.id, data=PetCreateRequest(name="NewPet", species="dog"))
        assert e1.value.status_code == 403
        await db.rollback()

        with pytest.raises(HTTPException) as e2:
            await update_pet(
                db, pet_id=pet.id, owner_id=owner.id, data=PetUpdateRequest(name="HackedName")
            )
        assert e2.value.status_code == 403
        await db.rollback()

        with pytest.raises(HTTPException) as e3:
            await update_lost_mode(
                db, pet_id=pet.id, owner_id=owner.id, pet_status="lost", lost_message="Lost"
            )
        assert e3.value.status_code == 403
        await db.rollback()

        with pytest.raises(HTTPException) as e4:
            await delete_pet(db, pet_id=pet.id, owner_id=owner.id)
        assert e4.value.status_code == 403
        await db.rollback()

        with pytest.raises(HTTPException) as e5:
            await claim_tag(
                db,
                owner_id=owner.id,
                serial=unclaimed_serial,
                pin="1234",
                public_disclosure_acknowledged=True,
            )
        assert e5.value.status_code == 403
        await db.rollback()

        with pytest.raises(HTTPException) as e6:
            await assign_tag_to_pet(
                db, owner_id=owner.id, tag_id=claimed_tag_unassigned.id, pet_id=pet.id
            )
        assert e6.value.status_code == 403
        await db.rollback()

        with pytest.raises(HTTPException) as e7:
            await unassign_tag_from_pet(db, owner_id=owner.id, tag_id=claimed_tag_assigned.id)
        assert e7.value.status_code == 403
        await db.rollback()

    # Verify zero mutations occurred
    async with sf() as check_db:
        pets = (await check_db.execute(select(Pet).where(Pet.owner_id == owner.id))).scalars().all()
        assert len(pets) == 1
        assert pets[0].name == "OriginalName"
        assert pets[0].status == "normal"
        assert pets[0].deleted_at is None

        t_unclaimed = (
            await check_db.execute(select(Tag).where(Tag.id == unclaimed_tag.id))
        ).scalar_one()
        assert t_unclaimed.state == "in_stock"

        active_assigns = (
            await check_db.execute(
                select(TagAssignment).where(
                    TagAssignment.tag_id == claimed_tag_assigned.id,
                    TagAssignment.unassigned_at.is_(None),
                )
            )
        ).scalars().all()
        assert len(active_assigns) == 1

    # Also verify missing owner_id raises 404 directly on services
    missing_owner_id = uuid.uuid4()
    async with sf() as db:
        with pytest.raises(HTTPException) as m_exc:
            await create_pet(db, owner_id=missing_owner_id, data=PetCreateRequest(name="Ghost", species="cat"))
        assert m_exc.value.status_code == 404


# ---------------------------------------------------------------------------
# 2. Partial Unique Index Constraints (Migration 017)
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_partial_unique_indexes_enforce_single_active_assignment_and_current_claim(
    test_engine: AsyncEngine,
) -> None:
    """Partial unique indexes block duplicate active assignments / current claims but allow history."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        owner = await _seed_user(db)
        pet1 = await _seed_pet(db, owner.id, name="Pet1")
        pet2 = await _seed_pet(db, owner.id, name="Pet2")
        tag, _, _, _ = await _seed_claimed_tag(db, owner.id, pet_id=pet1.id)

    # Historical unassigned assignments are permitted alongside one active assignment
    async with sf() as db:
        hist1 = TagAssignment(
            id=uuid.uuid4(),
            tag_id=tag.id,
            pet_id=pet2.id,
            assigned_by_user_id=owner.id,
            unassigned_at=datetime.now(UTC),
        )
        hist2 = TagAssignment(
            id=uuid.uuid4(),
            tag_id=tag.id,
            pet_id=pet2.id,
            assigned_by_user_id=owner.id,
            unassigned_at=datetime.now(UTC),
        )
        db.add_all([hist1, hist2])
        await db.commit()

    # Second active assignment (unassigned_at IS NULL) must raise IntegrityError
    async with sf() as db:
        dup_active = TagAssignment(
            id=uuid.uuid4(),
            tag_id=tag.id,
            pet_id=pet2.id,
            assigned_by_user_id=owner.id,
            unassigned_at=None,
        )
        db.add(dup_active)
        with pytest.raises(IntegrityError):
            await db.commit()
        await db.rollback()

    # Historical non-current claims are permitted alongside one current claim
    async with sf() as db:
        rel1 = TagClaim(
            id=uuid.uuid4(),
            tag_id=tag.id,
            owner_user_id=owner.id,
            claim_status="released",
            released_at=datetime.now(UTC),
        )
        rel2 = TagClaim(
            id=uuid.uuid4(),
            tag_id=tag.id,
            owner_user_id=owner.id,
            claim_status="transferred",
            released_at=datetime.now(UTC),
        )
        db.add_all([rel1, rel2])
        await db.commit()

    # Second current claim on the same tag must raise IntegrityError
    async with sf() as db:
        dup_claim = TagClaim(
            id=uuid.uuid4(),
            tag_id=tag.id,
            owner_user_id=owner.id,
            claim_status="current",
        )
        db.add(dup_claim)
        with pytest.raises(IntegrityError):
            await db.commit()
        await db.rollback()


# ---------------------------------------------------------------------------
# 3. Concurrent Tag Assignment & Claim Serialization
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_concurrent_assign_tag_to_different_pets_serializes_with_single_active_row(
    test_engine: AsyncEngine,
) -> None:
    """Two concurrent assign_tag_to_pet() calls serialize cleanly and leave exactly one active assignment."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        owner = await _seed_user(db)
        pet1 = await _seed_pet(db, owner.id, name="PetOne")
        pet2 = await _seed_pet(db, owner.id, name="PetTwo")
        tag, _, _, _ = await _seed_claimed_tag(db, owner.id, pet_id=None)

    async def assign_to(target_pet_id: uuid.UUID) -> TagAssignment:
        async with sf() as s:
            return await assign_tag_to_pet(
                s, owner_id=owner.id, tag_id=tag.id, pet_id=target_pet_id
            )

    res1, res2 = await asyncio.gather(assign_to(pet1.id), assign_to(pet2.id))
    assert res1.tag_id == tag.id
    assert res2.tag_id == tag.id

    async with sf() as check_db:
        active = (
            await check_db.execute(
                select(TagAssignment).where(
                    TagAssignment.tag_id == tag.id,
                    TagAssignment.unassigned_at.is_(None),
                )
            )
        ).scalars().all()
        assert len(active) == 1
        assert active[0].pet_id in {pet1.id, pet2.id}

        all_assigns = (
            await check_db.execute(select(TagAssignment).where(TagAssignment.tag_id == tag.id))
        ).scalars().all()
        assert len(all_assigns) == 2


@pytest.mark.integration
@pytest.mark.asyncio
async def test_concurrent_claim_tag_serializes_with_one_winner_and_one_rejection(
    test_engine: AsyncEngine,
) -> None:
    """Two concurrent claim_tag() calls serialize via Tag FOR UPDATE: 1 succeeds, 1 gets 400, 1 current claim."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        owner1 = await _seed_user(db)
        owner2 = await _seed_user(db)
        tag, serial = await _seed_unclaimed_tag(db, pin="7391")

    async def try_claim(owner_id: uuid.UUID) -> tuple[str, int | None]:
        async with sf() as s:
            try:
                await claim_tag(
                    s,
                    owner_id=owner_id,
                    serial=serial,
                    pin="7391",
                    public_disclosure_acknowledged=True,
                )
                return ("ok", None)
            except HTTPException as exc:
                await s.rollback()
                return ("err", exc.status_code)

    r1, r2 = await asyncio.gather(try_claim(owner1.id), try_claim(owner2.id))
    statuses = sorted([r1, r2], key=lambda item: item[0])
    assert statuses[0] == ("err", 400)
    assert statuses[1] == ("ok", None)

    async with sf() as check_db:
        claims = (
            await check_db.execute(
                select(TagClaim).where(
                    TagClaim.tag_id == tag.id,
                    TagClaim.claim_status == "current",
                )
            )
        ).scalars().all()
        assert len(claims) == 1
        t_row = (await check_db.execute(select(Tag).where(Tag.id == tag.id))).scalar_one()
        assert t_row.state == "claimed"


# ---------------------------------------------------------------------------
# 4. Finder Row Locking vs Tag Mutation & Pet Deletion Serialization
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_finder_holds_tag_assignment_for_share_blocking_concurrent_unassign_through_commit(
    test_engine: AsyncEngine,
) -> None:
    """resolve_finder_profile locks active TagAssignment FOR SHARE through commit, serializing unassign_tag_from_pet."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        owner = await _seed_user(db)
        pet = await _seed_pet(db, owner.id, name="Buddy", status="lost")
        tag, serial, _, assignment = await _seed_claimed_tag(db, owner.id, pet_id=pet.id)
        assert assignment is not None

    entered_notif = asyncio.Event()
    release_notif = asyncio.Event()

    from app.modules.finder import services as finder_services

    orig_create_notif = finder_services.create_scan_notification_and_outbox

    async def blocking_notif(db_sess: AsyncSession, **kwargs: object):
        entered_notif.set()
        await release_notif.wait()
        return await orig_create_notif(db_sess, **kwargs)

    async def run_finder():
        async with sf() as f_db:
            return await resolve_finder_profile(f_db, serial=serial, client_ip="203.0.113.10")

    with patch.object(finder_services, "create_scan_notification_and_outbox", side_effect=blocking_notif):
        finder_task = asyncio.create_task(run_finder())
        await entered_notif.wait()

        # Verify TagAssignment row itself is locked FOR SHARE right now (nowait FOR UPDATE fails)
        async with sf() as probe_db:
            with pytest.raises(DBAPIError):
                await probe_db.execute(
                    select(TagAssignment)
                    .where(TagAssignment.id == assignment.id)
                    .with_for_update(nowait=True)
                )
            await probe_db.rollback()

        unassign_done = asyncio.Event()

        async def run_unassign() -> None:
            async with sf() as u_db:
                await unassign_tag_from_pet(u_db, owner_id=owner.id, tag_id=tag.id)
                unassign_done.set()

        unassign_task = asyncio.create_task(run_unassign())
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(unassign_done.wait(), timeout=0.2)

        release_notif.set()
        res = await finder_task
        await unassign_task

        assert res.valid is True
        assert res.scan_id is not None
        assert unassign_done.is_set()

    # Post-unassign Finder lookup returns invalid
    async with sf() as check_db:
        after = await resolve_finder_profile(check_db, serial=serial)
        assert after.valid is False
        assert after.scan_id is None


@pytest.mark.integration
@pytest.mark.asyncio
async def test_concurrent_record_finder_scan_and_reassign_serialize_cleanly(
    test_engine: AsyncEngine,
) -> None:
    """Concurrent record_finder_scan() + assign_tag_to_pet() serialize cleanly without stale scan attribution."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        owner = await _seed_user(db)
        pet1 = await _seed_pet(db, owner.id, name="PetOne", status="lost")
        pet2 = await _seed_pet(db, owner.id, name="PetTwo", status="lost")
        tag, serial, _, _ = await _seed_claimed_tag(db, owner.id, pet_id=pet1.id)

    async def run_scan() -> tuple[str, int | None]:
        async with sf() as s_db:
            try:
                res = await record_finder_scan(
                    s_db,
                    serial=serial,
                    request=FinderScanRecordRequest(location_consent="denied"),
                    client_ip="198.51.100.20",
                    user_agent="ScanTest",
                )
                return ("ok", 200 if res.recorded else 500)
            except HTTPException as exc:
                await s_db.rollback()
                return ("err", exc.status_code)

    async def run_reassign() -> str:
        async with sf() as a_db:
            await assign_tag_to_pet(a_db, owner_id=owner.id, tag_id=tag.id, pet_id=pet2.id)
            return "reassigned"

    scan_res, reassign_res = await asyncio.gather(run_scan(), run_reassign())
    # Either scan wins before reassign commits (200) or post-lock revalidation detects
    # the concurrent reassignment and safely rejects (404) without stale attribution.
    assert scan_res in {("ok", 200), ("err", 404)}
    assert reassign_res == "reassigned"

    async with sf() as check_db:
        active = (
            await check_db.execute(
                select(TagAssignment).where(
                    TagAssignment.tag_id == tag.id,
                    TagAssignment.unassigned_at.is_(None),
                )
            )
        ).scalars().all()
        assert len(active) == 1
        assert active[0].pet_id == pet2.id


@pytest.mark.integration
@pytest.mark.asyncio
async def test_concurrent_delete_pet_and_assign_tag_serialize_without_deadlock(
    test_engine: AsyncEngine,
) -> None:
    """Concurrent delete_pet() and assign_tag_to_pet() follow users->pets lock order with zero deadlocks."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        owner = await _seed_user(db)
        pet = await _seed_pet(db, owner.id, name="TargetPet")
        tag, _, _, _ = await _seed_claimed_tag(db, owner.id, pet_id=None)

    async def try_delete() -> tuple[str, int | None]:
        async with sf() as d_db:
            try:
                await delete_pet(d_db, pet_id=pet.id, owner_id=owner.id)
                return ("deleted", None)
            except HTTPException as exc:
                await d_db.rollback()
                return ("err", exc.status_code)

    async def try_assign() -> tuple[str, int | None]:
        async with sf() as a_db:
            try:
                await assign_tag_to_pet(a_db, owner_id=owner.id, tag_id=tag.id, pet_id=pet.id)
                return ("assigned", None)
            except HTTPException as exc:
                await a_db.rollback()
                return ("err", exc.status_code)

    del_res, assign_res = await asyncio.gather(try_delete(), try_assign())

    # Either delete won (assign got 404) OR assign won (delete got 409)
    assert {del_res[0], assign_res[0]} == {"deleted", "err"} or {del_res[0], assign_res[0]} == {"err", "assigned"}
    if del_res == ("deleted", None):
        assert assign_res == ("err", 404)
    else:
        assert assign_res == ("assigned", None)
        assert del_res == ("err", 409)

    async with sf() as check_db:
        pet_row = (await check_db.execute(select(Pet).where(Pet.id == pet.id))).scalar_one()
        active_assigns = (
            await check_db.execute(
                select(TagAssignment).where(
                    TagAssignment.pet_id == pet.id,
                    TagAssignment.unassigned_at.is_(None),
                )
            )
        ).scalars().all()
        # Invariant: never both deleted_at IS NOT NULL and active assignment
        assert not (pet_row.deleted_at is not None and len(active_assigns) > 0)


# ---------------------------------------------------------------------------
# 5. Account Deactivation (users FOR UPDATE) Serialization & Rollback Atomicity
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_account_deactivation_for_update_blocks_and_rejects_direct_services(
    test_engine: AsyncEngine,
) -> None:
    """Account deactivation holding users FOR UPDATE blocks assign_tag_to_pet until commit, then service rejects 403."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        owner = await _seed_user(db, status="active")
        pet = await _seed_pet(db, owner.id, name="DeactPet")
        tag, _, _, _ = await _seed_claimed_tag(db, owner.id, pet_id=None)

    deact_locked = asyncio.Event()
    release_deact = asyncio.Event()

    async def hold_deactivation() -> None:
        async with sf() as d_db:
            u = (
                await d_db.execute(select(User).where(User.id == owner.id).with_for_update())
            ).scalar_one()
            deact_locked.set()
            await release_deact.wait()
            u.status = "pending_deletion"
            await d_db.commit()

    deact_task = asyncio.create_task(hold_deactivation())
    await deact_locked.wait()

    assign_finished = asyncio.Event()
    assign_status: dict[str, int | None] = {"code": None}

    async def try_assign() -> None:
        async with sf() as a_db:
            try:
                await assign_tag_to_pet(a_db, owner_id=owner.id, tag_id=tag.id, pet_id=pet.id)
                assign_status["code"] = 200
            except HTTPException as exc:
                await a_db.rollback()
                assign_status["code"] = exc.status_code
            finally:
                assign_finished.set()

    assign_task = asyncio.create_task(try_assign())
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(assign_finished.wait(), timeout=0.2)

    release_deact.set()
    await deact_task
    await assign_task

    assert assign_status["code"] == 403

    async with sf() as check_db:
        active = (
            await check_db.execute(
                select(TagAssignment).where(
                    TagAssignment.tag_id == tag.id,
                    TagAssignment.unassigned_at.is_(None),
                )
            )
        ).scalars().all()
        assert len(active) == 0


@pytest.mark.integration
@pytest.mark.asyncio
async def test_tag_claim_and_assignment_rollback_atomicity_on_commit_failure(
    test_engine: AsyncEngine,
) -> None:
    """Mid-transaction failure before commit leaves zero partial TagClaim, Tag.state, or TagAssignment writes."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        owner = await _seed_user(db)
        pet1 = await _seed_pet(db, owner.id, name="RollbackPet1")
        pet2 = await _seed_pet(db, owner.id, name="RollbackPet2")
        unclaimed_tag, unclaimed_serial = await _seed_unclaimed_tag(db, pin="5555")
        claimed_tag, _, _, orig_assign = await _seed_claimed_tag(db, owner.id, pet_id=pet1.id)
        assert orig_assign is not None

    # 1. Fail commit on claim_tag -> tag stays in_stock with 0 TagClaim rows
    async with sf() as db:
        with patch.object(db, "commit", side_effect=RuntimeError("simulated commit failure")):
            with pytest.raises(RuntimeError, match="simulated commit failure"):
                await claim_tag(
                    db,
                    owner_id=owner.id,
                    serial=unclaimed_serial,
                    pin="5555",
                    public_disclosure_acknowledged=True,
                )
            await db.rollback()

    async with sf() as check_db:
        t_row = (await check_db.execute(select(Tag).where(Tag.id == unclaimed_tag.id))).scalar_one()
        assert t_row.state == "in_stock"
        claims = (
            await check_db.execute(select(TagClaim).where(TagClaim.tag_id == unclaimed_tag.id))
        ).scalars().all()
        assert len(claims) == 0

    # 2. Fail commit on assign_tag_to_pet (reassignment) -> original assignment to pet1 remains active and alone
    async with sf() as db:
        with patch.object(db, "commit", side_effect=RuntimeError("simulated assign commit failure")):
            with pytest.raises(RuntimeError, match="simulated assign commit failure"):
                await assign_tag_to_pet(db, owner_id=owner.id, tag_id=claimed_tag.id, pet_id=pet2.id)
            await db.rollback()

    async with sf() as check_db:
        assigns = (
            await check_db.execute(select(TagAssignment).where(TagAssignment.tag_id == claimed_tag.id))
        ).scalars().all()
        assert len(assigns) == 1
        assert assigns[0].pet_id == pet1.id
        assert assigns[0].unassigned_at is None
        assert len((await check_db.execute(select(Notification))).scalars().all()) == 0
        assert len((await check_db.execute(select(NotificationOutbox))).scalars().all()) == 0
