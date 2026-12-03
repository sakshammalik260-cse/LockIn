"""FR-01/NFR-01/03: private append-only consent ledger."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from lockin_api.db.base import Base


class Consent(Base):
    __tablename__ = "consents"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "purpose", "revision", name="uq_consents_user_purpose_revision"
        ),
        UniqueConstraint("user_id", "request_id", name="uq_consents_user_request"),
        CheckConstraint("revision > 0", name="revision_positive"),
        CheckConstraint("expected_revision >= 0", name="expected_revision_valid"),
        CheckConstraint(
            "NOT granted OR expected_revision IS NOT NULL", name="grant_precondition"
        ),
        CheckConstraint(
            "purpose IN ('ai_personalization','ai_learning_history','github_integration','voice_processing','peer_discovery','public_portfolio','institution_analytics','optional_communications')",
            name="purpose_allowed",
        ),
        CheckConstraint(
            "char_length(policy_version) BETWEEN 1 AND 64 AND policy_version ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$'",
            name="policy_version_bounded",
        ),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    purpose: Mapped[str] = mapped_column(Text(collation="C"))
    policy_version: Mapped[str] = mapped_column(Text(collation="C"))
    granted: Mapped[bool]
    revision: Mapped[int] = mapped_column(BigInteger)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    request_id: Mapped[UUID]
    expected_revision: Mapped[int | None] = mapped_column(BigInteger)
