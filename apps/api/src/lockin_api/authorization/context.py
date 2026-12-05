"""NFR-01/03: opt-in synthetic transaction context and pool hygiene.

Custom GUCs are forgeable by arbitrary SQL. Never authenticate using these values.
No runtime engine or application endpoint opts into this module.
"""

from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from typing import Any, Never, cast
from weakref import WeakSet

import psycopg
from sqlalchemy import Connection, Engine, event, text
from sqlalchemy.engine import ExecutionContext, NestedTransaction, RootTransaction
from sqlalchemy.exc import DisconnectionError
from sqlalchemy.orm import Session, SessionTransaction
from sqlalchemy.pool import ConnectionPoolEntry, PoolResetState, QueuePool

from lockin_api.authorization.service import (
    ActorContext,
    AuthorizationError,
    require_current_actor,
    require_transaction,
)

SETTINGS = ("lockin.actor_id", "lockin.actor_epoch")
_USED = "lockin_synthetic_authorization_transaction"
_HYGIENIC_ENGINES: WeakSet[Engine] = WeakSet()


def scrub_connection(connection: psycopg.Connection[Any]) -> None:
    """Clear session contamination outside transactions; verify before pool use."""
    connection.rollback()
    previous = connection.autocommit
    try:
        connection.autocommit = True
        with connection.cursor() as cursor:
            for name in SETTINGS:
                cursor.execute("SELECT set_config(%s,'',false)", (name,))
                cursor.execute("SELECT current_setting(%s,true)", (name,))
                if cursor.fetchone() != ("",):
                    raise AuthorizationError("context_cleanup_failed")
    finally:
        connection.autocommit = previous


def install_synthetic_pool_hygiene(engine: Engine) -> None:
    """Install once, before first checkout, on a dedicated synthetic test engine."""
    if (
        engine.dialect.name != "postgresql"
        or engine.dialect.driver != "psycopg"
        or not isinstance(engine.pool, QueuePool)
    ):
        raise AuthorizationError("context_engine_unsupported")
    if engine in _HYGIENIC_ENGINES:
        return

    @event.listens_for(engine, "checkout")
    def checkout(
        connection: psycopg.Connection[Any], record: ConnectionPoolEntry, proxy: object
    ) -> None:
        try:
            scrub_connection(connection)
        except BaseException as error:
            translated = pool_failure(connection, record, error, checkout=True)
            if translated is error:
                raise
            raise translated from error
        record.info.pop(_USED, None)

    @event.listens_for(engine, "reset")
    def reset(
        connection: psycopg.Connection[Any],
        record: ConnectionPoolEntry,
        state: PoolResetState,
    ) -> None:
        if state.terminate_only:
            return
        try:
            scrub_connection(connection)
        except BaseException as error:
            translated = pool_failure(connection, record, error, checkout=False)
            if translated is error:
                raise
            raise translated from error
        record.info.pop(_USED, None)

    _HYGIENIC_ENGINES.add(engine)


def pool_failure(
    connection: psycopg.Connection[Any],
    record: ConnectionPoolEntry,
    error: BaseException,
    *,
    checkout: bool,
) -> BaseException:
    """Discard even unexpected/interruption failures; retain internal causes."""
    try:
        with ExitStack() as cleanup:
            cleanup.callback(connection.close)
            record.invalidate()
    except BaseException as discard_error:
        raise BaseExceptionGroup(
            "context_pool_discard_failed", [error, discard_error]
        ) from discard_error
    if not isinstance(error, Exception):
        return error
    if checkout:
        return DisconnectionError("authorization_context_reset_failed")
    return AuthorizationError("context_cleanup_failed")


def write_local(session: Session, actor: ActorContext | None) -> None:
    values = (str(actor.user_id), str(actor.auth_epoch)) if actor else ("", "")
    for name, value in zip(SETTINGS, values, strict=True):
        actual = session.scalar(
            text("SELECT set_config(:name,:value,true)"), {"name": name, "value": value}
        )
        verified = session.scalar(
            text("SELECT current_setting(:name,true)"), {"name": name}
        )
        if actual != value or verified != value:
            raise AuthorizationError("context_installation_failed")


