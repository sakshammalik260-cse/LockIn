"""FR-09/13: approved 0013 intelligence-owned persistence, no runtime grants."""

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
    Identity,
    Index,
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


class ModelVersion(Base):
    __tablename__ = "model_versions"
    __table_args__ = (
        UniqueConstraint("family", "version"),
        CheckConstraint("family='bkt'", name="family_allowed"),
        CheckConstraint(
            "version ~ '^[a-z0-9][a-z0-9._-]{0,99}$'", name="version_bounded"
        ),
        CheckConstraint(
            "config_fingerprint ~ '^[0-9a-f]{64}$'", name="fingerprint_valid"
        ),
        CheckConstraint(
            "jsonb_typeof(config)='object' AND octet_length(config::text)<=8192",
            name="config_bounded",
        ),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    family: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB)
    config_fingerprint: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class EvidenceEvent(Base):
    __tablename__ = "evidence_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["attempt_id", "user_id", "content_version_id"],
            [
                "lockin.attempts.id",
                "lockin.attempts.user_id",
                "lockin.attempts.version_id",
            ],
            name="fk_evidence_events_attempt_owner",
            ondelete="NO ACTION",
        ),
        UniqueConstraint("user_id", "skill_id", "source_type", "source_id"),
        UniqueConstraint("event_seq"),
        CheckConstraint(
            "source_type='assessment' AND source_id=attempt_id",
            name="assessment_source",
        ),
        CheckConstraint(
            "question_id='main' AND evidence_schema_version=1", name="schema_version"
        ),
        CheckConstraint("event_seq>0", name="sequence_positive"),
        CheckConstraint(
            "jsonb_typeof(provenance)='object' AND octet_length(provenance::text)<=16384",
            name="provenance_bounded",
        ),
        Index(
            "one_independent_item",
            "user_id",
            "skill_id",
            "item_id",
            unique=True,
            postgresql_where=text("independent"),
        ),
        Index("evidence_replay", "user_id", "skill_id", "occurred_at", "event_seq"),
        Index("ix_evidence_events_attempt_id", "attempt_id"),
        Index("ix_evidence_events_skill_id", "skill_id"),
        Index("ix_evidence_events_content_version_id", "content_version_id"),
        Index("ix_evidence_events_item_id", "item_id"),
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
    attempt_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.attempts.id", ondelete="NO ACTION")
    )
    source_type: Mapped[str] = mapped_column(Text, server_default=text("'assessment'"))
    source_id: Mapped[UUID] = mapped_column()
    item_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.content_items.id", ondelete="NO ACTION")
    )
    content_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.content_versions.id", ondelete="NO ACTION")
    )
    question_id: Mapped[str] = mapped_column(Text, server_default=text("'main'"))
    correct: Mapped[bool] = mapped_column(Boolean)
    independent: Mapped[bool] = mapped_column(Boolean)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    event_seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    evidence_schema_version: Mapped[int] = mapped_column(
        SmallInteger, server_default=text("1")
    )
    provenance: Mapped[dict[str, Any]] = mapped_column(JSONB)


class SkillEstimate(Base):
    __tablename__ = "skill_estimates"
    __table_args__ = (
        CheckConstraint(
            "probability IS NULL OR (probability>=0 AND probability<=1)",
            name="probability_bounded",
        ),
        CheckConstraint(
            "evidence_count>=0 AND distinct_items>=0 AND distinct_items<=evidence_count",
            name="counts_bounded",
        ),
        CheckConstraint("revision>=1 AND last_event_seq>=0", name="revision_positive"),
        CheckConstraint(
            "evidence_fingerprint ~ '^[0-9a-f]{64}$'", name="fingerprint_valid"
        ),
        CheckConstraint(
            "(evidence_count=0 AND probability IS NULL AND distinct_items=0 AND last_event_seq=0 AND last_evidence_id IS NULL AND last_evidence_at IS NULL) OR (evidence_count>0 AND probability IS NOT NULL AND last_event_seq>0 AND last_evidence_id IS NOT NULL AND last_evidence_at IS NOT NULL)",
            name="checkpoint_consistent",
        ),
        Index("ix_skill_estimates_skill_id", "skill_id"),
        Index("ix_skill_estimates_model_id", "model_id"),
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION"), primary_key=True
    )
    skill_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.skills.id", ondelete="NO ACTION"), primary_key=True
    )
    model_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.model_versions.id", ondelete="NO ACTION"), primary_key=True
    )
    probability: Mapped[Decimal | None] = mapped_column(Numeric(19, 18))
    evidence_count: Mapped[int] = mapped_column(server_default=text("0"))
    distinct_items: Mapped[int] = mapped_column(server_default=text("0"))
    last_event_seq: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    last_evidence_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.evidence_events.id", ondelete="NO ACTION")
    )
    last_evidence_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    evidence_fingerprint: Mapped[str] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
