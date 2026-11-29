import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.mark.asyncio
async def test_health_liveness():
    """Health endpoint must work without any dependencies."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_request_id_header():
    """Every response must include X-Request-ID header."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/health")
    assert "x-request-id" in response.headers


@pytest.mark.asyncio
async def test_request_id_uniqueness():
    """Request IDs must be unique across requests."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response1 = await ac.get("/health")
        response2 = await ac.get("/health")
    id1 = response1.headers["x-request-id"]
    id2 = response2.headers["x-request-id"]
    assert id1 != id2


@pytest.mark.asyncio
async def test_versioned_routes_not_registered_by_default():
    """Versioned routes under /api/v1 should not exist yet (empty router)."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/api/v1/health")
    # Should return 404 since router is empty
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_root_paths_not_prefixed():
    """Health and ready should be at root, not under /api/v1."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        health_resp = await ac.get("/health")
    assert health_resp.status_code == 200
    # /ready is not tested here since it requires DB/Redis - tested in integration tests