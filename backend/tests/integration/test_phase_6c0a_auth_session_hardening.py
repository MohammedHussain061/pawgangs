"""Phase 6C-0A PostgreSQL & Redis authentication/session concurrency hardening tests."""

import asyncio
import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.infrastructure.logout import (
    ACCESS_TOKEN_REVOCATION_TTL_SECONDS,
    SessionRevocationError,
    is_session_revoked,
    revoke_all_user_sessions,
)
from app.infrastructure.token_rotation import rotate_refresh_token
from app.main import app
from app.modules.auth.models import RefreshSession, User
from app.modules.auth.security import decode_token, get_current_user, hash_password
from app.modules.auth.services import (
    create_session_for_user,
    login_user,
    logout_user,
    refresh_access_token,
)


async def _seed_user_with_session(
    session: AsyncSession,
    *,
    password: str = "SecurePass1234!",
    status: str = "active",
) -> tuple[User, RefreshSession, str]:
    """Create a user and active RefreshSession returning (user, refresh_session, raw_refresh_token)."""
    user = User(
        id=uuid.uuid4(),
        email=f"u_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=hash_password(password),
        status=status,
        email_verified_at=datetime.now(UTC),
    )
    session.add(user)
    await session.flush()

    raw_refresh = f"rt_{uuid.uuid4().hex}{uuid.uuid4().hex}"
    refresh_hash = hashlib.sha256(raw_refresh.encode()).hexdigest()
    now = datetime.now(UTC)
    rs = RefreshSession(
        id=uuid.uuid4(),
        user_id=user.id,
        token_hash=refresh_hash,
        token_family_id=uuid.uuid4(),
        sid=uuid.uuid4(),
        consumer_state="active",
        expires_at=now + timedelta(days=30),
        absolute_expires_at=now + timedelta(days=90),
    )
    session.add(rs)
    await session.commit()
    return user, rs, raw_refresh


@pytest.mark.integration
@pytest.mark.asyncio
async def test_refresh_rotation_acquires_user_for_share_before_session_for_update(
    test_engine: AsyncEngine,
) -> None:
    """1 & 2. Deactivation (users FOR UPDATE -> refresh_sessions) serializes cleanly with rotation (users FOR SHARE -> refresh_sessions FOR UPDATE)."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as seed_db:
        user, rs, raw_refresh = await _seed_user_with_session(seed_db)

    old_hash = hashlib.sha256(raw_refresh.encode()).hexdigest()
    new_hash = hashlib.sha256(b"new_token_1").hexdigest()

    deact_holding_user = asyncio.Event()
    allow_deact_commit = asyncio.Event()
    rotation_finished = asyncio.Event()

    async def deactivate_user() -> None:
        async with sf() as deact_db:
            locked_user = (
                await deact_db.execute(
                    select(User).where(User.id == user.id).with_for_update()
                )
            ).scalar_one()
            locked_user.status = "inactive"
            deact_holding_user.set()
            await allow_deact_commit.wait()
            # Mutate refresh_sessions after holding users FOR UPDATE (would deadlock if rotation locked session first!)
            await deact_db.execute(
                text(
                    "UPDATE refresh_sessions "
                    "SET consumer_state = 'revoked', revoked_at = NOW() "
                    "WHERE user_id = :uid AND consumer_state = 'active'"
                ),
                {"uid": user.id},
            )
            await deact_db.commit()

    async def run_rotation() -> dict:
        await deact_holding_user.wait()
        async with sf() as rot_db:
            res = await rotate_refresh_token(
                rot_db,
                new_hash=new_hash,
                old_hash=old_hash,
            )
            rotation_finished.set()
            return res

    t_deact = asyncio.create_task(deactivate_user())
    t_rot = asyncio.create_task(run_rotation())

    await deact_holding_user.wait()
    # Rotation must block on users FOR SHARE before ever locking refresh_sessions
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(rotation_finished.wait(), timeout=0.2)

    allow_deact_commit.set()
    await t_deact
    rot_result = await t_rot

    assert rot_result["error"] == "USER_INACTIVE"
    assert rot_result["sid"] == str(rs.sid)

    async with sf() as check_db:
        refreshed = (
            await check_db.execute(select(RefreshSession).where(RefreshSession.id == rs.id))
        ).scalar_one()
        assert refreshed.consumer_state == "revoked"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_refresh_rotation_handles_session_disappearing_between_peek_and_lock(
    test_engine: AsyncEngine,
) -> None:
    """3. Session deleted between initial non-locking peek and FOR UPDATE lock is rejected safely."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as seed_db:
        _, rs, raw_refresh = await _seed_user_with_session(seed_db)

    old_hash = hashlib.sha256(raw_refresh.encode()).hexdigest()
    new_hash = hashlib.sha256(b"replacement").hexdigest()

    async with sf() as rot_db:
        original_execute = rot_db.execute
        call_num = 0

        async def deleting_after_user_lock(statement, params=None, *args, **kwargs):
            nonlocal call_num
            call_num += 1
            res = await original_execute(statement, params, *args, **kwargs)
            if call_num == 2:
                # Immediately after Step 2 (users FOR SHARE), simulate concurrent deletion of the session row
                async with sf() as side_db:
                    await side_db.execute(
                        text("DELETE FROM refresh_sessions WHERE id = :id"),
                        {"id": rs.id},
                    )
                    await side_db.commit()
            return res

        rot_db.execute = deleting_after_user_lock  # type: ignore[method-assign]
        res = await rotate_refresh_token(rot_db, new_hash=new_hash, old_hash=old_hash)

    assert res == {"error": "TOKEN_NOT_FOUND"}


