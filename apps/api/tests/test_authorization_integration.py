"""FR-01/29, NFR-01/03/06: disposable synthetic authorization, never live auth."""

from asyncio import CancelledError
from dataclasses import replace
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.orm import Session

from lockin_api.authorization import context as context_module
from lockin_api.authorization.context import (
    install_synthetic_pool_hygiene,
    synthetic_transaction_context,
    write_local,
)
from lockin_api.authorization.service import (
    AccountStatus,
    AuthorizationError,
    Role,
    authorize_synthetic,
    load_synthetic_actor,
)
from lockin_api.consent.policy import PolicyCatalogue, SyntheticPolicy
from lockin_api.consent.service import record
from lockin_api.db.provision import admin_connection, provision_database
from lockin_api.db.session import create_session_factory
from lockin_api.identity.service import provision_synthetic_account, transition_account

from .test_integration import Infrastructure

pytestmark = pytest.mark.integration
PURPOSE = "ai_personalization"
POLICY = SyntheticPolicy(PURPOSE, "synthetic.v1", "Synthetic test policy", True)
CATALOGUE = PolicyCatalogue((POLICY,))
PRIVATE = ("app_users", "auth_identities", "profiles", "user_roles", "consents")


@pytest.fixture
def owner(infrastructure: Infrastructure):
    engine = create_engine(
        infrastructure.migration.migration_database_url.get_secret_value(),
        pool_size=1,
        max_overflow=0,
        hide_parameters=True,
        connect_args={"options": "-c lock_timeout=1000 -c statement_timeout=3000"},
    )
    install_synthetic_pool_hygiene(engine)
    try:
        yield engine
    finally:
        engine.dispose()


def account(owner):
    with Session(owner) as s, s.begin():
        user = provision_synthetic_account(
            s,
            issuer="synthetic:" + uuid4().hex,
            subject=uuid4().hex,
            display_name="Synthetic authorization student",
        )
        transition_account(s, user, "active", expected_epoch=0)
        return load_synthetic_actor(s, user)


def read(s, actor, owner=None, **kw):
    return authorize_synthetic(
        s,
        actor,
        resource="profile",
        resource_id=owner or actor.user_id,
        operation="read",
        **kw,
    )


def consent(s, actor, granted=True, expected=0):
    return record(
        s,
        actor.user_id,
        purpose=PURPOSE,
        policy_version=POLICY.version,
        granted=granted,
        request_id=uuid4(),
        expected_revision=expected,
        catalogue=CATALOGUE,
    )


def test_authorization_ownership_and_default_denial(owner) -> None:
    a, b = account(owner), account(owner)
    with Session(owner) as s, s.begin():
        assert read(s, a)
        assert not read(s, a, b.user_id)
        assert not read(s, a, uuid4())
        own, other = consent(s, a), consent(s, b)
        for resource_id, expected in (
            (own.id, True),
            (other.id, False),
            (uuid4(), False),
        ):
            assert (
                authorize_synthetic(
                    s,
                    a,
                    resource="consent",
                    resource_id=resource_id,
                    operation="read_history",
                )
                is expected
            )
        for resource, operation in (
            ("auth_identity", "read"),
            ("role", "modify"),
            ("profile", "delete"),
            ("AI", "process"),
            ("unknown", "read"),
        ):
            assert not authorize_synthetic(
                s, a, resource=resource, resource_id=a.user_id, operation=operation
            )
        with pytest.raises(AuthorizationError):
            read(s, None, a.user_id)
        # Forged structural roles cannot replace persisted authority.
        with pytest.raises(AuthorizationError):
            read(s, replace(a, roles=frozenset({Role.ADMIN})))
    with Session(owner) as s, s.begin():
        s.execute(
            text("INSERT INTO lockin.user_roles(user_id,role) VALUES(:u,'admin')"),
            {"u": a.user_id},
        )
        admin = load_synthetic_actor(s, a.user_id)
        assert read(s, admin)
        assert not read(s, admin, b.user_id)
        assert not authorize_synthetic(
            s, admin, resource="role", resource_id=b.user_id, operation="modify"
        )


@pytest.mark.parametrize(
    "status", ["pending", "suspended", "deletion_pending", "deleted", "missing"]
)
def test_authorization_inactive_accounts(owner, status) -> None:
    actor = account(owner)
    with Session(owner) as s, s.begin():
        if status == "missing":
            actor = replace(actor, user_id=uuid4())
        elif status == "pending":
            user = provision_synthetic_account(
                s,
                issuer="synthetic:" + uuid4().hex,
                subject=uuid4().hex,
                display_name="Pending test",
            )
            actor = load_synthetic_actor(s, user)
        else:
            target = "deletion_pending" if status == "deleted" else status
            transition_account(s, actor.user_id, target, expected_epoch=1)
            if status == "deleted":
                s.execute(
                    text(
                        "UPDATE lockin.app_users SET status='deleted',auth_epoch=auth_epoch+1 WHERE id=:u"
                    ),
                    {"u": actor.user_id},
                )
            actor = load_synthetic_actor(s, actor.user_id)
        with pytest.raises(AuthorizationError, match="authority_unavailable"):
            read(s, actor)


