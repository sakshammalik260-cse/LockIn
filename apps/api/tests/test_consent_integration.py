"""FR-01/NFR-01/03/06: real PostgreSQL consent, no live authentication."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier, Event
from time import monotonic, perf_counter
from uuid import uuid4

import psycopg
import pytest
from alembic import command as alembic_command
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from lockin_api.consent.policy import (
    MAX_REVISION,
    ConsentError,
    PolicyCatalogue,
    SyntheticPolicy,
)
from lockin_api.consent.service import (
    evaluate_effective,
    latest_event,
    record,
)
from lockin_api.db.provision import admin_connection, provision_database
from lockin_api.identity.service import provision_synthetic_account, transition_account

from .test_integration import Infrastructure

pytestmark = pytest.mark.integration
P = "ai_personalization"
FIRST = SyntheticPolicy(P, "synthetic.v1", "Synthetic notice one", True)
SECOND = SyntheticPolicy(P, "synthetic.v2", "Synthetic notice two", True)
CAT = PolicyCatalogue((FIRST,))
NEXT = CAT.successor((replace(FIRST, active=False), SECOND))


@pytest.fixture
def engine(infrastructure: Infrastructure):
    result = create_engine(
        infrastructure.migration.migration_database_url.get_secret_value(),
        hide_parameters=True,
    )
    try:
        yield result
    finally:
        result.dispose()


def account(engine):
    with Session(engine) as s, s.begin():
        user = provision_synthetic_account(
            s,
            issuer="synthetic:" + uuid4().hex,
            subject=uuid4().hex,
            display_name="Synthetic consent student",
        )
        transition_account(s, user, "active", expected_epoch=0)
        return user


def write(
    s,
    user,
    *,
    granted=True,
    key=None,
    expected=0,
    version="synthetic.v1",
    catalogue=CAT,
):
    return record(
        s,
        user,
        purpose=P,
        policy_version=version,
        granted=granted,
        request_id=key or uuid4(),
        expected_revision=expected,
        catalogue=catalogue,
    )


def test_consent_schema_constraints(engine) -> None:
    user = account(engine)
    base = "INSERT INTO lockin.consents(user_id,purpose,policy_version,granted,request_id,expected_revision) VALUES(:u,:p,:v,:g,:r,:e)"
    for change in (
        {"p": "unknown"},
        {"v": ""},
        {"v": "a" * 65},
        {"v": "ÃƒÂ©"},
        {"v": "v1\n"},
        {"e": -1},
        {"e": None},
        {"r": None},
        {"g": None},
        {"u": uuid4()},
    ):
        params = {
            "u": user,
            "p": P,
            "v": "synthetic.v1",
            "g": True,
            "r": uuid4(),
            "e": 0,
            **change,
        }
        with pytest.raises(IntegrityError), engine.begin() as c:
            c.execute(text(base), params)
    with engine.connect() as c:
        columns = c.execute(
            text(
                "SELECT column_name,data_type,is_nullable,collation_name FROM information_schema.columns WHERE table_schema='lockin' AND table_name='consents'"
            )
        ).all()
        assert len(columns) == 9
        assert {row.column_name for row in columns if row.is_nullable == "YES"} == {
            "expected_revision"
        }
        assert {row.column_name for row in columns if row.collation_name == "C"} == {
            "purpose",
            "policy_version",
        }
        assert (
            c.scalar(
                text(
                    "SELECT confdeltype FROM pg_constraint WHERE conname='fk_consents_user_id_app_users'"
                )
            )
            == "a"
        )
        assert set(
            c.scalars(
                text(
                    "SELECT indexname FROM pg_indexes WHERE schemaname='lockin' AND tablename='consents'"
                )
            )
        ) == {
            "pk_consents",
            "uq_consents_user_purpose_revision",
            "uq_consents_user_request",
        }


def test_consent_ordering_and_effective_policy(engine) -> None:
    user = account(engine)
    start = perf_counter()
    with Session(engine) as s, s.begin():
        assert latest_event(s, user, P) is None
        assert not evaluate_effective(s, user, P, catalogue=CAT).effective
        one = write(s, user)
        assert one.revision == 1 and one.recorded_at.utcoffset() is not None
        assert evaluate_effective(s, user, P, catalogue=CAT).effective
        assert not evaluate_effective(
            s, user, P
        ).effective  # default production disabled
        assert not evaluate_effective(s, user, P, catalogue=NEXT).effective
        with pytest.raises(ConsentError, match="policy_inactive"):
            write(s, user, expected=1, catalogue=NEXT)
        two = write(s, user, expected=1, version="synthetic.v2", catalogue=NEXT)
        three = write(
            s, user, granted=False, expected=0, catalogue=NEXT
        )  # retired v1 revokes entire purpose
        assert (two.revision, three.revision) == (2, 3)
        assert not evaluate_effective(s, user, P, catalogue=NEXT).effective
        assert not evaluate_effective(s, user, P, catalogue=CAT).effective
        assert latest_event(s, user, P) == three
        with pytest.raises(ConsentError, match="policy_unknown"):
            write(s, user, version="synthetic.unknown")
    print(
        f"synthetic grant/replacement/withdrawal unit seconds={perf_counter() - start:.6f}"
    )
    other = account(engine)
    with Session(engine) as s, s.begin():
        assert write(s, other, granted=False, expected=99).revision == 1
        with pytest.raises(ConsentError, match="stale_revision"):
            write(s, other)


def test_consent_idempotent_historical_receipts(engine) -> None:
    user, other, key = account(engine), account(engine), uuid4()
    with Session(engine) as s, s.begin():
        original = write(s, user, key=key)
        assert write(s, user, key=key) == original
        assert write(s, other, key=key).revision == 1  # key scope is owner
        withdrawal = write(s, user, granted=False, expected=99)
        assert write(s, user, key=key, catalogue=NEXT) == original
        assert write(s, user, key=key, catalogue=PolicyCatalogue()) == original
        assert not evaluate_effective(s, user, P, catalogue=NEXT).effective
        for changes in (
            {"granted": False},
            {"expected": 1},
            {"version": "synthetic.v2"},
        ):
            with pytest.raises(ConsentError, match="idempotency_conflict"):
                write(s, user, key=key, **changes)
        with pytest.raises(ConsentError, match="idempotency_conflict"):
            record(
                s,
                user,
                purpose="voice_processing",
                policy_version="synthetic.v1",
                granted=True,
                request_id=key,
                expected_revision=0,
            )
        assert (
            write(s, user, granted=False, key=withdrawal.request_id, expected=99)
            == withdrawal
        )
        with pytest.raises(ConsentError, match="idempotency_conflict"):
            write(s, user, granted=False, key=withdrawal.request_id, expected=None)
        assert (event := latest_event(s, user, P)) is not None and event.revision == 2


def simultaneous(engine, user, payloads):
    barrier = Barrier(2)

    def worker(payload):
        with Session(engine) as s, s.begin():
            barrier.wait(timeout=5)
            try:
                return write(s, user, **payload)
            except ConsentError as e:
                return e.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(worker, payloads))


def test_consent_concurrent_identical_requests(engine) -> None:
    user, key = account(engine), uuid4()
    results = simultaneous(engine, user, [{"key": key}, {"key": key}])
    assert results[0] == results[1] and results[0].revision == 1
    with engine.connect() as c:
        assert (
            c.scalar(
                text("SELECT count(*) FROM lockin.consents WHERE user_id=:u"),
                {"u": user},
            )
            == 1
        )


def test_consent_concurrent_conflicting_requests(engine) -> None:
    user, key = account(engine), uuid4()
    results = simultaneous(engine, user, [{"key": key}, {"key": key, "granted": False}])
    assert sum(r == "idempotency_conflict" for r in results) == 1
    with Session(engine) as s, s.begin():
        assert (event := latest_event(s, user, P)) is not None and event.revision == 1


def test_consent_concurrent_grants(engine) -> None:
    user = account(engine)
    results = simultaneous(engine, user, [{}, {}])
    assert sum(r == "stale_revision" for r in results) == 1
    with Session(engine) as s, s.begin():
        assert (event := latest_event(s, user, P)) is not None and event.revision == 1


def ordered_pair(engine, user, first, second):
    """Hold first writer's lock until PG proves the second backend is blocked."""
    ready = Event()
    pid = []

    def worker():
        with Session(engine) as s, s.begin():
            pid.append(s.scalar(text("SELECT pg_backend_pid()")))
            ready.set()
            try:
                return second(s)
            except ConsentError as e:
                return e.code

    with ThreadPoolExecutor(max_workers=1) as pool:
        with Session(engine) as s, s.begin():
            s.execute(
                text("SELECT id FROM lockin.app_users WHERE id=:u FOR NO KEY UPDATE"),
                {"u": user},
            )
            result1 = first(s)
            future = pool.submit(worker)
            assert ready.wait(5)
            deadline = monotonic() + 0.8
            with engine.connect() as observer:
                while monotonic() < deadline:
                    if observer.scalar(
                        text("SELECT cardinality(pg_blocking_pids(:pid)) > 0"),
                        {"pid": pid[0]},
                    ):
                        break
                else:
                    raise AssertionError("second backend did not wait on parent lock")
        return result1, future.result(timeout=5)


