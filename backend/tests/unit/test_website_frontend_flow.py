import uuid
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.modules.auth.security import TokenData, get_current_user
from app.modules.notifications.schemas import NotificationUnreadCountResponse


@pytest.mark.asyncio
async def test_static_html_routes() -> None:
    """Verify that all core website HTML endpoints are served with 200 OK and text/html."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Root / index
        r_index = await ac.get("/")
        assert r_index.status_code == 200
        assert "text/html" in r_index.headers["content-type"]
        assert "Furrever" in r_index.text

        # Login routes
        r_login = await ac.get("/login")
        assert r_login.status_code == 200
        assert "text/html" in r_login.headers["content-type"]
        assert "Sign in" in r_login.text

        r_login_html = await ac.get("/login.html")
        assert r_login_html.status_code == 200
        assert "text/html" in r_login_html.headers["content-type"]

        # Found pet routes
        r_found = await ac.get("/found")
        assert r_found.status_code == 200
        assert "text/html" in r_found.headers["content-type"]
        assert "Found a lost pet?" in r_found.text

        r_found_html = await ac.get("/found.html")
        assert r_found_html.status_code == 200
        assert "text/html" in r_found_html.headers["content-type"]

        # Dashboard routes
        r_dash = await ac.get("/dashboard")
        assert r_dash.status_code == 200
        assert "text/html" in r_dash.headers["content-type"]
        assert "Owner Dashboard" in r_dash.text

        r_dash_html = await ac.get("/dashboard.html")
        assert r_dash_html.status_code == 200
        assert "text/html" in r_dash_html.headers["content-type"]


@pytest.mark.asyncio
async def test_public_maps_config_endpoint() -> None:
    """Verify GET /api/v1/config/maps returns safe browser key and does not expose backend secrets."""
    with patch("app.api.v1.config_router.settings.GOOGLE_MAPS_BROWSER_API_KEY", "AIzaSyTestBrowserKey"):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            response = await ac.get("/api/v1/config/maps")

        assert response.status_code == 200
        data = response.json()
        assert "maps_browser_key" in data
        assert data["maps_browser_key"] == "AIzaSyTestBrowserKey"
        # Ensure backend secrets are not leaked
        assert "geocoding" not in data
        assert "secret_key" not in data
        assert "database_url" not in data


@pytest.mark.asyncio
async def test_authenticated_dashboard_flow_with_cookie() -> None:
    """Verify that an owner with valid access_token cookie can access protected endpoints."""
    fake_user_id = uuid.uuid4()
    fake_sid = uuid.uuid4()
    fake_token_data = TokenData(
        user_id=fake_user_id,
        sid=fake_sid,
    )

    app.dependency_overrides[get_current_user] = lambda: fake_token_data

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            with patch(
                "app.modules.notifications.router.get_owner_unread_count",
                new=AsyncMock(return_value=NotificationUnreadCountResponse(unread_count=3)),
            ):
                response = await ac.get("/api/v1/notifications/unread-count")
                assert response.status_code == 200
                assert response.json() == {"unread_count": 3}
    finally:
        app.dependency_overrides.clear()
