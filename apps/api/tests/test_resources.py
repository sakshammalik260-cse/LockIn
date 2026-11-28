from unittest.mock import MagicMock, patch

import pytest
from fastapi import Request
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import QueuePool
from valkey.exceptions import ConnectionError as CacheConnectionError

from lockin_api.cache.client import CacheClient
from lockin_api.core.exceptions import DependencyUnavailable
from lockin_api.db.engine import create_database_engine
from lockin_api.db.session import create_session_factory, get_session, transaction
from tests.factories import make_settings


def test_engine_factory_opens_no_connection() -> None:
    with patch(
        "psycopg.connect", side_effect=AssertionError("unexpected connection")
    ) as connect:
        engine = create_database_engine(make_settings())
        assert isinstance(engine.pool, QueuePool)
        assert engine.pool.size() == 5
        connect.assert_not_called()
        engine.dispose()


def test_request_session_rolls_back_and_closes() -> None:
    session = MagicMock(spec=Session)
    session.__enter__.return_value = session
    factory = MagicMock(return_value=session)
    request = MagicMock(spec=Request)
    request.app.state.session_factory = factory
    dependency = get_session(request)
    assert next(dependency) is session
    with pytest.raises(RuntimeError, match="unit failure"):
        dependency.throw(RuntimeError("unit failure"))
    session.rollback.assert_called_once()
    session.__exit__.assert_called_once()


def test_transaction_context_commits_and_rolls_back() -> None:
    # SQLite is an isolated unit-test harness only; real PostgreSQL is tested separately.
    engine = create_engine("sqlite://")
    factory = create_session_factory(engine)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE probe (value INTEGER)"))
    with transaction(factory) as session:
        session.execute(text("INSERT INTO probe VALUES (1)"))
    with pytest.raises(RuntimeError), transaction(factory) as session:
        session.execute(text("INSERT INTO probe VALUES (2)"))
        raise RuntimeError("rollback")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT value FROM probe")).scalars().all() == [
            1
        ]
    assert session.get_transaction() is None
    engine.dispose()


@pytest.mark.parametrize("operation", ["ping", "set", "get", "delete"])
def test_cache_errors_are_sanitized(operation: str) -> None:
    client = MagicMock()
    getattr(client, operation).side_effect = CacheConnectionError(
        "redis://private:secret@internal"
    )
    cache = CacheClient(client, "lockin:test:unit")
    with pytest.raises(DependencyUnavailable, match="^Cache unavailable$"):
        if operation == "set":
            cache.set("key", "value", ttl_seconds=60)
        elif operation == "ping":
            cache.ping()
        elif operation == "get":
            cache.get("key")
        else:
            cache.delete("key")


def test_cache_namespace_and_cleanup() -> None:
    client = MagicMock()
    cache = CacheClient(client, "lockin:test:unit")
    assert cache.key("probe") == "lockin:test:unit:probe"
    cache.set("probe", "healthy", ttl_seconds=60)
    client.set.assert_called_once_with("lockin:test:unit:probe", "healthy", ex=60)
    with pytest.raises(ValueError):
        cache.key(" ")
    with pytest.raises(ValueError):
        cache.set("probe", "value", ttl_seconds=0)
    cache.close()
    client.close.assert_called_once()
    client.connection_pool.disconnect.assert_called_once()


def test_cache_cleanup_failure_is_sanitized_and_disconnects() -> None:
    client = MagicMock()
    client.close.side_effect = CacheConnectionError("private cache URL")
    cache = CacheClient(client, "lockin:test:unit")
    with pytest.raises(DependencyUnavailable, match="^Cache cleanup failed$"):
        cache.close()
    client.connection_pool.disconnect.assert_called_once()
