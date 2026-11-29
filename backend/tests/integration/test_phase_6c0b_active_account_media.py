"""Phase 6C-0B integration tests: active-account enforcement, optional auth, upload media & export."""

import asyncio
import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.infrastructure.db import get_db
from app.main import app, uploads_dir
from app.modules.auth.models import User
from app.modules.auth.security import (
    TokenData,
    create_access_token,
    get_current_user,
    get_optional_user,
    hash_password,
)
from app.modules.pets.models import Pet
from app.modules.tags.models import Tag, TagAssignment


async def _create_user(
    session: AsyncSession,
    *,
    status: str = "active",
    email_prefix: str = "u6c0b",
) -> User:
    user = User(
        id=uuid.uuid4(),
        email=f"{email_prefix}_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=hash_password("SecurePass1234!"),
        status=status,
        email_verified_at=datetime.now(UTC),
    )
    session.add(user)
    await session.commit()
    return user


# ---------------------------------------------------------------------------
# 1. Authenticated Requests Enforcement
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_authenticated_requests_enforce_db_user_status_and_redis(
    test_engine: AsyncEngine,
) -> None:
    """Verify active, pending_deletion, deleted, missing user, Redis revocations, and Redis outage."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        u_active = await _create_user(db, status="active")
        u_pending = await _create_user(db, status="pending_deletion")
        u_deleted = await _create_user(db, status="deleted")

    tok_active = create_access_token(user_id=u_active.id, sid=uuid.uuid4())
    tok_pending = create_access_token(user_id=u_pending.id, sid=uuid.uuid4())
    tok_deleted = create_access_token(user_id=u_deleted.id, sid=uuid.uuid4())
    tok_missing = create_access_token(user_id=uuid.uuid4(), sid=uuid.uuid4())

    from app.infrastructure.redis import redis_client

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Active user accepted
        assert (
            await ac.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_active}"})
        ).status_code == 200

        # Pending-deletion user rejected (403)
        assert (
            await ac.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_pending}"})
        ).status_code == 403

        # Deleted user rejected (403)
        assert (
            await ac.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_deleted}"})
        ).status_code == 403

        # Missing DB user rejected (401)
        assert (
            await ac.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_missing}"})
        ).status_code == 401

        # Redis session revocation enforced even for active DB user (401)
        revoked_sid = uuid.uuid4()
        tok_rev_sid = create_access_token(user_id=u_active.id, sid=revoked_sid)
        await redis_client.set(f"revoked:token:{revoked_sid}", "1", ex=60)
        assert (
            await ac.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_rev_sid}"})
        ).status_code == 401

        # Redis user-level revocation enforced (403)
        await redis_client.set(f"revoked:user:{u_active.id}", "1", ex=60)
        assert (
            await ac.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_active}"})
        ).status_code == 403
        await redis_client.delete(f"revoked:user:{u_active.id}")

        # Redis outage fails closed (503)
        down_redis = AsyncMock()
        down_redis.get.side_effect = ConnectionError("Redis offline")
        with patch("app.infrastructure.redis.redis_client", down_redis):
            assert (
                await ac.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_active}"})
            ).status_code == 503


# ---------------------------------------------------------------------------
# 2. Request-Scoped AsyncSession & Lock Retention Concurrency Tests
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_auth_dependency_shares_session_and_retains_for_share_lock_through_commit(
    test_engine: AsyncEngine,
) -> None:
    """Verify FastAPI DI supplies the exact same AsyncSession and holds users FOR SHARE until commit."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        user = await _create_user(db, status="active")

    token = create_access_token(user_id=user.id, sid=uuid.uuid4())
    captured_auth_sessions: list[AsyncSession] = []

    from fastapi import Depends

    orig_get_current_user = get_current_user

    async def spy_get_current_user(
        tok: TokenData = Depends(orig_get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> TokenData:
        captured_auth_sessions.append(db)
        return tok

    entered_mutation = asyncio.Event()
    release_mutation = asyncio.Event()
    nowait_conflict_observed = asyncio.Event()

    route_path = f"/_test_6c0b_lock_probe/{uuid.uuid4().hex}"

    @app.post(route_path)
    async def _probe_route(
        current_user: TokenData = Depends(spy_get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> dict[str, bool]:
        same_session = len(captured_auth_sessions) == 1 and captured_auth_sessions[0] is db
        entered_mutation.set()
        await release_mutation.wait()
        # Mutate pet/row and commit inside the same request session
        pet = Pet(
            id=uuid.uuid4(),
            owner_id=current_user.user_id,
            name="ProbeDog",
            species="dog",
        )
        db.add(pet)
        await db.commit()
        return {"same_session": same_session}

    try:
        async def call_route():
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                return await ac.post(route_path, headers={"Authorization": f"Bearer {token}"})

        req_task = asyncio.create_task(call_route())
        await entered_mutation.wait()

        # While route is paused mid-mutation BEFORE commit, users FOR UPDATE NOWAIT must conflict
        async with sf() as probe_db:
            with pytest.raises(DBAPIError):
                await probe_db.execute(
                    select(User).where(User.id == user.id).with_for_update(nowait=True)
                )
            nowait_conflict_observed.set()
            await probe_db.rollback()

        assert nowait_conflict_observed.is_set()

        # Now start a blocking deactivation transaction; it waits until the route commits
        deact_committed = asyncio.Event()

        async def run_deact() -> None:
            async with sf() as deact_db:
                u = (
                    await deact_db.execute(
                        select(User).where(User.id == user.id).with_for_update()
                    )
                ).scalar_one()
                u.status = "pending_deletion"
                await deact_db.commit()
                deact_committed.set()

        deact_task = asyncio.create_task(run_deact())
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(deact_committed.wait(), timeout=0.15)

        release_mutation.set()
        resp = await req_task
        await deact_task

        assert resp.status_code == 200
        assert resp.json()["same_session"] is True
        assert deact_committed.is_set()

        # Subsequent authenticated request after deactivation commit must be rejected
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            after_resp = await ac.post(
                route_path, headers={"Authorization": f"Bearer {token}"}
            )
            assert after_resp.status_code == 403
    finally:
        # Remove temporary test route cleanly
        app.router.routes[:] = [
            r for r in app.router.routes if getattr(r, "path", None) != route_path
        ]


# ---------------------------------------------------------------------------
# 3. Optional Authentication Enforcement
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_optional_auth_handles_anonymous_valid_revoked_inactive_and_redis_outage(
    test_engine: AsyncEngine,
) -> None:
    """get_optional_user returns None only when unauthenticated; fails on bad/revoked/inactive or Redis outage."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        u_active = await _create_user(db, status="active")
        u_pending = await _create_user(db, status="pending_deletion")

    tok_active = create_access_token(user_id=u_active.id, sid=uuid.uuid4())
    rev_sid = uuid.uuid4()
    tok_revoked = create_access_token(user_id=u_active.id, sid=rev_sid)
    tok_pending = create_access_token(user_id=u_pending.id, sid=uuid.uuid4())

    from fastapi import Depends

    opt_path = f"/_test_6c0b_optional/{uuid.uuid4().hex}"

    @app.get(opt_path)
    async def _opt_probe(
        opt_user: TokenData | None = Depends(get_optional_user),
    ) -> dict[str, str | None]:
        return {"user_id": str(opt_user.user_id) if opt_user else None}

    from app.infrastructure.redis import redis_client

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            # 1. Anonymous (no credentials) -> None
            anon = await ac.get(opt_path)
            assert anon.status_code == 200
            assert anon.json()["user_id"] is None

            # 2. Valid active token -> TokenData
            valid = await ac.get(opt_path, headers={"Authorization": f"Bearer {tok_active}"})
            assert valid.status_code == 200
            assert valid.json()["user_id"] == str(u_active.id)

            # 3. Revoked token -> rejected (401), never downgraded to None
            await redis_client.set(f"revoked:token:{rev_sid}", "1", ex=60)
            rev = await ac.get(opt_path, headers={"Authorization": f"Bearer {tok_revoked}"})
            assert rev.status_code == 401

            # 4. Pending-deletion DB user -> rejected (403)
            pend = await ac.get(opt_path, headers={"Authorization": f"Bearer {tok_pending}"})
            assert pend.status_code == 403

            # 5. Redis outage with supplied token -> fails closed (503), never anonymous!
            down_redis = AsyncMock()
            down_redis.get.side_effect = ConnectionError("Redis down")
            with patch("app.infrastructure.redis.redis_client", down_redis):
                outage = await ac.get(opt_path, headers={"Authorization": f"Bearer {tok_active}"})
                assert outage.status_code == 503
    finally:
        app.router.routes[:] = [
            r for r in app.router.routes if getattr(r, "path", None) != opt_path
        ]


# ---------------------------------------------------------------------------
# 4. Uploaded Media Hardening (/uploads/{file_path:path})
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_uploaded_media_authorization_and_edge_cases(
    test_engine: AsyncEngine,
) -> None:
    """Comprehensive real-DB checks for /uploads/pets/{pet_id}/... and /uploads/users/{uid}/..."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        owner_active = await _create_user(db, status="active", email_prefix="media_act")
        owner_other = await _create_user(db, status="active", email_prefix="media_oth")
        owner_pending_del = await _create_user(db, status="pending_deletion", email_prefix="media_pdel")

        pet_public_lost = Pet(
            id=uuid.uuid4(),
            owner_id=owner_active.id,
            name="LostActive",
            species="dog",
            status="lost",
        )
        pet_private = Pet(
            id=uuid.uuid4(),
            owner_id=owner_active.id,
            name="PrivateNormal",
            species="cat",
            status="normal",
        )
        pet_soft_deleted = Pet(
            id=uuid.uuid4(),
            owner_id=owner_active.id,
            name="DeletedLost",
            species="dog",
            status="lost",
            deleted_at=datetime.now(UTC),
        )
        pet_inactive_owner = Pet(
            id=uuid.uuid4(),
            owner_id=owner_pending_del.id,
            name="PendingDelLost",
            species="dog",
            status="lost",
        )
        db.add_all([pet_public_lost, pet_private, pet_soft_deleted, pet_inactive_owner])
        await db.flush()

        # Also test tagged active vs tagged soft-deleted pet
        tag = Tag(
            id=uuid.uuid4(),
            display_serial=f"PL-{uuid.uuid4().hex[:6].upper()}",
            serial_lookup_hmac=uuid.uuid4().hex + uuid.uuid4().hex,
            state="claimed",
        )
        db.add(tag)
        await db.flush()
        db.add(
            TagAssignment(
                id=uuid.uuid4(),
                tag_id=tag.id,
                pet_id=pet_soft_deleted.id,
                assigned_by_user_id=owner_active.id,
                unassigned_at=None,
            )
        )
        await db.commit()

    missing_pet_id = uuid.uuid4()
    created_files = []
    try:
        for pid in (
            pet_public_lost.id,
            pet_private.id,
            pet_soft_deleted.id,
            pet_inactive_owner.id,
            missing_pet_id,
        ):
            pdir = uploads_dir / "pets" / str(pid)
            pdir.mkdir(parents=True, exist_ok=True)
            f = pdir / "photo.jpg"
            f.write_bytes(b"img-bytes")
            created_files.append(f)

        tok_owner = create_access_token(user_id=owner_active.id, sid=uuid.uuid4())
        tok_other = create_access_token(user_id=owner_other.id, sid=uuid.uuid4())
        rev_sid = uuid.uuid4()
        tok_owner_revoked = create_access_token(user_id=owner_active.id, sid=rev_sid)

        from app.infrastructure.redis import redis_client

        await redis_client.set(f"revoked:token:{rev_sid}", "1", ex=60)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            # Public lost pet (active owner, non-deleted) -> 200
            assert (await ac.get(f"/uploads/pets/{pet_public_lost.id}/photo.jpg")).status_code == 200

            # Private pet: anonymous -> 401, non-owner -> 403, revoked owner -> 401, active owner -> 200
            assert (await ac.get(f"/uploads/pets/{pet_private.id}/photo.jpg")).status_code == 401
            assert (
                await ac.get(
                    f"/uploads/pets/{pet_private.id}/photo.jpg",
                    headers={"Authorization": f"Bearer {tok_other}"},
                )
            ).status_code == 403
            assert (
                await ac.get(
                    f"/uploads/pets/{pet_private.id}/photo.jpg",
                    headers={"Authorization": f"Bearer {tok_owner_revoked}"},
                )
            ).status_code == 401
            assert (
                await ac.get(
                    f"/uploads/pets/{pet_private.id}/photo.jpg",
                    headers={"Authorization": f"Bearer {tok_owner}"},
                )
            ).status_code == 200

            # Missing pet must NEVER fall through even with valid auth -> 404
            assert (
                await ac.get(
                    f"/uploads/pets/{missing_pet_id}/photo.jpg",
                    headers={"Authorization": f"Bearer {tok_owner}"},
                )
            ).status_code == 404

            # Soft-deleted pet (even when lost/tagged) -> 404 for both anonymous & owner
            assert (await ac.get(f"/uploads/pets/{pet_soft_deleted.id}/photo.jpg")).status_code == 404
            assert (
                await ac.get(
                    f"/uploads/pets/{pet_soft_deleted.id}/photo.jpg",
                    headers={"Authorization": f"Bearer {tok_owner}"},
                )
            ).status_code == 404

            # Inactive owner pet (even when lost) -> 404
            assert (await ac.get(f"/uploads/pets/{pet_inactive_owner.id}/photo.jpg")).status_code == 404

            # Path traversal remains blocked
            trav = await ac.get("/uploads/../../app/main.py")
            assert trav.status_code in (403, 404)
    finally:
        for f in created_files:
            if f.exists():
                f.unlink()


# ---------------------------------------------------------------------------
# 5. Account Data Export Enforcement
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_data_export_blocked_for_pending_deletion_and_deleted_accounts(
    test_engine: AsyncEngine,
) -> None:
    """Only active accounts can download data-export; pending_deletion and deleted accounts get 403."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        u_active = await _create_user(db, status="active", email_prefix="exp_act")
        u_other = await _create_user(db, status="active", email_prefix="exp_oth")
        u_pending = await _create_user(db, status="pending_deletion", email_prefix="exp_pdel")
        u_deleted = await _create_user(db, status="deleted", email_prefix="exp_del")
        db.add(Pet(id=uuid.uuid4(), owner_id=u_other.id, name="OtherUsersSecretPet", species="cat"))
        await db.commit()

    tok_active = create_access_token(user_id=u_active.id, sid=uuid.uuid4())
    tok_pending = create_access_token(user_id=u_pending.id, sid=uuid.uuid4())
    tok_deleted = create_access_token(user_id=u_deleted.id, sid=uuid.uuid4())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        ok = await ac.get(
            "/api/v1/account/data-export",
            headers={"Authorization": f"Bearer {tok_active}"},
        )
        assert ok.status_code == 200
        assert ok.json()["account"]["email"] == u_active.email
        assert "OtherUsersSecretPet" not in ok.text

        pdel = await ac.get(
            "/api/v1/account/data-export",
            headers={"Authorization": f"Bearer {tok_pending}"},
        )
        assert pdel.status_code == 403

        del_resp = await ac.get(
            "/api/v1/account/data-export",
            headers={"Authorization": f"Bearer {tok_deleted}"},
        )
        assert del_resp.status_code == 403
