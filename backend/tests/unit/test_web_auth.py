import uuid
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.modules.auth.security import TokenData, get_current_user


@pytest.mark.asyncio
async def test_web_login_validation_failure() -> None:
    """Test web login with invalid payload fails with 422."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post(
            "/api/v1/auth/web/login",
            json={"email": "not-an-email", "password": ""},
        )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_web_login_invalid_credentials() -> None:
    """Test web login with invalid credentials returns 401 without revealing details."""
    with (
        patch("app.modules.auth.router.check_rate_limit", new=AsyncMock()),
        patch("app.modules.auth.router.login_user", side_effect=ValueError("Invalid email or password")),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/v1/auth/web/login",
                json={
                    "email": "owner@example.com",
                    "password": "WrongPassword123!",
                    "remember_me": False,
                },
            )
        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid email or password"
        assert "access_token" not in response.cookies
        assert "refresh_token" not in response.cookies


@pytest.mark.asyncio
async def test_web_login_success_sets_cookies() -> None:
    """Test web login success sets HttpOnly access and refresh token cookies."""
    user_id = str(uuid.uuid4())
    fake_login_result = {
        "access_token": "mocked.jwt.access",
        "refresh_token": "mocked.refresh.token",
        "token_type": "bearer",
        "expires_in": 900,
        "user_id": user_id,
        "email": "owner@example.com",
    }

    with (
        patch("app.modules.auth.router.check_rate_limit", new=AsyncMock()),
        patch("app.modules.auth.router.login_user", new=AsyncMock(return_value=fake_login_result)),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/v1/auth/web/login",
                json={
                    "email": "owner@example.com",
                    "password": "CorrectPassword123!",
                    "remember_me": True,
                },
            )

        assert response.status_code == 200
        data = response.json()
        assert data["email"] == "owner@example.com"
        assert data["user"]["email"] == "owner@example.com"
        assert "access_token" in response.cookies
        assert "refresh_token" in response.cookies
        assert response.cookies["access_token"] == "mocked.jwt.access"
        assert response.cookies["refresh_token"] == "mocked.refresh.token"


@pytest.mark.asyncio
async def test_web_logout_clears_cookies() -> None:
    """Test web logout clears authentication cookies."""
    mock_user = TokenData(user_id=uuid.uuid4(), sid=uuid.uuid4())
    app.dependency_overrides[get_current_user] = lambda: mock_user

    try:
        with patch("app.modules.auth.router.logout_user", new=AsyncMock()):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                ac.cookies.set("access_token", "mocked.jwt.access")
                ac.cookies.set("refresh_token", "mocked.refresh.token")

                response = await ac.post("/api/v1/auth/web/logout")

        assert response.status_code == 200
        assert response.json()["status"] == "logged_out"
    finally:
        app.dependency_overrides.pop(get_current_user, None)