def test_authorization_epoch_and_consent(owner) -> None:
    actor, other = account(owner), account(owner)
    purposes = frozenset({PURPOSE})
    with Session(owner) as s, s.begin():
        assert not read(s, actor, required_purposes=purposes, catalogue=CATALOGUE)
        consent(s, actor)
        assert read(s, actor, required_purposes=purposes, catalogue=CATALOGUE)
        assert not read(
            s, actor, other.user_id, required_purposes=purposes, catalogue=CATALOGUE
        )
        assert not read(s, actor, required_purposes=purposes)  # production disabled
        successor = CATALOGUE.successor(
            (
                replace(POLICY, active=False),
                SyntheticPolicy(PURPOSE, "synthetic.v2", "New synthetic policy", True),
            )
        )
        assert not read(s, actor, required_purposes=purposes, catalogue=successor)
        consent(s, actor, False, 1)
        assert not read(s, actor, required_purposes=purposes, catalogue=CATALOGUE)
        assert not read(s, actor, required_purposes=frozenset({"unknown"}))
        with pytest.raises(AuthorizationError):
            read(s, replace(actor, auth_epoch=0))


def test_authorization_connection_reuse_and_cleanup(owner) -> None:
    a, b = account(owner), account(owner)
    pids = []
    for actor in (a, b, None):
        with Session(owner) as s, s.begin():
            pids.append(s.scalar(text("SELECT pg_backend_pid()")))
            with synthetic_transaction_context(s, actor):
                assert s.scalar(
                    text("SELECT current_setting('lockin.actor_id',true)")
                ) == (str(actor.user_id) if actor else "")
                with s.begin_nested() as savepoint:
                    s.execute(text("SELECT 1"))
                    savepoint.rollback()
                with s.begin_nested():
                    s.execute(text("SELECT 1"))  # RELEASE preserves the binding too.
                assert s.scalar(
                    text("SELECT current_setting('lockin.actor_epoch',true)")
                ) == (str(actor.auth_epoch) if actor else "")
            assert (
                s.scalar(text("SELECT current_setting('lockin.actor_id',true)")) == ""
            )
            with (
                pytest.raises(AuthorizationError, match="context_binding_invalid"),
                synthetic_transaction_context(s, b),
            ):
                pass
    assert len(set(pids)) == 1
    with (
        pytest.raises(RuntimeError),
        Session(owner) as s,
        s.begin(),
        synthetic_transaction_context(s, a),
    ):
        raise RuntimeError("synthetic rollback")
    with Session(owner) as s, s.begin():
        assert s.scalar(text("SELECT pg_backend_pid()")) == pids[0]
        assert s.scalar(text("SELECT current_setting('lockin.actor_id',true)")) == ""
        with (
            s.begin_nested(),
            pytest.raises(AuthorizationError, match="context_binding_invalid"),
            synthetic_transaction_context(s, a),
        ):
            pass
        # Session-global contamination is removed by reset and checkout.
        s.execute(
            text("SELECT set_config('lockin.actor_id',:id,false)"),
            {"id": str(a.user_id)},
        )
    with Session(owner) as s, s.begin():
        assert s.scalar(text("SELECT current_setting('lockin.actor_id',true)")) == ""
        assert s.scalar(text("SELECT current_setting('lockin.actor_epoch',true)")) == ""


@pytest.mark.parametrize("phase", ["installation", "cleanup"])
def test_authorization_context_failures(owner, phase) -> None:
    actor = account(owner)
    with Session(owner) as s, s.begin():
        old_pid = s.scalar(text("SELECT pg_backend_pid()"))
    calls = 0

    def fail(connection, cursor, statement, parameters, context, executemany):
        nonlocal calls
        if (
            "set_config" in statement
            and isinstance(parameters, dict)
            and str(parameters.get("name", "")).startswith("lockin.actor_")
        ):
            calls += 1
            if calls == (1 if phase == "installation" else 3):
                raise RuntimeError("synthetic context failure")

    event.listen(owner, "before_cursor_execute", fail)
    try:
        with (
            pytest.raises(AuthorizationError, match="context_.*failed"),
            Session(owner) as s,
            s.begin(),
            synthetic_transaction_context(s, actor),
        ):
            pass
    finally:
        event.remove(owner, "before_cursor_execute", fail)
    with Session(owner) as s, s.begin():
        assert s.scalar(text("SELECT pg_backend_pid()")) != old_pid
        assert s.scalar(text("SELECT current_setting('lockin.actor_id',true)")) == ""


