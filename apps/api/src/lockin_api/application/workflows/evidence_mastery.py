"""FR-09/13/19: authoritative source admission, atomic grading, read-only roadmap.

Internal synthetic owner-operated ingress. Identifiers are not authentication.
StudentScope supplies account/catalog locks; one operation key precedes sources.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field
from sqlalchemy import select

from lockin_api.application.workflows import assessment_engine as assessment
from lockin_api.application.workflows.student_learning import (
    StudentScope,
    _require,
)
from lockin_api.career import service as career
from lockin_api.catalog.models import ContentSkill
from lockin_api.catalog.roadmap import build_roadmap
from lockin_api.intelligence import service as mastery
from lockin_api.intelligence.contracts import (
    AdmissionResult,
    MasteryError,
    MasterySummary,
    ModelRecord,
    Provenance,
    SourceProof,
    identifier,
    limit_value,
)
from lockin_api.learning import assessments
from lockin_api.learning.assessment_contracts import AnswerInput, AttemptResultRecord
from lockin_api.operations import service as ops
from lockin_api.operations.contracts import (
    OperationContract,
    OperationsError,
    StrictPayload,
    SyntheticEvent,
)


class MasteryCommand(StrictPayload):
    action: Literal["backfill", "submit_grade"]
    model_id: UUID
    expected_attempt_revision: Annotated[
        int, Field(strict=True, ge=0, le=9223372036854775807)
    ]
    expected_estimate_revision: (
        Annotated[int, Field(strict=True, ge=0, le=9223372036854775807)] | None
    ) = None
    answer_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None


OPERATIONS = (OperationContract("mastery.assessment", MasteryCommand),)


@dataclass(frozen=True, slots=True)
class GradingAdmission:
    assessment: AttemptResultRecord
    admission: AdmissionResult


def _proof(scope: StudentScope, attempt_id: UUID) -> SourceProof | str:
    session = _require(scope)
    handoff = assessment.get_mastery_handoff(scope, attempt_id)
    result = assessment.get_assessment_result(scope, attempt_id)
    if not result.content_eligible:
        return "content_ineligible"
    context = assessment._load_quiz_context(
        session, result.version_id, expected_fingerprint=result.content_fingerprint
    )
    mapped = tuple(
        session.scalars(
            select(ContentSkill.skill_id)
            .where(ContentSkill.content_version_id == result.version_id)
            .order_by(ContentSkill.skill_id)
            .limit(65)
        )
    )
    observed = {
        sid for objective in context.payload.objectives for sid in objective.skill_ids
    }
    codes = tuple(sorted(obj.code for obj in context.payload.objectives))
    if (
        handoff.question_ids != ("main",)
        or len(result.question_outcomes) != 1
        or len(mapped) != 1
        or observed != set(mapped)
        or handoff.skill_ids != mapped
        or result.skill_ids != mapped
        or not codes
        or tuple(sorted(handoff.learning_objectives)) != codes
        or tuple(sorted(result.objective_codes)) != codes
    ):
        return "ambiguous_skill_attribution"
    outcome = result.question_outcomes[0]
    if (
        handoff.content_version_id != result.version_id
        or handoff.content_item_id != context.item.id
        or handoff.content_fingerprint != context.fingerprint
        or handoff.content_review_revision != result.content_review_revision
        or handoff.student_id != scope.actor.user_id
        or handoff.attempt_id != attempt_id
        or handoff.scoring_algorithm_version != "deterministic-v1"
        or result.scoring_algorithm_version != handoff.scoring_algorithm_version
        or handoff.grading_provenance
        != f"{result.scoring_algorithm_version}:{result.content_fingerprint}"
        or handoff.earned_points != outcome.earned_points
        or handoff.max_points != outcome.max_points
        or result.earned_points != outcome.earned_points
        or result.max_points != outcome.max_points
        or handoff.independent != result.independent
        or handoff.normalized_score != result.normalized_score
        or handoff.completed_at != result.graded_at
    ):
        raise MasteryError("source_provenance_mismatch")
    if result.max_points <= 0:
        return "zero_point_observation"
    provenance = Provenance(
        result.content_fingerprint,
        result.content_review_revision,
        codes,
        result.scoring_algorithm_version,
        handoff.grading_provenance,
        f"{outcome.earned_points:.6f}",
        f"{outcome.max_points:.6f}",
        result.mode,
        result.hints_used,
    )
    return SourceProof(
        scope.actor.user_id,
        mapped[0],
        attempt_id,
        result.version_id,
        context.item.id,
        outcome.is_correct,
        result.independent,
        result.graded_at,
        provenance,
    )


def _record(
    scope: StudentScope,
    attempt_id: UUID,
    model: ModelRecord,
    expected_revision: int | None,
) -> AdmissionResult:
    session = _require(scope)
    existing = mastery._source(session, scope.actor.user_id, attempt_id)
    if existing is not None:
        # Historical compatible source replay precedes all current-eligibility checks.
        row = assessments._owned_attempt(session, scope.actor.user_id, attempt_id)
        if (
            row.version_id != existing.content_version_id
            or row.content_fingerprint != existing.provenance.content_fingerprint
        ):
            raise MasteryError("source_provenance_mismatch")
        summary = mastery._summaries(
            session, scope.actor.user_id, (existing.skill_id,), model
        )[0]
        if summary.status == "pending_reconstruction":
            return AdmissionResult(
                existing, None, "model_reconstruction_required", True
            )
        estimate = summary.estimate
        # Do not recompute a different model as an incidental delivery retry.
        return AdmissionResult(existing, estimate, existing.exclusion_reason, True)
    proof = _proof(scope, attempt_id)
    if isinstance(proof, str):
        return AdmissionResult(None, None, proof)
    admission, changed = mastery._admit(
        session, proof, model, expected_revision=expected_revision
    )
    if admission.evidence is not None:
        assert admission.estimate is not None
        body = SyntheticEvent(
            schema_version=1,
            operation_id=admission.evidence.id,
            outcome="succeeded",
        )
        ops.append_outbox_event(
            session,
            "mastery.evidence.recorded",
            body,
            user_id=scope.actor.user_id,
            aggregate_id=model.id,
        )
        if changed:
            ops.append_outbox_event(
                session,
                "mastery.estimate.updated",
                SyntheticEvent(
                    schema_version=1, operation_id=proof.skill_id, outcome="succeeded"
                ),
                user_id=scope.actor.user_id,
                aggregate_id=model.id,
            )
    return admission


def _begin(scope: StudentScope, key: str, request: MasteryCommand):
    return ops.begin_idempotent_operation(
        _require(scope),
        scope.actor.user_id,
        "mastery.assessment",
        key,
        request,
        user_id=scope.actor.user_id,
        catalogue=OPERATIONS,
    )


def record_assessment_evidence(
    scope: StudentScope,
    attempt_id: UUID,
    model_id: UUID,
    *,
    key: str,
    expected_revision: int | None = None,
) -> AdmissionResult:
    session = _require(scope)
    identifier(attempt_id)
    identifier(model_id)
    request = MasteryCommand(
        schema_version=1,
        operation_id=attempt_id,
        action="backfill",
        model_id=model_id,
        expected_attempt_revision=0,
        expected_estimate_revision=expected_revision,
    )
    try:
        with ops.command(session):
            operation = _begin(scope, key, request)
            assessments._owned_attempt(
                session, scope.actor.user_id, attempt_id, lock=True
            )
            model = mastery._model(session, model_id)
            if (
                operation.replay
                and mastery._source(session, scope.actor.user_id, attempt_id) is None
            ):
                # Completed ineligible requests must not acquire new admission effects.
                return AdmissionResult(None, None, "previously_ineligible", True)
            admission = _record(scope, attempt_id, model, expected_revision)
            if not operation.replay:
                ops.complete_idempotent_operation(session, operation, attempt_id)
            return replace(admission, replayed=admission.replayed or operation.replay)
    except OperationsError as error:
        raise MasteryError(error.code) from None


def submit_grade_and_record_evidence(
    scope: StudentScope,
    attempt_id: UUID,
    model_id: UUID,
    *,
    answers: dict[str, AnswerInput | dict[str, object]] | None = None,
    expected_attempt_revision: int,
    expected_estimate_revision: int | None = None,
    key: str,
) -> GradingAdmission:
    session = _require(scope)
    identifier(attempt_id)
    identifier(model_id)
    envelope = assessment._coerce_submission(answers) if answers is not None else None
    request = MasteryCommand(
        schema_version=1,
        operation_id=attempt_id,
        action="submit_grade",
        model_id=model_id,
        expected_attempt_revision=expected_attempt_revision,
        expected_estimate_revision=expected_estimate_revision,
        answer_sha256=assessment._submission_hash(envelope)
        if envelope is not None
        else None,
    )
    try:
        with ops.command(session):
            operation = _begin(scope, key, request)
            row = assessments._owned_attempt(
                session, scope.actor.user_id, attempt_id, lock=True
            )
            if operation.replay:
                result = assessment.get_assessment_result(scope, attempt_id)
            else:
                result = assessment._submit_and_grade_locked(
                    scope, row, envelope, expected_attempt_revision
                )
            model = mastery._model(session, model_id)
            admission = (
                AdmissionResult(None, None, "previously_ineligible", True)
                if operation.replay
                and mastery._source(session, scope.actor.user_id, attempt_id) is None
                else _record(scope, attempt_id, model, expected_estimate_revision)
            )
            if not operation.replay:
                ops.complete_idempotent_operation(session, operation, attempt_id)
            return GradingAdmission(
                replace(result, replayed=operation.replay),
                replace(admission, replayed=admission.replayed or operation.replay),
            )
    except OperationsError as error:
        raise MasteryError(error.code) from None


@dataclass(frozen=True, slots=True)
class RoadmapMasterySkill:
    skill_id: UUID
    is_required: bool
    target: Decimal
    mastery: MasterySummary
    requires_further_assessment: bool


@dataclass(frozen=True, slots=True)
class RoadmapMasteryPage:
    enrollment_id: UUID
    input_fingerprint: str
    model_id: UUID
    skills: tuple[RoadmapMasterySkill, ...]
    next_cursor: UUID | None


def get_roadmap_mastery_projection(
    scope: StudentScope,
    enrollment_id: UUID,
    model_id: UUID,
    *,
    cursor: UUID | None = None,
    limit: int = 100,
) -> RoadmapMasteryPage:
    session = _require(scope)
    identifier(enrollment_id)
    identifier(model_id)
    limit_value(limit)
    if cursor is not None:
        identifier(cursor)
    enrollment = career._owned(
        session, scope.actor.user_id, enrollment_id, snapshot=True
    )
    roadmap = build_roadmap(career._stored_inputs(enrollment))
    ordered = sorted(
        (
            s.requirement
            for s in roadmap.skills
            if cursor is None or s.requirement.skill_id > cursor
        ),
        key=lambda r: r.skill_id,
    )
    selected = ordered[:limit]
    if not selected:
        mastery._model(session, model_id)
    summaries = (
        mastery.get_student_skill_summaries(
            session, scope.actor.user_id, tuple(r.skill_id for r in selected), model_id
        )
        if selected
        else ()
    )
    return RoadmapMasteryPage(
        enrollment_id,
        enrollment.input_fingerprint,
        model_id,
        tuple(
            RoadmapMasterySkill(
                r.skill_id,
                r.is_required,
                r.target,
                m,
                m.status in {"unknown", "excluded_only"},
            )
            for r, m in zip(selected, summaries, strict=True)
        ),
        selected[-1].skill_id if len(ordered) > limit else None,
    )
