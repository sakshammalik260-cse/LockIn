"""Private assessment persistence; original domain ownership retained."""

from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from lockin_api.db.base import Base


class QuestionKey(Base):
    __tablename__ = "question_keys"
    __table_args__ = (
        CheckConstraint("jsonb_typeof(scoring_spec)='object'", name="spec_object"),
    )
    version_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.content_versions.id", ondelete="NO ACTION"), primary_key=True
    )
    scoring_spec: Mapped[dict[str, Any]] = mapped_column(JSONB)
