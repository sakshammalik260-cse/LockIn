"""FR-16 / FR-10: approved four-table 0015 planning persistence (Task 005.7A A2)."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from lockin_api.db.base import Base


class Availability(Base):
    __tablename__ = "availability"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday_valid"),
        CheckConstraint(
            "mod(start_minute,15)=0 AND mod(end_minute,15)=0 AND start_minute >= 0 AND start_minute < end_minute AND end_minute <= 1440",
            name="minutes_valid",
        ),
        CheckConstraint("revision >= 1", name="revision_positive"),
        Index("ix_availability_user_weekday", "user_id", "weekday", "start_minute"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    weekday: Mapped[int] = mapped_column(SmallInteger)
    start_minute: Mapped[int] = mapped_column(SmallInteger)
    end_minute: Mapped[int] = mapped_column(SmallInteger)
    revision: Mapped[int] = mapped_column(BigInteger)


class Commitment(Base):
    __tablename__ = "commitments"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('class','exam','rest','personal','deadline')", name="kind_valid"
        ),
        CheckConstraint(
            "(kind NOT IN ('class','exam','rest') OR is_fixed) AND (kind<>'deadline' OR (NOT is_fixed AND starts_at=ends_at)) AND (kind='deadline' OR (starts_at<ends_at AND ends_at-starts_at<=interval '14 days'))",
            name="span_valid",
        ),
        CheckConstraint(
            "isfinite(starts_at) AND isfinite(ends_at) AND char_length(title) BETWEEN 1 AND 200 AND title ~ '[^[:space:]]'",
            name="values_bounded",
        ),
        Index("ix_commitments_user_starts", "user_id", "starts_at"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    kind: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_fixed: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class PlanVersion(Base):
    __tablename__ = "plan_versions"
    __table_args__ = (
        UniqueConstraint("user_id", "version", name="uq_plan_versions_user_version"),
        UniqueConstraint("user_id", "command_id", name="uq_plan_versions_command"),
        CheckConstraint("state IN ('draft','active','superseded')", name="state_valid"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            "(state='draft' AND activated_at IS NULL AND superseded_at IS NULL) OR (state='active' AND activated_at IS NOT NULL AND superseded_at IS NULL) OR (state='superseded' AND activated_at IS NOT NULL AND superseded_at>=activated_at)",
            name="lifecycle_times",
        ),
        CheckConstraint(
            "input_hash ~ '^[0-9a-f]{64}$' AND scheduler_config_fingerprint ~ '^[0-9a-f]{64}$' AND command_fingerprint ~ '^[0-9a-f]{64}$'",
            name="hashes_valid",
        ),
        CheckConstraint(
            "jsonb_typeof(inputs)='object' AND octet_length(inputs::text)<=1048576 AND jsonb_typeof(scheduler_config)='object' AND octet_length(scheduler_config::text)<=8192 AND jsonb_typeof(backlog_reasons)='object' AND octet_length(backlog_reasons::text)<=262144",
            name="documents_bounded",
        ),
        CheckConstraint(
            "task_count BETWEEN 0 AND 896 AND cardinality(unscheduled_skill_ids)<=512 AND array_position(unscheduled_skill_ids,NULL) IS NULL",
            name="counts_bounded",
        ),
        CheckConstraint(
            "horizon_end>horizon_start AND horizon_end-horizon_start BETWEEN interval '7 days' AND interval '28 days' AND mod(extract(epoch FROM horizon_start),900)=0",
            name="horizon_valid",
        ),
        CheckConstraint(
            "char_length(reason) BETWEEN 1 AND 200 AND char_length(timezone) BETWEEN 1 AND 100",
            name="text_bounded",
        ),
        Index(
            "one_active_plan",
            "user_id",
            unique=True,
            postgresql_where=text("state='active'"),
        ),
        Index("ix_plan_versions_enrollment_id", "enrollment_id"),
        Index("ix_plan_versions_graph_id", "graph_id"),
        Index("ix_plan_versions_model_id", "model_id"),
        Index("ix_plan_versions_prior_plan_id", "prior_plan_id"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    enrollment_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.enrollments.id", ondelete="NO ACTION")
    )
    graph_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.graph_versions.id", ondelete="NO ACTION")
    )
    model_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.model_versions.id", ondelete="NO ACTION")
    )
    prior_plan_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.plan_versions.id", ondelete="NO ACTION")
    )
    version: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    input_hash: Mapped[str] = mapped_column(Text)
    unscheduled_skill_ids: Mapped[list[UUID]] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)), server_default=text("'{}'")
    )
    backlog_reasons: Mapped[dict[str, Any]] = mapped_column(JSONB)
    horizon_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    horizon_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    timezone: Mapped[str] = mapped_column(Text)
    scheduler_config: Mapped[dict[str, Any]] = mapped_column(JSONB)
    scheduler_config_fingerprint: Mapped[str] = mapped_column(Text)
    inputs: Mapped[dict[str, Any]] = mapped_column(JSONB)
    task_count: Mapped[int] = mapped_column(Integer)
    command_id: Mapped[UUID] = mapped_column()
    command_fingerprint: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PlanTask(Base):
    __tablename__ = "plan_tasks"
    __table_args__ = (
        UniqueConstraint("plan_id", "ordinal", name="uq_plan_tasks_plan_ordinal"),
        CheckConstraint(
            "kind IN ('revision','diagnostic','lesson','assessment')", name="kind_valid"
        ),
        CheckConstraint("state IN ('pending','done','skipped')", name="state_valid"),
        CheckConstraint(
            "starts_at<ends_at AND mod(extract(epoch FROM starts_at),900)=0 AND mod(extract(epoch FROM ends_at),900)=0",
            name="interval_aligned",
        ),
        CheckConstraint(
            "duration_minutes BETWEEN 15 AND 45 AND mod(duration_minutes,15)=0 AND ends_at-starts_at=make_interval(mins=>duration_minutes)",
            name="duration_valid",
        ),
        CheckConstraint(
            "(kind='revision')=(version_id IS NULL)", name="content_binding"
        ),
        CheckConstraint(
            "ordinal BETWEEN 1 AND 896 AND priority BETWEEN 0 AND 1",
            name="values_bounded",
        ),
        CheckConstraint(
            "(state='pending')=(state_changed_at IS NULL)", name="state_time"
        ),
        CheckConstraint(
            "char_length(reason) BETWEEN 1 AND 100 AND jsonb_typeof(provenance)='object' AND octet_length(provenance::text)<=8192",
            name="text_bounded",
        ),
        Index("ix_plan_tasks_plan_starts", "plan_id", "starts_at"),
        Index(
            "ix_plan_tasks_user_pending",
            "user_id",
            "starts_at",
            postgresql_where=text("state='pending'"),
        ),
        Index("ix_plan_tasks_skill_id", "skill_id"),
        Index("ix_plan_tasks_version_id", "version_id"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    plan_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.plan_versions.id", ondelete="NO ACTION")
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    skill_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.skills.id", ondelete="NO ACTION")
    )
    version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.content_versions.id", ondelete="NO ACTION")
    )
    ordinal: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(Text)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_minutes: Mapped[int] = mapped_column(SmallInteger)
    state: Mapped[str] = mapped_column(Text, server_default=text("'pending'"))
    priority: Mapped[Decimal] = mapped_column(Numeric(7, 6))
    reason: Mapped[str] = mapped_column(Text)
    provenance: Mapped[dict[str, Any]] = mapped_column(JSONB)
    state_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
