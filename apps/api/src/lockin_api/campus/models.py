"""FR-04/25/28/NFR-01/03: campus-owned institution, membership and curriculum tables."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from lockin_api.db.base import Base


class Institution(Base):
    __tablename__ = "institutions"
    __table_args__ = (
        CheckConstraint(
            "char_length(name) BETWEEN 1 AND 200 AND name ~ '[^[:space:]]'",
            name="name_bounded",
        ),
        CheckConstraint(
            "char_length(slug) BETWEEN 1 AND 100 AND slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'",
            name="slug_canonical",
        ),
        CheckConstraint(
            "status IN ('active','suspended','retired')",
            name="status_allowed",
        ),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            "(status = 'retired') = (retired_at IS NOT NULL)",
            name="retired_timestamp",
        ),
        CheckConstraint(
            "retired_at IS NULL OR retired_at >= created_at",
            name="retired_after_created",
        ),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    name: Mapped[str] = mapped_column(Text)
    slug: Mapped[str] = mapped_column(Text(collation="C"), unique=True)
    status: Mapped[str] = mapped_column(Text, server_default=text("'active'"))
    version: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (
        CheckConstraint(
            "char_length(cohort) BETWEEN 1 AND 64 AND cohort ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$'",
            name="cohort_bounded",
        ),
        CheckConstraint(
            "membership_role IN ('student','coordinator')",
            name="role_allowed",
        ),
        CheckConstraint(
            "status IN ('pending','active','suspended','revoked')",
            name="status_allowed",
        ),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            "(status = 'revoked') = (revoked_at IS NOT NULL)",
            name="revoked_timestamp",
        ),
        CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= created_at",
            name="revoked_after_created",
        ),
        CheckConstraint(
            "activated_at IS NULL OR activated_at >= created_at",
            name="activated_after_created",
        ),
        CheckConstraint(
            "status <> 'active' OR activated_at IS NOT NULL",
            name="active_has_activated_at",
        ),
        Index(
            "uq_memberships_nonterminal_pair",
            "institution_id",
            "user_id",
            unique=True,
            postgresql_where=text("status IN ('pending','active','suspended')"),
        ),
        Index("ix_memberships_user_id", "user_id", "status"),
        Index(
            "ix_memberships_institution_cohort", "institution_id", "cohort", "status"
        ),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    institution_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.institutions.id", ondelete="NO ACTION")
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    cohort: Mapped[str] = mapped_column(Text(collation="C"))
    membership_role: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default=text("'pending'"))
    version: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CurriculumSubject(Base):
    """FR-25: one immutable version of a subject; ``lineage_id`` is its identity."""

    __tablename__ = "curriculum_subjects"
    __table_args__ = (
        UniqueConstraint(
            "lineage_id", "version", name="uq_curriculum_subjects_lineage_version"
        ),
        CheckConstraint(
            "(institution_id IS NULL)<>(user_id IS NULL)", name="one_owner"
        ),
        CheckConstraint(
            "char_length(title) BETWEEN 1 AND 200 AND title ~ '[^[:space:]]'",
            name="title_bounded",
        ),
        CheckConstraint("term BETWEEN 1 AND 8", name="term_bounded"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("skill_count BETWEEN 0 AND 64", name="skill_count_bounded"),
        CheckConstraint("(version = 1) = (lineage_id = id)", name="root_identity"),
        Index(
            "ix_curriculum_subjects_institution_lineage", "institution_id", "lineage_id"
        ),
        Index("ix_curriculum_subjects_user_lineage", "user_id", "lineage_id"),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    lineage_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.curriculum_subjects.id", ondelete="NO ACTION")
    )
    institution_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.institutions.id", ondelete="NO ACTION")
    )
    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    title: Mapped[str] = mapped_column(Text)
    term: Mapped[int] = mapped_column(SmallInteger)
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    skill_count: Mapped[int] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class SubjectSkill(Base):
    """FR-04: explicit association of a subject version with a canonical skill."""

    __tablename__ = "subject_skills"
    __table_args__ = (Index("ix_subject_skills_skill_id", "skill_id"),)
    subject_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.curriculum_subjects.id", ondelete="NO ACTION"),
        primary_key=True,
    )
    skill_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.skills.id", ondelete="NO ACTION"), primary_key=True
    )
