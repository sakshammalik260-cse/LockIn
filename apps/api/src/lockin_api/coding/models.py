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
    ForeignKeyConstraint,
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


class JudgeCase(Base):
    __tablename__ = "judge_cases"
    __table_args__ = (
        UniqueConstraint("version_id", "ordinal"),
        CheckConstraint("ordinal BETWEEN 0 AND 63", name="ordinal_bounded"),
        CheckConstraint(
            "octet_length(input) <= 32768 AND octet_length(expected_output) <= 32768",
            name="payload_bounded",
        ),
        CheckConstraint(
            "weight BETWEEN 0.000001 AND 999999.999999", name="weight_bounded"
        ),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    version_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.content_versions.id", ondelete="NO ACTION")
    )
    ordinal: Mapped[int] = mapped_column()
    is_public: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    input: Mapped[str] = mapped_column(Text)
    expected_output: Mapped[str] = mapped_column(Text)
    weight: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default=text("1"))


class CodeRun(Base):
    """FR-08/09: coding-owned run metadata; sandbox execution deferred."""

    __tablename__ = "code_runs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["attempt_id", "user_id", "version_id"],
            [
                "lockin.attempts.id",
                "lockin.attempts.user_id",
                "lockin.attempts.version_id",
            ],
            ondelete="NO ACTION",
            name="fk_code_runs_attempt_owner",
        ),
        CheckConstraint("mode IN ('custom','sample','submit')", name="mode_allowed"),
        CheckConstraint(
            "language IN ('python','java','cpp','javascript')",
            name="language_allowed",
        ),
        CheckConstraint(
            "char_length(source_key) BETWEEN 1 AND 512 AND source_key !~ '[[:space:]]'",
            name="source_key_bounded",
        ),
        CheckConstraint("source_sha256 ~ '^[0-9a-f]{64}$'", name="source_sha256_valid"),
        CheckConstraint(
            "source_bytes BETWEEN 1 AND 65536", name="source_bytes_bounded"
        ),
        CheckConstraint(
            "content_fingerprint ~ '^[0-9a-f]{64}$'", name="fingerprint_valid"
        ),
        CheckConstraint(
            "state IN ('queued','running','succeeded','failed','cancelled')",
            name="state_allowed",
        ),
        CheckConstraint("revision >= 1", name="revision_positive"),
        CheckConstraint(
            "verdict IS NULL OR (char_length(verdict) BETWEEN 1 AND 64 AND verdict !~ '[[:space:]]')",
            name="verdict_bounded",
        ),
        CheckConstraint(
            "public_result IS NULL OR (jsonb_typeof(public_result)='object' AND octet_length(public_result::text)<=65536 AND coalesce(public_result->'schema_version'='1'::jsonb,false))",
            name="result_bounded",
        ),
        CheckConstraint(
            "(mode='submit') = (attempt_id IS NOT NULL)", name="submit_requires_attempt"
        ),
        CheckConstraint(
            "(state IN ('succeeded','failed','cancelled')) = (completed_at IS NOT NULL AND verdict IS NOT NULL)",
            name="terminal_state",
        ),
        CheckConstraint(
            "updated_at>=created_at AND (completed_at IS NULL OR completed_at>=created_at)",
            name="time_order",
        ),
        Index("ix_code_runs_user_time", "user_id", "created_at", "id"),
        Index("ix_code_runs_version_id", "version_id"),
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
    attempt_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.attempts.id", ondelete="NO ACTION"), unique=True
    )
    job_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.jobs.id", ondelete="NO ACTION"), unique=True
    )
    mode: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(Text)
    source_key: Mapped[str] = mapped_column(Text)
    source_sha256: Mapped[str] = mapped_column(Text)
    source_bytes: Mapped[int] = mapped_column()
    content_fingerprint: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default=text("'queued'"))
    revision: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    verdict: Mapped[str | None] = mapped_column(Text)
    public_result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
