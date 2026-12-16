"""Learning-owned private specification persistence; no grading or learner data.

The coordinating workflow holds parent locks/savepoint and validates content kind,
references and revision. These narrow owner ports never commit or open Sessions.
"""

from uuid import UUID

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from lockin_api.catalog.governance_contracts import ScoringSpec, validate_scoring_spec
from lockin_api.learning.models import QuestionKey


def read_specification(session: Session, version_id: UUID) -> ScoringSpec | None:
    body = session.scalar(
        select(QuestionKey.scoring_spec).where(QuestionKey.version_id == version_id)
    )
    return validate_scoring_spec(body) if body is not None else None


def replace_specification(
    session: Session, version_id: UUID, spec: ScoringSpec | None
) -> None:
    session.execute(delete(QuestionKey).where(QuestionKey.version_id == version_id))
    if spec is not None:
        session.execute(
            insert(QuestionKey).values(
                version_id=version_id, scoring_spec=spec.model_dump(mode="json")
            )
        )
