import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.mark.integration
@pytest.mark.asyncio
async def test_ready_with_dependencies():
    """Ready endpoint should check PostgreSQL and Redis when they are available."""
    # Skip if DB/Redis not available (only run against real Docker services)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            response = await ac.get("/ready")
    except (OSError, ConnectionError, RuntimeError):
        pytest.skip("Dependencies not available")

    assert response.status_code in (200, 503)
    data = response.json()
    if response.status_code == 200:
        assert data == {"status": "ready"}
    else:
        assert data["error"] == "SERVICE_UNAVAILABLE"
        assert "details" in data
        assert "request_id" in data


@pytest.mark.integration
@pytest.mark.asyncio
async def test_ready_error_format_consistency():
    """Error responses must follow consistent format."""
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            response = await ac.get("/ready")
    except (OSError, ConnectionError, RuntimeError):
        pytest.skip("Dependencies not available")

    if response.status_code == 503:
        data = response.json()
        assert "error" in data
        assert "message" in data
        assert "details" in data
        assert "request_id" in data
        assert isinstance(data["details"], dict)
        assert "db" in data["details"]
        assert "redis" in data["details"]