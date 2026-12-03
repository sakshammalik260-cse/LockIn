"""Opt-in tests against actual local PostgreSQL and Valkey, never application data."""

import os
import tempfile
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from psycopg import sql
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.engine import make_url

from lockin_api.cache.client import create_cache_client
from lockin_api.core.config import REPOSITORY_ROOT, MigrationSettings, Settings
from lockin_api.db.engine import create_database_engine
from lockin_api.db.provision import (
    admin_connection,
    local_environment,
    provision_database,
)
from lockin_api.db.session import create_session_factory, transaction
from lockin_api.main import create_app

pytestmark = pytest.mark.integration


@dataclass
class Infrastructure:
    settings: Settings
    migration: MigrationSettings
    admin_values: dict[str, str] = field(repr=False)

    def migration_connection(self) -> psycopg.Connection[tuple[Any, ...]]:
        url = make_url(self.migration.migration_database_url.get_secret_value()).set(
            drivername="postgresql"
        )
        return psycopg.connect(
            url.render_as_string(hide_password=False), connect_timeout=3
        )

    def alembic(self) -> Config:
        config = Config(str(REPOSITORY_ROOT / "database/alembic.ini"))
        config.attributes["settings"] = self.migration
        return config


@pytest.fixture(scope="module")
def infrastructure() -> Iterator[Infrastructure]:
    if os.environ.get("LOCKIN_RUN_INTEGRATION") != "1":
        pytest.skip("Real infrastructure tests require LOCKIN_RUN_INTEGRATION=1")
    values = local_environment()
    identity = uuid.uuid4().hex[:16]
    database = "lockin_test_" + identity
    assert database.startswith("lockin_test_")
    # New unique database only. Never drop or reset any database, even at teardown.
    with admin_connection(values, autocommit=True) as connection:
        connection.execute(
            sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database))
        )
    with admin_connection(values, database) as connection:
        connection.execute("CREATE EXTENSION IF NOT EXISTS vector")
        migration_url = make_url(values["MIGRATION_DATABASE_URL"]).set(
            database=database
        )
        runtime_url = make_url(values["APPLICATION_DATABASE_URL"]).set(
            database=database
        )
        assert migration_url.password and runtime_url.password
        provision_database(connection, migration_url.password, runtime_url.password)
        provision_database(connection, migration_url.password, runtime_url.password)
    settings = Settings(
        _env_file=None,
        app_env="testing",
        app_debug=False,
        application_database_url=SecretStr(
            runtime_url.render_as_string(hide_password=False)
        ),
        redis_url=SecretStr(values["REDIS_URL"]),
        cache_key_namespace="lockin:test:" + identity,
        database_pool_size=2,
        database_max_overflow=0,
    )
    migration = MigrationSettings(
        _env_file=None,
        app_env="testing",
        migration_database_url=SecretStr(
            migration_url.render_as_string(hide_password=False)
        ),
    )
    context = Infrastructure(settings, migration, values)
    command.upgrade(context.alembic(), "head")
    with Path(tempfile.gettempdir(), "lockin-task003-integration-databases.txt").open(
        "a", encoding="utf-8"
    ) as stream:
        stream.write(database + "\n")
    print("Dedicated integration database (retained, no deletion):", database)
    yield context


def test_migration_upgrade_downgrade_repeated_upgrade(
    infrastructure: Infrastructure,
) -> None:
    config = infrastructure.alembic()
    with infrastructure.migration_connection() as connection:
        assert connection.execute(
            "SELECT version_num FROM lockin.alembic_version"
        ).fetchone() == ("0005",)
    command.downgrade(config, "base")
    with infrastructure.migration_connection() as connection:
        assert connection.execute(
            "SELECT count(*) FROM lockin.alembic_version"
        ).fetchone() == (0,)
        assert connection.execute(
            "SELECT extversion FROM pg_extension WHERE extname='vector'"
        ).fetchone() == ("0.8.7",)
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    command.check(config)


def test_authenticated_runtime_and_vector(infrastructure: Infrastructure) -> None:
    engine = create_database_engine(infrastructure.settings)
    try:
        with engine.connect() as connection:
            assert (
                connection.execute(text("SELECT current_user")).scalar_one()
                == "lockin_app"
            )
            assert (
                connection.execute(
                    text("SELECT extversion FROM pg_extension WHERE extname='vector'")
                ).scalar_one()
                == "0.8.7"
            )
            assert (
                connection.execute(
                    text("SELECT '[1,2,3]'::vector <-> '[1,2,3]'::vector")
                ).scalar_one()
                == 0
            )
            privileges = connection.execute(
                text(
                    "SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls, rolreplication FROM pg_roles WHERE rolname=current_user"
                )
            ).one()
            assert not any(privileges)
            for permission in ("CREATE", "TEMP"):
                assert (
                    connection.execute(
                        text(
                            "SELECT has_database_privilege(current_database(), :permission)"
                        ),
                        {"permission": permission},
                    ).scalar_one()
                    is False
                )
            assert (
                connection.execute(
                    text("SELECT has_schema_privilege('lockin', 'USAGE')")
                ).scalar_one()
                is True
            )
            for schema in ("lockin", "public"):
                assert (
                    connection.execute(
                        text("SELECT has_schema_privilege(:schema, 'CREATE')"),
                        {"schema": schema},
                    ).scalar_one()
                    is False
                )
            assert (
                connection.execute(
                    text(
                        "SELECT has_table_privilege('lockin.alembic_version', 'UPDATE')"
                    )
                ).scalar_one()
                is False
            )
        for statement in (
            "CREATE TABLE lockin.forbidden (id integer)",
            "CREATE ROLE forbidden_role",
            "CREATE DATABASE forbidden_database",
            "SET ROLE lockin_migrator",
            "CREATE TEMP TABLE forbidden_temp (id integer)",
        ):
            with (
                pytest.raises(psycopg.errors.InsufficientPrivilege),
                psycopg.connect(
                    make_url(
                        infrastructure.settings.application_database_url.get_secret_value()
                    )
                    .set(drivername="postgresql")
                    .render_as_string(hide_password=False),
                    autocommit=True,
                ) as connection,
            ):
                connection.execute(statement)
    finally:
        engine.dispose()


