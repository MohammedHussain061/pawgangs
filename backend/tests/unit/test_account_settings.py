"""Unit tests for Owner Account Settings, password change, OAuth unlinking, and session revocation."""

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.modules.auth.models import OAuthIdentity, RefreshSession, User
from app.modules.auth.router import (
    change_password,
    get_account_status,
    logout_all_sessions,
    unlink_oauth_identity,
    update_account_settings,
)
from app.modules.auth.schemas import (
    ChangePasswordRequest,
    UpdateAccountSettingsRequest,
)
from app.modules.auth.security import (
    TokenData,
    async_hash_password,
    async_verify_password,
)


@pytest.fixture
async def db_session(test_engine: AsyncEngine) -> AsyncGenerator[AsyncSession, None]:
    async_session = async_sessionmaker(test_engine, expire_on_commit=False, class_=AsyncSession)
    async with async_session() as session:
        yield session


@pytest.mark.asyncio
async def test_get_account_status_with_password_and_oauth(db_session: AsyncSession) -> None:
    """get_account_status returns user details, has_password=True, and linked OAuth providers."""
    uid = uuid.uuid4()
    pwd_hash = await async_hash_password("CurrentPassword1234!")
    user = User(
        id=uid,
        email="owner_settings@example.com",
        hashed_password=pwd_hash,
        status="active",
        phone_number="+15551234567",
        is_whatsapp_enabled=True,
    )
    db_session.add(user)

    ident = OAuthIdentity(
        user_id=uid,
        provider="google",
        provider_subject="google-sub-12345",
        email="owner_settings@example.com",
    )
    db_session.add(ident)
    await db_session.commit()

    token_data = TokenData(user_id=uid, sid=uuid.uuid4())
    res = await get_account_status(current_user=token_data, db=db_session)

    assert res.email == "owner_settings@example.com"
    assert res.has_password is True
    assert "google" in res.linked_providers
    assert res.phone_number == "+15551234567"
    assert res.is_whatsapp_enabled is True


@pytest.mark.asyncio
async def test_update_account_settings_whatsapp_toggle(db_session: AsyncSession) -> None:
    """PATCH /me allows toggling is_whatsapp_enabled."""
    uid = uuid.uuid4()
    user = User(
        id=uid,
        email="toggle_wa@example.com",
        hashed_password=None,
        status="active",
        is_whatsapp_enabled=True,
    )
    db_session.add(user)
    await db_session.commit()

    token_data = TokenData(user_id=uid, sid=uuid.uuid4())

    # Toggle to False
    req = UpdateAccountSettingsRequest(is_whatsapp_enabled=False)
    res = await update_account_settings(request=req, current_user=token_data, db=db_session)
    assert res.is_whatsapp_enabled is False

    # Toggle back to True
    req = UpdateAccountSettingsRequest(is_whatsapp_enabled=True)
    res = await update_account_settings(request=req, current_user=token_data, db=db_session)
    assert res.is_whatsapp_enabled is True


@pytest.mark.asyncio
async def test_change_password_success(db_session: AsyncSession) -> None:
    """change_password verifies current password, sets new hash, and revokes other sessions."""
    uid = uuid.uuid4()
    cur_sid = uuid.uuid4()
    other_sid = uuid.uuid4()
    pwd_hash = await async_hash_password("OldPassword1234!")

    user = User(
        id=uid,
        email="pw_change@example.com",
        hashed_password=pwd_hash,
        status="active",
    )
    db_session.add(user)

    now = datetime.now(UTC)
    s1 = RefreshSession(
        user_id=uid,
        sid=cur_sid,
        token_hash="hash1",
        token_family_id=uuid.uuid4(),
        consumer_state="active",
        expires_at=now + timedelta(days=30),
        absolute_expires_at=now + timedelta(days=30),
    )
    s2 = RefreshSession(
        user_id=uid,
        sid=other_sid,
        token_hash="hash2",
        token_family_id=uuid.uuid4(),
        consumer_state="active",
        expires_at=now + timedelta(days=30),
        absolute_expires_at=now + timedelta(days=30),
    )
    db_session.add_all([s1, s2])
    await db_session.commit()

    token_data = TokenData(user_id=uid, sid=cur_sid)
    req = ChangePasswordRequest(
        current_password="OldPassword1234!",
        new_password="NewSecurePassword2026!",
        confirm_password="NewSecurePassword2026!",
    )

    mock_request = AsyncMock()
    mock_request.client.host = "127.0.0.1"
    mock_redis = AsyncMock()

    res = await change_password(
        http_request=mock_request,
        request=req,
        current_user=token_data,
        db=db_session,
        redis_conn=mock_redis,
    )

    assert "Password updated successfully" in res.message

    # Verify new password works in DB
    await db_session.refresh(user)
    assert user.hashed_password is not None
    assert await async_verify_password("NewSecurePassword2026!", user.hashed_password)
    assert not await async_verify_password("OldPassword1234!", user.hashed_password)

    # Verify other session was revoked while current session remained active
    await db_session.refresh(s1)
    await db_session.refresh(s2)
    assert s1.consumer_state == "active"
    assert s2.consumer_state == "revoked"

    # Verify Redis blocklist set for other_sid with 960s TTL
    mock_redis.set.assert_called_with(f"revoked:token:{other_sid}", "1", ex=960)


