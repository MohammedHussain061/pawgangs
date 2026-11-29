"""Integration tests for Google and Apple OAuth endpoints."""

import urllib.parse
import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.infrastructure.db import get_db
from app.infrastructure.redis import get_redis
from app.main import app
from app.modules.auth.models import OAuthIdentity, User
from app.modules.auth.oauth import OAuthAccountCollisionError
from app.modules.auth.router import _get_safe_redirect
from app.modules.auth.security import TokenData, get_current_user


@pytest.fixture
def mock_redis_store():
    """In-memory Redis store for OAuth states."""
    store = {}
    mock_redis = AsyncMock()

    async def _set(key, val, ex=None):
        store[key] = val

    async def _get(key):
        return store.get(key)

    async def _delete(key):
        store.pop(key, None)

    mock_redis.set = _set
    mock_redis.get = _get
    mock_redis.delete = _delete
    return mock_redis, store


@pytest.mark.asyncio
async def test_oauth_google_authorize_redirect(mock_redis_store):
    """Verify Google authorize endpoint redirects to accounts.google.com with PKCE and state."""
    mock_redis, _ = mock_redis_store

    with (
        patch.object(settings, "GOOGLE_CLIENT_ID", "test-google-client-id"),
        patch("app.modules.auth.router.check_rate_limit", new=AsyncMock()),
    ):
        app.dependency_overrides[get_redis] = lambda: mock_redis
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                response = await ac.get("/api/v1/auth/google/start", follow_redirects=False)

            assert response.status_code == 302
            location = response.headers["location"]
            assert location.startswith("https://accounts.google.com/o/oauth2/v2/auth")
            parsed = urllib.parse.urlparse(location)
            params = urllib.parse.parse_qs(parsed.query)

            assert params["client_id"] == ["test-google-client-id"]
            assert params["response_type"] == ["code"]
            assert params["code_challenge_method"] == ["S256"]
            assert "state" in params
            assert "nonce" in params
            assert "code_challenge" in params
        finally:
            app.dependency_overrides.pop(get_redis, None)


@pytest.mark.asyncio
async def test_oauth_google_callback_cancellation():
    """Verify Google callback cancellation redirects to the frontend sign-in route."""
    with patch.object(settings, "FRONTEND_BASE_URL", "http://localhost:8080"):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/auth/google/callback?error=access_denied",
                follow_redirects=False,
            )

    assert response.status_code == 302
    assert response.headers["location"] == "http://localhost:8080/sign-in?error=access_denied"


def test_safe_redirect_resolves_frontend_relative_path_and_query():
    with patch.object(settings, "FRONTEND_BASE_URL", "http://localhost:8080/"):
        assert _get_safe_redirect("/dashboard?tab=pets") == (
            "http://localhost:8080/dashboard?tab=pets"
        )


def test_safe_redirect_rejects_external_origin():
    with patch.object(settings, "FRONTEND_BASE_URL", "http://localhost:8080"):
        assert _get_safe_redirect("https://attacker.example/path") == (
            "http://localhost:8080/dashboard"
        )


@pytest.mark.asyncio
async def test_google_callback_missing_parameters_redirects_to_frontend_sign_in():
    with patch.object(settings, "FRONTEND_BASE_URL", "http://localhost:8080"):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            response = await ac.get(
                "/api/v1/auth/google/callback",
                follow_redirects=False,
            )

    assert response.status_code == 302
    assert response.headers["location"] == (
        "http://localhost:8080/sign-in?error=invalid_callback"
    )


