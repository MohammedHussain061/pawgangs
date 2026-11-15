"""Integration tests for email verification and OTP lifecycle.

Tests:
- CSPRNG 6-digit numeric OTP generation and dispatch via EmailProvider
- Database stores keyed otp_hash, never plaintext OTP
- Challenge attempt counter tracking
- 5-attempt limit resulting in challenge revocation
- Rejection of revoked challenge
- Successful activation with matching 6-digit OTP
- Single-use consumption (reuse rejection)
- State transitions and timestamp population (consumed_at, revoked_at)
- Consent immutability trigger enforcement
- Challenge state timestamp check constraint enforcement
"""

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.main import app
from app.modules.email.provider import InMemoryEmailProvider, set_email_provider


@pytest.fixture(autouse=True)
def setup_in_memory_email_provider():
    provider = InMemoryEmailProvider()
    set_email_provider(provider)
    yield provider


@pytest.mark.integration
@pytest.mark.asyncio
async def test_otp_attempt_limits_and_revocation(test_engine, setup_in_memory_email_provider):
    """5 failed OTP attempts revoke the challenge; further attempts fail."""
    test_email = f"otp_limit_{uuid.uuid4().hex[:6]}@example.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Register user
        reg_resp = await ac.post(
            "/api/v1/auth/register",
            json={
                "email": test_email,
                "password": "SecurePassword1234!",
                "is_adult_confirmed": True,
                "consent_version": "v1.0",
            },
        )
        assert reg_resp.status_code == 201
        assert "user_id" not in reg_resp.json()  # No user_id exposure

    # Get user_id and challenge ID directly from database
    async with test_engine.connect() as conn:
        u_res = await conn.execute(
            text("SELECT id FROM users WHERE email = :email"),
            {"email": test_email},
        )
        user_id = u_res.scalar_one()

        res = await conn.execute(
            text(
                "SELECT id, destination_hmac, otp_hash, attempts, consumer_state "
                "FROM email_verification_challenges WHERE user_id = :uid AND consumer_state = 'active'"
            ),
            {"uid": user_id},
        )
        row = res.first()
        assert row is not None
        challenge_id = str(row.id)
        assert row.attempts == 0
        assert row.consumer_state == "active"
        assert row.otp_hash is not None
        # Plaintext OTP is NOT stored in the database
        assert setup_in_memory_email_provider.latest_otp is not None
        assert setup_in_memory_email_provider.latest_otp != row.otp_hash

    # Send 5 incorrect OTP attempts (valid 6-digit format but wrong codes)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        for i in range(5):
            fail_resp = await ac.post(
                "/api/v1/auth/email/verify",
                json={
                    "challenge_id": challenge_id,
                    "otp": f"00000{i}",
                },
            )
            assert fail_resp.status_code == 400

    # Verify challenge is now 'revoked' and revoked_at is populated
    async with test_engine.connect() as conn:
        res = await conn.execute(
            text(
                "SELECT attempts, consumer_state, revoked_at "
                "FROM email_verification_challenges WHERE id = :cid"
            ),
            {"cid": challenge_id},
        )
        row = res.first()
        assert row is not None
        assert row.attempts == 5
        assert row.consumer_state == "revoked"
        assert row.revoked_at is not None

    # 6th attempt on revoked challenge fails immediately
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.post(
            "/api/v1/auth/email/verify",
            json={
                "challenge_id": challenge_id,
                "otp": "999999",
            },
        )
        assert resp.status_code == 400


