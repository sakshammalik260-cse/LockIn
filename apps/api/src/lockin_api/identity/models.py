"""FR-01/NFR-01/03: identity-owned private tables; no public DTOs."""

from datetime import datetime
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


class AppUser(Base):
    __tablename__ = "app_users"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','active','suspended','deletion_pending','deleted')",
            name="status_allowed",
        ),
        CheckConstraint("auth_epoch >= 0", name="epoch_nonnegative"),
        CheckConstraint(
            "(status = 'deleted') = (deleted_at IS NOT NULL)", name="deleted_timestamp"
        ),
        CheckConstraint(
            "deleted_at IS NULL OR deleted_at >= created_at",
            name="deleted_after_created",
        ),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    status: Mapped[str] = mapped_column(Text, server_default=text("'pending'"))
    auth_epoch: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthIdentity(Base):
    __tablename__ = "auth_identities"
    __table_args__ = (
        CheckConstraint(
            "char_length(issuer) BETWEEN 1 AND 512 AND octet_length(issuer) <= 1024 AND issuer ~ '[^[:space:]]'",
            name="issuer_bounded",
        ),
        CheckConstraint(
            "char_length(subject) BETWEEN 1 AND 255 AND octet_length(subject) <= 512 AND subject ~ '[^[:space:]]'",
            name="subject_bounded",
        ),
        Index("ix_auth_identities_user_id", "user_id"),
    )
    issuer: Mapped[str] = mapped_column(Text(collation="C"), primary_key=True)
    subject: Mapped[str] = mapped_column(Text(collation="C"), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("lockin.app_users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Profile(Base):
    __tablename__ = "profiles"
    __table_args__ = (
        CheckConstraint(
            "char_length(display_name) BETWEEN 1 AND 100 AND display_name ~ '[^[:space:]]'",
            name="display_name_bounded",
        ),
        CheckConstraint(
            "char_length(timezone) BETWEEN 1 AND 100 AND timezone ~ '[^[:space:]]'",
            name="timezone_bounded",
        ),
        CheckConstraint(
            "char_length(locale) BETWEEN 2 AND 35 AND locale ~ '^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$'",
            name="locale_bounded",
        ),
        CheckConstraint("education_year BETWEEN 1 AND 4", name="education_year_range"),
        CheckConstraint("preferences = '{}'::jsonb", name="preferences_empty"),
        CheckConstraint(
            "availability_revision >= 0", name="availability_revision_nonnegative"
        ),
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="CASCADE"), primary_key=True
    )
    display_name: Mapped[str] = mapped_column(Text)
    timezone: Mapped[str] = mapped_column(Text, server_default=text("'Asia/Kolkata'"))
    locale: Mapped[str] = mapped_column(Text, server_default=text("'en'"))
    education_year: Mapped[int | None] = mapped_column(SmallInteger)
    adult_confirmed: Mapped[bool] = mapped_column(server_default=text("false"))
    preferences: Mapped[dict[str, object]] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb")
    )
    availability_revision: Mapped[int] = mapped_column(server_default=text("0"))


class UserRole(Base):
    __tablename__ = "user_roles"
    __table_args__ = (
        CheckConstraint(
            "role IN ('student','author','reviewer','admin','campus')",
            name="role_allowed",
        ),
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(Text, primary_key=True)