@pytest.mark.parametrize("phase", ["checkout", "reset"])
def test_authorization_pool_reset_failure(owner, monkeypatch, phase) -> None:
    actor = account(owner)
    with owner.connect() as c:
        old_pid = c.scalar(text("SELECT pg_backend_pid()"))
    original = context_module.scrub_connection
    calls = 0

    def fail_once(connection):
        nonlocal calls
        calls += 1
        if calls == (1 if phase == "checkout" else 2):
            raise AuthorizationError("synthetic_reset_failure")
        original(connection)

    monkeypatch.setattr(context_module, "scrub_connection", fail_once)
    with Session(owner) as s, s.begin(), synthetic_transaction_context(s, actor):
        assert s.scalar(text("SELECT 1")) == 1
    monkeypatch.setattr(context_module, "scrub_connection", original)
    with owner.connect() as c:
        assert c.scalar(text("SELECT pg_backend_pid()")) != old_pid
        assert c.scalar(text("SELECT current_setting('lockin.actor_id',true)")) == ""


@pytest.mark.parametrize("ending", ["commit", "rollback", "failed_sql"])
def test_authorization_ended_transaction_rejected(owner, ending) -> None:
    actor = account(owner)
    with (
        pytest.raises(
            DBAPIError if ending == "failed_sql" else AuthorizationError
        ) as captured,
        Session(owner) as s,
        s.begin(),
        synthetic_transaction_context(s, actor),
    ):
        if ending == "commit":
            s.commit()
        elif ending == "rollback":
            s.rollback()
        else:
            s.execute(text("SELECT 1/0"))
    if ending == "failed_sql":
        assert isinstance(captured.value, DBAPIError)
        assert isinstance(captured.value.orig, psycopg.Error)
        assert (
            captured.value.orig.sqlstate == "22012"
        )  # primary failure survives cleanup
        assert isinstance(captured.value.__cause__, SQLAlchemyError)
    else:
        assert str(captured.value) == "context_cleanup_failed"
    with owner.connect() as c:
        assert c.scalar(text("SELECT current_setting('lockin.actor_id',true)")) == ""


def test_authorization_lifecycle_lock_boundary(
    owner, infrastructure: Infrastructure
) -> None:
    actor = account(owner)
    # An independent physical connection cannot change lifecycle while a decision
    # holds the parent lock. NOWAIT makes contention deterministic, without sleeps.
    with Session(owner) as s, s.begin():
        assert read(s, actor)
        with infrastructure.migration_connection() as independent:
            with pytest.raises(psycopg.errors.LockNotAvailable) as error:
                independent.execute(
                    "SELECT id FROM lockin.app_users WHERE id=%s FOR NO KEY UPDATE NOWAIT",
                    (actor.user_id,),
                )
            assert getattr(error.value, "sqlstate", None) == "55P03"
            independent.rollback()
    with Session(owner) as s, s.begin():
        transition_account(s, actor.user_id, "suspended", expected_epoch=1)
    with Session(owner) as s, s.begin(), pytest.raises(AuthorizationError):
        read(s, actor)


