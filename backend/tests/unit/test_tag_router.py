import uuid
from unittest.mock import patch

import pytest
from fastapi import HTTPException, status
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import app
from app.modules.auth.security import TokenData, get_current_user


@pytest.fixture
def mock_owner() -> TokenData:
    return TokenData(
        user_id=uuid.uuid4(),
        sid=uuid.uuid4(),
    )


@pytest.mark.asyncio
async def test_tags_unauthenticated_returns_401() -> None:
    """Unauthenticated calls to /tags must return 401."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/api/v1/tags")
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.asyncio
async def test_claim_tag_invalid_pin_returns_neutral_400(mock_owner: TokenData) -> None:
    """Failed PIN verification returns neutral 400 to prevent tag enumeration."""
    app.dependency_overrides[get_current_user] = lambda: mock_owner

    async def mock_claim(db: AsyncSession, owner_id: uuid.UUID, serial: str, pin: str, **kwargs: object) -> None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid tag serial or activation PIN",
        )

    try:
        with patch("app.modules.tags.router.claim_tag", side_effect=mock_claim):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                response = await ac.post(
                    "/api/v1/tags/claim",
                    json={
                        "serial": "FUR-8K2M4P9XX",
                        "pin": "0000",
                        "public_disclosure_acknowledged": True,
                    },
                )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.json()["detail"] == "Invalid tag serial or activation PIN"
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_claim_tag_lockout_returns_423(mock_owner: TokenData) -> None:
    """Exceeded PIN attempts returns 423 Locked."""
    app.dependency_overrides[get_current_user] = lambda: mock_owner

    async def mock_claim(db: AsyncSession, owner_id: uuid.UUID, serial: str, pin: str, **kwargs: object) -> None:
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Tag activation locked due to too many failed attempts. Contact support.",
        )

    try:
        with patch("app.modules.tags.router.claim_tag", side_effect=mock_claim):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                response = await ac.post(
                    "/api/v1/tags/claim",
                    json={
                        "serial": "FUR-8K2M4P9XX",
                        "pin": "9999",
                        "public_disclosure_acknowledged": True,
                    },
                )

        assert response.status_code == status.HTTP_423_LOCKED
        assert "locked" in response.json()["detail"].lower()
    finally:
        app.dependency_overrides.pop(get_current_user, None)