@pytest.mark.parametrize("withdraw_first", [True, False])
def test_consent_conflicting_request_orders(engine, withdraw_first) -> None:
    user, key = account(engine), uuid4()
    first, second = ordered_pair(
        engine,
        user,
        lambda s: write(s, user, key=key, granted=not withdraw_first),
        lambda s: write(s, user, key=key, granted=withdraw_first),
    )
    assert first.revision == 1
    assert second == "idempotency_conflict"
    with Session(engine) as s, s.begin():
        assert latest_event(s, user, P) == first


@pytest.mark.parametrize("withdraw_first", [True, False])
def test_consent_grant_withdrawal_races(engine, withdraw_first) -> None:
    user = account(engine)
    first, second = ordered_pair(
        engine,
        user,
        lambda s: write(s, user, granted=not withdraw_first),
        lambda s: write(s, user, granted=withdraw_first),
    )
    assert first.revision == 1
    if withdraw_first:
        assert second == "stale_revision"
    else:
        assert second.revision == 2 and not second.granted
    with Session(engine) as s, s.begin():
        assert not evaluate_effective(s, user, P, catalogue=CAT).effective


@pytest.mark.parametrize("suspend_first", [True, False])
def test_consent_lifecycle_serialization(engine, suspend_first) -> None:
    user = account(engine)
    suspend = lambda s: transition_account(s, user, "suspended", expected_epoch=1)
    append = lambda s: write(s, user)
    _, second = ordered_pair(
        engine,
        user,
        suspend if suspend_first else append,
        append if suspend_first else suspend,
    )
    assert second == ("account_unavailable" if suspend_first else 2)
    with Session(engine) as s, s.begin():
        assert not evaluate_effective(s, user, P, catalogue=CAT).effective
        with pytest.raises(ConsentError, match="account_unavailable"):
            write(s, user)


