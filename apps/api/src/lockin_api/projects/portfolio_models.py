"""FR-27/NFR-01/03: projects-owned portfolio artifacts and share links."""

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
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from lockin_api.db.base import Base


class PortfolioArtifact(Base):
    __tablename__ = "portfolio_artifacts"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_portfolio_artifacts_id_user"),
        UniqueConstraint(
            "user_id", "command_id", name="uq_portfolio_artifacts_user_command"
        ),
        CheckConstraint(
            "char_length(title) BETWEEN 1 AND 200 AND title ~ '[^[:space:]]'",
            name="title_bounded",
        ),
        CheckConstraint(
            "char_length(description) BETWEEN 1 AND 2000 AND description ~ '[^[:space:]]'",
            name="description_bounded",
        ),
        CheckConstraint(
            "NOT (evidence_id IS NOT NULL AND (project_artifact_id IS NOT NULL OR project_enrollment_id IS NOT NULL))",
            name="source_disjoint",
        ),
        CheckConstraint(
            "(github_snapshot IS NULL AND (provenance IN ('self_reported','reviewed','assessed'))) OR github_snapshot IS NOT NULL",
            name="provenance_allowed",
        ),
        CheckConstraint(
            "(github_snapshot IS NULL AND (verification_basis IN ('self_reported_only','project_enrollment_unverified','synthetic_rubric_approved','synthetic_rubric_pending_or_rejected','accepted_quiz_evidence'))) OR github_snapshot IS NOT NULL",
            name="verification_allowed",
        ),
        CheckConstraint(
            "(github_snapshot IS NULL AND ((provenance = 'assessed' AND verification_basis = 'accepted_quiz_evidence' AND evidence_id IS NOT NULL) OR (provenance = 'reviewed' AND verification_basis = 'synthetic_rubric_approved' AND project_artifact_id IS NOT NULL AND evidence_id IS NULL) OR (provenance = 'self_reported' AND verification_basis IN ('self_reported_only','project_enrollment_unverified','synthetic_rubric_pending_or_rejected') AND evidence_id IS NULL))) OR github_snapshot IS NOT NULL",
            name="provenance_basis",
        ),
        CheckConstraint(
            "visibility IN ('private','shared')", name="visibility_allowed"
        ),
        CheckConstraint(
            "publication_intent IN ('private','share_requested')",
            name="intent_allowed",
        ),
        CheckConstraint("state IN ('active','archived')", name="state_allowed"),
        CheckConstraint(
            "(state = 'archived') = (archived_at IS NOT NULL)", name="archived_time"
        ),
        CheckConstraint("revision >= 1", name="revision_positive"),
        CheckConstraint(
            "command_fingerprint ~ '^[0-9a-f]{64}$' AND (pinned_content_fingerprint IS NULL OR pinned_content_fingerprint ~ '^[0-9a-f]{64}$')",
            name="fingerprints_valid",
        ),
        CheckConstraint(
            "(pinned_content_version_id IS NULL) = (pinned_content_fingerprint IS NULL)",
            name="pin_pair",
        ),
        CheckConstraint(
            "updated_at >= created_at AND (archived_at IS NULL OR archived_at >= created_at)",
            name="time_order",
        ),
        CheckConstraint(
            """github_snapshot IS NULL OR (jsonb_typeof(github_snapshot)='object'
        AND octet_length(lockin.mastery_canonical(github_snapshot))<=16384
        AND evidence_id IS NULL AND project_artifact_id IS NULL AND project_enrollment_id IS NULL
        AND pinned_content_version_id IS NULL AND pinned_content_fingerprint IS NULL
        AND provenance='external_metadata' AND verification_basis='synthetic_github_observation'
        AND visibility='private' AND publication_intent='private')""",
            name="github_private",
        ),
        Index("ix_portfolio_artifacts_user_history", "user_id", "created_at", "id"),
        Index("ix_portfolio_artifacts_evidence_id", "evidence_id"),
        Index("ix_portfolio_artifacts_project_artifact_id", "project_artifact_id"),
        Index("ix_portfolio_artifacts_project_enrollment_id", "project_enrollment_id"),
        Index(
            "ix_portfolio_artifacts_pinned_content_version_id",
            "pinned_content_version_id",
        ),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    github_snapshot: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True)
    )
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    evidence_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.evidence_events.id", ondelete="NO ACTION")
    )
    project_artifact_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.project_artifacts.id", ondelete="NO ACTION")
    )
    project_enrollment_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.project_enrollments.id", ondelete="NO ACTION")
    )
    pinned_content_version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.content_versions.id", ondelete="NO ACTION")
    )
    pinned_content_fingerprint: Mapped[str | None] = mapped_column(Text)
    provenance: Mapped[str] = mapped_column(Text)
    verification_basis: Mapped[str] = mapped_column(Text)
    visibility: Mapped[str] = mapped_column(Text, server_default=text("'private'"))
    publication_intent: Mapped[str] = mapped_column(
        Text, server_default=text("'private'")
    )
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
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ShareLink(Base):
    __tablename__ = "share_links"
    __table_args__ = (
        ForeignKeyConstraint(
            ["artifact_id", "user_id"],
            [
                "lockin.portfolio_artifacts.id",
                "lockin.portfolio_artifacts.user_id",
            ],
            name="fk_share_links_artifact_owner",
            ondelete="NO ACTION",
        ),
        UniqueConstraint("token_hash", name="uq_share_links_token_hash"),
        UniqueConstraint("user_id", "command_id", name="uq_share_links_user_command"),
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="token_hash_valid"),
        CheckConstraint(
            "command_fingerprint ~ '^[0-9a-f]{64}$'",
            name="command_fingerprint_valid",
        ),
        CheckConstraint("consent_revision >= 1", name="consent_revision_positive"),
        CheckConstraint(
            "char_length(consent_policy_version) BETWEEN 1 AND 64 AND consent_policy_version ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$'",
            name="consent_policy_valid",
        ),
        CheckConstraint(
            "expires_at > created_at AND (revoked_at IS NULL OR revoked_at >= created_at)",
            name="time_order",
        ),
        Index("ix_share_links_artifact_history", "artifact_id", "created_at", "id"),
        Index("ix_share_links_user_id", "user_id"),
        Index("ix_share_links_consent_event_id", "consent_event_id"),
        Index("ix_share_links_expires_at", "expires_at"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    artifact_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.portfolio_artifacts.id", ondelete="NO ACTION")
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    token_hash: Mapped[str] = mapped_column(Text)
    consent_event_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.consents.id", ondelete="NO ACTION")
    )
    consent_revision: Mapped[int] = mapped_column(BigInteger)
    consent_policy_version: Mapped[str] = mapped_column(Text(collation="C"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    command_id: Mapped[UUID] = mapped_column()
    command_fingerprint: Mapped[str] = mapped_column(Text)
