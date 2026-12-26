"""FR-29/NFR-01/03/06/08: isolated real PostgreSQL durable operations."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from inspect import unwrap
from threading import Barrier, Event
from uuid import uuid4

import pytest
from alembic import command as alembic_command
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from lockin_api.catalog import graph
from lockin_api.db.base import Base
from lockin_api.db.provision import admin_connection, provision_database
from lockin_api.operations import service as ops
from lockin_api.operations.contracts import (
    AuditMetadata,
    Lease,
    OperationsError,
    SyntheticEvent,
    SyntheticJob,
    SyntheticRequest,
)
from lockin_api.operations.synthetic import (
    SyntheticDeliveryAdapter,
    handle_synthetic_job,
)

from .test_integration import infrastructure as infrastructure_fixture

pytestmark = pytest.mark.integration
TABLES = ("jobs", "outbox", "idempotency_keys", "audit_events", "usage_events")
FUNCTIONS = (
    "guard_durable_work()",
    "guard_idempotency()",
    "require_completed_idempotency()",
    "guard_operations_ledger()",
)


@pytest.fixture
def ops_db():
    # Each case owns a fresh database inside the runner's disposable tmpfs server.
    fixture = unwrap(infrastructure_fixture)()
    infrastructure = next(fixture)
    engine = create_engine(
        infrastructure.migration.migration_database_url.get_secret_value(),
        hide_parameters=True,
    )
    try:
        yield engine, infrastructure
    finally:
        engine.dispose()
        fixture.close()


def _job(s: Session, **kwargs):
    return ops.enqueue_job(
        s,
        "synthetic.noop",
        SyntheticJob(schema_version=1, operation_id=uuid4()),
        **kwargs,
    )


def _event(s: Session, **kwargs):
    return ops.append_outbox_event(
        s,
        "synthetic.recorded",
        SyntheticEvent(schema_version=1, operation_id=uuid4(), outcome="succeeded"),
        **kwargs,
    )


def _lease(work) -> Lease:
    assert work.lease_owner is not None
    return Lease(work.id, work.lease_owner, work.attempts)


def _wait_until(s: Session, timestamp) -> None:
    # Wait for the actual database deadline, not an arbitrary race-test sleep.
    now = s.scalar(text("SELECT clock_timestamp()"))
    assert timestamp - now < timedelta(seconds=12)
    s.execute(text("SELECT pg_sleep_until(:at)"), {"at": timestamp})


def test_operations_schema_constraints(ops_db) -> None:
    engine, _ = ops_db
    with Session(engine) as s, s.begin():
        inspector = inspect(s.connection())
        assert len(Base.metadata.tables) == 45
        assert set(TABLES) <= set(inspector.get_table_names(schema="lockin"))
        for table in TABLES:
            assert (
                inspector.get_pk_constraint(table, schema="lockin")["name"]
                == "pk_" + table
            )
            for fk in inspector.get_foreign_keys(table, schema="lockin"):
                assert fk["options"].get("ondelete", "NO ACTION") == "NO ACTION"
        actions = s.scalars(
            text(
                "SELECT confdeltype::text FROM pg_constraint WHERE contype='f' AND conrelid IN ('lockin.jobs'::regclass,'lockin.outbox'::regclass,'lockin.idempotency_keys'::regclass,'lockin.audit_events'::regclass,'lockin.usage_events'::regclass)"
            )
        ).all()
        assert len(actions) == 5 and set(actions) == {"a"}
        job = _job(s)
        for statement in (
            "UPDATE lockin.jobs SET max_attempts=11 WHERE id=:id",
            "UPDATE lockin.jobs SET attempts=-1 WHERE id=:id",
            "UPDATE lockin.jobs SET payload='{}'::jsonb WHERE id=:id",
            "UPDATE lockin.jobs SET state='succeeded' WHERE id=:id",
            "UPDATE lockin.jobs SET lease_owner=gen_random_uuid() WHERE id=:id",
            "DELETE FROM lockin.jobs WHERE id=:id",
        ):
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(text(statement), {"id": job.id})
        assert (
            s.scalar(text("SELECT state FROM lockin.jobs WHERE id=:id"), {"id": job.id})
            == "pending"
        )


def test_operations_job_lifecycle_and_renewal(ops_db) -> None:
    engine, _ = ops_db
    worker = uuid4()
    with Session(engine) as s, s.begin():
        original = _job(s)
        claimed = ops.claim_jobs(s, worker, lease_seconds=1)[0]
        assert claimed.id == original.id and claimed.attempts == 1
        renewed = ops.renew_job_lease(s, _lease(claimed), lease_seconds=60)
        assert renewed.lease_until is not None and claimed.lease_until is not None
        assert renewed.lease_until > claimed.lease_until and renewed.attempts == 1
        result = handle_synthetic_job(renewed)
        completed = ops.complete_job(s, _lease(renewed), result_ref=result)
        assert completed.state == "succeeded" and completed.result_ref == result
        assert completed.completed_at and completed.lease_owner is None
        with pytest.raises(OperationsError, match="lease_lost"):
            ops.complete_job(s, _lease(claimed))
        with pytest.raises(IntegrityError), s.begin_nested():
            s.execute(
                text("UPDATE lockin.jobs SET state=state WHERE id=:id"),
                {"id": completed.id},
            )


def test_operations_concurrent_job_claims(ops_db) -> None:
    engine, _ = ops_db
    with Session(engine) as s, s.begin():
        expected = {_job(s).id for _ in range(10)}
    barrier = Barrier(2)

    def claim():
        with Session(engine) as s, s.begin():
            barrier.wait(timeout=10)
            result = ops.claim_jobs(s, uuid4(), limit=5)
            barrier.wait(timeout=10)  # Keep both disjoint active leases uncommitted.
            return result

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(claim) for _ in range(2)]
        first, second = [f.result(timeout=15) for f in futures]
    assert len(first) == len(second) == 5
    assert {r.id for r in first}.isdisjoint({r.id for r in second})
    assert {r.id for r in (*first, *second)} == expected
    assert first[0].lease_owner != second[0].lease_owner


def test_operations_expired_job_recovery_and_stale_fencing(ops_db) -> None:
    engine, _ = ops_db
    worker = uuid4()
    with Session(engine) as s, s.begin():
        _job(s, max_attempts=2)
        _job(s, max_attempts=1)
        old = ops.claim_jobs(s, worker, lease_seconds=1)
        _wait_until(s, max(r.lease_until for r in old if r.lease_until is not None))
        for row in old:
            with pytest.raises(OperationsError, match="lease_lost"):
                ops.complete_job(s, _lease(row))
            with pytest.raises(OperationsError, match="lease_lost"):
                ops.renew_job_lease(s, _lease(row))
        recovered = ops.recover_expired_jobs(s, limit=1) + ops.recover_expired_jobs(
            s, limit=1
        )
        assert {r.state for r in recovered} == {"pending", "failed"}
        pending = next(r for r in recovered if r.state == "pending")
        _wait_until(s, pending.run_after)
        new = ops.claim_jobs(s, worker)[0]  # Same worker ID, different generation.
        assert new.attempts == 2 and new.id == pending.id
        stale = next(r for r in old if r.id == new.id)
        with pytest.raises(OperationsError, match="lease_lost"):
            ops.complete_job(s, _lease(stale))
        assert ops.complete_job(s, _lease(new)).state == "succeeded"


def test_operations_retry_limits_and_scheduling(ops_db) -> None:
    engine, _ = ops_db
    worker = uuid4()
    with Session(engine) as s, s.begin():
        future = s.scalar(text("SELECT clock_timestamp()+interval '1 day'"))
        scheduled = _job(s, run_after=future)
        immediate = _job(s, max_attempts=2)
        first = ops.claim_jobs(s, worker)[0]
        assert first.id == immediate.id
        before = s.scalar(text("SELECT clock_timestamp()"))
        retry = ops.fail_job(s, _lease(first), "transient")
        after = s.scalar(text("SELECT clock_timestamp()"))
        assert (
            before + timedelta(seconds=5)
            <= retry.run_after
            <= after + timedelta(seconds=5)
        )
        assert ops.claim_jobs(s, worker) == ()
        _wait_until(s, retry.run_after)
        second = ops.claim_jobs(s, worker)[0]
        failed = ops.fail_job(s, _lease(second), "transient")
        assert failed.state == "failed" and failed.attempts == 2
        assert ops.claim_jobs(s, worker) == ()
        assert (
            s.scalar(
                text("SELECT attempts FROM lockin.jobs WHERE id=:id"),
                {"id": scheduled.id},
            )
            == 0
        )


def test_operations_job_cancellation(ops_db) -> None:
    engine, _ = ops_db
    with Session(engine) as s, s.begin():
        pending = _job(s)
        assert ops.cancel_job(s, pending.id).state == "cancelled"
        active = _job(s)
        claimed = ops.claim_jobs(s, uuid4())[0]
        assert claimed.id == active.id
        assert ops.cancel_job(s, active.id).state == "cancelled"
        with pytest.raises(OperationsError, match="lease_lost"):
            ops.fail_job(s, _lease(claimed), "transient")
        with pytest.raises(OperationsError, match="job_not_cancellable"):
            ops.cancel_job(s, active.id)


def test_operations_transaction_rollback_and_outbox_atomicity(ops_db) -> None:
    engine, _ = ops_db
    with Session(engine) as s:
        with pytest.raises(RuntimeError, match="synthetic interruption"), s.begin():
            _job(s)
            _event(s, aggregate_id=uuid4())
            raise RuntimeError("synthetic interruption")
        with s.begin():
            for table in ("jobs", "outbox"):
                assert s.scalar(text(f"SELECT count(*) FROM lockin.{table}")) == 0
            _job(s)
            _event(s)
    with Session(engine) as s, s.begin():
        assert (
            s.scalar(text("SELECT count(*) FROM lockin.jobs"))
            == s.scalar(text("SELECT count(*) FROM lockin.outbox"))
            == 1
        )


def test_operations_concurrent_outbox_claims(ops_db) -> None:
    engine, _ = ops_db
    with Session(engine) as s, s.begin():
        expected = {_event(s).id for _ in range(4)}
    barrier = Barrier(2)

    def claim():
        with Session(engine) as s, s.begin():
            barrier.wait(timeout=10)
            records = ops.claim_outbox_events(s, uuid4(), limit=2)
            barrier.wait(timeout=10)
            return records

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(claim) for _ in range(2)]
        results = [f.result(timeout=15) for f in futures]
    assert len({r.id for batch in results for r in batch}) == 4
    assert {r.id for batch in results for r in batch} == expected


def test_operations_outbox_duplicate_delivery_and_recovery(ops_db) -> None:
    engine, _ = ops_db
    adapter = SyntheticDeliveryAdapter()
    with Session(engine) as s, s.begin():
        event = _event(s)
        old = ops.claim_outbox_events(s, uuid4(), lease_seconds=1)[0]
    assert adapter.deliver(old)
    with Session(engine) as s, s.begin():
        _wait_until(s, old.lease_until)
        with pytest.raises(OperationsError, match="lease_lost"):
            ops.acknowledge_outbox_event(s, _lease(old))
        recovered = ops.recover_expired_outbox_events(s)[0]
        _wait_until(s, recovered.run_after)
        current = ops.claim_outbox_events(s, uuid4())[0]
    assert not adapter.deliver(current)
    with Session(engine) as s, s.begin():
        with pytest.raises(OperationsError, match="lease_lost"):
            ops.acknowledge_outbox_event(s, _lease(old))
        renewed = ops.renew_outbox_lease(s, _lease(current))
        delivered = ops.acknowledge_outbox_event(s, _lease(renewed))
        assert (
            delivered.id == event.id
            and delivered.state == "delivered"
            and delivered.attempts == 2
        )
        assert s.scalar(
            text("SELECT delivered_at=completed_at FROM lockin.outbox WHERE id=:id"),
            {"id": event.id},
        )
        with pytest.raises(OperationsError, match="lease_lost"):
            ops.acknowledge_outbox_event(s, _lease(current))


def test_operations_outbox_terminal_failure(ops_db) -> None:
    engine, _ = ops_db
    with Session(engine) as s, s.begin():
        _event(s, max_attempts=1)
        work = ops.claim_outbox_events(s, uuid4())[0]
        failed = ops.record_delivery_failure(
            s, _lease(work), "permanent", retryable=False
        )
        assert (
            failed.state == "failed"
            and failed.completed_at
            and failed.error_code == "permanent"
        )
        assert ops.claim_outbox_events(s, uuid4()) == ()


def _request():
    return SyntheticRequest(schema_version=1, operation_id=uuid4(), quantity=1)


def test_operations_idempotency_replay_and_conflict(ops_db) -> None:
    engine, _ = ops_db
    caller = uuid4()
    request = _request()
    with Session(engine) as s, s.begin():
        operation = ops.begin_idempotent_operation(
            s, caller, "synthetic.command", "key", request
        )
        job = _job(s)
        complete = ops.complete_idempotent_operation(s, operation, job.id)
        assert complete.result_ref == job.id and not operation.replay
        assert complete.expires_at > s.scalar(
            text("SELECT clock_timestamp()+interval '23 hours'")
        )
    with Session(engine) as s, s.begin():
        replay = ops.begin_idempotent_operation(
            s, caller, "synthetic.command", "key", request
        )
        assert replay.replay and replay.result_ref == job.id
        assert replay.operation_token == operation.operation_token
        with pytest.raises(OperationsError, match="idempotency_conflict"):
            ops.begin_idempotent_operation(
                s,
                caller,
                "synthetic.command",
                "key",
                request.model_copy(update={"quantity": 2}),
            )
        with pytest.raises(OperationsError, match="operation_is_replay"):
            ops.complete_idempotent_operation(s, replay, uuid4())
        assert s.scalar(text("SELECT count(*) FROM lockin.jobs")) == 1


def test_operations_concurrent_idempotency_requests(ops_db) -> None:
    engine, _ = ops_db
    caller = uuid4()
    request = _request()
    reserved = Event()

    def competitor():
        assert reserved.wait(timeout=10)
        with Session(engine) as s, s.begin():
            s.execute(text("SET LOCAL lock_timeout='100ms'"))
            with pytest.raises(OperationsError, match="database_conflict"):
                ops.begin_idempotent_operation(
                    s, caller, "synthetic.command", "key", request
                )
            assert s.scalar(text("SHOW lock_timeout")) == "100ms"
            assert s.scalar(text("SELECT 1")) == 1

    with ThreadPoolExecutor(max_workers=1) as pool, Session(engine) as s, s.begin():
        operation = ops.begin_idempotent_operation(
            s, caller, "synthetic.command", "key", request
        )
        job = _job(s)
        future = pool.submit(competitor)
        reserved.set()
        future.result(timeout=15)
        ops.complete_idempotent_operation(s, operation, job.id)
    with Session(engine) as s, s.begin():
        assert ops.begin_idempotent_operation(
            s, caller, "synthetic.command", "key", request
        ).replay
        assert s.scalar(text("SELECT count(*) FROM lockin.jobs")) == 1


def test_operations_idempotency_interruption_and_incomplete_commit(ops_db) -> None:
    engine, _ = ops_db
    caller = uuid4()
    request = _request()
    with Session(engine) as s:
        with pytest.raises(RuntimeError, match="interrupted"), s.begin():
            ops.begin_idempotent_operation(
                s, caller, "synthetic.command", "key", request
            )
            _job(s)
            raise RuntimeError("interrupted")
        with pytest.raises(IntegrityError), s.begin():
            ops.begin_idempotent_operation(
                s, caller, "synthetic.command", "key", request
            )
            _job(s)
        with s.begin():
            assert s.scalar(text("SELECT count(*) FROM lockin.jobs")) == 0
            op = ops.begin_idempotent_operation(
                s, caller, "synthetic.command", "key", request
            )
            assert not op.replay
            job = _job(s)
            ops.complete_idempotent_operation(s, op, job.id)


def test_operations_idempotency_expiry_and_fencing(ops_db) -> None:
    engine, _ = ops_db
    caller = uuid4()
    request = _request()
    with Session(engine) as s, s.begin():
        old = ops.begin_idempotent_operation(
            s, caller, "synthetic.command", "key", request
        )
        ops.complete_idempotent_operation(s, old, uuid4())
    # Privileged fixture aging ONLY in this fresh disposable database. The service
    # cannot set clock/expiry; guards are restored within the same DDL transaction.
    with engine.begin() as c:
        c.execute(
            text(
                "ALTER TABLE lockin.idempotency_keys DISABLE TRIGGER idempotency_guard"
            )
        )
        c.execute(
            text(
                "UPDATE lockin.idempotency_keys SET created_at=created_at-interval '2 days',completed_at=completed_at-interval '2 days',expires_at=expires_at-interval '2 days'"
            )
        )
        c.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        c.execute(
            text("ALTER TABLE lockin.idempotency_keys ENABLE TRIGGER idempotency_guard")
        )
    with Session(engine) as s, s.begin():
        new = ops.begin_idempotent_operation(
            s,
            caller,
            "synthetic.command",
            "key",
            request.model_copy(update={"quantity": 2}),
        )
        assert not new.replay and new.operation_token != old.operation_token
        with pytest.raises(OperationsError, match="operation_lost"):
            ops.complete_idempotent_operation(s, old, uuid4())
        ops.complete_idempotent_operation(s, new, uuid4())


def test_operations_audit_append_only_and_metadata(ops_db) -> None:
    engine, _ = ops_db
    with Session(engine) as s, s.begin():
        metadata = AuditMetadata(
            schema_version=1, operation_id=uuid4(), outcome="succeeded", count=1
        )
        event = ops.record_audit_event(
            s, target_id=uuid4(), correlation_id=uuid4(), metadata=metadata
        )
        for sql in (
            "UPDATE lockin.audit_events SET action=action WHERE id=:id",
            "DELETE FROM lockin.audit_events WHERE id=:id",
        ):
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(text(sql), {"id": event})
        with pytest.raises(IntegrityError), s.begin_nested():
            s.execute(
                text(
                    "INSERT INTO lockin.audit_events(category,action,target_type,target_id,correlation_id,metadata) VALUES('operations','synthetic.recorded','synthetic',gen_random_uuid(),gen_random_uuid(),'{\"password\":\"synthetic\"}'::jsonb)"
                )
            )
        assert s.scalar(text("SELECT count(*) FROM lockin.audit_events")) == 1


def test_operations_usage_exact_and_duplicate_rejection(ops_db) -> None:
    engine, _ = ops_db
    opid = uuid4()
    with Session(engine) as s, s.begin():
        usage = ops.record_usage_event(
            s,
            operation_id=opid,
            category="ai_request",
            unit="request",
            quantity=Decimal(1),
            estimated_cost_inr=Decimal("0.000001"),
            actual_cost_inr=Decimal("0.000002"),
        )
        for category, unit, quantity in (
            ("input_tokens", "token", Decimal(100)),
            ("output_tokens", "token", Decimal(20)),
            ("embedding", "operation", Decimal(1)),
            ("code_execution", "run", Decimal(1)),
            ("background_processing", "millisecond", Decimal("0.000001")),
        ):
            ops.record_usage_event(
                s, operation_id=opid, category=category, unit=unit, quantity=quantity
            )
        assert s.execute(
            text(
                "SELECT sum(estimated_cost_inr),sum(actual_cost_inr) FROM lockin.usage_events"
            )
        ).one() == (Decimal("0.000001"), Decimal("0.000002"))
        with pytest.raises(OperationsError, match="integrity_conflict"):
            ops.record_usage_event(
                s,
                operation_id=opid,
                category="input_tokens",
                unit="token",
                quantity=Decimal(100),
            )
        for category, unit, value in (
            ("unknown", "token", Decimal(1)),
            ("input_tokens", "request", Decimal(1)),
            ("input_tokens", "token", Decimal("1.5")),
            ("input_tokens", "token", Decimal(-1)),
        ):
            with pytest.raises(OperationsError):
                ops.record_usage_event(
                    s,
                    operation_id=uuid4(),
                    category=category,
                    unit=unit,
                    quantity=value,
                )
        with pytest.raises(OperationsError, match="cost_category_invalid"):
            ops.record_usage_event(
                s,
                operation_id=uuid4(),
                category="output_tokens",
                unit="token",
                quantity=Decimal(1),
                actual_cost_inr=Decimal(1),
            )
        for sql in (
            "UPDATE lockin.usage_events SET quantity=2 WHERE id=:id",
            "DELETE FROM lockin.usage_events WHERE id=:id",
        ):
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(text(sql), {"id": usage})


def test_operations_bounded_batch_and_deterministic_order(ops_db) -> None:
    engine, _ = ops_db
    with Session(engine) as s, s.begin():
        due = s.scalar(text("SELECT clock_timestamp()-interval '1 second'"))
        expected = [_job(s, run_after=due) for _ in range(101)]
        claimed = ops.claim_jobs(s, uuid4(), limit=100)
        assert [r.id for r in claimed] == [r.id for r in expected[:100]]
        assert len(ops.claim_jobs(s, uuid4(), limit=100)) == 1
        with pytest.raises(OperationsError, match="batch_invalid"):
            ops.claim_jobs(s, uuid4(), limit=101)
        assert s.scalar(text("SHOW statement_timeout")) == "0"


def test_operations_runtime_denial_and_reprovision(ops_db) -> None:
    engine, infra = ops_db
    migration = make_url(infra.migration.migration_database_url.get_secret_value())
    runtime = make_url(infra.settings.application_database_url.get_secret_value())
    assert migration.password and runtime.password
    with engine.begin() as c:
        for table in TABLES:
            c.execute(text(f"GRANT SELECT ON lockin.{table} TO lockin_app,PUBLIC"))
        c.execute(
            text("GRANT SELECT (metadata) ON lockin.audit_events TO lockin_app,PUBLIC")
        )
    with admin_connection(infra.admin_values, migration.database) as c:
        provision_database(c, migration.password, runtime.password)
        provision_database(c, migration.password, runtime.password)
    with engine.begin() as c:
        for table in TABLES:
            assert c.execute(
                text(
                    "SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid=CAST(:n AS regclass)"
                ),
                {"n": "lockin." + table},
            ).one() == (True, False)
            assert (
                c.scalar(
                    text(
                        "SELECT count(*) FROM information_schema.role_table_grants WHERE table_schema='lockin' AND table_name=:n AND grantee IN ('lockin_app','PUBLIC')"
                    ),
                    {"n": table},
                )
                == 0
            )
        assert (
            c.scalar(text("SELECT count(*) FROM pg_policies WHERE schemaname='lockin'"))
            == 0
        )
        assert (
            c.scalar(
                text(
                    "SELECT has_column_privilege('lockin_app','lockin.audit_events','metadata','SELECT')"
                )
            )
            is False
        )
        assert (
            c.scalar(
                text(
                    "SELECT count(*) FROM information_schema.column_privileges WHERE table_schema='lockin' AND table_name=ANY(:names) AND grantee IN ('lockin_app','PUBLIC')"
                ),
                {"names": list(TABLES)},
            )
            == 0
        )
        for fn in FUNCTIONS:
            assert (
                c.scalar(
                    text("SELECT has_function_privilege('lockin_app',:fn,'EXECUTE')"),
                    {"fn": "lockin." + fn},
                )
                is False
            )
        assert (
            c.scalar(
                text(
                    "SELECT count(*) FROM information_schema.role_table_grants WHERE table_schema='lockin' AND grantee='lockin_app' AND privilege_type='SELECT'"
                )
            )
            == 3
        )
    runtime_engine = create_engine(runtime, hide_parameters=True)
    try:
        for table in TABLES:
            with runtime_engine.connect() as c, pytest.raises(DBAPIError) as error:
                c.execute(text("SELECT * FROM lockin." + table))
            assert getattr(error.value.orig, "sqlstate", None) == "42501"
    finally:
        runtime_engine.dispose()


def test_operations_migration_cycle(ops_db) -> None:
    engine, infra = ops_db
    with Session(engine) as s, s.begin():
        prior = graph.create_skill(s, "durable-" + uuid4().hex, "Synthetic prior skill")
        _job(s)
    alembic_command.check(infra.alembic())
    alembic_command.downgrade(infra.alembic(), "0009")
    with engine.connect() as c:
        assert (
            c.scalar(text("SELECT version_num FROM lockin.alembic_version")) == "0009"
        )
        assert (
            c.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname='lockin'"))
            == 21
        )
        assert (
            c.scalar(text("SELECT id FROM lockin.skills WHERE id=:id"), {"id": prior})
            == prior
        )
        assert (
            c.scalar(text("SELECT extversion FROM pg_extension WHERE extname='vector'"))
            == "0.8.7"
        )
    alembic_command.upgrade(infra.alembic(), "head")
    alembic_command.upgrade(infra.alembic(), "head")
    alembic_command.check(infra.alembic())
    with engine.connect() as c:
        assert (
            c.scalar(text("SELECT version_num FROM lockin.alembic_version")) == "0018"
        )
        assert (
            c.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname='lockin'"))
            == 46
        )
