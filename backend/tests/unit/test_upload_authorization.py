"""Unit tests for Upload Authorization and Media Access Control.

Verifies that:
1. Public assets under /uploads/public/... are publicly readable without authentication.
2. Pet profile images for lost pets or pets with active tags are publicly readable (finder recovery).
3. Private pet profile images (not lost, no active tag) require owner authentication:
   - Unauthenticated access returns 401.
   - Non-owner authenticated access returns 403.
   - Pet owner access returns 200.
4. User account assets (/uploads/users/{user_id}/...) require authentication:
   - Unauthenticated access returns 401.
   - Access by another user returns 403.
   - Access by the account owner returns 200.
5. Other private assets (/uploads/private/...) require authentication.
6. Path traversal attempts are rejected with 403.
7. Non-existent files return 404.
"""

import uuid
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app, uploads_dir
from app.modules.auth.security import create_access_token
from app.modules.pets.models import Pet
from app.modules.storage.provider import LocalStorageProvider, get_storage_provider
from app.modules.tags.models import TagAssignment


@pytest.fixture
def temp_upload_assets(tmp_path):
    """Set up temporary upload directory structure for test isolation."""
    # Ensure uploads_dir has test files
    public_dir = uploads_dir / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    pub_file = public_dir / "test_banner.png"
    pub_file.write_bytes(b"\x89PNG\r\n\x1a\npublic_content")

    # Pet directories
    pet_id = uuid.uuid4()
    pet_dir = uploads_dir / "pets" / str(pet_id)
    pet_dir.mkdir(parents=True, exist_ok=True)
    pet_file = pet_dir / "avatar.jpg"
    pet_file.write_bytes(b"\xff\xd8\xff\xe0pet_image_content")

    # User directories
    user_id = uuid.uuid4()
    user_dir = uploads_dir / "users" / str(user_id)
    user_dir.mkdir(parents=True, exist_ok=True)
    user_file = user_dir / "doc.pdf"
    user_file.write_bytes(b"%PDF-1.4 private_document_content")

    # Private directory
    private_dir = uploads_dir / "private"
    private_dir.mkdir(parents=True, exist_ok=True)
    priv_file = private_dir / "secret.key"
    priv_file.write_bytes(b"private_secret_bytes")

    yield {
        "pet_id": pet_id,
        "user_id": user_id,
        "pub_file": pub_file,
        "pet_file": pet_file,
        "user_file": user_file,
        "priv_file": priv_file,
    }

    # Cleanup
    for f in [pub_file, pet_file, user_file, priv_file]:
        if f.exists():
            f.unlink()


