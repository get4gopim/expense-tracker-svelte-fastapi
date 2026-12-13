from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: SecretStr
    app_secret_key: SecretStr
    app_env: Literal["development", "production"] = "development"
    allowed_hosts: str = "localhost,127.0.0.1"
    trusted_origins: str = ""
    time_zone: str = "Asia/Kolkata"
    currency: str = "INR"
    currency_symbol: str = "₹"
    db_pool_size: int = Field(default=2, ge=1)
    db_max_overflow: int = Field(default=1, ge=0)
    db_pool_timeout_seconds: int = Field(default=10, ge=1)
    db_pool_recycle_seconds: int = Field(default=1800, ge=60)
    session_ttl_hours: int = Field(default=24 * 14, ge=1, le=24 * 90)

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("database_url")
    @classmethod
    def require_postgresql(cls, value: SecretStr) -> SecretStr:
        connection = value.get_secret_value()
        if not connection.startswith(("postgresql://", "postgres://", "postgresql+asyncpg://")):
            raise ValueError("DATABASE_URL must use PostgreSQL.")
        if "YOUR_AIVEN_HOST" in connection or "YOUR_URL_ENCODED_PASSWORD" in connection:
            raise ValueError("Replace the DATABASE_URL placeholders before starting the application.")
        return value

    @field_validator("time_zone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("TIME_ZONE must be a valid IANA timezone.") from exc
        return value

    @model_validator(mode="after")
    def validate_secret(self) -> "Settings":
        if len(self.app_secret_key.get_secret_value()) < 32:
            raise ValueError("APP_SECRET_KEY must contain at least 32 characters.")
        return self

    @property
    def allowed_host_list(self) -> list[str]:
        return [host.strip() for host in self.allowed_hosts.split(",") if host.strip()]

    @property
    def trusted_origin_list(self) -> list[str]:
        return [origin.strip().rstrip("/") for origin in self.trusted_origins.split(",") if origin.strip()]

    @property
    def secure_cookies(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