@pytest.mark.parametrize(
    "state", ["pending", "suspended", "deletion_pending", "deleted", "missing"]
)
def test_consent_account_states(engine, state) -> None:
    user = account(engine)
    with engine.begin() as c:
        if state == "pending":
            user = c.scalar(
                text("INSERT INTO lockin.app_users DEFAULT VALUES RETURNING id")
            )
        elif state == "missing":
            user = uuid4()
        else:
            target = "deletion_pending" if state == "deleted" else state
            c.execute(
                text(
                    "UPDATE lockin.app_users SET status=:state,auth_epoch=auth_epoch+1 WHERE id=:u"
                ),
                {"u": user, "state": target},
            )
            if state == "deleted":
                c.execute(
                    text(
                        "UPDATE lockin.app_users SET status='deleted',auth_epoch=auth_epoch+1 WHERE id=:u"
                    ),
                    {"u": user},
                )
    with Session(engine) as s, s.begin():
        with pytest.raises(ConsentError, match="account_unavailable"):
            write(s, user)
        assert not evaluate_effective(s, user, P, catalogue=CAT).effective
    with pytest.raises(IntegrityError), engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO lockin.consents(user_id,purpose,policy_version,granted,request_id) "
                "VALUES(:u,'ai_personalization','synthetic.v1',false,:r)"
            ),
            {"u": user, "r": uuid4()},
        )


