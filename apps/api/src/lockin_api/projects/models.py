"""FR-18/NFR-01/03: project enrollments and immutable deliverable artifacts."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from lockin_api.db.base import Base


class ProjectEnrollment(Base):
    __tablename__ = "project_enrollments"
    __table_args__ = (
        UniqueConstraint(
            "id",
            "user_id",
            "version_id",
            name="uq_project_enrollments_id_user_version",
        ),
        UniqueConstraint(
            "user_id", "command_id", name="uq_project_enrollments_user_command"
        ),
        CheckConstraint(
            "state IN ('active','completed','cancelled')", name="state_allowed"
        ),
        CheckConstraint(
            "revision >= 1 AND content_review_revision >= 1", name="revision_positive"
        ),
        CheckConstraint(
            "content_fingerprint ~ '^[0-9a-f]{64}$' AND command_fingerprint ~ '^[0-9a-f]{64}$' AND (rubric_fingerprint IS NULL OR rubric_fingerprint ~ '^[0-9a-f]{64}$')",
            name="fingerprints_valid",
        ),
        CheckConstraint(
            "career_enrollment_id IS NULL OR role_version_id IS NOT NULL",
            name="career_role_pair",
        ),
        CheckConstraint(
            "(state = 'completed') = (completed_at IS NOT NULL) AND (state = 'cancelled') = (cancelled_at IS NOT NULL)",
            name="terminal_times",
        ),
        CheckConstraint(
            "updated_at >= created_at AND (completed_at IS NULL OR completed_at >= created_at) AND (cancelled_at IS NULL OR cancelled_at >= created_at)",
            name="time_order",
        ),
        Index(
            "uq_project_enrollments_active_item",
            "user_id",
            "content_item_id",
            unique=True,
            postgresql_where=text("state = 'active'"),
        ),
        Index("ix_project_enrollments_user_history", "user_id", "created_at", "id"),
        Index("ix_project_enrollments_version_id", "version_id"),
        Index("ix_project_enrollments_content_item_id", "content_item_id"),
        Index("ix_project_enrollments_career_enrollment_id", "career_enrollment_id"),
        Index("ix_project_enrollments_role_version_id", "role_version_id"),
        Index("ix_project_enrollments_graph_version_id", "graph_version_id"),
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
    content_item_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.content_items.id", ondelete="NO ACTION")
    )
    content_fingerprint: Mapped[str] = mapped_column(Text)
    content_review_revision: Mapped[int] = mapped_column(BigInteger)
    career_enrollment_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.enrollments.id", ondelete="NO ACTION")
    )
    role_version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.role_versions.id", ondelete="NO ACTION")
    )
    graph_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.graph_versions.id", ondelete="NO ACTION")
    )
    rubric_fingerprint: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default=text("'active'"))
    revision: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    command_id: Mapped[UUID] = mapped_column()
    command_fingerprint: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProjectArtifact(Base):
    __tablename__ = "project_artifacts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["enrollment_id", "user_id", "version_id"],
            [
                "lockin.project_enrollments.id",
                "lockin.project_enrollments.user_id",
                "lockin.project_enrollments.version_id",
            ],
            name="fk_project_artifacts_enrollment_owner",
            ondelete="NO ACTION",
        ),
        UniqueConstraint(
            "enrollment_id",
            "milestone_key",
            "submission_ordinal",
            name="uq_project_artifacts_enrollment_milestone_ordinal",
        ),
        UniqueConstraint(
            "user_id", "command_id", name="uq_project_artifacts_user_command"
        ),
        CheckConstraint(
            "milestone_key ~ '^[a-z][a-z0-9_-]{0,63}$'", name="milestone_key_valid"
        ),
        CheckConstraint("submission_ordinal >= 1", name="ordinal_positive"),
        CheckConstraint(
            "object_key IS NOT NULL OR external_url IS NOT NULL OR deliverable_summary IS NOT NULL",
            name="deliverable_present",
        ),
        CheckConstraint(
            r"object_key IS NULL OR (char_length(object_key) BETWEEN 1 AND 512 AND object_key ~ '^projects/[0-9a-f-]+/[0-9a-f-]+/[a-z][a-z0-9_-]{0,63}/[A-Za-z0-9._-]+$' AND object_key !~ '\.\.')",
            name="object_key_bounded",
        ),
        CheckConstraint(
            "external_url IS NULL OR (char_length(external_url) BETWEEN 1 AND 2048 AND external_url ~ '^https://[^[:space:]]+$' AND external_url !~ '^https://[^/]*@')",
            name="external_url_bounded",
        ),
        CheckConstraint(
            "deliverable_summary IS NULL OR (char_length(deliverable_summary) BETWEEN 1 AND 2000 AND deliverable_summary ~ '[^[:space:]]')",
            name="summary_bounded",
        ),
        CheckConstraint(
            "content_fingerprint ~ '^[0-9a-f]{64}$' AND command_fingerprint ~ '^[0-9a-f]{64}$' AND (rubric_fingerprint IS NULL OR rubric_fingerprint ~ '^[0-9a-f]{64}$')",
            name="fingerprints_valid",
        ),
        CheckConstraint(
            "review_state IN ('pending','approved','rejected')",
            name="review_state_allowed",
        ),
        CheckConstraint(
            "(review_state = 'pending' AND revision = 1 AND review IS NULL AND reviewer_id IS NULL AND reviewed_at IS NULL AND rubric_fingerprint IS NULL) OR (review_state IN ('approved','rejected') AND revision = 2 AND review IS NOT NULL AND reviewer_id IS NOT NULL AND reviewed_at IS NOT NULL AND rubric_fingerprint IS NOT NULL AND reviewed_at >= submitted_at AND reviewer_id <> user_id)",
            name="review_consistency",
        ),
        CheckConstraint(
            "review IS NULL OR (jsonb_typeof(review) = 'object' AND octet_length(review::text) <= 16384)",
            name="review_bounded",
        ),
        Index(
            "ix_project_artifacts_enrollment_submitted",
            "enrollment_id",
            "submitted_at",
            "id",
        ),
        Index("ix_project_artifacts_user_id", "user_id"),
        Index("ix_project_artifacts_version_id", "version_id"),
        Index("ix_project_artifacts_reviewer_id", "reviewer_id"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    enrollment_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.project_enrollments.id", ondelete="NO ACTION")
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    version_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.content_versions.id", ondelete="NO ACTION")
    )
    milestone_key: Mapped[str] = mapped_column(Text)
    submission_ordinal: Mapped[int] = mapped_column(Integer)
    object_key: Mapped[str | None] = mapped_column(Text)
    external_url: Mapped[str | None] = mapped_column(Text)
    deliverable_summary: Mapped[str | None] = mapped_column(Text)
    content_fingerprint: Mapped[str] = mapped_column(Text)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    review_state: Mapped[str] = mapped_column(Text, server_default=text("'pending'"))
    revision: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    review: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    rubric_fingerprint: Mapped[str | None] = mapped_column(Text)
    reviewer_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    command_id: Mapped[UUID] = mapped_column()
    command_fingerprint: Mapped[str] = mapped_column(Text)