@pytest.mark.asyncio
async def test_oauth_google_callback_success_sets_cookies(mock_redis_store):
    """Verify successful Google callback sets HttpOnly auth cookies and redirects to dashboard."""
    mock_redis, _ = mock_redis_store
    fake_user = User(
        id=uuid.uuid4(),
        email="googleuser@example.com",
        status="active",
    )
    fake_session = {
        "access_token": "mock.jwt.token",
        "refresh_token": "mock.refresh.token",
        "token_type": "bearer",
        "expires_in": 900,
        "user_id": str(fake_user.id),
        "email": fake_user.email,
    }

    state_payload = {
        "provider": "google",
        "action": "login",
        "nonce": "test-nonce",
        "code_verifier": "test-verifier",
        "redirect_url": "/dashboard",
    }

    with (
        patch.object(settings, "FRONTEND_BASE_URL", "http://localhost:8080"),
        patch("app.modules.auth.router.verify_and_consume_oauth_state", new=AsyncMock(return_value=state_payload)),
        patch("app.modules.auth.router.exchange_google_code", new=AsyncMock(return_value={"id_token": "mock.id.token"})),
        patch("app.modules.auth.router.verify_google_id_token", return_value={"sub": "g123", "email": fake_user.email, "email_verified": True}),
        patch("app.modules.auth.router.authenticate_or_link_oauth_user", new=AsyncMock(return_value=(fake_user, "authenticated"))),
        patch("app.modules.auth.router.create_session_for_user", new=AsyncMock(return_value=fake_session)),
    ):
        app.dependency_overrides[get_redis] = lambda: mock_redis
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                response = await ac.get(
                    "/api/v1/auth/google/callback?code=mock_auth_code&state=mock_state",
                    follow_redirects=False,
                )

            assert response.status_code == 302
            assert response.headers["location"] == "http://localhost:8080/dashboard"
            assert "access_token" in response.cookies
            assert "refresh_token" in response.cookies
            assert response.cookies["access_token"] == "mock.jwt.token"
            assert all(
                "httponly" in cookie.lower()
                for cookie in response.headers.get_list("set-cookie")
            )
        finally:
            app.dependency_overrides.pop(get_redis, None)


@pytest.mark.asyncio
async def test_oauth_google_callback_collision_redirects_with_email(mock_redis_store):
    """Verify account collision redirects to login with account_exists_link_required error."""
    mock_redis, _ = mock_redis_store
    state_payload = {
        "provider": "google",
        "action": "login",
        "nonce": "test-nonce",
        "code_verifier": "test-verifier",
        "redirect_url": "/dashboard",
    }

    collision_err = OAuthAccountCollisionError("Account exists", email="existing@example.com")

    with (
        patch("app.modules.auth.router.verify_and_consume_oauth_state", new=AsyncMock(return_value=state_payload)),
        patch("app.modules.auth.router.exchange_google_code", new=AsyncMock(return_value={"id_token": "mock.id.token"})),
        patch("app.modules.auth.router.verify_google_id_token", return_value={"sub": "g123", "email": "existing@example.com", "email_verified": True}),
        patch("app.modules.auth.router.authenticate_or_link_oauth_user", side_effect=collision_err),
    ):
        app.dependency_overrides[get_redis] = lambda: mock_redis
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                response = await ac.get(
                    "/api/v1/auth/oauth/google/callback?code=mock_code&state=mock_state",
                    follow_redirects=False,
                )

            assert response.status_code == 302
            assert "/sign-in?error=account_exists_link_required&email=existing%40example.com" in response.headers["location"]
            assert "access_token" not in response.cookies
        finally:
            app.dependency_overrides.pop(get_redis, None)


@pytest.mark.asyncio
async def test_oauth_apple_authorize_redirect(mock_redis_store):
    """Verify Apple authorize endpoint redirects to appleid.apple.com with state and nonce."""
    mock_redis, _ = mock_redis_store

    with (
        patch.object(settings, "APPLE_CLIENT_ID", "com.furever.apple.service"),
        patch("app.modules.auth.router.check_rate_limit", new=AsyncMock()),
    ):
        app.dependency_overrides[get_redis] = lambda: mock_redis
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                response = await ac.get("/api/v1/auth/oauth/apple/authorize", follow_redirects=False)

            assert response.status_code == 302
            location = response.headers["location"]
            assert location.startswith("https://appleid.apple.com/auth/authorize")
            parsed = urllib.parse.urlparse(location)
            params = urllib.parse.parse_qs(parsed.query)

            assert params["client_id"] == ["com.furever.apple.service"]
            assert params["response_mode"] == ["form_post"]
            assert "state" in params
            assert "nonce" in params
        finally:
            app.dependency_overrides.pop(get_redis, None)


