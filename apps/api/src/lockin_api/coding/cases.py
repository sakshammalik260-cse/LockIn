"""Coding-owned deterministic judge metadata; no code execution or runner.

The coordinating workflow holds parent locks/savepoint and validates kind/revision.
"""

from uuid import UUID

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from lockin_api.catalog.governance_contracts import CaseSpec, validate_cases
from lockin_api.coding.models import JudgeCase


def read_cases(session: Session, version_id: UUID) -> tuple[CaseSpec, ...]:
    rows = list(
        session.scalars(
            select(JudgeCase)
            .where(JudgeCase.version_id == version_id)
            .order_by(JudgeCase.ordinal)
            .limit(65)
        )
    )
    if not rows:
        return ()
    return validate_cases(
        tuple(
            CaseSpec(
                ordinal=row.ordinal,
                is_public=row.is_public,
                input=row.input,
                expected_output=row.expected_output,
                weight=row.weight,
            )
            for row in rows
        )
    )


def replace_cases(
    session: Session, version_id: UUID, cases: tuple[CaseSpec, ...]
) -> None:
    session.execute(delete(JudgeCase).where(JudgeCase.version_id == version_id))
    if cases:
        session.execute(
            insert(JudgeCase),
            [
                {"version_id": version_id, **case.model_dump(mode="python")}
                for case in cases
            ],
        )
