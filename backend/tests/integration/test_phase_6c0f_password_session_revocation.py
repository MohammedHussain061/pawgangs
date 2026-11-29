"""Phase 6C-0F PostgreSQL & Redis integration tests: Password change & reset session revocation."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
import redis.asyncio as redis
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.infrastructure.logout import (
    ACCESS_TOKEN_REVOCATION_TTL_SECONDS,
    SessionRevocationError,
)
from app.infrastructure.redis import get_redis, redis_client
from app.main import app
from app.modules.auth.models import PasswordResetChallenge, RefreshSession, User
from app.modules.auth.security import (
    async_hash_password,
    async_verify_password,
    create_access_token,
)
from app.modules.auth.services import reset_password_with_token


async def _seed_user_and_sessions(
    session: AsyncSession,
    *,
    password: str = "OldSecurePass1234!",
    active_count: int = 2,
    include_recent_consumed: bool = True,
) -> tuple[User, list[RefreshSession], RefreshSession | None]:
    suffix = uuid.uuid4().hex[:8]
    user = User(
        id=uuid.uuid4(),
        email=f"pwsec_{suffix}@example.com",
        hashed_password=await async_hash_password(password),
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    session.add(user)
    await session.flush()

    now = datetime.now(UTC)
    active_sessions: list[RefreshSession] = []
    for _ in range(active_count):
        raw_rt = f"rt_{uuid.uuid4().hex}"
        rs = RefreshSession(
            id=uuid.uuid4(),
            user_id=user.id,
            token_hash=hashlib.sha256(raw_rt.encode()).hexdigest(),
            token_family_id=uuid.uuid4(),
            sid=uuid.uuid4(),
            consumer_state="active",
            expires_at=now + timedelta(days=30),
            absolute_expires_at=now + timedelta(days=90),
        )
        session.add(rs)
        active_sessions.append(rs)

    consumed_session: RefreshSession | None = None
    if include_recent_consumed:
        consumed_session = RefreshSession(
            id=uuid.uuid4(),
            user_id=user.id,
            token_hash=hashlib.sha256(f"rt_c_{uuid.uuid4().hex}".encode()).hexdigest(),
            token_family_id=uuid.uuid4(),
            sid=uuid.uuid4(),
            consumer_state="consumed",
            consumed_at=now - timedelta(seconds=60),
            expires_at=now + timedelta(days=30),
            absolute_expires_at=now + timedelta(days=90),
        )
        session.add(consumed_session)

    await session.commit()
    return user, active_sessions, consumed_session


async def _seed_reset_challenge(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
) -> tuple[PasswordResetChallenge, str]:
    raw_token = f"reset_{uuid.uuid4().hex}{uuid.uuid4().hex}"
    challenge = PasswordResetChallenge(
        id=uuid.uuid4(),
        user_id=user_id,
        token_hash=hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
        consumer_state="active",
        expires_at=datetime.now(UTC) + timedelta(minutes=30),
    )
    session.add(challenge)
    await session.commit()
    return challenge, raw_token


@pytest.mark.integration
@pytest.mark.asyncio
async def test_password_change_revokes_other_active_and_recent_consumed_sessions_with_960s_ttl(
    test_engine: AsyncEngine,
) -> None:
    """POST /password/change revokes all other active & recently-consumed SIDs with 960s TTL and keeps current session valid."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    old_pw = "OldSecurePass1234!"
    new_pw = "BrandNewPass2026!"

    async with sf() as db:
        user, active_sessions, consumed_session = await _seed_user_and_sessions(
            db, password=old_pw, active_count=2, include_recent_consumed=True
        )
    assert consumed_session is not None
    cur_sess, other_sess = active_sessions[0], active_sessions[1]

    cur_token = create_access_token(user_id=user.id, sid=cur_sess.sid)
    other_token = create_access_token(user_id=user.id, sid=other_sess.sid)
    consumed_token = create_access_token(user_id=user.id, sid=consumed_session.sid)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.post(
            "/api/v1/auth/password/change",
            headers={"Authorization": f"Bearer {cur_token}"},
            json={
                "current_password": old_pw,
                "new_password": new_pw,
                "confirm_password": new_pw,
            },
        )
        assert resp.status_code == 200, resp.text

        # Current session remains usable; revoked sessions are rejected (401)
        me_cur = await ac.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {cur_token}"})
        assert me_cur.status_code == 200

        me_other = await ac.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {other_token}"})
        assert me_other.status_code == 401

        me_consumed = await ac.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {consumed_token}"}
        )
        assert me_consumed.status_code == 401

    # Verify PostgreSQL state
    async with sf() as check_db:
        u_row = (await check_db.execute(select(User).where(User.id == user.id))).scalar_one()
        assert u_row.hashed_password is not None
        assert await async_verify_password(new_pw, u_row.hashed_password)

        s_cur = (
            await check_db.execute(select(RefreshSession).where(RefreshSession.id == cur_sess.id))
        ).scalar_one()
        s_other = (
            await check_db.execute(select(RefreshSession).where(RefreshSession.id == other_sess.id))
        ).scalar_one()
        assert s_cur.consumer_state == "active"
        assert s_other.consumer_state == "revoked"
        assert s_other.revoked_at is not None

    # Verify Redis keys & TTL == 960s
    assert await redis_client.get(f"revoked:token:{cur_sess.sid}") is None
    for rev_sid in (other_sess.sid, consumed_session.sid):
        assert await redis_client.get(f"revoked:token:{rev_sid}") == "1"
        ttl = await redis_client.ttl(f"revoked:token:{rev_sid}")
        assert 900 < ttl <= ACCESS_TOKEN_REVOCATION_TTL_SECONDS