@pytest.fixture
def rls(owner, infrastructure: Infrastructure):
    """Exact checkpoint columns/predicates; committed only in isolated fixture DB."""
    a, b = account(owner), account(owner)
    with Session(owner) as s, s.begin():
        consent(s, a)
        consent(s, b)
    statements = [
        "GRANT SELECT(id,status,auth_epoch) ON lockin.app_users TO lockin_app",
        "GRANT SELECT(user_id,display_name,timezone,locale,education_year,adult_confirmed), UPDATE(display_name,timezone,locale,education_year) ON lockin.profiles TO lockin_app",
        "GRANT SELECT(user_id,role) ON lockin.user_roles TO lockin_app",
        "GRANT SELECT(id,user_id,purpose,policy_version,granted,revision,recorded_at,request_id,expected_revision), INSERT(user_id,purpose,policy_version,granted,request_id,expected_revision) ON lockin.consents TO lockin_app",
        "CREATE POLICY synthetic_self ON lockin.app_users FOR SELECT TO lockin_app USING (id::text=current_setting('lockin.actor_id',true) AND status='active' AND auth_epoch::text=current_setting('lockin.actor_epoch',true))",
    ]
    for table in ("profiles", "user_roles", "consents"):
        e = f"{table}.user_id::text=current_setting('lockin.actor_id',true) AND EXISTS(SELECT 1 FROM lockin.app_users u WHERE u.id={table}.user_id AND u.status='active' AND u.auth_epoch::text=current_setting('lockin.actor_epoch',true))"
        if table == "consents":
            e += " AND EXISTS(SELECT 1 FROM lockin.user_roles r WHERE r.user_id=consents.user_id AND r.role='student')"
        statements.append(
            f"CREATE POLICY synthetic_self ON lockin.{table} FOR SELECT TO lockin_app USING ({e})"
        )
        if table == "profiles":
            statements.append(
                f"CREATE POLICY synthetic_write ON lockin.{table} FOR UPDATE TO lockin_app USING ({e}) WITH CHECK ({e})"
            )
        if table == "consents":
            statements.append(
                f"CREATE POLICY synthetic_write ON lockin.{table} FOR INSERT TO lockin_app WITH CHECK ({e})"
            )
    with owner.begin() as c:
        for statement in statements:
            c.execute(text(statement))
    runtime = create_engine(
        infrastructure.settings.application_database_url.get_secret_value(),
        pool_size=1,
        max_overflow=0,
        hide_parameters=True,
    )
    install_synthetic_pool_hygiene(runtime)
    try:
        yield a, b, runtime
    finally:
        runtime.dispose()
        with owner.begin() as c:
            for table in PRIVATE:
                c.execute(
                    text(f"DROP POLICY IF EXISTS synthetic_self ON lockin.{table}")
                )
                c.execute(
                    text(f"DROP POLICY IF EXISTS synthetic_write ON lockin.{table}")
                )
                c.execute(
                    text(f"ALTER TABLE lockin.{table} NO FORCE ROW LEVEL SECURITY")
                )
        with admin_connection(
            infrastructure.admin_values,
            infrastructure.migration.migration_database_url.get_secret_value().split(
                "/"
            )[-1],
        ) as c:
            # Reapply the existing fence, with preserved generated fixture credentials.

            migration = make_url(
                infrastructure.migration.migration_database_url.get_secret_value()
            )
            runtime_url = make_url(
                infrastructure.settings.application_database_url.get_secret_value()
            )
            assert migration.password and runtime_url.password
            provision_database(c, migration.password, runtime_url.password)


def test_authorization_rls_predicates_and_forgery(owner, rls) -> None:
    a, b, runtime = rls
    # A fresh backend without hygiene hooks exercises genuinely unset (NULL)
    # custom settings, separately from explicitly cleared anonymous settings.
    unset = create_engine(runtime.url, hide_parameters=True)
    try:
        with unset.begin() as c:
            assert (
                c.scalar(text("SELECT current_setting('lockin.actor_id',true)")) is None
            )
            assert c.scalars(text("SELECT user_id FROM lockin.profiles")).all() == []
    finally:
        unset.dispose()
    for actor_id, epoch, expected in (
        (str(a.user_id), "1", [a.user_id]),
        (str(b.user_id), "1", [b.user_id]),
        ("", "", []),
        ("malformed", "not-an-int", []),
        (str(a.user_id), "0", []),
    ):
        with Session(runtime) as s, s.begin():
            for name, value in (
                ("lockin.actor_id", actor_id),
                ("lockin.actor_epoch", epoch),
            ):
                s.execute(
                    text("SELECT set_config(:n,:v,true)"), {"n": name, "v": value}
                )
            assert (
                s.scalars(text("SELECT user_id FROM lockin.profiles")).all() == expected
            )
            assert (
                s.scalars(text("SELECT user_id FROM lockin.consents")).all() == expected
            )
            assert (
                s.scalars(text("SELECT user_id FROM lockin.user_roles")).all()
                == expected
            )
    # This deliberately forges b: arbitrary SQL defeats GUC provenance, as documented.
    with Session(runtime) as s, s.begin():
        write_local(s, b)
        assert s.scalar(text("SELECT user_id FROM lockin.profiles")) == b.user_id
        with s.begin_nested() as sp:
            write_local(s, a)
            assert s.scalar(text("SELECT user_id FROM lockin.profiles")) == a.user_id
            sp.rollback()
        assert s.scalar(text("SELECT user_id FROM lockin.profiles")) == b.user_id
    with Session(runtime) as s, s.begin():
        assert s.scalars(text("SELECT user_id FROM lockin.profiles")).all() == []
    with Session(owner) as s, s.begin():
        transition_account(s, a.user_id, "suspended", expected_epoch=1)
    with Session(runtime) as s, s.begin():
        write_local(s, replace(a, auth_epoch=2, status=AccountStatus.SUSPENDED))
        assert s.scalars(text("SELECT user_id FROM lockin.profiles")).all() == []