@pytest.mark.integration
@pytest.mark.asyncio
async def test_otp_successful_activation_and_single_use(test_engine, setup_in_memory_email_provider):
    """Matching 6-digit OTP activates user; challenge is consumed and cannot be reused."""
    test_email = f"otp_success_{uuid.uuid4().hex[:6]}@example.com"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        reg_resp = await ac.post(
            "/api/v1/auth/register",
            json={
                "email": test_email,
                "password": "SecurePassword1234!",
                "is_adult_confirmed": True,
                "consent_version": "v1.0",
            },
        )
        assert reg_resp.status_code == 201

    # Retrieve user and challenge from database
    async with test_engine.connect() as conn:
        u_res = await conn.execute(
            text("SELECT id FROM users WHERE email = :email"),
            {"email": test_email},
        )
        user_id = u_res.scalar_one()

        res = await conn.execute(
            text(
                "SELECT id, otp_hash "
                "FROM email_verification_challenges WHERE user_id = :uid AND consumer_state = 'active'"
            ),
            {"uid": user_id},
        )
        row = res.first()
        challenge_id = str(row.id)

    # Outgoing code was delivered via EmailProvider
    captured_otp = setup_in_memory_email_provider.sent_challenges[challenge_id]["otp_code"]
    assert len(captured_otp) == 6
    assert captured_otp.isdigit()

    # Submit valid 6-digit OTP
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        success_resp = await ac.post(
            "/api/v1/auth/email/verify",
            json={
                "challenge_id": challenge_id,
                "otp": captured_otp,
            },
        )
        assert success_resp.status_code == 200
        assert success_resp.json()["activated"] is True

        # Challenge is single-use: submitting again must fail
        reuse_resp = await ac.post(
            "/api/v1/auth/email/verify",
            json={
                "challenge_id": challenge_id,
                "otp": captured_otp,
            },
        )
        assert reuse_resp.status_code == 400

    # Verify database state: user is active, challenge is consumed with consumed_at
    async with test_engine.connect() as conn:
        u_res = await conn.execute(
            text("SELECT status, email_verified_at FROM users WHERE id = :uid"),
            {"uid": user_id},
        )
        u_row = u_res.first()
        assert u_row.status == "active"
        assert u_row.email_verified_at is not None

        c_res = await conn.execute(
            text("SELECT consumer_state, consumed_at, revoked_at FROM email_verification_challenges WHERE id = :cid"),
            {"cid": challenge_id},
        )
        c_row = c_res.first()
        assert c_row.consumer_state == "consumed"
        assert c_row.consumed_at is not None
        assert c_row.revoked_at is None

        # Verify NO orphaned refresh session was created during email verification
        s_res = await conn.execute(
            text("SELECT count(*) FROM refresh_sessions WHERE user_id = :uid"),
            {"uid": user_id},
        )
        assert s_res.scalar() == 0

    # User explicitly authenticates post-activation via /login
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        login_resp = await ac.post(
            "/api/v1/auth/login",
            json={
                "email": test_email,
                "password": "SecurePassword1234!",
            },
        )
        assert login_resp.status_code == 200
        token_data = login_resp.json()
        assert "access_token" in token_data
        assert "refresh_token" in token_data

    # Now exactly 1 refresh session exists
    async with test_engine.connect() as conn:
        s_res_after = await conn.execute(
            text("SELECT count(*) FROM refresh_sessions WHERE user_id = :uid"),
            {"uid": user_id},
        )
        assert s_res_after.scalar() == 1


@pytest.mark.integration
@pytest.mark.asyncio
async def test_consent_records_immutable_trigger(test_engine):
    """PostgreSQL trigger must reject UPDATE and DELETE on consent_records."""
    uid = uuid.uuid4()
    cid = uuid.uuid4()

    async with test_engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO users (id, email, hashed_password, status) "
                "VALUES (:uid, :email, 'hash', 'pending')"
            ),
            {"uid": uid, "email": f"consent_imm_{uid.hex[:6]}@example.com"},
        )
        await conn.execute(
            text(
                "INSERT INTO consent_records (id, user_id, purpose, policy_version, decision) "
                "VALUES (:cid, :uid, 'terms_of_service', 'v1.0', 'granted')"
            ),
            {"cid": cid, "uid": uid},
        )

    # Attempt UPDATE
    with pytest.raises(DBAPIError) as exc_info:
        async with test_engine.begin() as conn:
            await conn.execute(
                text("UPDATE consent_records SET decision = 'withdrawn' WHERE id = :cid"),
                {"cid": cid},
            )
    assert "append-only audit log" in str(exc_info.value)

    # Attempt DELETE
    with pytest.raises(DBAPIError) as exc_info:
        async with test_engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM consent_records WHERE id = :cid"),
                {"cid": cid},
            )
    assert "append-only audit log" in str(exc_info.value)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_challenge_state_timestamp_constraint(test_engine):
    """Check constraint ck_challenge_state_timestamps must reject inconsistent states."""
    uid = uuid.uuid4()
    cid = uuid.uuid4()

    async with test_engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO users (id, email, hashed_password, status) "
                "VALUES (:uid, :email, 'hash', 'pending')"
            ),
            {"uid": uid, "email": f"chk_{uid.hex[:6]}@example.com"},
        )

    # Active challenge with non-null consumed_at must be rejected
    with pytest.raises(DBAPIError) as exc_info:
        async with test_engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO email_verification_challenges "
                    "(id, user_id, destination_hmac, attempts, consumer_state, expires_at, consumed_at) "
                    "VALUES (:cid, :uid, 'hmac', 0, 'active', NOW() + INTERVAL '10 min', NOW())"
                ),
                {"cid": cid, "uid": uid},
            )
    assert "ck_challenge_state_timestamps" in str(exc_info.value)

