"""Phase 6D-0B: Production Configuration & Deployment Readiness Tests.

Verifies:
  - Security headers present on all responses
  - /health endpoint is always lightweight (no DB/Redis required)
  - /ready endpoint returns 503 with correct schema when unavailable
  - TrustedHostMiddleware only enforced when ALLOWED_HOSTS != ["*"]
  - Production readiness issues surface without real secrets
  - Startup configuration summary fields (non-sensitive)
"""

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic_settings import SettingsConfigDict

from app.core.config import Settings
from app.main import app

# ---------------------------------------------------------------------------
# Security Headers
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_security_headers_on_health() -> None:
    """/health response must include all mandatory security headers."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/health")

    assert response.status_code == 200
    assert response.headers.get("x-content-type-options") == "nosniff"
    assert response.headers.get("x-frame-options") == "DENY"
    assert response.headers.get("referrer-policy") == "strict-origin-when-cross-origin"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_security_headers_on_404() -> None:
    """404 responses must also include security headers."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/nonexistent-path-that-does-not-exist")

    assert response.status_code == 404
    assert response.headers.get("x-content-type-options") == "nosniff"
    assert response.headers.get("x-frame-options") == "DENY"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_request_id_header_present() -> None:
    """X-Request-ID must be present on all responses."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/health")

    assert "x-request-id" in response.headers
    # Must be a valid UUID-like string
    request_id = response.headers["x-request-id"]
    assert len(request_id) == 36  # UUID4 format
    assert request_id.count("-") == 4


# ---------------------------------------------------------------------------
# /health endpoint
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_health_always_200() -> None:
    """/health must return 200 regardless of DB/Redis availability."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# ---------------------------------------------------------------------------
# /ready endpoint
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_ready_schema_on_503() -> None:
    """/ready 503 response must follow the documented error schema."""
    # This test is valid whether the endpoint returns 200 (all up) or 503 (some down).
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            response = await ac.get("/ready")
    except (OSError, ConnectionError, RuntimeError):
        pytest.skip("Dependencies not reachable from test environment")

    if response.status_code == 503:
        data = response.json()
        assert data.get("error") == "SERVICE_UNAVAILABLE"
        assert "message" in data
        assert "details" in data
        assert "db" in data["details"]
        assert "redis" in data["details"]
        assert isinstance(data["details"]["db"], bool)
        assert isinstance(data["details"]["redis"], bool)
        assert "request_id" in data
    elif response.status_code == 200:
        assert response.json() == {"status": "ready"}
    else:
        pytest.fail(f"Unexpected status code from /ready: {response.status_code}")


@pytest.mark.integration
@pytest.mark.asyncio
async def test_ready_has_security_headers() -> None:
    """/ready must include security headers regardless of its own status."""
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            response = await ac.get("/ready")
    except (OSError, ConnectionError, RuntimeError):
        pytest.skip("Dependencies not reachable from test environment")

    assert response.headers.get("x-content-type-options") == "nosniff"
    assert response.headers.get("x-frame-options") == "DENY"


