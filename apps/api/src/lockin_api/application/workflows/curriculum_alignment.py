"""FR-04/FR-25 with FR-03/13: read-only curriculum-to-career comparison.

An explicit mapping says that a subject names a skill. It is not evidence of depth,
mastery or completion, and it never changes a requirement, estimate, enrollment or plan.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    field_validator,
)

from lockin_api.application.workflows import student_learning as learning
from lockin_api.application.workflows.career_switching import _observations
from lockin_api.campus import curriculum
from lockin_api.campus.curriculum import SubjectVersion
from lockin_api.campus.service import CampusError, command
from lockin_api.career.switching import Observation, SkillComparison, compare
from lockin_api.catalog.content_payloads import ContentError
from lockin_api.catalog.roadmap import build_roadmap
from lockin_api.catalog.roadmap_contracts import Roadmap, RoadmapError, RoadmapInputs
from lockin_api.catalog.roles import MAX_REQUIREMENTS
from lockin_api.intelligence import service as mastery
from lockin_api.intelligence.contracts import (
    MasteryError,
    canonical,
    decimal_text,
    fingerprint,
)
from lockin_api.learning.progress_contracts import LearningError

ALGORITHM = "curriculum-alignment-v1"
MAX_SELECTED = 128
LIMITATIONS = (
    "A mapping is not evidence of depth, mastery or completion.",
    "Mastery and content eligibility are live and are not retained with this result.",
    "The caller must supply the exact subject versions for every comparison.",
    "Declared effort is not reduced by curriculum mappings.",
)


class AlignmentError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class AlignmentRequest(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")
    subject_version_ids: Annotated[
        tuple[UUID, ...], Field(min_length=1, max_length=MAX_SELECTED)
    ]
    role_version_id: UUID
    graph_version_id: UUID
    selected_optional_skill_ids: Annotated[
        tuple[UUID, ...], Field(max_length=MAX_REQUIREMENTS)
    ] = ()
    model_id: UUID

    @field_validator("subject_version_ids", "selected_optional_skill_ids")
    @classmethod
    def normalize(cls, ids: tuple[UUID, ...]) -> tuple[UUID, ...]:
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate_identifier")
        return tuple(sorted(ids))


@dataclass(frozen=True, slots=True)
class SubjectReference:
    version_id: UUID
    lineage_id: UUID
    institution_id: UUID | None
    version: int
    title: str
    term: int
    mapped_skill_count: int


@dataclass(frozen=True, slots=True)
class AlignedSkill:
    """Curriculum mapping and observed mastery are independent dimensions."""

    skill_id: UUID
    mandatory: bool
    semester: int
    target: Decimal
    subject_version_ids: tuple[UUID, ...]
    prerequisite: bool
    outcome: Literal[
        "meets_target",
        "below_target",
        "unknown",
        "excluded_only",
        "pending_reconstruction",
    ]
    next_action: Literal["assess", "learn", "reconstruct", "none"]
    probability: Decimal | None
    gap: Decimal | None
    has_eligible_content: bool

    @property
    def mapped(self) -> bool:
        return bool(self.subject_version_ids)

    @property
    def additional_prerequisite(self) -> bool:
        """A career prerequisite that no selected subject maps."""
        return self.prerequisite and not self.mapped


@dataclass(frozen=True, slots=True)
class OutsideSkill:
    """Mapped by the curriculum, but not among the selected career requirements."""

    skill_id: UUID
    subject_version_ids: tuple[UUID, ...]
    unselected_optional: bool


@dataclass(frozen=True, slots=True)
class MappingCoverage:
    """Counts of explicit mappings; not a readiness or depth score."""

    mandatory_mapped: int
    mandatory_total: int
    optional_mapped: int
    optional_total: int


@dataclass(frozen=True, slots=True)
class Alignment:
    schema_version: int
    algorithm_version: str
    subjects: tuple[SubjectReference, ...]
    skills: tuple[AlignedSkill, ...]
    outside_requirements: tuple[OutsideSkill, ...]
    coverage: MappingCoverage
    roadmap: Roadmap
    model_id: UUID
    model_version: str
    mastery_algorithm: str
    mapping_fingerprint: str
    input_fingerprint: str
    limitations: tuple[str, ...]


_ALIGNMENT = TypeAdapter(Alignment)


def encode_alignment(alignment: Alignment) -> str:
    """Canonical JSON; equal inputs give identical bytes."""
    return canonical(_ALIGNMENT.dump_python(alignment, mode="json"))


def _mapping_fingerprint(subjects: tuple[SubjectVersion, ...]) -> str:
    """Reproducible from retained immutable versions alone."""
    return fingerprint(
        [
            {
                "id": str(s.id),
                "lineage_id": str(s.lineage_id),
                "institution_id": str(s.institution_id) if s.institution_id else None,
                "version": s.version,
                "title": s.title,
                "term": s.term,
                "skill_ids": [str(skill) for skill in s.skill_ids],
            }
            for s in subjects
        ]
    )


def _aligned(
    row: SkillComparison,
    observation: Observation,
    semester: int,
    subjects: tuple[UUID, ...],
    content: bool,
) -> AlignedSkill:
    if row.mandatory is None or row.target is None or row.outcome == "removed":
        raise AlignmentError("comparison_invalid")
    return AlignedSkill(
        row.skill_id,
        row.mandatory,
        semester,
        row.target,
        subjects,
        row.prerequisite,
        row.outcome,
        row.next_action,
        observation.probability,
        row.gap,
        content,
    )


def align(
    subjects: tuple[SubjectVersion, ...],
    roadmap: Roadmap,
    observations: tuple[Observation, ...],
    model: mastery.ModelRecord,
    role_skill_ids: frozenset[UUID],
) -> Alignment:
    """Pure projection. Observations follow the roadmap's sorted skill identities."""
    if len({s.lineage_id for s in subjects}) != len(subjects):
        raise AlignmentError("subject_version_conflict")
    subjects = tuple(sorted(subjects, key=lambda s: s.id))
    by_skill: dict[UUID, list[UUID]] = {}
    for subject in subjects:
        for skill in subject.skill_ids:
            by_skill.setdefault(skill, []).append(subject.id)
    planned = {s.requirement.skill_id: s for s in roadmap.skills}
    # The approved comparison defines outcomes, gaps and next actions for one target.
    compared = compare(roadmap, roadmap, observations).skills
    skills = tuple(
        _aligned(
            row,
            observation,
            planned[row.skill_id].requirement.semester,
            tuple(by_skill.get(row.skill_id, ())),
            bool(planned[row.skill_id].resources),
        )
        for row, observation in zip(compared, observations, strict=True)
    )
    mandatory = [s for s in skills if s.mandatory]
    optional = [s for s in skills if not s.mandatory]
    mapping = _mapping_fingerprint(subjects)
    return Alignment(
        1,
        ALGORITHM,
        tuple(
            SubjectReference(
                s.id,
                s.lineage_id,
                s.institution_id,
                s.version,
                s.title,
                s.term,
                len(s.skill_ids),
            )
            for s in subjects
        ),
        skills,
        tuple(
            OutsideSkill(skill, tuple(by_skill[skill]), skill in role_skill_ids)
            for skill in sorted(by_skill.keys() - planned.keys())
        ),
        MappingCoverage(
            sum(s.mapped for s in mandatory),
            len(mandatory),
            sum(s.mapped for s in optional),
            len(optional),
        ),
        roadmap,
        model.id,
        model.version,
        model.implementation_version,
        mapping,
        fingerprint(
            {
                "algorithm": ALGORITHM,
                "mapping": mapping,
                "roadmap": roadmap.input_fingerprint,
                "model": [str(model.id), model.config_fingerprint],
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


def _target(scope: learning.StudentScope, request: AlignmentRequest) -> RoadmapInputs:
    capture = scope._capture
    if capture is None:
        raise AlignmentError("capture_required")
    version = capture.role.version
    if (
        version.id != request.role_version_id
        or version.graph_id != request.graph_version_id
    ):
        raise AlignmentError("target_changed")
    if (
        tuple(sorted(capture.selected_optional_skill_ids))
        != request.selected_optional_skill_ids
    ):
        raise AlignmentError("selection_changed")
    try:
        return learning._fresh_capture(scope, unavailable_code="target_unavailable")
    except (LearningError, RoadmapError, ContentError) as error:
        raise AlignmentError(
            "target_unavailable"
            if str(error) in {"role_missing", "role_unavailable", "target_unavailable"}
            else "catalog_changed"
        ) from error


def align_curriculum(
    scope: learning.StudentScope, request: AlignmentRequest
) -> Alignment:
    """Compare exact subject versions with the scope's captured career role version.

    Writes nothing. The scope holds the student and catalog locks, so estimates and the
    target cannot change during the comparison. Institution access is evaluated once,
    in the statement that reads the subject versions.
    """
    session = learning._require(scope)
    try:
        request = AlignmentRequest.model_validate(
            request.model_dump(mode="python", warnings=False)
        )
    except (AttributeError, ValidationError):
        raise AlignmentError("request_invalid") from None
    user = scope.actor.user_id
    try:
        with command(session):
            subjects = curriculum.read_versions(
                session, user, request.subject_version_ids
            )
            if len({s.lineage_id for s in subjects}) != len(subjects):
                raise AlignmentError("subject_version_conflict")
            target = _target(scope, request)
            roadmap = build_roadmap(target)
            model = mastery.get_model_version(session, request.model_id)
            skills = tuple(sorted(s.requirement.skill_id for s in roadmap.skills))
            observations = _observations(session, user, skills, model.id)
            return align(
                subjects,
                roadmap,
                observations,
                model,
                frozenset(r.skill_id for r in target.role.version.requirements),
            )
    except (CampusError, MasteryError) as error:
        raise AlignmentError(error.code) from None
    except RoadmapError as error:
        raise AlignmentError(str(error)) from None