@pytest.mark.integration
@pytest.mark.asyncio
async def test_session_creation_serializes_against_concurrent_user_deactivation(
    test_engine: AsyncEngine,
) -> None:
    """4. Concurrent deactivation (users FOR UPDATE) blocks create_session_for_user until commit, then rejects."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as seed_db:
        user, _, _ = await _seed_user_with_session(seed_db)

    deact_holding_user = asyncio.Event()
    allow_deact_commit = asyncio.Event()
    session_call_done = asyncio.Event()

    async def deactivate_user() -> None:
        async with sf() as deact_db:
            locked = (
                await deact_db.execute(
                    select(User).where(User.id == user.id).with_for_update()
                )
            ).scalar_one()
            locked.status = "suspended"
            deact_holding_user.set()
            await allow_deact_commit.wait()
            await deact_db.commit()

    async def create_sess() -> None:
        await deact_holding_user.wait()
        async with sf() as auth_db:
            try:
                await create_session_for_user(auth_db, user)
            finally:
                session_call_done.set()

    t_deact = asyncio.create_task(deactivate_user())
    t_sess = asyncio.create_task(create_sess())

    await deact_holding_user.wait()
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(session_call_done.wait(), timeout=0.2)

    allow_deact_commit.set()
    await t_deact
    with pytest.raises(ValueError, match="not active"):
        await t_sess

    async with sf() as check_db:
        count = (
            await check_db.execute(
                text(
                    "SELECT count(*) FROM refresh_sessions "
                    "WHERE user_id = :uid AND consumer_state = 'active'"
                ),
                {"uid": user.id},
            )
        ).scalar_one()
        # Only the seeded session existed; the concurrent login session was never created
        assert count == 1


@pytest.mark.integration
@pytest.mark.asyncio
async def test_revoked_access_token_stays_invalid_across_reactivation_and_new_login_gets_distinct_sid(
    test_engine: AsyncEngine,
) -> None:
    """5 & 6. Revoked active + recently-consumed SIDs stay blocked even after account restoration and new login."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    password = "SecurePass1234!"
    async with sf() as seed_db:
        user, old_active, _ = await _seed_user_with_session(seed_db, password=password)
        # Add a recently consumed session sharing a separate old SID
        recent_consumed_sid = uuid.uuid4()
        old_consumed = RefreshSession(
            id=uuid.uuid4(),
            user_id=user.id,
            token_hash=hashlib.sha256(b"consumed_tok").hexdigest(),
            token_family_id=uuid.uuid4(),
            sid=recent_consumed_sid,
            consumer_state="consumed",
            consumed_at=datetime.now(UTC) - timedelta(minutes=2),
            expires_at=datetime.now(UTC) + timedelta(days=29),
            absolute_expires_at=datetime.now(UTC) + timedelta(days=89),
        )
        seed_db.add(old_consumed)
        await seed_db.commit()

    from app.infrastructure.redis import redis_client
    from app.modules.auth.security import create_access_token

    old_access_1 = create_access_token(user_id=user.id, sid=old_active.sid)
    old_access_2 = create_access_token(user_id=user.id, sid=recent_consumed_sid)

    # Revoke all user sessions (as deactivation will do) and verify TTL covers lifetime + skew
    async with sf() as rev_db:
        locked_user = (
            await rev_db.execute(select(User).where(User.id == user.id).with_for_update())
        ).scalar_one()
        locked_user.status = "inactive"
        res = await revoke_all_user_sessions(rev_db, user_id=user.id, fail_closed=True)
        await rev_db.commit()

    assert res["revoked_count"] == 1
    assert str(old_active.sid) in res["revoked_sids"]
    assert str(recent_consumed_sid) in res["revoked_sids"]
    ttl_1 = await redis_client.ttl(f"revoked:token:{old_active.sid}")
    assert 900 < ttl_1 <= ACCESS_TOKEN_REVOCATION_TTL_SECONDS

    # Simulate restoration + clearing a user-level flag only (without touching revoked:token:{sid})
    await redis_client.delete(f"revoked:user:{user.id}")
    async with sf() as react_db:
        restored = (await react_db.execute(select(User).where(User.id == user.id))).scalar_one()
        restored.status = "active"
        await react_db.commit()

    # Old access tokens MUST STILL fail get_current_user() with 401
    async with sf() as check_db:
        for old_tok in (old_access_1, old_access_2):
            req = AsyncMock()
            req.cookies = {}
            req.headers = {"Authorization": f"Bearer {old_tok}"}
            req.method = "GET"
            with pytest.raises(Exception) as exc_info:
                await get_current_user(req, authorization=f"Bearer {old_tok}", db=check_db)
            assert getattr(exc_info.value, "status_code", None) == 401

    # New login creates a distinct SID and succeeds cleanly
    async with sf() as login_db:
        new_tokens = await login_user(login_db, email=user.email, password=password)
    new_payload = decode_token(new_tokens["access_token"], "access")
    assert new_payload.sid not in {str(old_active.sid), str(recent_consumed_sid)}

    new_req = AsyncMock()
    new_req.cookies = {}
    new_req.headers = {"Authorization": f"Bearer {new_tokens['access_token']}"}
    new_req.method = "GET"
    async with sf() as verify_db:
        tok_data = await get_current_user(
            new_req, authorization=f"Bearer {new_tokens['access_token']}", db=verify_db
        )
    assert str(tok_data.sid) == new_payload.sid


