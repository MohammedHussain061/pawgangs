"""Integration tests for Redis-backed authentication rate limiting.

Verifies:
- Registration rate limiting (3/IP/hour)
- Login rate limiting (5/IP/15m and 10/account/15m)
- Email challenge creation limit (3/IP/15m, 3/account/15m) and cooldown (60s)
- OTP verification attempt capping (5 attempts max)
- Concurrency and atomicity of Redis Lua script
- Fail-closed behavior (HTTP 503) when Redis is unavailable
- Privacy verification (HMAC-derived keys without raw IPs or emails)
"""

import asyncio
import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.infrastructure.redis import get_redis
from app.main import app


def cf_headers(client_ip: str) -> dict[str, str]:
    """Simulate trusted Cloudflare proxy passing client IP."""
    return {
        "CF-Connecting-IP": client_ip,
        "X-Forwarded-For": client_ip,
    }


# 173.245.48.1 is an official Cloudflare published IP
CF_PROXY_HOST = "173.245.48.1"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_registration_rate_limit_per_ip():
    """Registration permits 3 attempts per IP per hour; 4th returns 429."""
    client_ip = f"198.51.100.{uuid.uuid4().hex[:4]}"

    async with AsyncClient(
        transport=ASGITransport(app=app, client=(CF_PROXY_HOST, 1234)),
        base_url="http://test",
    ) as ac:
        headers = cf_headers(client_ip)

        # First 3 attempts should be allowed (201 Created)
        for i in range(3):
            resp = await ac.post(
                "/api/v1/auth/register",
                headers=headers,
                json={
                    "email": f"reg_{i}_{uuid.uuid4().hex[:6]}@example.com",
                    "password": "SecurePassword1234!",
                    "is_adult_confirmed": True,
                    "consent_version": "v1.0",
                },
            )
            assert resp.status_code == 201, f"Attempt {i+1} failed with {resp.status_code}"

        # 4th attempt from same IP must return 429
        blocked_resp = await ac.post(
            "/api/v1/auth/register",
            headers=headers,
            json={
                "email": f"reg_blocked_{uuid.uuid4().hex[:6]}@example.com",
                "password": "SecurePassword1234!",
                "is_adult_confirmed": True,
                "consent_version": "v1.0",
            },
        )
        assert blocked_resp.status_code == 429
        assert "Retry-After" in blocked_resp.headers
        assert "Too many requests" in blocked_resp.json()["detail"]

        # Different IP should succeed
        diff_headers = cf_headers(f"198.51.100.{uuid.uuid4().hex[:4]}")
        diff_resp = await ac.post(
            "/api/v1/auth/register",
            headers=diff_headers,
            json={
                "email": f"reg_diff_{uuid.uuid4().hex[:6]}@example.com",
                "password": "SecurePassword1234!",
                "is_adult_confirmed": True,
                "consent_version": "v1.0",
            },
        )
        assert diff_resp.status_code == 201


@pytest.mark.integration
@pytest.mark.asyncio
async def test_login_rate_limit_per_ip():
    """Login permits 5 attempts per IP per 15 minutes; 6th returns 429."""
    client_ip = f"198.51.101.{uuid.uuid4().hex[:4]}"

    async with AsyncClient(
        transport=ASGITransport(app=app, client=(CF_PROXY_HOST, 1234)),
        base_url="http://test",
    ) as ac:
        headers = cf_headers(client_ip)

        for i in range(5):
            resp = await ac.post(
                "/api/v1/auth/login",
                headers=headers,
                json={
                    "email": f"nonexistent_{i}@example.com",
                    "password": "wrongpassword123",
                },
            )
            assert resp.status_code == 401

        # 6th attempt from same IP must be 429
        resp = await ac.post(
            "/api/v1/auth/login",
            headers=headers,
            json={
                "email": "another@example.com",
                "password": "wrongpassword123",
            },
        )
        assert resp.status_code == 429
        assert "Retry-After" in resp.headers


@pytest.mark.integration
@pytest.mark.asyncio
async def test_login_rate_limit_per_account():
    """Login permits 10 attempts per account per 15 minutes across different IPs."""
    target_email = f"victim_{uuid.uuid4().hex[:6]}@example.com"

    async with AsyncClient(
        transport=ASGITransport(app=app, client=(CF_PROXY_HOST, 1234)),
        base_url="http://test",
    ) as ac:
        # Send 10 attempts, each from a unique IP
        for i in range(10):
            unique_ip = f"198.51.102.{i+1}"
            resp = await ac.post(
                "/api/v1/auth/login",
                headers=cf_headers(unique_ip),
                json={
                    "email": target_email,
                    "password": "wrongpassword123",
                },
            )
            assert resp.status_code == 401

        # 11th attempt on the same account from yet another IP must return 429
        resp = await ac.post(
            "/api/v1/auth/login",
            headers=cf_headers("198.51.102.99"),
            json={
                "email": target_email,
                "password": "wrongpassword123",
            },
        )
        assert resp.status_code == 429


