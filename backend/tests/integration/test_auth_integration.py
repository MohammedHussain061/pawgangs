"""Integration tests for auth module against PostgreSQL database."""

import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.mark.integration
@pytest.mark.asyncio
async def test_register_success():
    """Test successful registration creates pending user."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post(
            "/api/v1/auth/register",
            json={
                "email": "newuser@example.com",
                "password": "correct-horse-battery",
                "is_adult_confirmed": True,
                "consent_version": "v1.0",
            },
        )

    assert response.status_code == 201
    data = response.json()
    assert data["email"] == "newuser@example.com"
    assert data["status"] == "pending"
    assert "user_id" not in data


@pytest.mark.integration
@pytest.mark.asyncio
async def test_register_duplicate_email_prevents_enumeration():
    """Test that duplicate email doesn't reveal account existence."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # First registration
        await ac.post(
            "/api/v1/auth/register",
            json={
                "email": "duplicate@example.com",
                "password": "correct-horse-battery",
                "is_adult_confirmed": True,
                "consent_version": "v1.0",
            },
        )

        # Second registration with same email - should return same response
        response = await ac.post(
            "/api/v1/auth/register",
            json={
                "email": "duplicate@example.com",
                "password": "differentpassword",
                "is_adult_confirmed": True,
                "consent_version": "v1.0",
            },
        )

    assert response.status_code == 201
    data = response.json()
    assert data["email"] == "duplicate@example.com"
    assert data["status"] == "pending"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_register_case_insensitive_email_uniqueness():
    """Test that email uniqueness is case-insensitive."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Register with lowercase
        await ac.post(
            "/api/v1/auth/register",
            json={
                "email": "CaseTest@example.com",
                "password": "correct-horse-battery",
                "is_adult_confirmed": True,
                "consent_version": "v1.0",
            },
        )

        # Try to register with uppercase
        response = await ac.post(
            "/api/v1/auth/register",
            json={
                "email": "casetest@example.com",
                "password": "differentpassword",
                "is_adult_confirmed": True,
                "consent_version": "v1.0",
            },
        )

    # Should still return 201 but not create a new account
    assert response.status_code == 201
    data = response.json()
    assert data["email"] == "casetest@example.com"
    assert data["status"] == "pending"


@pytest.mark.integration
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


@pytest.mark.integration
@pytest.mark.asyncio
async def test_login_invalid_credentials():
    """Test login with invalid credentials returns 401."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post(
            "/api/v1/auth/login",
            json={
                "email": "nonexistent@example.com",
                "password": "wrongpassword",
            },
        )

    assert response.status_code == 401
    assert "Invalid credentials" in response.json()["detail"]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_login_unverified_account():
    """Test login before email verification fails."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Register first
        await ac.post(
            "/api/v1/auth/register",
            json={
                "email": "unverified@example.com",
                "password": "correct-horse-battery",
                "is_adult_confirmed": True,
                "consent_version": "v1.0",
            },
        )

        # Try to login before email verification
        response = await ac.post(
            "/api/v1/auth/login",
            json={
                "email": "unverified@example.com",
                "password": "correct-horse-battery",
            },
        )

    assert response.status_code == 401
    assert "not active" in response.json()["detail"].lower()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_refresh_invalid_token():
    """Test refresh with invalid token returns 401."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": "invalid.token.here"},
        )

    assert response.status_code == 401


@pytest.mark.integration
@pytest.mark.asyncio
async def test_logout_requires_auth():
    """Test logout requires authentication."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post(
            "/api/v1/auth/logout",
            json={"sid": str(uuid.uuid4())},
        )

    assert response.status_code == 401


@pytest.mark.integration
@pytest.mark.asyncio
async def test_me_requires_auth():
    """Test /me endpoint requires authentication."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/api/v1/auth/me")

    assert response.status_code == 401