"""Unit tests for password reset functionality, security guarantees, and token lifecycle."""

import hashlib
import uuid
from collections.abc import AsyncGenerator, Generator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.modules.auth.models import PasswordResetChallenge, RefreshSession, User
from app.modules.auth.schemas import (
    COMMON_WEAK_PASSWORDS,
    ForgotPasswordRequest,
    ResetPasswordRequest,
)
from app.modules.auth.security import async_hash_password, async_verify_password
from app.modules.auth.services import (
    GENERIC_FORGOT_PASSWORD_MESSAGE,
    request_password_reset,
    reset_password_with_token,
)
from app.modules.email.provider import InMemoryEmailProvider, set_email_provider


@pytest.fixture(autouse=True)
def mock_email_provider() -> Generator[InMemoryEmailProvider, None, None]:
    provider = InMemoryEmailProvider()
    set_email_provider(provider)
    yield provider
    provider.clear()


@pytest.fixture
async def db_session(test_engine: AsyncEngine) -> AsyncGenerator[AsyncSession, None]:
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        yield session


class TestPasswordResetSchemas:
    """Test schema validation and password policy."""

    def test_forgot_password_schema_valid_email(self) -> None:
        req = ForgotPasswordRequest(email="owner@example.com")
        assert req.email == "owner@example.com"

    def test_forgot_password_schema_invalid_email(self) -> None:
        with pytest.raises(ValidationError):
            ForgotPasswordRequest(email="not-an-email")

    def test_reset_password_schema_valid(self) -> None:
        req = ResetPasswordRequest(
            token="a" * 32,
            new_password="ValidSecurePassword2026!",
            confirm_password="ValidSecurePassword2026!",
        )
        assert req.new_password == "ValidSecurePassword2026!"

    def test_reset_password_schema_too_short(self) -> None:
        with pytest.raises(ValidationError) as exc:
            ResetPasswordRequest(
                token="a" * 32,
                new_password="Short1!",
                confirm_password="Short1!",
            )
        assert "String should have at least 15 characters" in str(exc.value)

    def test_reset_password_schema_mismatch(self) -> None:
        with pytest.raises(ValidationError) as exc:
            ResetPasswordRequest(
                token="a" * 32,
                new_password="ValidSecurePassword2026!",
                confirm_password="DifferentPassword2026!",
            )
        assert "Passwords do not match" in str(exc.value)

    def test_reset_password_rejects_common_passwords(self) -> None:
        for weak in [w for w in COMMON_WEAK_PASSWORDS if len(w) >= 15]:
            with pytest.raises(ValidationError) as exc:
                ResetPasswordRequest(
                    token="a" * 32,
                    new_password=weak,
                    confirm_password=weak,
                )
            assert "Password is too common or easily guessable" in str(exc.value)

    def test_reset_password_rejects_whitespace(self) -> None:
        for bad_pw in ["Valid Pass 2026!!", "Valid\tPass2026!!", "Valid\nPass2026!!"]:
            with pytest.raises(ValidationError) as exc:
                ResetPasswordRequest(
                    token="a" * 32,
                    new_password=bad_pw,
                    confirm_password=bad_pw,
                )
            assert "cannot contain spaces or whitespace" in str(exc.value)

    def test_reset_password_rejects_repetitive_passwords(self) -> None:
        with pytest.raises(ValidationError) as exc:
            ResetPasswordRequest(
                token="a" * 32,
                new_password="aaaaaaaaaaaaaaa",
                confirm_password="aaaaaaaaaaaaaaa",
            )
        assert "Password is too simple or repetitive" in str(exc.value)


