"""FR-26: synthetic comparison and explicit confirmation in a bound student scope."""

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from pydantic import Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from lockin_api.application.workflows import student_learning as learning
from lockin_api.career import service as career
from lockin_api.career import switch_service
from lockin_api.career.switching import (
    ALGORITHM,
    Analysis,
    Observation,
    Preview,
    SwitchError,
    SwitchInputs,
    SwitchRequest,
    compare,
    input_manifest,
    require_unexpired,
)
from lockin_api.catalog.content_payloads import ContentError
from lockin_api.catalog.roadmap import build_roadmap
from lockin_api.catalog.roadmap_contracts import RoadmapError, RoadmapInputs
from lockin_api.intelligence import service as mastery
from lockin_api.intelligence.contracts import MasteryError, fingerprint
from lockin_api.intelligence.revision_contracts import ALGORITHM as REVISION_ALGORITHM
from lockin_api.intelligence.revision_models import RevisionState
from lockin_api.learning.progress_contracts import LearningError
from lockin_api.operations import service as ops
from lockin_api.operations.contracts import (
    OperationContract,
    StrictPayload,
    SyntheticEvent,
    identifier,
)
from lockin_api.planning import service as planning
from lockin_api.planning.contracts import PlanningError


class SwitchCommand(StrictPayload):
    request_fingerprint: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


OPERATIONS = (
    OperationContract("career.switch.preview", SwitchCommand),
    OperationContract("career.switch.confirm", SwitchCommand),
)


@dataclass(frozen=True, slots=True)
class Confirmation:
    preview_id: UUID
    enrollment_id: UUID
    replayed: bool = False


def _begin(
    scope: learning.StudentScope, operation: str, key: str, subject: UUID, request: dict
):
    user = scope.actor.user_id
    return ops.begin_idempotent_operation(
        learning._require(scope),
        user,
        operation,
        key,
        SwitchCommand(
            schema_version=1,
            operation_id=subject,
            request_fingerprint=fingerprint(request),
        ),
        user_id=user,
        catalogue=OPERATIONS,
    )


def _observations(
    session: Session, user: UUID, skills: tuple[UUID, ...], model: UUID
) -> tuple[Observation, ...]:
    revisions = dict(
        session.execute(
            select(RevisionState.skill_id, RevisionState.revision).where(
                RevisionState.user_id == user, RevisionState.skill_id.in_(skills)
            )
        ).all()
    )
    rows = []
    for offset in range(0, len(skills), 100):
        for summary in mastery.get_student_skill_summaries(
            session, user, skills[offset : offset + 100], model
        ):
            estimate = summary.estimate
            rows.append(
                Observation(
                    estimate.skill_id,
                    summary.status,
                    estimate.probability if summary.status == "observed" else None,
                    estimate.revision,
                    estimate.evidence_fingerprint,
                    summary.independent_count,
                    estimate.distinct_items,
                    summary.assisted_count,
                    summary.other_excluded_count,
                    estimate.last_evidence_id,
                    revisions.get(estimate.skill_id),
                )
            )
    return tuple(rows)


def _target(scope: learning.StudentScope, request: SwitchRequest) -> RoadmapInputs:
    capture = scope._capture
    if capture is None:
        raise SwitchError("capture_required")
    version = capture.role.version
    if (
        version.id != request.target_role_version_id
        or version.graph_id != request.target_graph_version_id
    ):
        raise SwitchError("target_changed")
    if (
        tuple(sorted(capture.selected_optional_skill_ids))
        != request.selected_optional_skill_ids
    ):
        raise SwitchError("selection_changed")
    try:
        return learning._fresh_capture(scope, unavailable_code="target_unavailable")
    except (
        LearningError,
        RoadmapError,
        ContentError,
    ) as exc:
        raise SwitchError(
            "target_unavailable"
            if str(exc) in {"role_missing", "role_unavailable", "target_unavailable"}
            else "catalog_changed"
        ) from exc


