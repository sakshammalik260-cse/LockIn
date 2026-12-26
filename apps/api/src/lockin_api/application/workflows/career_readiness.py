"""FR-19 with FR-03/04/13/14: read-only career readiness diagnostics.

Evaluates observed mastery against one exact career role version. Attainment on assessed
skills is reported with its coverage. Overall career readiness stays unavailable.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, localcontext
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from lockin_api.application.workflows import student_learning as learning
from lockin_api.application.workflows.career_switching import _observations
from lockin_api.career import service as career
from lockin_api.career.switching import Observation, SwitchError, compare
from lockin_api.catalog.content_payloads import ContentError
from lockin_api.catalog.roadmap import build_roadmap
from lockin_api.catalog.roadmap_contracts import Roadmap, RoadmapError
from lockin_api.catalog.roles import MAX_REQUIREMENTS, MAX_REVISION
from lockin_api.intelligence import attainment
from lockin_api.intelligence import service as mastery
from lockin_api.intelligence.contracts import (
    MasteryError,
    canonical,
    decimal_text,
    fingerprint,
    probability,
)
from lockin_api.intelligence.revision_models import RevisionState
from lockin_api.learning.models import LessonProgress
from lockin_api.learning.progress_contracts import LearningError
from lockin_api.planning import service as planning

ALGORITHM = "career-readiness-diagnostics-v2"
# Product capabilities that do not yet produce approved evidence.
UNAVAILABLE_SOURCES = (
    "coding_execution",
    "github",
    "mock_interviews",
    "projects",
)
LIMITATIONS = (
    "Attainment covers assessed skills only and is not overall career readiness.",
    "Evidence coverage measures available observations, not proficiency.",
    "The 30% coverage and three-skill thresholds are synthetic, not validated.",
    "Not a hiring prediction, a guarantee or a judgement of ability.",
    "Mastery values are synthetic uncalibrated model output.",
    "Evidence counts are descriptive and are not calibrated confidence.",
    "Completed resources, scheduled tasks and due reviews are not evidence of mastery.",
    "This live result is not retained; later evidence or content changes alter it.",
)

Outcome = Literal[
    "meets_target",
    "below_target",
    "unknown",
    "excluded_only",
    "pending_reconstruction",
]
Action = Literal[
    "assess", "learn", "reconstruct", "prerequisites", "find_resource", "review"
]


class ReadinessError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class ReadinessRequest(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")
    role_version_id: UUID
    graph_version_id: UUID
    selected_optional_skill_ids: Annotated[
        tuple[UUID, ...], Field(max_length=MAX_REQUIREMENTS)
    ] = ()
    model_id: UUID
    # Both set: evaluate the enrollment's pinned roadmap. Both absent: the captured role.
    enrollment_id: UUID | None = None
    expected_revision: Annotated[int, Field(ge=1, le=MAX_REVISION)] | None = None

    @field_validator("selected_optional_skill_ids")
    @classmethod
    def normalize(cls, ids: tuple[UUID, ...]) -> tuple[UUID, ...]:
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate_optional_skill")
        return tuple(sorted(ids))

    @model_validator(mode="after")
    def paired(self) -> "ReadinessRequest":
        if (self.enrollment_id is None) != (self.expected_revision is None):
            raise ValueError("enrollment_revision_required")
        return self


@dataclass(frozen=True, slots=True)
class Activity:
    """Live facts beside mastery. None of them can change an outcome."""

    eligible_resources: frozenset[UUID] = frozenset()
    completed_resources: frozenset[UUID] = frozenset()
    pending_tasks: tuple[UUID, ...] = ()
    due_reviews: frozenset[UUID] = frozenset()


@dataclass(frozen=True, slots=True)
class UnmetPrerequisite:
    skill_id: UUID
    outcome: Outcome


@dataclass(frozen=True, slots=True)
class SkillReadiness:
    skill_id: UUID
    mandatory: bool
    semester: int
    weight: Decimal
    target: Decimal
    outcome: Outcome
    probability: Decimal | None
    gap: Decimal | None
    independent_count: int
    distinct_items: int
    assisted_count: int
    other_excluded_count: int
    estimate_revision: int
    evidence_fingerprint: str
    last_evidence_id: UUID | None
    unmet_prerequisites: tuple[UnmetPrerequisite, ...]
    eligible_resource_ids: tuple[UUID, ...]
    completed_resource_count: int
    pending_task_count: int
    review_due: bool
    actions: tuple[Action, ...]


@dataclass(frozen=True, slots=True)
class EvidenceCoverage:
    """Exact counts and weights; not proficiency and not a score."""

    skill_count: int
    observed_count: int
    meets_target_count: int
    below_target_count: int
    unknown_count: int
    excluded_only_count: int
    pending_reconstruction_count: int
    independent_evidence_count: int
    observed_weight: Decimal
    total_weight: Decimal
    missing_resource_count: int
    unmet_prerequisite_count: int


@dataclass(frozen=True, slots=True)
class OverallReadiness:
    """No complete evidence contract exists. Absence is never represented by zero."""

    value: None = None
    status: Literal["unavailable"] = "unavailable"
    reason: Literal["complete_contract_unavailable"] = "complete_contract_unavailable"


@dataclass(frozen=True, slots=True)
class EnrollmentReference:
    id: UUID
    revision: int
    status: str


@dataclass(frozen=True, slots=True)
class Readiness:
    schema_version: int
    algorithm_version: str
    role_version_id: UUID
    graph_version_id: UUID
    selected_optional_skill_ids: tuple[UUID, ...]
    enrollment: EnrollmentReference | None
    model_id: UUID
    model_version: str
    mastery_algorithm: str
    evaluated_at: datetime
    overall_readiness: OverallReadiness
    assessment: attainment.Assessment
    skills: tuple[SkillReadiness, ...]
    mandatory: EvidenceCoverage
    optional: EvidenceCoverage
    unavailable_sources: tuple[str, ...]
    mastery_fingerprint: str
    limitations: tuple[str, ...]


_READINESS = TypeAdapter(Readiness)


def encode_readiness(readiness: Readiness) -> str:
    """Canonical JSON; equal inputs give identical bytes."""
    return canonical(_READINESS.dump_python(readiness, mode="json"))


def _actions(
    outcome: Outcome, unmet: bool, resources: bool, due: bool
) -> tuple[Action, ...]:
    """Order within one skill is fixed; skills keep the approved roadmap order."""
    actions: list[Action] = []
    if outcome == "pending_reconstruction":
        actions.append("reconstruct")
    elif outcome != "meets_target":
        if unmet:
            actions.append("prerequisites")
        actions.append("learn" if outcome == "below_target" else "assess")
        if not resources:
            actions.append("find_resource")
    if due:
        actions.append("review")
    return tuple(actions)


def _coverage(skills: list[SkillReadiness]) -> EvidenceCoverage:
    outcomes = Counter(s.outcome for s in skills)
    observed = [s for s in skills if s.outcome in {"meets_target", "below_target"}]
    return EvidenceCoverage(
        len(skills),
        len(observed),
        outcomes["meets_target"],
        outcomes["below_target"],
        outcomes["unknown"],
        outcomes["excluded_only"],
        outcomes["pending_reconstruction"],
        sum(s.independent_count for s in skills),
        sum((s.weight for s in observed), Decimal(0)),
        sum((s.weight for s in skills), Decimal(0)),
        sum(not s.eligible_resource_ids for s in skills),
        sum(bool(s.unmet_prerequisites) for s in skills),
    )


def evaluate(
    roadmap: Roadmap,
    observations: tuple[Observation, ...],
    model: mastery.ModelRecord,
    evaluated_at: datetime,
    *,
    activity: Activity | None = None,
    enrollment: EnrollmentReference | None = None,
) -> Readiness:
    """Pure projection. Observations follow the roadmap's sorted skill identities."""
    activity = activity or Activity()
    for observation in observations:
        if (observation.status == "observed") != (observation.probability is not None):
            raise ReadinessError("observation_invalid")
        if observation.probability is not None:
            probability(observation.probability)
    # The approved comparison defines outcomes and gaps for one target.
    compared = {s.skill_id: s for s in compare(roadmap, roadmap, observations).skills}
    observed = {o.skill_id: o for o in observations}
    pending = Counter(activity.pending_tasks)
    outcomes: dict[UUID, Outcome] = {}
    for skill, row in compared.items():
        if row.outcome == "removed":
            raise ReadinessError("comparison_invalid")
        outcomes[skill] = row.outcome
    skills = []
    for item in roadmap.skills:
        required = item.requirement
        skill = required.skill_id
        evidence = observed[skill]
        unmet = tuple(
            UnmetPrerequisite(parent, outcomes[parent])
            for parent in sorted(item.prerequisite_skill_ids)
            if outcomes[parent] != "meets_target"
        )
        resources = {r.version_id for r in item.resources}
        eligible = tuple(sorted(resources & activity.eligible_resources))
        due = skill in activity.due_reviews
        skills.append(
            SkillReadiness(
                skill,
                required.is_required,
                required.semester,
                required.weight,
                required.target,
                outcomes[skill],
                evidence.probability,
                compared[skill].gap,
                evidence.independent_count,
                evidence.distinct_items,
                evidence.assisted_count,
                evidence.other_excluded_count,
                evidence.estimate_revision,
                evidence.evidence_fingerprint,
                evidence.last_evidence_id,
                unmet,
                eligible,
                len(resources & activity.completed_resources),
                pending[skill],
                due,
                _actions(outcomes[skill], bool(unmet), bool(eligible), due),
            )
        )
    with localcontext() as context:
        context.prec = 28
        mandatory = _coverage([s for s in skills if s.mandatory])
        optional = _coverage([s for s in skills if not s.mandatory])
        if mandatory.total_weight != roadmap.mandatory_weight_denominator:
            raise ReadinessError("denominator_mismatch")
    # Optional requirements never enter the three primary metrics.
    assessment = attainment.assess(
        tuple(
            attainment.MandatorySkill(
                s.skill_id,
                s.weight,
                s.target,
                s.probability,
                s.outcome == "pending_reconstruction",
            )
            for s in skills
            if s.mandatory
        )
    )
    return Readiness(
        2,
        ALGORITHM,
        roadmap.role_version_id,
        roadmap.graph_version_id,
        roadmap.selected_optional_skill_ids,
        enrollment,
        model.id,
        model.version,
        model.implementation_version,
        evaluated_at,
        OverallReadiness(),
        assessment,
        tuple(skills),
        mandatory,
        optional,
        UNAVAILABLE_SOURCES,
        fingerprint(
            {
                "algorithm": ALGORITHM,
                "roadmap": roadmap.input_fingerprint,
                "model": [str(model.id), model.config_fingerprint],
                "policy": attainment.POLICY_FINGERPRINT,
                "observations": [
                    [
                        str(o.skill_id),
                        o.status,
                        decimal_text(o.probability)
                        if o.probability is not None
                        else None,
                        o.estimate_revision,
                        o.evidence_fingerprint,
                    ]
                    for o in observations
                ],
            }
        ),
        LIMITATIONS,
    )