@pytest.mark.asyncio
async def test_oauth_apple_callback_form_post_success(mock_redis_store):
    """Verify Apple form_post callback issues session cookies and redirects to dashboard."""
    mock_redis, _ = mock_redis_store
    fake_user = User(
        id=uuid.uuid4(),
        email="appleuser@privaterelay.appleid.com",
        status="active",
    )
    fake_session = {
        "access_token": "apple.jwt.token",
        "refresh_token": "apple.refresh.token",
        "token_type": "bearer",
        "expires_in": 900,
        "user_id": str(fake_user.id),
        "email": fake_user.email,
    }

    state_payload = {
        "provider": "apple",
        "action": "login",
        "nonce": "apple-nonce",
        "redirect_url": "/dashboard",
    }

    with (
        patch.object(settings, "FRONTEND_BASE_URL", "http://localhost:8080"),
        patch("app.modules.auth.router.verify_and_consume_oauth_state", new=AsyncMock(return_value=state_payload)),
        patch("app.modules.auth.router.verify_apple_id_token", return_value={"sub": "a999", "email": fake_user.email, "email_verified": True}),
        patch("app.modules.auth.router.authenticate_or_link_oauth_user", new=AsyncMock(return_value=(fake_user, "created"))),
        patch("app.modules.auth.router.create_session_for_user", new=AsyncMock(return_value=fake_session)),
    ):
        app.dependency_overrides[get_redis] = lambda: mock_redis
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                response = await ac.post(
                    "/api/v1/auth/oauth/apple/callback",
                    data={
                        "code": "mock_apple_code",
                        "state": "mock_apple_state",
                        "id_token": "mock.apple.id_token",
                    },
                    follow_redirects=False,
                )

            assert response.status_code == 302
            assert response.headers["location"] == "http://localhost:8080/dashboard"
            assert response.cookies["access_token"] == "apple.jwt.token"
            assert response.cookies["refresh_token"] == "apple.refresh.token"
        finally:
            app.dependency_overrides.pop(get_redis, None)


@pytest.mark.asyncio
async def test_api_oauth_google_direct(mock_redis_store):
    """Verify direct API POST /api/v1/auth/oauth/google returns JSON token response."""
    mock_redis, _ = mock_redis_store
    fake_user = User(
        id=uuid.uuid4(),
        email="apiuser@example.com",
        status="active",
    )
    fake_session = {
        "access_token": "api.jwt.token",
        "refresh_token": "api.refresh.token",
        "token_type": "bearer",
        "expires_in": 900,
        "user_id": str(fake_user.id),
        "email": fake_user.email,
    }

    state_payload = {"provider": "google", "action": "login", "nonce": "nonce1"}

    with (
        patch("app.modules.auth.router.check_rate_limit", new=AsyncMock()),
        patch("app.modules.auth.router.verify_and_consume_oauth_state", new=AsyncMock(return_value=state_payload)),
        patch("app.modules.auth.router.exchange_google_code", new=AsyncMock(return_value={"id_token": "mock.id"})),
        patch("app.modules.auth.router.verify_google_id_token", return_value={"sub": "g456", "email": fake_user.email, "email_verified": True}),
        patch("app.modules.auth.router.authenticate_or_link_oauth_user", new=AsyncMock(return_value=(fake_user, "authenticated"))),
        patch("app.modules.auth.router.create_session_for_user", new=AsyncMock(return_value=fake_session)),
    ):
        app.dependency_overrides[get_redis] = lambda: mock_redis
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                response = await ac.post(
                    "/api/v1/auth/oauth/google",
                    json={
                        "code": "code123",
                        "code_verifier": "verifier123",
                        "state": "state123",
                    },
                )

            assert response.status_code == 200
            data = response.json()
            assert data["access_token"] == "api.jwt.token"
            assert data["refresh_token"] == "api.refresh.token"
            assert data["token_type"] == "bearer"
        finally:
            app.dependency_overrides.pop(get_redis, None)


