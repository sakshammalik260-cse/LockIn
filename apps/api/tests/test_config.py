import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from lockin_api.core.config import (
    REPOSITORY_ROOT,
    MigrationSettings,
    Settings,
    load_settings,
)
from lockin_api.core.exceptions import ConfigurationError
from tests.factories import TEST_PASSWORD, make_settings


def test_testing_profile_and_secret_serialization() -> None:
    settings = make_settings()
    assert settings.app_env == "testing"
    for rendered in (
        repr(settings),
        settings.model_dump_json(),
        str(settings.model_dump()),
    ):
        assert TEST_PASSWORD not in rendered
        assert "postgresql+psycopg://" not in rendered


@pytest.mark.parametrize(
    "values",
    [
        {
            "application_database_url": "postgresql+psycopg://postgres:secret@localhost/lockin_test_x"
        },
        {"application_database_url": "sqlite:///test.db"},
        {"application_database_url": "not-a-url"},
        {
            "application_database_url": "postgresql+psycopg://lockin_app:secret@localhost/lockin_test_x?options=unsafe"
        },
        {"redis_url": "http://localhost:6379"},
        {"redis_url": "redis://localhost:6379/0?socket_timeout=0"},
        {"database_connect_timeout": 0},
        {"database_pool_size": 0},
        {"database_pool_timeout": -1},
        {"cache_operation_timeout": 0},
        {"cors_origins": ["*"]},
        {"cors_origins": ["https://example.com/path"]},
        {"log_level": "anything"},
        {"app_env": "unknown"},
        {"cache_key_namespace": "lockin:development"},
        {
            "application_database_url": f"postgresql+psycopg://lockin_app:{TEST_PASSWORD}@localhost/lockin"
        },
    ],
)
def test_invalid_settings(values: dict[str, object]) -> None:
    with pytest.raises(ValidationError) as raised:
        make_settings(**values)
    assert TEST_PASSWORD not in str(raised.value)


def test_environment_overrides_dotenv(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("API_PORT=8100\nAPP_NAME=FromFile\n", encoding="utf-8")
    monkeypatch.setenv("API_PORT", "8200")
    settings = make_settings(_env_file=env_file)
    assert settings.api_port == 8200
    assert settings.app_name == "FromFile"


def test_default_env_path_is_independent_of_working_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    assert Settings.model_config["env_file"] == REPOSITORY_ROOT / ".env"
    assert (REPOSITORY_ROOT / "pnpm-workspace.yaml").is_file()


def production_values() -> dict[str, object]:
    return {
        "app_env": "production",
        "app_debug": False,
        "log_level": "INFO",
        "application_database_url": f"postgresql+psycopg://lockin_app:{TEST_PASSWORD}@db.example/lockin?sslmode=verify-full&sslrootcert=/certs/ca.pem",
        "redis_url": f"rediss://default:{TEST_PASSWORD}@cache.example:6379/0",
        "cache_key_namespace": "lockin:production",
        "cors_origins": ["https://app.example"],
    }


def test_production_accepts_verified_services() -> None:
    assert make_settings(**production_values()).app_env == "production"


@pytest.mark.parametrize(
    "values",
    [
        {"app_debug": True},
        {"log_level": "DEBUG"},
        {"cors_origins": []},
        {"redis_url": "redis://localhost:6379/0"},
        {"cache_key_namespace": "lockin:development"},
    ],
)
def test_production_rejects_development_defaults(values: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        make_settings(**{**production_values(), **values})


def test_separate_migration_settings() -> None:
    values: dict[str, Any] = {
        "_env_file": None,
        "app_env": "testing",
        "migration_database_url": f"postgresql+psycopg://lockin_migrator:{TEST_PASSWORD}@localhost/lockin_test_unit",
    }
    settings = MigrationSettings(**values)
    assert TEST_PASSWORD not in settings.model_dump_json()
    with pytest.raises(ValidationError):
        MigrationSettings(
            **{
                **values,
                "migration_database_url": make_settings().application_database_url,
            }
        )


def test_startup_configuration_failure_is_sanitized(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setitem(Settings.model_config, "env_file", tmp_path / "absent")
    monkeypatch.delenv("APPLICATION_DATABASE_URL", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)
    with pytest.raises(ConfigurationError) as raised:
        load_settings()
    assert "application_database_url" in str(raised.value)
    assert TEST_PASSWORD not in str(raised.value)
    assert "input_value" not in str(raised.value)
    assert (
        json.loads(make_settings().model_dump_json())["application_database_url"]
        == "**********"
    )


def test_unrelated_host_debug_variable_is_ignored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEBUG", "not-an-application-setting")
    assert make_settings().debug is False


def test_invalid_json_settings_fail_safely(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "not-json")
    with pytest.raises(ConfigurationError, match="Invalid backend configuration"):
        load_settings()