def _enrolled(
    session: Session, user: UUID, request: ReadinessRequest
) -> tuple[Roadmap, EnrollmentReference]:
    assert request.enrollment_id is not None
    row = career._owned(session, user, request.enrollment_id, snapshot=True)
    if row.revision != request.expected_revision:
        raise ReadinessError("enrollment_revision_changed")
    roadmap = build_roadmap(career._stored_inputs(row))
    if (
        row.role_version_id != request.role_version_id
        or row.graph_version_id != request.graph_version_id
        or roadmap.role_version_id != request.role_version_id
        or roadmap.graph_version_id != request.graph_version_id
        or roadmap.selected_optional_skill_ids != request.selected_optional_skill_ids
    ):
        raise ReadinessError("enrollment_pins_changed")
    return roadmap, EnrollmentReference(row.id, row.revision, row.status)


def _captured(scope: learning.StudentScope, request: ReadinessRequest) -> Roadmap:
    capture = scope._capture
    if capture is None:
        raise ReadinessError("capture_required")
    version = capture.role.version
    if (
        version.id != request.role_version_id
        or version.graph_id != request.graph_version_id
    ):
        raise ReadinessError("target_changed")
    if (
        tuple(sorted(capture.selected_optional_skill_ids))
        != request.selected_optional_skill_ids
    ):
        raise ReadinessError("selection_changed")
    try:
        return build_roadmap(
            learning._fresh_capture(scope, unavailable_code="target_unavailable")
        )
    except (LearningError, RoadmapError, ContentError) as error:
        raise ReadinessError(
            "target_unavailable"
            if str(error) in {"role_missing", "role_unavailable", "target_unavailable"}
            else "catalog_changed"
        ) from error


