"""FR-14/15: R1-R6 approved three-table 0014 persistence."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from lockin_api.db.base import Base


class RevisionState(Base):
    __tablename__ = "revision_states"
    __table_args__ = (
        CheckConstraint("interval_days BETWEEN 1 AND 30", name="interval_bounded"),
        CheckConstraint("revision BETWEEN 1 AND 1000", name="revision_bounded"),
        CheckConstraint(
            "review_count>=0 AND successful_reviews>=0 AND unsuccessful_reviews>=0 AND review_count=successful_reviews+unsuccessful_reviews AND (last_review_at IS NULL)=(review_count=0)",
            name="counts_consistent",
        ),
        CheckConstraint(
            "configuration_schema_version=1 AND algorithm_version='revision-doubling-v1'",
            name="algorithm_allowed",
        ),
        CheckConstraint(
            "jsonb_typeof(configuration)='object' AND octet_length(configuration::text)<=8192 AND configuration_fingerprint ~ '^[0-9a-f]{64}$'",
            name="config_bounded",
        ),
        Index("revision_due", "user_id", "due_at", "skill_id"),
        Index("ix_revision_states_skill_id", "skill_id"),
        Index("ix_revision_states_last_event_id", "last_event_id"),
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION"), primary_key=True
    )
    skill_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.skills.id", ondelete="NO ACTION"), primary_key=True
    )
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    interval_days: Mapped[int] = mapped_column(Integer)
    last_event_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.evidence_events.id", ondelete="NO ACTION")
    )
    algorithm_version: Mapped[str] = mapped_column(Text)
    configuration_schema_version: Mapped[int] = mapped_column(SmallInteger)
    configuration: Mapped[dict[str, Any]] = mapped_column(JSONB)
    configuration_fingerprint: Mapped[str] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(BigInteger)
    initialized_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    last_review_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_count: Mapped[int] = mapped_column(BigInteger)
    successful_reviews: Mapped[int] = mapped_column(BigInteger)
    unsuccessful_reviews: Mapped[int] = mapped_column(BigInteger)


class RevisionHistory(Base):
    __tablename__ = "revision_history"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "skill_id"],
            ["lockin.revision_states.user_id", "lockin.revision_states.skill_id"],
            ondelete="NO ACTION",
        ),
        UniqueConstraint(
            "user_id",
            "skill_id",
            "revision",
            name="uq_revision_history_schedule_revision",
        ),
        UniqueConstraint("user_id", "command_id", name="uq_revision_history_command"),
        CheckConstraint("revision BETWEEN 1 AND 1000", name="revision_bounded"),
        CheckConstraint(
            "kind IN ('initialize','review','reschedule') AND (kind='review')=(correct IS NOT NULL) AND (kind='reschedule')=(evidence_event_id IS NULL) AND (kind='initialize')=(previous_state IS NULL)",
            name="kind_valid",
        ),
        CheckConstraint(
            "algorithm_version='revision-doubling-v1' AND configuration_schema_version=1",
            name="algorithm_allowed",
        ),
        CheckConstraint(
            "jsonb_typeof(configuration)='object' AND octet_length(configuration::text)<=8192 AND configuration_fingerprint ~ '^[0-9a-f]{64}$' AND command_fingerprint ~ '^[0-9a-f]{64}$'",
            name="config_bounded",
        ),
        CheckConstraint(
            "jsonb_typeof(resulting_state)='object' AND octet_length(resulting_state::text)<=8192 AND (previous_state IS NULL OR (jsonb_typeof(previous_state)='object' AND octet_length(previous_state::text)<=8192))",
            name="snapshots_bounded",
        ),
        Index(
            "revision_consumed_evidence",
            "evidence_event_id",
            unique=True,
            postgresql_where=text("evidence_event_id IS NOT NULL"),
        ),
        Index("revision_history_time", "user_id", "effective_at", "id"),
        Index("ix_revision_history_skill_id", "skill_id"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    skill_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.skills.id", ondelete="NO ACTION")
    )
    revision: Mapped[int] = mapped_column(BigInteger)
    command_id: Mapped[UUID] = mapped_column()
    command_fingerprint: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    evidence_event_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.evidence_events.id", ondelete="NO ACTION")
    )
    correct: Mapped[bool | None] = mapped_column(Boolean)
    effective_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    algorithm_version: Mapped[str] = mapped_column(Text)
    configuration_schema_version: Mapped[int] = mapped_column(SmallInteger)
    configuration: Mapped[dict[str, Any]] = mapped_column(JSONB)
    configuration_fingerprint: Mapped[str] = mapped_column(Text)
    previous_state: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    resulting_state: Mapped[dict[str, Any]] = mapped_column(JSONB)


class WeeklyReport(Base):
    __tablename__ = "weekly_reports"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "week_start", "revision", name="uq_weekly_reports_week_revision"
        ),
        UniqueConstraint("user_id", "command_id", name="uq_weekly_reports_command"),
        CheckConstraint(
            "revision>=1 AND extract(isodow FROM week_start)=1",
            name="revision_week_valid",
        ),
        CheckConstraint("score IS NULL AND model_id IS NULL", name="facts_only"),
        CheckConstraint(
            "window_start<window_end AND as_of<=created_at AND report_algorithm_version='revision-weekly-facts-v1'",
            name="window_valid",
        ),
        CheckConstraint(
            "char_length(timezone) BETWEEN 1 AND 100", name="timezone_bounded"
        ),
        CheckConstraint(
            "jsonb_typeof(configuration)='object' AND octet_length(configuration::text)<=8192 AND configuration_fingerprint ~ '^[0-9a-f]{64}$' AND command_fingerprint ~ '^[0-9a-f]{64}$'",
            name="config_bounded",
        ),
        CheckConstraint(
            "jsonb_typeof(breakdown)='object' AND octet_length(breakdown::text)<=1048576",
            name="breakdown_bounded",
        ),
        Index("ix_weekly_reports_model_id", "model_id"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    week_start: Mapped[date] = mapped_column(Date)
    model_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.model_versions.id", ondelete="NO ACTION")
    )
    revision: Mapped[int] = mapped_column(BigInteger)
    breakdown: Mapped[dict[str, Any]] = mapped_column(JSONB)
    score: Mapped[Decimal | None] = mapped_column(Numeric)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    timezone: Mapped[str] = mapped_column(Text)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    report_algorithm_version: Mapped[str] = mapped_column(Text)
    configuration: Mapped[dict[str, Any]] = mapped_column(JSONB)
    configuration_fingerprint: Mapped[str] = mapped_column(Text)
    command_id: Mapped[UUID] = mapped_column()
    command_fingerprint: Mapped[str] = mapped_column(Text)