class TestPasswordResetService:
    """Test core password reset service functions."""

    @pytest.mark.asyncio
    async def test_forgot_password_unknown_email_returns_generic_message(
        self, db_session: AsyncSession, mock_email_provider: InMemoryEmailProvider
    ) -> None:
        mock_redis = AsyncMock()
        mock_redis.eval.return_value = [1, 1, 900]

        res = await request_password_reset(
            db_session,
            mock_redis,
            email="unknown_user@example.com",
            client_ip="192.168.1.100",
        )

        assert res["message"] == GENERIC_FORGOT_PASSWORD_MESSAGE
        # Verify no email was sent
        assert len(mock_email_provider.sent_resets) == 0

    @pytest.mark.asyncio
    async def test_forgot_password_oauth_only_user_suppresses_reset(
        self, db_session: AsyncSession, mock_email_provider: InMemoryEmailProvider
    ) -> None:
        """CRITICAL: Google OAuth-only accounts (hashed_password IS NULL) must never receive reset emails."""
        mock_redis = AsyncMock()
        mock_redis.eval.return_value = [1, 1, 900]

        oauth_user = User(
            id=uuid.uuid4(),
            email="oauth_only@gmail.com",
            hashed_password=None,  # OAuth-only user
            status="active",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        db_session.add(oauth_user)
        await db_session.commit()

        res = await request_password_reset(
            db_session,
            mock_redis,
            email="oauth_only@gmail.com",
            client_ip="192.168.1.100",
        )

        assert res["message"] == GENERIC_FORGOT_PASSWORD_MESSAGE
        # No email sent!
        assert len(mock_email_provider.sent_resets) == 0

        # No challenges inserted!
        from sqlalchemy import select
        stmt = select(PasswordResetChallenge).where(PasswordResetChallenge.user_id == oauth_user.id)
        result = await db_session.execute(stmt)
        assert result.scalar_one_or_none() is None

    @pytest.mark.asyncio
    async def test_forgot_password_pending_user_suppresses_reset(
        self, db_session: AsyncSession, mock_email_provider: InMemoryEmailProvider
    ) -> None:
        mock_redis = AsyncMock()
        mock_redis.eval.return_value = [1, 1, 900]

        pw_hash = await async_hash_password("ExistingPassword123!")
        pending_user = User(
            id=uuid.uuid4(),
            email="pending_owner@example.com",
            hashed_password=pw_hash,
            status="pending",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        db_session.add(pending_user)
        await db_session.commit()

        res = await request_password_reset(
            db_session,
            mock_redis,
            email="pending_owner@example.com",
            client_ip="192.168.1.100",
        )

        assert res["message"] == GENERIC_FORGOT_PASSWORD_MESSAGE
        assert len(mock_email_provider.sent_resets) == 0

    @pytest.mark.asyncio
    async def test_forgot_password_active_user_success(
        self, db_session: AsyncSession, mock_email_provider: InMemoryEmailProvider
    ) -> None:
        mock_redis = AsyncMock()
        mock_redis.eval.return_value = [1, 1, 900]

        pw_hash = await async_hash_password("OldPassword1234!")
        user = User(
            id=uuid.uuid4(),
            email="active_owner@example.com",
            hashed_password=pw_hash,
            status="active",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        db_session.add(user)
        await db_session.commit()

        res = await request_password_reset(
            db_session,
            mock_redis,
            email="active_owner@example.com",
            client_ip="192.168.1.100",
            base_url="http://localhost:8000",
        )

        assert res["message"] == GENERIC_FORGOT_PASSWORD_MESSAGE
        assert "active_owner@example.com" in mock_email_provider.sent_resets

        reset_data = mock_email_provider.sent_resets["active_owner@example.com"]
        raw_token = reset_data["token"]
        reset_url = reset_data["url"]

        assert raw_token is not None
        assert reset_url == f"http://localhost:8000/reset-password.html#token={raw_token}"

        # Verify challenge record in database
        from sqlalchemy import select
        stmt = select(PasswordResetChallenge).where(PasswordResetChallenge.user_id == user.id)
        challenges = (await db_session.execute(stmt)).scalars().all()
        assert len(challenges) == 1
        challenge = challenges[0]

        # Verify token is hashed with SHA-256 in DB
        expected_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        assert challenge.token_hash == expected_hash
        assert challenge.consumer_state == "active"
        assert challenge.expires_at > datetime.now(UTC)

    @pytest.mark.asyncio
    async def test_subsequent_forgot_password_invalidates_prior_active_tokens(
        self, db_session: AsyncSession, mock_email_provider: InMemoryEmailProvider
    ) -> None:
        mock_redis = AsyncMock()
        mock_redis.eval.return_value = [1, 1, 900]

        pw_hash = await async_hash_password("OldPassword1234!")
        user = User(
            id=uuid.uuid4(),
            email="owner_repeat@example.com",
            hashed_password=pw_hash,
            status="active",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        db_session.add(user)
        await db_session.commit()

        # First request
        await request_password_reset(
            db_session,
            mock_redis,
            email="owner_repeat@example.com",
            client_ip="192.168.1.100",
        )
        token_1 = mock_email_provider.latest_reset_token

        # Second request
        await request_password_reset(
            db_session,
            mock_redis,
            email="owner_repeat@example.com",
            client_ip="192.168.1.100",
        )
        token_2 = mock_email_provider.latest_reset_token

        assert token_1 != token_2
        assert token_1 is not None
        assert token_2 is not None

        # Token 1 should now be revoked in DB
        from sqlalchemy import select
        stmt1 = select(PasswordResetChallenge).where(
            PasswordResetChallenge.token_hash == hashlib.sha256(token_1.encode()).hexdigest()
        )
        c1 = (await db_session.execute(stmt1)).scalar_one()
        assert c1.consumer_state == "revoked"

        # Token 2 should be active
        stmt2 = select(PasswordResetChallenge).where(
            PasswordResetChallenge.token_hash == hashlib.sha256(token_2.encode()).hexdigest()
        )
        c2 = (await db_session.execute(stmt2)).scalar_one()
        assert c2.consumer_state == "active"

    @pytest.mark.asyncio
    async def test_reset_password_success_and_session_revocation(
        self, db_session: AsyncSession, mock_email_provider: InMemoryEmailProvider
    ) -> None:
        mock_redis = AsyncMock()
        mock_redis.eval.return_value = [1, 1, 900]

        pw_hash = await async_hash_password("OldPassword1234!")
        user = User(
            id=uuid.uuid4(),
            email="owner_reset_success@example.com",
            hashed_password=pw_hash,
            status="active",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        db_session.add(user)
        await db_session.flush()

        # Add an active refresh session for this user
        sid = uuid.uuid4()
        session = RefreshSession(
            id=uuid.uuid4(),
            user_id=user.id,
            token_hash="fakehash123456",
            token_family_id=uuid.uuid4(),
            consumer_state="active",
            expires_at=datetime.now(UTC) + timedelta(days=30),
            absolute_expires_at=datetime.now(UTC) + timedelta(days=90),
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
            sid=sid,
        )
        db_session.add(session)
        await db_session.commit()

        # Request reset
        await request_password_reset(
            db_session,
            mock_redis,
            email="owner_reset_success@example.com",
            client_ip="192.168.1.100",
        )
        raw_token = mock_email_provider.latest_reset_token
        assert raw_token is not None

        # Reset password
        res = await reset_password_with_token(
            db_session,
            mock_redis,
            token=raw_token,
            new_password="BrandNewPassword2026!",
        )

        assert "successfully" in res["message"]

        # 1. User's password was updated
        await db_session.refresh(user)
        assert user.hashed_password is not None
        assert await async_verify_password("BrandNewPassword2026!", user.hashed_password)
        assert not await async_verify_password("OldPassword1234!", user.hashed_password)

        # 2. Token challenge is marked consumed
        token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
        from sqlalchemy import select
        c_stmt = select(PasswordResetChallenge).where(PasswordResetChallenge.token_hash == token_hash)
        challenge = (await db_session.execute(c_stmt)).scalar_one()
        assert challenge.consumer_state == "consumed"
        assert challenge.consumed_at is not None

        # 3. Refresh session was revoked
        await db_session.refresh(session)
        assert session.consumer_state == "revoked"
        assert session.revoked_at is not None

        # 4. Redis token blocklist was called for sid with 960s TTL
        mock_redis.set.assert_called_with(f"revoked:token:{sid}", "1", ex=960)

    @pytest.mark.asyncio
    async def test_consumed_token_cannot_be_reused(
        self, db_session: AsyncSession, mock_email_provider: InMemoryEmailProvider
    ) -> None:
        mock_redis = AsyncMock()
        mock_redis.eval.return_value = [1, 1, 900]

        pw_hash = await async_hash_password("OldPassword1234!")
        user = User(
            id=uuid.uuid4(),
            email="owner_single_use@example.com",
            hashed_password=pw_hash,
            status="active",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        db_session.add(user)
        await db_session.commit()

        await request_password_reset(
            db_session,
            mock_redis,
            email="owner_single_use@example.com",
            client_ip="192.168.1.100",
        )
        raw_token = mock_email_provider.latest_reset_token
        assert raw_token is not None

        # First consumption -> success
        await reset_password_with_token(
            db_session,
            mock_redis,
            token=raw_token,
            new_password="NewPassword12345!",
        )

        # Second consumption -> error
        with pytest.raises(ValueError, match="already been used or revoked"):
            await reset_password_with_token(
                db_session,
                mock_redis,
                token=raw_token,
                new_password="AnotherPassword12345!",
            )

    @pytest.mark.asyncio
    async def test_expired_token_is_rejected(
        self, db_session: AsyncSession
    ) -> None:
        mock_redis = AsyncMock()

        user = User(
            id=uuid.uuid4(),
            email="owner_expired@example.com",
            hashed_password=await async_hash_password("OldPassword1234!"),
            status="active",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        db_session.add(user)
        await db_session.flush()

        raw_token = "expired_token_test_123456789012"
        token_hash = hashlib.sha256(raw_token.encode()).hexdigest()

        # Insert challenge with past expiration
        challenge = PasswordResetChallenge(
            id=uuid.uuid4(),
            user_id=user.id,
            token_hash=token_hash,
            consumer_state="active",
            expires_at=datetime.now(UTC) - timedelta(minutes=1),
            created_at=datetime.now(UTC) - timedelta(minutes=16),
        )
        db_session.add(challenge)
        await db_session.commit()

        with pytest.raises(ValueError, match="expired"):
            await reset_password_with_token(
                db_session,
                mock_redis,
                token=raw_token,
                new_password="NewPassword12345!",
            )

