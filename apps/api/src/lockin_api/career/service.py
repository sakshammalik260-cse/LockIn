"""FR-02/03: owned persistence primitives for application learning composition.

Internal callers supply a validated bound actor and catalog plan; UUIDs are not
authorization. No connection, commit or cross-domain workflow is hidden here.
"""

import json
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.orm import Session, defer

from lockin_api.career.models import CareerExploration, Enrollment
from lockin_api.catalog.roadmap import (
    build_roadmap,
    input_fingerprint,
    resolve_optional_skills,
    resolve_required_skills,
)
from lockin_api.catalog.roadmap_contracts import Roadmap, RoadmapInputs
from lockin_api.catalog.roadmap_snapshot import (
    MAX_SNAPSHOT_BYTES,
    decode_snapshot,
    snapshot_size,
)

MAX_REVISION = 9223372036854775807


class CareerError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class EnrollmentRecord:
    id: UUID
    role_version_id: UUID
    graph_version_id: UUID
    status: str
    revision: int
    selected_optional_skill_ids: tuple[UUID, ...]
    algorithm_version: str
    ranking_version: str
    input_fingerprint: str
    started_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    discontinued_at: datetime | None
    replayed: bool = False


@dataclass(frozen=True, slots=True)
class RequirementComparison:
    mandatory_skill_ids: tuple[UUID, ...]
    optional_skill_ids: tuple[UUID, ...]
    shared_skill_ids: tuple[UUID, ...]
    additional_skill_ids: tuple[UUID, ...]
    removed_skill_ids: tuple[UUID, ...]


@dataclass(frozen=True, slots=True)
class ExplorationRecord:
    id: UUID
    role_version_id: UUID
    graph_version_id: UUID
    input_fingerprint: str
    comparison: RequirementComparison
    roadmap: Roadmap
    created_at: datetime
    replayed: bool = False


def compare_career_requirements(
    target: RoadmapInputs, baseline: RoadmapInputs | None = None
) -> RequirementComparison:
    mandatory = set(resolve_required_skills(target))
    optional = set(resolve_optional_skills(target))
    included = mandatory | optional
    previous = (
        (
            set(resolve_required_skills(baseline))
            | set(resolve_optional_skills(baseline))
        )
        if baseline
        else set()
    )
    return RequirementComparison(
        tuple(sorted(mandatory)),
        tuple(sorted(optional)),
        tuple(sorted(included & previous)),
        tuple(sorted(included - previous)),
        tuple(sorted(previous - included)),
    )


def _owned(
    session: Session,
    user_id: UUID,
    enrollment_id: UUID,
    *,
    lock: bool = False,
    snapshot: bool = False,
) -> Enrollment:
    query = (
        select(Enrollment)
        .where(Enrollment.id == enrollment_id, Enrollment.user_id == user_id)
        .execution_options(populate_existing=True)
    )
    if not snapshot:
        query = query.options(defer(Enrollment.roadmap_inputs))
    if lock:
        query = query.with_for_update()
    row = session.scalar(query)
    if row is None:
        raise CareerError("enrollment_unavailable")
    return row


def _view(row: Enrollment, *, replayed: bool = False) -> EnrollmentRecord:
    return EnrollmentRecord(
        row.id,
        row.role_version_id,
        row.graph_version_id,
        row.status,
        row.revision,
        tuple(UUID(v) for v in row.selected_optional_skill_ids),
        row.algorithm_version,
        row.ranking_version,
        row.input_fingerprint,
        row.started_at,
        row.updated_at,
        row.completed_at,
        row.discontinued_at,
        replayed,
    )


def _insert_enrollment(
    session: Session, user_id: UUID, inputs: RoadmapInputs, snapshot: dict[str, object]
) -> EnrollmentRecord:
    if session.scalar(
        select(Enrollment.id)
        .where(
            Enrollment.user_id == user_id, Enrollment.status.in_(("active", "paused"))
        )
        .limit(1)
    ):
        raise CareerError("open_enrollment_exists")
    identifier = session.scalar(
        insert(Enrollment)
        .values(
            user_id=user_id,
            role_version_id=inputs.role.version.id,
            graph_version_id=inputs.role.version.graph_id,
            selected_optional_skill_ids=[
                str(v) for v in sorted(inputs.selected_optional_skill_ids)
            ],
            algorithm_version=inputs.algorithm_version,
            ranking_version=inputs.ranking_version,
            input_fingerprint=input_fingerprint(inputs),
            roadmap_inputs=snapshot,
        )
        .returning(Enrollment.id)
    )
    assert identifier is not None
    return _view(_owned(session, user_id, identifier))


