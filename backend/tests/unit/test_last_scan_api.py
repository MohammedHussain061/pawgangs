"""Unit tests for the owner Last-Scan API and geospatial Circle map integration."""

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.modules.finder.models import ScanEvent
from app.modules.pets.models import Pet
from app.modules.pets.services import get_pet_last_scan_detail


class TestOwnerLastScanAPI:
    @pytest.mark.asyncio
    async def test_get_pet_last_scan_no_scans(self) -> None:
        owner_id = uuid.uuid4()
        pet_id = uuid.uuid4()
        pet = Pet(id=pet_id, owner_id=owner_id, name="Bella")

        mock_db = AsyncMock()
        r_pet = MagicMock()
        r_pet.scalar_one_or_none.return_value = pet
        r_scan = MagicMock()
        r_scan.scalar_one_or_none.return_value = None  # No scans

        mock_db.execute.side_effect = [r_pet, r_scan]

        detail = await get_pet_last_scan_detail(mock_db, pet_id=pet_id, owner_id=owner_id)

        assert detail.pet_id == pet_id
        assert detail.location_unavailable is True
        assert detail.location_shared is False
        assert detail.generalized_latitude is None
        assert detail.generalized_longitude is None
        assert detail.uncertainty_radius_meters is None
        assert detail.location_provenance == "none"

    @pytest.mark.asyncio
    async def test_get_pet_last_scan_location_denied(self) -> None:
        owner_id = uuid.uuid4()
        pet_id = uuid.uuid4()
        pet = Pet(id=pet_id, owner_id=owner_id, name="Bella")

        scan = ScanEvent(
            id=uuid.uuid4(),
            tag_id=uuid.uuid4(),
            pet_id=pet_id,
            location_provenance="none",
            coarse_area="Location not shared",
            location_consent_status="denied",
            generalized_latitude=None,
            generalized_longitude=None,
            uncertainty_radius_meters=None,
            created_at=datetime.now(UTC),
        )

        mock_db = AsyncMock()
        r_pet = MagicMock()
        r_pet.scalar_one_or_none.return_value = pet
        r_scan = MagicMock()
        r_scan.scalar_one_or_none.return_value = scan

        mock_db.execute.side_effect = [r_pet, r_scan]

        detail = await get_pet_last_scan_detail(mock_db, pet_id=pet_id, owner_id=owner_id)

        assert detail.location_unavailable is True
        assert detail.location_shared is False
        assert detail.coarse_area == "Location not shared"
        assert detail.generalized_latitude is None
        assert detail.generalized_longitude is None
        assert detail.uncertainty_radius_meters is None
        assert detail.location_provenance == "none"

    @pytest.mark.asyncio
    async def test_get_pet_last_scan_location_granted(self) -> None:
        owner_id = uuid.uuid4()
        pet_id = uuid.uuid4()
        pet = Pet(id=pet_id, owner_id=owner_id, name="Bella")

        scan = ScanEvent(
            id=uuid.uuid4(),
            tag_id=uuid.uuid4(),
            pet_id=pet_id,
            location_provenance="gps",
            coarse_area="Mumbai (approx. 5 km area)",
            location_consent_status="granted",
            generalized_latitude=19.0500,
            generalized_longitude=72.8500,
            uncertainty_radius_meters=5500,
            created_at=datetime.now(UTC),
        )

        mock_db = AsyncMock()
        r_pet = MagicMock()
        r_pet.scalar_one_or_none.return_value = pet
        r_scan = MagicMock()
        r_scan.scalar_one_or_none.return_value = scan

        mock_db.execute.side_effect = [r_pet, r_scan]

        detail = await get_pet_last_scan_detail(mock_db, pet_id=pet_id, owner_id=owner_id)

        assert detail.location_unavailable is False
        assert detail.location_shared is True
        assert detail.generalized_latitude == 19.0500
        assert detail.generalized_longitude == 72.8500
        assert detail.uncertainty_radius_meters == 5500
        assert detail.uncertainty_radius_meters >= 5000
        assert detail.location_provenance == "gps"
        assert "Mumbai" in (detail.coarse_area or "")

    @pytest.mark.asyncio
    async def test_get_pet_last_scan_idor_isolation(self) -> None:
        intruder_id = uuid.uuid4()
        pet_id = uuid.uuid4()

        mock_db = AsyncMock()
        r_not_found = MagicMock()
        r_not_found.scalar_one_or_none.return_value = None  # Pet not found for intruder

        mock_db.execute.return_value = r_not_found

        with pytest.raises(HTTPException) as exc_info:
            await get_pet_last_scan_detail(mock_db, pet_id=pet_id, owner_id=intruder_id)
        assert exc_info.value.status_code == 404
