from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.modules.finder.schemas import (
    FinderPublicProfileResponse,
    FinderScanRecordResponse,
)


@pytest.mark.asyncio
async def test_finder_profile_public_access() -> None:
    """Finder profile endpoint is publicly accessible without authentication."""
    mock_profile = FinderPublicProfileResponse(
        valid=True,
        serial="FUR-8K2M4P9XX",
        pet_name="Bella",
        species="dog",
        breed="Golden Retriever",
        status="lost",
        lost_message="Lost pet, please contact!",
        primary_phone="+1 555-0199",
        whatsapp_url="https://wa.me/15550199",
    )

    with (
        patch("app.modules.finder.router.check_rate_limit", new=AsyncMock()),
        patch("app.modules.finder.router.resolve_finder_profile", new=AsyncMock(return_value=mock_profile)),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            response = await ac.get("/api/v1/finder/FUR-8K2M4P9XX")

    assert response.status_code == 200
    data = response.json()
    assert data["valid"] is True
    assert data["pet_name"] == "Bella"
    assert data["status"] == "lost"


@pytest.mark.asyncio
async def test_finder_scan_recording() -> None:
    """Finder scan recording succeeds and acknowledges owner notification."""
    mock_scan_resp = FinderScanRecordResponse(
        recorded=True,
        message="Scan event logged successfully.",
    )

    with (
        patch("app.modules.finder.router.check_rate_limit", new=AsyncMock()),
        patch("app.modules.finder.router.record_finder_scan", new=AsyncMock(return_value=mock_scan_resp)),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/v1/finder/FUR-8K2M4P9XX/scan",
                json={
                    "location_consent": "granted",
                    "approximate_area": "Manhattan, NY",
                },
            )

    assert response.status_code == 201
    data = response.json()
    assert data["recorded"] is True


@pytest.mark.asyncio
async def test_finder_profile_post_resolve() -> None:
    """POST /finder/{serial}/resolve validates serial and returns profile with immediate scan."""
    mock_profile = FinderPublicProfileResponse(
        valid=True,
        serial="FUR-8K2M4P9XX",
        scan_id=None,
        pet_name="Bella",
        species="dog",
        breed="Golden Retriever",
        status="lost",
        lost_message="Lost pet, please contact!",
        primary_phone="+1 555-0199",
        whatsapp_url="https://wa.me/15550199",
    )

    with (
        patch("app.modules.finder.router.check_rate_limit", new=AsyncMock()),
        patch("app.modules.finder.router.resolve_finder_profile", new=AsyncMock(return_value=mock_profile)) as mock_resolve,
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            response = await ac.post("/api/v1/finder/FUR-8K2M4P9XX/resolve")

    assert response.status_code == 200
    data = response.json()
    assert data["valid"] is True
    assert data["pet_name"] == "Bella"
    mock_resolve.assert_called_once()
    assert mock_resolve.call_args.kwargs["record_scan"] is True


@pytest.mark.asyncio
async def test_finder_profile_get_read_only() -> None:
    """GET /finder/{serial}?immediate_scan=false passes record_scan=False for idempotent lookup."""
    mock_profile = FinderPublicProfileResponse(
        valid=True,
        serial="FUR-8K2M4P9XX",
        pet_name="Bella",
        species="dog",
        breed="Golden Retriever",
        status="lost",
    )

    with (
        patch("app.modules.finder.router.check_rate_limit", new=AsyncMock()),
        patch("app.modules.finder.router.resolve_finder_profile", new=AsyncMock(return_value=mock_profile)) as mock_resolve,
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            response = await ac.get("/api/v1/finder/FUR-8K2M4P9XX?immediate_scan=false")

    assert response.status_code == 200
    mock_resolve.assert_called_once()
    assert mock_resolve.call_args.kwargs["record_scan"] is False
