"""FR-03/04/19, NFR-06: pure deterministic eight-semester catalog projection.

No session, HTTP, provider, student mastery or personalized schedule is accepted.
Existing graph/role bounds and validation apply to the entire supplied template.
"""

import hashlib
import json
import re
from dataclasses import fields, is_dataclass
from datetime import datetime
from decimal import Decimal, localcontext
from uuid import UUID

from lockin_api.catalog.content import validate_taught_skills
from lockin_api.catalog.content_payloads import KINDS, ContentError
from lockin_api.catalog.graph import MAX_EDGES, Edge, GraphError, topological
from lockin_api.catalog.roadmap_contracts import (
    ALGORITHM_VERSION,
    MAX_RESOURCES,
    RANKING_VERSION,
    CoverageSummary,
    EffortSummary,
    ResourceReference,
    ResourceSnapshot,
    Roadmap,
    RoadmapError,
    RoadmapInputs,
    RoadmapSkill,
    SemesterMilestone,
)
from lockin_api.catalog.roles import (
    MAX_REQUIREMENTS,
    Requirement,
    RoleError,
    ValidationIssue,
    validate_mapping,
    validate_requirements,
)


def _ids(value: tuple[UUID, ...], maximum: int) -> None:
    if (
        type(value) is not tuple
        or len(value) > maximum
        or any(type(v) is not UUID for v in value)
        or len(set(value)) != len(value)
    ):
        raise RoadmapError("identifiers_invalid")


def validate_roadmap(inputs: RoadmapInputs) -> tuple[ValidationIssue, ...]:
    """Reject malformed snapshots; return existing bounded structural issues."""
    version = inputs.role.version
    if any(
        type(v) is not UUID for v in (version.id, version.role.id, version.graph_id)
    ):
        raise RoadmapError("identifiers_invalid")
    if (
        type(version.requirements) is not tuple
        or len(version.requirements) > MAX_REQUIREMENTS
    ):
        raise RoadmapError("requirement_limit")
    if (
        type(version.version) is not int
        or not 1 <= version.version <= 2147483647
        or type(version.revision) is not int
        or not 1 <= version.revision <= 9223372036854775807
    ):
        raise RoadmapError("role_version_invalid")
    try:
        validate_requirements(version.requirements)
    except RoleError as error:
        raise RoadmapError(error.code) from None
    if inputs.mode not in {"current", "historical"}:
        raise RoadmapError("mode_invalid")
    if (
        inputs.algorithm_version != ALGORITHM_VERSION
        or inputs.ranking_version != RANKING_VERSION
    ):
        raise RoadmapError("algorithm_unsupported")
    if version.state not in {"published", "retired"} or version.graph_state not in {
        "published",
        "retired",
    }:
        raise RoadmapError("role_unavailable")
    if inputs.mode == "current" and not version.selectable:
        raise RoadmapError("role_unavailable")
    if (
        type(inputs.role.edges) is not tuple
        or len(inputs.role.edges) > MAX_EDGES
        or type(version.requirements) is not tuple
    ):
        raise RoadmapError("snapshot_bounds")
    for edge in inputs.role.edges:
        if type(edge) is not tuple or len(edge) != 2:
            raise RoadmapError("edge_invalid")
        # Self edges retain the existing graph diagnostic.
        if any(type(identifier) is not UUID for identifier in edge):
            raise RoadmapError("edge_invalid")
    _ids(inputs.selected_optional_skill_ids, MAX_REQUIREMENTS)
    optional = {r.skill_id for r in version.requirements if not r.is_required}
    if not set(inputs.selected_optional_skill_ids) <= optional:
        raise RoadmapError("optional_selection_invalid")
    if (
        type(inputs.resources) is not tuple
        or len(inputs.resources) > MAX_RESOURCES
        or type(inputs.allowed_licenses) is not tuple
        or not 1 <= len(inputs.allowed_licenses) <= 32
        or any(
            type(v) is not str or not v.strip() or len(v) > 200
            for v in inputs.allowed_licenses
        )
        or len(set(inputs.allowed_licenses)) != len(inputs.allowed_licenses)
    ):
        raise RoadmapError("resource_limit_or_policy")
    seen: set[UUID] = set()
    for resource in inputs.resources:
        if any(
            type(v) is not UUID
            for v in (resource.version_id, resource.item_id, resource.graph_id)
        ):
            raise RoadmapError("identifiers_invalid")
        _ids(resource.prerequisite_skill_ids, MAX_REQUIREMENTS)
        if resource.version_id in seen:
            raise RoadmapError("duplicate_resource")
        seen.add(resource.version_id)
        if (
            type(resource.version) is not int
            or not 1 <= resource.version <= 2147483647
            or resource.kind not in KINDS
            or resource.state
            not in {"draft", "review", "approved", "published", "retired"}
            or resource.graph_state not in {"draft", "published", "retired"}
            or type(resource.estimated_minutes) is not int
            or not 1 <= resource.estimated_minutes <= 10080
            or type(resource.skills) is not tuple
            or not resource.skills
            or type(resource.asset_licenses) is not tuple
            or len(resource.asset_licenses) > 64
            or any(
                type(v) is not str or not v.strip() or len(v) > 200
                for v in (resource.license, *resource.asset_licenses)
            )
            or type(resource.provenance_valid) is not bool
            or type(resource.references_valid) is not bool
            or not re.fullmatch(r"[0-9a-f]{64}", resource.material_fingerprint)
            or not re.fullmatch(r"[0-9a-f]{64}", resource.review_fingerprint)
        ):
            raise RoadmapError("resource_invalid")
        if (
            resource.graph_id == version.graph_id
            and resource.graph_state != version.graph_state
        ):
            raise RoadmapError("graph_snapshot_conflict")
        try:
            validate_taught_skills(resource.skills)
        except ContentError as error:
            raise RoadmapError(error.code) from None
    try:
        return validate_mapping(version.requirements, inputs.role.edges)
    except (RoleError, GraphError) as error:
        raise RoadmapError(error.code) from None