def test_authorization_rls_columns_owner_and_force(owner, rls) -> None:
    a, b, runtime = rls
    with owner.begin() as c:
        assert c.scalar(text("SELECT count(*) FROM lockin.profiles")) >= 2
        c.execute(text("ALTER TABLE lockin.profiles FORCE ROW LEVEL SECURITY"))
        assert c.scalar(text("SELECT count(*) FROM lockin.profiles")) == 0
    with Session(runtime) as s, s.begin():
        write_local(s, a)
        assert s.scalar(text("SELECT user_id FROM lockin.profiles")) == a.user_id
        assert (
            s.execute(
                text(
                    "UPDATE lockin.profiles SET display_name='Synthetic changed' WHERE user_id=:u RETURNING user_id"
                ),
                {"u": b.user_id},
            )
            .scalars()
            .all()
            == []
        )
        assert s.execute(
            text(
                "UPDATE lockin.profiles SET display_name='Synthetic changed' WHERE user_id=:u RETURNING user_id"
            ),
            {"u": a.user_id},
        ).scalars().all() == [a.user_id]
        for statement in (
            "SELECT preferences FROM lockin.profiles",
            "UPDATE lockin.profiles SET adult_confirmed=true",
            "UPDATE lockin.app_users SET status='suspended'",
            "SELECT * FROM lockin.auth_identities",
            "INSERT INTO lockin.user_roles(user_id,role) VALUES(:u,'admin')",
            "INSERT INTO lockin.consents(user_id,purpose,policy_version,granted,request_id,expected_revision) VALUES(:u,'ai_personalization','synthetic.v1',false,:r,0)",
        ):
            with pytest.raises(DBAPIError) as error, s.begin_nested():
                s.execute(text(statement), {"u": a.user_id, "r": uuid4()})
            assert isinstance(error.value.orig, psycopg.Error)
            assert error.value.orig.sqlstate == "42501"
    with owner.begin() as c:
        c.execute(text("ALTER TABLE lockin.profiles NO FORCE ROW LEVEL SECURITY"))


def test_authorization_permission_fence_and_reprovision(
    owner, infrastructure: Infrastructure
) -> None:

    migration = make_url(
        infrastructure.migration.migration_database_url.get_secret_value()
    )
    runtime = make_url(
        infrastructure.settings.application_database_url.get_secret_value()
    )
    assert migration.password and runtime.password
    with admin_connection(infrastructure.admin_values, migration.database) as c:
        provision_database(c, migration.password, runtime.password)
        provision_database(c, migration.password, runtime.password)
    with owner.begin() as c:
        assert (
            c.scalar(text("SELECT version_num FROM lockin.alembic_version")) == "0013"
        )
        assert (
            c.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname='lockin'"))
            == 34
        )
        assert (
            c.scalar(text("SELECT count(*) FROM pg_policies WHERE schemaname='lockin'"))
            == 0
        )
        assert set(
            c.scalars(
                text(
                    "SELECT tablename FROM pg_tables WHERE schemaname='lockin' "
                    "AND has_table_privilege('lockin_app',quote_ident(schemaname)||'.'||quote_ident(tablename),'SELECT')"
                )
            )
        ) == {"skills", "graph_versions", "skill_edges"}
        for table in PRIVATE:
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                assert not c.scalar(
                    text("SELECT has_table_privilege('lockin_app',:t,:p)"),
                    {"t": "lockin." + table, "p": privilege},
                )
                if privilege != "DELETE":
                    assert not c.scalar(
                        text("SELECT has_any_column_privilege('lockin_app',:t,:p)"),
                        {"t": "lockin." + table, "p": privilege},
                    )


def test_transaction_shared_connection_rejected(owner) -> None:
    """NFR-01: another Session must not replace an active physical actor."""
    a, b = account(owner), account(owner)
    with Session(owner) as first, first.begin():
        connection = first.connection()
        with synthetic_transaction_context(first, a):
            with Session(bind=connection) as second, second.begin():
                assert second.connection() is connection
                try:
                    with synthetic_transaction_context(second, b):
                        overwritten = second.scalar(
                            text("SELECT current_setting('lockin.actor_id',true)")
                        ) == str(b.user_id)
                    cleared = (
                        first.scalar(
                            text("SELECT current_setting('lockin.actor_id',true)")
                        )
                        == ""
                    )
                except AuthorizationError as error:
                    assert str(error) == "context_session_unsupported"
                else:
                    print(
                        {
                            "real_postgresql": True,
                            "actor_overwritten": overwritten,
                            "outer_actor_cleared": cleared,
                        }
                    )
                    pytest.fail("shared Connection accepted a competing actor")
            assert first.scalar(
                text("SELECT current_setting('lockin.actor_id',true)")
            ) == str(a.user_id)


