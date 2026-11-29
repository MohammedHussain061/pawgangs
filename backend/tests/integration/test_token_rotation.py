"""Integration tests for token rotation, reuse detection, and session logout.

Verifies:
- Opaque 256-bit refresh token generation
- Refresh rotation issuing new access and refresh tokens
- Consumed-token reuse detection revoking the entire token family
- Device-specific logout using sid without affecting other sessions
"""

import asyncio
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.main import app


async def create_active_user(ac: AsyncClient, test_engine, email: str, password: str = "SecurePassword1234!") -> str:
    """Helper to insert an active test user directly."""
    from app.modules.auth.security import hash_password
    pw_hash = hash_password(password)
    user_id = uuid.uuid4()
    async with test_engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO users (id, email, hashed_password, status, email_verified_at, created_at, updated_at) "
                "VALUES (:uid, :email, :pw, 'active', NOW(), NOW(), NOW())"
            ),
            {"uid": user_id, "email": email, "pw": pw_hash},
        )
    return str(user_id)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_refresh_token_rotation_and_reuse_detection(test_engine):
    """Reusing a consumed refresh token revokes the entire family."""
    email = f"rotation_{uuid.uuid4().hex[:6]}@example.com"
    password = "SecurePassword1234!"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await create_active_user(ac, test_engine, email, password)

        # 1. Login to get initial token pair
        login_resp = await ac.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        assert login_resp.status_code == 200
        tokens1 = login_resp.json()
        refresh_t1 = tokens1["refresh_token"]
        assert len(refresh_t1) > 30

        # 2. Legitimate rotation: use refresh_t1 to get tokens2
        rot_resp = await ac.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": refresh_t1},
        )
        assert rot_resp.status_code == 200
        tokens2 = rot_resp.json()
        refresh_t2 = tokens2["refresh_token"]
        assert refresh_t2 != refresh_t1

        # 3. Malicious / replayed reuse: present already-consumed refresh_t1 again
        reuse_resp = await ac.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": refresh_t1},
        )
        assert reuse_resp.status_code == 401
        assert "revoked" in reuse_resp.json()["detail"].lower()

        # 4. As a result of family revocation, the replacement token (refresh_t2) is now ALSO revoked
        revoked_check_resp = await ac.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": refresh_t2},
        )
        assert revoked_check_resp.status_code == 401


@pytest.mark.integration
@pytest.mark.asyncio
async def test_device_specific_logout(test_engine):
    """Logout on device A revokes session A while device B remains active."""
    email = f"multi_dev_{uuid.uuid4().hex[:6]}@example.com"
    password = "SecurePassword1234!"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await create_active_user(ac, test_engine, email, password)

        # Login Device A
        dev_a = await ac.post("/api/v1/auth/login", json={"email": email, "password": password})
        tokens_a = dev_a.json()

        # Login Device B
        dev_b = await ac.post("/api/v1/auth/login", json={"email": email, "password": password})
        tokens_b = dev_b.json()

        # Get sid from Device A access token
        from app.modules.auth.security import decode_token
        payload_a = decode_token(tokens_a["access_token"], "access")
        sid_a = payload_a.sid

        # Logout Device A
        logout_resp = await ac.post(
            "/api/v1/auth/logout",
            headers={"Authorization": f"Bearer {tokens_a['access_token']}"},
            json={"sid": sid_a},
        )
        assert logout_resp.status_code == 204

        # Device A refresh should now be revoked
        ref_a = await ac.post("/api/v1/auth/refresh", json={"refresh_token": tokens_a["refresh_token"]})
        assert ref_a.status_code == 401

        # Device B refresh must still work!
        ref_b = await ac.post("/api/v1/auth/refresh", json={"refresh_token": tokens_b["refresh_token"]})
        assert ref_b.status_code == 200


@pytest.mark.integration
@pytest.mark.asyncio
async def test_concurrent_refresh_race_condition(test_engine):
    """Two concurrent refresh requests for the same token serialize; the loser triggers family revocation."""
    email = f"race_{uuid.uuid4().hex[:6]}@example.com"
    password = "SecurePassword1234!"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await create_active_user(ac, test_engine, email, password)

        login_resp = await ac.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        assert login_resp.status_code == 200
        tokens = login_resp.json()
        target_token = tokens["refresh_token"]

        # Run two refresh requests concurrently on the same token
        task1 = ac.post("/api/v1/auth/refresh", json={"refresh_token": target_token})
        task2 = ac.post("/api/v1/auth/refresh", json={"refresh_token": target_token})

        res1, res2 = await asyncio.gather(task1, task2)

        statuses = [res1.status_code, res2.status_code]
        # One request must succeed (200), and the losing concurrent request must be rejected (401)
        assert 200 in statuses
        assert 401 in statuses

        # The losing request triggered family revocation; the newly issued token must now also be revoked
        winning_resp = res1 if res1.status_code == 200 else res2
        new_token = winning_resp.json()["refresh_token"]

        follow_up = await ac.post("/api/v1/auth/refresh", json={"refresh_token": new_token})
        assert follow_up.status_code == 401


@pytest.mark.integration
@pytest.mark.asyncio
async def test_auth_cache_control_headers(test_engine):
    """All /api/v1/auth/* responses must include Cache-Control: no-store, private."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.post(
            "/api/v1/auth/register",
            json={
                "email": f"cache_{uuid.uuid4().hex[:6]}@example.com",
                "password": "SecurePassword1234!",
                "is_adult_confirmed": True,
                "consent_version": "v1.0",
            },
        )
        assert resp.headers.get("Cache-Control") == "no-store, private"
        assert resp.headers.get("Pragma") == "no-cache"

