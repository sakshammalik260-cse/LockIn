"""FR-02/03: approved version-pinned private career persistence."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from lockin_api.db.base import Base


class Enrollment(Base):
    __tablename__ = "enrollments"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active','paused','completed','discontinued')",
            name="status_allowed",
        ),
        CheckConstraint("revision>=1", name="revision_positive"),
        CheckConstraint(
            "snapshot_schema_version=1 AND char_length(algorithm_version) BETWEEN 1 AND 100 AND char_length(ranking_version) BETWEEN 1 AND 100",
            name="versions_bounded",
        ),
        CheckConstraint(
            "input_fingerprint ~ '^[0-9a-f]{64}$'", name="fingerprint_valid"
        ),
        CheckConstraint(
            "jsonb_typeof(selected_optional_skill_ids)='array' AND jsonb_array_length(selected_optional_skill_ids)<=256",
            name="optionals_bounded",
        ),
        CheckConstraint(
            "coalesce(jsonb_typeof(roadmap_inputs)='object' AND roadmap_inputs->'schema_version'='1'::jsonb AND jsonb_typeof(roadmap_inputs->'inputs')='string' AND roadmap_inputs-ARRAY['schema_version','inputs']='{}'::jsonb AND octet_length(roadmap_inputs::text)<=33554432 AND input_fingerprint=encode(sha256(convert_to(roadmap_inputs->>'inputs','UTF8')),'hex'),false)",
            name="snapshot_bound",
        ),
        CheckConstraint(
            "(status='completed')=(completed_at IS NOT NULL) AND (status='discontinued')=(discontinued_at IS NOT NULL)",
            name="terminal_times",
        ),
        CheckConstraint(
            "updated_at>=started_at AND (completed_at IS NULL OR completed_at>=started_at) AND (discontinued_at IS NULL OR discontinued_at>=started_at)",
            name="time_order",
        ),
        Index(
            "one_open_enrollment",
            "user_id",
            unique=True,
            postgresql_where=text("status IN ('active','paused')"),
        ),
        Index("ix_enrollments_role_version_id", "role_version_id"),
        Index("ix_enrollments_graph_version_id", "graph_version_id"),
        Index("ix_enrollments_user_history", "user_id", "started_at", "id"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    role_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.role_versions.id", ondelete="NO ACTION")
    )
    graph_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.graph_versions.id", ondelete="NO ACTION")
    )
    status: Mapped[str] = mapped_column(Text, server_default=text("'active'"))
    revision: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    selected_optional_skill_ids: Mapped[list[str]] = mapped_column(JSONB)
    algorithm_version: Mapped[str] = mapped_column(Text)
    ranking_version: Mapped[str] = mapped_column(Text)
    input_fingerprint: Mapped[str] = mapped_column(Text)
    snapshot_schema_version: Mapped[int] = mapped_column(
        SmallInteger, server_default=text("1")
    )
    roadmap_inputs: Mapped[dict[str, Any]] = mapped_column(JSONB)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discontinued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CareerExploration(Base):
    __tablename__ = "career_explorations"
    __table_args__ = (
        CheckConstraint(
            "jsonb_typeof(answers)='object' AND octet_length(answers::text)<=8192 AND coalesce(answers->'schema_version'='1'::jsonb,false)",
            name="answers_bounded",
        ),
        CheckConstraint(
            "jsonb_typeof(recommendations)='object' AND octet_length(recommendations::text)<=33554432 AND coalesce(recommendations->'schema_version'='1'::jsonb,false)",
            name="recommendations_bounded",
        ),
        CheckConstraint(
            "char_length(algorithm_version) BETWEEN 1 AND 100", name="algorithm_bounded"
        ),
        Index("ix_career_explorations_user_history", "user_id", "created_at", "id"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    answers: Mapped[dict[str, Any]] = mapped_column(JSONB)
    recommendations: Mapped[dict[str, Any]] = mapped_column(JSONB)
    algorithm_version: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class SwitchPreview(Base):
    """FR-26: one immutable comparison, with a single guarded consumption."""

    __tablename__ = "switch_previews"
    __table_args__ = (
        CheckConstraint("input_hash ~ '^[0-9a-f]{64}$'", name="hash_valid"),
        CheckConstraint(
            "coalesce(jsonb_typeof(result)='object' AND result->'schema_version'='1'::jsonb "
            "AND jsonb_typeof(result->'inputs')='string' AND jsonb_typeof(result->'analysis')='object' "
            "AND result-ARRAY['schema_version','inputs','analysis']='{}'::jsonb "
            "AND octet_length(result::text)<=33554432 "
            "AND input_hash=encode(sha256(convert_to(result->>'inputs','UTF8')),'hex'),false)",
            name="result_bounded",
        ),
        CheckConstraint(
            "confirmed_at IS NULL OR (confirmed_at >= expires_at - interval '15 minutes' AND confirmed_at < expires_at)",
            name="confirmation_time",
        ),
        Index("ix_switch_previews_owner_expiry", "user_id", "expires_at", "id"),
        Index("ix_switch_previews_role_version_id", "role_version_id"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    role_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.role_versions.id", ondelete="NO ACTION")
    )
    input_hash: Mapped[str] = mapped_column(Text)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