def _closure(roots: tuple[UUID, ...], edges: tuple[Edge, ...]) -> tuple[UUID, ...]:
    """Iterative reverse reachability: O(V+E), no recursive stack."""
    reverse: dict[UUID, list[UUID]] = {}
    for parent, child in edges:
        reverse.setdefault(child, []).append(parent)
    found: set[UUID] = set()
    pending = list(roots)
    while pending:
        skill = pending.pop()
        if skill in found:
            continue
        found.add(skill)
        if len(found) > MAX_REQUIREMENTS:
            raise RoadmapError("closure_limit")
        pending.extend(reverse.get(skill, ()))
    return tuple(sorted(found))


def resolve_required_skills(inputs: RoadmapInputs) -> tuple[UUID, ...]:
    return _closure(inputs.role.version.mandatory_skill_ids, inputs.role.edges)


def resolve_optional_skills(inputs: RoadmapInputs) -> tuple[UUID, ...]:
    mandatory = set(resolve_required_skills(inputs))
    return tuple(
        v
        for v in _closure(inputs.selected_optional_skill_ids, inputs.role.edges)
        if v not in mandatory
    )


def order_roadmap_skills(
    requirements: tuple[Requirement, ...], edges: tuple[Edge, ...]
) -> tuple[Requirement, ...]:
    """Reuse UUID-priority Kahn ordering; approved semesters remain primary."""
    order = topological(edges, tuple(r.skill_id for r in requirements))
    rank = {skill: i for i, skill in enumerate(order)}
    return tuple(sorted(requirements, key=lambda r: (r.semester, rank[r.skill_id])))


def _eligible(resource: ResourceSnapshot, inputs: RoadmapInputs) -> bool:
    historical = inputs.mode == "historical"
    states = {"published", "retired"} if historical else {"published"}
    return (
        resource.graph_id == inputs.role.version.graph_id
        and resource.graph_state in states
        and resource.state in states
        and resource.provenance_valid
        and resource.references_valid
        and resource.material_fingerprint == resource.review_fingerprint
        and resource.license in inputs.allowed_licenses
        and all(v in inputs.allowed_licenses for v in resource.asset_licenses)
    )


def match_learning_resources(
    inputs: RoadmapInputs, requirements: tuple[Requirement, ...]
) -> dict[UUID, tuple[ResourceReference, ...]]:
    """Engineering baseline v1: mapping weight DESC, gate count ASC, UUID ASC.

    Mapping weights express catalog emphasis, not measured teaching effectiveness.
    Gate count is catalog metadata, never a learner-readiness assertion.
    """
    candidates: dict[UUID, list[tuple[Decimal, ResourceSnapshot]]] = {
        r.skill_id: [] for r in requirements
    }
    for resource in inputs.resources:
        if _eligible(resource, inputs):
            for mapping in resource.skills:
                if mapping.skill_id in candidates:
                    candidates[mapping.skill_id].append((mapping.weight, resource))
    result: dict[UUID, tuple[ResourceReference, ...]] = {}
    for skill, matches in candidates.items():
        matches.sort(
            key=lambda pair: (
                pair[0].copy_negate(),
                len(pair[1].prerequisite_skill_ids),
                pair[1].version_id,
            )
        )
        result[skill] = tuple(
            ResourceReference(
                r.version_id,
                r.item_id,
                r.version,
                r.kind,
                r.estimated_minutes,
                tuple(sorted(r.prerequisite_skill_ids)),
                r.state == r.graph_state == "published",
            )
            for _, r in matches
        )
    return result


def calculate_roadmap_effort(requirements: tuple[Requirement, ...]) -> EffortSummary:
    mandatory = tuple(r for r in requirements if r.is_required)
    total = sum(r.effort_minutes for r in requirements)
    required = sum(r.effort_minutes for r in mandatory)
    return EffortSummary(
        total,
        required,
        total - required,
        len(requirements),
        len(mandatory),
        len(requirements) - len(mandatory),
    )


