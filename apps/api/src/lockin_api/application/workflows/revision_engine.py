"""FR-14/15: synthetic scope composition, trusted DB clocks and durable operations.

No caller-supplied correctness or command clock. New consumption remains a separate
catalog-authorized workflow; accepted historical evidence conveys no media rights.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import Field
from sqlalchemy import select

from lockin_api.application.workflows import student_learning as learning
from lockin_api.career import service as career
from lockin_api.catalog.models import ContentItem, ContentSkill, ContentVersion
from lockin_api.catalog.roadmap import build_roadmap
from lockin_api.intelligence import revision_service as revision
from lockin_api.intelligence import service as mastery
from lockin_api.intelligence.contracts import MasterySummary, fingerprint
from lockin_api.intelligence.models import EvidenceEvent
from lockin_api.intelligence.revision_contracts import (
    QueuePage,
    Report,
    RevisionError,
    Schedule,
    TransitionResult,
    identifier,
    integer,
)
from lockin_api.intelligence.revision_models import RevisionState
from lockin_api.learning import assessments
from lockin_api.operations import service as ops
from lockin_api.operations.contracts import (
    OperationContract,
    OperationsError,
    StrictPayload,
    SyntheticEvent,
)


class RevisionRequest(StrictPayload):
    request_fingerprint: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


OPERATIONS = (
    OperationContract("revision.schedule", RevisionRequest),
    OperationContract("revision.report", RevisionRequest),
)


class _Rejected(Exception):
    def __init__(self, result: TransitionResult) -> None:
        self.result = result


def _begin(scope: learning.StudentScope, request: dict, name: str):
    command_id = UUID(request["command_id"])
    return ops.begin_idempotent_operation(
        learning._require(scope),
        scope.actor.user_id,
        name,
        command_id.hex,
        RevisionRequest(
            schema_version=1,
            operation_id=command_id,
            request_fingerprint=fingerprint(request),
        ),
        user_id=scope.actor.user_id,
        catalogue=OPERATIONS,
    )


def _source(scope: learning.StudentScope, evidence_id: UUID) -> None:
    session = learning._require(scope)
    row = session.scalar(
        select(EvidenceEvent).where(
            EvidenceEvent.id == evidence_id,
            EvidenceEvent.user_id == scope.actor.user_id,
        )
    )
    if row is None:
        return
    # Historical source read through Learning's owner contracts; it is not a new
    # consumption request or a claim of current catalog entitlement.
    result = assessments._result_view(
        assessments._owned_attempt(session, scope.actor.user_id, row.attempt_id),
        content_eligible=False,
    )
    outcome = result.question_outcomes
    if (
        len(outcome) != 1
        or outcome[0].question_id != "main"
        or (
            result.version_id,
            result.mode,
            result.hints_used,
            result.independent,
            result.graded_at,
            result.content_fingerprint,
            outcome[0].is_correct,
        )
        != (
            row.content_version_id,
            row.provenance["assessment_mode"],
            row.provenance["hints_used"],
            row.independent,
            row.occurred_at,
            row.provenance["content_fingerprint"],
            row.correct,
        )
    ):
        raise RevisionError("source_provenance_mismatch")


def _schedule(
    scope: learning.StudentScope,
    skill_id: UUID,
    command_id: UUID,
    action: str,
    expected_revision: int,
    evidence_id: UUID | None = None,
    new_due_at: datetime | None = None,
) -> TransitionResult:
    session = learning._require(scope)
    user = scope.actor.user_id
    request = revision.schedule_request(
        user, skill_id, command_id, action, expected_revision, evidence_id, new_due_at
    )
    try:
        with revision.command(session, user):
            replay = revision.existing_transition(session, user, request)
            if replay is not None:
                return replay
            operation = _begin(scope, request, "revision.schedule")
            if evidence_id is not None:
                _source(scope, evidence_id)
            result = revision.apply_transition(session, user, request)
            if result.original is None:
                raise _Rejected(result)
            original = result.original
            ops.append_outbox_event(
                session,
                "revision.transition.recorded",
                SyntheticEvent(
                    schema_version=1, operation_id=original.id, outcome="succeeded"
                ),
                user_id=user,
                aggregate_id=skill_id,
            )
            ops.complete_idempotent_operation(session, operation, original.id)
            return result
    except _Rejected as exc:
        return exc.result
    except OperationsError as exc:
        raise RevisionError(exc.code) from None


def initialize_revision_schedule(
    scope: learning.StudentScope, skill_id: UUID, evidence_id: UUID, *, command_id: UUID
) -> TransitionResult:
    return _schedule(scope, skill_id, command_id, "initialize", 0, evidence_id)


def record_review(
    scope: learning.StudentScope,
    skill_id: UUID,
    evidence_id: UUID,
    *,
    expected_revision: int,
    command_id: UUID,
) -> TransitionResult:
    return _schedule(
        scope, skill_id, command_id, "review", expected_revision, evidence_id
    )


def reschedule_revision(
    scope: learning.StudentScope,
    skill_id: UUID,
    due_at: datetime,
    *,
    expected_revision: int,
    command_id: UUID,
) -> TransitionResult:
    return _schedule(
        scope, skill_id, command_id, "reschedule", expected_revision, new_due_at=due_at
    )


RESOURCE_BATCH = 100


def _resources(
    scope: learning.StudentScope, skills: tuple[UUID, ...]
) -> dict[UUID, tuple[UUID, ...]]:
    """Bounded batched existing catalog eligibility, excluding lifetime-used items.

    Skills are checked in batches of at most 100 (the approved page/batch size), so a
    report over up to 1,000 schedules issues at most ten bounded lookups. Each batch
    keeps the existing 512-candidate catalog availability ceiling and fails
    explicitly above it; nothing is truncated.
    """
    learning._require(scope)
    found: dict[UUID, tuple[UUID, ...]] = {}
    for offset in range(0, len(skills), RESOURCE_BATCH):
        found |= _resource_batch(scope, skills[offset : offset + RESOURCE_BATCH])
    return found


def _resource_batch(
    scope: learning.StudentScope, skills: tuple[UUID, ...]
) -> dict[UUID, tuple[UUID, ...]]:
    session = learning._require(scope)
    rows = list(
        session.execute(
            select(ContentSkill.skill_id, ContentVersion.id)
            .join(ContentVersion, ContentVersion.id == ContentSkill.content_version_id)
            .join(ContentItem, ContentItem.id == ContentVersion.item_id)
            .where(
                ContentSkill.skill_id.in_(skills),
                ContentVersion.state == "published",
                ContentItem.kind == "quiz",
                ~select(EvidenceEvent.id)
                .where(
                    EvidenceEvent.user_id == scope.actor.user_id,
                    EvidenceEvent.item_id == ContentVersion.item_id,
                    EvidenceEvent.independent,
                )
                .exists(),
            )
            .order_by(ContentSkill.skill_id, ContentVersion.id)
            .limit(513)
        )
    )
    if len(rows) > 512:
        raise RevisionError("resource_catalog_limit")
    available = (
        learning._availability(session, tuple(sorted({r[1] for r in rows})))
        if rows
        else {}
    )
    return {
        skill: tuple(
            vid for sid, vid in rows if sid == skill and available.get(vid, False)
        )
        for skill in skills
    }


def list_revision_queue(scope: learning.StudentScope, **options) -> QueuePage:
    session = learning._require(scope)
    page = revision.list_revision_queue(session, scope.actor.user_id, **options)
    resources = _resources(scope, tuple(i.skill_id for i in page.items))
    return replace(
        page,
        items=tuple(
            replace(
                i,
                resource_version_ids=resources.get(i.skill_id, ()),
                resource_reason="fresh_eligible_resource"
                if resources.get(i.skill_id)
                else "no_fresh_eligible_resource",
            )
            for i in page.items
        ),
    )


@dataclass(frozen=True, slots=True)
class RevisionDiagnostics:
    schedule: Schedule | None
    mastery: MasterySummary
    retention_status: str = "unavailable_no_approved_retention_model"
    eligibility_limitation: str = (
        "fresh_independent_singleton_only_repeated_recall_deferred"
    )


def get_revision_diagnostics(
    scope: learning.StudentScope, skill_id: UUID, model_id: UUID
) -> RevisionDiagnostics:
    session = learning._require(scope)
    return RevisionDiagnostics(
        revision.get_revision_schedule(session, scope.actor.user_id, skill_id),
        mastery.get_student_skill_summaries(
            session, scope.actor.user_id, (skill_id,), model_id
        )[0],
    )


@dataclass(frozen=True, slots=True)
class RoadmapRevisionSkill:
    skill_id: UUID
    is_required: bool
    semester: int
    target: Decimal
    declared_minutes: int
    schedule: Schedule | None
    mastery: MasterySummary
    resource_version_ids: tuple[UUID, ...]


@dataclass(frozen=True, slots=True)
class RoadmapRevisionPage:
    enrollment_id: UUID
    input_fingerprint: str
    role_version_id: UUID
    graph_version_id: UUID
    items: tuple[RoadmapRevisionSkill, ...]
    next_cursor: UUID | None


def get_roadmap_revision_projection(
    scope: learning.StudentScope,
    enrollment_id: UUID,
    model_id: UUID,
    *,
    cursor: UUID | None = None,
    limit: int = 100,
) -> RoadmapRevisionPage:
    session = learning._require(scope)
    identifier(enrollment_id)
    identifier(model_id)
    integer(limit, 1, 100)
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
        key=lambda s: s.skill_id,
    )
    selected = ordered[:limit]
    skills = tuple(s.skill_id for s in selected)
    states = {
        r.skill_id: revision._schedule(r)
        for r in session.scalars(
            select(RevisionState).where(
                RevisionState.user_id == scope.actor.user_id,
                RevisionState.skill_id.in_(skills),
            )
        )
    }
    summaries = (
        mastery.get_student_skill_summaries(
            session, scope.actor.user_id, skills, model_id
        )
        if skills
        else ()
    )
    if not skills:
        mastery.get_model_version(session, model_id)
    resources = _resources(scope, skills)
    return RoadmapRevisionPage(
        enrollment_id,
        enrollment.input_fingerprint,
        enrollment.role_version_id,
        enrollment.graph_version_id,
        tuple(
            RoadmapRevisionSkill(
                r.skill_id,
                r.is_required,
                r.semester,
                r.target,
                r.effort_minutes,
                states.get(r.skill_id),
                m,
                resources.get(r.skill_id, ()),
            )
            for r, m in zip(selected, summaries, strict=True)
        ),
        selected[-1].skill_id if len(ordered) > limit else None,
    )


def generate_weekly_report(
    scope: learning.StudentScope, week_start: date, as_of: datetime, *, command_id: UUID
) -> Report:
    session = learning._require(scope)
    user = scope.actor.user_id
    request = revision.report_request(user, command_id, week_start, as_of)
    try:
        with revision.command(session, user):
            replay = revision.existing_report(session, user, request)
            if replay:
                return replay
            operation = _begin(scope, request, "revision.report")
            sources = revision.report_sources(session, user, week_start, as_of)
            skills = tuple(UUID(s["skill_id"]) for s in sources[3]["schedules"])
            resources = _resources(scope, skills)
            report = revision.capture_report(
                session,
                user,
                request,
                missing_skills=tuple(s for s in skills if not resources.get(s)),
                sources=sources,
            )
            ops.append_outbox_event(
                session,
                "revision.report.created",
                SyntheticEvent(
                    schema_version=1, operation_id=report.id, outcome="succeeded"
                ),
                user_id=user,
                aggregate_id=report.id,
            )
            ops.complete_idempotent_operation(session, operation, report.id)
            return report
    except OperationsError as exc:
        raise RevisionError(exc.code) from None
