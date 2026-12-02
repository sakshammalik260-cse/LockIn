from typing import Any

from alembic import context
from lockin_api.core.config import MigrationSettings, database_url
from lockin_api.db import models  # noqa: F401 -- explicit metadata registration
from lockin_api.db.base import APPLICATION_SCHEMA, Base
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

settings = context.config.attributes.get("settings") or MigrationSettings()
url = database_url(settings.migration_database_url, "lockin_migrator")


def include_name(
    name: str | None, type_: str, parent_names: dict[str, str | None]
) -> bool:
    return type_ != "schema" or name == APPLICATION_SCHEMA


options: dict[str, Any] = {
    "target_metadata": Base.metadata,
    "version_table_schema": APPLICATION_SCHEMA,
    "include_schemas": True,
    "include_name": include_name,
    "compare_type": True,
    "transaction_per_migration": True,
}

if context.is_offline_mode():
    context.configure(
        url=url, literal_binds=True, dialect_opts={"paramstyle": "named"}, **options
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(
        url,
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={
            "connect_timeout": settings.database_connect_timeout,
            "options": f"-c search_path=public -c statement_timeout={int(settings.database_statement_timeout * 1000)}",
        },
    )
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, **options)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()
