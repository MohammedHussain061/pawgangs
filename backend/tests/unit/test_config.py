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


def test_production_rejects_mailpit_and_local_smtp(monkeypatch: pytest.MonkeyPatch) -> None:
    """Production must reject Mailpit or local unauthenticated SMTP hosts."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://produser:prodpass@db.supabase.co:5432/furever")
    monkeypatch.setenv("REDIS_URL", "rediss://default:secret@redis.example.com:6379/0")
    monkeypatch.setenv("JWT_SIGNING_KEY", "super-secure-production-jwt-key-32chars!")
    monkeypatch.setenv("RATE_LIMIT_HMAC_KEY", "super-secure-production-rate-limit-key")
    monkeypatch.setenv("OTP_HMAC_KEY", "super-secure-production-otp-hmac-key")
    monkeypatch.setattr(
        Settings, "model_config", SettingsConfigDict(env_file=None, extra="ignore")
    )
    with pytest.raises(ValueError, match="Mailpit"):
        Settings(ALLOWED_HOSTS=["pawgangs.com"], EMAIL_PROVIDER="smtp", SMTP_HOST="mailpit")

    with pytest.raises(ValueError, match="smtp.gmail.com"):
        Settings(ALLOWED_HOSTS=["pawgangs.com"], EMAIL_PROVIDER="smtp", SMTP_HOST="localhost")

    with pytest.raises(ValueError, match="SMTP_PORT=587"):
        Settings(
            ALLOWED_HOSTS=["pawgangs.com"],
            EMAIL_PROVIDER="smtp",
            SMTP_HOST="smtp.gmail.com",
            SMTP_PORT=1025,
            SMTP_USE_TLS=True,
            SMTP_USERNAME="pawgangs4@gmail.com",
            SMTP_PASSWORD="app-password",
            SMTP_FROM_EMAIL="pawgangs4@gmail.com",
        )

    with pytest.raises(ValueError, match="SMTP_USE_TLS"):
        Settings(
            ALLOWED_HOSTS=["pawgangs.com"],
            EMAIL_PROVIDER="smtp",
            SMTP_HOST="smtp.gmail.com",
            SMTP_PORT=587,
            SMTP_USE_TLS=False,
            SMTP_USERNAME="pawgangs4@gmail.com",
            SMTP_PASSWORD="app-password",
            SMTP_FROM_EMAIL="pawgangs4@gmail.com",
        )

    valid_prod_gmail = Settings(
        ALLOWED_HOSTS=["pawgangs.com"],
        EMAIL_PROVIDER="smtp",
        SMTP_HOST="smtp.gmail.com",
        SMTP_PORT=587,
        SMTP_USE_TLS=True,
        SMTP_USERNAME="pawgangs4@gmail.com",
        SMTP_PASSWORD="app-password",
        SMTP_FROM_EMAIL="pawgangs4@gmail.com",
    )
    assert valid_prod_gmail.production_smtp_issues() == []


def test_compose_cloud_forwards_required_production_vars_to_api_and_worker() -> None:
    """compose.cloud.yaml forwards all required production settings consistently to api and worker and secures Redis."""
    from pathlib import Path

    import yaml

    compose_path = Path(__file__).resolve().parents[3] / "compose.cloud.yaml"

    class ComposeLoader(yaml.SafeLoader):
        pass

    def _construct_compose_tag(loader: yaml.SafeLoader, node: yaml.Node) -> object:
        if isinstance(node, yaml.MappingNode):
            return loader.construct_mapping(node, deep=True)
        if isinstance(node, yaml.SequenceNode):
            return loader.construct_sequence(node, deep=True)
        return loader.construct_scalar(node)  # type: ignore[arg-type]

    ComposeLoader.add_constructor("!override", _construct_compose_tag)
    ComposeLoader.add_constructor("!reset", _construct_compose_tag)
    data = yaml.load(compose_path.read_text(encoding="utf-8"), Loader=ComposeLoader)
    services = data["services"]

    required_shared_keys = {
        "ENVIRONMENT",
        "DATABASE_URL",
        "REDIS_URL",
        "SCAN_ALERT_EMAIL_ENABLED",
        "SCAN_ALERT_SMS_ENABLED",
        "JWT_SIGNING_KEY",
        "RATE_LIMIT_HMAC_KEY",
        "OTP_HMAC_KEY",
        "ALLOWED_HOSTS",
        "FRONTEND_BASE_URL",
        "CORS_ALLOWED_ORIGINS",
        "EMAIL_PROVIDER",
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_USE_TLS",
        "SMTP_USERNAME",
        "SMTP_PASSWORD",
        "SMTP_FROM_EMAIL",
        "SMTP_FROM_NAME",
        "WHATSAPP_PROVIDER",
        "TWILIO_ACCOUNT_SID",
        "TWILIO_AUTH_TOKEN",
        "TWILIO_WHATSAPP_FROM_NUMBER",
        "TWILIO_MESSAGING_SERVICE_SID",
        "TWILIO_WHATSAPP_CONTENT_SID",
        "TWILIO_WHATSAPP_AUTH_CONTENT_SID",
        "TWILIO_STATUS_CALLBACK_URL",
        "GOOGLE_MAPS_BROWSER_API_KEY",
        "GOOGLE_MAPS_GEOCODING_API_KEY",
    }

    for svc_name in ("api", "worker"):
        env = services[svc_name]["environment"]
        missing = required_shared_keys - set(env.keys())
        assert not missing, f"{svc_name} missing env keys: {missing}"
        assert "ENVIRONMENT" in env["ENVIRONMENT"]
        assert "CLOUD_REDIS_PASSWORD" in env["REDIS_URL"]

    assert services["api"]["environment"]["ENABLE_IN_PROCESS_OUTBOX_WORKER"] == "false"
    assert "CLOUD_REDIS_PASSWORD" in services["redis"]["environment"]
    assert services["db"]["profiles"] == ["local-only"]
    assert services["minio"]["profiles"] == ["local-only"]
    assert services["mailpit"]["profiles"] == ["local-only"]
    assert "furrever_default" not in str(data.get("networks", {}))


@pytest.mark.asyncio
async def test_production_lifespan_fails_closed_on_readiness_issues() -> None:
    """API lifespan raises RuntimeError in production when production_readiness_issues() is non-empty."""
    from unittest.mock import patch

    from app.main import app, lifespan

    with (
        patch("app.main.settings.ENVIRONMENT", "production"),
        patch.object(
            Settings,
            "production_readiness_issues",
            return_value=["FRONTEND_BASE_URL must use https://"],
        ),
        pytest.raises(RuntimeError, match="Production startup blocked"),
    ):
        async with lifespan(app):
            pass


@pytest.mark.asyncio
async def test_staging_readiness_domainless_valid_and_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Staging accepts domainless localhost:8080 with non-dev secrets & Gmail SMTP, fails closed on missing secrets, and never weakens production."""
    from unittest.mock import patch

    from scripts.notification_worker import main as worker_main

    monkeypatch.setattr(Settings, "model_config", SettingsConfigDict(env_file=None, extra="ignore"))

    valid_staging = Settings(
        ENVIRONMENT="staging",
        DATABASE_URL="postgresql+asyncpg://u:p@db.proj.supabase.co:5432/postgres",
        DB_SSL_MODE="verify-full",
        DB_SSL_CA_FILE="/run/certs/supabase-root-ca.pem",
        REDIS_URL="redis://:secret-redis-pw@redis:6379/1",
        LOCAL_STORAGE_DIR="/app/data/cloud-uploads",
        JWT_SIGNING_KEY="staging-jwt-secret-key-at-least-32-chars!",
        RATE_LIMIT_HMAC_KEY="staging-rl-hmac-secret-16",
        OTP_HMAC_KEY="staging-otp-hmac-secret-16",
        ALLOWED_HOSTS=["localhost", "127.0.0.1"],
        FRONTEND_BASE_URL="http://localhost:8080",
        CORS_ALLOWED_ORIGINS=["http://localhost:8080"],
        EMAIL_PROVIDER="smtp",
        SMTP_HOST="smtp.gmail.com",
        SMTP_PORT=587,
        SMTP_USE_TLS=True,
        SMTP_USERNAME="pawgangs4@gmail.com",
        SMTP_PASSWORD="app-password",
        SMTP_FROM_EMAIL="pawgangs4@gmail.com",
    )
    assert valid_staging.is_staging is True
    assert valid_staging.is_production is False
    assert valid_staging.staging_readiness_issues() == []

    # Same domainless localhost/no-Twilio config MUST still fail production readiness
    still_not_prod = valid_staging.model_copy(update={"ENVIRONMENT": "production"})
    prod_issues = still_not_prod.production_readiness_issues()
    assert any("FRONTEND_BASE_URL must use https://" in i for i in prod_issues)
    assert any("WHATSAPP_PROVIDER" in i for i in prod_issues)

    # Missing staging secrets/auth/Mailpit fail staging_readiness_issues and worker startup
    bad_staging = valid_staging.model_copy(
        update={
            "JWT_SIGNING_KEY": "furever-jwt-secret-at-least-32-chars-long-dev",
            "REDIS_URL": "redis://redis:6379/1",
            "SMTP_HOST": "mailpit",
            "CORS_ALLOWED_ORIGINS": ["*"],
        }
    )
    bad_issues = bad_staging.staging_readiness_issues()
    assert any("JWT_SIGNING_KEY" in i for i in bad_issues)
    assert any("REDIS_URL" in i for i in bad_issues)
    assert any("Mailpit" in i for i in bad_issues)
    assert any("CORS_ALLOWED_ORIGINS" in i for i in bad_issues)

    with (
        patch("scripts.notification_worker.settings", bad_staging),
        pytest.raises(RuntimeError, match="Staging worker startup blocked"),
    ):
        await worker_main()
