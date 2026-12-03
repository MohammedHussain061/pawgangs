"""Unit tests for Wave 4: API & Asset Storage.
1. Asset storage provider abstraction (S3 & Local).
2. Image magic-byte validation and 5MB size limit.
3. Pet photo presigned URL and upload endpoints.
4. Pagination across collection endpoints (/pets, /scans, /notifications).
"""

import io
import uuid
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from app.core import config
from app.main import app
from app.modules.auth.security import TokenData, get_current_user
from app.modules.pets.models import Pet
from app.modules.storage.provider import (
    LocalStorageProvider,
    S3StorageProvider,
    get_storage_provider,
    validate_image_file,
)


def test_default_storage_provider_uses_resolved_local_storage_dir() -> None:
    provider = get_storage_provider()

    assert isinstance(provider, LocalStorageProvider)
    assert provider.base_dir == config.resolve_local_storage_dir(
        config.settings.LOCAL_STORAGE_DIR
    )


def test_local_storage_dir_uses_project_root_when_data_exists(
    tmp_path, monkeypatch
) -> None:
    project_root = tmp_path / "project"
    (project_root / "data").mkdir(parents=True)
    backend_dir = project_root / "backend"
    monkeypatch.setattr(config, "ROOT_DIR", project_root)
    monkeypatch.setattr(config, "BACKEND_DIR", backend_dir)

    assert (
        config.resolve_local_storage_dir("data/uploads")
        == project_root / "data/uploads"
    )


def test_local_storage_dir_uses_backend_fallback_when_project_data_is_absent(
    tmp_path, monkeypatch
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    backend_dir = project_root / "backend"
    monkeypatch.setattr(config, "ROOT_DIR", project_root)
    monkeypatch.setattr(config, "BACKEND_DIR", backend_dir)

    assert (
        config.resolve_local_storage_dir("data/uploads")
        == backend_dir / "data/uploads"
    )


def test_local_storage_dir_preserves_absolute_custom_path(tmp_path) -> None:
    custom_path = tmp_path / "cloud-uploads"

    assert config.resolve_local_storage_dir(custom_path) == custom_path


def test_local_storage_provider_rejects_path_traversal(tmp_path) -> None:
    provider = LocalStorageProvider(base_dir=tmp_path / "uploads")

    with pytest.raises(ValueError, match="Path traversal"):
        provider._safe_resolve_target("../outside.png")


def test_validate_image_file_valid_png() -> None:
    """Valid PNG image bytes pass validation."""
    valid_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 20
    validate_image_file(valid_png, "image/png")


def test_validate_image_file_valid_jpeg() -> None:
    """Valid JPEG image bytes pass validation."""
    valid_jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"\x00" * 20
    validate_image_file(valid_jpeg, "image/jpeg")


def test_validate_image_file_valid_webp() -> None:
    """Valid WebP image bytes pass validation."""
    valid_webp = b"RIFF\x20\x00\x00\x00WEBPVP8 " + b"\x00" * 20
    validate_image_file(valid_webp, "image/webp")


def test_validate_image_file_spoofed_content_rejected() -> None:
    """Executable or text script disguised as image/png is rejected with 422."""
    spoofed = b"<html><script>alert(1)</script></html>"
    with pytest.raises(HTTPException) as exc_info:
        validate_image_file(spoofed, "image/png")
    assert exc_info.value.status_code == 422
    assert "does not match" in exc_info.value.detail.lower()


def test_validate_image_file_exceeds_size_limit() -> None:
    """File exceeding 5MB is rejected with 422."""
    too_large = b"\x89PNG\r\n\x1a\n" + b"\x00" * (5 * 1024 * 1024 + 1)
    with pytest.raises(HTTPException) as exc_info:
        validate_image_file(too_large, "image/png")
    assert exc_info.value.status_code == 422
    assert "maximum allowed size" in exc_info.value.detail.lower()


@pytest.mark.asyncio
async def test_s3_storage_provider_presigned_url() -> None:
    """S3StorageProvider generates presigned upload URLs with 5MB constraints."""
    provider = S3StorageProvider(bucket_name="test-bucket", endpoint_url="http://localhost:4566")
    data = await provider.generate_presigned_upload_url(
        file_key="pets/123/avatar.png",
        content_type="image/png",
    )
    assert "upload_url" in data
    assert "http://localhost:4566/test-bucket/pets/123/avatar.png" in data["upload_url"]
    assert data["max_size_bytes"] == "5242880"


@pytest.mark.asyncio
async def test_pet_photo_presigned_url_endpoint() -> None:
    """POST /pets/{id}/photo/presigned-url returns presigned URL for owner's pet."""
    owner_id = uuid.uuid4()
    pet_id = uuid.uuid4()
    mock_pet = Pet(
        id=pet_id,
        owner_id=owner_id,
        name="Milo",
        species="cat",
    )

    mock_owner = TokenData(user_id=owner_id, sid=uuid.uuid4())
    app.dependency_overrides[get_current_user] = lambda: mock_owner

    try:
        with patch("app.modules.pets.router.get_pet", new=AsyncMock(return_value=mock_pet)):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                resp = await ac.post(
                    f"/api/v1/pets/{pet_id}/photo/presigned-url?content_type=image/png"
                )

        assert resp.status_code == 200
        data = resp.json()
        assert "upload_url" in data
        assert "pets/" in data["file_key"]
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_pet_photo_upload_endpoint_success() -> None:
    """POST /pets/{id}/photo uploads file and updates pet profile photo_url."""
    owner_id = uuid.uuid4()
    pet_id = uuid.uuid4()
    mock_pet = Pet(
        id=pet_id,
        owner_id=owner_id,
        name="Milo",
        species="cat",
        photo_url=None,
    )

    valid_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 20
    mock_owner = TokenData(user_id=owner_id, sid=uuid.uuid4())
    app.dependency_overrides[get_current_user] = lambda: mock_owner

    from datetime import UTC, datetime

    from app.modules.pets.schemas import PetResponse

    mock_resp = PetResponse(
        id=pet_id,
        owner_id=owner_id,
        name="Milo",
        species="cat",
        status="active",
        photo_url="/uploads/pets/test.png",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )

    try:
        with (
            patch("app.modules.pets.router.get_pet", new=AsyncMock(return_value=mock_pet)),
            patch("app.modules.pets.router.update_pet", new=AsyncMock(return_value=mock_pet)),
            patch("app.modules.pets.router.build_pet_response", new=AsyncMock(return_value=mock_resp)),
        ):
            files = {"file": ("avatar.png", io.BytesIO(valid_png), "image/png")}
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                resp = await ac.post(f"/api/v1/pets/{pet_id}/photo", files=files)

        assert resp.status_code == 200
    finally:
        app.dependency_overrides.pop(get_current_user, None)
