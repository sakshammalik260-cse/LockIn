"""FR-03/05/06: deterministic owned activity summaries, never skill readiness."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select

from lockin_api.application.workflows.student_learning import (
    StudentScope,
    _availability,
    _require,
)
from lockin_api.career import service as career
from lockin_api.catalog.roadmap import build_roadmap
from lockin_api.catalog.roadmap_contracts import EffortSummary
from lockin_api.learning import progress
from lockin_api.learning.models import LessonProgress
from lockin_api.learning.progress_contracts import (
    LearningError,
    ProgressRecord,
    VideoState,
)


@dataclass(frozen=True, slots=True)
class ResourceActivity:
    total_resource_count: int
    completed_resource_ids: tuple[UUID, ...]
    unfinished_resource_ids: tuple[UUID, ...]
    currently_available_ids: tuple[UUID, ...]
    activity_count: int
    reported_video_ms: int
    all_pinned_resources_completed: bool


@dataclass(frozen=True, slots=True)
class SkillActivity:
    skill_id: UUID
    is_required: bool
    resource_ids: tuple[UUID, ...]
    available_resource_count: int
    completed_resource_count: int


@dataclass(frozen=True, slots=True)
class SemesterActivity:
    semester: int
    resources: ResourceActivity
    declared_effort: EffortSummary


@dataclass(frozen=True, slots=True)
class RoadmapProgress:
    enrollment_id: UUID
    input_fingerprint: str
    semesters: tuple[SemesterActivity, ...]
    skills: tuple[SkillActivity, ...]
    overall: ResourceActivity
    mandatory: ResourceActivity
    optional: ResourceActivity
    shared_mandatory_optional_count: int
    declared_effort: EffortSummary
    missing_resource_skill_ids: tuple[UUID, ...]
    currently_covered_skill_count: int
    resume_version_ids: tuple[UUID, ...]


def _resources(
    ids: set[UUID],
    records: dict[UUID, ProgressRecord],
    available: dict[UUID, bool],
    missing: bool,
) -> ResourceActivity:
    completed = tuple(
        sorted(v for v in ids if v in records and records[v].status == "completed")
    )
    return ResourceActivity(
        len(ids),
        completed,
        tuple(sorted(ids - set(completed))),
        tuple(sorted(v for v in ids if available.get(v, False))),
        sum(records[v].activity_count for v in ids if v in records),
        sum(
            _watched(records[v])
            for v in ids
            if v in records and isinstance(records[v].state, VideoState)
        ),
        bool(ids) and len(completed) == len(ids) and not missing,
    )


def _watched(record: ProgressRecord) -> int:
    return record.state.watched_ms if isinstance(record.state, VideoState) else 0


def get_roadmap_progress(scope: StudentScope, enrollment_id: UUID) -> RoadmapProgress:
    session = _require(scope)
    row = career._owned(session, scope.actor.user_id, enrollment_id, snapshot=True)
    roadmap = build_roadmap(career._stored_inputs(row))
    all_ids = {r.version_id for skill in roadmap.skills for r in skill.resources}
    if len(all_ids) > 512:
        raise LearningError("catalog_limit")
    rows = session.scalars(
        select(LessonProgress)
        .where(
            LessonProgress.user_id == scope.actor.user_id,
            LessonProgress.version_id.in_(all_ids),
        )
        .limit(513)
        .execution_options(populate_existing=True)
    ).all()
    available = _availability(session, tuple(sorted(all_ids)))
    records = {
        r.version_id: progress._view(r, eligible=available.get(r.version_id, False))
        for r in rows
    }
    skills = tuple(
        SkillActivity(
            s.requirement.skill_id,
            s.requirement.is_required,
            tuple(sorted({r.version_id for r in s.resources})),
            sum(available.get(r.version_id, False) for r in s.resources),
            sum(
                r.version_id in records and records[r.version_id].status == "completed"
                for r in s.resources
            ),
        )
        for s in roadmap.skills
    )
    missing = tuple(s.skill_id for s in skills if not s.resource_ids)
    mandatory = {
        r.version_id
        for s in roadmap.skills
        if s.requirement.is_required
        for r in s.resources
    }
    optional = {
        r.version_id
        for s in roadmap.skills
        if not s.requirement.is_required
        for r in s.resources
    }
    semesters = tuple(
        SemesterActivity(
            m.semester,
            _resources(
                {r.version_id for s in m.skills for r in s.resources},
                records,
                available,
                any(not s.resources for s in m.skills),
            ),
            m.effort,
        )
        for m in roadmap.semesters
    )
    resume = sorted(
        (
            p
            for p in records.values()
            if p.status == "in_progress" and p.currently_eligible
        ),
        key=lambda p: p.version_id,
    )
    resume.sort(key=lambda p: p.updated_at, reverse=True)
    return RoadmapProgress(
        row.id,
        row.input_fingerprint,
        semesters,
        skills,
        _resources(all_ids, records, available, bool(missing)),
        _resources(
            mandatory,
            records,
            available,
            any(s.is_required and not s.resource_ids for s in skills),
        ),
        _resources(
            optional,
            records,
            available,
            any(not s.is_required and not s.resource_ids for s in skills),
        ),
        len(mandatory & optional),
        roadmap.effort,
        missing,
        sum(s.available_resource_count > 0 for s in skills),
        tuple(p.version_id for p in resume),
    )
