"""Private assessment persistence; original domain ownership retained."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from lockin_api.db.base import Base


class QuestionKey(Base):
    __tablename__ = "question_keys"
    __table_args__ = (
        CheckConstraint("jsonb_typeof(scoring_spec)='object'", name="spec_object"),
    )
    version_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.content_versions.id", ondelete="NO ACTION"), primary_key=True
    )
    scoring_spec: Mapped[dict[str, Any]] = mapped_column(JSONB)


class LessonProgress(Base):
    __tablename__ = "lesson_progress"
    __table_args__ = (
        CheckConstraint("status IN ('started','completed')", name="status_allowed"),
        CheckConstraint("revision>=1 AND activity_count>=1", name="counters_positive"),
        CheckConstraint(
            "(status='completed')=(completed_at IS NOT NULL)", name="completion_time"
        ),
        CheckConstraint(
            "updated_at>=first_activity_at AND (completed_at IS NULL OR completed_at>=first_activity_at)",
            name="time_order",
        ),
        CheckConstraint(
            "jsonb_typeof(progress_state)='object' AND octet_length(progress_state::text)<=65536 AND coalesce(progress_state->'schema_version'='1'::jsonb,false)",
            name="state_bounded",
        ),
        Index("ix_lesson_progress_version_id", "version_id"),
        Index("ix_lesson_progress_resume", "user_id", "updated_at", "version_id"),
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION"), primary_key=True
    )
    version_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.content_versions.id", ondelete="NO ACTION"), primary_key=True
    )
    status: Mapped[str] = mapped_column(Text, server_default=text("'started'"))
    revision: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    progress_state: Mapped[dict[str, Any]] = mapped_column(JSONB)
    first_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activity_count: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