@pytest.mark.asyncio
async def test_oauth_identities_listing():
    """Verify GET /api/v1/auth/oauth/identities returns connected provider identities."""
    user_id = uuid.uuid4()
    token_data = TokenData(user_id=user_id, sid=uuid.uuid4())

    fake_ident = OAuthIdentity(
        id=uuid.uuid4(),
        user_id=user_id,
        provider="google",
        provider_subject="g12345",
        email="user@gmail.com",
        created_at=datetime.now(UTC),
    )

    mock_db = AsyncMock()
    mock_res = MagicMock()
    mock_res.scalars.return_value.all.return_value = [fake_ident]
    mock_db.execute = AsyncMock(return_value=mock_res)

    app.dependency_overrides[get_current_user] = lambda: token_data
    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            response = await ac.get("/api/v1/auth/oauth/identities")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["provider"] == "google"
        assert data[0]["email"] == "user@gmail.com"
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_oauth_google_credential_success_sets_cookies(mock_redis_store):
    """Verify Google Identity Services ID-token login sets HttpOnly cookies and enforces consent."""
    mock_redis, _ = mock_redis_store
    fake_user = User(id=uuid.uuid4(), email="gis@example.com", status="active")
    fake_session = {
        "access_token": "mock.jwt.token",
        "refresh_token": "mock.refresh.token",
        "token_type": "bearer",
        "expires_in": 900,
    }

    with (
        patch(
            "app.modules.auth.router.verify_google_id_token",
            return_value={"sub": "g-gis-123", "email": "gis@example.com", "email_verified": True},
        ),
        patch(
            "app.modules.auth.router.authenticate_or_link_oauth_user",
            new=AsyncMock(return_value=(fake_user, "created")),
        ),
        patch(
            "app.modules.auth.router.create_session_for_user",
            new=AsyncMock(return_value=fake_session),
        ),
    ):
        app.dependency_overrides[get_redis] = lambda: mock_redis
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                resp = await ac.post(
                    "/api/v1/auth/oauth/google/credential",
                    json={
                        "credential": "eyJhbGciOiJSUzI1NiJ9.mock.sig",
                        "is_adult_confirmed": True,
                        "consent_version": "v1.0",
                    },
                )
            assert resp.status_code == 200
            assert resp.json()["status"] == "authenticated"
            assert resp.cookies["access_token"] == "mock.jwt.token"
            assert resp.cookies["refresh_token"] == "mock.refresh.token"
        finally:
            app.dependency_overrides.pop(get_redis, None)


@pytest.mark.asyncio
async def test_oauth_google_credential_requires_consent_and_rejects_invalid_token(mock_redis_store):
    """Verify Google GIS endpoint rejects missing consent (422), collisions (409), and invalid tokens (401)."""
    from app.modules.auth.oauth import OAuthConsentRequiredError

    mock_redis, _ = mock_redis_store
    app.dependency_overrides[get_redis] = lambda: mock_redis
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            with (
                patch(
                    "app.modules.auth.router.verify_google_id_token",
                    return_value={"sub": "g-new", "email": "newgis@example.com", "email_verified": True},
                ),
                patch(
                    "app.modules.auth.router.authenticate_or_link_oauth_user",
                    side_effect=OAuthConsentRequiredError("Consent required"),
                ),
            ):
                resp_consent = await ac.post(
                    "/api/v1/auth/oauth/google/credential",
                    json={"credential": "eyJhbGciOiJSUzI1NiJ9.mock.sig"},
                )
                assert resp_consent.status_code == 422

            with (
                patch(
                    "app.modules.auth.router.verify_google_id_token",
                    return_value={"sub": "g-col", "email": "local@example.com", "email_verified": True},
                ),
                patch(
                    "app.modules.auth.router.authenticate_or_link_oauth_user",
                    side_effect=OAuthAccountCollisionError("Account exists", email="local@example.com"),
                ),
            ):
                resp_col = await ac.post(
                    "/api/v1/auth/oauth/google/credential",
                    json={"credential": "eyJhbGciOiJSUzI1NiJ9.mock.sig"},
                )
                assert resp_col.status_code == 409

            with patch(
                "app.modules.auth.router.verify_google_id_token",
                side_effect=ValueError("Google account email is not verified"),
            ):
                resp_bad = await ac.post(
                    "/api/v1/auth/oauth/google/credential",
                    json={"credential": "eyJhbGciOiJSUzI1NiJ9.bad.sig"},
                )
                assert resp_bad.status_code == 401
    finally:
        app.dependency_overrides.pop(get_redis, None)
