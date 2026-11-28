from enum import StrEnum
from pathlib import Path
from typing import Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict, SettingsError
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

from lockin_api.core.exceptions import ConfigurationError

REPOSITORY_ROOT = Path(__file__).resolve().parents[5]


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TESTING = "testing"
    PRODUCTION = "production"


def database_url(value: SecretStr, role: str) -> URL:
    try:
        url = make_url(value.get_secret_value())
        if (
            url.drivername != "postgresql+psycopg"
            or url.username != role
            or not url.password
            or not url.host
            or "," in url.host
            or not url.database
            or set(url.query) - {"sslmode", "sslrootcert", "sslcert", "sslkey"}
        ):
            raise ValueError
        if url.port is not None and not 1 <= url.port <= 65535:
            raise ValueError
    except (ValueError, TypeError, ArgumentError):
        raise ValueError(
            f"Expected a single-host PostgreSQL/Psycopg URL for {role}"
        ) from None
    return url


class CommonSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPOSITORY_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    app_env: Environment = Environment.DEVELOPMENT
    database_connect_timeout: int = Field(default=3, ge=1, le=30)
    database_statement_timeout: float = Field(default=3, gt=0, le=300)


class Settings(CommonSettings):
    app_name: str = Field(default="LockIn", min_length=1, max_length=100)
    app_version: str = Field(default="0.1.0", min_length=1, max_length=40)
    app_debug: bool = False
    api_host: str = Field(default="127.0.0.1", min_length=1, max_length=255)
    api_port: int = Field(default=8000, ge=1, le=65535)
    application_database_url: SecretStr = Field(repr=False)
    database_pool_size: int = Field(default=5, ge=1, le=50)
    database_max_overflow: int = Field(default=5, ge=0, le=50)
    database_pool_timeout: float = Field(default=3, gt=0, le=30)
    redis_url: SecretStr = Field(repr=False)
    cache_connect_timeout: float = Field(default=2, gt=0, le=30)
    cache_operation_timeout: float = Field(default=2, gt=0, le=30)
    cache_max_connections: int = Field(default=10, ge=1, le=100)
    cache_key_namespace: str = Field(
        default="lockin:development", pattern=r"^[A-Za-z0-9:_-]+$"
    )
    cors_origins: list[str] = Field(default_factory=list)
    log_level: str = "INFO"

    @property
    def debug(self) -> bool:
        return self.app_debug

    @field_validator("application_database_url")
    @classmethod
    def validate_database(cls, value: SecretStr) -> SecretStr:
        database_url(value, "lockin_app")
        return value

    @field_validator("redis_url")
    @classmethod
    def validate_cache(cls, value: SecretStr) -> SecretStr:
        try:
            url = urlsplit(value.get_secret_value())
            if (
                url.scheme not in {"redis", "rediss"}
                or not url.hostname
                or url.query
                or url.fragment
                or (url.path and (not url.path[1:].isdigit()))
            ):
                raise ValueError
            _ = url.port
        except ValueError:
            raise ValueError(
                "Expected a Valkey-compatible redis/rediss URL without query options"
            ) from None
        return value

    @field_validator("cors_origins")
    @classmethod
    def validate_origins(cls, values: list[str]) -> list[str]:
        for value in values:
            parsed = urlsplit(value)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.path
                or parsed.query
                or parsed.fragment
                or "*" in value
            ):
                raise ValueError(
                    "CORS origins must be explicit HTTP(S) origins without paths"
                )
        return values

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        value = value.upper()
        if value not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("Unsupported log level")
        return value

    @model_validator(mode="after")
    def environment_policy(self) -> Self:
        db = database_url(self.application_database_url, "lockin_app")
        cache = urlsplit(self.redis_url.get_secret_value())
        if self.app_env == Environment.TESTING:
            if not (db.database or "").startswith("lockin_test_"):
                raise ValueError("Testing requires a dedicated lockin_test_ database")
            if not self.cache_key_namespace.startswith("lockin:test:"):
                raise ValueError("Testing requires a unique lockin:test: namespace")
        if self.app_env == Environment.PRODUCTION and (
            self.debug
            or len(db.password or "") < 24
            or len(cache.password or "") < 24
            or self.log_level == "DEBUG"
            or db.host in {"localhost", "127.0.0.1", "::1"}
            or db.query.get("sslmode") != "verify-full"
            or not db.query.get("sslrootcert")
            or cache.scheme != "rediss"
            or not cache.password
            or cache.hostname in {"localhost", "127.0.0.1", "::1"}
            or self.cache_key_namespace != "lockin:production"
            or not self.cors_origins
            or any(not origin.startswith("https://") for origin in self.cors_origins)
        ):
            raise ValueError(
                "Production requires TLS, authenticated cache, explicit HTTPS CORS, production namespace and debug disabled"
            )
        return self


class MigrationSettings(CommonSettings):
    migration_database_url: SecretStr = Field(repr=False)
    database_statement_timeout: float = Field(default=30, gt=0, le=300)

    @field_validator("migration_database_url")
    @classmethod
    def validate_database(cls, value: SecretStr) -> SecretStr:
        database_url(value, "lockin_migrator")
        return value

    @model_validator(mode="after")
    def environment_policy(self) -> Self:
        url = database_url(self.migration_database_url, "lockin_migrator")
        if self.app_env == Environment.TESTING and not (url.database or "").startswith(
            "lockin_test_"
        ):
            raise ValueError("Testing requires a dedicated lockin_test_ database")
        if self.app_env == Environment.PRODUCTION and (
            url.host in {"localhost", "127.0.0.1", "::1"}
            or len(url.password or "") < 24
            or url.query.get("sslmode") != "verify-full"
            or not url.query.get("sslrootcert")
        ):
            raise ValueError("Production migrations require verified PostgreSQL TLS")
        return self


def load_settings() -> Settings:
    try:
        return Settings()
    except (ValidationError, ValueError, SettingsError) as error:
        fields = (
            sorted(
                {
                    str(item["loc"][0]) if item["loc"] else "environment_policy"
                    for item in error.errors(include_input=False)
                }
            )
            if isinstance(error, ValidationError)
            else ["environment"]
        )
        raise ConfigurationError(
            "Invalid backend configuration: " + ", ".join(fields)
        ) from None