@pytest.mark.parametrize("ending", ["commit", "rollback", "replacement", "savepoint"])
def test_transaction_physical_boundary(owner, ending) -> None:
    """NFR-01: physical boundaries cannot escape Session-local checks."""
    actor = account(owner)
    with Session(owner) as s:
        s.begin()
        connection = s.connection()
        physical = connection.get_transaction()
        external = None
        try:
            with synthetic_transaction_context(s, actor):
                if ending == "commit":
                    connection.commit()
                elif ending == "rollback":
                    connection.rollback()
                elif ending == "replacement":
                    connection.commit()
                    connection.begin()
                else:
                    external = connection.begin_nested()
        except AuthorizationError:
            assert connection.closed or connection.invalidated
        else:
            stale = False
            if external is not None:
                external.rollback()
                stale = s.scalar(
                    text("SELECT current_setting('lockin.actor_id',true)")
                ) == str(actor.user_id)
            print(
                {
                    "real_postgresql": True,
                    "ending": ending,
                    "physical_replaced": connection.get_transaction() is not physical,
                    "actor_restored_after_scope": stale,
                }
            )
            pytest.fail("physical transaction interference was accepted")


def test_transaction_unexpected_cleanup(owner) -> None:
    """NFR-01/03: catching an unexpected cleanup error cannot retain authority."""
    actor = account(owner)
    with Session(owner) as s, s.begin():
        connection = s.connection()

        def fail(conn, cursor, statement, parameters, context, executemany):
            if "set_config" in statement and parameters.get("value") == "":
                raise ValueError("synthetic unexpected cleanup failure")

        event.listen(owner, "before_cursor_execute", fail)
        try:
            with (
                pytest.raises(ValueError) as captured,
                synthetic_transaction_context(s, actor),
            ):
                pass
        finally:
            event.remove(owner, "before_cursor_execute", fail)
        continued = False
        stale = False
        try:
            stale = s.scalar(
                text("SELECT current_setting('lockin.actor_id',true)")
            ) == str(actor.user_id)
            continued = s.scalar(text("SELECT 1")) == 1
        except (AuthorizationError, SQLAlchemyError):
            pass
        print(
            {
                "real_postgresql": True,
                "continued_sql": continued,
                "stale_actor": stale,
                "connection_invalidated": connection.invalidated,
            }
        )
        assert isinstance(captured.value, AuthorizationError)
        assert isinstance(captured.value.__cause__, ValueError)
        assert not continued and not stale
        assert connection.closed or connection.invalidated


def assert_compromised(s, connection, driver) -> None:
    assert driver.closed
    assert connection.closed or connection.invalidated
    with pytest.raises(SQLAlchemyError):
        s.execute(text("SELECT 1"))
    with pytest.raises(SQLAlchemyError):
        connection.execute(text("SELECT 1"))


def assert_replaced(owner, pid) -> None:
    with Session(owner) as s, s.begin(), synthetic_transaction_context(s, None):
        assert s.scalar(text("SELECT pg_backend_pid()")) != pid
        assert s.scalar(text("SELECT current_setting('lockin.actor_id',true)")) == ""
        assert s.scalar(text("SELECT current_setting('lockin.actor_epoch',true)")) == ""


def test_transaction_external_session_before_install(owner) -> None:
    actor = account(owner)
    calls = []

    def observe(c, cursor, statement, parameters, context, executemany):
        if "set_config" in statement and str(parameters.get("name", "")).startswith(
            "lockin.actor_"
        ):
            calls.append(statement)

    with owner.connect() as c, c.begin():
        event.listen(c, "before_cursor_execute", observe)
        with (
            Session(bind=c) as s,
            s.begin(),
            pytest.raises(AuthorizationError, match="context_session_unsupported"),
            synthetic_transaction_context(s, actor),
        ):
            pytest.fail("unsupported context entered")
        assert not calls
        assert c.scalar(text("SELECT current_setting('lockin.actor_id',true)")) == ""
        assert c.get_transaction().is_active