def _coverage(skills: tuple[RoadmapSkill, ...]) -> CoverageSummary:
    missing = tuple(s.requirement.skill_id for s in skills if not s.resources)
    return CoverageSummary(
        len(skills) - len(missing),
        len(skills),
        len({r.version_id for s in skills for r in s.resources}),
        missing,
    )


def _canonical(value: object) -> object:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Decimal):
        # Fixed six decimal places, no exponent or context-dependent normalization.
        return format(value, ".6f")
    if isinstance(value, datetime):
        raise RoadmapError("timestamp_in_fingerprint")
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: _canonical(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, tuple):
        return [_canonical(v) for v in value]
    return value


def canonical_input_bytes(inputs: RoadmapInputs) -> bytes:
    """Canonical JSON UTF-8, sorted object keys, compact separators, SHA-256.

    Ignore lifecycle timestamps/revision counters; include effective state, exact
    pinned IDs, full role template/graph, candidates, policy and algorithm versions.
    Collection order and equivalent Decimal scale do not affect the digest.
    """
    v = inputs.role.version
    resources = []
    for resource in sorted(inputs.resources, key=lambda r: r.version_id):
        item = _canonical(resource)
        assert isinstance(item, dict)
        item["skills"] = _canonical(
            tuple(sorted(resource.skills, key=lambda s: s.skill_id))
        )
        item["prerequisite_skill_ids"] = _canonical(
            tuple(sorted(resource.prerequisite_skill_ids))
        )
        item["asset_licenses"] = sorted(resource.asset_licenses)
        resources.append(item)
    payload = {
        "schema_version": 1,
        "algorithm_version": inputs.algorithm_version,
        "ranking_version": inputs.ranking_version,
        "mode": inputs.mode,
        "role_id": str(v.role.id),
        "role_version_id": str(v.id),
        "role_version": v.version,
        "role_state": v.state,
        "graph_id": str(v.graph_id),
        "graph_state": v.graph_state,
        "requirements": _canonical(
            tuple(sorted(v.requirements, key=lambda r: r.skill_id))
        ),
        "edges": _canonical(tuple(sorted(inputs.role.edges))),
        "selected_optional_skill_ids": _canonical(
            tuple(sorted(inputs.selected_optional_skill_ids))
        ),
        "resources": resources,
        "allowed_licenses": sorted(inputs.allowed_licenses),
    }
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")


def input_fingerprint(inputs: RoadmapInputs) -> str:
    return hashlib.sha256(canonical_input_bytes(inputs)).hexdigest()


def build_roadmap(inputs: RoadmapInputs) -> Roadmap:
    issues = validate_roadmap(inputs)
    if issues:
        raise RoadmapError("template_invalid", issues)
    included = set(resolve_required_skills(inputs)) | set(
        resolve_optional_skills(inputs)
    )
    rows = order_roadmap_skills(
        tuple(r for r in inputs.role.version.requirements if r.skill_id in included),
        inputs.role.edges,
    )
    edges = tuple(sorted((a, b) for a, b in inputs.role.edges if b in included))
    parents: dict[UUID, list[UUID]] = {}
    for parent, child in edges:
        parents.setdefault(child, []).append(parent)
    resources = match_learning_resources(inputs, rows)
    skills = tuple(
        RoadmapSkill(
            r,
            tuple(parents.get(r.skill_id, ())),
            resources[r.skill_id],
            ()
            if resources[r.skill_id]
            else (ValidationIssue("resources_missing", (r.skill_id,)),),
        )
        for r in rows
    )
    semesters = []
    for semester in range(1, 9):
        group = tuple(s for s in skills if s.requirement.semester == semester)
        semesters.append(
            SemesterMilestone(
                semester,
                group,
                calculate_roadmap_effort(tuple(s.requirement for s in group)),
                _coverage(group),
            )
        )
    diagnostics = tuple(issue for skill in skills for issue in skill.diagnostics)
    if inputs.mode == "historical":
        diagnostics += (
            ValidationIssue("historical_candidates_require_retained_snapshots"),
        )
    v = inputs.role.version
    # Each weight has at most 12 significant digits, with at most 256 rows.
    # Fix precision above the exact sum bound rather than inheriting caller state.
    with localcontext() as context:
        context.prec = 28
        mandatory_weight = sum((r.weight for r in rows if r.is_required), Decimal(0))
    return Roadmap(
        1,
        inputs.algorithm_version,
        inputs.ranking_version,
        v.role.id,
        v.id,
        v.graph_id,
        inputs.mode,
        v.selectable,
        tuple(sorted(inputs.selected_optional_skill_ids)),
        tuple(semesters),
        skills,
        edges,
        calculate_roadmap_effort(rows),
        _coverage(skills),
        mandatory_weight,
        diagnostics,
        input_fingerprint(inputs),
    )
