"""Phase 6C-0H PostgreSQL & Redis integration tests: Account lifecycle remediation & lock-upgrade safety."""

import asyncio
import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.main import app
from app.modules.auth.models import PasswordResetChallenge, RefreshSession, User
from app.modules.auth.security import (
    async_hash_password,
    async_verify_password,
    create_access_token,
)
from app.modules.pets.models import Pet, PetFieldVisibility
from app.modules.pets.services import set_pet_visibility


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize("inactive_status", ["pending_deletion", "deleted", "suspended"])
async def test_password_reset_rejects_non_active_accounts_even_with_active_challenge(
    test_engine: AsyncEngine,
    inactive_status: str,
) -> None:
    """P0: A previously issued reset token cannot change the password of a pending_deletion/deleted/suspended user."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    old_pw = "OriginalActivePass1234!"
    raw_token = f"rst_{uuid.uuid4().hex}{uuid.uuid4().hex}"

    async with sf() as db:
        user = User(
            id=uuid.uuid4(),
            email=f"rst_{inactive_status}_{uuid.uuid4().hex[:6]}@example.com",
            hashed_password=await async_hash_password(old_pw),
            status="active",
        )
        db.add(user)
        await db.flush()

        challenge = PasswordResetChallenge(
            id=uuid.uuid4(),
            user_id=user.id,
            token_hash=hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
            consumer_state="active",
            expires_at=datetime.now(UTC) + timedelta(minutes=15),
        )
        db.add(challenge)
        await db.flush()

        # Account transitions out of active after token issuance
        user.status = inactive_status
        await db.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.post(
            "/api/v1/auth/password/reset",
            json={
                "token": raw_token,
                "new_password": "AttemptedBypassPass2026!",
                "confirm_password": "AttemptedBypassPass2026!",
            },
        )
        assert resp.status_code == 400
        assert "Invalid or expired" in resp.json()["detail"]

    async with sf() as check_db:
        u_row = (await check_db.execute(select(User).where(User.id == user.id))).scalar_one()
        assert u_row.hashed_password is not None
        assert await async_verify_password(old_pw, u_row.hashed_password)

        c_row = (
            await check_db.execute(
                select(PasswordResetChallenge).where(PasswordResetChallenge.id == challenge.id)
            )
        ).scalar_one()
        assert c_row.consumer_state == "active"


@pytest.mark.integration
@pytest.mark.asyncio
@pytest.mark.parametrize("inactive_status", ["pending_deletion", "deleted", "suspended"])
async def test_set_pet_visibility_direct_service_rejects_inactive_owner(
    test_engine: AsyncEngine,
    inactive_status: str,
) -> None:
    """P1: Direct set_pet_visibility() enforces require_active_owner() and leaves visibility unchanged."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with sf() as db:
        owner = User(
            id=uuid.uuid4(),
            email=f"vis_{inactive_status}_{uuid.uuid4().hex[:6]}@example.com",
            status=inactive_status,
        )
        pet = Pet(
            id=uuid.uuid4(),
            owner_id=owner.id,
            name="Rocky",
            species="dog",
        )
        db.add(owner)
        await db.flush()
        db.add(pet)
        await db.commit()

    async with sf() as db:
        with pytest.raises(HTTPException) as exc:
            await set_pet_visibility(
                db,
                pet_id=pet.id,
                owner_id=owner.id,
                visibility_updates={"medical_information": True},
            )
        assert exc.value.status_code == 403
        await db.rollback()

    async with sf() as check_db:
        vis_rows = (
            await check_db.execute(
                select(PetFieldVisibility).where(PetFieldVisibility.pet_id == pet.id)
            )
        ).scalars().all()
        assert len(vis_rows) == 0


@pytest.mark.integration
@pytest.mark.asyncio
async def test_concurrent_account_settings_and_password_change_serialize_without_deadlock(
    test_engine: AsyncEngine,
) -> None:
    """P2: Concurrent PATCH /auth/me and POST /auth/password/change acquire users FOR UPDATE directly with zero 40P01 deadlock."""
    sf = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    old_pw = "ConcurrentPass1234!"
    new_pw = "UpdatedConcurrent2026!"

    async with sf() as db:
        user = User(
            id=uuid.uuid4(),
            email=f"conc_lock_{uuid.uuid4().hex[:6]}@example.com",
            hashed_password=await async_hash_password(old_pw),
            status="active",
        )
        db.add(user)
        await db.flush()
        sid = uuid.uuid4()
        now = datetime.now(UTC)
        rs = RefreshSession(
            id=uuid.uuid4(),
            user_id=user.id,
            token_hash=hashlib.sha256(f"rt_{uuid.uuid4().hex}".encode()).hexdigest(),
            token_family_id=uuid.uuid4(),
            sid=sid,
            consumer_state="active",
            expires_at=now + timedelta(days=30),
            absolute_expires_at=now + timedelta(days=90),
        )
        db.add(rs)
        await db.commit()

    token = create_access_token(user_id=user.id, sid=sid)

    async def call_patch_me() -> int:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            r = await ac.patch(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {token}"},
                json={"is_whatsapp_enabled": True},
            )
            return r.status_code

    async def call_change_pw() -> int:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            r = await ac.post(
                "/api/v1/auth/password/change",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "current_password": old_pw,
                    "new_password": new_pw,
                    "confirm_password": new_pw,
                },
            )
            return r.status_code

    res_patch, res_pw = await asyncio.gather(call_patch_me(), call_change_pw())
    assert res_patch == 200
    assert res_pw == 200

    async with sf() as check_db:
        u_row = (await check_db.execute(select(User).where(User.id == user.id))).scalar_one()
        assert u_row.hashed_password is not None
        assert await async_verify_password(new_pw, u_row.hashed_password)
        assert u_row.is_whatsapp_enabled is True