def test_migration_owner_and_default_dml_privileges(
    infrastructure: Infrastructure,
) -> None:
    table = "probe_" + uuid.uuid4().hex[:12]
    with infrastructure.migration_connection() as connection:
        assert connection.execute("SELECT current_user").fetchone() == (
            "lockin_migrator",
        )
        flags = connection.execute(
            "SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls, rolreplication FROM pg_roles WHERE rolname=current_user"
        ).fetchone()
        assert flags and not any(flags)
        assert connection.execute(
            "SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname='lockin'"
        ).fetchone() == ("lockin_migrator",)
        connection.execute(
            sql.SQL(
                "CREATE TABLE lockin.{} (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, value text NOT NULL)"
            ).format(sql.Identifier(table))
        )
    with infrastructure.migration_connection() as connection:
        assert connection.execute(
            "SELECT has_table_privilege('lockin_app', %s, 'INSERT')",
            ("lockin." + table,),
        ).fetchone() == (False,)
        connection.execute(
            sql.SQL(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON lockin.{} TO lockin_app"
            ).format(sql.Identifier(table))
        )
        connection.execute(
            sql.SQL("GRANT USAGE ON SEQUENCE lockin.{} TO lockin_app").format(
                sql.Identifier(table + "_id_seq")
            )
        )
    engine = create_database_engine(infrastructure.settings)
    factory = create_session_factory(engine)
    try:
        with transaction(factory) as session:
            session.execute(
                text(f"INSERT INTO lockin.{table} (value) VALUES (:value)"),
                {"value": "committed"},
            )
        with pytest.raises(RuntimeError), transaction(factory) as session:
            session.execute(
                text(f"INSERT INTO lockin.{table} (value) VALUES ('rolled-back')")
            )
            raise RuntimeError("intentional transaction rollback")
        with transaction(factory) as session:
            assert session.execute(
                text(f"SELECT value FROM lockin.{table}")
            ).scalars().all() == ["committed"]
            session.execute(text(f"UPDATE lockin.{table} SET value='updated'"))
        with transaction(factory) as session:
            assert (
                session.execute(text(f"SELECT value FROM lockin.{table}")).scalar_one()
                == "updated"
            )
            session.execute(text(f"DELETE FROM lockin.{table}"))
        with engine.connect() as connection:
            assert (
                connection.execute(
                    text(f"SELECT count(*) FROM lockin.{table}")
                ).scalar_one()
                == 0
            )
        with (
            pytest.raises(psycopg.errors.InsufficientPrivilege),
            psycopg.connect(
                make_url(
                    infrastructure.settings.application_database_url.get_secret_value()
                )
                .set(drivername="postgresql")
                .render_as_string(hide_password=False),
                autocommit=True,
            ) as connection,
        ):
            connection.execute(
                sql.SQL("ALTER TABLE lockin.{} ADD COLUMN forbidden integer").format(
                    sql.Identifier(table)
                )
            )
    finally:
        engine.dispose()


def test_real_cache_ping_and_unique_key_cleanup(infrastructure: Infrastructure) -> None:
    cache = create_cache_client(infrastructure.settings)
    suffix = "probe:" + uuid.uuid4().hex
    try:
        assert cache.ping()
        cache.set(suffix, "healthy", ttl_seconds=60)
        assert cache.get(suffix) == "healthy"
        cache.delete(suffix)
        assert cache.get(suffix) is None
    finally:
        cache.delete(suffix)
        cache.close()


def test_real_readiness_and_unavailable_dependencies(
    infrastructure: Infrastructure,
) -> None:
    with TestClient(create_app(infrastructure.settings)) as client:
        response = client.get("/health/ready")
        assert response.status_code == 200
        assert response.json()["checks"] == {
            "database": "available",
            "cache": "available",
        }
    # Closed loopback port simulates real transport failures without stopping services.
    values = infrastructure.settings.model_dump()
    values["application_database_url"] = SecretStr(
        make_url(infrastructure.settings.application_database_url.get_secret_value())
        .set(port=1)
        .render_as_string(hide_password=False)
    )
    values["redis_url"] = SecretStr("redis://127.0.0.1:1/0")
    unavailable = Settings(_env_file=None, **values)
    with TestClient(create_app(unavailable)) as client:
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json()["checks"] == {
            "database": "unavailable",
            "cache": "unavailable",
        }
        assert client.get("/health/live").status_code == 200
        assert "127.0.0.1" not in response.text and "password" not in response.text
