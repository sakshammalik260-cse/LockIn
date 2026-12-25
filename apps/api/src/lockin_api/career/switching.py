"""FR-26: immutable comparison and canonical, bounded preview representation."""

from dataclasses import dataclass
from datetime import datetime, timedelta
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
)

from lockin_api.catalog.roadmap_contracts import Roadmap
from lockin_api.catalog.roadmap_snapshot import MAX_SNAPSHOT_BYTES, snapshot_size
from lockin_api.catalog.roles import MAX_REQUIREMENTS, MAX_REVISION
from lockin_api.intelligence.contracts import canonical, decimal_text, fingerprint

ALGORITHM = "career-switch-v1"
LIFETIME = timedelta(minutes=15)
LIMITATIONS = (
    "Model comparisons do not establish proficiency or readiness.",
    "Declared minutes are neither study time nor a forecast.",
    "Only exact skill identities share learning history.",
    "Resource eligibility is assessed at capture and rechecked at confirmation.",
)


class SwitchError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class SwitchRequest(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")
    enrollment_id: UUID
    expected_revision: Annotated[int, Field(ge=1, le=MAX_REVISION)]
    current_role_version_id: UUID
    current_graph_version_id: UUID
    target_role_version_id: UUID
    target_graph_version_id: UUID
    selected_optional_skill_ids: Annotated[
        tuple[UUID, ...], Field(max_length=MAX_REQUIREMENTS)
    ]
    model_id: UUID

    @field_validator("selected_optional_skill_ids")
    @classmethod
    def normalize(cls, ids: tuple[UUID, ...]) -> tuple[UUID, ...]:
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate_optional_skill")
        return tuple(sorted(ids))


@dataclass(frozen=True, slots=True)
class Observation:
    skill_id: UUID
    status: Literal["observed", "unknown", "excluded_only", "pending_reconstruction"]
    probability: Decimal | None
    estimate_revision: int
    evidence_fingerprint: str
    independent_count: int
    distinct_items: int
    assisted_count: int
    other_excluded_count: int
    last_evidence_id: UUID | None
    revision_state_revision: int | None


@dataclass(frozen=True, slots=True)
class SwitchInputs:
    user_id: UUID
    request: SwitchRequest
    current_status: Literal["active"]
    current_optional_ids: tuple[UUID, ...]
    current_fingerprint: str
    target_fingerprint: str
    model_fingerprint: str
    model_version: str
    mastery_algorithm: str
    revision_algorithm: str
    comparison_algorithm: str
    active_plan_id: UUID | None
    observations: tuple[Observation, ...]


@dataclass(frozen=True, slots=True)
class SkillComparison:
    skill_id: UUID
    change: Literal["shared", "added", "removed"]
    was_mandatory: bool | None
    mandatory: bool | None
    previous_target: Decimal | None
    target: Decimal | None
    target_changed: bool
    outcome: Literal[
        "meets_target",
        "below_target",
        "unknown",
        "excluded_only",
        "pending_reconstruction",
        "removed",
    ]
    gap: Decimal | None
    prerequisite: bool
    additional_prerequisite: bool
    revision_relevant: bool

    @property
    def next_action(self) -> Literal["assess", "learn", "reconstruct", "none"]:
        if self.outcome in {"unknown", "excluded_only"}:
            return "assess"
        if self.outcome == "below_target":
            return "learn"
        if self.outcome == "pending_reconstruction":
            return "reconstruct"
        return "none"


@dataclass(frozen=True, slots=True)
class Effort:
    total: int
    shared: int
    added: int
    additional_prerequisites: int
    optional: int
    unknown: int
    below_target: int
    pending_reconstruction: int


@dataclass(frozen=True, slots=True)
class Analysis:
    skills: tuple[SkillComparison, ...]
    new_edges: tuple[tuple[UUID, UUID], ...]
    effort_minutes: Effort
    roadmap: Roadmap
    limitations: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Preview:
    id: UUID
    inputs: SwitchInputs
    input_hash: str
    analysis: Analysis
    expires_at: datetime
    confirmed_at: datetime | None

    @property
    def created_at(self) -> datetime:
        return self.expires_at - LIFETIME


def require_unexpired(now: datetime, expires_at: datetime) -> None:
    if now >= expires_at:
        raise SwitchError("preview_expired")


def compare(
    current: Roadmap, target: Roadmap, observations: tuple[Observation, ...]
) -> Analysis:
    """FR-26 / FR-03/04/13: compare only the catalog's closed, included sets."""
    old = {s.requirement.skill_id: s.requirement for s in current.skills}
    new = {s.requirement.skill_id: s.requirement for s in target.skills}
    prerequisites = {parent for parent, _ in target.dependency_edges}
    ids = sorted(old.keys() | new.keys())
    if [o.skill_id for o in observations] != ids:
        raise SwitchError("observation_set_invalid")
    rows = []
    shared = added = extra = unknown = below = pending = 0
    with localcontext() as context:
        context.prec = 28
        for obs in observations:
            skill = obs.skill_id
            before, after = old.get(skill), new.get(skill)
            gap = None
            change: Literal["shared", "added", "removed"]
            outcome: Literal[
                "meets_target",
                "below_target",
                "unknown",
                "excluded_only",
                "pending_reconstruction",
                "removed",
            ]
            if after is None:
                change, outcome = "removed", "removed"
            else:
                minutes = after.effort_minutes
                if before is None:
                    change = "added"
                    added += minutes
                    if skill in prerequisites:
                        extra += minutes
                else:
                    change = "shared"
                    shared += minutes
                if obs.status == "observed":
                    if obs.probability is None:
                        raise SwitchError("observation_invalid")
                    gap = max(Decimal(0), after.target - obs.probability)
                    outcome = "below_target" if gap else "meets_target"
                    if gap:
                        below += minutes
                else:
                    outcome = obs.status
                    if outcome == "pending_reconstruction":
                        pending += minutes
                    else:
                        unknown += minutes
            rows.append(
                SkillComparison(
                    skill,
                    change,
                    before.is_required if before else None,
                    after.is_required if after else None,
                    before.target if before else None,
                    after.target if after else None,
                    before is not None
                    and after is not None
                    and before.target != after.target,
                    outcome,
                    gap,
                    skill in prerequisites,
                    skill in prerequisites and before is None,
                    after is not None and obs.revision_state_revision is not None,
                )
            )
    effort = Effort(
        target.effort.total_minutes,
        shared,
        added,
        extra,
        target.effort.optional_minutes,
        unknown,
        below,
        pending,
    )
    return Analysis(
        tuple(rows),
        tuple(sorted(set(target.dependency_edges) - set(current.dependency_edges))),
        effort,
        target,
        LIMITATIONS,
    )


_INPUTS = TypeAdapter(SwitchInputs)
_ANALYSIS = TypeAdapter(Analysis)


def input_manifest(inputs: SwitchInputs) -> dict:
    manifest = _INPUTS.dump_python(inputs, mode="json")
    for observation, row in zip(
        inputs.observations, manifest["observations"], strict=True
    ):
        if observation.probability is not None:
            row["probability"] = decimal_text(observation.probability)
    return manifest


def encode(inputs: SwitchInputs, analysis: Analysis) -> tuple[str, dict[str, object]]:
    manifest = input_manifest(inputs)
    result: dict[str, object] = {
        "schema_version": 1,
        "inputs": canonical(manifest),
        "analysis": _ANALYSIS.dump_python(analysis, mode="json"),
    }
    if snapshot_size(result) > MAX_SNAPSHOT_BYTES:
        raise SwitchError("preview_limit")
    return fingerprint(manifest), result


def decode(result: dict, input_hash: str) -> tuple[SwitchInputs, Analysis]:
    if snapshot_size(result) > MAX_SNAPSHOT_BYTES:
        raise SwitchError("preview_limit")
    try:
        inputs = _INPUTS.validate_json(result["inputs"], strict=True)
        analysis = _ANALYSIS.validate_json(canonical(result["analysis"]), strict=True)
    except (KeyError, TypeError, ValidationError) as exc:
        raise SwitchError("preview_invalid") from exc
    if encode(inputs, analysis) != (input_hash, result):
        raise SwitchError("preview_invalid")
    return inputs, analysis
