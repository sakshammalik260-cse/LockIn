from typing import Any

from lockin_api.core.config import Settings

# Deliberately synthetic credentials; unit tests never read the developer .env.
TEST_PASSWORD = "synthetic-unit-only-password-value"


def settings_values(**overrides: Any) -> dict[str, Any]:
    return {
        "_env_file": None,
        "app_env": "testing",
        "application_database_url": f"postgresql+psycopg://lockin_app:{TEST_PASSWORD}@127.0.0.1:5432/lockin_test_unit",
        "redis_url": "redis://127.0.0.1:6379/15",
        "cache_key_namespace": "lockin:test:unit",
        **overrides,
    }


def make_settings(**overrides: Any) -> Settings:
    return Settings(**settings_values(**overrides))
