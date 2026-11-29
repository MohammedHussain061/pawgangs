import pytest
from pydantic import ValidationError
from pydantic_settings import SettingsConfigDict

from app.core.config import Settings


def test_config_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings should have sensible development defaults."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    monkeypatch.setattr(
        Settings, "model_config", SettingsConfigDict(env_file=None, extra="ignore")
    )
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
    """Production should accept valid non-placeholder credentials with explicit ALLOWED_HOSTS."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@db:5432/furever")
    monkeypatch.setenv("REDIS_URL", "redis://redis:6379/0")
    monkeypatch.setenv("JWT_SIGNING_KEY", "super-secure-production-jwt-key-32chars!")
    monkeypatch.setenv("RATE_LIMIT_HMAC_KEY", "super-secure-production-rate-limit-key")
    monkeypatch.setenv("OTP_HMAC_KEY", "super-secure-production-otp-hmac-key")
    monkeypatch.setenv("ALLOWED_HOSTS", '["pawgangs.com", "api.pawgangs.com"]')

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


def test_allowed_hosts_rejects_empty_list() -> None:
    """ALLOWED_HOSTS cannot be empty."""
    with pytest.raises(ValueError, match="ALLOWED_HOSTS cannot be empty"):
        Settings(ALLOWED_HOSTS=[])


def test_allowed_hosts_rejects_empty_entry() -> None:
    """ALLOWED_HOSTS cannot contain empty entries."""
    with pytest.raises(ValueError, match="ALLOWED_HOSTS cannot contain empty entries"):
        Settings(ALLOWED_HOSTS=["example.com", ""])


def test_allowed_hosts_wildcard_allowed_in_development() -> None:
    """ALLOWED_HOSTS allows '*' in development (convenient default)."""
    s = Settings(ALLOWED_HOSTS=["*"])
    assert s.ALLOWED_HOSTS == ["*"]


def test_allowed_hosts_wildcard_allowed_in_development_subdomain() -> None:
    """ALLOWED_HOSTS allows wildcard subdomains in development."""
    s = Settings(ALLOWED_HOSTS=["*.example.com"])
    assert s.ALLOWED_HOSTS == ["*.example.com"]


def test_allowed_hosts_accepts_explicit_domains() -> None:
    """ALLOWED_HOSTS should accept explicit domains."""
    s = Settings(ALLOWED_HOSTS=["pawgangs.com", "api.pawgangs.com"])
    assert s.ALLOWED_HOSTS == ["pawgangs.com", "api.pawgangs.com"]


def test_production_rejects_wildcard_allowed_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Production must reject ALLOWED_HOSTS=['*']."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@db:5432/furever")
    monkeypatch.setenv("REDIS_URL", "redis://redis:6379/0")
    monkeypatch.setenv("JWT_SIGNING_KEY", "super-secure-production-jwt-key-32chars!")
    monkeypatch.setenv("RATE_LIMIT_HMAC_KEY", "super-secure-production-rate-limit-key")
    monkeypatch.setenv("OTP_HMAC_KEY", "super-secure-production-otp-hmac-key")
    monkeypatch.setattr(
        Settings, "model_config", SettingsConfigDict(env_file=None, extra="ignore")
    )
    with pytest.raises(ValueError, match="Production ALLOWED_HOSTS must be an explicit list"):
        Settings(ALLOWED_HOSTS=["*"])


def test_production_accepts_explicit_allowed_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Production accepts explicit ALLOWED_HOSTS list."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@db:5432/furever")
    monkeypatch.setenv("REDIS_URL", "redis://redis:6379/0")
    monkeypatch.setenv("JWT_SIGNING_KEY", "super-secure-production-jwt-key-32chars!")
    monkeypatch.setenv("RATE_LIMIT_HMAC_KEY", "super-secure-production-rate-limit-key")
    monkeypatch.setenv("OTP_HMAC_KEY", "super-secure-production-otp-hmac-key")
    monkeypatch.setattr(
        Settings, "model_config", SettingsConfigDict(env_file=None, extra="ignore")
    )
    s = Settings(ALLOWED_HOSTS=["pawgangs.com", "api.pawgangs.com"])
    assert s.ALLOWED_HOSTS == ["pawgangs.com", "api.pawgangs.com"]


def test_production_rejects_default_postgres_credentials_on_db_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Production must reject postgres:postgres credentials even on Compose 'db' host."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://postgres:postgres@db:5432/furever")
    monkeypatch.setenv("REDIS_URL", "rediss://default:secret@redis.example.com:6379/0")
    monkeypatch.setenv("JWT_SIGNING_KEY", "super-secure-production-jwt-key-32chars!")
    monkeypatch.setenv("RATE_LIMIT_HMAC_KEY", "super-secure-production-rate-limit-key")
    monkeypatch.setenv("OTP_HMAC_KEY", "super-secure-production-otp-hmac-key")
    monkeypatch.setattr(
        Settings, "model_config", SettingsConfigDict(env_file=None, extra="ignore")
    )
    with pytest.raises(ValueError, match="default postgres:postgres credentials"):
        Settings(ALLOWED_HOSTS=["pawgangs.com"])


def test_production_rejects_furever_demo_database(monkeypatch: pytest.MonkeyPatch) -> None:
    """Production must reject the local furever_demo database name."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://produser:prodpass@db.supabase.co:5432/furever_demo")
    monkeypatch.setenv("REDIS_URL", "rediss://default:secret@redis.example.com:6379/0")
    monkeypatch.setenv("JWT_SIGNING_KEY", "super-secure-production-jwt-key-32chars!")
    monkeypatch.setenv("RATE_LIMIT_HMAC_KEY", "super-secure-production-rate-limit-key")
    monkeypatch.setenv("OTP_HMAC_KEY", "super-secure-production-otp-hmac-key")
    monkeypatch.setattr(
        Settings, "model_config", SettingsConfigDict(env_file=None, extra="ignore")
    )
    with pytest.raises(ValueError, match="furever_demo"):
        Settings(ALLOWED_HOSTS=["pawgangs.com"])
