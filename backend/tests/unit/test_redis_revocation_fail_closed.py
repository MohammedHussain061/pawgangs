"""Unit tests for Redis Revocation Fail-Closed Behavior.

Verifies that session revocation and account suspension checks strictly FAIL CLOSED
with HTTP 503 when Redis is unavailable, while functioning normally when Redis is healthy.
Covers:
1. Active session (healthy Redis -> returns TokenData)
2. Revoked session (healthy Redis -> HTTP 401)
3. Suspended account (healthy Redis -> HTTP 403)
4. Redis timeout (TimeoutError -> HTTP 503)
5. Redis connection failure (ConnectionError -> HTTP 503)
6. Redis recovery (healthy Redis after error -> returns TokenData)
"""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import redis.exceptions
from fastapi import HTTPException

from app.modules.auth.security import (
    TokenData,
    create_access_token,
    get_current_user,
)


def _mock_active_db() -> AsyncMock:
    db = AsyncMock()
    res = MagicMock()
    res.scalar_one_or_none.return_value = "active"
    db.execute.return_value = res
    return db


@pytest.fixture
def auth_request():
    user_id = uuid.uuid4()
    sid = uuid.uuid4()
    token = create_access_token(user_id=user_id, sid=sid)

    request_mock = AsyncMock()
    request_mock.cookies = {}
    request_mock.headers = {"Authorization": f"Bearer {token}"}
    request_mock.method = "GET"

    return {
        "user_id": user_id,
        "sid": sid,
        "token": token,
        "request": request_mock,
    }


@pytest.mark.asyncio
async def test_active_session_healthy_redis(auth_request) -> None:
    """Active session with healthy Redis returns TokenData successfully."""
    d = auth_request
    mock_redis = AsyncMock()
    mock_redis.get = AsyncMock(return_value=None)

    with patch("app.infrastructure.redis.redis_client", mock_redis):
        token_data = await get_current_user(
            d["request"], authorization=f"Bearer {d['token']}", db=_mock_active_db()
        )

    assert isinstance(token_data, TokenData)
    assert token_data.user_id == d["user_id"]
    assert token_data.sid == d["sid"]


@pytest.mark.asyncio
async def test_revoked_session_healthy_redis(auth_request) -> None:
    """Revoked session token is rejected with HTTP 401."""
    d = auth_request
    mock_redis = AsyncMock()
    mock_redis.get = AsyncMock(
        side_effect=lambda key: "1" if f"revoked:token:{d['sid']}" in key else None
    )

    with (
        patch("app.infrastructure.redis.redis_client", mock_redis),
        pytest.raises(HTTPException) as exc_info,
    ):
        await get_current_user(d["request"], authorization=f"Bearer {d['token']}")

    assert exc_info.value.status_code == 401
    assert "revoked" in exc_info.value.detail.lower()


@pytest.mark.asyncio
async def test_suspended_account_healthy_redis(auth_request) -> None:
    """Suspended user account is rejected with HTTP 403."""
    d = auth_request
    mock_redis = AsyncMock()
    mock_redis.get = AsyncMock(
        side_effect=lambda key: "1" if f"revoked:user:{d['user_id']}" in key else None
    )

    with (
        patch("app.infrastructure.redis.redis_client", mock_redis),
        pytest.raises(HTTPException) as exc_info,
    ):
        await get_current_user(d["request"], authorization=f"Bearer {d['token']}")

    assert exc_info.value.status_code == 403
    assert "suspended" in exc_info.value.detail.lower()


@pytest.mark.asyncio
async def test_redis_timeout_fails_closed_with_503(auth_request) -> None:
    """Redis timeout must FAIL CLOSED with controlled HTTP 503 Service Unavailable."""
    d = auth_request
    mock_redis = AsyncMock()
    mock_redis.get = AsyncMock(side_effect=TimeoutError("Redis operation timed out"))

    with (
        patch("app.infrastructure.redis.redis_client", mock_redis),
        pytest.raises(HTTPException) as exc_info,
    ):
        await get_current_user(d["request"], authorization=f"Bearer {d['token']}")

    assert exc_info.value.status_code == 503
    assert "temporarily unavailable" in exc_info.value.detail.lower()


@pytest.mark.asyncio
async def test_redis_connection_failure_fails_closed_with_503(auth_request) -> None:
    """Redis connection failure must FAIL CLOSED with controlled HTTP 503."""
    d = auth_request
    mock_redis = AsyncMock()
    mock_redis.get = AsyncMock(
        side_effect=redis.exceptions.ConnectionError("Connection to Redis refused")
    )

    with (
        patch("app.infrastructure.redis.redis_client", mock_redis),
        pytest.raises(HTTPException) as exc_info,
    ):
        await get_current_user(d["request"], authorization=f"Bearer {d['token']}")

    assert exc_info.value.status_code == 503
    assert "temporarily unavailable" in exc_info.value.detail.lower()


@pytest.mark.asyncio
async def test_redis_recovery_restores_normal_operation(auth_request) -> None:
    """After a transient Redis failure, recovery immediately allows normal authentication."""
    d = auth_request

    # Phase 1: Redis is failing -> 503
    mock_failing_redis = AsyncMock()
    mock_failing_redis.get = AsyncMock(side_effect=redis.exceptions.RedisError("Network partition"))

    with patch("app.infrastructure.redis.redis_client", mock_failing_redis):
        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(d["request"], authorization=f"Bearer {d['token']}")
        assert exc_info.value.status_code == 503

    # Phase 2: Redis recovers -> normal 200 TokenData
    mock_healthy_redis = AsyncMock()
    mock_healthy_redis.get = AsyncMock(return_value=None)

    with patch("app.infrastructure.redis.redis_client", mock_healthy_redis):
        token_data = await get_current_user(
            d["request"], authorization=f"Bearer {d['token']}", db=_mock_active_db()
        )

    assert isinstance(token_data, TokenData)
    assert token_data.user_id == d["user_id"]
