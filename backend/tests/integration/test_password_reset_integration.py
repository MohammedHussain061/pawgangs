"""Integration tests for password reset API endpoints, concurrency protection, and session revocation."""

import asyncio
import uuid
from collections.abc import Generator
from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.main import app
from app.modules.auth.models import User
from app.modules.auth.security import async_hash_password
from app.modules.email.provider import InMemoryEmailProvider, set_email_provider


@pytest.fixture(autouse=True)
def test_email_provider() -> Generator[InMemoryEmailProvider, None, None]:
    provider = InMemoryEmailProvider()
    set_email_provider(provider)
    yield provider
    provider.clear()


@pytest.mark.asyncio
async def test_complete_forgot_and_reset_password_flow(
    test_engine: AsyncEngine, test_email_provider: InMemoryEmailProvider
) -> None:
    """End-to-end integration test: request reset, receive email token, reset password, login with new password."""
    # 1. Create active test user in database
    unique_email = f"reset_test_{uuid.uuid4().hex[:8]}@example.com"
    old_pw = "OriginalPassword1234!"
    new_pw = "NewSuperSecretPassword2026!"

    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        user = User(
            id=uuid.uuid4(),
            email=unique_email,
            hashed_password=await async_hash_password(old_pw),
            status="active",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        session.add(user)
        await session.commit()

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        # 2. Verify initial login works with old password
        login_res = await client.post(
            "/api/v1/auth/login",
            json={"email": unique_email, "password": old_pw},
        )
        assert login_res.status_code == 200
        assert "access_token" in login_res.json()

        # 3. Call forgot-password endpoint
        forgot_res = await client.post(
            "/api/v1/auth/password/forgot",
            json={"email": unique_email},
        )
        assert forgot_res.status_code == 200
        assert "eligible account exists" in forgot_res.json()["message"]

        # 4. Extract token dispatched via email provider
        assert unique_email in test_email_provider.sent_resets
        raw_token = test_email_provider.sent_resets[unique_email]["token"]
        assert raw_token is not None

        # 5. Call password reset endpoint with new password
        reset_res = await client.post(
            "/api/v1/auth/password/reset",
            json={
                "token": raw_token,
                "new_password": new_pw,
                "confirm_password": new_pw,
            },
        )
        assert reset_res.status_code == 200
        assert "successfully" in reset_res.json()["message"]

        # 6. Verify old password is now rejected
        bad_login = await client.post(
            "/api/v1/auth/login",
            json={"email": unique_email, "password": old_pw},
        )
        assert bad_login.status_code == 401

        # 7. Verify new password is now accepted
        good_login = await client.post(
            "/api/v1/auth/login",
            json={"email": unique_email, "password": new_pw},
        )
        assert good_login.status_code == 200
        assert "access_token" in good_login.json()


@pytest.mark.asyncio
async def test_forgot_password_alias_endpoint(
    test_engine: AsyncEngine, test_email_provider: InMemoryEmailProvider
) -> None:
    """Verify POST /api/v1/auth/password/reset-challenges works identically to /forgot."""
    unique_email = f"alias_{uuid.uuid4().hex[:8]}@example.com"
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        user = User(
            id=uuid.uuid4(),
            email=unique_email,
            hashed_password=await async_hash_password("ValidPassword1234!"),
            status="active",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        session.add(user)
        await session.commit()

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        res = await client.post(
            "/api/v1/auth/password/reset-challenges",
            json={"email": unique_email},
        )
        assert res.status_code == 200
        assert "eligible account exists" in res.json()["message"]
        assert unique_email in test_email_provider.sent_resets


@pytest.mark.asyncio
async def test_oauth_only_account_protection_via_api(
    test_engine: AsyncEngine, test_email_provider: InMemoryEmailProvider
) -> None:
    """Google OAuth-only users (hashed_password IS NULL) must never receive reset emails or be exposed."""
    oauth_email = f"oauth_protect_{uuid.uuid4().hex[:8]}@gmail.com"
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        user = User(
            id=uuid.uuid4(),
            email=oauth_email,
            hashed_password=None,  # OAuth only!
            status="active",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        session.add(user)
        await session.commit()

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        res = await client.post(
            "/api/v1/auth/password/forgot",
            json={"email": oauth_email},
        )
        # Identical response
        assert res.status_code == 200
        assert "eligible account exists" in res.json()["message"]

        # No email dispatched!
        assert oauth_email not in test_email_provider.sent_resets


@pytest.mark.asyncio
async def test_concurrent_password_reset_requests(
    test_engine: AsyncEngine, test_email_provider: InMemoryEmailProvider
) -> None:
    """Atomic concurrency test: two parallel requests consuming the exact same token."""
    unique_email = f"concurrent_{uuid.uuid4().hex[:8]}@example.com"
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        user = User(
            id=uuid.uuid4(),
            email=unique_email,
            hashed_password=await async_hash_password("OriginalPassword1234!"),
            status="active",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        session.add(user)
        await session.commit()

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        await client.post(
            "/api/v1/auth/password/forgot",
            json={"email": unique_email},
        )
        raw_token = test_email_provider.sent_resets[unique_email]["token"]

        # Run two simultaneous reset requests
        task1 = client.post(
            "/api/v1/auth/password/reset",
            json={
                "token": raw_token,
                "new_password": "NewConcurrentPasswordA123!",
                "confirm_password": "NewConcurrentPasswordA123!",
            },
        )
        task2 = client.post(
            "/api/v1/auth/password/reset",
            json={
                "token": raw_token,
                "new_password": "NewConcurrentPasswordB123!",
                "confirm_password": "NewConcurrentPasswordB123!",
            },
        )

        res1, res2 = await asyncio.gather(task1, task2)

        # Exactly one must succeed (200), and the other must fail (400)
        statuses = {res1.status_code, res2.status_code}
        assert 200 in statuses
        assert 400 in statuses
