"""FR-16 / FR-10 corrective: planning composition over authoritative domain inputs.

Inputs come only from owner contracts: the enrollment's pinned roadmap snapshot
(career/catalog), skill estimates and accepted evidence (intelligence), revision
due state (intelligence), catalog eligibility (learning/catalog), and planning's
own availability/commitments. Plans never award mastery, never permit learning
activity by themselves and never change evidence.

Command identity (Task 005.7A clarification 13):
- candidate creation: durable, permanent per student (``plan_versions.command_id``);
- confirmation and task status: naturally idempotent state transitions;
- availability replacement and commitment create/delete: time-bounded operational
  idempotency only (``operations.idempotency_keys``, 24 h). After expiry a retry is
  evaluated as a new command: availability CAS then reports a revision conflict and
  a commitment create inserts a new commitment.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import Field
from sqlalchemy import select, text

from lockin_api.application.workflows import revision_engine
from lockin_api.application.workflows import student_learning as learning
from lockin_api.career import service as career
from lockin_api.catalog.models import ContentItem, ContentSkill, ContentVersion
from lockin_api.catalog.roadmap import build_roadmap
from lockin_api.catalog.roadmap_contracts import RoadmapError
from lockin_api.intelligence import service as mastery
from lockin_api.intelligence.contracts import MasteryError, fingerprint
from lockin_api.intelligence.revision_contracts import RevisionError
from lockin_api.intelligence.revision_models import RevisionState
from lockin_api.operations import service as ops
from lockin_api.operations.contracts import (
    OperationContract,
    OperationsError,
    StrictPayload,
    SyntheticEvent,
)
from lockin_api.planning import service as planning
from lockin_api.planning.contracts import (
    INPUTS_SCHEMA,
    MAX_INPUT_BYTES,
    RELEVANCE,
    SLOT,
    Backlog,
    CarryOver,
    Commitment,
    Overrides,
    PlanInputs,
    PlannedTask,
    PlanningError,
    SchedulerConfig,
    SkillInput,
    Window,
    decimal_text,
    identifier,
    instant,
    normalize_availability,
    stamp,
    validate_commitment,
    zone,
)
from lockin_api.planning.models import PlanTask, PlanVersion
from lockin_api.planning.scheduler import build_schedule, validate_schedule
from lockin_api.planning.service import breakdown_bytes

RESOURCE_BATCH = 100


class PlanningRequest(StrictPayload):
    request_fingerprint: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


OPERATIONS = (
    OperationContract("planning.availability", PlanningRequest),
    OperationContract("planning.commitment", PlanningRequest),
    OperationContract("planning.candidate", PlanningRequest),
    OperationContract("planning.confirm", PlanningRequest),
    OperationContract("planning.task", PlanningRequest),
)


def _begin(scope: learning.StudentScope, request: dict, name: str):
    command_id = UUID(request["command_id"])
    return ops.begin_idempotent_operation(
        learning._require(scope),
        scope.actor.user_id,
        name,
        command_id.hex,
        PlanningRequest(
            schema_version=1,
            operation_id=command_id,
            request_fingerprint=fingerprint(request),
        ),
        user_id=scope.actor.user_id,
        catalogue=OPERATIONS,
    )


def _event(session, user: UUID, name: str, aggregate: UUID) -> None:
    ops.append_outbox_event(
        session,
        name,
        SyntheticEvent(schema_version=1, operation_id=aggregate, outcome="succeeded"),
        user_id=user,
        aggregate_id=aggregate,
    )


# ------------------------------------------------------------------------------ views


@dataclass(frozen=True, slots=True)
class AvailabilityView:
    revision: int
    windows: tuple[Window, ...]
    replayed: bool = False


@dataclass(frozen=True, slots=True)
class CommitmentView:
    commitment: Commitment
    replayed: bool = False


@dataclass(frozen=True, slots=True)
class TaskView:
    id: UUID
    task: PlannedTask
    state: str


@dataclass(frozen=True, slots=True)
class PlanView:
    id: UUID
    version: int
    state: str
    enrollment_id: UUID
    graph_id: UUID
    model_id: UUID | None
    prior_plan_id: UUID | None
    horizon_start: datetime
    horizon_end: datetime
    input_hash: str
    tasks: tuple[TaskView, ...]
    backlog: tuple[Backlog, ...]
    carry_over: dict[str, str]
    replayed: bool = False


def _view(session, row: PlanVersion, *, replayed: bool = False) -> PlanView:
    rows = session.scalars(
        select(PlanTask).where(PlanTask.plan_id == row.id).order_by(PlanTask.ordinal)
    ).all()
    tasks = planning.plan_tasks(session, row.id)
    backlog = planning.decode_backlog(row)
    carried = {
        str(t.provenance["carried_from"])
        for t in tasks
        if "carried_from" in t.provenance
    }
    remaining = {(str(b.skill_id), k) for b in backlog for k in b.remaining}
    dispositions = {}
    for entry in row.inputs.get("carry_over", ()):
        if entry["task_id"] in carried:
            dispositions[entry["task_id"]] = "regenerated"
        elif (entry["skill_id"], entry["kind"]) in remaining:
            dispositions[entry["task_id"]] = "backlog"
        else:
            dispositions[entry["task_id"]] = "satisfied"
    return PlanView(
        row.id,
        row.version,
        row.state,
        row.enrollment_id,
        row.graph_id,
        row.model_id,
        row.prior_plan_id,
        instant(row.horizon_start),
        instant(row.horizon_end),
        row.input_hash,
        tuple(TaskView(r.id, t, r.state) for r, t in zip(rows, tasks, strict=True)),
        backlog,
        dispositions,
        replayed,
    )


# ---------------------------------------------------------------- authoritative inputs


@dataclass(frozen=True, slots=True)
class Gathered:
    inputs: PlanInputs
    document: dict[str, object]
    graph_id: UUID
    enrollment_id: UUID


def _lessons(scope, skills: tuple[UUID, ...]) -> dict[UUID, tuple[UUID, ...]]:
    session = learning._require(scope)
    found: dict[UUID, tuple[UUID, ...]] = {}
    for offset in range(0, len(skills), RESOURCE_BATCH):
        batch = skills[offset : offset + RESOURCE_BATCH]
        rows = list(
            session.execute(
                select(ContentSkill.skill_id, ContentVersion.id)
                .join(
                    ContentVersion, ContentVersion.id == ContentSkill.content_version_id
                )
                .join(ContentItem, ContentItem.id == ContentVersion.item_id)
                .where(
                    ContentSkill.skill_id.in_(batch),
                    ContentVersion.state == "published",
                    ContentItem.kind == "lesson",
                )
                .order_by(ContentSkill.skill_id, ContentVersion.id)
                .limit(513)
            )
        )
        if len(rows) > 512:
            raise PlanningError("plan_limit")
        available = (
            learning._availability(session, tuple(sorted({r[1] for r in rows})))
            if rows
            else {}
        )
        for skill in batch:
            found[skill] = tuple(
                v for s, v in rows if s == skill and available.get(v, False)
            )
    return found


def _quizzes(scope, skills: tuple[UUID, ...]) -> dict[UUID, tuple[UUID, ...]]:
    try:
        return revision_engine._resources(scope, skills)
    except RevisionError:
        raise PlanningError("plan_limit") from None


def _failed_evidence(session, user: UUID, skills: tuple[UUID, ...]) -> dict[UUID, UUID]:
    """Latest accepted independent observation per skill, when it was incorrect."""
    rows = session.execute(
        text(
            "SELECT DISTINCT ON (skill_id) skill_id,id,correct FROM lockin.evidence_events "
            "WHERE user_id=:u AND skill_id=ANY(:s) AND independent "
            "ORDER BY skill_id,event_seq DESC"
        ),
        {"u": user, "s": list(skills)},
    ).all()
    return {r.skill_id: r.id for r in rows if r.correct is False}


def _estimates(session, user: UUID, skills: tuple[UUID, ...], model_id: UUID):
    found = {}
    for offset in range(0, len(skills), 100):
        batch = skills[offset : offset + 100]
        try:
            summaries = mastery.get_student_skill_summaries(
                session, user, batch, model_id
            )
        except MasteryError as exc:
            raise PlanningError(exc.code) from None
        for skill, s in zip(batch, summaries, strict=True):
            found[skill] = s
    if not skills:
        try:
            mastery.get_model_version(session, model_id)
        except MasteryError as exc:
            raise PlanningError(exc.code) from None
    return found


def decode_overrides(value: dict) -> Overrides:
    try:
        relevance = {UUID(k): Decimal(v) for k, v in value["relevance"].items()}
        excluded = frozenset(UUID(s) for s in value["excluded_optional"])
        order = tuple(UUID(s) for s in value["preference_order"])
    except (KeyError, ValueError, TypeError, AttributeError):
        raise PlanningError("override_invalid") from None
    if any(v not in RELEVANCE for v in relevance.values()):
        raise PlanningError("override_invalid")
    return Overrides(relevance, excluded, order)


def gather(
    scope: learning.StudentScope,
    *,
    enrollment_id: UUID,
    model_id: UUID,
    horizon_start: datetime,
    overrides: Overrides,
    config: SchedulerConfig,
    prior: PlanVersion | None,
) -> Gathered:
    """Read every input that materially affects planning, under the student lock."""
    session = learning._require(scope)
    user = scope.actor.user_id
    identifier(enrollment_id)
    identifier(model_id)
    planning.share_enrollment(session, user, enrollment_id)
    try:
        enrollment = career._owned(session, user, enrollment_id, snapshot=True)
        roadmap = build_roadmap(career._stored_inputs(enrollment))
    except (career.CareerError, RoadmapError):
        raise PlanningError("enrollment_invalid") from None
    if enrollment.status != "active":
        raise PlanningError("enrollment_invalid")
    rows = roadmap.skills
    if not rows:
        raise PlanningError("enrollment_invalid")
    universe = {r.requirement.skill_id for r in rows}
    for r in rows:
        # Catalog contract: every prerequisite is itself an explicit requirement.
        if any(p not in universe for p in r.prerequisite_skill_ids):
            raise PlanningError("enrollment_invalid")
    skills = tuple(sorted(universe, key=lambda s: s.bytes))
    timezone, availability_revision = planning.profile(session, user)
    zone(timezone)
    start = instant(horizon_start)
    end = start + timedelta(days=config.horizon_days)
    _, windows = planning.read_availability(session, user)
    commitments = planning.commitments_between(session, user, start, end)
    estimates = _estimates(session, user, skills, model_id)
    failed = _failed_evidence(session, user, skills)
    states = {
        r.skill_id: r
        for r in session.scalars(
            select(RevisionState).where(
                RevisionState.user_id == user, RevisionState.skill_id.in_(skills)
            )
        )
    }
    lessons = _lessons(scope, skills)
    quizzes = _quizzes(scope, skills)
    carry = (
        tuple(
            CarryOver(task_id, skill, kind)
            for task_id, skill, kind in planning.pending_tasks(session, prior.id)
        )
        if prior is not None
        else ()
    )
    inputs_skills = []
    mastery_doc = {}
    for r in sorted(rows, key=lambda x: x.requirement.skill_id.bytes):
        q = r.requirement
        summary = estimates[q.skill_id]
        observed = summary.status == "observed"
        probability = summary.estimate.probability if observed else None
        state = states.get(q.skill_id)
        inputs_skills.append(
            SkillInput(
                q.skill_id,
                q.weight,
                q.target,
                q.semester,
                q.effort_minutes,
                q.is_required,
                tuple(sorted(r.prerequisite_skill_ids, key=lambda p: p.bytes)),
                probability,
                (failed[q.skill_id],) if q.skill_id in failed else (),
                instant(state.due_at) if state is not None else None,
                {
                    "lesson": lessons.get(q.skill_id, ()),
                    "assessment": quizzes.get(q.skill_id, ()),
                    "diagnostic": quizzes.get(q.skill_id, ()),
                },
            )
        )
        mastery_doc[str(q.skill_id)] = {
            "status": summary.status,
            "probability": None if probability is None else decimal_text(probability),
            "estimate_revision": summary.estimate.revision,
            "last_event_seq": summary.estimate.last_event_seq,
        }
    inputs = PlanInputs(
        start,
        timezone,
        windows,
        commitments,
        tuple(inputs_skills),
        config,
        overrides,
        carry,
    )
    document: dict[str, object] = {
        "schema": INPUTS_SCHEMA,
        "horizon": [stamp(start), stamp(end)],
        "timezone": timezone,
        "scheduler": config.fingerprint(),
        "availability": {
            "revision": availability_revision,
            "windows": [w.encode() for w in windows],
        },
        "commitments": [c.encode() for c in commitments],
        "enrollment": {
            "id": str(enrollment.id),
            "revision": enrollment.revision,
            "status": enrollment.status,
            "role_version_id": str(enrollment.role_version_id),
            "graph_version_id": str(enrollment.graph_version_id),
            "input_fingerprint": enrollment.input_fingerprint,
        },
        "requirements": [
            {
                "skill_id": str(s.skill_id),
                "weight": decimal_text(s.weight),
                "target": decimal_text(s.target),
                "semester": s.semester,
                "effort_minutes": s.effort_minutes,
                "is_required": s.is_required,
                "parents": [str(p) for p in s.parents],
            }
            for s in inputs_skills
        ],
        "model_id": str(model_id),
        "mastery": mastery_doc,
        "failed_evidence": {str(k): str(v) for k, v in sorted(failed.items())},
        "revision": {
            str(k): {"revision": v.revision, "due_at": stamp(v.due_at)}
            for k, v in sorted(states.items())
        },
        "content": {
            str(s.skill_id): {
                k: [str(v) for v in s.content[k]] for k in sorted(s.content)
            }
            for s in inputs_skills
        },
        "prior_plan": None
        if prior is None
        else {"id": str(prior.id), "version": prior.version},
        "carry_over": [
            {"task_id": str(c.task_id), "skill_id": str(c.skill_id), "kind": c.kind}
            for c in carry
        ],
        "overrides": overrides.encode(),
    }
    if breakdown_bytes(document) > MAX_INPUT_BYTES:
        raise PlanningError("plan_size_limit")
    return Gathered(inputs, document, enrollment.graph_version_id, enrollment.id)


def horizon_from(now: datetime) -> datetime:
    """Next 15-minute UTC boundary at or after trusted command time."""
    now = instant(now)
    floor = now.replace(minute=now.minute - now.minute % 15, second=0, microsecond=0)
    return floor if floor == now else floor + SLOT


# ------------------------------------------------------------------------- commands


def put_availability(
    scope: learning.StudentScope,
    entries: list | tuple,
    *,
    expected_revision: int,
    command_id: UUID,
) -> AvailabilityView:
    session = learning._require(scope)
    user = scope.actor.user_id
    identifier(command_id)
    try:
        windows = normalize_availability(entries)
        request = {
            "namespace": "planning.availability.v1",
            "user_id": str(user),
            "command_id": str(command_id),
            "expected_revision": expected_revision,
            "windows": [w.encode() for w in windows],
        }
        with planning.command(session, user):
            operation = _begin(scope, request, "planning.availability")
            if operation.replay:
                revision, current = planning.read_availability(session, user)
                return AvailabilityView(revision, current, replayed=True)
            revision, stored = planning.replace_availability(
                session, user, entries, expected_revision
            )
            _event(session, user, "planning.availability.replaced", command_id)
            ops.complete_idempotent_operation(session, operation, command_id)
            return AvailabilityView(revision, stored)
    except OperationsError as exc:
        raise PlanningError(exc.code) from None


def get_availability(scope: learning.StudentScope) -> AvailabilityView:
    session = learning._require(scope)
    revision, windows = planning.read_availability(session, scope.actor.user_id)
    return AvailabilityView(revision, windows)


def add_commitment(
    scope: learning.StudentScope,
    *,
    kind: str,
    title: str,
    is_fixed: bool,
    starts_at: datetime,
    ends_at: datetime,
    command_id: UUID,
) -> CommitmentView:
    session = learning._require(scope)
    user = scope.actor.user_id
    identifier(command_id)
    k, t, fixed, start, end = validate_commitment(
        kind, title, is_fixed, starts_at, ends_at
    )
    request = {
        "namespace": "planning.commitment.v1",
        "action": "create",
        "user_id": str(user),
        "command_id": str(command_id),
        "kind": k,
        "title": t,
        "is_fixed": fixed,
        "starts_at": stamp(start),
        "ends_at": stamp(end),
    }
    try:
        with planning.command(session, user):
            operation = _begin(scope, request, "planning.commitment")
            if operation.replay:
                assert operation.result_ref is not None
                found = [
                    c
                    for c in planning.commitments_by_id(
                        session, user, (operation.result_ref,)
                    )
                ]
                if not found:
                    raise PlanningError("not_found")
                return CommitmentView(found[0], replayed=True)
            created = planning.create_commitment(
                session,
                user,
                kind=k,
                title=t,
                is_fixed=fixed,
                starts_at=start,
                ends_at=end,
            )
            _event(session, user, "planning.commitment.changed", created.id)
            ops.complete_idempotent_operation(session, operation, created.id)
            return CommitmentView(created)
    except OperationsError as exc:
        raise PlanningError(exc.code) from None


def remove_commitment(
    scope: learning.StudentScope, commitment_id: UUID, *, command_id: UUID
) -> bool:
    """Returns True when this call deleted it, False on an operational replay."""
    session = learning._require(scope)
    user = scope.actor.user_id
    identifier(command_id)
    identifier(commitment_id)
    request = {
        "namespace": "planning.commitment.v1",
        "action": "delete",
        "user_id": str(user),
        "command_id": str(command_id),
        "commitment_id": str(commitment_id),
    }
    try:
        with planning.command(session, user):
            operation = _begin(scope, request, "planning.commitment")
            if operation.replay:
                return False
            planning.delete_commitment(session, user, commitment_id)
            _event(session, user, "planning.commitment.changed", commitment_id)
            ops.complete_idempotent_operation(session, operation, commitment_id)
            return True
    except OperationsError as exc:
        raise PlanningError(exc.code) from None


def _candidate_request(
    user: UUID,
    command_id: UUID,
    enrollment_id: UUID,
    model_id: UUID,
    overrides: Overrides,
    config: SchedulerConfig,
) -> dict[str, object]:
    return {
        "namespace": "planning.candidate.v1",
        "user_id": str(user),
        "command_id": str(command_id),
        "enrollment_id": str(enrollment_id),
        "model_id": str(model_id),
        "overrides": overrides.encode(),
        "scheduler": config.fingerprint(),
    }


def create_plan_candidate(
    scope: learning.StudentScope,
    enrollment_id: UUID,
    model_id: UUID,
    *,
    command_id: UUID,
    overrides: Overrides | None = None,
    config: SchedulerConfig | None = None,
) -> PlanView:
    """Build an immutable draft; the active plan is untouched until confirmation."""
    session = learning._require(scope)
    user = scope.actor.user_id
    identifier(command_id)
    overrides = overrides or Overrides()
    config = config or SchedulerConfig()
    request = _candidate_request(
        user, command_id, enrollment_id, model_id, overrides, config
    )
    try:
        with planning.command(session, user):
            existing = planning.plan_by_command(session, user, command_id)
            if existing is not None:
                if existing.command_fingerprint != fingerprint(request):
                    raise PlanningError("idempotency_conflict")
                return _view(session, existing, replayed=True)
            operation = _begin(scope, request, "planning.candidate")
            prior = planning.active_plan(session, user)
            gathered = gather(
                scope,
                enrollment_id=enrollment_id,
                model_id=model_id,
                horizon_start=horizon_from(planning.clock(session)),
                overrides=overrides,
                config=config,
                prior=prior,
            )
            schedule = build_schedule(gathered.inputs)
            validate_schedule(gathered.inputs, schedule.tasks, schedule.backlog)
            values: dict[str, object] = {
                "enrollment_id": gathered.enrollment_id,
                "graph_id": gathered.graph_id,
                "model_id": model_id,
                "prior_plan_id": prior.id if prior else None,
                "version": planning.next_version(session, user),
                "reason": "candidate:" + ("replan" if prior else "initial"),
                "input_hash": fingerprint(gathered.document),
                "unscheduled_skill_ids": [b.skill_id for b in schedule.backlog],
                "backlog_reasons": {
                    str(b.skill_id): b.encode() for b in schedule.backlog
                },
                "horizon_start": gathered.inputs.horizon_start,
                "horizon_end": gathered.inputs.horizon_end,
                "timezone": gathered.inputs.timezone,
                "scheduler_config": config.encode(),
                "scheduler_config_fingerprint": config.fingerprint(),
                "inputs": gathered.document,
                "command_id": command_id,
                "command_fingerprint": fingerprint(request),
            }
            plan_id = planning.insert_plan(
                session,
                user,
                values=values,
                tasks=schedule.tasks,
                graph_id=gathered.graph_id,
            )
            _event(session, user, "planning.plan.drafted", plan_id)
            ops.complete_idempotent_operation(session, operation, plan_id)
            return _view(session, planning.owned_plan(session, user, plan_id))
    except OperationsError as exc:
        raise PlanningError(exc.code) from None


def _stale(reason: str) -> PlanningError:
    return PlanningError("stale_candidate", reason)


def confirm_plan(
    scope: learning.StudentScope, plan_id: UUID, *, command_id: UUID
) -> PlanView:
    """Atomic CAS confirmation; independent validation against fresh inputs."""
    session = learning._require(scope)
    user = scope.actor.user_id
    identifier(command_id)
    identifier(plan_id)
    request = {
        "namespace": "planning.confirm.v1",
        "user_id": str(user),
        "command_id": str(command_id),
        "plan_id": str(plan_id),
    }
    try:
        with planning.command(session, user):
            draft = planning.owned_plan(session, user, plan_id, lock=True)
            if draft.state == "active":
                return _view(session, draft, replayed=True)  # naturally idempotent
            if draft.state != "draft":
                raise PlanningError("invalid_transition")
            operation = _begin(scope, request, "planning.confirm")
            active = planning.active_plan(session, user, lock=True)
            if draft.prior_plan_id != (active.id if active else None):
                raise _stale("prior_changed")
            now = planning.clock(session)
            tasks = planning.plan_tasks(session, draft.id)
            if (tasks and tasks[0].starts_at < now) or (
                not tasks and instant(draft.horizon_end) <= now
            ):
                raise _stale("elapsed")
            config = SchedulerConfig.decode(draft.scheduler_config)
            gathered = gather(
                scope,
                enrollment_id=draft.enrollment_id,
                model_id=draft.model_id,  # type: ignore[arg-type]
                horizon_start=instant(draft.horizon_start),
                overrides=decode_overrides(draft.inputs["overrides"]),
                config=config,
                prior=active,
            )
            if fingerprint(gathered.document) != draft.input_hash:
                raise _stale("inputs_changed")
            validate_schedule(gathered.inputs, tasks, planning.decode_backlog(draft))
            planning.activate(session, draft, active)
            _event(session, user, "planning.plan.activated", draft.id)
            ops.complete_idempotent_operation(session, operation, draft.id)
            return _view(session, planning.owned_plan(session, user, draft.id))
    except OperationsError as exc:
        raise PlanningError(exc.code) from None


def get_plan(scope: learning.StudentScope, plan_id: UUID) -> PlanView:
    session = learning._require(scope)
    return _view(session, planning.owned_plan(session, scope.actor.user_id, plan_id))


def get_active_plan(scope: learning.StudentScope) -> PlanView | None:
    session = learning._require(scope)
    row = planning.active_plan(session, scope.actor.user_id)
    return None if row is None else _view(session, row)


def set_task_status(
    scope: learning.StudentScope, task_id: UUID, target: str, *, command_id: UUID
) -> TaskView:
    """pending -> done | skipped on the active plan only; never awards mastery."""
    session = learning._require(scope)
    user = scope.actor.user_id
    identifier(command_id)
    if target not in ("done", "skipped"):
        raise PlanningError("invalid_transition")
    request = {
        "namespace": "planning.task.v1",
        "user_id": str(user),
        "command_id": str(command_id),
        "task_id": str(task_id),
        "target": target,
    }
    try:
        with planning.command(session, user):
            row = planning.task_row(session, user, task_id)
            plan = planning.owned_plan(session, user, row.plan_id)
            if row.state == target:
                return _task_view(session, row.id)  # naturally idempotent
            if row.state != "pending" or plan.state != "active":
                raise PlanningError("invalid_transition")
            operation = _begin(scope, request, "planning.task")
            planning.change_task_state(session, row, target)
            _event(session, user, "planning.task.status_changed", row.id)
            ops.complete_idempotent_operation(session, operation, row.id)
            return _task_view(session, row.id)
    except OperationsError as exc:
        raise PlanningError(exc.code) from None


def _task_view(session, task_id: UUID) -> TaskView:
    r = session.scalar(
        select(PlanTask)
        .where(PlanTask.id == task_id)
        .execution_options(populate_existing=True)
    )
    assert r is not None
    return TaskView(
        r.id,
        PlannedTask(
            r.ordinal,
            r.skill_id,
            r.kind,
            instant(r.starts_at),
            instant(r.ends_at),
            r.version_id,
            r.priority,
            r.reason,
            r.provenance,
        ),
        r.state,
    )
