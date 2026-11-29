"""Unit tests for auth security utilities."""

import asyncio
import uuid

import pytest
from fastapi import HTTPException

from app.modules.auth.security import (
    async_hash_password,
    async_verify_password,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)


class TestPasswordHashing:
    def test_hash_password_returns_string(self):
        hash_result = hash_password("testpassword123")
        assert isinstance(hash_result, str)
        assert len(hash_result) > 0

    def test_verify_password_correct(self):
        password = "testpassword123"
        password_hash = hash_password(password)
        assert verify_password(password, password_hash) is True

    def test_verify_password_incorrect(self):
        password_hash = hash_password("correctpassword")
        assert verify_password("wrongpassword", password_hash) is False

    def test_different_hashes_for_same_password(self):
        """Argon2id should produce different hashes each time."""
        hash1 = hash_password("samepassword")
        hash2 = hash_password("samepassword")
        assert hash1 != hash2
        assert verify_password("samepassword", hash1) is True
        assert verify_password("samepassword", hash2) is True

    @pytest.mark.asyncio
    async def test_async_hash_and_verify(self):
        """Async Argon2id hashing and verification offloaded to thread pool."""
        pwd = "asyncpassword123!"
        hashed = await async_hash_password(pwd)
        assert isinstance(hashed, str)
        assert await async_verify_password(pwd, hashed) is True
        assert await async_verify_password("wrongpassword", hashed) is False

    @pytest.mark.asyncio
    async def test_async_hashing_event_loop_responsiveness(self):
        """Event loop must remain responsive while Argon2id hash is computed in background."""
        heartbeat_ticks = 0
        stop_heartbeat = False

        async def heartbeat():
            nonlocal heartbeat_ticks
            while not stop_heartbeat:
                heartbeat_ticks += 1
                await asyncio.sleep(0.005)

        heartbeat_task = asyncio.create_task(heartbeat())
        try:
            # Run Argon2id computation
            _ = await async_hash_password("verycomplexpasswordforresponsivenesstest")
        finally:
            stop_heartbeat = True
            await heartbeat_task

        # If hashing blocked the event loop synchronously, heartbeat_ticks would be 0 or 1
        assert heartbeat_ticks >= 3, f"Event loop was starved! Only {heartbeat_ticks} ticks executed."


class TestTokenCreation:
    def test_create_access_token(self):
        user_id = uuid.uuid4()
        sid = uuid.uuid4()
        token = create_access_token(user_id=user_id, sid=sid)
        assert isinstance(token, str)
        assert len(token) > 0

    def test_create_refresh_token(self):
        user_id = uuid.uuid4()
        sid = uuid.uuid4()
        token = create_refresh_token(user_id=user_id, sid=sid)
        assert isinstance(token, str)
        assert len(token) > 0

    def test_decode_access_token(self):
        user_id = uuid.uuid4()
        sid = uuid.uuid4()
        token = create_access_token(user_id=user_id, sid=sid)
        payload = decode_token(token, "access")

        assert payload.sub == str(user_id)
        assert payload.sid == str(sid)
        assert payload.typ == "access"
        assert payload.kid is not None

    def test_decode_refresh_token(self):
        user_id = uuid.uuid4()
        sid = uuid.uuid4()
        token = create_refresh_token(user_id=user_id, sid=sid)
        payload = decode_token(token, "refresh")

        assert payload.sub == str(user_id)
        assert payload.sid == str(sid)
        assert payload.typ == "refresh"
        assert payload.kid is not None
        assert hasattr(payload, "abs_exp")

    def test_token_type_mismatch_raises(self):
        user_id = uuid.uuid4()
        sid = uuid.uuid4()
        access_token = create_access_token(user_id=user_id, sid=sid)

        with pytest.raises(HTTPException) as exc_info:
            decode_token(access_token, "refresh")
        assert exc_info.value.status_code == 401

    def test_decode_unknown_kid_raises_401(self):
        import jwt
        user_id = uuid.uuid4()
        sid = uuid.uuid4()
        token = jwt.encode(
            {"sub": str(user_id), "sid": str(sid), "exp": 9999999999, "iat": 1000000000, "typ": "access", "kid": "unknown-kid-999"},
            "test_secret_key_at_least_32_bytes_long!!",
            algorithm="HS256",
            headers={"kid": "unknown-kid-999"},
        )
        with pytest.raises(HTTPException) as exc_info:
            decode_token(token, "access")
        assert exc_info.value.status_code == 401
        assert "unknown key ID" in exc_info.value.detail

    def test_decode_missing_kid_raises_401(self):
        import jwt
        user_id = uuid.uuid4()
        sid = uuid.uuid4()
        token = jwt.encode(
            {"sub": str(user_id), "sid": str(sid), "exp": 9999999999, "iat": 1000000000, "typ": "access"},
            "test_secret_key_at_least_32_bytes_long!!",
            algorithm="HS256",
        )
        with pytest.raises(HTTPException) as exc_info:
            decode_token(token, "access")
        assert exc_info.value.status_code == 401
        assert "Missing key ID" in exc_info.value.detail

    def test_decode_malformed_token_raises_401(self):
        with pytest.raises(HTTPException) as exc_info:
            decode_token("not-a-valid-jwt-token", "access")
        assert exc_info.value.status_code == 401
