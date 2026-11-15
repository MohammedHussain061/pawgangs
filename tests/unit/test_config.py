import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_config_defaults():
    """Settings should have sensible development defaults."""
    settings = Settings()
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

    settings = Settings()
    assert settings.is_production
    assert settings.DATABASE_URL == "postgresql+asyncpg://user:pass@db:5432/furever"