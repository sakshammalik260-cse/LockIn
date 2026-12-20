"""FR-08/09/13/14: transactional deterministic assessment and code-run boundary.

Reuses StudentScope actor/catalog locking from student_learning. No public routes,
LLM grading, untrusted code execution or mastery projection writes.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_validator
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from lockin_api.application.workflows.student_learning import (
    StudentScope,
    _availability,
    _require,
)
from lockin_api.catalog.content_payloads import (
    AssessmentPayload,
    ContentError,
    validate_payload,
)
from lockin_api.catalog.governance_contracts import AnswerSpec
from lockin_api.catalog.models import ContentItem, ContentSkill, ContentVersion
from lockin_api.coding import cases as coding_cases
from lockin_api.coding import runs as code_runs
from lockin_api.learning import assessments, progress
from lockin_api.learning.assessment_contracts import (
    ALLOWED_CODE_LANGUAGES,
    ALLOWED_CODE_MODES,
    ALLOWED_MODES,
    MAX_ATTEMPT_REVISION,
    AnswerInput,
    AssessmentError,
    AttemptHistoryPage,
    AttemptRecord,
    AttemptResultRecord,
    CodeRunRecord,
    FeedbackRecord,
    GradingResultEnvelope,
    MasteryHandoffRecord,
    StoredQuestionOutcome,
    SubmissionEnvelope,
    decode_submission,
    encode_submission,
    parse_answer_input,
    validate_source_metadata,
)
from lockin_api.learning.scoring import (
    rule_from_answer_spec,
    score_assessment,
    validate_submission_against_spec,
)
from lockin_api.learning.specifications import read_specification
from lockin_api.operations import service as ops
from lockin_api.operations.contracts import (
    OperationContract,
    OperationsError,
    StrictPayload,
    SyntheticEvent,
    identifier,
)


class AssessmentCommand(StrictPayload):
    action: Literal[
        "start",
        "save_answers",
        "hint",
        "submit",
        "submit_and_grade",
        "grade",
        "cancel",
        "create_run",
        "cancel_run",
    ]
    expected_revision: Annotated[int, Field(strict=True, ge=0, le=MAX_ATTEMPT_REVISION)]
    mode: str | None = None
    answer_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None
    language: str | None = None
    source_key: Annotated[str, Field(min_length=1, max_length=512)] | None = None
    source_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None
    source_bytes: Annotated[int, Field(strict=True, ge=1, le=65536)] | None = None
    attempt_id: UUID | None = None

    @model_validator(mode="after")
    def validate_shape(self) -> AssessmentCommand:
        if self.action == "start":
            if self.mode not in ALLOWED_MODES or self.expected_revision != 0:
                raise ValueError("start_invalid")
        elif self.action == "create_run" and (
            self.mode not in ALLOWED_CODE_MODES
            or self.language not in ALLOWED_CODE_LANGUAGES
            or self.source_key is None
            or self.source_sha256 is None
            or self.source_bytes is None
            or self.expected_revision != 0
        ):
            raise ValueError("create_run_invalid")
        return self


ASSESSMENT_OPERATIONS = (OperationContract("assessment.command", AssessmentCommand),)


@dataclass(frozen=True, slots=True)
class _ValidatedQuizContext:
    version: ContentVersion
    item: ContentItem
    payload: AssessmentPayload
    spec: AnswerSpec
    objective_codes: tuple[str, ...]
    skill_ids: tuple[UUID, ...]
    fingerprint: str


def _submission_hash(envelope: SubmissionEnvelope) -> str:
    canonical = json.dumps(
        encode_submission(envelope),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _begin(scope: StudentScope, key: str, request: AssessmentCommand):
    return ops.begin_idempotent_operation(
        _require(scope),
        scope.actor.user_id,
        "assessment.command",
        key,
        request,
        user_id=scope.actor.user_id,
        catalogue=ASSESSMENT_OPERATIONS,
    )


@contextmanager
def _mutation(session: Session) -> Iterator[None]:
    try:
        with ops.command(session):
            yield
    except OperationsError as error:
        raise AssessmentError(error.code) from None
    except ContentError as error:
        raise AssessmentError(str(error)) from None


def _content_row(
    session: Session, version_id: UUID
) -> tuple[ContentVersion, ContentItem]:
    pair = session.execute(
        select(ContentVersion, ContentItem)
        .join(ContentItem, ContentItem.id == ContentVersion.item_id)
        .where(ContentVersion.id == version_id)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if pair is None:
        raise AssessmentError("content_not_found")
    return pair[0], pair[1]


def _require_eligible(
    scope: StudentScope, version_id: UUID
) -> tuple[ContentVersion, ContentItem, str]:
    session = _require(scope)
    if version_id not in scope._prepared:
        raise AssessmentError("content_not_prepared")
    if not _availability(session, (version_id,)).get(version_id, False):
        raise AssessmentError("content_ineligible")
    version, item = _content_row(session, version_id)
    if item.kind not in {"quiz", "problem"}:
        raise AssessmentError("content_kind_not_assessment")
    if version.review_revision is None or version.review_fingerprint is None:
        raise AssessmentError("content_ineligible")
    fp = session.scalar(
        text("SELECT lockin.content_fingerprint(:vid)"), {"vid": version_id}
    )
    if fp != version.review_fingerprint:
        raise AssessmentError("content_fingerprint_mismatch")
    return version, item, fp


def _load_quiz_context(
    session: Session, version_id: UUID, *, expected_fingerprint: str | None = None
) -> _ValidatedQuizContext:
    version, item = _content_row(session, version_id)
    if item.kind != "quiz":
        raise AssessmentError("content_not_quiz")
    fp = session.scalar(
        text("SELECT lockin.content_fingerprint(:vid)"), {"vid": version_id}
    )
    if expected_fingerprint is not None and fp != expected_fingerprint:
        raise AssessmentError("content_fingerprint_mismatch")
    if fp is None:
        raise AssessmentError("content_not_found")
    try:
        parsed = validate_payload(item.kind, version.body)
    except ContentError:
        raise AssessmentError("assessment_payload_invalid") from None
    assert isinstance(parsed, AssessmentPayload)
    spec = read_specification(session, version_id)
    if not isinstance(spec, AnswerSpec):
        raise AssessmentError("scoring_spec_missing")
    skill_ids = tuple(
        session.scalars(
            select(ContentSkill.skill_id)
            .where(ContentSkill.content_version_id == version_id)
            .order_by(ContentSkill.skill_id)
            .limit(65)
        )
    )
    objective_codes = tuple(obj.code for obj in parsed.objectives)
    return _ValidatedQuizContext(
        version=version,
        item=item,
        payload=parsed,
        spec=spec,
        objective_codes=objective_codes,
        skill_ids=skill_ids,
        fingerprint=fp,
    )


def _sync_quiz_progress_completion(scope: StudentScope, version_id: UUID) -> None:
    """Atomically record quiz completion activity without fabricating mastery."""
    session = _require(scope)
    if not _availability(session, (version_id,)).get(version_id, False):
        return
    _, item = _content_row(session, version_id)
    if item.kind != "quiz":
        return
    parsed = validate_payload(
        item.kind,
        session.scalar(
            select(ContentVersion.body).where(ContentVersion.id == version_id)
        )
        or {},
    )
    existing = progress._owned(session, scope.actor.user_id, version_id, lock=True)
    expected_rev = existing.revision if existing is not None else 0
    _, first_completion = progress._apply(
        session,
        scope.actor.user_id,
        version_id,
        item.kind,
        parsed,
        "complete",
        expected_rev,
    )
    if first_completion:
        ops.append_outbox_event(
            session,
            "learning.resource.completed",
            SyntheticEvent(
                schema_version=1, operation_id=version_id, outcome="succeeded"
            ),
            user_id=scope.actor.user_id,
            aggregate_id=version_id,
        )


def _perform_grading(
    scope: StudentScope,
    attempt_row,
    *,
    expected_revision: int,
) -> AttemptResultRecord:
    session = _require(scope)
    ctx = _load_quiz_context(
        session,
        attempt_row.version_id,
        expected_fingerprint=attempt_row.content_fingerprint,
    )
    submission = decode_submission(attempt_row.answer)
    validate_submission_against_spec(ctx.spec, submission)
    rule = rule_from_answer_spec(ctx.spec, submission.answers.get(ctx.spec.question_id))
    summary = score_assessment((rule,), submission)
    result_envelope = GradingResultEnvelope(
        schema_version=1,
        algorithm_version=summary.algorithm_version,
        question_outcomes=tuple(
            StoredQuestionOutcome(
                question_id=o.question_id,
                answer_type=o.answer_type,
                is_correct=o.is_correct,
                unanswered=o.unanswered,
                earned_points=str(o.earned_points),
                max_points=str(o.max_points),
            )
            for o in summary.question_outcomes
        ),
        earned_points=str(summary.earned_points),
        max_points=str(summary.max_points),
        normalized_score=(
            str(summary.normalized_score)
            if summary.normalized_score is not None
            else None
        ),
        unanswered_count=summary.unanswered_count,
        correct_count=summary.correct_count,
        question_count=summary.question_count,
        objective_codes=ctx.objective_codes,
        skill_ids=tuple(str(sid) for sid in ctx.skill_ids),
        content_fingerprint=attempt_row.content_fingerprint,
        content_review_revision=attempt_row.content_review_revision,
    )
    graded = assessments._grade_attempt(
        session,
        attempt_row,
        expected_revision=expected_revision,
        summary=summary,
        result_envelope=result_envelope,
    )
    _sync_quiz_progress_completion(scope, graded.version_id)
    ops.append_outbox_event(
        session,
        "assessment.attempt.graded",
        SyntheticEvent(schema_version=1, operation_id=graded.id, outcome="succeeded"),
        user_id=scope.actor.user_id,
        aggregate_id=graded.id,
    )
    eligible = _availability(session, (graded.version_id,)).get(
        graded.version_id, False
    )
    return assessments._result_view(graded, content_eligible=eligible)


def _coerce_submission(
    answers: dict[str, AnswerInput | dict[str, object]],
) -> SubmissionEnvelope:
    if not isinstance(answers, dict):
        raise AssessmentError("answer_malformed")
    parsed: dict[str, AnswerInput] = {}
    for key in sorted(answers):
        parsed[key] = parse_answer_input(answers[key])
    try:
        return SubmissionEnvelope(schema_version=1, answers=parsed)
    except (ValueError, TypeError):
        raise AssessmentError("question_identifier_invalid") from None


def start_assessment(
    scope: StudentScope,
    version_id: UUID,
    *,
    mode: str = "practice",
    key: str,
) -> AttemptRecord:
    session = _require(scope)
    identifier(version_id)
    if mode not in ALLOWED_MODES:
        raise AssessmentError("attempt_mode_invalid")
    request = AssessmentCommand(
        schema_version=1,
        operation_id=version_id,
        action="start",
        expected_revision=0,
        mode=mode,
    )
    try:
        with _mutation(session):
            operation = _begin(scope, key, request)
            if operation.replay:
                assert operation.result_ref is not None
                existing = assessments._owned_attempt(
                    session, scope.actor.user_id, operation.result_ref
                )
                _, item = _content_row(session, existing.version_id)
                return assessments._attempt_view(
                    existing,
                    content_kind=item.kind,
                    content_eligible=_availability(session, (existing.version_id,)).get(
                        existing.version_id, False
                    ),
                    replayed=True,
                )
            version, item, fp = _require_eligible(scope, version_id)
            assert version.review_revision is not None
            if item.kind == "quiz":
                if not isinstance(read_specification(session, version_id), AnswerSpec):
                    raise AssessmentError("scoring_spec_missing")
            elif not coding_cases.read_cases(session, version_id):
                raise AssessmentError("judge_cases_missing")
            created = assessments._create_attempt(
                session,
                scope.actor.user_id,
                version_id,
                mode=mode,
                content_fingerprint=fp,
                content_review_revision=version.review_revision,
            )
            ops.complete_idempotent_operation(session, operation, created.id)
            return assessments._attempt_view(
                created, content_kind=item.kind, content_eligible=True
            )
    except OperationsError as error:
        raise AssessmentError(error.code) from None
    except SQLAlchemyError:
        raise AssessmentError("persistence_conflict") from None


def get_assessment_attempt(scope: StudentScope, attempt_id: UUID) -> AttemptRecord:
    session = _require(scope)
    identifier(attempt_id)
    row = assessments._owned_attempt(session, scope.actor.user_id, attempt_id)
    _, item = _content_row(session, row.version_id)
    eligible = _availability(session, (row.version_id,)).get(row.version_id, False)
    return assessments._attempt_view(
        row, content_kind=item.kind, content_eligible=eligible
    )


def save_assessment_answers(
    scope: StudentScope,
    attempt_id: UUID,
    answers: dict[str, AnswerInput | dict[str, object]],
    *,
    expected_revision: int,
    key: str,
) -> AttemptRecord:
    session = _require(scope)
    identifier(attempt_id)
    envelope = _coerce_submission(answers)
    request = AssessmentCommand(
        schema_version=1,
        operation_id=attempt_id,
        action="save_answers",
        expected_revision=expected_revision,
        answer_sha256=_submission_hash(envelope),
    )
    try:
        with _mutation(session):
            operation = _begin(scope, key, request)
            if operation.replay:
                existing = assessments._owned_attempt(
                    session, scope.actor.user_id, attempt_id
                )
                _, item = _content_row(session, existing.version_id)
                return assessments._attempt_view(
                    existing,
                    content_kind=item.kind,
                    content_eligible=_availability(session, (existing.version_id,)).get(
                        existing.version_id, False
                    ),
                    replayed=True,
                )
            row = assessments._owned_attempt(
                session, scope.actor.user_id, attempt_id, lock=True
            )
            version, item, fp = _require_eligible(scope, row.version_id)
            if (
                fp != row.content_fingerprint
                or version.review_revision != row.content_review_revision
            ):
                raise AssessmentError("attempt_content_pin_mismatch")
            if item.kind != "quiz":
                raise AssessmentError("quiz_answers_only")
            ctx = _load_quiz_context(
                session, row.version_id, expected_fingerprint=row.content_fingerprint
            )
            validate_submission_against_spec(ctx.spec, envelope)
            updated = assessments._save_answers(
                session, row, expected_revision=expected_revision, envelope=envelope
            )
            ops.complete_idempotent_operation(session, operation, updated.id)
            return assessments._attempt_view(
                updated, content_kind=item.kind, content_eligible=True
            )
    except OperationsError as error:
        raise AssessmentError(error.code) from None
    except SQLAlchemyError:
        raise AssessmentError("persistence_conflict") from None


def record_assessment_hint(
    scope: StudentScope,
    attempt_id: UUID,
    *,
    expected_revision: int,
    key: str,
) -> AttemptRecord:
    session = _require(scope)
    identifier(attempt_id)
    request = AssessmentCommand(
        schema_version=1,
        operation_id=attempt_id,
        action="hint",
        expected_revision=expected_revision,
    )
    try:
        with _mutation(session):
            operation = _begin(scope, key, request)
            if operation.replay:
                existing = assessments._owned_attempt(
                    session, scope.actor.user_id, attempt_id
                )
                _, item = _content_row(session, existing.version_id)
                return assessments._attempt_view(
                    existing,
                    content_kind=item.kind,
                    content_eligible=_availability(session, (existing.version_id,)).get(
                        existing.version_id, False
                    ),
                    replayed=True,
                )
            row = assessments._owned_attempt(
                session, scope.actor.user_id, attempt_id, lock=True
            )
            _, item, fp = _require_eligible(scope, row.version_id)
            if fp != row.content_fingerprint:
                raise AssessmentError("attempt_content_pin_mismatch")
            updated = assessments._record_hint(
                session, row, expected_revision=expected_revision
            )
            ops.complete_idempotent_operation(session, operation, updated.id)
            return assessments._attempt_view(
                updated, content_kind=item.kind, content_eligible=True
            )
    except OperationsError as error:
        raise AssessmentError(error.code) from None
    except SQLAlchemyError:
        raise AssessmentError("persistence_conflict") from None


def cancel_assessment(
    scope: StudentScope,
    attempt_id: UUID,
    *,
    expected_revision: int,
    key: str,
) -> AttemptRecord:
    session = _require(scope)
    identifier(attempt_id)
    request = AssessmentCommand(
        schema_version=1,
        operation_id=attempt_id,
        action="cancel",
        expected_revision=expected_revision,
    )
    try:
        with _mutation(session):
            operation = _begin(scope, key, request)
            if operation.replay:
                existing = assessments._owned_attempt(
                    session, scope.actor.user_id, attempt_id
                )
                _, item = _content_row(session, existing.version_id)
                return assessments._attempt_view(
                    existing,
                    content_kind=item.kind,
                    content_eligible=_availability(session, (existing.version_id,)).get(
                        existing.version_id, False
                    ),
                    replayed=True,
                )
            row = assessments._owned_attempt(
                session, scope.actor.user_id, attempt_id, lock=True
            )
            _, item = _content_row(session, row.version_id)
            cancelled = assessments._cancel_attempt(
                session, row, expected_revision=expected_revision
            )
            ops.complete_idempotent_operation(session, operation, cancelled.id)
            eligible = _availability(session, (cancelled.version_id,)).get(
                cancelled.version_id, False
            )
            return assessments._attempt_view(
                cancelled, content_kind=item.kind, content_eligible=eligible
            )
    except OperationsError as error:
        raise AssessmentError(error.code) from None
    except SQLAlchemyError:
        raise AssessmentError("persistence_conflict") from None


def submit_assessment(
    scope: StudentScope,
    attempt_id: UUID,
    *,
    answers: dict[str, AnswerInput | dict[str, object]] | None = None,
    expected_revision: int,
    key: str,
) -> AttemptRecord:
    session = _require(scope)
    identifier(attempt_id)
    envelope = _coerce_submission(answers) if answers is not None else None
    request = AssessmentCommand(
        schema_version=1,
        operation_id=attempt_id,
        action="submit",
        expected_revision=expected_revision,
        answer_sha256=_submission_hash(envelope) if envelope is not None else None,
    )
    try:
        with _mutation(session):
            operation = _begin(scope, key, request)
            if operation.replay:
                existing = assessments._owned_attempt(
                    session, scope.actor.user_id, attempt_id
                )
                _, item = _content_row(session, existing.version_id)
                return assessments._attempt_view(
                    existing,
                    content_kind=item.kind,
                    content_eligible=_availability(session, (existing.version_id,)).get(
                        existing.version_id, False
                    ),
                    replayed=True,
                )
            row = assessments._owned_attempt(
                session, scope.actor.user_id, attempt_id, lock=True
            )
            version, item, fp = _require_eligible(scope, row.version_id)
            if (
                fp != row.content_fingerprint
                or version.review_revision != row.content_review_revision
            ):
                raise AssessmentError("attempt_content_pin_mismatch")
            effective = (
                envelope if envelope is not None else decode_submission(row.answer)
            )
            if item.kind == "quiz":
                ctx = _load_quiz_context(
                    session,
                    row.version_id,
                    expected_fingerprint=row.content_fingerprint,
                )
                validate_submission_against_spec(ctx.spec, effective)
            elif envelope is not None:
                raise AssessmentError("problem_submission_uses_code_runs")
            submitted = assessments._submit_attempt(
                session,
                row,
                expected_revision=expected_revision,
                envelope=envelope,
            )
            ops.append_outbox_event(
                session,
                "assessment.attempt.submitted",
                SyntheticEvent(
                    schema_version=1, operation_id=submitted.id, outcome="succeeded"
                ),
                user_id=scope.actor.user_id,
                aggregate_id=submitted.id,
            )
            ops.complete_idempotent_operation(session, operation, submitted.id)
            return assessments._attempt_view(
                submitted, content_kind=item.kind, content_eligible=True
            )
    except OperationsError as error:
        raise AssessmentError(error.code) from None
    except SQLAlchemyError:
        raise AssessmentError("persistence_conflict") from None


def grade_assessment(
    scope: StudentScope,
    attempt_id: UUID,
    *,
    expected_revision: int,
    key: str,
) -> AttemptResultRecord:
    session = _require(scope)
    identifier(attempt_id)
    request = AssessmentCommand(
        schema_version=1,
        operation_id=attempt_id,
        action="grade",
        expected_revision=expected_revision,
    )
    try:
        with _mutation(session):
            operation = _begin(scope, key, request)
            if operation.replay:
                existing = assessments._owned_attempt(
                    session, scope.actor.user_id, attempt_id
                )
                return assessments._result_view(
                    existing,
                    content_eligible=_availability(session, (existing.version_id,)).get(
                        existing.version_id, False
                    ),
                    replayed=True,
                )
            row = assessments._owned_attempt(
                session, scope.actor.user_id, attempt_id, lock=True
            )
            _, item = _content_row(session, row.version_id)
            if item.kind != "quiz":
                code_runs.assert_execution_unsupported()
            result = _perform_grading(scope, row, expected_revision=expected_revision)
            ops.complete_idempotent_operation(session, operation, row.id)
            return result
    except OperationsError as error:
        raise AssessmentError(error.code) from None
    except SQLAlchemyError:
        raise AssessmentError("persistence_conflict") from None


def _submit_and_grade_locked(
    scope: StudentScope,
    row,
    envelope: SubmissionEnvelope | None,
    expected_revision: int,
) -> AttemptResultRecord:
    """Shared caller-locked grade core; application composition owns idempotency."""
    session = _require(scope)
    version, item, fp = _require_eligible(scope, row.version_id)
    if (
        fp != row.content_fingerprint
        or version.review_revision != row.content_review_revision
    ):
        raise AssessmentError("attempt_content_pin_mismatch")
    if item.kind != "quiz":
        code_runs.assert_execution_unsupported()
    effective = envelope if envelope is not None else decode_submission(row.answer)
    ctx = _load_quiz_context(
        session, row.version_id, expected_fingerprint=row.content_fingerprint
    )
    validate_submission_against_spec(ctx.spec, effective)
    submitted = assessments._submit_attempt(
        session,
        row,
        expected_revision=expected_revision,
        envelope=envelope,
    )
    ops.append_outbox_event(
        session,
        "assessment.attempt.submitted",
        SyntheticEvent(
            schema_version=1, operation_id=submitted.id, outcome="succeeded"
        ),
        user_id=scope.actor.user_id,
        aggregate_id=submitted.id,
    )
    result = _perform_grading(scope, submitted, expected_revision=submitted.revision)
    return result


def submit_and_grade_assessment(
    scope: StudentScope,
    attempt_id: UUID,
    *,
    answers: dict[str, AnswerInput | dict[str, object]] | None = None,
    expected_revision: int,
    key: str,
) -> AttemptResultRecord:
    """Atomic single-transaction submission + deterministic grading for quizzes."""
    session = _require(scope)
    identifier(attempt_id)
    envelope = _coerce_submission(answers) if answers is not None else None
    request = AssessmentCommand(
        schema_version=1,
        operation_id=attempt_id,
        action="submit_and_grade",
        expected_revision=expected_revision,
        answer_sha256=_submission_hash(envelope) if envelope is not None else None,
    )
    try:
        with _mutation(session):
            operation = _begin(scope, key, request)
            if operation.replay:
                existing = assessments._owned_attempt(
                    session, scope.actor.user_id, attempt_id
                )
                return assessments._result_view(
                    existing,
                    content_eligible=_availability(session, (existing.version_id,)).get(
                        existing.version_id, False
                    ),
                    replayed=True,
                )
            row = assessments._owned_attempt(
                session, scope.actor.user_id, attempt_id, lock=True
            )
            result = _submit_and_grade_locked(scope, row, envelope, expected_revision)
            ops.complete_idempotent_operation(session, operation, result.attempt_id)
            return result
    except OperationsError as error:
        raise AssessmentError(error.code) from None
    except SQLAlchemyError:
        raise AssessmentError("persistence_conflict") from None


def get_assessment_result(scope: StudentScope, attempt_id: UUID) -> AttemptResultRecord:
    session = _require(scope)
    identifier(attempt_id)
    row = assessments._owned_attempt(session, scope.actor.user_id, attempt_id)
    eligible = _availability(session, (row.version_id,)).get(row.version_id, False)
    return assessments._result_view(row, content_eligible=eligible)


def list_assessment_history(
    scope: StudentScope,
    *,
    version_id: UUID | None = None,
    status: str | None = None,
    cursor: tuple[datetime, UUID] | None = None,
    limit: int = 20,
) -> AttemptHistoryPage:
    session = _require(scope)
    identifier(version_id, nullable=True)
    rows, next_cur = assessments._list_attempts(
        session,
        scope.actor.user_id,
        version_id=version_id,
        status=status,
        cursor=cursor,
        limit=limit,
    )
    if not rows:
        return AttemptHistoryPage(items=(), next_cursor=None)
    version_ids = tuple(sorted({r.version_id for r in rows}))
    kind_rows = session.execute(
        select(ContentVersion.id, ContentItem.kind)
        .join(ContentItem, ContentItem.id == ContentVersion.item_id)
        .where(ContentVersion.id.in_(version_ids))
    ).all()
    kinds = {r.id: r.kind for r in kind_rows}
    available = _availability(session, version_ids)
    return AttemptHistoryPage(
        items=tuple(
            assessments._attempt_view(
                r,
                content_kind=kinds[r.version_id],
                content_eligible=available.get(r.version_id, False),
            )
            for r in rows
        ),
        next_cursor=next_cur,
    )


def get_assessment_feedback(scope: StudentScope, attempt_id: UUID) -> FeedbackRecord:
    """Learner-safe feedback after grading; never releases private answer keys."""
    session = _require(scope)
    identifier(attempt_id)
    row = assessments._owned_attempt(session, scope.actor.user_id, attempt_id)
    eligible = _availability(session, (row.version_id,)).get(row.version_id, False)
    result = assessments._result_view(row, content_eligible=eligible)
    ctx = _load_quiz_context(
        session, row.version_id, expected_fingerprint=row.content_fingerprint
    )
    if result.unanswered_count == result.question_count:
        summary_label = "unanswered"
    elif result.correct_count == result.question_count:
        summary_label = "correct"
    elif result.correct_count > 0 or result.earned_points > Decimal("0.000000"):
        summary_label = "partial"
    else:
        summary_label = "incorrect"
    return FeedbackRecord(
        attempt_id=result.attempt_id,
        version_id=result.version_id,
        earned_points=result.earned_points,
        max_points=result.max_points,
        normalized_score=result.normalized_score,
        unanswered_count=result.unanswered_count,
        correctness_summary=summary_label,
        question_outcomes=result.question_outcomes,
        approved_explanation=ctx.spec.explanation,
        learning_objectives=result.objective_codes,
        skill_ids=result.skill_ids,
        answers_released=False,
    )


def get_mastery_handoff(scope: StudentScope, attempt_id: UUID) -> MasteryHandoffRecord:
    """Read-only graded assessment contract for Task 005.5D evidence admission."""
    session = _require(scope)
    identifier(attempt_id)
    row = assessments._owned_attempt(session, scope.actor.user_id, attempt_id)
    eligible = _availability(session, (row.version_id,)).get(row.version_id, False)
    result = assessments._result_view(row, content_eligible=eligible)
    version, _ = _content_row(session, row.version_id)
    return MasteryHandoffRecord(
        student_id=result.user_id,
        attempt_id=result.attempt_id,
        content_version_id=result.version_id,
        content_item_id=version.item_id,
        content_fingerprint=result.content_fingerprint,
        content_review_revision=result.content_review_revision,
        question_ids=tuple(o.question_id for o in result.question_outcomes),
        learning_objectives=result.objective_codes,
        skill_ids=result.skill_ids,
        earned_points=result.earned_points,
        max_points=result.max_points,
        normalized_score=result.normalized_score,
        independent=result.independent,
        scoring_algorithm_version=result.scoring_algorithm_version,
        grading_provenance=f"{result.scoring_algorithm_version}:{result.content_fingerprint}",
        completed_at=result.graded_at,
    )


def create_code_run(
    scope: StudentScope,
    *,
    version_id: UUID,
    mode: str,
    language: str,
    source_key: str,
    source_sha256: str,
    source_bytes: int,
    attempt_id: UUID | None = None,
    key: str,
) -> CodeRunRecord:
    session = _require(scope)
    identifier(version_id)
    identifier(attempt_id, nullable=True)
    validate_source_metadata(
        language=language,
        mode=mode,
        source_key=source_key,
        source_sha256=source_sha256,
        source_bytes=source_bytes,
    )
    request = AssessmentCommand(
        schema_version=1,
        operation_id=version_id,
        action="create_run",
        expected_revision=0,
        mode=mode,
        language=language,
        source_key=source_key,
        source_sha256=source_sha256,
        source_bytes=source_bytes,
        attempt_id=attempt_id,
    )
    try:
        with _mutation(session):
            operation = _begin(scope, key, request)
            if operation.replay:
                assert operation.result_ref is not None
                existing = code_runs._owned_run(
                    session, scope.actor.user_id, operation.result_ref
                )
                return code_runs._run_view(existing, replayed=True)
            _, item, fp = _require_eligible(scope, version_id)
            if item.kind != "problem":
                raise AssessmentError("content_not_problem")
            if not coding_cases.read_cases(session, version_id):
                raise AssessmentError("judge_cases_missing")
            if attempt_id is not None:
                att = assessments._owned_attempt(
                    session, scope.actor.user_id, attempt_id, lock=True
                )
                if att.version_id != version_id or att.status not in {
                    "in_progress",
                    "submitted",
                }:
                    raise AssessmentError("attempt_unavailable_for_run")
            created = code_runs._create_run_request(
                session,
                scope.actor.user_id,
                version_id,
                mode=mode,
                language=language,
                source_key=source_key,
                source_sha256=source_sha256,
                source_bytes=source_bytes,
                content_fingerprint=fp,
                attempt_id=attempt_id,
            )
            ops.complete_idempotent_operation(session, operation, created.id)
            return code_runs._run_view(created)
    except OperationsError as error:
        raise AssessmentError(error.code) from None
    except SQLAlchemyError:
        raise AssessmentError("persistence_conflict") from None


def get_code_run(scope: StudentScope, run_id: UUID) -> CodeRunRecord:
    session = _require(scope)
    identifier(run_id)
    row = code_runs._owned_run(session, scope.actor.user_id, run_id)
    return code_runs._run_view(row)


def cancel_code_run(
    scope: StudentScope, run_id: UUID, *, expected_revision: int, key: str
) -> CodeRunRecord:
    session = _require(scope)
    identifier(run_id)
    request = AssessmentCommand(
        schema_version=1,
        operation_id=run_id,
        action="cancel_run",
        expected_revision=expected_revision,
    )
    try:
        with _mutation(session):
            operation = _begin(scope, key, request)
            if operation.replay:
                existing = code_runs._owned_run(session, scope.actor.user_id, run_id)
                return code_runs._run_view(existing, replayed=True)
            row = code_runs._owned_run(session, scope.actor.user_id, run_id, lock=True)
            cancelled = code_runs._cancel_run(
                session, row, expected_revision=expected_revision
            )
            ops.complete_idempotent_operation(session, operation, cancelled.id)
            return code_runs._run_view(cancelled)
    except OperationsError as error:
        raise AssessmentError(error.code) from None
    except SQLAlchemyError:
        raise AssessmentError("persistence_conflict") from None


def evaluate_code_run(scope: StudentScope, run_id: UUID) -> CodeRunRecord:
    """Explicitly unsupported untrusted code execution boundary."""
    session = _require(scope)
    identifier(run_id)
    code_runs._owned_run(session, scope.actor.user_id, run_id)
    code_runs.assert_execution_unsupported()
    raise AssertionError("unreachable")


def public_problem_samples(
    scope: StudentScope, version_id: UUID
) -> tuple[tuple[int, str, str], ...]:
    """Return ONLY public JudgeCase examples for a prepared problem; never hidden cases."""
    session = _require(scope)
    identifier(version_id)
    if version_id not in scope._prepared:
        raise AssessmentError("content_not_prepared")
    _, item = _content_row(session, version_id)
    if item.kind != "problem":
        raise AssessmentError("content_not_problem")
    return tuple(
        (case.ordinal, case.input, case.expected_output)
        for case in coding_cases.read_cases(session, version_id)
        if case.is_public
    )