def _gather(
    scope: learning.StudentScope, request: SwitchRequest, *, confirming: bool
) -> tuple[SwitchInputs, Analysis, RoadmapInputs]:
    session = learning._require(scope)
    user = scope.actor.user_id
    current = career._owned(
        session, user, request.enrollment_id, lock=True, snapshot=True
    )
    if current.status != "active":
        raise SwitchError("enrollment_inactive")
    if current.revision != request.expected_revision:
        raise SwitchError("enrollment_revision_changed")
    if (
        current.role_version_id != request.current_role_version_id
        or current.graph_version_id != request.current_graph_version_id
    ):
        raise SwitchError("enrollment_pins_changed")
    baseline = build_roadmap(career._stored_inputs(current))
    if (
        baseline.role_version_id != current.role_version_id
        or baseline.graph_version_id != current.graph_version_id
        or baseline.selected_optional_skill_ids
        != career._view(current).selected_optional_skill_ids
    ):
        raise SwitchError("enrollment_pins_changed")
    target = _target(scope, request)
    roadmap = build_roadmap(target)
    if roadmap.role_id == baseline.role_id:
        raise SwitchError("same_career")
    active = planning.active_plan(session, user, lock=confirming)
    if active is not None and (
        active.enrollment_id != current.id
        or active.graph_id != current.graph_version_id
    ):
        raise SwitchError("plan_enrollment_mismatch")
    skills = tuple(
        sorted({s.requirement.skill_id for s in (*baseline.skills, *roadmap.skills)})
    )
    try:
        model = mastery.get_model_version(session, request.model_id)
        observations = _observations(session, user, skills, model.id)
    except MasteryError as exc:
        raise SwitchError(exc.code) from exc
    inputs = SwitchInputs(
        user,
        request,
        "active",
        baseline.selected_optional_skill_ids,
        baseline.input_fingerprint,
        roadmap.input_fingerprint,
        model.config_fingerprint,
        model.version,
        model.implementation_version,
        REVISION_ALGORITHM,
        ALGORITHM,
        active.id if active else None,
        observations,
    )
    return inputs, compare(baseline, roadmap, observations), target


def get_switch_preview(scope: learning.StudentScope, preview_id: UUID) -> Preview:
    identifier(preview_id)
    return switch_service.owned(
        learning._require(scope), scope.actor.user_id, preview_id
    )


def preview_switch(
    scope: learning.StudentScope, request: SwitchRequest, *, key: str
) -> Preview:
    """Read-only comparison of student state, with a separately retained preview."""
    session = learning._require(scope)
    try:
        request = SwitchRequest.model_validate(
            request.model_dump(mode="python", warnings=False)
        )
    except (AttributeError, ValidationError) as exc:
        raise SwitchError("request_invalid") from exc
    with learning._mutation(session):
        operation = _begin(
            scope,
            "career.switch.preview",
            key,
            request.enrollment_id,
            request.model_dump(mode="json"),
        )
        if operation.replay:
            assert operation.result_ref is not None
            return get_switch_preview(scope, operation.result_ref)
        inputs, analysis, _ = _gather(scope, request, confirming=False)
        preview = switch_service.store(session, inputs, analysis)
        ops.complete_idempotent_operation(session, operation, preview.id)
        return preview


def _fresh(
    scope: learning.StudentScope, preview: Preview, expected_active_plan_id: UUID | None
) -> RoadmapInputs:
    before = preview.inputs
    if before.active_plan_id != expected_active_plan_id:
        raise SwitchError("plan_changed")
    inputs, analysis, target = _gather(scope, before.request, confirming=True)
    if inputs.active_plan_id != expected_active_plan_id:
        raise SwitchError("plan_changed")
    if inputs.target_fingerprint != before.target_fingerprint:
        raise SwitchError("catalog_changed")
    if inputs.observations != before.observations:
        raise SwitchError("observations_changed")
    if (
        fingerprint(input_manifest(inputs)) != preview.input_hash
        or analysis != preview.analysis
    ):
        raise SwitchError("inputs_changed")
    return target


def confirm_switch(
    scope: learning.StudentScope,
    preview_id: UUID,
    *,
    expected_active_plan_id: UUID | None,
    key: str,
) -> Confirmation:
    """FR-26: the caller commits. All effects share the outer command savepoint."""
    session = learning._require(scope)
    user = scope.actor.user_id
    identifier(preview_id)
    identifier(expected_active_plan_id, nullable=True)
    with learning._mutation(session):
        operation = _begin(
            scope,
            "career.switch.confirm",
            key,
            preview_id,
            {
                "expected_active_plan_id": str(expected_active_plan_id)
                if expected_active_plan_id
                else None,
            },
        )
        preview = switch_service.owned(session, user, preview_id, lock=True)
        if operation.replay:
            assert operation.result_ref is not None
            career._owned(session, user, operation.result_ref)
            return Confirmation(preview_id, operation.result_ref, replayed=True)
        if preview.confirmed_at is not None:
            raise SwitchError("preview_consumed")
        require_unexpired(planning.clock(session), preview.expires_at)
        target = _fresh(scope, preview, expected_active_plan_id)
        request = preview.inputs.request
        new = learning._switch_enrollment(
            scope, request.enrollment_id, request.expected_revision, target
        )
        if expected_active_plan_id is not None:
            try:
                planning.supersede_for_career_switch(
                    session,
                    user,
                    request.enrollment_id,
                    new.id,
                    expected_active_plan_id,
                )
            except PlanningError as exc:
                raise SwitchError(exc.code) from exc
        switch_service.consume(session, user, preview_id)
        learning._enrollment_created(scope, new.id)
        ops.append_outbox_event(
            session,
            "career.switch.confirmed",
            SyntheticEvent(
                schema_version=1, operation_id=preview_id, outcome="succeeded"
            ),
            user_id=user,
            aggregate_id=new.id,
        )
        ops.complete_idempotent_operation(session, operation, new.id)
        return Confirmation(preview_id, new.id)