@pytest.mark.integration
@pytest.mark.asyncio
async def test_password_reset_revokes_all_active_and_recent_consumed_sessions_with_960s_ttl(
    test_engine: AsyncEngine,
) -> None:
    """POST /password/reset consumes token once and revokes ALL active + recently-consumed SIDs with 960s TTL."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    old_pw = "OldResetPass1234!"
    new_pw = "FreshResetPass2026!"

    async with sf() as db:
        user, active_sessions, consumed_session = await _seed_user_and_sessions(
            db, password=old_pw, active_count=2, include_recent_consumed=True
        )
        challenge, raw_token = await _seed_reset_challenge(db, user_id=user.id)
    assert consumed_session is not None

    tokens = [create_access_token(user_id=user.id, sid=s.sid) for s in active_sessions]
    tokens.append(create_access_token(user_id=user.id, sid=consumed_session.sid))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.post(
            "/api/v1/auth/password/reset",
            json={
                "token": raw_token,
                "new_password": new_pw,
                "confirm_password": new_pw,
            },
        )
        assert resp.status_code == 200, resp.text

        # All previously issued access tokens must be rejected
        for tok in tokens:
            me_res = await ac.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"})
            assert me_res.status_code == 401

        # Token is single-use
        reuse_res = await ac.post(
            "/api/v1/auth/password/reset",
            json={
                "token": raw_token,
                "new_password": "AnotherPassword2026!",
                "confirm_password": "AnotherPassword2026!",
            },
        )
        assert reuse_res.status_code == 400

    async with sf() as check_db:
        c_row = (
            await check_db.execute(
                select(PasswordResetChallenge).where(PasswordResetChallenge.id == challenge.id)
            )
        ).scalar_one()
        assert c_row.consumer_state == "consumed"

        for s in active_sessions:
            s_row = (
                await check_db.execute(select(RefreshSession).where(RefreshSession.id == s.id))
            ).scalar_one()
            assert s_row.consumer_state == "revoked"

    for rev_sid in [s.sid for s in active_sessions] + [consumed_session.sid]:
        assert await redis_client.get(f"revoked:token:{rev_sid}") == "1"
        ttl = await redis_client.ttl(f"revoked:token:{rev_sid}")
        assert 900 < ttl <= ACCESS_TOKEN_REVOCATION_TTL_SECONDS


class _FailingRevocationSetRedis:
    """Wrapper delegating to real Redis while failing revoked:token:* writes."""

    def __init__(self, inner: redis.Redis) -> None:
        self._inner = inner

    def __getattr__(self, name: str):
        return getattr(self._inner, name)

    async def set(self, name: str, value: object, *args: object, **kwargs: object) -> object:
        if str(name).startswith("revoked:token:"):
            raise redis.ConnectionError("Simulated Redis outage on revocation write")
        return await self._inner.set(name, value, *args, **kwargs)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_redis_unavailable_during_password_change_fails_closed_without_committing(
    test_engine: AsyncEngine,
) -> None:
    """Redis write failure during /password/change returns 503 and rolls back password & refresh-session changes."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    old_pw = "KeepMeSafe1234!"
    new_pw = "ShouldNotCommit2026!"

    async with sf() as db:
        user, active_sessions, _ = await _seed_user_and_sessions(
            db, password=old_pw, active_count=2, include_recent_consumed=False
        )
    cur_sess, other_sess = active_sessions[0], active_sessions[1]
    cur_token = create_access_token(user_id=user.id, sid=cur_sess.sid)

    app.dependency_overrides[get_redis] = lambda: _FailingRevocationSetRedis(redis_client)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            resp = await ac.post(
                "/api/v1/auth/password/change",
                headers={"Authorization": f"Bearer {cur_token}"},
                json={
                    "current_password": old_pw,
                    "new_password": new_pw,
                    "confirm_password": new_pw,
                },
            )
            assert resp.status_code == 503
    finally:
        app.dependency_overrides.pop(get_redis, None)

    # Verify PostgreSQL rolled back cleanly
    async with sf() as check_db:
        u_row = (await check_db.execute(select(User).where(User.id == user.id))).scalar_one()
        assert u_row.hashed_password is not None
        assert await async_verify_password(old_pw, u_row.hashed_password)
        assert not await async_verify_password(new_pw, u_row.hashed_password)

        s_other = (
            await check_db.execute(select(RefreshSession).where(RefreshSession.id == other_sess.id))
        ).scalar_one()
        assert s_other.consumer_state == "active"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_redis_unavailable_during_password_reset_fails_closed_without_committing(
    test_engine: AsyncEngine,
) -> None:
    """Redis write failure during /password/reset returns 503, preserves reset token, and rolls back password."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    old_pw = "ResetBeforeOutage1234!"
    new_pw = "ResetAfterRecovery2026!"

    async with sf() as db:
        user, active_sessions, _ = await _seed_user_and_sessions(
            db, password=old_pw, active_count=1, include_recent_consumed=False
        )
        challenge, raw_token = await _seed_reset_challenge(db, user_id=user.id)

    app.dependency_overrides[get_redis] = lambda: _FailingRevocationSetRedis(redis_client)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            resp = await ac.post(
                "/api/v1/auth/password/reset",
                json={
                    "token": raw_token,
                    "new_password": new_pw,
                    "confirm_password": new_pw,
                },
            )
            assert resp.status_code == 503
    finally:
        app.dependency_overrides.pop(get_redis, None)

    # Challenge remains active, password unchanged, session still active
    async with sf() as check_db:
        c_row = (
            await check_db.execute(
                select(PasswordResetChallenge).where(PasswordResetChallenge.id == challenge.id)
            )
        ).scalar_one()
        assert c_row.consumer_state == "active"

        u_row = (await check_db.execute(select(User).where(User.id == user.id))).scalar_one()
        assert u_row.hashed_password is not None
        assert await async_verify_password(old_pw, u_row.hashed_password)

        s_row = (
            await check_db.execute(
                select(RefreshSession).where(RefreshSession.id == active_sessions[0].id)
            )
        ).scalar_one()
        assert s_row.consumer_state == "active"

    # Once Redis recovers, the unconsumed reset token succeeds normally
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        ok_resp = await ac.post(
            "/api/v1/auth/password/reset",
            json={
                "token": raw_token,
                "new_password": new_pw,
                "confirm_password": new_pw,
            },
        )
        assert ok_resp.status_code == 200


@pytest.mark.integration
@pytest.mark.asyncio
async def test_db_commit_failure_after_redis_revocation_keeps_sid_blocked_and_rolls_back_db(
    test_engine: AsyncEngine,
) -> None:
    """If DB commit fails after Redis SID revocation succeeds, DB rolls back and Redis SID stays revoked (non-resurrection)."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    old_pw = "RollbackTestPass1234!"
    new_pw = "NeverCommitted2026!"

    async with sf() as db:
        user, active_sessions, _ = await _seed_user_and_sessions(
            db, password=old_pw, active_count=1, include_recent_consumed=False
        )
        challenge, raw_token = await _seed_reset_challenge(db, user_id=user.id)

    target_sid = active_sessions[0].sid
    old_token = create_access_token(user_id=user.id, sid=target_sid)

    async with sf() as db:
        with (
            patch.object(db, "commit", side_effect=RuntimeError("simulated commit crash")),
            pytest.raises(RuntimeError, match="simulated commit crash"),
        ):
            await reset_password_with_token(
                    db,
                    redis_client,
                    token=raw_token,
                    new_password=new_pw,
                )

    # PostgreSQL was rolled back
    async with sf() as check_db:
        c_row = (
            await check_db.execute(
                select(PasswordResetChallenge).where(PasswordResetChallenge.id == challenge.id)
            )
        ).scalar_one()
        assert c_row.consumer_state == "active"

        u_row = (await check_db.execute(select(User).where(User.id == user.id))).scalar_one()
        assert u_row.hashed_password is not None
        assert await async_verify_password(old_pw, u_row.hashed_password)

    # Redis revocation key was NOT deleted/undone, and the old access token remains rejected
    assert await redis_client.get(f"revoked:token:{target_sid}") == "1"
    ttl = await redis_client.ttl(f"revoked:token:{target_sid}")
    assert 900 < ttl <= ACCESS_TOKEN_REVOCATION_TTL_SECONDS

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        me_res = await ac.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {old_token}"})
        assert me_res.status_code == 401


@pytest.mark.integration
@pytest.mark.asyncio
async def test_service_direct_reset_raises_session_revocation_error_on_redis_failure(
    test_engine: AsyncEngine,
) -> None:
    """Direct reset_password_with_token() call propagates SessionRevocationError without swallowing."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        user, _, _ = await _seed_user_and_sessions(
            db, active_count=1, include_recent_consumed=False
        )
        _, raw_token = await _seed_reset_challenge(db, user_id=user.id)

    async with sf() as db:
        with pytest.raises(SessionRevocationError):
            await reset_password_with_token(
                db,
                _FailingRevocationSetRedis(redis_client),  # type: ignore[arg-type]
                token=raw_token,
                new_password="AnotherNewPassword2026!",
            )