def test_consent_rollback_savepoints_and_timeouts(engine) -> None:
    user, key = account(engine), uuid4()
    with Session(engine) as s:
        s.execute(text("SELECT 1"))  # autobegin is not explicit caller ownership
        with pytest.raises(ConsentError, match="clean_transaction_required"):
            write(s, user)
    with Session(engine) as s:
        with s.begin():
            s.execute(text("SET LOCAL lock_timeout='400ms'"))
            s.execute(text("SET LOCAL statement_timeout='900ms'"))
            original = write(s, user, key=key)
            with pytest.raises(ConsentError, match="stale_revision"):
                write(s, user)
            assert s.scalar(text("SHOW lock_timeout")) == "400ms"
            assert s.scalar(text("SHOW statement_timeout")) == "900ms"
            assert latest_event(s, user, P) == original
            with pytest.raises(RuntimeError), s.begin_nested():
                write(s, user, granted=False)
                raise RuntimeError("synthetic savepoint rollback")
            assert latest_event(s, user, P) == original
        with pytest.raises(RuntimeError), s.begin():
            write(s, user, granted=False)
            raise RuntimeError("synthetic outer rollback")
        with s.begin():
            assert latest_event(s, user, P) == original
            assert write(s, user, granted=False).revision == 2
    # Lost/failed outer transaction: the same original key/precondition can retry;
    # the rolled-back event must not consume a committed revision or receipt.
    other, retry_key = account(engine), uuid4()
    with Session(engine) as s:
        with pytest.raises(RuntimeError), s.begin():
            rolled_back = write(s, other, key=retry_key)
            raise RuntimeError("synthetic failed outer transaction")
        with s.begin():
            retried = write(s, other, key=retry_key)
            assert retried.revision == 1 and retried.id != rolled_back.id
        with s.begin():
            assert write(s, other, key=retry_key) == retried
    for level in ("REPEATABLE READ", "SERIALIZABLE"):
        with (
            engine.connect().execution_options(isolation_level=level) as c,
            Session(c) as s,
            s.begin(),
        ):
            with pytest.raises(ConsentError, match="isolation_unsupported"):
                write(s, user, granted=False)
            assert s.scalar(text("SELECT 1")) == 1
    # Dirty Session must not flush through begin_nested().
    from lockin_api.consent.models import Consent

    with Session(engine) as s, s.begin():
        s.add(Consent(user_id=user))
        with pytest.raises(ConsentError, match="clean_transaction_required"):
            write(s, user)
        s.expunge_all()


def test_consent_database_generation_and_append_only(engine) -> None:
    user = account(engine)
    sql = "INSERT INTO lockin.consents(user_id,purpose,policy_version,granted,request_id,expected_revision,revision,recorded_at) VALUES(:u,:p,'synthetic.raw',false,:r,NULL,-100,'2000-01-01') RETURNING id,revision,recorded_at"
    with engine.begin() as c:
        before = c.scalar(text("SELECT clock_timestamp()"))
        one = c.execute(text(sql), {"u": user, "p": P, "r": uuid4()}).one()
        two = c.execute(text(sql), {"u": user, "p": P, "r": uuid4()}).one()
        after = c.scalar(text("SELECT clock_timestamp()"))
        assert (one.revision, two.revision) == (1, 2)
        assert before <= one.recorded_at <= two.recorded_at <= after
    for sql in (
        "UPDATE lockin.consents SET granted=true WHERE user_id=:u",
        "DELETE FROM lockin.consents WHERE user_id=:u",
        "INSERT INTO lockin.consents(user_id,purpose,policy_version,granted,request_id,expected_revision) VALUES(:u,'ai_personalization','synthetic.raw',true,:r,0)",
    ):
        with pytest.raises(IntegrityError), engine.begin() as c:
            c.execute(text(sql), {"u": user, "r": uuid4()})
    # Invalid policy knowledge is deliberately a service check, not cryptographic SQL authority.
    with Session(engine) as s, s.begin():
        assert (event := latest_event(s, user, P)) is not None and event.revision == 2
        assert not evaluate_effective(s, user, P, catalogue=CAT).effective


