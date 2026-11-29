"""Integration tests for DELETE /api/v1/pets/{pet_id} and data/tag lifecycle safeguards."""

import uuid
from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.main import app
from app.modules.auth.models import User
from app.modules.auth.security import create_access_token
from app.modules.finder.models import ScanEvent
from app.modules.notifications.models import Notification
from app.modules.pets.models import Pet
from app.modules.pets.services import delete_pet
from app.modules.tags.models import Tag, TagAssignment, TagClaim
from app.modules.tags.security import compute_tag_lookup_hmac, hash_activation_pin


@pytest.fixture
async def db_session(test_engine):
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        yield session


async def _create_owner(db_session: AsyncSession, prefix: str) -> tuple[User, dict[str, str]]:
    user = User(
        id=uuid.uuid4(),
        email=f"{prefix}_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password="hashed_pw_test",
        status="active",
        email_verified_at=datetime.now(UTC),
        phone_number="+919876543210",
        phone_verified_at=datetime.now(UTC),
        public_disclosure_acknowledged_at=datetime.now(UTC),
    )
    db_session.add(user)
    await db_session.commit()
    token = create_access_token(user_id=user.id, sid=uuid.uuid4())
    return user, {"Authorization": f"Bearer {token}"}


async def _create_pet(db_session: AsyncSession, owner_id: uuid.UUID, name: str = "Bruno") -> Pet:
    pet = Pet(
        id=uuid.uuid4(),
        owner_id=owner_id,
        name=name,
        species="dog",
        breed="Golden Retriever",
        status="lost",
        lost_message="Please call if found",
    )
    db_session.add(pet)
    await db_session.commit()
    return pet


def test_openapi_pet_delete_documented():
    """Verify DELETE /api/v1/pets/{pet_id} is documented in OpenAPI."""
    schema = app.openapi()
    path_item = schema["paths"].get("/api/v1/pets/{pet_id}")
    assert path_item is not None
    assert "delete" in path_item
    responses = path_item["delete"]["responses"]
    assert "204" in responses
    assert "404" in responses
    assert "409" in responses


@pytest.mark.asyncio
async def test_delete_pet_unauthenticated_returns_401():
    """Unauthenticated DELETE request must return 401."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.delete(f"/api/v1/pets/{uuid.uuid4()}")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_delete_pet_success_and_repeated_deletion(db_session: AsyncSession):
    """Owner can delete own pet (204); deleted pet is hidden and repeated delete returns 404."""
    owner, headers = await _create_owner(db_session, "del_ok")
    pet = await _create_pet(db_session, owner.id, name="Milo")
    pet_id = pet.id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r1 = await ac.delete(f"/api/v1/pets/{pet_id}", headers=headers)
        assert r1.status_code == 204

        # Excluded from list and detail
        list_resp = await ac.get("/api/v1/pets", headers=headers)
        assert list_resp.status_code == 200
        assert all(p["id"] != str(pet_id) for p in list_resp.json())

        get_resp = await ac.get(f"/api/v1/pets/{pet_id}", headers=headers)
        assert get_resp.status_code == 404

        # Repeated deletion returns 404
        r2 = await ac.delete(f"/api/v1/pets/{pet_id}", headers=headers)
        assert r2.status_code == 404


@pytest.mark.asyncio
async def test_delete_pet_idor_and_nonexistent(db_session: AsyncSession):
    """Cannot delete another user's pet or a nonexistent pet (both return 404)."""
    owner_a, headers_a = await _create_owner(db_session, "idor_a")
    _, headers_b = await _create_owner(db_session, "idor_b")
    pet = await _create_pet(db_session, owner_a.id, name="Coco")
    pet_id = pet.id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        cross_resp = await ac.delete(f"/api/v1/pets/{pet_id}", headers=headers_b)
        assert cross_resp.status_code == 404

        missing_resp = await ac.delete(f"/api/v1/pets/{uuid.uuid4()}", headers=headers_a)
        assert missing_resp.status_code == 404

        # Verify Owner A's pet is still intact
        ok_resp = await ac.get(f"/api/v1/pets/{pet_id}", headers=headers_a)
        assert ok_resp.status_code == 200
        assert ok_resp.json()["name"] == "Coco"