@pytest.mark.parametrize("ending", ["rollback", "release"])
def test_transaction_external_savepoint_interference(owner, ending) -> None:
    actor = account(owner)
    with Session(owner) as s, s.begin():
        c = s.connection()
        driver = c.connection.driver_connection
        pid = s.scalar(text("SELECT pg_backend_pid()"))
        with pytest.raises(AuthorizationError), synthetic_transaction_context(s, actor):
            s.begin_nested()
            s.execute(text("SELECT 1"))  # materialize a Session-owned savepoint
            physical_nested = c.get_nested_transaction()
            assert physical_nested is not None
            if ending == "rollback":
                physical_nested.rollback()
            else:
                physical_nested.commit()
            s.execute(text("SELECT 1"))  # mismatch must deny before SQL execution
        assert_compromised(s, c, driver)
    assert_replaced(owner, pid)


@pytest.mark.parametrize(
    "point,error_type",
    [
        (1, ValueError),
        (2, ValueError),
        (3, ValueError),
        (3, TypeError),
        (1, OSError),
        (3, KeyboardInterrupt),
        (1, CancelledError),
    ],
)
def test_transaction_all_exception_paths(owner, point, error_type) -> None:
    actor = account(owner)
    fault = error_type("synthetic context fault")
    count = 0

    def fail(c, cursor, statement, parameters, context, executemany):
        nonlocal count
        if "set_config" in statement and str(parameters.get("name", "")).startswith(
            "lockin.actor_"
        ):
            count += 1
            if count == point:
                raise fault

    with Session(owner) as s, s.begin():
        c = s.connection()
        driver = c.connection.driver_connection
        pid = s.scalar(text("SELECT pg_backend_pid()"))
        event.listen(owner, "before_cursor_execute", fail)
        try:
            expected = (
                AuthorizationError if isinstance(fault, Exception) else error_type
            )
            with (
                pytest.raises(expected) as captured,
                synthetic_transaction_context(s, actor),
            ):
                pass
        finally:
            event.remove(owner, "before_cursor_execute", fail)
        if isinstance(fault, Exception):
            assert captured.value.__cause__ is fault
        else:
            assert captured.value is fault  # cancellation/interruption type preserved
        assert_compromised(s, c, driver)
    assert_replaced(owner, pid)


@pytest.mark.parametrize("stage", ["installation", "cleanup"])
def test_transaction_verification_mismatch(owner, stage) -> None:
    actor = account(owner)
    armed = stage == "installation"

    def falsify(c, cursor, statement, parameters, context, executemany):
        if (
            armed
            and "current_setting" in statement
            and str(parameters.get("name", "")).startswith("lockin.actor_")
        ):
            return "SELECT %(name)s", {"name": "synthetic-mismatch"}
        return statement, parameters

    with Session(owner) as s, s.begin():
        c = s.connection()
        driver = c.connection.driver_connection
        pid = s.scalar(text("SELECT pg_backend_pid()"))
        event.listen(owner, "before_cursor_execute", falsify, retval=True)
        try:
            with (
                pytest.raises(AuthorizationError) as captured,
                synthetic_transaction_context(s, actor),
            ):
                armed = True
        finally:
            event.remove(owner, "before_cursor_execute", falsify)
        assert str(captured.value) == f"context_{stage}_failed"
        assert isinstance(captured.value.__cause__, AuthorizationError)
        assert_compromised(s, c, driver)
    assert_replaced(owner, pid)


@pytest.mark.parametrize("primary_type", [ValueError, KeyboardInterrupt])
def test_transaction_primary_error_survives_cleanup(owner, primary_type) -> None:
    actor = account(owner)
    primary = primary_type("synthetic protected operation failure")

    def fail(c, cursor, statement, parameters, context, executemany):
        if "set_config" in statement and parameters.get("value") == "":
            raise TypeError("synthetic secondary cleanup failure")

    with Session(owner) as s, s.begin():
        c = s.connection()
        driver = c.connection.driver_connection
        event.listen(owner, "before_cursor_execute", fail)
        try:
            with (
                pytest.raises(primary_type) as captured,
                synthetic_transaction_context(s, actor),
            ):
                raise primary
        finally:
            event.remove(owner, "before_cursor_execute", fail)
        assert captured.value is primary
        assert isinstance(captured.value.__cause__, TypeError)
        assert "Authorization cleanup failed" in captured.value.__cause__.__notes__[0]
        assert_compromised(s, c, driver)


