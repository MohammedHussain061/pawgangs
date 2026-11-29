"""Unit tests for Finder Tag-State Validation.

Verifies that public finder resolution strictly returns pet profiles only for
valid, claimed, assigned, active tags with consistent ownership.
Tests unclaimed (in_stock, sold), revoked, suspended, disabled, unassigned,
and duplicate active tags.
"""

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.modules.auth.models import User
from app.modules.finder.models import ScanEvent
from app.modules.finder.schemas import FinderScanRecordRequest
from app.modules.finder.services import (
    record_finder_scan,
    resolve_finder_profile,
)
from app.modules.pets.models import Pet
from app.modules.tags.models import Tag, TagAssignment, TagClaim
from app.modules.tags.security import compute_tag_lookup_hmac


@pytest.fixture
def base_test_data():
    owner_id = uuid.uuid4()
    pet_id = uuid.uuid4()
    tag_id = uuid.uuid4()
    serial = "FUR-8K2M4P9XX"

    owner = User(
        id=owner_id,
        email="owner@example.com",
        status="active",
        phone_number="+15551234567",
        phone_verified_at=datetime.now(UTC),
        is_whatsapp_enabled=True,
        public_disclosure_acknowledged_at=datetime.now(UTC),
    )
    pet = Pet(id=pet_id, owner_id=owner_id, name="Bella", species="dog", status="normal")
    tag = Tag(
        id=tag_id,
        display_serial=serial,
        serial_lookup_hmac=compute_tag_lookup_hmac(serial),
        state="claimed",
    )
    claim = TagClaim(
        id=uuid.uuid4(),
        tag_id=tag_id,
        owner_user_id=owner_id,
        claim_status="current",
        released_at=None,
    )
    assignment = TagAssignment(
        id=uuid.uuid4(),
        tag_id=tag_id,
        pet_id=pet_id,
        assigned_by_user_id=owner_id,
        unassigned_at=None,
    )
    return {
        "owner_id": owner_id,
        "pet_id": pet_id,
        "tag_id": tag_id,
        "serial": serial,
        "owner": owner,
        "pet": pet,
        "tag": tag,
        "claim": claim,
        "assignment": assignment,
    }


@pytest.mark.asyncio
async def test_tag_in_stock_unclaimed_rejected(base_test_data) -> None:
    """Tags in 'in_stock' state must not resolve and must create no scan."""
    d = base_test_data
    d["tag"].state = "in_stock"

    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    r_tag = MagicMock()
    r_tag.scalar_one_or_none.return_value = d["tag"]
    mock_db.execute.return_value = r_tag

    resp = await resolve_finder_profile(mock_db, serial=d["serial"])
    assert resp.valid is False
    assert resp.scan_id is None
    assert resp.message is not None
    assert "not active" in resp.message.lower()
    mock_db.add.assert_not_called()


@pytest.mark.asyncio
async def test_tag_sold_unclaimed_rejected(base_test_data) -> None:
    """Tags in 'sold' (pre-claim) state must not resolve and must create no scan."""
    d = base_test_data
    d["tag"].state = "sold"

    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    r_tag = MagicMock()
    r_tag.scalar_one_or_none.return_value = d["tag"]
    mock_db.execute.return_value = r_tag

    resp = await resolve_finder_profile(mock_db, serial=d["serial"])
    assert resp.valid is False
    assert resp.scan_id is None
    assert resp.message is not None
    assert "not active" in resp.message.lower()
    mock_db.add.assert_not_called()


@pytest.mark.asyncio
async def test_tag_revoked_rejected(base_test_data) -> None:
    """Revoked tags must not resolve and must create no scan."""
    d = base_test_data
    d["tag"].state = "revoked"

    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    r_tag = MagicMock()
    r_tag.scalar_one_or_none.return_value = d["tag"]
    mock_db.execute.return_value = r_tag

    resp = await resolve_finder_profile(mock_db, serial=d["serial"])
    assert resp.valid is False
    assert resp.scan_id is None
    mock_db.add.assert_not_called()


@pytest.mark.asyncio
async def test_tag_suspended_rejected(base_test_data) -> None:
    """Suspended tags must not resolve and must create no scan."""
    d = base_test_data
    d["tag"].state = "suspended"

    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    r_tag = MagicMock()
    r_tag.scalar_one_or_none.return_value = d["tag"]
    mock_db.execute.return_value = r_tag

    resp = await resolve_finder_profile(mock_db, serial=d["serial"])
    assert resp.valid is False
    assert resp.scan_id is None
    mock_db.add.assert_not_called()


@pytest.mark.asyncio
async def test_tag_disabled_rejected(base_test_data) -> None:
    """Disabled tags must not resolve and must create no scan."""
    d = base_test_data
    d["tag"].state = "disabled"

    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    r_tag = MagicMock()
    r_tag.scalar_one_or_none.return_value = d["tag"]
    mock_db.execute.return_value = r_tag

    resp = await resolve_finder_profile(mock_db, serial=d["serial"])
    assert resp.valid is False
    assert resp.scan_id is None
    mock_db.add.assert_not_called()


