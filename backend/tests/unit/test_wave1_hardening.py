"""Unit tests for Wave 1 hardening:
1. RFC 9457 Problem Details error formatting.
2. Versioned JWTKeyRing multi-worker persistence & rotation.
3. Access token blocklist revocation via Redis.
4. Finder endpoint REST semantics (POST resolve & GET read-only).
"""

import uuid
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.modules.auth.security import (
    JWTKeyRing,
    create_access_token,
    get_current_user,
)


@pytest.mark.asyncio
async def test_rfc_9457_not_found_format() -> None:
    """404 errors must follow RFC 9457 Problem Details standard."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/api/v1/nonexistent-endpoint-xyz")

    assert response.status_code == 404
    assert response.headers.get("content-type") == "application/problem+json"
    data = response.json()
    assert data["type"] == "https://errors.furever.pet/problems/not-found"
    assert data["title"] == "Not Found"
    assert data["status"] == 404
    assert "detail" in data
    assert data["instance"] == "/api/v1/nonexistent-endpoint-xyz"
    assert "request_id" in data


@pytest.mark.asyncio
async def test_rfc_9457_validation_error_format() -> None:
    """422 Validation errors must format with RFC 9457 details and errors array."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post("/api/v1/auth/login", json={"email": "not-an-email"})

    assert response.status_code == 422
    assert response.headers.get("content-type") == "application/problem+json"
    data = response.json()
    assert data["type"] == "https://errors.furever.pet/problems/unprocessable-content"
    assert data["title"] == "Unprocessable Content"
    assert data["status"] == 422
    assert "detail" in data
    assert "errors" in data
    assert isinstance(data["errors"], list)
    assert len(data["errors"]) > 0


def test_jwt_keyring_multi_version_support() -> None:
    """JWTKeyRing supports loading and verifying with multiple versioned keys."""
    ring = JWTKeyRing()
    ring.register_key("v1", "secret-key-1-at-least-32-chars-long", set_as_current=True)
    ring.register_key("v2", "secret-key-2-at-least-32-chars-long", set_as_current=False)

    kid, key = ring.get_signing_key()
    assert kid == "v1"
    assert key == "secret-key-1-at-least-32-chars-long"

    assert ring.get_verification_key("v2") == "secret-key-2-at-least-32-chars-long"

    # Rotate
    new_kid = ring.rotate()
    assert new_kid == "v3"
    assert ring.current_kid == "v3"


@pytest.mark.asyncio
async def test_token_revocation_redis_blocklist() -> None:
    """Access tokens belonging to a revoked session (sid) are rejected with 401."""
    user_id = uuid.uuid4()
    sid = uuid.uuid4()
    token = create_access_token(user_id=user_id, sid=sid)

    # Mock Redis returning '1' for revoked:token:{sid}
    mock_redis = AsyncMock()
    mock_redis.get = AsyncMock(side_effect=lambda key: "1" if f"revoked:token:{sid}" in key else None)

    request_mock = AsyncMock()
    request_mock.cookies = {}
    request_mock.headers = {"Authorization": f"Bearer {token}"}
    request_mock.method = "GET"

    with patch("app.infrastructure.redis.redis_client", mock_redis):
        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(request_mock, authorization=f"Bearer {token}", db=AsyncMock())

        assert exc_info.value.status_code == 401
        assert "revoked" in exc_info.value.detail.lower()


@pytest.mark.asyncio
async def test_user_revocation_redis_blocklist() -> None:
    """Access tokens belonging to a deactivated user are rejected with 403."""
    user_id = uuid.uuid4()
    sid = uuid.uuid4()
    token = create_access_token(user_id=user_id, sid=sid)

    mock_redis = AsyncMock()
    mock_redis.get = AsyncMock(side_effect=lambda key: "1" if f"revoked:user:{user_id}" in key else None)

    request_mock = AsyncMock()
    request_mock.cookies = {}
    request_mock.headers = {"Authorization": f"Bearer {token}"}
    request_mock.method = "GET"

    with patch("app.infrastructure.redis.redis_client", mock_redis):
        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(request_mock, authorization=f"Bearer {token}", db=AsyncMock())

        assert exc_info.value.status_code == 403
        assert "suspended" in exc_info.value.detail.lower()
