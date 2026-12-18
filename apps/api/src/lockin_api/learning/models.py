"""Private assessment persistence; original domain ownership retained."""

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
    Numeric,
    Text,
    UniqueConstraint,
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


class Attempt(Base):
    """FR-09/13/14: owned deterministic assessment attempt, never mastery."""

    __tablename__ = "attempts"
    __table_args__ = (
        UniqueConstraint(
            "id", "user_id", "version_id", name="uq_attempts_id_user_version"
        ),
        CheckConstraint(
            "mode IN ('practice','diagnostic','independent','revision')",
            name="mode_allowed",
        ),
        CheckConstraint(
            "status IN ('in_progress','submitted','graded','failed','cancelled')",
            name="status_allowed",
        ),
        CheckConstraint("revision >= 1", name="revision_positive"),
        CheckConstraint("hints_used >= 0", name="hints_nonnegative"),
        CheckConstraint(
            "content_review_revision >= 1", name="review_revision_positive"
        ),
        CheckConstraint(
            "content_fingerprint ~ '^[0-9a-f]{64}$'", name="fingerprint_valid"
        ),
        CheckConstraint(
            "jsonb_typeof(answer)='object' AND octet_length(answer::text)<=65536 AND coalesce(answer->'schema_version'='1'::jsonb,false)",
            name="answer_bounded",
        ),
        CheckConstraint(
            "NOT independent OR (mode='independent' AND hints_used=0)",
            name="independent_mode",
        ),
        CheckConstraint(
            "(earned_points IS NULL OR (earned_points >= 0 AND earned_points <= 999999.999999)) AND (max_points IS NULL OR (max_points >= 0 AND max_points <= 999999.999999)) AND (earned_points IS NULL OR max_points IS NULL OR earned_points <= max_points)",
            name="points_bounded",
        ),
        CheckConstraint(
            "score IS NULL OR (score >= 0 AND score <= 1)", name="score_bounded"
        ),
        CheckConstraint(
            "scoring_algorithm_version IS NULL OR (char_length(scoring_algorithm_version) BETWEEN 1 AND 64 AND scoring_algorithm_version !~ '[[:space:]]')",
            name="algorithm_bounded",
        ),
        CheckConstraint(
            "grading_result IS NULL OR (jsonb_typeof(grading_result)='object' AND octet_length(grading_result::text)<=65536 AND coalesce(grading_result->'schema_version'='1'::jsonb,false))",
            name="result_bounded",
        ),
        CheckConstraint(
            "(status='graded') = (graded_at IS NOT NULL AND earned_points IS NOT NULL AND max_points IS NOT NULL AND scoring_algorithm_version IS NOT NULL AND grading_result IS NOT NULL) AND ((status='graded' AND coalesce(max_points > 0, false)) = (score IS NOT NULL))",
            name="graded_consistency",
        ),
        CheckConstraint(
            "(status IN ('submitted','graded','failed')) = (submitted_at IS NOT NULL)",
            name="submitted_time",
        ),
        CheckConstraint(
            "(status='cancelled') = (cancelled_at IS NOT NULL)",
            name="cancelled_time",
        ),
        CheckConstraint(
            "updated_at>=created_at AND (submitted_at IS NULL OR submitted_at>=created_at) AND (graded_at IS NULL OR graded_at>=submitted_at) AND (cancelled_at IS NULL OR cancelled_at>=created_at)",
            name="time_order",
        ),
        Index("ix_attempts_user_time", "user_id", "created_at", "id"),
        Index("ix_attempts_version_id", "version_id"),
        Index(
            "uq_attempts_user_version_in_progress",
            "user_id",
            "version_id",
            unique=True,
            postgresql_where=text("status='in_progress'"),
        ),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    version_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.content_versions.id", ondelete="NO ACTION")
    )
    mode: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'in_progress'"))
    revision: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    content_fingerprint: Mapped[str] = mapped_column(Text)
    content_review_revision: Mapped[int] = mapped_column(BigInteger)
    answer: Mapped[dict[str, Any]] = mapped_column(JSONB)
    hints_used: Mapped[int] = mapped_column(server_default=text("0"))
    independent: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    earned_points: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    max_points: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    score: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    scoring_algorithm_version: Mapped[str | None] = mapped_column(Text)
    grading_result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    graded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
