from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/furever"
    REDIS_URL: str = "redis://localhost:6379/0"
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "INFO"
    RATE_LIMIT_HMAC_KEY: str = "furever-rl-salt-v1-dev-key-change-in-prod"
    JWT_SIGNING_KEY: str = "furever-jwt-secret-at-least-32-chars-long-dev"
    OTP_HMAC_KEY: str = "furever-otp-salt-v1-dev-key-change-in-prod"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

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

    @field_validator("ENVIRONMENT")
    @classmethod
    def validate_environment(cls, v: str) -> str:
        allowed = {"development", "staging", "production"}
        if v not in allowed:
            raise ValueError(f"ENVIRONMENT must be one of {allowed}")
        return v

    @model_validator(mode="after")
    def validate_production_ready(self) -> "Settings":
        """Validate that production configuration is safe."""
        if self.ENVIRONMENT == "production":
            if "postgres:postgres@localhost" in self.DATABASE_URL:
                raise ValueError("Production DATABASE_URL cannot use local placeholder credentials")
            if "redis://localhost" in self.REDIS_URL:
                raise ValueError("Production REDIS_URL cannot use local placeholder credentials")
            if not self.JWT_SIGNING_KEY or len(self.JWT_SIGNING_KEY) < 32 or "dev" in self.JWT_SIGNING_KEY:
                raise ValueError("Production JWT_SIGNING_KEY must be provided, at least 32 characters, and not a dev key")
            if not self.RATE_LIMIT_HMAC_KEY or len(self.RATE_LIMIT_HMAC_KEY) < 16 or "dev" in self.RATE_LIMIT_HMAC_KEY:
                raise ValueError("Production RATE_LIMIT_HMAC_KEY must be a secure production key")
            if not self.OTP_HMAC_KEY or len(self.OTP_HMAC_KEY) < 16 or "dev" in self.OTP_HMAC_KEY:
                raise ValueError("Production OTP_HMAC_KEY must be a secure production key")
        return self

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"


settings = Settings()