@pytest.mark.parametrize("method", ["connection", "session"])
def test_transaction_discard_failure_fallback(owner, monkeypatch, method) -> None:
    actor = account(owner)

    def fail(c, cursor, statement, parameters, context, executemany):
        if "set_config" in statement and parameters.get("value") == "":
            raise ValueError("synthetic cleanup failure")

    def broken_invalidate():
        raise OSError("synthetic invalidation failure")

    with Session(owner) as s:
        logical = s.begin()
        c = s.connection()
        driver = c.connection.driver_connection
        pid = s.scalar(text("SELECT pg_backend_pid()"))
        target = c if method == "connection" else s
        with monkeypatch.context() as patch:
            patch.setattr(target, "invalidate", broken_invalidate)
            event.listen(owner, "before_cursor_execute", fail)
            try:
                with (
                    pytest.raises(AuthorizationError) as captured,
                    synthetic_transaction_context(s, actor),
                ):
                    pass
            finally:
                event.remove(owner, "before_cursor_execute", fail)
            assert driver is not None and driver.closed
            assert isinstance(captured.value.__cause__, BaseExceptionGroup)
            with pytest.raises((SQLAlchemyError, OSError)):
                s.execute(text("SELECT 1"))
        # Fault injection is gone. Retire the already-closed driver through the
        # supported Connection API before finishing interrupted logical bookkeeping.
        if not c.closed:
            c.invalidate()
        if logical.is_active:
            logical.close()
        s.invalidate()
    assert_replaced(owner, pid)


@pytest.mark.parametrize(
    "phase,error_type",
    [
        ("checkout", ValueError),
        ("checkout", OSError),
        ("reset", ValueError),
        ("reset", OSError),
    ],
)
def test_transaction_pool_unexpected_failure(
    owner, monkeypatch, phase, error_type
) -> None:
    with owner.connect() as c:
        old_pid = c.scalar(text("SELECT pg_backend_pid()"))
    original = context_module.scrub_connection
    calls = 0

    def fail_once(connection):
        nonlocal calls
        calls += 1
        if calls == (1 if phase == "checkout" else 2):
            raise error_type("synthetic sanitation failure")
        original(connection)

    with monkeypatch.context() as patch:
        patch.setattr(context_module, "scrub_connection", fail_once)
        with owner.connect() as c:
            assert c.scalar(text("SELECT 1")) == 1
    assert_replaced(owner, old_pid)


def test_transaction_supported_service_savepoints(owner) -> None:
    actor = account(owner)
    with (
        create_session_factory(owner)() as s,
        s.begin(),
        synthetic_transaction_context(s, actor),
    ):
        with s.begin_nested():
            assert consent(s, actor).revision == 1  # nested service command
        with pytest.raises(DBAPIError), s.begin_nested():
            s.execute(text("SELECT 1/0"))
        assert read(
            s, actor, required_purposes=frozenset({PURPOSE}), catalogue=CATALOGUE
        )
        assert s.scalar(text("SELECT current_setting('lockin.actor_id',true)")) == str(
            actor.user_id
        )


def test_transaction_anonymous_after_failure(rls) -> None:
    actor, _other, runtime = rls
    armed = False

    def fail(c, cursor, statement, parameters, context, executemany):
        if armed and "set_config" in statement and parameters.get("value") == "":
            raise ValueError("synthetic anonymous cleanup failure")

    with Session(runtime) as s, s.begin():
        c = s.connection()
        driver = c.connection.driver_connection
        pid = s.scalar(text("SELECT pg_backend_pid()"))
        event.listen(runtime, "before_cursor_execute", fail)
        try:
            with (
                pytest.raises(AuthorizationError),
                synthetic_transaction_context(s, None),
            ):
                write_local(
                    s, actor
                )  # deliberately forge test GUCs, not authentication
                assert (
                    s.scalar(text("SELECT user_id FROM lockin.profiles"))
                    == actor.user_id
                )
                armed = True
        finally:
            event.remove(runtime, "before_cursor_execute", fail)
        assert_compromised(s, c, driver)
    with Session(runtime) as s, s.begin(), synthetic_transaction_context(s, None):
        assert s.scalar(text("SELECT pg_backend_pid()")) != pid
        assert s.scalars(text("SELECT user_id FROM lockin.profiles")).all() == []


@pytest.mark.parametrize("caller", ["session", "connection"])
def test_transaction_premature_commit_rolls_back_write(owner, caller) -> None:
    actor = account(owner)
    with Session(owner) as s, s.begin():
        c = s.connection()
        driver = c.connection.driver_connection
        with pytest.raises(AuthorizationError), synthetic_transaction_context(s, actor):
            s.execute(
                text(
                    "UPDATE lockin.profiles SET display_name='Synthetic uncommitted' WHERE user_id=:u"
                ),
                {"u": actor.user_id},
            )
            if caller == "session":
                s.commit()
            else:
                c.commit()
        assert_compromised(s, c, driver)
    with owner.connect() as c:
        assert (
            c.scalar(
                text("SELECT display_name FROM lockin.profiles WHERE user_id=:u"),
                {"u": actor.user_id},
            )
            == "Synthetic authorization student"
        )
