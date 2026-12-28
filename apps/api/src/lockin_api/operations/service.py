"""FR-29/NFR-01/03/06/08: caller-owned synthetic durable operations.

Lock order for composition: idempotency key -> business parents -> job/outbox rows
(UUID order) -> append-only ledgers. Claim/recovery transactions touch one queue
only. Run handlers/delivery outside transactions, then fence their acknowledgement.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, SessionTransactionOrigin

from lockin_api.operations.contracts import (
    ERROR_CODES,
    IDEMPOTENCY_SECONDS,
    MAX_ATTEMPTS,
    MAX_BATCH,
    MAX_LEASE_SECONDS,
    SYNTHETIC_OPERATIONS,
    USAGE_UNITS,
    AuditMetadata,
    IdempotentOperation,
    Lease,
    OperationContract,
    OperationsError,
    StrictPayload,
    SyntheticEvent,
    SyntheticJob,
    WorkRecord,
    canonical_name,
    decode_payload,
    exact_number,
    identifier,
    integer,
    payload,
    request_fingerprint,
    retry_seconds,
    validated_model,
)
from lockin_api.operations.models import (
    AuditEvent,
    IdempotencyKey,
    Job,
    OutboxEvent,
    UsageEvent,
)


@contextmanager
def command(session: Session) -> Iterator[None]:
    tx = session.get_transaction()
    if (
        tx is None
        or tx.origin is not SessionTransactionOrigin.BEGIN
        or not session.is_active
        or session.new
        or session.dirty
        or session.deleted
    ):
        raise OperationsError("clean_transaction_required")
    try:
        with session.begin_nested():
            if session.scalar(text("SHOW transaction_isolation")) != "read committed":
                raise OperationsError("isolation_unsupported")
            previous = session.execute(
                text(
                    "SELECT current_setting('lock_timeout'),current_setting('statement_timeout'),"
                    "(SELECT setting::int FROM pg_settings WHERE name='lock_timeout'),"
                    "(SELECT setting::int FROM pg_settings WHERE name='statement_timeout')"
                )
            ).one()
            for name, current, maximum in (
                ("lock_timeout", previous[2], 1000),
                ("statement_timeout", previous[3], 3000),
            ):
                session.execute(
                    text("SELECT set_config(:n,:v,true)"),
                    {
                        "n": name,
                        "v": f"{min(current, maximum) if current else maximum}ms",
                    },
                )
            yield
            for name, value in zip(
                ("lock_timeout", "statement_timeout"), previous[:2], strict=True
            ):
                session.execute(
                    text("SELECT set_config(:n,:v,true)"), {"n": name, "v": value}
                )
    except IntegrityError:
        raise OperationsError("integrity_conflict") from None
    except SQLAlchemyError:
        raise OperationsError("database_conflict") from None


def _model(delivery: bool) -> type[Job] | type[OutboxEvent]:
    return OutboxEvent if delivery else Job


def _records(
    session: Session, ids: tuple[UUID, ...], delivery: bool
) -> tuple[WorkRecord, ...]:
    model = _model(delivery)
    rows = session.scalars(
        select(model).where(model.id.in_(ids)).execution_options(populate_existing=True)
    ).all()
    records = []
    for row in rows:
        assert isinstance(row, (Job, OutboxEvent))
        kind = row.event_type if isinstance(row, OutboxEvent) else row.kind
        records.append(
            WorkRecord(
                row.id,
                kind,
                decode_payload(kind, row.payload, event=delivery),
                row.state,
                row.attempts,
                row.max_attempts,
                row.run_after,
                row.lease_owner,
                row.lease_until,
                row.result_ref if isinstance(row, Job) else None,
                row.error_code,
                row.aggregate_id if isinstance(row, OutboxEvent) else None,
                row.created_at,
                row.completed_at,
                row.updated_at,
            )
        )
    return tuple(sorted(records, key=lambda r: (r.run_after, r.created_at, r.id)))


def _schedule(value: datetime | None) -> None:
    if value is not None and (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise OperationsError("schedule_invalid")


def enqueue_job(
    session: Session,
    kind: str,
    body: SyntheticJob,
    *,
    user_id: UUID | None = None,
    run_after: datetime | None = None,
    max_attempts: int = 3,
) -> WorkRecord:
    if kind == "github.sync" and (max_attempts != 3 or user_id is None):
        raise OperationsError("github_job_invalid")
    return _enqueue(session, kind, body, False, user_id, run_after, max_attempts, None)


def append_outbox_event(
    session: Session,
    event_type: str,
    body: SyntheticEvent,
    *,
    aggregate_id: UUID | None = None,
    user_id: UUID | None = None,
    run_after: datetime | None = None,
    max_attempts: int = 3,
) -> WorkRecord:
    return _enqueue(
        session, event_type, body, True, user_id, run_after, max_attempts, aggregate_id
    )


def _enqueue(
    session: Session,
    kind: str,
    body: StrictPayload,
    delivery: bool,
    user_id: UUID | None,
    run_after: datetime | None,
    max_attempts: int,
    aggregate_id: UUID | None,
) -> WorkRecord:
    identifier(user_id, nullable=True)
    identifier(aggregate_id, nullable=True)
    integer(max_attempts, MAX_ATTEMPTS, "attempt_limit_invalid")
    _schedule(run_after)
    encoded = payload(kind, body, event=delivery)
    model = _model(delivery)
    values: dict[str, object] = {
        "user_id": user_id,
        "payload": encoded,
        "max_attempts": max_attempts,
        "event_type" if delivery else "kind": kind,
    }
    if run_after is not None:
        values["run_after"] = run_after
    if delivery:
        values["aggregate_id"] = aggregate_id
    with command(session):
        item = session.scalar(insert(model).values(**values).returning(model.id))
        assert item is not None
        return _records(session, (item,), delivery)[0]


def _claim(
    session: Session,
    worker_id: UUID,
    limit: int,
    lease_seconds: int,
    delivery: bool,
    *,
    github_job: UUID | None = None,
) -> tuple[WorkRecord, ...]:
    identifier(worker_id)
    integer(limit, MAX_BATCH, "batch_invalid")
    integer(lease_seconds, MAX_LEASE_SECONDS, "lease_invalid")
    table = "outbox" if delivery else "jobs"
    scope = "" if delivery else "AND kind <> 'github.sync'"
    if github_job is not None:
        identifier(github_job)
        scope = "AND kind='github.sync' AND id=:github_job"
    with command(session):
        ids = tuple(
            session.scalars(
                text(f"""
            WITH ready AS (
              SELECT id FROM lockin.{table}
              WHERE state='pending' AND run_after<=clock_timestamp() AND attempts<max_attempts
              {scope} ORDER BY run_after,created_at,id FOR UPDATE SKIP LOCKED LIMIT :limit
            ) UPDATE lockin.{table} q SET state='running',attempts=q.attempts+1,
              lease_owner=:owner,lease_until=clock_timestamp()+make_interval(secs=>:seconds),error_code=NULL
              FROM ready WHERE q.id=ready.id RETURNING q.id
        """),
                {
                    "limit": limit,
                    "owner": worker_id,
                    "seconds": lease_seconds,
                    "github_job": github_job,
                },
            )
        )
        return _records(session, ids, delivery)


def claim_jobs(
    session: Session, worker_id: UUID, *, limit: int = 20, lease_seconds: int = 60
) -> tuple[WorkRecord, ...]:
    return _claim(session, worker_id, limit, lease_seconds, False)


def claim_github_job(
    session: Session, worker_id: UUID, job_id: UUID, *, lease_seconds: int = 60
) -> WorkRecord:
    """Only the registered integration handler claims its previously authorized job."""
    rows = _claim(session, worker_id, 1, lease_seconds, False, github_job=job_id)
    if not rows:
        raise OperationsError("job_not_claimable")
    return rows[0]


def load_github_job(
    session: Session, user_id: UUID, job_id: UUID, *, lease: Lease | None = None
) -> WorkRecord:
    identifier(job_id)
    identifier(user_id)
    with command(session):
        query = select(Job.id).where(
            Job.id == job_id, Job.kind == "github.sync", Job.user_id == user_id
        )
        if lease is not None:
            query = query.where(
                Job.state == "running",
                Job.lease_owner == lease.worker_id,
                Job.attempts == lease.generation,
                Job.lease_until > func.clock_timestamp(),
                Job.id == lease.id,
            )
        if session.scalar(query.with_for_update()) is None:
            raise OperationsError("lease_lost" if lease else "job_unavailable")
        return _records(session, (job_id,), False)[0]


def claim_outbox_events(
    session: Session, worker_id: UUID, *, limit: int = 20, lease_seconds: int = 60
) -> tuple[WorkRecord, ...]:
    return _claim(session, worker_id, limit, lease_seconds, True)


def _fence(lease: Lease) -> dict[str, object]:
    identifier(lease.id)
    identifier(lease.worker_id)
    integer(lease.generation, MAX_ATTEMPTS, "generation_invalid")
    return {"id": lease.id, "owner": lease.worker_id, "generation": lease.generation}


FRESH = "id=:id AND state='running' AND lease_owner=:owner AND attempts=:generation AND lease_until>clock_timestamp()"


def _change(
    session: Session,
    lease: Lease,
    delivery: bool,
    assignments: str,
    extra: dict[str, object],
) -> WorkRecord:
    params = {**_fence(lease), **extra}
    table = "outbox" if delivery else "jobs"
    with command(session):
        changed = session.scalar(
            text(f"UPDATE lockin.{table} SET {assignments} WHERE {FRESH} RETURNING id"),
            params,
        )
        if changed is None:
            raise OperationsError("lease_lost")
        return _records(session, (changed,), delivery)[0]


def renew_job_lease(
    session: Session, lease: Lease, *, lease_seconds: int = 60
) -> WorkRecord:
    return _renew(session, lease, lease_seconds, False)


def renew_outbox_lease(
    session: Session, lease: Lease, *, lease_seconds: int = 60
) -> WorkRecord:
    return _renew(session, lease, lease_seconds, True)


def _renew(session: Session, lease: Lease, seconds: int, delivery: bool) -> WorkRecord:
    integer(seconds, MAX_LEASE_SECONDS, "lease_invalid")
    return _change(
        session,
        lease,
        delivery,
        "lease_until=greatest(lease_until,clock_timestamp()+make_interval(secs=>:seconds))",
        {"seconds": seconds},
    )


def complete_job(
    session: Session, lease: Lease, *, result_ref: UUID | None = None
) -> WorkRecord:
    identifier(result_ref, nullable=True)
    return _change(
        session,
        lease,
        False,
        "state='succeeded',result_ref=:result,lease_owner=NULL,lease_until=NULL,completed_at=clock_timestamp()",
        {"result": result_ref},
    )


def acknowledge_outbox_event(session: Session, lease: Lease) -> WorkRecord:
    return _change(
        session,
        lease,
        True,
        "state='delivered',lease_owner=NULL,lease_until=NULL,completed_at=clock_timestamp(),delivered_at=clock_timestamp()",
        {},
    )


def _fail(
    session: Session,
    lease: Lease,
    error_code: str,
    retryable: bool,
    delivery: bool,
    *,
    minimum_delay_seconds: int | None = None,
) -> WorkRecord:
    if error_code not in ERROR_CODES - {"lease_expired"} or type(retryable) is not bool:
        raise OperationsError("error_classification_invalid")
    delay = retry_seconds(lease.generation)
    if minimum_delay_seconds is not None:
        integer(minimum_delay_seconds, 86400, "retry_hint_invalid")
        with command(session):
            if (
                session.scalar(select(Job.kind).where(Job.id == lease.id))
                != "github.sync"
            ):
                raise OperationsError("retry_hint_unsupported")
        delay = max(delay, minimum_delay_seconds)
    return _change(
        session,
        lease,
        delivery,
        """
        state=CASE WHEN :retry AND attempts<max_attempts THEN 'pending' ELSE 'failed' END,
        run_after=CASE WHEN :retry AND attempts<max_attempts THEN clock_timestamp()+make_interval(secs=>:delay) ELSE run_after END,
        completed_at=CASE WHEN :retry AND attempts<max_attempts THEN NULL ELSE clock_timestamp() END,
        error_code=:code,lease_owner=NULL,lease_until=NULL
    """,
        {"retry": retryable, "delay": delay, "code": error_code},
    )


def fail_job(
    session: Session,
    lease: Lease,
    error_code: str,
    *,
    retryable: bool = True,
    minimum_delay_seconds: int | None = None,
) -> WorkRecord:
    return _fail(
        session,
        lease,
        error_code,
        retryable,
        False,
        minimum_delay_seconds=minimum_delay_seconds,
    )


def record_delivery_failure(
    session: Session, lease: Lease, error_code: str, *, retryable: bool = True
) -> WorkRecord:
    return _fail(session, lease, error_code, retryable, True)


def cancel_job(session: Session, job_id: UUID) -> WorkRecord:
    identifier(job_id)
    with command(session):
        changed = session.scalar(
            text("""
          UPDATE lockin.jobs SET state='cancelled',lease_owner=NULL,lease_until=NULL,
            completed_at=clock_timestamp() WHERE id=:id AND state IN ('pending','running') RETURNING id
        """),
            {"id": job_id},
        )
        if changed is None:
            raise OperationsError("job_not_cancellable")
        return _records(session, (changed,), False)[0]


def _recover(session: Session, limit: int, delivery: bool) -> tuple[WorkRecord, ...]:
    integer(limit, MAX_BATCH, "batch_invalid")
    table = "outbox" if delivery else "jobs"
    with command(session):
        ids = tuple(
            session.scalars(
                text(f"""
          WITH expired AS (
            SELECT id FROM lockin.{table} WHERE state='running' AND lease_until<=clock_timestamp()
            ORDER BY lease_until,id FOR UPDATE SKIP LOCKED LIMIT :limit
          ) UPDATE lockin.{table} q SET state=CASE WHEN attempts<max_attempts THEN 'pending' ELSE 'failed' END,
            run_after=CASE WHEN attempts<max_attempts THEN clock_timestamp()+make_interval(secs=>least(300,5*(1 << (attempts-1)))) ELSE run_after END,
            completed_at=CASE WHEN attempts<max_attempts THEN NULL ELSE clock_timestamp() END,
            error_code='lease_expired',lease_owner=NULL,lease_until=NULL
            FROM expired WHERE q.id=expired.id RETURNING q.id
        """),
                {"limit": limit},
            )
        )
        return _records(session, ids, delivery)


def recover_expired_jobs(
    session: Session, *, limit: int = 20
) -> tuple[WorkRecord, ...]:
    return _recover(session, limit, False)


def recover_expired_outbox_events(
    session: Session, *, limit: int = 20
) -> tuple[WorkRecord, ...]:
    return _recover(session, limit, True)


def _operation(row: IdempotencyKey, replay: bool) -> IdempotentOperation:
    return IdempotentOperation(
        row.caller_id,
        row.operation,
        row.key,
        row.operation_token,
        row.request_hash,
        replay,
        row.result_ref,
        row.expires_at,
    )


def begin_idempotent_operation(
    session: Session,
    caller_id: UUID,
    operation: str,
    key: str,
    request: StrictPayload,
    *,
    user_id: UUID | None = None,
    catalogue: tuple[OperationContract, ...] = SYNTHETIC_OPERATIONS,
) -> IdempotentOperation:
    identifier(caller_id)
    identifier(user_id, nullable=True)
    canonical_name(operation)
    canonical_name(key, 128)
    if user_id is not None and user_id != caller_id:
        raise OperationsError("operation_scope_invalid")
    fingerprint = request_fingerprint(request, operation=operation, catalogue=catalogue)
    where = (
        IdempotencyKey.caller_id == caller_id,
        IdempotencyKey.operation == operation,
        IdempotencyKey.key == key,
    )
    with command(session):
        inserted = session.scalar(
            pg_insert(IdempotencyKey)
            .values(
                caller_id=caller_id,
                operation=operation,
                key=key,
                user_id=user_id,
                request_hash=fingerprint,
                expires_at=func.clock_timestamp()
                + text(f"interval '{IDEMPOTENCY_SECONDS} seconds'"),
            )
            .on_conflict_do_nothing()
            .returning(IdempotencyKey.operation_token)
        )
        row = session.scalars(
            select(IdempotencyKey)
            .where(*where)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).one()
        if inserted is not None:
            return _operation(row, False)
        if row.user_id != user_id:
            raise OperationsError("operation_scope_invalid")
        now = session.scalar(select(func.clock_timestamp()))
        assert now is not None
        if row.expires_at <= now:
            session.execute(
                update(IdempotencyKey)
                .where(*where)
                .values(
                    state="running",
                    request_hash=fingerprint,
                    operation_token=func.gen_random_uuid(),
                    created_at=func.clock_timestamp(),
                    expires_at=func.clock_timestamp()
                    + text(f"interval '{IDEMPOTENCY_SECONDS} seconds'"),
                    result_ref=None,
                    completed_at=None,
                )
            )
            row = session.scalars(
                select(IdempotencyKey)
                .where(*where)
                .execution_options(populate_existing=True)
            ).one()
            return _operation(row, False)
        if row.request_hash != fingerprint:
            raise OperationsError("idempotency_conflict")
        if row.state != "completed":
            raise OperationsError("operation_in_progress")
        return _operation(row, True)


def complete_idempotent_operation(
    session: Session, operation: IdempotentOperation, result_ref: UUID
) -> IdempotentOperation:
    identifier(result_ref)
    if operation.replay:
        raise OperationsError("operation_is_replay")
    with command(session):
        row = session.scalars(
            update(IdempotencyKey)
            .where(
                IdempotencyKey.caller_id == operation.caller_id,
                IdempotencyKey.operation == operation.operation,
                IdempotencyKey.key == operation.key,
                IdempotencyKey.operation_token == operation.operation_token,
                IdempotencyKey.request_hash == operation.request_hash,
                IdempotencyKey.state == "running",
            )
            .values(
                state="completed",
                result_ref=result_ref,
                completed_at=func.clock_timestamp(),
            )
            .returning(IdempotencyKey)
            .execution_options(populate_existing=True)
        ).one_or_none()
        if row is None:
            raise OperationsError("operation_lost")
        return _operation(row, False)


def record_audit_event(
    session: Session,
    *,
    target_id: UUID,
    correlation_id: UUID,
    metadata: AuditMetadata,
    actor_id: UUID | None = None,
    category: str = "operations",
    action: str = "synthetic.recorded",
    target_type: str = "synthetic",
) -> UUID:
    for value in (target_id, correlation_id):
        identifier(value)
    identifier(actor_id, nullable=True)
    if (
        (category, action, target_type)
        != ("operations", "synthetic.recorded", "synthetic")
        or type(metadata) is not AuditMetadata
        or type(metadata.schema_version) is not int
    ):
        raise OperationsError("audit_contract_invalid")
    with command(session):
        result = session.scalar(
            insert(AuditEvent)
            .values(
                target_id=target_id,
                correlation_id=correlation_id,
                actor_id=actor_id,
                category=category,
                action=action,
                target_type=target_type,
                event_metadata=validated_model(metadata).model_dump(mode="json"),
            )
            .returning(AuditEvent.id)
        )
        assert result is not None
        return result


def record_usage_event(
    session: Session,
    *,
    operation_id: UUID,
    category: str,
    unit: str,
    quantity: Decimal,
    user_id: UUID | None = None,
    estimated_cost_inr: Decimal | None = None,
    actual_cost_inr: Decimal | None = None,
) -> UUID:
    identifier(operation_id)
    identifier(user_id, nullable=True)
    if USAGE_UNITS.get(category) != unit:
        raise OperationsError("usage_category_or_unit_invalid")
    exact_number(quantity, Decimal("99999999999999.999999"))
    if unit != "millisecond" and quantity != quantity.to_integral_value():
        raise OperationsError("discrete_quantity_required")
    for cost in (estimated_cost_inr, actual_cost_inr):
        if cost is not None:
            exact_number(cost, Decimal("999999999999.999999"))
            if category != "ai_request":
                raise OperationsError("cost_category_invalid")
    with command(session):
        result = session.scalar(
            insert(UsageEvent)
            .values(
                operation_id=operation_id,
                category=category,
                unit=unit,
                quantity=quantity,
                user_id=user_id,
                estimated_cost_inr=estimated_cost_inr,
                actual_cost_inr=actual_cost_inr,
            )
            .returning(UsageEvent.id)
        )
        assert result is not None
        return result