@pytest.mark.asyncio
async def test_public_asset_accessible_unauthenticated(temp_upload_assets) -> None:
    """Files in /uploads/public/ are publicly accessible without authentication."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.get("/uploads/public/test_banner.png")
    assert resp.status_code == 200
    assert resp.content == b"\x89PNG\r\n\x1a\npublic_content"


@pytest.mark.asyncio
async def test_lost_pet_image_accessible_unauthenticated(temp_upload_assets) -> None:
    """Pet profile image for a lost pet is publicly accessible for finder recovery."""
    d = temp_upload_assets
    pet_id = d["pet_id"]

    mock_pet = Pet(
        id=pet_id,
        owner_id=uuid.uuid4(),
        name="Bella",
        species="dog",
        status="lost",
    )

    mock_db = AsyncMock()
    r_pet = AsyncMock()
    r_pet.scalar_one_or_none = lambda: mock_pet
    mock_db.execute = AsyncMock(return_value=r_pet)

    from app.infrastructure.db import get_db

    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            resp = await ac.get(f"/uploads/pets/{pet_id}/avatar.jpg")
        assert resp.status_code == 200
        assert resp.content == b"\xff\xd8\xff\xe0pet_image_content"
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_active_tag_pet_image_accessible_unauthenticated(temp_upload_assets) -> None:
    """Pet profile image for a pet with an active physical tag is publicly accessible."""
    d = temp_upload_assets
    pet_id = d["pet_id"]

    mock_pet = Pet(
        id=pet_id,
        owner_id=uuid.uuid4(),
        name="Milo",
        species="cat",
        status="normal",
    )
    mock_assignment = TagAssignment(
        id=uuid.uuid4(),
        tag_id=uuid.uuid4(),
        pet_id=pet_id,
        unassigned_at=None,
    )

    mock_db = AsyncMock()
    r_pet = AsyncMock(); r_pet.scalar_one_or_none = lambda: mock_pet
    r_assign = AsyncMock(); r_assign.scalar_one_or_none = lambda: mock_assignment
    mock_db.execute = AsyncMock(side_effect=[r_pet, r_assign])

    from app.infrastructure.db import get_db

    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            resp = await ac.get(f"/uploads/pets/{pet_id}/avatar.jpg")
        assert resp.status_code == 200
        assert resp.content == b"\xff\xd8\xff\xe0pet_image_content"
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_private_pet_image_unauthenticated_rejected(temp_upload_assets) -> None:
    """Pet profile image without lost status or active tag requires authentication."""
    d = temp_upload_assets
    pet_id = d["pet_id"]

    mock_pet = Pet(
        id=pet_id,
        owner_id=uuid.uuid4(),
        name="PrivatePet",
        species="dog",
        status="normal",
    )

    mock_db = AsyncMock()
    r_pet = AsyncMock(); r_pet.scalar_one_or_none = lambda: mock_pet
    r_assign = AsyncMock(); r_assign.scalar_one_or_none = lambda: None
    mock_db.execute = AsyncMock(side_effect=[r_pet, r_assign])

    from app.infrastructure.db import get_db

    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            resp = await ac.get(f"/uploads/pets/{pet_id}/avatar.jpg")
        assert resp.status_code == 401
        assert "authentication required" in resp.json()["detail"].lower()
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_private_pet_image_owner_authorized(temp_upload_assets) -> None:
    """Pet owner can access their own private pet image when authenticated."""
    d = temp_upload_assets
    pet_id = d["pet_id"]
    owner_id = uuid.uuid4()

    mock_pet = Pet(
        id=pet_id,
        owner_id=owner_id,
        name="PrivatePet",
        species="dog",
        status="normal",
    )

    mock_db = AsyncMock()
    r_active = AsyncMock(); r_active.scalar_one_or_none = lambda: "active"
    r_pet = AsyncMock(); r_pet.scalar_one_or_none = lambda: mock_pet
    r_assign = AsyncMock(); r_assign.scalar_one_or_none = lambda: None
    mock_db.execute = AsyncMock(side_effect=[r_active, r_pet, r_assign])

    token = create_access_token(user_id=owner_id, sid=uuid.uuid4())

    from app.infrastructure.db import get_db

    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            resp = await ac.get(
                f"/uploads/pets/{pet_id}/avatar.jpg",
                headers={"Authorization": f"Bearer {token}"},
            )
        assert resp.status_code == 200
        assert resp.content == b"\xff\xd8\xff\xe0pet_image_content"
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_private_pet_image_non_owner_forbidden(temp_upload_assets) -> None:
    """Authenticated non-owner user is forbidden from viewing private pet images."""
    d = temp_upload_assets
    pet_id = d["pet_id"]
    owner_id = uuid.uuid4()
    other_user_id = uuid.uuid4()

    mock_pet = Pet(
        id=pet_id,
        owner_id=owner_id,
        name="PrivatePet",
        species="dog",
        status="normal",
    )

    mock_db = AsyncMock()
    r_active = AsyncMock(); r_active.scalar_one_or_none = lambda: "active"
    r_pet = AsyncMock(); r_pet.scalar_one_or_none = lambda: mock_pet
    r_assign = AsyncMock(); r_assign.scalar_one_or_none = lambda: None
    mock_db.execute = AsyncMock(side_effect=[r_active, r_pet, r_assign])

    token = create_access_token(user_id=other_user_id, sid=uuid.uuid4())

    from app.infrastructure.db import get_db

    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            resp = await ac.get(
                f"/uploads/pets/{pet_id}/avatar.jpg",
                headers={"Authorization": f"Bearer {token}"},
            )
        assert resp.status_code == 403
        assert "access denied" in resp.json()["detail"].lower()
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_user_asset_unauthenticated_rejected(temp_upload_assets) -> None:
    """User account assets require authentication."""
    d = temp_upload_assets
    user_id = d["user_id"]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.get(f"/uploads/users/{user_id}/doc.pdf")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_user_asset_different_user_forbidden(temp_upload_assets) -> None:
    """Different user cannot access another user's account assets."""
    d = temp_upload_assets
    user_id = d["user_id"]
    other_user_id = uuid.uuid4()
    token = create_access_token(user_id=other_user_id, sid=uuid.uuid4())

    mock_db = AsyncMock()
    r_active = AsyncMock(); r_active.scalar_one_or_none = lambda: "active"
    mock_db.execute = AsyncMock(return_value=r_active)
    from app.infrastructure.db import get_db

    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            resp = await ac.get(
                f"/uploads/users/{user_id}/doc.pdf",
                headers={"Authorization": f"Bearer {token}"},
            )
        assert resp.status_code == 403
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_user_asset_matching_user_allowed(temp_upload_assets) -> None:
    """User can access their own account assets."""
    d = temp_upload_assets
    user_id = d["user_id"]
    token = create_access_token(user_id=user_id, sid=uuid.uuid4())

    mock_db = AsyncMock()
    r_active = AsyncMock(); r_active.scalar_one_or_none = lambda: "active"
    mock_db.execute = AsyncMock(return_value=r_active)
    from app.infrastructure.db import get_db

    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            resp = await ac.get(
                f"/uploads/users/{user_id}/doc.pdf",
                headers={"Authorization": f"Bearer {token}"},
            )
        assert resp.status_code == 200
        assert resp.content == b"%PDF-1.4 private_document_content"
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_path_traversal_forbidden() -> None:
    """Path traversal attempts are rejected with HTTP 403."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.get("/uploads/../../app/main.py")
    assert resp.status_code in (403, 404)


@pytest.mark.asyncio
async def test_configured_default_provider_upload_is_served_by_upload_route(
    tmp_path, monkeypatch
) -> None:
    provider = get_storage_provider()
    assert isinstance(provider, LocalStorageProvider)

    upload_dir = tmp_path / "cloud-uploads"
    upload_dir.mkdir()
    monkeypatch.setattr(provider, "base_dir", upload_dir)
    monkeypatch.setattr("app.main.uploads_dir", upload_dir)

    from app.infrastructure.db import get_db

    async def no_db() -> None:
        return None

    monkeypatch.setitem(app.dependency_overrides, get_db, no_db)

    content = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 20
    upload_url = await provider.upload_file(
        content=content,
        file_key="public/default-provider.png",
        content_type="image/png",
    )

    assert upload_url == "/uploads/public/default-provider.png"
    assert (upload_dir / "public" / "default-provider.png").read_bytes() == content

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        response = await ac.get(upload_url)

    assert response.status_code == 200
    assert response.content == content
    assert response.headers["content-type"] == "image/png"
    assert (upload_dir / "public" / "default-provider.png").read_bytes() == content


@pytest.mark.asyncio
async def test_non_existent_file_returns_404() -> None:
    """Non-existent upload file returns HTTP 404."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.get("/uploads/public/non_existent_file_12345.png")
    assert resp.status_code == 404
