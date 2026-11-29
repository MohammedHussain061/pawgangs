"""Tests for CSRF origin defense-in-depth and notification worker concurrency/locking."""

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.sql.selectable import Select

from app.main import app
from app.modules.auth.security import create_access_token
from app.modules.notifications.schemas import NotificationReadResponse
from app.modules.notifications.services import process_outbox_queue


@pytest.mark.asyncio
async def test_cookie_auth_csrf_cross_site_blocked() -> None:
    """State-changing request with cookie auth and Sec-Fetch-Site: cross-site is rejected with 403."""
    user_id = uuid.uuid4()
    sid = uuid.uuid4()
    token = create_access_token(user_id=user_id, sid=sid)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost:8000") as ac:
        ac.cookies.set("access_token", token)
        response = await ac.post(
            f"/api/v1/notifications/{uuid.uuid4()}/read",
            headers={"sec-fetch-site": "cross-site"},
        )

    assert response.status_code == 403
    assert "Cross-site cookie request forbidden" in response.json()["detail"]


@pytest.mark.asyncio
async def test_cookie_auth_csrf_untrusted_origin_blocked() -> None:
    """State-changing request with cookie auth and untrusted Origin header is rejected with 403."""
    user_id = uuid.uuid4()
    sid = uuid.uuid4()
    token = create_access_token(user_id=user_id, sid=sid)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost:8000") as ac:
        ac.cookies.set("access_token", token)
        response = await ac.post(
            f"/api/v1/notifications/{uuid.uuid4()}/read",
            headers={"origin": "https://malicious-attacker.com"},
        )

    assert response.status_code == 403
    assert "Origin not allowed" in response.json()["detail"]


@pytest.mark.asyncio
async def test_cookie_auth_csrf_trusted_origin_allowed() -> None:
    """State-changing request with cookie auth and same-origin or localhost is allowed past CSRF gate."""
    user_id = uuid.uuid4()
    sid = uuid.uuid4()
    token = create_access_token(user_id=user_id, sid=sid)
    notif_id = uuid.uuid4()
    mock_resp = NotificationReadResponse(id=notif_id, is_read=True, read_at=datetime.now(UTC))
    mock_db = AsyncMock()
    r_active = MagicMock()
    r_active.scalar_one_or_none.return_value = "active"
    mock_db.execute.return_value = r_active

    from app.infrastructure.db import get_db

    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        with patch("app.modules.notifications.router.mark_notification_as_read", new=AsyncMock(return_value=mock_resp)):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost:8000") as ac:
                ac.cookies.set("access_token", token)
                response = await ac.post(
                    f"/api/v1/notifications/{notif_id}/read",
                    headers={
                        "origin": "http://localhost:8000",
                        "sec-fetch-site": "same-origin",
                    },
                )
    finally:
        app.dependency_overrides.pop(get_db, None)

    # Reaches endpoint handler without 403 CSRF block
    assert response.status_code == 200
    assert response.json()["id"] == str(notif_id)


@pytest.mark.asyncio
async def test_bearer_auth_immune_to_csrf() -> None:
    """Bearer token requests (mobile apps/API clients) are immune to browser CSRF rules."""
    user_id = uuid.uuid4()
    sid = uuid.uuid4()
    token = create_access_token(user_id=user_id, sid=sid)
    notif_id = uuid.uuid4()
    mock_resp = NotificationReadResponse(id=notif_id, is_read=True, read_at=datetime.now(UTC))
    mock_db = AsyncMock()
    r_active = MagicMock()
    r_active.scalar_one_or_none.return_value = "active"
    mock_db.execute.return_value = r_active

    from app.infrastructure.db import get_db

    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        with patch("app.modules.notifications.router.mark_notification_as_read", new=AsyncMock(return_value=mock_resp)):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost:8000") as ac:
                response = await ac.post(
                    f"/api/v1/notifications/{notif_id}/read",
                    headers={
                        "authorization": f"Bearer {token}",
                        "origin": "https://any-external-client.com",
                        "sec-fetch-site": "cross-site",
                    },
                )
    finally:
        app.dependency_overrides.pop(get_db, None)

    # Bearer auth is not blocked by cookie CSRF check
    assert response.status_code == 200
    assert response.json()["id"] == str(notif_id)


@pytest.mark.asyncio
async def test_notification_worker_uses_for_update_skip_locked() -> None:
    """Verify that process_outbox_queue queries with FOR UPDATE SKIP LOCKED to prevent duplicate processing."""
    mock_db = AsyncMock()
    captured_stmt: list[Select] = []

    async def fake_execute(stmt: Select):
        captured_stmt.append(stmt)
        mock_res = MagicMock()
        mock_res.scalars.return_value.all.return_value = []
        return mock_res

    mock_db.execute.side_effect = fake_execute

    await process_outbox_queue(mock_db)

    assert len(captured_stmt) == 1
    stmt = captured_stmt[0]
    # Check that query has FOR UPDATE with SKIP LOCKED enabled
    assert stmt._for_update_arg is not None
    assert stmt._for_update_arg.skip_locked is True