@pytest.mark.integration
@pytest.mark.asyncio
async def test_redis_failures_fail_closed_on_revocation_and_logout(
    test_engine: AsyncEngine,
) -> None:
    """7. Redis errors fail closed (do not swallow errors or leave DB/Redis out of sync)."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as seed_db:
        user, rs, raw_refresh = await _seed_user_with_session(seed_db)

    failing_redis = AsyncMock()
    failing_redis.set.side_effect = ConnectionError("Redis down")
    failing_redis.get.side_effect = ConnectionError("Redis down")

    # 7a. is_session_revoked fails closed
    with pytest.raises(SessionRevocationError):
        await is_session_revoked(user_id=user.id, sid=rs.sid, redis_conn=failing_redis)

    # 7b. logout_user fails closed and rolls back DB session state
    async with sf() as lo_db:
        with pytest.raises(SessionRevocationError):
            await logout_user(lo_db, user_id=user.id, sid=rs.sid, redis_conn=failing_redis)

    async with sf() as check_db:
        row = (
            await check_db.execute(select(RefreshSession).where(RefreshSession.id == rs.id))
        ).scalar_one()
        assert row.consumer_state == "active"

    # 7c. refresh_access_token on inactive user fails closed when Redis write fails
    async with sf() as deact_db:
        u = (await deact_db.execute(select(User).where(User.id == user.id))).scalar_one()
        u.status = "suspended"
        await deact_db.commit()

    with patch("app.infrastructure.redis.redis_client", failing_redis):
        async with sf() as ref_db:
            with pytest.raises(SessionRevocationError):
                await refresh_access_token(ref_db, refresh_token=raw_refresh)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_reuse_detection_and_logout_endpoints_regression(
    test_engine: AsyncEngine,
) -> None:
    """8 & 9. Token-family reuse detection and /logout & /sessions/logout-all work end-to-end."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    password = "SecurePass1234!"
    async with sf() as seed_db:
        user, _, _ = await _seed_user_with_session(seed_db, password=password)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        t_a = (
            await ac.post("/api/v1/auth/login", json={"email": user.email, "password": password})
        ).json()
        t_b = (
            await ac.post("/api/v1/auth/login", json={"email": user.email, "password": password})
        ).json()

        # Rotate session A once
        rot_a = await ac.post("/api/v1/auth/refresh", json={"refresh_token": t_a["refresh_token"]})
        assert rot_a.status_code == 200
        t_a2 = rot_a.json()

        # Replay consumed t_a -> revokes family including t_a2
        replay = await ac.post("/api/v1/auth/refresh", json={"refresh_token": t_a["refresh_token"]})
        assert replay.status_code == 401
        assert (
            await ac.post("/api/v1/auth/refresh", json={"refresh_token": t_a2["refresh_token"]})
        ).status_code == 401

        # Logout-all revokes remaining session B and blocklists access token B
        lo_all = await ac.post(
            "/api/v1/auth/sessions/logout-all",
            headers={"Authorization": f"Bearer {t_b['access_token']}"},
        )
        assert lo_all.status_code == 200
        assert lo_all.json()["status"] == "logged_out_all"

        me_after = await ac.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {t_b['access_token']}"},
        )
        assert me_after.status_code == 401
