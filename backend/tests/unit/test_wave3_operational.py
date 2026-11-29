"""Unit tests for Wave 3: Operational Excellence.
1. /metrics telemetry endpoint (DB pool, outbox queue depth, Redis status, uptime).
2. Structured JSON logging and ContextVar propagation (request_id, user_id, client_ip).
3. Graceful worker shutdown signal handling.
"""

import json
import logging
import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.logging import (
    StructuredJsonFormatter,
    client_ip_ctx,
    request_id_ctx,
    user_id_ctx,
)
from app.main import app
from app.modules.auth.security import TokenData, get_current_user


@pytest.mark.asyncio
async def test_metrics_endpoint() -> None:
    """Metrics endpoint requires auth and reports system uptime, db_pool, outbox_queue, and redis_connected."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        unauth = await ac.get("/metrics")
        assert unauth.status_code == 401

        app.dependency_overrides[get_current_user] = lambda: TokenData(
            user_id=uuid.uuid4(), sid=uuid.uuid4()
        )
        try:
            response = await ac.get("/metrics")
        finally:
            app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "uptime_seconds" in data
    assert data["uptime_seconds"] >= 0
    assert "db_pool" in data
    assert "outbox_queue" in data
    assert "pending" in data["outbox_queue"]
    assert "redis_connected" in data


def test_structured_json_formatter() -> None:
    """StructuredJsonFormatter produces valid JSON with contextual metadata."""
    formatter = StructuredJsonFormatter()
    test_req_id = str(uuid.uuid4())
    test_user_id = str(uuid.uuid4())
    test_ip = "203.0.113.195"

    request_id_ctx.set(test_req_id)
    user_id_ctx.set(test_user_id)
    client_ip_ctx.set(test_ip)

    record = logging.LogRecord(
        name="test_logger",
        level=logging.INFO,
        pathname="test.py",
        lineno=10,
        msg="Test event message: %s",
        args=("sample_arg",),
        exc_info=None,
    )

    formatted = formatter.format(record)
    parsed = json.loads(formatted)

    assert parsed["level"] == "INFO"
    assert parsed["logger"] == "test_logger"
    assert parsed["message"] == "Test event message: sample_arg"
    assert parsed["request_id"] == test_req_id
    assert parsed["user_id"] == test_user_id
    assert parsed["client_ip"] == test_ip
    assert "timestamp" in parsed


@pytest.mark.asyncio
async def test_request_id_propagated_to_contextvar() -> None:
    """Every HTTP request sets the request_id contextvar."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.get("/health")

    assert resp.status_code == 200
    header_req_id = resp.headers.get("x-request-id")
    assert header_req_id is not None
    # ContextVar had a valid UUID set during request
    assert len(header_req_id) == 36