def _transition(
    session: Session,
    user_id: UUID,
    identifier: UUID,
    action: str,
    expected_revision: int,
) -> EnrollmentRecord:
    row = _owned(session, user_id, identifier, lock=True)
    if type(expected_revision) is not int or row.revision != expected_revision:
        raise CareerError("stale_revision")
    if row.revision >= MAX_REVISION:
        raise CareerError("revision_exhausted")
    transitions = {
        "pause": {"active": "paused"},
        "resume": {"paused": "active"},
        "complete_enrollment": {"active": "completed"},
        "discontinue": {"active": "discontinued", "paused": "discontinued"},
    }
    status = transitions.get(action, {}).get(row.status)
    if status is None:
        raise CareerError("enrollment_transition_invalid")
    session.execute(
        update(Enrollment)
        .where(Enrollment.id == identifier, Enrollment.revision == expected_revision)
        .values(
            status=status,
            revision=expected_revision + 1,
            updated_at=func.clock_timestamp(),
        )
    )
    return _view(_owned(session, user_id, identifier))


def _stored_inputs(row: Enrollment) -> RoadmapInputs:
    value = decode_snapshot(row.roadmap_inputs)
    if input_fingerprint(value) != row.input_fingerprint:
        raise CareerError("snapshot_fingerprint_mismatch")
    return value


def _insert_exploration(
    session: Session,
    user_id: UUID,
    inputs: RoadmapInputs,
    snapshot: dict[str, object],
    baseline_id: UUID | None,
) -> ExplorationRecord:
    baseline = (
        _stored_inputs(_owned(session, user_id, baseline_id, snapshot=True))
        if baseline_id
        else None
    )
    comparison = compare_career_requirements(inputs, baseline)
    recommendations = {
        "schema_version": 1,
        "snapshot": snapshot,
        "input_fingerprint": input_fingerprint(inputs),
        "baseline_enrollment_id": str(baseline_id) if baseline_id else None,
        "comparison": {
            name: [str(v) for v in getattr(comparison, name)]
            for name in comparison.__dataclass_fields__
        },
    }
    if snapshot_size(recommendations) > MAX_SNAPSHOT_BYTES:
        raise CareerError("snapshot_limit")
    answers = {
        "schema_version": 1,
        "role_version_id": str(inputs.role.version.id),
        "selected_optional_skill_ids": [
            str(v) for v in sorted(inputs.selected_optional_skill_ids)
        ],
        "baseline_enrollment_id": str(baseline_id) if baseline_id else None,
    }
    if len(json.dumps(answers).encode()) > 8192:
        raise CareerError("exploration_limit")
    identifier = session.scalar(
        insert(CareerExploration)
        .values(
            user_id=user_id,
            answers=answers,
            recommendations=recommendations,
            algorithm_version=inputs.algorithm_version,
        )
        .returning(CareerExploration.id)
    )
    assert identifier is not None
    return _exploration(session, user_id, identifier)


def _exploration(
    session: Session, user_id: UUID, identifier: UUID, *, replayed: bool = False
) -> ExplorationRecord:
    row = session.scalar(
        select(CareerExploration).where(
            CareerExploration.id == identifier, CareerExploration.user_id == user_id
        )
    )
    if row is None:
        raise CareerError("exploration_unavailable")
    inputs = decode_snapshot(row.recommendations["snapshot"])
    comparison = RequirementComparison(
        **{
            k: tuple(UUID(v) for v in values)
            for k, values in row.recommendations["comparison"].items()
        }
    )
    return ExplorationRecord(
        row.id,
        inputs.role.version.id,
        inputs.role.version.graph_id,
        row.recommendations["input_fingerprint"],
        comparison,
        build_roadmap(inputs),
        row.created_at,
        replayed,
    )
