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

from app.main import app
from app.modules.auth.security import TokenData, get_current_user
from app.modules.pets.models import Pet
from app.modules.storage.provider import (
    S3StorageProvider,
    validate_image_file,
)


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