def _activity(
    session: Session,
    user: UUID,
    roadmap: Roadmap,
    skills: tuple[UUID, ...],
    now: datetime,
    *,
    verified: bool,
) -> Activity:
    """``verified`` resources were already loaded and checked under this lock."""
    ids = tuple(sorted({r.version_id for s in roadmap.skills for r in s.resources}))
    if verified:
        eligible = frozenset(
            r.version_id
            for s in roadmap.skills
            for r in s.resources
            if r.currently_eligible
        )
    else:
        available = learning._availability(session, ids) if ids else {}
        eligible = frozenset(v for v, valid in available.items() if valid)
    completed = (
        session.scalars(
            select(LessonProgress.version_id).where(
                LessonProgress.user_id == user,
                LessonProgress.version_id.in_(ids),
                LessonProgress.status == "completed",
            )
        )
        if ids
        else ()
    )
    due = session.scalars(
        select(RevisionState.skill_id).where(
            RevisionState.user_id == user,
            RevisionState.skill_id.in_(skills),
            RevisionState.due_at <= now,
        )
    )
    active = planning.active_plan(session, user)
    tasks = planning.pending_tasks(session, active.id) if active else ()
    return Activity(
        eligible,
        frozenset(completed),
        tuple(skill for _, skill, _ in tasks),
        frozenset(due),
    )


