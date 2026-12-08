from pathlib import Path

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
BACKEND_DIR = Path(__file__).resolve().parent.parent.parent


def resolve_local_storage_dir(path: str | Path) -> Path:
    configured_path = Path(path)
    if configured_path.is_absolute():
        return configured_path
    if (ROOT_DIR / "data").is_dir():
        return ROOT_DIR / configured_path
    return BACKEND_DIR / configured_path


class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/furever"
    REDIS_URL: str = "redis://localhost:6379/0"
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "text"  # "text" or "json"
    RATE_LIMIT_HMAC_KEY: str = "furever-rl-salt-v1-dev-key-change-in-prod"
    JWT_SIGNING_KEY: str = "furever-jwt-secret-at-least-32-chars-long-dev"
    JWT_KEYS: dict[str, str] = {}
    JWT_ACTIVE_KEY_ID: str = "v1"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    OTP_HMAC_KEY: str = "furever-otp-salt-v1-dev-key-change-in-prod"
    GOOGLE_MAPS_BROWSER_API_KEY: str | None = None
    GOOGLE_MAPS_GEOCODING_API_KEY: str | None = None
    FRONTEND_BASE_URL: str = "http://localhost:3000"
    CORS_ALLOWED_ORIGINS: list[str] = []

    # Database connection pool & SSL settings (conservative defaults for managed Postgres/Supabase)
    DB_POOL_MODE: str = "direct"  # "direct", "session", "transaction"
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 5
    DB_POOL_RECYCLE: int = 1800
    DB_POOL_PRE_PING: bool = True
    DB_SSL_MODE: str | None = None  # None (auto), "disable", "require", "verify-ca", "verify-full"
    DB_SSL_CA_FILE: str | None = None  # Path to Root CA PEM/CRT (e.g. Supabase prod-ca-2021.crt)

    # Media / Object Storage configuration
    STORAGE_PROVIDER: str = "local"  # "local", "s3"
    LOCAL_STORAGE_DIR: str = "data/uploads"

    # Background worker & notification channel gating
    ENABLE_IN_PROCESS_OUTBOX_WORKER: bool = True
    SCAN_ALERT_EMAIL_ENABLED: bool = True
    SCAN_ALERT_SMS_ENABLED: bool = True

    # Email provider configuration
    EMAIL_PROVIDER: str = "logging"  # "logging", "smtp", "sendgrid", "in_memory"
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 1025
    SMTP_FROM_EMAIL: str = "noreply@pawgangs.local"
    SMTP_FROM_NAME: str = "Pawgangs"
    SMTP_USE_TLS: bool = False
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: SecretStr | None = None
    SENDGRID_API_KEY: str | None = None
    SENDGRID_FROM_EMAIL: str = "alerts@furever.pet"
    SENDGRID_FROM_NAME: str = "Furrever Pet Recovery"
    EMAIL_PAW_BADGE_URL: str | None = None

    # SMS & WhatsApp Provider configuration
    SMS_PROVIDER: str = "logging"  # "logging", "twilio", "in_memory"
    TWILIO_ACCOUNT_SID: str | None = None
    TWILIO_AUTH_TOKEN: str | None = None
    TWILIO_FROM_NUMBER: str | None = None
    TWILIO_MESSAGING_SERVICE_SID: str | None = None

    WHATSAPP_PROVIDER: str = "logging"  # "logging", "twilio", "in_memory"
    TWILIO_WHATSAPP_FROM_NUMBER: str | None = None  # e.g., "whatsapp:+14155238886" (sandbox) or registered business number
    TWILIO_WHATSAPP_CONTENT_SID: str | None = None  # Approved Meta/Twilio Content Template SID for scan alerts
    TWILIO_WHATSAPP_AUTH_CONTENT_SID: str | None = None  # Approved Meta/Twilio Content Template SID for phone OTP authentication
    TWILIO_STATUS_CALLBACK_URL: str | None = None  # Public HTTPS URL for Twilio StatusCallback webhooks (e.g. via Cloudflare Tunnel/ngrok)
    BASE_WEBHOOK_URL: str = "http://localhost:8000"

    # Google OAuth configuration
    GOOGLE_OAUTH_ENABLED: bool = False
    GOOGLE_CLIENT_ID: str | None = None
    GOOGLE_CLIENT_SECRET: str | None = None
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/api/v1/auth/google/callback"

    # Backward-compatible names used by older OAuth integrations.
    GOOGLE_OAUTH_CLIENT_ID: str | None = None
    GOOGLE_OAUTH_CLIENT_SECRET: str | None = None
    GOOGLE_OAUTH_REDIRECT_URI: str = "http://localhost:8000/api/v1/auth/google/callback"

    # Apple Sign In configuration
    APPLE_CLIENT_ID: str | None = None  # Services ID (e.g., com.furever.service)
    APPLE_TEAM_ID: str | None = None  # 10-character Apple Team ID
    APPLE_KEY_ID: str | None = None  # 10-character Key ID from Apple Developer portal
    APPLE_PRIVATE_KEY: str | None = None  # PEM string of the .p8 private key
    APPLE_REDIRECT_URI: str = "http://localhost:8000/api/v1/auth/oauth/apple/callback"

    # Web OAuth UI redirection
    OAUTH_SUCCESS_REDIRECT_URL: str = "/dashboard"
    OAUTH_ERROR_REDIRECT_URL: str = "/sign-in"
    ALLOWED_OAUTH_REDIRECT_ORIGINS: list[str] = [
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "http://localhost:3000",
    ]

    # HTTP security: allowed Host header values (use explicit list in production)
    ALLOWED_HOSTS: list[str] = ["*"]

    # HSTS configuration (only effective in production with HTTPS)
    HSTS_ENABLED: bool = True
    HSTS_MAX_AGE: int = 31536000  # 1 year
    HSTS_INCLUDE_SUBDOMAINS: bool = False  # Default OFF - must be explicitly enabled after verifying all subdomains are HTTPS-capable
    HSTS_PRELOAD: bool = False  # Default OFF - requires explicit opt-in and HSTS preload list submission

    # Commerce & Payment Gateway configuration (disabled until approved/configured)
    COMMERCE_CHECKOUT_ENABLED: bool = False
    COMMERCE_SHIPPING_MINOR_UNITS: int | None = None
    COMMERCE_TAX_BASIS_POINTS: int | None = None
    COMMERCE_TAX_INCLUSIVE: bool = False
    PAYMENT_PROVIDER: str = "unconfigured"  # "unconfigured", "mock", "fake_test", "razorpay"
    PAYMENT_WEBHOOK_SECRET: str | None = None
    PAYMENT_TEST_MODE: bool = False
    RAZORPAY_KEY_ID: str | None = None
    RAZORPAY_KEY_SECRET: str | None = None
    RAZORPAY_WEBHOOK_SECRET: str | None = None

    model_config = SettingsConfigDict(
        env_file=(".env", str(ROOT_DIR / ".env")),
        extra="ignore",
    )

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_database_url(cls, v: str) -> str:
        if not v.startswith(("postgresql://", "postgresql+asyncpg://")):
            raise ValueError("DATABASE_URL must be a PostgreSQL URL")
        return v

    @field_validator("REDIS_URL")
    @classmethod
    def validate_redis_url(cls, v: str) -> str:
        if not v.startswith(("redis://", "rediss://")):
            raise ValueError("REDIS_URL must be a Redis URL")
        return v

    @field_validator("DB_SSL_MODE")
    @classmethod
    def validate_db_ssl_mode(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        allowed = {"disable", "require", "verify-ca", "verify-full"}
        if v not in allowed:
            raise ValueError(f"DB_SSL_MODE must be one of {allowed}")
        return v

    @field_validator("DB_POOL_MODE")
    @classmethod
    def validate_db_pool_mode(cls, v: str) -> str:
        allowed = {"direct", "session", "transaction"}
        normalized = v.strip().lower()
        if normalized not in allowed:
            raise ValueError(f"DB_POOL_MODE must be one of {allowed}")
        return normalized

    @field_validator("STORAGE_PROVIDER")
    @classmethod
    def validate_storage_provider(cls, v: str) -> str:
        allowed = {"local", "s3"}
        normalized = v.strip().lower()
        if normalized not in allowed:
            raise ValueError(f"STORAGE_PROVIDER must be one of {allowed}")
        return normalized

    @field_validator("ENVIRONMENT")
    @classmethod
    def validate_environment(cls, v: str) -> str:
        allowed = {"development", "staging", "production"}
        if v not in allowed:
            raise ValueError(f"ENVIRONMENT must be one of {allowed}")
        return v

    @staticmethod
    def _is_placeholder_or_missing(value: str | None) -> bool:
        if value is None:
            return True
        stripped = value.strip()
        if not stripped:
            return True
        low = stripped.lower()
        return any(
            marker in low
            for marker in ("your_", "placeholder", "changeme", "example", "replace_me", "dummy", "xxxx")
        )

    @staticmethod
    def _is_explicit_placeholder(value: str | None) -> bool:
        if value is None or not value.strip():
            return False
        low = value.strip().lower()
        return any(
            marker in low
            for marker in ("your_", "placeholder", "changeme", "example", "replace_me", "dummy", "xxxx")
        )

    def production_readiness_issues(self) -> list[str]:
        """Return missing or placeholder production configuration items without exposing secret values."""
        issues: list[str] = []
        if "postgres:postgres@localhost" in self.DATABASE_URL or "postgres:postgres@db:" in self.DATABASE_URL:
            issues.append("DATABASE_URL uses local placeholder credentials")
        if "redis://localhost" in self.REDIS_URL or "redis://redis:" in self.REDIS_URL:
            issues.append("REDIS_URL uses local placeholder credentials")
        if not self.FRONTEND_BASE_URL.startswith("https://"):
            issues.append("FRONTEND_BASE_URL must use https://")
        low_frontend = self.FRONTEND_BASE_URL.lower()
        if "localhost" in low_frontend or "127.0.0.1" in low_frontend:
            issues.append("FRONTEND_BASE_URL cannot point to localhost or 127.0.0.1 in production")
        if "*" in self.CORS_ALLOWED_ORIGINS:
            issues.append("CORS_ALLOWED_ORIGINS cannot contain wildcard '*' with credentials")
        if self._is_placeholder_or_missing(self.GOOGLE_MAPS_BROWSER_API_KEY):
            issues.append("GOOGLE_MAPS_BROWSER_API_KEY is missing or placeholder")
        if self._is_placeholder_or_missing(self.GOOGLE_MAPS_GEOCODING_API_KEY):
            issues.append("GOOGLE_MAPS_GEOCODING_API_KEY is missing or placeholder")
        if self.WHATSAPP_PROVIDER.lower() != "twilio":
            issues.append("WHATSAPP_PROVIDER must be 'twilio' in production")
        if self._is_placeholder_or_missing(self.TWILIO_ACCOUNT_SID) or self._is_placeholder_or_missing(self.TWILIO_AUTH_TOKEN):
            issues.append("TWILIO_ACCOUNT_SID or TWILIO_AUTH_TOKEN is missing or placeholder")
        if self._is_placeholder_or_missing(self.TWILIO_WHATSAPP_FROM_NUMBER) and self._is_placeholder_or_missing(self.TWILIO_MESSAGING_SERVICE_SID):
            issues.append("Twilio WhatsApp sender (TWILIO_WHATSAPP_FROM_NUMBER or TWILIO_MESSAGING_SERVICE_SID) is missing")
        if self._is_placeholder_or_missing(self.TWILIO_WHATSAPP_CONTENT_SID):
            issues.append("TWILIO_WHATSAPP_CONTENT_SID is missing or placeholder")
        if self._is_placeholder_or_missing(self.TWILIO_WHATSAPP_AUTH_CONTENT_SID):
            issues.append("TWILIO_WHATSAPP_AUTH_CONTENT_SID is missing or placeholder")
        if self._is_placeholder_or_missing(self.TWILIO_STATUS_CALLBACK_URL) or not str(self.TWILIO_STATUS_CALLBACK_URL).startswith("https://"):
            issues.append("TWILIO_STATUS_CALLBACK_URL must use https://")
        if self.STORAGE_PROVIDER == "local" and self._is_placeholder_or_missing(self.LOCAL_STORAGE_DIR):
            issues.append("LOCAL_STORAGE_DIR must be configured for local storage")
        provider_norm = (self.EMAIL_PROVIDER or "").strip().lower()
        if (self.SMTP_HOST or "").strip().lower() == "mailpit":
            issues.append("Local SMTP/Mailpit email provider cannot be used in production")
        elif provider_norm == "smtp":
            issues.extend(self.production_smtp_issues())
        elif provider_norm == "sendgrid":
            if self._is_placeholder_or_missing(self.SENDGRID_API_KEY):
                issues.append("SENDGRID_API_KEY is missing or placeholder")
        else:
            issues.append("Production requires an explicit real email provider ('smtp' with Gmail or 'sendgrid')")
        return issues

    def staging_readiness_issues(self) -> list[str]:
        """Return missing or unsafe configuration items for domainless cloud staging."""
        issues: list[str] = []
        if "postgres:postgres@" in self.DATABASE_URL or "/furever_demo" in self.DATABASE_URL.split("?")[0]:
            issues.append("Staging DATABASE_URL must target external Supabase, not local postgres:postgres or furever_demo")
        if self.DB_SSL_MODE not in {"verify-ca", "verify-full"}:
            issues.append("Staging DB_SSL_MODE must be 'verify-ca' or 'verify-full'")
        if self.DB_SSL_MODE == "verify-full" and self._is_placeholder_or_missing(self.DB_SSL_CA_FILE):
            issues.append("Staging DB_SSL_CA_FILE is required when DB_SSL_MODE=verify-full")
        if "redis://localhost" in self.REDIS_URL or "redis://redis:" in self.REDIS_URL:
            issues.append("Staging REDIS_URL must use authenticated cloud Redis")
        if not self.JWT_SIGNING_KEY or len(self.JWT_SIGNING_KEY) < 32 or "dev" in self.JWT_SIGNING_KEY:
            issues.append("Staging JWT_SIGNING_KEY must be at least 32 characters and not a dev key")
        if not self.RATE_LIMIT_HMAC_KEY or len(self.RATE_LIMIT_HMAC_KEY) < 16 or "dev" in self.RATE_LIMIT_HMAC_KEY:
            issues.append("Staging RATE_LIMIT_HMAC_KEY must be a non-dev secret key")
        if not self.OTP_HMAC_KEY or len(self.OTP_HMAC_KEY) < 16 or "dev" in self.OTP_HMAC_KEY:
            issues.append("Staging OTP_HMAC_KEY must be a non-dev secret key")
        if self.ALLOWED_HOSTS == ["*"]:
            issues.append("Staging ALLOWED_HOSTS must be an explicit restricted list, not ['*']")
        if not self.CORS_ALLOWED_ORIGINS or "*" in self.CORS_ALLOWED_ORIGINS:
            issues.append("Staging CORS_ALLOWED_ORIGINS must list exact origins without wildcard '*'")
        if not self.FRONTEND_BASE_URL.startswith(("http://", "https://")):
            issues.append("Staging FRONTEND_BASE_URL must be a valid http:// or https:// URL")
        if self.STORAGE_PROVIDER == "local" and self._is_placeholder_or_missing(self.LOCAL_STORAGE_DIR):
            issues.append("Staging LOCAL_STORAGE_DIR must be configured for persistent uploads")
        provider_norm = (self.EMAIL_PROVIDER or "").strip().lower()
        if (self.SMTP_HOST or "").strip().lower() == "mailpit":
            issues.append("Mailpit cannot be used in staging")
        elif provider_norm == "smtp":
            issues.extend(self.production_smtp_issues())
        elif provider_norm == "sendgrid":
            if self._is_placeholder_or_missing(self.SENDGRID_API_KEY):
                issues.append("SENDGRID_API_KEY is missing or placeholder")
        else:
            issues.append("Staging requires an explicit real email provider ('smtp' with Gmail or 'sendgrid')")
        return issues

    def production_smtp_issues(self) -> list[str]:
        """Return validation issues if SMTP settings do not satisfy secure production Gmail SMTP."""
        issues: list[str] = []
        host_norm = (self.SMTP_HOST or "").strip().lower()
        if host_norm != "smtp.gmail.com":
            issues.append("Production SMTP_HOST must be smtp.gmail.com (Mailpit/local SMTP is disabled)")
        if self.SMTP_PORT != 587:
            issues.append("Production Gmail SMTP requires SMTP_PORT=587")
        if not self.SMTP_USE_TLS:
            issues.append("Production Gmail SMTP requires SMTP_USE_TLS=True")
        has_username = bool(self.SMTP_USERNAME and self.SMTP_USERNAME.strip())
        has_password = bool(self.SMTP_PASSWORD and self.SMTP_PASSWORD.get_secret_value().strip())
        if not has_username or not has_password:
            issues.append("Production Gmail SMTP requires both SMTP_USERNAME and SMTP_PASSWORD")
        from_email = (self.SMTP_FROM_EMAIL or "").strip().lower()
        if not from_email or "@" not in from_email or from_email.endswith(".local"):
            issues.append("Production Gmail SMTP requires a valid non-local SMTP_FROM_EMAIL")
        return issues

    @field_validator("SMTP_USERNAME", "SMTP_PASSWORD", mode="before")
    @classmethod
    def normalize_optional_smtp_credentials(cls, v: object) -> object:
        """Treat empty or whitespace-only SMTP credential values as unset (None)."""
        if isinstance(v, str) and not v.strip():
            return None
        if isinstance(v, SecretStr) and not v.get_secret_value().strip():
            return None
        return v

    @model_validator(mode="after")
    def validate_smtp_auth_configuration(self) -> "Settings":
        """Require paired SMTP credentials, TLS for auth, and mandatory auth for Gmail SMTP."""
        has_username = bool(self.SMTP_USERNAME and self.SMTP_USERNAME.strip())
        has_password = bool(self.SMTP_PASSWORD and self.SMTP_PASSWORD.get_secret_value().strip())
        if has_username != has_password:
            raise ValueError("SMTP_USERNAME and SMTP_PASSWORD must both be configured or both be absent")
        if has_username and not self.SMTP_USE_TLS:
            raise ValueError("SMTP_USE_TLS must be enabled when SMTP authentication is configured")
        host_norm = (self.SMTP_HOST or "").strip().lower()
        if self.EMAIL_PROVIDER.strip().lower() == "smtp" and host_norm in {
            "smtp.gmail.com",
            "smtp.googlemail.com",
        }:
            if not has_username or not has_password:
                raise ValueError(
                    "Gmail SMTP requires both SMTP_USERNAME and SMTP_PASSWORD to be configured"
                )
            if not self.SMTP_USE_TLS:
                raise ValueError("Gmail SMTP requires SMTP_USE_TLS=True")
        return self

    @field_validator("ALLOWED_HOSTS")
    @classmethod
    def validate_allowed_hosts(cls, v: list[str]) -> list[str]:
        """Validate ALLOWED_HOSTS configuration (non-production checks)."""
        if not v:
            raise ValueError("ALLOWED_HOSTS cannot be empty")
        for host in v:
            if not host or not host.strip():
                raise ValueError("ALLOWED_HOSTS cannot contain empty entries")
        # In non-production, allow wildcard "*" as a convenient default.
        # Production-specific validation (rejecting "*") happens in validate_production_ready.
        return [h.strip() for h in v]

    @model_validator(mode="after")
    def validate_production_ready(self) -> "Settings":
        """Validate that production configuration is safe."""
        if self.ENVIRONMENT == "production":
            if "postgres:postgres@" in self.DATABASE_URL:
                raise ValueError(
                    "Production DATABASE_URL cannot use local placeholder or default postgres:postgres credentials"
                )
            if "/furever_demo" in self.DATABASE_URL.split("?")[0]:
                raise ValueError("Production DATABASE_URL cannot use the local furever_demo database")
            if "redis://localhost" in self.REDIS_URL:
                raise ValueError("Production REDIS_URL cannot use local placeholder credentials")
            if not self.JWT_SIGNING_KEY or len(self.JWT_SIGNING_KEY) < 32 or "dev" in self.JWT_SIGNING_KEY:
                raise ValueError("Production JWT_SIGNING_KEY must be provided, at least 32 characters, and not a dev key")
            if not self.RATE_LIMIT_HMAC_KEY or len(self.RATE_LIMIT_HMAC_KEY) < 16 or "dev" in self.RATE_LIMIT_HMAC_KEY:
                raise ValueError("Production RATE_LIMIT_HMAC_KEY must be a secure production key")
            if not self.OTP_HMAC_KEY or len(self.OTP_HMAC_KEY) < 16 or "dev" in self.OTP_HMAC_KEY:
                raise ValueError("Production OTP_HMAC_KEY must be a secure production key")
            # Production must not use wildcard ALLOWED_HOSTS
            if self.ALLOWED_HOSTS == ["*"]:
                raise ValueError("Production ALLOWED_HOSTS must be an explicit list of domains, not ['*']")
            # Production must never point to local Mailpit or unauthenticated/non-Gmail SMTP
            smtp_host_norm = (self.SMTP_HOST or "").strip().lower()
            if smtp_host_norm == "mailpit":
                raise ValueError("Production SMTP_HOST cannot point to local Mailpit")
            if self.EMAIL_PROVIDER.strip().lower() == "smtp":
                smtp_issues = self.production_smtp_issues()
                if smtp_issues:
                    raise ValueError(smtp_issues[0])
        return self

    @property
    def is_staging(self) -> bool:
        return self.ENVIRONMENT == "staging"

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def is_deployed(self) -> bool:
        return self.ENVIRONMENT in {"staging", "production"}


settings = Settings()
