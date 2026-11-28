"""Explicit local administrator tooling. Never imported by application startup."""

import os
import secrets
from collections.abc import Mapping
from typing import Any

import psycopg
from dotenv import dotenv_values
from psycopg import sql
from sqlalchemy.engine import URL, make_url

from lockin_api.core.config import REPOSITORY_ROOT

MANAGED_ROLE_COMMENT = "LockIn local data foundation managed role"


def local_environment() -> dict[str, str]:
    values = {**dotenv_values(REPOSITORY_ROOT / ".env"), **os.environ}
    keys = {
        "POSTGRES_HOST",
        "POSTGRES_PORT",
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "APPLICATION_DATABASE_URL",
        "MIGRATION_DATABASE_URL",
        "REDIS_URL",
    }
    return {
        key: value for key, value in values.items() if key in keys and value is not None
    }


def admin_connection(
    values: Mapping[str, str], database: str | None = None, *, autocommit: bool = False
) -> psycopg.Connection[Any]:
    host = values.get("POSTGRES_HOST", "127.0.0.1")
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("Provisioning is restricted to local PostgreSQL")
    return psycopg.connect(
        host=host,
        port=int(values.get("POSTGRES_PORT", "5432")),
        dbname=database or values["POSTGRES_DB"],
        user=values["POSTGRES_USER"],
        password=values["POSTGRES_PASSWORD"],
        connect_timeout=3,
        options="-c statement_timeout=10000 -c lock_timeout=3000",
        autocommit=autocommit,
    )


def provision_database(
    connection: psycopg.Connection[Any],
    migration_password: str,
    application_password: str,
) -> None:
    """Repeatable role/schema grants, scoped to the connected database; no data deletion."""
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            "SELECT current_database(), rolsuper FROM pg_roles WHERE rolname=current_user"
        )
        current = cursor.fetchone()
        if (
            current is None
            or not current[1]
            or current[0] in {"postgres", "template0", "template1"}
        ):
            raise ValueError(
                "Provisioning requires an administrator and an application/test database"
            )
        database = sql.Identifier(current[0])
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtext('lockin:local-provision'))"
        )
        cursor.execute(
            "SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname='lockin'"
        )
        owner = cursor.fetchone()
        if owner and owner[0] != "lockin_migrator":
            raise ValueError("Refusing to take over an existing schema")
        for role, password in [
            ("lockin_migrator", migration_password),
            ("lockin_app", application_password),
        ]:
            cursor.execute(
                "SELECT shobj_description(oid, 'pg_authid') FROM pg_roles WHERE rolname=%s",
                (role,),
            )
            existing = cursor.fetchone()
            if existing is not None and existing[0] != MANAGED_ROLE_COMMENT:
                raise ValueError("Refusing to take over an existing unmanaged role")
            cursor.execute(
                "SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member WHERE r.rolname=%s",
                (role,),
            )
            if cursor.fetchone():
                raise ValueError(
                    "Managed roles must have no inherited role memberships"
                )
            if existing is None:
                cursor.execute(
                    sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role))
                )
                cursor.execute(
                    sql.SQL("COMMENT ON ROLE {} IS {}").format(
                        sql.Identifier(role), sql.Literal(MANAGED_ROLE_COMMENT)
                    )
                )
            # Send a SCRAM verifier, not a plaintext password in a DDL statement.
            verifier = connection.pgconn.encrypt_password(
                password.encode(), role.encode(), b"scram-sha-256"
            ).decode()
            cursor.execute(
                sql.SQL(
                    "ALTER ROLE {} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD {}"
                ).format(sql.Identifier(role), sql.Literal(verifier))
            )
        cursor.execute(
            sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(database)
        )
        cursor.execute(
            sql.SQL(
                "GRANT CONNECT ON DATABASE {} TO lockin_migrator, lockin_app"
            ).format(database)
        )
        cursor.execute(
            "CREATE SCHEMA IF NOT EXISTS lockin AUTHORIZATION lockin_migrator"
        )
        cursor.execute("REVOKE ALL ON SCHEMA lockin FROM PUBLIC")
        cursor.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        cursor.execute("GRANT USAGE ON SCHEMA public TO lockin_migrator, lockin_app")
        cursor.execute("REVOKE ALL ON SCHEMA lockin FROM lockin_app")
        cursor.execute("GRANT USAGE ON SCHEMA lockin TO lockin_app")
        cursor.execute("REVOKE ALL ON ALL TABLES IN SCHEMA lockin FROM lockin_app")
        cursor.execute(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA lockin TO lockin_app"
        )
        cursor.execute("REVOKE ALL ON ALL SEQUENCES IN SCHEMA lockin FROM lockin_app")
        cursor.execute(
            "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA lockin TO lockin_app"
        )
        cursor.execute(
            "ALTER DEFAULT PRIVILEGES FOR ROLE lockin_migrator IN SCHEMA lockin GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO lockin_app"
        )
        cursor.execute(
            "ALTER DEFAULT PRIVILEGES FOR ROLE lockin_migrator IN SCHEMA lockin GRANT USAGE, SELECT ON SEQUENCES TO lockin_app"
        )
        cursor.execute(
            "ALTER DEFAULT PRIVILEGES FOR ROLE lockin_migrator REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC"
        )
        cursor.execute("SELECT to_regclass('lockin.alembic_version')")
        version_table = cursor.fetchone()
        if version_table is not None and version_table[0] is not None:
            cursor.execute("REVOKE ALL ON TABLE lockin.alembic_version FROM lockin_app")
        cursor.execute("SELECT extversion FROM pg_extension WHERE extname='vector'")
        if cursor.fetchone() is None:
            raise ValueError("The administrator must enable vector before provisioning")


def provision_local() -> None:
    values = local_environment()
    additions: dict[str, str] = {}
    passwords = []
    for key, role in [
        ("MIGRATION_DATABASE_URL", "lockin_migrator"),
        ("APPLICATION_DATABASE_URL", "lockin_app"),
    ]:
        if values.get(key):
            url = make_url(values[key])
            if (
                url.drivername != "postgresql+psycopg"
                or url.username != role
                or not url.password
                or url.database != values["POSTGRES_DB"]
                or url.host not in {"localhost", "127.0.0.1", "::1"}
                or (url.port or 5432) != int(values.get("POSTGRES_PORT", "5432"))
            ):
                raise ValueError("Existing role URL does not match the local target")
            passwords.append(url.password)
        else:
            password = secrets.token_urlsafe(32)
            url = URL.create(
                "postgresql+psycopg",
                username=role,
                password=password,
                host="127.0.0.1",
                port=int(values.get("POSTGRES_PORT", "5432")),
                database=values["POSTGRES_DB"],
            )
            additions[key] = url.render_as_string(hide_password=False)
            passwords.append(password)
    with admin_connection(values) as connection:
        provision_database(connection, passwords[0], passwords[1])
    if additions:
        # Append only absent keys; never replace Task 002 bootstrap values.
        with (REPOSITORY_ROOT / ".env").open(
            "a", encoding="utf-8", newline="\n"
        ) as stream:
            stream.write("\n# Least-privilege local roles (generated; do not share).\n")
            for key, value in additions.items():
                stream.write(f"{key}={value}\n")
    print(
        "Local runtime and migration roles provisioned; existing environment values preserved. No credentials displayed."
    )


def main() -> None:
    try:
        provision_local()
    except (psycopg.Error, ValueError, KeyError, OSError):
        raise SystemExit(
            "Local provisioning failed. Verify administrator configuration, existing role ownership and local service health; credentials suppressed."
        ) from None


if __name__ == "__main__":
    main()