@dataclass
class _Binding:
    """One Engine-owned Session, Connection and physical root; no shared joins."""

    session: Session
    connection: Connection
    logical: SessionTransaction
    physical: RootTransaction
    driver: psycopg.Connection[Any]
    nested: dict[SessionTransaction, NestedTransaction | None] = field(
        default_factory=dict
    )
    pending: SessionTransaction | None = None
    failed: bool = False
    discarding: bool = False

    def validate(self) -> None:
        c = self.connection
        if (
            self.failed
            or c.closed
            or c.invalidated
            or self.session.get_transaction() is not self.logical
            or not self.logical.is_active
            or c.get_transaction() is not self.physical
            or not self.physical.is_active
            or c.info.get(_USED) is not self.physical
        ):
            raise AuthorizationError("context_transaction_changed")
        current = self.session.get_nested_transaction()
        if self.pending is not None:
            ancestor = current
            while ancestor is not None and ancestor is not self.pending:
                ancestor = ancestor.parent
            if ancestor is not self.pending:
                raise AuthorizationError("context_savepoint_changed")
            parent = self.pending.parent
            expected = self.nested.get(parent) if parent else None
        elif current is None:
            expected = None
        elif current in self.nested:
            expected = self.nested[current]
        else:
            raise AuthorizationError("context_savepoint_unsupported")
        if c.get_nested_transaction() is not expected:
            raise AuthorizationError("context_savepoint_changed")

    def failure(
        self,
        error: BaseException,
        stage: str,
        *,
        defer_session: bool = False,
    ) -> BaseException:
        self.failed = True
        self.discarding = True
        try:
            try:
                # Every callback runs even if another discard operation raises.
                # The captured driver is closed independently of pool bookkeeping.
                with ExitStack() as cleanup:
                    if not defer_session:
                        cleanup.callback(self.session.invalidate)
                    cleanup.callback(self.driver.close)
                    self.connection.invalidate()
            except BaseException as discard_error:
                if not isinstance(error, Exception):
                    raise error from discard_error
                raise AuthorizationError(
                    f"context_{stage}_failed"
                ) from BaseExceptionGroup(
                    "context_discard_failed", [error, discard_error]
                )
        finally:
            self.discarding = False
        if not isinstance(error, Exception):
            return error
        return AuthorizationError(f"context_{stage}_failed")

    def reject(self, reason: str, *, defer_session: bool = False) -> Never:
        error = AuthorizationError(reason)
        raise self.failure(error, "cleanup", defer_session=defer_session) from error

    def guard(
        self,
        connection: Connection,
        cursor: Any,
        statement: str,
        parameters: Any,
        context: ExecutionContext,
        executemany: bool,
    ) -> None:
        if self.discarding:
            return
        try:
            self.validate()
        except BaseException as error:
            translated = self.failure(error, "cleanup")
            if translated is error:
                raise
            raise translated from error

    def boundary(self, connection: Connection) -> None:
        if not self.discarding:
            # Do not close the Session's RootTransaction recursively while its
            # Connection commit/rollback method is still unwinding. The driver
            # is discarded now; logical Session teardown follows at scope exit.
            self.reject("context_transaction_ended", defer_session=True)

    def savepoint(self, connection: Connection, name: str | None) -> None:
        current = self.session.get_nested_transaction()
        if current is None or current in self.nested or self.pending is not None:
            self.reject("context_savepoint_unsupported")
        # SQLAlchemy can lazily materialize several nested Session transactions
        # on the first query. Their physical savepoints are created parent-first.
        while (
            current.parent is not None
            and current.parent.nested
            and current.parent not in self.nested
        ):
            current = current.parent
        self.pending = current
        try:
            self.validate()
        except BaseException as error:
            translated = self.failure(error, "cleanup")
            if translated is error:
                raise
            raise translated from error

    def after_begin(
        self,
        session: Session,
        transaction: SessionTransaction,
        connection: Connection,
    ) -> None:
        if connection is not self.connection or transaction is not self.pending:
            self.reject("context_connection_changed")
        self.nested[transaction] = connection.get_nested_transaction()
        self.pending = None

    def finish(self) -> None:
        self.validate()
        if self.session.in_nested_transaction():
            raise AuthorizationError("context_savepoint_unfinished")
        write_local(self.session, None)


@contextmanager
def synthetic_transaction_context(
    session: Session, actor: ActorContext | None
) -> Iterator[None]:
    """Engine-bound, single-connection explicit Session only; no external joins.

    Bind once before Session-owned savepoints. End the scope before outer commit
    or rollback. Physical termination/replacement and external savepoints fail
    closed; cleanup never starts a transaction to recover an ended binding.
    Causes are internal diagnostics, never a client response or safe log payload.
    """
    require_transaction(session)
    engine = session.bind
    if (
        not isinstance(engine, Engine)
        or session.get_bind() is not engine
        or session.twophase
    ):
        raise AuthorizationError("context_session_unsupported")
    if engine not in _HYGIENIC_ENGINES:
        raise AuthorizationError("context_pool_hygiene_required")
    transaction = session.get_transaction()
    if session.in_nested_transaction() or session.info.get(_USED) is transaction:
        raise AuthorizationError("context_binding_invalid")
    connection = session.connection()
    physical = connection.get_transaction()
    if (
        physical is None
        or not physical.is_active
        or connection.in_nested_transaction()
        or connection.info.get(_USED) is physical
    ):
        raise AuthorizationError("context_binding_invalid")
    if actor is not None:
        require_current_actor(session, actor)
    assert transaction is not None
    driver = cast(psycopg.Connection[Any], connection.connection.driver_connection)
    binding = _Binding(session, connection, transaction, physical, driver)
    session.info[_USED] = transaction
    connection.info[_USED] = physical
    handlers: list[tuple[Any, str, Any]] = [
        (connection, "before_cursor_execute", binding.guard),
        (connection, "commit", binding.boundary),
        (connection, "rollback", binding.boundary),
        (connection, "begin", binding.boundary),
        (connection, "savepoint", binding.savepoint),
        (session, "after_begin", binding.after_begin),
    ]
    installed: list[tuple[Any, str, Any]] = []
    try:
        try:
            for handler in handlers:
                event.listen(*handler)
                installed.append(handler)
            binding.validate()
            write_local(session, actor)
        except BaseException as error:
            translated = binding.failure(error, "installation")
            if translated is error:
                raise
            raise translated from error
        try:
            yield
        except BaseException as primary:
            if binding.failed:
                try:
                    session.invalidate()
                except BaseException as discard_error:
                    raise primary from discard_error
                raise
            try:
                binding.finish()
            except BaseException as cleanup_error:
                try:
                    binding.failure(cleanup_error, "cleanup")
                except BaseException as discard_error:
                    raise primary from discard_error
                cleanup_error.add_note(
                    "Authorization cleanup failed; connection discarded."
                )
                raise primary from cleanup_error
            raise
        else:
            try:
                binding.finish()
            except BaseException as error:
                translated = binding.failure(error, "cleanup")
                if translated is error:
                    raise
                raise translated from error
    finally:
        # If all discard mechanisms fail, leave the failed connection guarded.
        # Arbitrary trusted code can defeat these guards; it is outside the contract.
        if not binding.failed or driver.closed:
            for handler in reversed(installed):
                event.remove(*handler)