def evaluate_readiness(
    scope: learning.StudentScope, request: ReadinessRequest
) -> Readiness:
    """Evaluate one exact role version for the bound student. Writes nothing.

    The scope holds the student's lock, so enrollment, estimates, schedules and plans
    cannot change during the evaluation. Catalog rows are locked for a captured role
    only; an enrollment uses its immutable snapshot plus a live eligibility read.
    """
    session = learning._require(scope)
    try:
        request = ReadinessRequest.model_validate(
            request.model_dump(mode="python", warnings=False)
        )
    except (AttributeError, ValidationError):
        raise ReadinessError("request_invalid") from None
    user = scope.actor.user_id
    try:
        with mastery.command(session, user):
            enrollment = None
            if request.enrollment_id is None:
                roadmap = _captured(scope, request)
            else:
                roadmap, enrollment = _enrolled(session, user, request)
            model = mastery.get_model_version(session, request.model_id)
            skills = tuple(sorted(s.requirement.skill_id for s in roadmap.skills))
            observations = _observations(session, user, skills, model.id)
            now = planning.clock(session)
            return evaluate(
                roadmap,
                observations,
                model,
                now,
                activity=_activity(
                    session,
                    user,
                    roadmap,
                    skills,
                    now,
                    verified=enrollment is None,
                ),
                enrollment=enrollment,
            )
    except (MasteryError, SwitchError) as error:
        raise ReadinessError(error.code) from None
    except (career.CareerError, LearningError, RoadmapError, ContentError) as error:
        raise ReadinessError(str(error)) from None
