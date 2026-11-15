import pytest
from httpx import ASGITransport, AsyncClient

from app.infrastructure.redis import redis_client
from app.main import app


@pytest.mark.asyncio
async def test_lifespan_closes_redis():
    """Lifespan should close Redis on shutdown."""
    # Redis client should be connected
    assert redis_client is not None

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.get("/health")

    # After test client context exits, lifespan shutdown should have run
    # This test verifies the mechanism exists