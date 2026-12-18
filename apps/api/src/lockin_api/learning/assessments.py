"""Learning-owned assessment attempt persistence; no AI, grading keys or mastery.

Coordinating workflows hold actor/catalog/idempotency locks and pass caller-owned
transactions. Functions here never commit or open independent Sessions.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, func, insert, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from lockin_api.learning.assessment_contracts import (
    ALLOWED_ATTEMPT_STATUSES,
    ALLOWED_MODES,
    MAX_ATTEMPT_REVISION,
    AssessmentError,
    AttemptRecord,
    AttemptResultRecord,
    GradingResultEnvelope,
    QuestionOutcomeDTO,
    SubmissionEnvelope,
    decode_grading_result,
    decode_submission,
    encode_grading_result,
    encode_submission,
)
from lockin_api.learning.models import Attempt
from lockin_api.learning.scoring import ScoreSummary


def _owned_attempt(
    session: Session, user_id: UUID, attempt_id: UUID, *, lock: bool = False
) -> Attempt:
    query = (
        select(Attempt)
        .where(Attempt.id == attempt_id, Attempt.user_id == user_id)
        .execution_options(populate_existing=True)
    )
    row = session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise AssessmentError("attempt_not_found")
    return row


def _active_in_progress(
    session: Session, user_id: UUID, version_id: UUID
) -> Attempt | None:
    return session.scalar(
        select(Attempt)
        .where(
            Attempt.user_id == user_id,
            Attempt.version_id == version_id,
            Attempt.status == "in_progress",
        )
        .execution_options(populate_existing=True)
    )


def _create_attempt(
    session: Session,
    user_id: UUID,
    version_id: UUID,
    *,
    mode: str,
    content_fingerprint: str,
    content_review_revision: int,
    initial_envelope: SubmissionEnvelope | None = None,
) -> Attempt:
    if mode not in ALLOWED_MODES:
        raise AssessmentError("attempt_mode_invalid")
    envelope = (
        initial_envelope if initial_envelope is not None else SubmissionEnvelope()
    )
    encoded_answer = encode_submission(envelope)
    try:
        attempt_id = session.scalar(
            insert(Attempt)
            .values(
                user_id=user_id,
                version_id=version_id,
                mode=mode,
                status="in_progress",
                revision=1,
                content_fingerprint=content_fingerprint,
                content_review_revision=content_review_revision,
                answer=encoded_answer,
                hints_used=0,
                independent=(mode == "independent"),
            )
            .returning(Attempt.id)
        )
    except IntegrityError:
        raise AssessmentError("attempt_already_in_progress") from None
    assert attempt_id is not None
    return _owned_attempt(session, user_id, attempt_id)


def _check_revision(row: Attempt, expected_revision: int) -> None:
    if type(expected_revision) is not int or expected_revision != row.revision:
        raise AssessmentError("stale_revision")
    if row.revision >= MAX_ATTEMPT_REVISION:
        raise AssessmentError("revision_exhausted")


def _save_answers(
    session: Session,
    row: Attempt,
    *,
    expected_revision: int,
    envelope: SubmissionEnvelope,
) -> Attempt:
    if row.status != "in_progress":
        raise AssessmentError("attempt_not_editable")
    _check_revision(row, expected_revision)
    encoded_answer = encode_submission(envelope)
    updated_id = session.scalar(
        update(Attempt)
        .where(
            Attempt.id == row.id,
            Attempt.user_id == row.user_id,
            Attempt.revision == expected_revision,
            Attempt.status == "in_progress",
        )
        .values(
            revision=expected_revision + 1,
            answer=encoded_answer,
            updated_at=func.clock_timestamp(),
        )
        .returning(Attempt.id)
    )
    if updated_id is None:
        raise AssessmentError("stale_revision")
    return _owned_attempt(session, row.user_id, row.id)


def _record_hint(session: Session, row: Attempt, *, expected_revision: int) -> Attempt:
    if row.status != "in_progress":
        raise AssessmentError("attempt_not_editable")
    _check_revision(row, expected_revision)
    updated_id = session.scalar(
        update(Attempt)
        .where(
            Attempt.id == row.id,
            Attempt.user_id == row.user_id,
            Attempt.revision == expected_revision,
            Attempt.status == "in_progress",
        )
        .values(
            revision=expected_revision + 1,
            hints_used=row.hints_used + 1,
            independent=False,
            updated_at=func.clock_timestamp(),
        )
        .returning(Attempt.id)
    )
    if updated_id is None:
        raise AssessmentError("stale_revision")
    return _owned_attempt(session, row.user_id, row.id)


def _submit_attempt(
    session: Session,
    row: Attempt,
    *,
    expected_revision: int,
    envelope: SubmissionEnvelope | None = None,
) -> Attempt:
    if row.status != "in_progress":
        raise AssessmentError("attempt_already_submitted")
    _check_revision(row, expected_revision)
    final_answer = encode_submission(envelope) if envelope is not None else row.answer
    updated_id = session.scalar(
        update(Attempt)
        .where(
            Attempt.id == row.id,
            Attempt.user_id == row.user_id,
            Attempt.revision == expected_revision,
            Attempt.status == "in_progress",
        )
        .values(
            status="submitted",
            revision=expected_revision + 1,
            answer=final_answer,
            submitted_at=func.clock_timestamp(),
            updated_at=func.clock_timestamp(),
        )
        .returning(Attempt.id)
    )
    if updated_id is None:
        raise AssessmentError("stale_revision")
    return _owned_attempt(session, row.user_id, row.id)


def _cancel_attempt(
    session: Session, row: Attempt, *, expected_revision: int
) -> Attempt:
    if row.status != "in_progress":
        raise AssessmentError("attempt_not_cancellable")
    _check_revision(row, expected_revision)
    updated_id = session.scalar(
        update(Attempt)
        .where(
            Attempt.id == row.id,
            Attempt.user_id == row.user_id,
            Attempt.revision == expected_revision,
            Attempt.status == "in_progress",
        )
        .values(
            status="cancelled",
            revision=expected_revision + 1,
            cancelled_at=func.clock_timestamp(),
            updated_at=func.clock_timestamp(),
        )
        .returning(Attempt.id)
    )
    if updated_id is None:
        raise AssessmentError("stale_revision")
    return _owned_attempt(session, row.user_id, row.id)


def _grade_attempt(
    session: Session,
    row: Attempt,
    *,
    expected_revision: int,
    summary: ScoreSummary,
    result_envelope: GradingResultEnvelope,
) -> Attempt:
    if row.status == "graded":
        raise AssessmentError("attempt_already_graded")
    if row.status != "submitted":
        raise AssessmentError("attempt_not_submitted")
    _check_revision(row, expected_revision)
    encoded_result = encode_grading_result(result_envelope)
    updated_id = session.scalar(
        update(Attempt)
        .where(
            Attempt.id == row.id,
            Attempt.user_id == row.user_id,
            Attempt.revision == expected_revision,
            Attempt.status == "submitted",
        )
        .values(
            status="graded",
            revision=expected_revision + 1,
            earned_points=summary.earned_points,
            max_points=summary.max_points,
            score=summary.normalized_score,
            scoring_algorithm_version=summary.algorithm_version,
            grading_result=encoded_result,
            graded_at=func.clock_timestamp(),
            updated_at=func.clock_timestamp(),
        )
        .returning(Attempt.id)
    )
    if updated_id is None:
        raise AssessmentError("stale_revision")
    return _owned_attempt(session, row.user_id, row.id)


def _fail_attempt(session: Session, row: Attempt, *, expected_revision: int) -> Attempt:
    if row.status != "submitted":
        raise AssessmentError("attempt_not_submitted")
    _check_revision(row, expected_revision)
    updated_id = session.scalar(
        update(Attempt)
        .where(
            Attempt.id == row.id,
            Attempt.user_id == row.user_id,
            Attempt.revision == expected_revision,
            Attempt.status == "submitted",
        )
        .values(
            status="failed",
            revision=expected_revision + 1,
            updated_at=func.clock_timestamp(),
        )
        .returning(Attempt.id)
    )
    if updated_id is None:
        raise AssessmentError("stale_revision")
    return _owned_attempt(session, row.user_id, row.id)


def _list_attempts(
    session: Session,
    user_id: UUID,
    *,
    version_id: UUID | None = None,
    status: str | None = None,
    cursor: tuple[datetime, UUID] | None = None,
    limit: int = 20,
) -> tuple[list[Attempt], tuple[datetime, UUID] | None]:
    if type(limit) is not int or not 1 <= limit <= 100:
        raise AssessmentError("limit_invalid")
    if status is not None and status not in ALLOWED_ATTEMPT_STATUSES:
        raise AssessmentError("attempt_status_invalid")
    query = select(Attempt).where(Attempt.user_id == user_id)
    if version_id is not None:
        query = query.where(Attempt.version_id == version_id)
    if status is not None:
        query = query.where(Attempt.status == status)
    if cursor is not None:
        cursor_ts, cursor_id = cursor
        if not isinstance(cursor_ts, datetime) or type(cursor_id) is not UUID:
            raise AssessmentError("cursor_invalid")
        query = query.where(
            or_(
                Attempt.created_at < cursor_ts,
                and_(Attempt.created_at == cursor_ts, Attempt.id < cursor_id),
            )
        )
    rows = list(
        session.scalars(
            query.order_by(Attempt.created_at.desc(), Attempt.id.desc())
            .limit(limit + 1)
            .execution_options(populate_existing=True)
        )
    )
    shown = rows[:limit]
    next_cur = (
        (shown[-1].created_at, shown[-1].id) if len(rows) > limit and shown else None
    )
    return shown, next_cur


def _attempt_view(
    row: Attempt, *, content_kind: str, content_eligible: bool, replayed: bool = False
) -> AttemptRecord:
    envelope = decode_submission(row.answer)
    return AttemptRecord(
        id=row.id,
        user_id=row.user_id,
        version_id=row.version_id,
        content_kind=content_kind,
        mode=row.mode,
        status=row.status,
        revision=row.revision,
        content_fingerprint=row.content_fingerprint,
        content_review_revision=row.content_review_revision,
        hints_used=row.hints_used,
        independent=row.independent,
        answers=dict(envelope.answers),
        created_at=row.created_at,
        updated_at=row.updated_at,
        submitted_at=row.submitted_at,
        graded_at=row.graded_at,
        cancelled_at=row.cancelled_at,
        content_eligible=content_eligible,
        replayed=replayed,
    )


def _result_view(
    row: Attempt, *, content_eligible: bool, replayed: bool = False
) -> AttemptResultRecord:
    if (
        row.status != "graded"
        or row.grading_result is None
        or row.earned_points is None
        or row.max_points is None
        or row.scoring_algorithm_version is None
        or row.submitted_at is None
        or row.graded_at is None
    ):
        raise AssessmentError("attempt_not_graded")
    decoded = decode_grading_result(row.grading_result)
    outcomes = tuple(
        QuestionOutcomeDTO(
            question_id=item.question_id,
            answer_type=item.answer_type,
            is_correct=item.is_correct,
            unanswered=item.unanswered,
            earned_points=Decimal(item.earned_points),
            max_points=Decimal(item.max_points),
        )
        for item in decoded.question_outcomes
    )
    return AttemptResultRecord(
        attempt_id=row.id,
        user_id=row.user_id,
        version_id=row.version_id,
        mode=row.mode,
        status=row.status,
        revision=row.revision,
        content_fingerprint=row.content_fingerprint,
        content_review_revision=row.content_review_revision,
        hints_used=row.hints_used,
        independent=row.independent,
        scoring_algorithm_version=row.scoring_algorithm_version,
        earned_points=row.earned_points,
        max_points=row.max_points,
        normalized_score=row.score,
        unanswered_count=decoded.unanswered_count,
        correct_count=decoded.correct_count,
        question_count=decoded.question_count,
        question_outcomes=outcomes,
        objective_codes=decoded.objective_codes,
        skill_ids=tuple(UUID(s) for s in decoded.skill_ids),
        submitted_at=row.submitted_at,
        graded_at=row.graded_at,
        content_eligible=content_eligible,
        replayed=replayed,
    )