def test_consent_database_failure_savepoint(engine) -> None:
    user = account(engine)
    with engine.connect() as holder, holder.begin():
        holder.execute(
            text("SELECT id FROM lockin.app_users WHERE id=:u FOR NO KEY UPDATE"),
            {"u": user},
        )
        with Session(engine) as s, s.begin():
            s.execute(text("SET LOCAL lock_timeout='50ms'"))
            s.execute(text("SET LOCAL statement_timeout='500ms'"))
            start = perf_counter()
            with pytest.raises(ConsentError, match="persistence_conflict"):
                write(s, user)
            elapsed = perf_counter() - start
            assert elapsed < 1  # caller's tighter timeout, not the service's 1s cap
            assert s.scalar(text("SELECT 1")) == 1
            assert s.scalar(text("SHOW lock_timeout")) == "50ms"
            assert s.scalar(text("SHOW statement_timeout")) == "500ms"
            assert (
                s.scalar(
                    text("SELECT count(*) FROM lockin.consents WHERE user_id=:u"),
                    {"u": user},
                )
                == 0
            )
            print(f"synthetic caller-bounded lock failure seconds={elapsed:.6f}")


def test_consent_revision_overflow(engine) -> None:
    user = account(engine)
    with Session(engine) as s, s.begin():
        write(s, user)
    # Owner-only artificial exhaustion fixture; DDL and the changed row are rolled back.
    with engine.connect() as c, c.begin():
        c.execute(text("ALTER TABLE lockin.consents DISABLE TRIGGER consent_immutable"))
        c.execute(
            text("UPDATE lockin.consents SET revision=:r WHERE user_id=:u"),
            {"r": MAX_REVISION, "u": user},
        )
        c.execute(text("ALTER TABLE lockin.consents ENABLE TRIGGER consent_immutable"))
        with (
            Session(c, join_transaction_mode="create_savepoint") as s,
            s.begin(),
            pytest.raises(ConsentError, match="revision_overflow"),
        ):
            write(s, user, granted=False)
        with pytest.raises(IntegrityError), c.begin_nested():
            c.execute(
                text(
                    "INSERT INTO lockin.consents(user_id,purpose,policy_version,granted,request_id) VALUES(:u,'ai_personalization','synthetic.v1',false,:r)"
                ),
                {"u": user, "r": uuid4()},
            )
        c.rollback()
    with Session(engine) as s, s.begin():
        assert (event := latest_event(s, user, P)) is not None and event.revision == 1


def test_consent_runtime_denial_and_rls(infrastructure: Infrastructure, engine) -> None:
    user = account(engine)
    with Session(engine) as s, s.begin():
        write(s, user)
    url = make_url(
        infrastructure.settings.application_database_url.get_secret_value()
    ).set(drivername="postgresql")
    for sql in (
        "SELECT * FROM lockin.consents",
        "INSERT INTO lockin.consents DEFAULT VALUES",
        "UPDATE lockin.consents SET granted=false",
        "DELETE FROM lockin.consents",
        "TRUNCATE lockin.consents",
    ):
        with (
            pytest.raises(psycopg.errors.InsufficientPrivilege),
            psycopg.connect(url.render_as_string(hide_password=False)) as c,
        ):
            c.execute(sql)
    database = make_url(
        infrastructure.migration.migration_database_url.get_secret_value()
    ).database
    with admin_connection(infrastructure.admin_values, database) as c:
        try:
            assert c.execute(
                "SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid='lockin.consents'::regclass"
            ).fetchone() == (True, False)
            assert c.execute(
                "SELECT count(*) FROM pg_policies WHERE schemaname='lockin' AND tablename='consents'"
            ).fetchone() == (0,)
            c.execute("GRANT SELECT,INSERT ON lockin.consents TO lockin_app")
            c.execute("SET LOCAL ROLE lockin_app")
            for setting in (None, str(user), "malformed"):
                if setting is not None:
                    c.execute(
                        "SELECT set_config('lockin.actor_id',%s,true)", (setting,)
                    )
                assert c.execute("SELECT * FROM lockin.consents").fetchall() == []
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
                c.execute(
                    "INSERT INTO lockin.consents(user_id,purpose,policy_version,granted,request_id) VALUES(%s,'ai_personalization','synthetic.v1',false,%s)",
                    (user, uuid4()),
                )
        finally:
            c.rollback()


