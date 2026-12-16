"""FR-04: stable skills and immutable version-scoped prerequisite edges."""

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
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from lockin_api.db.base import Base


class Skill(Base):
    __tablename__ = "skills"
    __table_args__ = (
        CheckConstraint(
            "char_length(slug) BETWEEN 1 AND 100 AND slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'",
            name="slug_canonical",
        ),
        CheckConstraint(
            "char_length(title) BETWEEN 1 AND 200 AND title ~ '[^[:space:]]'",
            name="title_bounded",
        ),
        CheckConstraint(
            "char_length(description) <= 10000", name="description_bounded"
        ),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    slug: Mapped[str] = mapped_column(Text, unique=True)
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, server_default=text("''"))


class GraphVersion(Base):
    __tablename__ = "graph_versions"
    __table_args__ = (
        CheckConstraint("version > 0", name="version_positive"),
        CheckConstraint(
            "state IN ('draft','published','retired')", name="state_allowed"
        ),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    version: Mapped[int] = mapped_column(unique=True)
    state: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), type_=DateTime(timezone=True)
    )


class SkillEdge(Base):
    __tablename__ = "skill_edges"
    __table_args__ = (
        CheckConstraint("prerequisite_id <> skill_id", name="not_self"),
        Index("ix_skill_edges_graph_target", "graph_id", "skill_id", "prerequisite_id"),
        Index("ix_skill_edges_prerequisite_id", "prerequisite_id"),
        Index("ix_skill_edges_skill_id", "skill_id"),
    )
    graph_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.graph_versions.id"), primary_key=True
    )
    prerequisite_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.skills.id"), primary_key=True
    )
    skill_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.skills.id"), primary_key=True
    )


class CareerRole(Base):
    """FR-03: immutable reusable career identity, never a student choice."""

    __tablename__ = "career_roles"
    __table_args__ = (
        CheckConstraint(
            "char_length(slug) BETWEEN 1 AND 100 AND slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'",
            name="slug_canonical",
        ),
        CheckConstraint(
            "char_length(title) BETWEEN 1 AND 200 AND title ~ '[^[:space:]]'",
            name="title_bounded",
        ),
        CheckConstraint(
            "char_length(description) <= 10000", name="description_bounded"
        ),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    slug: Mapped[str] = mapped_column(Text(collation="C"), unique=True)
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, server_default=text("''"))


