"""FR-23/NFR-01/03: career-owned versioned resume drafts and immutable snapshots."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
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


class ResumeDraft(Base):
    __tablename__ = "resume_drafts"
    __table_args__ = (
        UniqueConstraint(
            "lineage_id", "version", name="uq_resume_drafts_lineage_version"
        ),
        UniqueConstraint("user_id", "command_id", name="uq_resume_drafts_user_command"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("(version = 1) = (lineage_id = id)", name="root_identity"),
        CheckConstraint("state IN ('draft','finalized')", name="state_allowed"),
        CheckConstraint(
            "(state = 'finalized') = (finalized_at IS NOT NULL)",
            name="finalized_time",
        ),
        CheckConstraint("revision >= 1", name="revision_positive"),
        CheckConstraint(
            "char_length(title) BETWEEN 1 AND 200 AND title ~ '[^[:space:]]'",
            name="title_bounded",
        ),
        CheckConstraint(
            "template_id = 'structured-factual-v1'", name="template_allowed"
        ),
        CheckConstraint(
            "algorithm_version = 'resume-generate-factual-v1'",
            name="algorithm_allowed",
        ),
        CheckConstraint(
            "(role_version_id IS NULL) = (graph_version_id IS NULL)",
            name="role_graph_pair",
        ),
        CheckConstraint(
            "body_fingerprint ~ '^[0-9a-f]{64}$' AND command_fingerprint ~ '^[0-9a-f]{64}$'",
            name="fingerprints_valid",
        ),
        CheckConstraint(
            "jsonb_typeof(body) = 'object' AND octet_length(lockin.mastery_canonical(body)) <= 131072",
            name="body_bounded",
        ),
        CheckConstraint(
            "updated_at >= created_at AND (finalized_at IS NULL OR finalized_at >= created_at)",
            name="time_order",
        ),
        Index("ix_resume_drafts_user_history", "user_id", "updated_at", "id"),
        Index("ix_resume_drafts_role_version_id", "role_version_id"),
        Index("ix_resume_drafts_graph_version_id", "graph_version_id"),
        Index("ix_resume_drafts_model_id", "model_id"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    lineage_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.resume_drafts.id", ondelete="NO ACTION")
    )
    version: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(Text, server_default=text("'draft'"))
    title: Mapped[str] = mapped_column(Text)
    role_version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.role_versions.id", ondelete="NO ACTION")
    )
    graph_version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.graph_versions.id", ondelete="NO ACTION")
    )
    model_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.model_versions.id", ondelete="NO ACTION")
    )
    template_id: Mapped[str] = mapped_column(Text)
    algorithm_version: Mapped[str] = mapped_column(Text)
    body: Mapped[dict[str, Any]] = mapped_column(JSONB)
    body_fingerprint: Mapped[str] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    command_id: Mapped[UUID] = mapped_column()
    command_fingerprint: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