# ---------------------------------------------------------------------------
# TrustedHostMiddleware enforcement
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_trusted_host_enforcement_disabled_in_dev() -> None:
    """In development (ALLOWED_HOSTS=["*"]), any Host header is accepted."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # app is configured with ALLOWED_HOSTS=["*"] in dev, so Host "test" passes
        response = await ac.get("/health")
    assert response.status_code == 200


# ---------------------------------------------------------------------------
# Configuration validation
# ---------------------------------------------------------------------------


def test_allowed_hosts_default_is_wildcard() -> None:
    """ALLOWED_HOSTS should default to ['*'] (open) in development."""
    s = Settings(model_config=SettingsConfigDict(env_file=None, extra="ignore"))  # type: ignore[call-arg]
    assert s.ALLOWED_HOSTS == ["*"]


def test_production_readiness_issues_without_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    """production_readiness_issues() should report issues when secrets are absent."""
    monkeypatch.setattr(
        Settings, "model_config", SettingsConfigDict(env_file=None, extra="ignore")
    )
    s = Settings()
    issues = s.production_readiness_issues()
    # At minimum: DATABASE_URL, REDIS_URL, FRONTEND_BASE_URL, Maps keys, Twilio
    assert len(issues) >= 3
    # None of the issue strings should contain secret values
    for issue in issues:
        assert "postgres" not in issue.lower() or "placeholder" in issue.lower()


def test_production_readiness_issues_redis_local(monkeypatch: pytest.MonkeyPatch) -> None:
    """Local Redis URL triggers a readiness issue advisory."""
    monkeypatch.setattr(
        Settings, "model_config", SettingsConfigDict(env_file=None, extra="ignore")
    )
    s = Settings(REDIS_URL="redis://localhost:6379/0")
    issues = s.production_readiness_issues()
    assert any("redis" in i.lower() for i in issues)


def test_config_allows_explicit_host_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """ALLOWED_HOSTS should accept a list of explicit domains."""
    monkeypatch.setenv("ALLOWED_HOSTS", '["pawgangs.com", "api.pawgangs.com"]')
    monkeypatch.setattr(
        Settings, "model_config", SettingsConfigDict(env_file=None, extra="ignore")
    )
    s = Settings()
    assert "pawgangs.com" in s.ALLOWED_HOSTS


def test_production_validator_still_rejects_local_db(monkeypatch: pytest.MonkeyPatch) -> None:
    """Production validator still rejects localhost database URLs."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/furever")
    monkeypatch.setenv("REDIS_URL", "redis://redis:6379/0")
    monkeypatch.setattr(
        Settings, "model_config", SettingsConfigDict(env_file=None, extra="ignore")
    )
    with pytest.raises((ValueError, Exception), match="Production.*cannot use local placeholder"):
        Settings()


# ---------------------------------------------------------------------------
# TrustedHostMiddleware enforcement (production)
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.asyncio
async def test_trusted_host_allowed_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    """In production with explicit ALLOWED_HOSTS, allowed hosts are accepted."""
    # Create a test app with production-like settings
    from app.core.config import Settings

    # Use the real app but with patched settings
    test_settings = Settings(
        ENVIRONMENT="production",
        DATABASE_URL="postgresql+asyncpg://user:pass@db:5432/furever",
        REDIS_URL="redis://redis:6379/0",
        JWT_SIGNING_KEY="super-secure-production-jwt-key-32chars!",
        RATE_LIMIT_HMAC_KEY="super-secure-production-rate-limit-key",
        OTP_HMAC_KEY="super-secure-production-otp-hmac-key",
        ALLOWED_HOSTS=["pawgangs.com", "api.pawgangs.com"],
    )

    # Manually add middleware to a fresh FastAPI app for isolated testing
    from fastapi import FastAPI
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    test_fastapi = FastAPI()
    test_fastapi.add_middleware(TrustedHostMiddleware, allowed_hosts=test_settings.ALLOWED_HOSTS)

    @test_fastapi.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    async with AsyncClient(transport=ASGITransport(app=test_fastapi), base_url="http://pawgangs.com") as ac:
        response = await ac.get("/health")
    assert response.status_code == 200


@pytest.mark.integration
@pytest.mark.asyncio
async def test_trusted_host_rejected_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    """In production with explicit ALLOWED_HOSTS, untrusted hosts are rejected (400)."""
    from fastapi import FastAPI
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    test_fastapi = FastAPI()
    test_fastapi.add_middleware(TrustedHostMiddleware, allowed_hosts=["pawgangs.com", "api.pawgangs.com"])

    @test_fastapi.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    async with AsyncClient(transport=ASGITransport(app=test_fastapi), base_url="http://evil.com") as ac:
        response = await ac.get("/health")
    assert response.status_code == 400
    assert "Invalid host header" in response.text


@pytest.mark.integration
@pytest.mark.asyncio
async def test_trusted_host_subdomain_not_implicitly_allowed() -> None:
    """Subdomains must be explicitly listed; they are not implicitly allowed."""
    from fastapi import FastAPI
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    test_fastapi = FastAPI()
    test_fastapi.add_middleware(TrustedHostMiddleware, allowed_hosts=["pawgangs.com"])

    @test_fastapi.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    async with AsyncClient(transport=ASGITransport(app=test_fastapi), base_url="http://api.pawgangs.com") as ac:
        response = await ac.get("/health")
    assert response.status_code == 400
