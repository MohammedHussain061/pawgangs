"""Unit tests for auth router endpoints."""

import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.mark.asyncio
async def test_register_success():
    """Test successful registration."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post(
            "/api/v1/auth/register",
            json={
                "email": "newuser@example.com",
                "password": "correct-horse-battery-staple",
                "is_adult_confirmed": True,
                "consent_version": "v1.0",
            },
        )

    # Returns 201 to prevent enumeration
    assert response.status_code == 201
    data = response.json()
    assert data["email"] == "newuser@example.com"
    assert data["status"] == "pending"
    assert "user_id" not in data


@pytest.mark.asyncio
async def test_register_duplicate_email_prevents_enumeration():
    """Test that duplicate email produces indistinguishable response."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # First registration
        r1 = await ac.post(
            "/api/v1/auth/register",
            json={
                "email": "duplicate@example.com",
                "password": "correct-horse-battery-staple",
                "is_adult_confirmed": True,
                "consent_version": "v1.0",
            },
        )

        # Second registration with same email - should return completely indistinguishable response
        r2 = await ac.post(
            "/api/v1/auth/register",
            json={
                "email": "duplicate@example.com",
                "password": "differentpassword",
                "is_adult_confirmed": True,
                "consent_version": "v1.0",
            },
        )

    assert r1.status_code == r2.status_code == 201
    d1, d2 = r1.json(), r2.json()
    assert d1 == d2
    assert "user_id" not in d1



@pytest.mark.asyncio
async def test_register_invalid_email():
    """Test registration with invalid email."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post(
            "/api/v1/auth/register",
            json={
                "email": "invalid-email",
                "password": "password1234",
                "is_adult_confirmed": True,
                "consent_version": "v1.0",
            },
        )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_register_missing_adult_confirmation():
    """Test registration without adult confirmation."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post(
            "/api/v1/auth/register",
            json={
                "email": "user@example.com",
                "password": "password1234",
                "is_adult_confirmed": False,
                "consent_version": "v1.0",
            },
        )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_register_missing_consent():
    """Test registration without consent version."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post(
            "/api/v1/auth/register",
            json={
                "email": "user@example.com",
                "password": "password1234",
                "is_adult_confirmed": True,
                "consent_version": "",
            },
        )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_email_challenge_prevents_enumeration():
    """Test email verification challenge request doesn't reveal account existence."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Request for non-existent email
        response = await ac.post(
            "/api/v1/auth/email/verification-challenges",
            json={"email": "nonexistent@example.com"},
        )

    assert response.status_code == 202
    data = response.json()
    assert "verification email will be sent" in data["message"].lower()


@pytest.mark.asyncio
async def test_email_verify_invalid_challenge():
    """Test email verification with invalid challenge ID."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post(
            "/api/v1/auth/email/verify",
            json={
                "challenge_id": str(uuid.uuid4()),
                "otp": "123456",
            },
        )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_email_verify_malformed_otp_validation():
    """Test email verification with non-6-digit OTP rejected with 422."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post(
            "/api/v1/auth/email/verify",
            json={
                "challenge_id": str(uuid.uuid4()),
                "otp": "not-6-digits",
            },
        )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_login_invalid_credentials():
    """Test login with invalid credentials returns 401."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post(
            "/api/v1/auth/login",
            json={
                "email": "nonexistent@example.com",
                "password": "wrongpassword123",
            },
        )

    assert response.status_code == 401
    assert "Invalid credentials" in response.json()["detail"]


@pytest.mark.asyncio
async def test_login_password_length_validation():
    """Test login requires non-empty password (<= 128 chars) without enforcing creation min-length."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Empty password -> 422
        resp_empty = await ac.post(
            "/api/v1/auth/login",
            json={
                "email": "user@example.com",
                "password": "",
            },
        )
        assert resp_empty.status_code == 422

        # Short legacy password is NOT blocked at schema layer (reaches auth -> 401)
        resp_short = await ac.post(
            "/api/v1/auth/login",
            json={
                "email": "user@example.com",
                "password": "short",
            },
        )
        assert resp_short.status_code == 401

        # Too long (> 128) -> 422
        resp_long = await ac.post(
            "/api/v1/auth/login",
            json={
                "email": "user@example.com",
                "password": "x" * 129,
            },
        )
        assert resp_long.status_code == 422

        # Legacy whitespace password -> still accepted by login schema (reaches auth 401)
        resp_space = await ac.post(
            "/api/v1/auth/login",
            json={
                "email": "user@example.com",
                "password": "legacy pass word",
            },
        )
        assert resp_space.status_code == 401


@pytest.mark.asyncio
async def test_register_rejects_whitespace_passwords():
    """Registration must reject spaces, tabs, newlines, and other whitespace."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        for bad_pw in [
            "password with spaces!",
            "password\twith\ttabs!",
            "password\nnewline12!",
            "password\u00a0nbsp1234!",
        ]:
            resp = await ac.post(
                "/api/v1/auth/register",
                json={
                    "email": "ws@example.com",
                    "password": bad_pw,
                    "is_adult_confirmed": True,
                    "consent_version": "v1.0",
                },
            )
            assert resp.status_code == 422



@pytest.mark.asyncio
async def test_refresh_invalid_token():
    """Test refresh with invalid token returns 401."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": "invalid.token.here"},
        )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_logout_requires_auth():
    """Test logout requires authentication."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post(
            "/api/v1/auth/logout",
            json={"sid": str(uuid.uuid4())},
        )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_me_requires_auth():
    """Test /me endpoint requires authentication."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/api/v1/auth/me")

    assert response.status_code == 401