"""Regression tests for backend production hardening fixes."""

from __future__ import annotations

import json
import logging
import sys
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import redis.asyncio as redis
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from starlette.requests import Request

from app.core.logging import StructuredJsonFormatter, redact_sensitive_text
from app.infrastructure.cloudflare import extract_client_ip
from app.infrastructure.db import get_db
from app.infrastructure.rate_limiter import check_rate_limit, hmac_identifier
from app.main import app
from app.modules.auth.security import TokenData, create_access_token, get_optional_current_user


def test_logging_redacts_all_secret_types_and_tracebacks_while_preserving_diagnostics() -> None:
    sample = (
        "Diagnostic: order_id=ord_123 status=401 "
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abc.def "
        "api_key=AIzaFakeSecret123 "
        "password=\"mysecretpass\" "
        "reset_token=rst_999 "
        "access_token=oauth_acc_111 "
        "refresh_token=oauth_ref_222 "
        "razorpay_signature=sig_abc "
        "url=https://example.com/cb?client_secret=cs_777&token=q_tok_888"
    )
    redacted = redact_sensitive_text(sample)
    assert "Diagnostic: order_id=ord_123 status=401" in redacted
    for secret in (
        "eyJhbGciOiJIUzI1NiJ9",
        "AIzaFakeSecret123",
        "mysecretpass",
        "rst_999",
        "oauth_acc_111",
        "oauth_ref_222",
        "sig_abc",
        "cs_777",
        "q_tok_888",
    ):
        assert secret not in redacted
    assert "[REDACTED]" in redacted

    formatter = StructuredJsonFormatter()
    try:
        raise RuntimeError("Upstream failed token=tb_secret_123 Bearer jwt_tb_456")
    except RuntimeError:
        exc_info = sys.exc_info()

    record = logging.LogRecord(
        name="test.logger",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg="Payment verify failed signature=sig_in_msg",
        args=(),
        exc_info=exc_info,
    )
    parsed = json.loads(formatter.format(record))
    assert "sig_in_msg" not in parsed["message"]
    assert "tb_secret_123" not in parsed["exception"]
    assert "jwt_tb_456" not in parsed["exception"]
    assert "RuntimeError" in parsed["exception"]


def test_extract_client_ip_ignores_spoofed_headers_from_untrusted_peer() -> None:
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [
            (b"cf-connecting-ip", b"1.2.3.4"),
            (b"x-forwarded-for", b"5.6.7.8"),
        ],
        "client": ("198.51.100.10", 12345),
    }
    req = Request(scope)
    assert extract_client_ip(req) == "198.51.100.10"


@pytest.mark.asyncio
async def test_rate_limiter_normal_and_outage_and_429() -> None:
    # Normal Redis allow
    ok_redis = MagicMock()
    ok_redis.eval = AsyncMock(return_value=[1, 1, 60])
    await check_rate_limit(ok_redis, key="rl:test:ok", limit=5, window_seconds=60)

    # Redis outage fails closed (503)
    failing_redis = MagicMock()
    failing_redis.eval = AsyncMock(side_effect=redis.ConnectionError("Redis down"))
    with pytest.raises(HTTPException) as exc_503:
        await check_rate_limit(failing_redis, key="rl:test:1", limit=5, window_seconds=60)
    assert exc_503.value.status_code == 503

    # Limit exceeded returns 429 with Retry-After
    exceeded_redis = MagicMock()
    exceeded_redis.eval = AsyncMock(return_value=[0, 6, 42])
    with pytest.raises(HTTPException) as exc_429:
        await check_rate_limit(exceeded_redis, key="rl:test:2", limit=5, window_seconds=60)
    assert exc_429.value.status_code == 429
    assert exc_429.value.headers == {"Retry-After": "42"}


@pytest.mark.asyncio
async def test_guest_commerce_rate_limiting_normal_exceeded_outage_and_auth_bypass() -> None:
    order_id = uuid.uuid4()

    async def _override_db():
        yield AsyncMock()

    async def _override_guest():
        return None

    async def _override_auth():
        return TokenData(user_id=uuid.uuid4(), sid=uuid.uuid4())

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_optional_current_user] = _override_guest
    try:
        # 1. Guest GET /orders/{id} enforces HMAC IP + order_id rate limit key
        with (
            patch(
                "app.modules.commerce.router.check_rate_limit",
                new=AsyncMock(
                    side_effect=HTTPException(
                        status_code=429,
                        detail="Too many requests. Please try again later.",
                        headers={"Retry-After": "60"},
                    )
                ),
            ) as rl_mock,
        ):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                res = await client.get(f"/api/v1/orders/{order_id}")
            assert res.status_code == 429
            called_key = rl_mock.call_args.kwargs["key"]
            assert called_key.startswith("rl:commerce:guest_order_read:")
            assert order_id.hex in called_key
            assert hmac_identifier("127.0.0.1") in called_key

        # 2. Guest POST /orders fails closed with 503 when Redis is unavailable
        with patch(
            "app.modules.commerce.router.check_rate_limit",
            new=AsyncMock(
                side_effect=HTTPException(
                    status_code=503,
                    detail="Authentication service temporarily unavailable",
                )
            ),
        ) as rl_post_mock:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                res_post = await client.post(
                    "/api/v1/orders",
                    json={
                        "idempotency_key": "idem-12345678",
                        "payment_preference": "upi",
                        "shipping_address": {
                            "full_name": "Guest",
                            "phone": "+919876543210",
                            "email": "g@example.in",
                            "address_line1": "12 Besant Ave",
                            "city": "Chennai",
                            "state": "Tamil Nadu",
                            "postal_code": "600020",
                            "country": "IN",
                        },
                        "items": [{"slug": "sky", "size": "M", "quantity": 1}],
                    },
                )
            assert res_post.status_code == 503
            assert rl_post_mock.call_args.kwargs["key"].startswith(
                "rl:commerce:guest_order_create:"
            )

        # 3. Authenticated user bypasses guest rate limit on GET /orders/{id}
        app.dependency_overrides[get_optional_current_user] = _override_auth
        with (
            patch(
                "app.modules.commerce.router.check_rate_limit",
                new=AsyncMock(),
            ) as rl_auth_mock,
            patch(
                "app.modules.commerce.router.get_order",
                new=AsyncMock(
                    side_effect=HTTPException(status_code=404, detail="Order not found")
                ),
            ),
        ):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                res_auth = await client.get(f"/api/v1/orders/{order_id}")
            assert res_auth.status_code == 404
            rl_auth_mock.assert_not_awaited()
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_generic_upload_fallback_denies_unauthenticated_and_arbitrary_paths(
    tmp_path, monkeypatch
) -> None:
    uploads_dir = tmp_path / "uploads"
    priv_dir = uploads_dir / "private"
    priv_dir.mkdir(parents=True)
    (priv_dir / "secret.key").write_bytes(b"secret_bytes")
    monkeypatch.setattr("app.main.uploads_dir", uploads_dir)

    async def _override_db():
        yield AsyncMock()

    app.dependency_overrides[get_db] = _override_db
    try:
        # Unauthenticated -> 401
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            res_unauth = await client.get("/uploads/private/secret.key")
        assert res_unauth.status_code == 401

        # Authenticated user -> 403 Forbidden (deny by default for non-public/non-owner dirs)
        token = create_access_token(user_id=uuid.uuid4(), sid=uuid.uuid4())
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            res_auth = await client.get(
                "/uploads/private/secret.key",
                headers={"Authorization": f"Bearer {token}"},
            )
        assert res_auth.status_code == 403
    finally:
        app.dependency_overrides.clear()