@pytest.mark.asyncio
async def test_tag_unassigned_rejected(base_test_data) -> None:
    """Claimed tag with no active assignment must not resolve."""
    d = base_test_data

    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    r_tag = MagicMock()
    r_tag.scalar_one_or_none.return_value = d["tag"]
    r_assign = MagicMock()
    r_assign.scalar_one_or_none.return_value = None
    r_assign.scalars.return_value.all.return_value = []
    mock_db.execute.side_effect = [r_tag, r_assign]

    resp = await resolve_finder_profile(mock_db, serial=d["serial"])
    assert resp.valid is False
    assert resp.scan_id is None
    assert resp.message is not None
    assert "not yet been assigned" in resp.message.lower()
    mock_db.add.assert_not_called()


@pytest.mark.asyncio
async def test_tag_duplicate_active_assignments_rejected(base_test_data) -> None:
    """Tag with duplicate active assignments indicates corruption and must be rejected."""
    d = base_test_data

    assign1 = d["assignment"]
    assign2 = TagAssignment(
        id=uuid.uuid4(),
        tag_id=d["tag_id"],
        pet_id=uuid.uuid4(),
        assigned_by_user_id=d["owner_id"],
        unassigned_at=None,
    )

    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    r_tag = MagicMock()
    r_tag.scalar_one_or_none.return_value = d["tag"]

    r_assign = MagicMock()
    # scalars().all() returns multiple active assignments
    r_assign.scalars.return_value.all.return_value = [assign1, assign2]
    mock_db.execute.side_effect = [r_tag, r_assign]

    resp = await resolve_finder_profile(mock_db, serial=d["serial"])
    assert resp.valid is False
    assert resp.scan_id is None
    assert resp.message is not None
    assert "invalid or suspended" in resp.message.lower()
    mock_db.add.assert_not_called()


@pytest.mark.asyncio
async def test_tag_ownership_mismatch_rejected(base_test_data) -> None:
    """If assigned_by_user_id does not match pet.owner_id, must be rejected."""
    d = base_test_data
    # Assignment belongs to someone else
    d["assignment"].assigned_by_user_id = uuid.uuid4()

    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    r_tag = MagicMock()
    r_tag.scalar_one_or_none.return_value = d["tag"]
    r_assign = MagicMock()
    r_assign.scalar_one_or_none.return_value = d["assignment"]
    r_pet = MagicMock()
    r_pet.scalar_one_or_none.return_value = d["pet"]

    mock_db.execute.side_effect = [r_tag, r_assign, r_pet]

    resp = await resolve_finder_profile(mock_db, serial=d["serial"])
    assert resp.valid is False
    assert resp.scan_id is None
    assert resp.message is not None
    assert "invalid or suspended" in resp.message.lower()
    mock_db.add.assert_not_called()


@pytest.mark.asyncio
async def test_valid_active_claimed_tag_resolves(base_test_data) -> None:
    """A valid, claimed tag with valid assignment resolves and creates immediate scan."""
    d = base_test_data

    added_entities = []
    mock_db = AsyncMock()
    mock_db.add = lambda entity: added_entities.append(entity)

    r_tag = MagicMock(); r_tag.scalar_one_or_none.return_value = d["tag"]
    r_assign = MagicMock(); r_assign.scalar_one_or_none.return_value = d["assignment"]
    r_pet = MagicMock(); r_pet.scalar_one_or_none.return_value = d["pet"]
    r_vis = MagicMock(); r_vis.scalars.return_value.all.return_value = []
    r_owner = MagicMock(); r_owner.scalar_one_or_none.return_value = d["owner"]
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

    resp = await resolve_finder_profile(mock_db, serial=d["serial"])
    assert resp.valid is True
    assert resp.pet_name == "Bella"
    assert resp.scan_id is not None
    assert any(isinstance(e, ScanEvent) for e in added_entities)


@pytest.mark.asyncio
async def test_record_finder_scan_rejects_non_claimed_tag(base_test_data) -> None:
    """record_finder_scan must reject scan recording for non-claimed or sold tags."""
    d = base_test_data
    d["tag"].state = "sold"

    mock_db = AsyncMock()
    r_tag = MagicMock()
    r_tag.scalar_one_or_none.return_value = d["tag"]
    mock_db.execute.return_value = r_tag

    req = FinderScanRecordRequest(
        location_consent="granted",
        approximate_area="Test Area",
    )

    with pytest.raises(HTTPException) as exc_info:
        await record_finder_scan(
            mock_db,
            serial=d["serial"],
            request=req,
            client_ip="127.0.0.1",
            user_agent="TestAgent",
        )
    assert exc_info.value.status_code == 404
    assert "not active" in exc_info.value.detail.lower()