class RoleVersion(Base):
    """FR-03/04: semantic release and separate optimistic command revision."""

    __tablename__ = "role_versions"
    __table_args__ = (
        UniqueConstraint("role_id", "version"),
        CheckConstraint("version > 0", name="version_positive"),
        CheckConstraint("revision >= 1", name="revision_positive"),
        CheckConstraint(
            "state IN ('draft','published','retired')", name="state_allowed"
        ),
        CheckConstraint(
            "(state='draft' AND published_at IS NULL AND retired_at IS NULL) OR (state='published' AND published_at IS NOT NULL AND retired_at IS NULL) OR (state='retired' AND published_at IS NOT NULL AND retired_at IS NOT NULL)",
            name="lifecycle_timestamps",
        ),
        CheckConstraint(
            "published_at IS NULL OR published_at >= created_at",
            name="published_after_created",
        ),
        CheckConstraint(
            "retired_at IS NULL OR retired_at >= published_at",
            name="retired_after_published",
        ),
        Index(
            "uq_role_versions_published",
            "role_id",
            unique=True,
            postgresql_where=text("state='published'"),
        ),
        Index("ix_role_versions_graph_id", "graph_id"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    role_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.career_roles.id", ondelete="NO ACTION")
    )
    graph_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.graph_versions.id", ondelete="NO ACTION")
    )
    version: Mapped[int] = mapped_column()
    state: Mapped[str] = mapped_column(Text, server_default=text("'draft'"))
    revision: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RoleRequirement(Base):
    """FR-03/19: desired targets are catalog data, not observed proficiency."""

    __tablename__ = "role_requirements"
    __table_args__ = (
        CheckConstraint(
            "weight BETWEEN 0.000001 AND 999999.999999", name="weight_bounded"
        ),
        CheckConstraint("target BETWEEN 0.000001 AND 1", name="target_bounded"),
        CheckConstraint("semester BETWEEN 1 AND 8", name="semester_bounded"),
        CheckConstraint("effort_minutes > 0", name="effort_positive"),
        Index("ix_role_requirements_skill_id", "skill_id"),
    )
    role_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.role_versions.id", ondelete="NO ACTION"), primary_key=True
    )
    skill_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.skills.id", ondelete="NO ACTION"), primary_key=True
    )
    weight: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    target: Mapped[Decimal] = mapped_column(Numeric(7, 6))
    semester: Mapped[int] = mapped_column(SmallInteger)
    effort_minutes: Mapped[int] = mapped_column()
    is_required: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class ContentItem(Base):
    """FR-05/06/17: stable content identity; no publication in this slice."""

    __tablename__ = "content_items"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('lesson','video','visualizer','quiz','problem','paper','project','interview')",
            name="kind_allowed",
        ),
        CheckConstraint(
            "char_length(slug) BETWEEN 1 AND 100 AND slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'",
            name="slug_canonical",
        ),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    kind: Mapped[str] = mapped_column(Text)
    slug: Mapped[str] = mapped_column(Text(collation="C"), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ContentVersion(Base):
    """Semantic releases are distinct from optimistic draft revisions."""

    __tablename__ = "content_versions"
    __table_args__ = (
        UniqueConstraint("item_id", "version"),
        CheckConstraint("version > 0", name="version_positive"),
        CheckConstraint("revision >= 1", name="revision_positive"),
        CheckConstraint(
            "state IN ('draft','review','approved','published','retired')",
            name="state_allowed",
        ),
        CheckConstraint(
            "(state='draft' AND review_revision IS NULL AND review_fingerprint IS NULL) OR (state<>'draft' AND review_revision IS NOT NULL AND review_fingerprint IS NOT NULL AND review_revision BETWEEN 1 AND revision AND review_fingerprint ~ '^[0-9a-f]{64}$')",
            name="review_binding",
        ),
        CheckConstraint(
            "char_length(title) BETWEEN 1 AND 200 AND title ~ '[^[:space:]]'",
            name="title_bounded",
        ),
        CheckConstraint(
            "char_length(license) BETWEEN 1 AND 200 AND license ~ '[^[:space:]]'",
            name="license_bounded",
        ),
        CheckConstraint(
            "source_url IS NULL OR (char_length(source_url) BETWEEN 1 AND 2048 AND source_url ~ '^https://[^[:space:]]+$')",
            name="source_url_bounded",
        ),
        CheckConstraint("jsonb_typeof(body) = 'object'", name="body_object"),
        Index("content_lookup", "item_id", "state"),
        Index(
            "one_published_content",
            "item_id",
            unique=True,
            postgresql_where=text("state='published'"),
        ),
        Index("ix_content_versions_author_id", "author_id"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    item_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.content_items.id", ondelete="NO ACTION")
    )
    version: Mapped[int] = mapped_column()
    revision: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    title: Mapped[str] = mapped_column(Text)
    review_revision: Mapped[int | None] = mapped_column(BigInteger)
    review_fingerprint: Mapped[str | None] = mapped_column(Text)
    body: Mapped[dict[str, Any]] = mapped_column(JSONB)
    source_url: Mapped[str | None] = mapped_column(Text)
    license: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default=text("'draft'"))
    author_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ContentSkill(Base):
    """Taught skill tags are independent from prerequisite gates and mastery."""

    __tablename__ = "content_skills"
    __table_args__ = (
        CheckConstraint(
            "weight BETWEEN 0.000001 AND 999999.999999", name="weight_bounded"
        ),
        Index("ix_content_skills_skill_id", "skill_id"),
    )
    content_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.content_versions.id", ondelete="NO ACTION"), primary_key=True
    )
    skill_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.skills.id", ondelete="NO ACTION"), primary_key=True
    )
    weight: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default=text("1"))


class ContentReview(Base):
    """FR-29/NFR-09: append-only decision on an exact submission/material hash."""

    __tablename__ = "content_reviews"
    __table_args__ = (
        UniqueConstraint("version_id", "content_revision"),
        CheckConstraint("content_revision > 0", name="revision_positive"),
        CheckConstraint("fingerprint ~ '^[0-9a-f]{64}$'", name="fingerprint_valid"),
        CheckConstraint("decision IN ('approve','reject')", name="decision_allowed"),
        CheckConstraint("char_length(notes) <= 10000", name="notes_bounded"),
        Index("ix_content_reviews_reviewer_id", "reviewer_id"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    version_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.content_versions.id", ondelete="NO ACTION")
    )
    reviewer_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="SET NULL")
    )
    content_revision: Mapped[int] = mapped_column(BigInteger)
    fingerprint: Mapped[str] = mapped_column(Text)
    decision: Mapped[str] = mapped_column(Text)
    notes: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Asset(Base):
    __tablename__ = "assets"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('image','diagram','document','video_reference','attachment')",
            name="kind_allowed",
        ),
        CheckConstraint(
            "char_length(object_key) BETWEEN 1 AND 512", name="object_key_bounded"
        ),
        CheckConstraint(
            "char_length(mime_type) BETWEEN 1 AND 100", name="mime_bounded"
        ),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="checksum_valid"),
        CheckConstraint(
            "char_length(license) BETWEEN 1 AND 200 AND license ~ '[^[:space:]]'",
            name="license_bounded",
        ),
        CheckConstraint(
            "source_identifier IS NULL OR char_length(source_identifier) BETWEEN 1 AND 200",
            name="source_identifier_bounded",
        ),
        CheckConstraint(
            "source_url IS NULL OR (char_length(source_url) BETWEEN 1 AND 2048 AND source_url ~ '^https://[^[:space:]]+$')",
            name="source_url_bounded",
        ),
        Index("ix_assets_version_id", "version_id"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    version_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.content_versions.id", ondelete="NO ACTION")
    )
    kind: Mapped[str] = mapped_column(Text)
    object_key: Mapped[str] = mapped_column(Text, unique=True)
    mime_type: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(Text)
    license: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    source_identifier: Mapped[str | None] = mapped_column(Text)
