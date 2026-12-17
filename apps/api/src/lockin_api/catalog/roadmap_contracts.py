"""FR-03/04/19: immutable generic catalog contracts, never student state."""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from lockin_api.catalog.content import TaughtSkill
from lockin_api.catalog.graph import Edge
from lockin_api.catalog.roles import Requirement, RoleSnapshot, ValidationIssue

ALGORITHM_VERSION = "catalog-roadmap-1"
RANKING_VERSION = "mapping-weight-1"
MAX_RESOURCES = 512


class RoadmapError(ValueError):
    def __init__(self, code: str, issues: tuple[ValidationIssue, ...] = ()) -> None:
        self.code = code
        self.issues = issues
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class ResourceSnapshot:
    """Allowlisted metadata, with provenance checked by the trusted catalog loader.

    These are catalog candidates, not assertions of learner prerequisite mastery.
    No body, review notes, assessment keys or judge cases cross this port.
    """

    version_id: UUID
    item_id: UUID
    version: int
    kind: str
    graph_id: UUID
    graph_state: str
    state: str
    skills: tuple[TaughtSkill, ...]
    prerequisite_skill_ids: tuple[UUID, ...]
    estimated_minutes: int
    license: str
    asset_licenses: tuple[str, ...]
    material_fingerprint: str
    review_fingerprint: str
    provenance_valid: bool
    references_valid: bool


@dataclass(frozen=True, slots=True)
class RoadmapInputs:
    role: RoleSnapshot
    resources: tuple[ResourceSnapshot, ...] = ()
    selected_optional_skill_ids: tuple[UUID, ...] = ()
    mode: str = "current"
    algorithm_version: str = ALGORITHM_VERSION
    ranking_version: str = RANKING_VERSION
    allowed_licenses: tuple[str, ...] = (
        "CC0-1.0",
        "CC-BY-4.0",
        "CC-BY-SA-4.0",
        "LicenseRef-LockIn-Original",
    )


@dataclass(frozen=True, slots=True)
class ResourceReference:
    version_id: UUID
    item_id: UUID
    version: int
    kind: str
    estimated_minutes: int
    prerequisite_skill_ids: tuple[UUID, ...]
    currently_eligible: bool


@dataclass(frozen=True, slots=True)
class RoadmapSkill:
    requirement: Requirement
    prerequisite_skill_ids: tuple[UUID, ...]
    resources: tuple[ResourceReference, ...]
    diagnostics: tuple[ValidationIssue, ...]


@dataclass(frozen=True, slots=True)
class EffortSummary:
    total_minutes: int
    mandatory_minutes: int
    optional_minutes: int
    skill_count: int
    mandatory_skill_count: int
    optional_skill_count: int


@dataclass(frozen=True, slots=True)
class CoverageSummary:
    covered_skill_count: int
    total_skill_count: int
    resource_version_count: int
    skills_without_resources: tuple[UUID, ...]


@dataclass(frozen=True, slots=True)
class SemesterMilestone:
    semester: int
    skills: tuple[RoadmapSkill, ...]
    effort: EffortSummary
    coverage: CoverageSummary


@dataclass(frozen=True, slots=True)
class Roadmap:
    schema_version: int
    algorithm_version: str
    ranking_version: str
    role_id: UUID
    role_version_id: UUID
    graph_version_id: UUID
    mode: str
    currently_selectable: bool
    selected_optional_skill_ids: tuple[UUID, ...]
    semesters: tuple[SemesterMilestone, ...]
    skills: tuple[RoadmapSkill, ...]
    dependency_edges: tuple[Edge, ...]
    effort: EffortSummary
    coverage: CoverageSummary
    mandatory_weight_denominator: Decimal
    diagnostics: tuple[ValidationIssue, ...]
    input_fingerprint: str
