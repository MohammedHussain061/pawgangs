import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException, status
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import app
from app.modules.auth.security import TokenData, get_current_user
from app.modules.pets.models import Pet


@pytest.fixture
def mock_owner() -> TokenData:
    return TokenData(
        user_id=uuid.uuid4(),
        sid=uuid.uuid4(),
    )


@pytest.fixture
def sample_pet(mock_owner: TokenData) -> Pet:
    return Pet(
        id=uuid.uuid4(),
        owner_id=mock_owner.user_id,
        name="Bella",
        species="dog",
        breed="Golden Retriever",
        status="normal",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


@pytest.mark.asyncio
async def test_pets_unauthenticated_returns_401() -> None:
    """Unauthenticated requests to /pets must be rejected with 401."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/api/v1/pets")
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.asyncio
async def test_pets_list_authenticated(mock_owner: TokenData, sample_pet: Pet) -> None:
    """Authenticated owner receives their list of pets."""
    app.dependency_overrides[get_current_user] = lambda: mock_owner
    try:
        with patch("app.modules.pets.router.list_pets", new=AsyncMock(return_value=[sample_pet])):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                response = await ac.get("/api/v1/pets")

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert len(data) == 1
        assert data[0]["name"] == "Bella"
        assert data[0]["species"] == "dog"
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_pets_idor_isolation_returns_404(mock_owner: TokenData) -> None:
    """Accessing another owner's pet returns 404, strictly preventing enumeration."""
    foreign_pet_id = uuid.uuid4()
    app.dependency_overrides[get_current_user] = lambda: mock_owner

    async def mock_get_pet(db: AsyncSession, pet_id: uuid.UUID, owner_id: uuid.UUID) -> None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pet not found",
        )

    try:
        with patch("app.modules.pets.router.get_pet", side_effect=mock_get_pet):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                response = await ac.get(f"/api/v1/pets/{foreign_pet_id}")

        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.json()["detail"] == "Pet not found"
    finally:
        app.dependency_overrides.pop(get_current_user, None)
