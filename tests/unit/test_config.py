import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_config_defaults(monkeypatch):
    """Settings should have sensible development defaults."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    settings = Settings(_env_file=None)
    assert settings.ENVIRONMENT == "development"
    assert settings.LOG_LEVEL == "INFO"
    assert settings.DATABASE_URL == "postgresql+asyncpg://postgres:postgres@localhost:5432/furever"
    assert settings.REDIS_URL == "redis://localhost:6379/0"


def test_config_env_override(monkeypatch):
    """Settings should be overridable via environment variables."""
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@db:5432/test")
    monkeypatch.setenv("REDIS_URL", "redis://redis:6379/1")
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")

    settings = Settings()
    assert settings.DATABASE_URL == "postgresql+asyncpg://user:pass@db:5432/test"
    assert settings.REDIS_URL == "redis://redis:6379/1"
    assert settings.ENVIRONMENT == "staging"
    assert settings.LOG_LEVEL == "DEBUG"


def test_config_invalid_database_url():
    """Invalid database URLs should be rejected."""
    with pytest.raises(ValidationError):
        Settings(DATABASE_URL="mysql://user:pass@localhost/db")


def test_config_invalid_redis_url():
    """Invalid Redis URLs should be rejected."""
    with pytest.raises(ValidationError):
        Settings(REDIS_URL="memcached://localhost")


def test_config_invalid_environment():
    """Invalid environment values should be rejected."""
    with pytest.raises(ValidationError):
        Settings(ENVIRONMENT="invalid")


def test_config_production_validation(monkeypatch):
    """Production should reject placeholder credentials."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/furever")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")

    with pytest.raises(ValueError, match="Production.*cannot use local placeholder"):
        Settings()


def test_config_production_valid(monkeypatch):
    """Production should accept valid non-placeholder credentials."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@db:5432/furever")
    monkeypatch.setenv("REDIS_URL", "redis://redis:6379/0")
    monkeypatch.setenv("JWT_SIGNING_KEY", "super-secure-production-jwt-key-32chars!")
    monkeypatch.setenv("RATE_LIMIT_HMAC_KEY", "super-secure-production-rate-limit-key")
    monkeypatch.setenv("OTP_HMAC_KEY", "super-secure-production-otp-hmac-key")

    settings = Settings()
    assert settings.is_production
    assert settings.DATABASE_URL == "postgresql+asyncpg://user:pass@db:5432/furever"


def test_config_production_rejects_dev_keys(monkeypatch):
    """Production should reject dev keys for JWT or HMAC."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@db:5432/furever")
    monkeypatch.setenv("REDIS_URL", "redis://redis:6379/0")
    monkeypatch.setenv("JWT_SIGNING_KEY", "furever-jwt-secret-at-least-32-chars-long-dev")

    with pytest.raises(ValueError, match="Production JWT_SIGNING_KEY"):
        Settings()
