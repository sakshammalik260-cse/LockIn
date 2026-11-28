from typing import Any

import psycopg
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.pool import ConnectionPoolEntry

from lockin_api.core.config import Settings, database_url
from lockin_api.core.exceptions import DependencyUnavailable


def create_database_engine(settings: Settings) -> Engine:
    """Construct a lazy synchronous pool; never open sockets during import."""
    engine = create_engine(
        database_url(settings.application_database_url, "lockin_app"),
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_timeout=settings.database_pool_timeout,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={
            "connect_timeout": settings.database_connect_timeout,
            "options": f"-c search_path=lockin,public -c statement_timeout={int(settings.database_statement_timeout * 1000)}",
        },
    )

    @event.listens_for(engine, "connect")
    def require_runtime_role(
        connection: psycopg.Connection[Any], record: ConnectionPoolEntry
    ) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls, rolreplication, "
                "has_schema_privilege(current_user, 'lockin', 'CREATE'), "
                "pg_has_role(current_user, 'lockin_migrator', 'MEMBER') "
                "FROM pg_roles WHERE rolname = current_user"
            )
            row = cursor.fetchone()
            if row is None or any(row):
                connection.close()
                raise DependencyUnavailable(
                    "Runtime database role is not least privilege"
                )
        connection.rollback()

    return engine
