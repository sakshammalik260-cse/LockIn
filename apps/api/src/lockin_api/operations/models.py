"""FR-29/NFR-01/06/08: exactly the five approved operations tables."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from lockin_api.db.base import Base


def work_checks(delivery: bool = False) -> tuple[CheckConstraint, ...]:
    states = (
        "'pending','running','delivered','failed'"
        if delivery
        else "'pending','running','succeeded','failed','cancelled'"
    )
    terminal = (
        "'delivered','failed'" if delivery else "'succeeded','failed','cancelled'"
    )
    return (
        CheckConstraint(f"state IN ({states})", name="state_allowed"),
        CheckConstraint(
            "attempts BETWEEN 0 AND max_attempts AND max_attempts BETWEEN 1 AND 10",
            name="attempt_bounds",
        ),
        CheckConstraint(
            "(state='running' AND lease_owner IS NOT NULL AND lease_until IS NOT NULL AND attempts>0) OR (state<>'running' AND lease_owner IS NULL AND lease_until IS NULL)",
            name="lease_state",
        ),
        CheckConstraint(
            f"(state IN ({terminal})) = (completed_at IS NOT NULL)",
            name="completion_state",
        ),
        CheckConstraint(
            "coalesce(jsonb_typeof(payload)='object' AND octet_length(payload::text)<=8192 AND jsonb_typeof(payload->'schema_version')='number' AND payload->>'schema_version'='1' AND payload->>'operation_id' ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$' AND (payload - ARRAY['schema_version','operation_id'"
            + (",'outcome'" if delivery else "")
            + "])='{}'::jsonb"
            + (
                " AND payload->>'outcome' IN ('succeeded','failed','cancelled')"
                if delivery
                else ""
            )
            + ",false)",
            name="payload_bounded",
        ),
        CheckConstraint(
            "error_code IS NULL OR error_code IN ('transient','permanent','lease_expired')",
            name="error_bounded",
        ),
        CheckConstraint(
            "state<>'failed' OR error_code IS NOT NULL", name="failure_error"
        ),
        CheckConstraint(
            "state<>'pending' OR attempts<max_attempts", name="pending_attempts"
        ),
        CheckConstraint(
            "updated_at>=created_at AND (completed_at IS NULL OR completed_at>=created_at)",
            name="time_order",
        ),
    )


class WorkColumns:
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    state: Mapped[str] = mapped_column(Text, server_default=text("'pending'"))
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(server_default=text("3"))
    run_after: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    lease_owner: Mapped[UUID | None]
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Job(WorkColumns, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        *work_checks(),
        CheckConstraint("kind ~ '^[a-z][a-z0-9._-]{0,99}$'", name="kind_bounded"),
        CheckConstraint("result_ref IS NULL OR state='succeeded'", name="result_state"),
        Index("jobs_claim", "state", "run_after", "lease_until", "created_at", "id"),
        Index("ix_jobs_user_id", "user_id"),
    )
    kind: Mapped[str] = mapped_column(Text)
    result_ref: Mapped[UUID | None]


class OutboxEvent(WorkColumns, Base):
    __tablename__ = "outbox"
    __table_args__ = (
        *work_checks(True),
        CheckConstraint("event_type ~ '^[a-z][a-z0-9._-]{0,99}$'", name="type_bounded"),
        CheckConstraint(
            "(state='delivered' AND delivered_at IS NOT NULL AND delivered_at=completed_at) OR (state<>'delivered' AND delivered_at IS NULL)",
            name="delivered_state",
        ),
        Index(
            "outbox_pending",
            "run_after",
            "created_at",
            "id",
            postgresql_where=text("state='pending'"),
        ),
        Index(
            "ix_outbox_recovery",
            "lease_until",
            "id",
            postgresql_where=text("state='running'"),
        ),
        Index("ix_outbox_user_id", "user_id"),
    )
    event_type: Mapped[str] = mapped_column(Text)
    aggregate_id: Mapped[UUID | None]
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = (
        CheckConstraint(
            "operation ~ '^[a-z][a-z0-9._-]{0,99}$' AND key ~ '^[a-z0-9][a-z0-9._-]{0,127}$'",
            name="scope_bounded",
        ),
        CheckConstraint("user_id IS NULL OR user_id=caller_id", name="caller_binding"),
        CheckConstraint("request_hash ~ '^[0-9a-f]{64}$'", name="hash_bounded"),
        CheckConstraint("state IN ('running','completed')", name="state_allowed"),
        CheckConstraint(
            "(state='completed' AND completed_at IS NOT NULL AND result_ref IS NOT NULL) OR (state='running' AND completed_at IS NULL AND result_ref IS NULL)",
            name="result_state",
        ),
        CheckConstraint(
            "expires_at>created_at AND (completed_at IS NULL OR completed_at>=created_at)",
            name="time_order",
        ),
        Index("ix_idempotency_keys_user_id", "user_id"),
    )
    caller_id: Mapped[UUID] = mapped_column(primary_key=True)
    operation: Mapped[str] = mapped_column(Text(collation="C"), primary_key=True)
    key: Mapped[str] = mapped_column(Text(collation="C"), primary_key=True)
    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    request_hash: Mapped[str] = mapped_column(Text)
    operation_token: Mapped[UUID] = mapped_column(server_default=func.gen_random_uuid())
    state: Mapped[str] = mapped_column(Text, server_default=text("'running'"))
    result_ref: Mapped[UUID | None]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        CheckConstraint(
            "category='operations' AND action='synthetic.recorded' AND target_type='synthetic'",
            name="registered_action",
        ),
        CheckConstraint(
            "coalesce(jsonb_typeof(metadata)='object' AND octet_length(metadata::text)<=8192 AND metadata - ARRAY['schema_version','operation_id','outcome','count']='{}'::jsonb AND jsonb_typeof(metadata->'schema_version')='number' AND metadata->>'schema_version'='1' AND metadata->>'operation_id' ~ '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$' AND metadata->>'outcome' IN ('succeeded','failed','cancelled') AND jsonb_typeof(metadata->'count')='number' AND (metadata->>'count')::numeric BETWEEN 0 AND 1000000 AND (metadata->>'count')::numeric=trunc((metadata->>'count')::numeric),false)",
            name="metadata_bounded",
        ),
        Index("ix_audit_events_actor_id", "actor_id"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    actor_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    category: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    target_type: Mapped[str] = mapped_column(Text)
    target_id: Mapped[UUID]
    correlation_id: Mapped[UUID]
    event_metadata: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class UsageEvent(Base):
    __tablename__ = "usage_events"
    __table_args__ = (
        UniqueConstraint("operation_id", "category"),
        CheckConstraint("provider='synthetic'", name="provider_synthetic"),
        CheckConstraint(
            "(category='ai_request' AND unit='request') OR (category IN ('input_tokens','output_tokens') AND unit='token') OR (category='embedding' AND unit='operation') OR (category='code_execution' AND unit='run') OR (category='background_processing' AND unit='millisecond')",
            name="category_unit",
        ),
        CheckConstraint(
            "quantity BETWEEN 0 AND 99999999999999.999999 AND (unit='millisecond' OR quantity=trunc(quantity))",
            name="quantity_bounded",
        ),
        CheckConstraint(
            "(estimated_cost_inr IS NULL OR estimated_cost_inr BETWEEN 0 AND 999999999999.999999) AND (actual_cost_inr IS NULL OR actual_cost_inr BETWEEN 0 AND 999999999999.999999)",
            name="cost_bounded",
        ),
        CheckConstraint(
            "category='ai_request' OR (estimated_cost_inr IS NULL AND actual_cost_inr IS NULL)",
            name="cost_category",
        ),
        Index("ix_usage_events_user_id", "user_id"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    operation_id: Mapped[UUID]
    provider: Mapped[str] = mapped_column(Text, server_default=text("'synthetic'"))
    category: Mapped[str] = mapped_column(Text)
    unit: Mapped[str] = mapped_column(Text)
    quantity: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    estimated_cost_inr: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    actual_cost_inr: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