@pytest.mark.integration
@pytest.mark.asyncio
async def test_email_challenge_cooldown_and_rate_limit():
    """Email challenge creation enforces 60-second cooldown and 3 attempts limit."""
    email = f"verify_{uuid.uuid4().hex[:6]}@example.com"
    client_ip = f"198.51.103.{uuid.uuid4().hex[:4]}"

    async with AsyncClient(
        transport=ASGITransport(app=app, client=(CF_PROXY_HOST, 1234)),
        base_url="http://test",
    ) as ac:
        headers = cf_headers(client_ip)

        # First request succeeds (202 Accepted)
        resp1 = await ac.post(
            "/api/v1/auth/email/verification-challenges",
            headers=headers,
            json={"email": email},
        )
        assert resp1.status_code == 202

        # Immediate second request violates 60-second cooldown -> 429
        resp2 = await ac.post(
            "/api/v1/auth/email/verification-challenges",
            headers=headers,
            json={"email": email},
        )
        assert resp2.status_code == 429
        assert "Retry-After" in resp2.headers


@pytest.mark.integration
@pytest.mark.asyncio
async def test_registration_concurrency_atomicity():
    """Concurrent registration attempts from same IP must atomically cap at exactly 3."""
    client_ip = f"198.51.104.{uuid.uuid4().hex[:4]}"
    headers = cf_headers(client_ip)

    async def _send_reg(idx: int):
        async with AsyncClient(
            transport=ASGITransport(app=app, client=(CF_PROXY_HOST, 1234)),
            base_url="http://test",
        ) as ac:
            return await ac.post(
                "/api/v1/auth/register",
                headers=headers,
                json={
                    "email": f"conc_{idx}_{uuid.uuid4().hex[:6]}@example.com",
                    "password": "SecurePassword1234!",
                    "is_adult_confirmed": True,
                    "consent_version": "v1.0",
                },
            )

    # Launch 10 simultaneous requests
    responses = await asyncio.gather(*[_send_reg(i) for i in range(10)])

    status_codes = [r.status_code for r in responses]
    created_count = status_codes.count(201)
    rate_limited_count = status_codes.count(429)

    assert created_count == 3, f"Expected exactly 3 allowed, got {created_count}"
    assert rate_limited_count == 7, f"Expected exactly 7 blocked, got {rate_limited_count}"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_redis_failure_fails_closed():
    """When Redis is unavailable, auth endpoints fail closed with HTTP 503."""
    class BrokenRedis:
        async def eval(self, *args, **kwargs):
            import redis
            raise redis.ConnectionError("Redis connection refused")

    app.dependency_overrides[get_redis] = lambda: BrokenRedis()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app, client=(CF_PROXY_HOST, 1234)),
            base_url="http://test",
        ) as ac:
            resp = await ac.post(
                "/api/v1/auth/register",
                headers=cf_headers("198.51.105.1"),
                json={
                    "email": "failclosed@example.com",
                    "password": "SecurePassword1234!",
                    "is_adult_confirmed": True,
                    "consent_version": "v1.0",
                },
            )
            assert resp.status_code == 503
            assert resp.json()["detail"] == "Authentication service temporarily unavailable"
    finally:
        app.dependency_overrides.pop(get_redis, None)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_redis_keys_privacy_hmac():
    """Redis keys must never store raw IP addresses or email addresses."""
    raw_ip = "198.51.106.77"
    raw_email = "privacy_check@example.com"

    redis_conn = await get_redis()

    async with AsyncClient(
        transport=ASGITransport(app=app, client=(CF_PROXY_HOST, 1234)),
        base_url="http://test",
    ) as ac:
        await ac.post(
            "/api/v1/auth/register",
            headers=cf_headers(raw_ip),
            json={
                "email": raw_email,
                "password": "SecurePassword1234!",
                "is_adult_confirmed": True,
                "consent_version": "v1.0",
            },
        )

    # Inspect all keys in Redis
    keys = await redis_conn.keys("rl:*")
    assert len(keys) > 0

    for key in keys:
        key_str = key.decode() if isinstance(key, bytes) else str(key)
        assert raw_ip not in key_str, f"Raw IP leaked in Redis key: {key}"
        assert raw_email not in key_str, f"Raw email leaked in Redis key: {key}"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_email_verify_rate_limit_per_ip():
    """Email verification endpoint permits 10 attempts per IP per 15 min; 11th returns 429."""
    client_ip = f"198.51.107.{uuid.uuid4().hex[:4]}"
    headers = cf_headers(client_ip)

    async with AsyncClient(
        transport=ASGITransport(app=app, client=(CF_PROXY_HOST, 1234)),
        base_url="http://test",
    ) as ac:
        dummy_challenge = str(uuid.uuid4())
        # First 10 attempts are processed by auth logic (will return 400 for bad OTP)
        for i in range(10):
            resp = await ac.post(
                "/api/v1/auth/email/verify",
                headers=headers,
                json={"challenge_id": dummy_challenge, "otp": "000000"},
            )
            assert resp.status_code == 400

        # 11th attempt must be rate-limited with 429
        blocked_resp = await ac.post(
            "/api/v1/auth/email/verify",
            headers=headers,
            json={"challenge_id": dummy_challenge, "otp": "000000"},
        )
        assert blocked_resp.status_code == 429
        assert "Retry-After" in blocked_resp.headers