@pytest.mark.asyncio
async def test_change_password_invalid_current_password(db_session: AsyncSession) -> None:
    """change_password rejects incorrect current password with 400."""
    uid = uuid.uuid4()
    pwd_hash = await async_hash_password("RealPassword1234!")
    user = User(
        id=uid,
        email="wrong_cur_pw@example.com",
        hashed_password=pwd_hash,
        status="active",
    )
    db_session.add(user)
    await db_session.commit()

    token_data = TokenData(user_id=uid, sid=uuid.uuid4())
    req = ChangePasswordRequest(
        current_password="WrongCurrentPassword!",
        new_password="NewPassword123456!",
        confirm_password="NewPassword123456!",
    )

    mock_request = AsyncMock()
    mock_request.client.host = "127.0.0.1"
    mock_redis = AsyncMock()

    with pytest.raises(HTTPException) as exc:
        await change_password(
            http_request=mock_request,
            request=req,
            current_user=token_data,
            db=db_session,
            redis_conn=mock_redis,
        )
    assert exc.value.status_code == 400
    assert "Incorrect current password" in exc.value.detail


@pytest.mark.asyncio
async def test_change_password_oauth_only_user(db_session: AsyncSession) -> None:
    """OAuth-only account (hashed_password is None) rejects password change with 400."""
    uid = uuid.uuid4()
    user = User(
        id=uid,
        email="oauth_user@example.com",
        hashed_password=None,
        status="active",
    )
    db_session.add(user)
    await db_session.commit()

    token_data = TokenData(user_id=uid, sid=uuid.uuid4())
    req = ChangePasswordRequest(
        current_password="DummyPassword123!",
        new_password="NewPassword123456!",
        confirm_password="NewPassword123456!",
    )

    mock_request = AsyncMock()
    mock_request.client.host = "127.0.0.1"
    mock_redis = AsyncMock()

    with pytest.raises(HTTPException) as exc:
        await change_password(
            http_request=mock_request,
            request=req,
            current_user=token_data,
            db=db_session,
            redis_conn=mock_redis,
        )
    assert exc.value.status_code == 400
    assert "secured via OAuth" in exc.value.detail


@pytest.mark.asyncio
async def test_safe_unlink_provider_success_when_has_password(db_session: AsyncSession) -> None:
    """User with a password can safely unlink their Google OAuth identity."""
    uid = uuid.uuid4()
    pwd_hash = await async_hash_password("Password123456!")
    user = User(
        id=uid,
        email="unlink_pwd@example.com",
        hashed_password=pwd_hash,
        status="active",
    )
    db_session.add(user)

    ident = OAuthIdentity(
        user_id=uid,
        provider="google",
        provider_subject="google-sub-999",
        email="unlink_pwd@example.com",
    )
    db_session.add(ident)
    await db_session.commit()

    token_data = TokenData(user_id=uid, sid=uuid.uuid4())
    res = await unlink_oauth_identity(provider="google", current_user=token_data, db=db_session)
    assert res.status == "unlinked"
    assert res.provider == "google"


@pytest.mark.asyncio
async def test_safe_unlink_provider_rejected_when_only_auth_method(db_session: AsyncSession) -> None:
    """OAuth-only user cannot unlink their single OAuth identity (anti-lockout rule)."""
    uid = uuid.uuid4()
    user = User(
        id=uid,
        email="lockout_protect@example.com",
        hashed_password=None,
        status="active",
    )
    db_session.add(user)

    ident = OAuthIdentity(
        user_id=uid,
        provider="google",
        provider_subject="google-sub-unique",
        email="lockout_protect@example.com",
    )
    db_session.add(ident)
    await db_session.commit()

    token_data = TokenData(user_id=uid, sid=uuid.uuid4())
    with pytest.raises(HTTPException) as exc:
        await unlink_oauth_identity(provider="google", current_user=token_data, db=db_session)
    assert exc.value.status_code == 400
    assert "only authentication method" in exc.value.detail


@pytest.mark.asyncio
async def test_logout_all_sessions(db_session: AsyncSession) -> None:
    """logout_all_sessions revokes all sessions in DB, blocklists in Redis, and clears cookies."""
    uid = uuid.uuid4()
    sid1 = uuid.uuid4()
    sid2 = uuid.uuid4()

    user = User(
        id=uid,
        email="logout_all@example.com",
        status="active",
    )
    db_session.add(user)

    now = datetime.now(UTC)
    s1 = RefreshSession(
        user_id=uid,
        sid=sid1,
        token_hash="h1",
        token_family_id=uuid.uuid4(),
        consumer_state="active",
        expires_at=now + timedelta(days=30),
        absolute_expires_at=now + timedelta(days=30),
    )
    s2 = RefreshSession(
        user_id=uid,
        sid=sid2,
        token_hash="h2",
        token_family_id=uuid.uuid4(),
        consumer_state="active",
        expires_at=now + timedelta(days=30),
        absolute_expires_at=now + timedelta(days=30),
    )
    db_session.add_all([s1, s2])
    await db_session.commit()

    token_data = TokenData(user_id=uid, sid=sid1)
    mock_response = MagicMock()
    mock_redis = AsyncMock()

    res = await logout_all_sessions(
        response=mock_response,
        current_user=token_data,
        db=db_session,
        redis_conn=mock_redis,
    )

    assert res.status == "logged_out_all"
    assert res.revoked_count == 2

    # Check DB state
    await db_session.refresh(s1)
    await db_session.refresh(s2)
    assert s1.consumer_state == "revoked"
    assert s2.consumer_state == "revoked"

    # Check cookies cleared
    mock_response.delete_cookie.assert_any_call(key="access_token", path="/")
    mock_response.delete_cookie.assert_any_call(key="refresh_token", path="/api/v1/auth")
