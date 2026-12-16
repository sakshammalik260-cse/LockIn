"""Private assessment persistence; original domain ownership retained."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from lockin_api.db.base import Base


class JudgeCase(Base):
    __tablename__ = "judge_cases"
    __table_args__ = (
        UniqueConstraint("version_id", "ordinal"),
        CheckConstraint("ordinal BETWEEN 0 AND 63", name="ordinal_bounded"),
        CheckConstraint(
            "octet_length(input) <= 32768 AND octet_length(expected_output) <= 32768",
            name="payload_bounded",
        ),
        CheckConstraint(
            "weight BETWEEN 0.000001 AND 999999.999999", name="weight_bounded"
        ),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    version_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.content_versions.id", ondelete="NO ACTION")
    )
    ordinal: Mapped[int] = mapped_column()
    is_public: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    input: Mapped[str] = mapped_column(Text)
    expected_output: Mapped[str] = mapped_column(Text)
    weight: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default=text("1"))
