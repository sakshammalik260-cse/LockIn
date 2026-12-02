"""FR-04: stable skills and immutable version-scoped prerequisite edges."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, func, text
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