@pytest.mark.asyncio
async def test_delete_pet_blocked_by_active_tag_then_allowed_after_unassign(db_session: AsyncSession):
    """Deleting a pet with an active tag returns 409; unassigning allows deletion while keeping tag claimed."""
    owner, headers = await _create_owner(db_session, "tag_guard")
    pet = await _create_pet(db_session, owner.id, name="Luna")
    serial = f"PL-{uuid.uuid4().hex[:6].upper()}"

    tag = Tag(
        id=uuid.uuid4(),
        serial_lookup_hmac=compute_tag_lookup_hmac(serial),
        display_serial=serial,
        activation_pin_hash=hash_activation_pin("123456"),
        state="claimed",
        pin_consumed_at=datetime.now(UTC),
    )
    db_session.add(tag)
    await db_session.flush()

    claim = TagClaim(
        id=uuid.uuid4(),
        tag_id=tag.id,
        owner_user_id=owner.id,
        claim_status="current",
    )
    assignment = TagAssignment(
        id=uuid.uuid4(),
        tag_id=tag.id,
        pet_id=pet.id,
        assigned_by_user_id=owner.id,
    )
    db_session.add_all([claim, assignment])
    await db_session.commit()

    tag_id = tag.id
    pet_id = pet.id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Active assignment blocks deletion with 409 Conflict
        conflict_resp = await ac.delete(f"/api/v1/pets/{pet_id}", headers=headers)
        assert conflict_resp.status_code == 409

        # 2. Unassign tag using approved tag lifecycle endpoint
        unassign_resp = await ac.delete(f"/api/v1/tags/{tag_id}/assignments/current", headers=headers)
        assert unassign_resp.status_code == 200

        # 3. Now pet deletion succeeds
        del_resp = await ac.delete(f"/api/v1/pets/{pet_id}", headers=headers)
        assert del_resp.status_code == 204

        # 4. Tag remains claimed by owner and unassigned (never silently released)
        tags_resp = await ac.get("/api/v1/tags", headers=headers)
        assert tags_resp.status_code == 200
        tags_list = tags_resp.json()
        assert len(tags_list) == 1
        assert tags_list[0]["state"] == "claimed"
        assert tags_list[0]["assigned_pet_id"] is None


@pytest.mark.asyncio
async def test_delete_pet_preserves_historical_scans_and_notifications(db_session: AsyncSession):
    """Historical scan events and notifications must survive pet deletion."""
    owner, headers = await _create_owner(db_session, "hist_keep")
    pet = await _create_pet(db_session, owner.id, name="Rocky")
    serial = f"PL-{uuid.uuid4().hex[:6].upper()}"

    tag = Tag(
        id=uuid.uuid4(),
        serial_lookup_hmac=compute_tag_lookup_hmac(serial),
        display_serial=serial,
        state="claimed",
    )
    db_session.add(tag)
    await db_session.flush()

    scan = ScanEvent(
        id=uuid.uuid4(),
        tag_id=tag.id,
        pet_id=pet.id,
        location_provenance="none",
        coarse_area="Location not shared",
        location_consent_status="not_requested",
    )
    db_session.add(scan)
    await db_session.flush()

    notif = Notification(
        id=uuid.uuid4(),
        owner_id=owner.id,
        pet_id=pet.id,
        tag_id=tag.id,
        scan_event_id=scan.id,
        title="Tag Scanned: Rocky",
        message="Someone checked Rocky's tag.",
    )
    db_session.add(notif)
    await db_session.commit()

    pet_id = pet.id
    scan_id = scan.id
    notif_id = notif.id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        del_resp = await ac.delete(f"/api/v1/pets/{pet_id}", headers=headers)
        assert del_resp.status_code == 204

        scans_resp = await ac.get("/api/v1/scans", headers=headers)
        assert scans_resp.status_code == 200
        assert any(s["id"] == str(scan_id) for s in scans_resp.json())

        notifs_resp = await ac.get("/api/v1/notifications", headers=headers)
        assert notifs_resp.status_code == 200
        assert any(n["id"] == str(notif_id) for n in notifs_resp.json())


@pytest.mark.asyncio
async def test_delete_pet_rolls_back_on_commit_failure(db_session: AsyncSession):
    """If commit fails during deletion, transaction rolls back cleanly and pet remains active."""
    owner, _ = await _create_owner(db_session, "rollback_test")
    pet = await _create_pet(db_session, owner.id, name="Max")
    pet_id = pet.id

    with (
        patch.object(db_session, "commit", side_effect=RuntimeError("Simulated DB failure")),
        pytest.raises(RuntimeError, match="Simulated DB failure"),
    ):
        await delete_pet(db_session, pet_id=pet_id, owner_id=owner.id)

    db_session.expire_all()
    persisted = (await db_session.execute(select(Pet).where(Pet.id == pet_id))).scalar_one()
    assert persisted.deleted_at is None
    assert persisted.status == "lost"