def test_consent_provisioner_rerun(infrastructure: Infrastructure) -> None:
    i = infrastructure
    mu = make_url(i.migration.migration_database_url.get_secret_value())
    au = make_url(i.settings.application_database_url.get_secret_value())
    assert mu.password and au.password
    with i.migration_connection() as c:
        c.execute("GRANT SELECT ON lockin.consents TO lockin_app")
        c.execute(
            "GRANT SELECT(policy_version),INSERT(purpose) ON lockin.consents TO lockin_app"
        )
        c.execute(
            "GRANT EXECUTE ON FUNCTION lockin.guard_consent_append() TO lockin_app"
        )
    with admin_connection(i.admin_values, mu.database) as c:
        provision_database(c, mu.password, au.password)
        provision_database(c, mu.password, au.password)
    with i.migration_connection() as c:
        for principal in ("lockin_app", "public"):
            for table in (
                "consents",
                "app_users",
                "auth_identities",
                "profiles",
                "user_roles",
            ):
                for privilege in (
                    "SELECT",
                    "INSERT",
                    "UPDATE",
                    "DELETE",
                    "TRUNCATE",
                    "REFERENCES",
                    "TRIGGER",
                ):
                    assert c.execute(
                        "SELECT has_table_privilege(%s,%s,%s)",
                        (principal, "lockin." + table, privilege),
                    ).fetchone() == (False,)
                for privilege in ("SELECT", "INSERT", "UPDATE", "REFERENCES"):
                    assert c.execute(
                        "SELECT has_any_column_privilege(%s,%s,%s)",
                        (principal, "lockin." + table, privilege),
                    ).fetchone() == (False,)
            for function in ("guard_consent_append()", "guard_consent_immutable()"):
                assert c.execute(
                    "SELECT has_function_privilege(%s,%s,'EXECUTE')",
                    (principal, "lockin." + function),
                ).fetchone() == (False,)
        for table in ("skills", "graph_versions", "skill_edges"):
            assert c.execute(
                "SELECT has_table_privilege('lockin_app',%s,'SELECT')",
                ("lockin." + table,),
            ).fetchone() == (True,)


def test_consent_migration_cycle(infrastructure: Infrastructure, engine) -> None:
    user = account(engine)
    with Session(engine) as s, s.begin():
        write(s, user)
    config = infrastructure.alembic()
    alembic_command.check(config)
    alembic_command.downgrade(config, "0004")
    with infrastructure.migration_connection() as c:
        assert c.execute("SELECT to_regclass('lockin.consents')").fetchone() == (None,)
        assert c.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname='lockin'"
        ).fetchone() == (8,)
        assert c.execute(
            "SELECT status FROM lockin.app_users WHERE id=%s", (user,)
        ).fetchone() == ("active",)
        assert c.execute(
            "SELECT extversion FROM pg_extension WHERE extname='vector'"
        ).fetchone() == ("0.8.7",)
    alembic_command.upgrade(config, "head")
    alembic_command.upgrade(config, "head")
    alembic_command.check(config)
    with infrastructure.migration_connection() as c:
        assert c.execute(
            "SELECT version_num FROM lockin.alembic_version"
        ).fetchone() == ("0012",)
        assert c.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname='lockin'"
        ).fetchone() == (31,)
        assert c.execute(
            "SELECT has_table_privilege('lockin_app','lockin.consents','SELECT')"
        ).fetchone() == (False,)
