"""FR-23: pure deterministic resume tailoring (resume-generate-factual-v1).

No ORM, database, network, LLM, embedding, PDF/DOCX or ATS scoring dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from lockin_api.career.resume_contracts import (
    ALGORITHM_VERSION,
    EXPORT_FORMAT,
    MAX_ACHIEVEMENT_ENTRIES,
    MAX_AWARD_ENTRIES,
    MAX_CERTIFICATION_ENTRIES,
    MAX_CONTACT_FIELDS,
    MAX_CONTACT_VALUE_CHARS,
    MAX_EDUCATION_ENTRIES,
    MAX_EXPERIENCE_ENTRIES,
    MAX_PROJECT_ENTRIES,
    MAX_SKILLS,
    TEMPLATE_ID,
    UNAVAILABLE_RESUME_CAPABILITIES,
    AchievementEntry,
    AwardEntry,
    CertificationEntry,
    EducationEntry,
    ExperienceEntry,
    MilestoneCounts,
    Provenance,
    ResumeBody,
    ResumeDraftRecord,
    ResumeError,
    ResumeHeader,
    ResumeJsonExport,
    ResumeProjectEntry,
    ResumeSkillEntry,
    ResumeTargetContext,
    SkillEvidenceStatus,
    validate_and_fingerprint_body,
)


@dataclass(frozen=True, slots=True)
class SkillFactInput:
    skill_id: UUID
    skill_name: str
    is_required: bool | None
    role_weight: Decimal
    evidence_status: SkillEvidenceStatus
    independent_evidence_count: int
    source_ids: tuple[UUID, ...]


@dataclass(frozen=True, slots=True)
class ProjectFactInput:
    enrollment_id: UUID
    portfolio_artifact_id: UUID | None
    content_version_id: UUID
    title: str
    project_state: str
    total_milestones: int
    approved_milestones: int
    pending_milestones: int
    rejected_milestones: int
    not_submitted_milestones: int
    rubric_review_basis: str
    associated_skill_ids: tuple[UUID, ...]
    student_summary: str | None
    external_url: str | None
    object_key: str | None


@dataclass(frozen=True, slots=True)
class AchievementFactInput:
    title: str
    description: str
    portfolio_artifact_id: UUID | None
    provenance: Provenance


@dataclass(frozen=True, slots=True)
class ResumeGenerationInputs:
    display_name: str
    education_year: int | None
    contact_fields: dict[str, str]
    career_enrollment_id: UUID | None
    role_version_id: UUID | None
    role_title: str | None
    graph_version_id: UUID | None
    model_id: UUID | None
    model_version: str | None
    mandatory_skill_ids: frozenset[UUID]
    optional_skill_ids: frozenset[UUID]
    education: tuple[EducationEntry, ...]
    experience: tuple[ExperienceEntry, ...]
    certifications: tuple[CertificationEntry, ...]
    awards: tuple[AwardEntry, ...]
    achievements: tuple[AchievementFactInput, ...]
    skills: tuple[SkillFactInput, ...]
    projects: tuple[ProjectFactInput, ...]


_EVIDENCE_TIER: dict[SkillEvidenceStatus, int] = {
    "observed_meets_target": 0,
    "observed_below_target": 1,
    "pending_reconstruction": 2,
    "unknown": 3,
    "excluded_only": 3,
    "project_associated_only": 4,
    "learning_resource_only": 5,
}


def _skill_sort_key(row: SkillFactInput) -> tuple[object, ...]:
    if row.is_required is True:
        role_tier = 0
    elif row.is_required is False:
        role_tier = 1
    else:
        role_tier = 2
    return (
        role_tier,
        _EVIDENCE_TIER[row.evidence_status],
        -row.role_weight,
        row.skill_id.bytes,
    )


def _project_tier(row: ProjectFactInput) -> int:
    if row.project_state == "completed" and row.approved_milestones > 0:
        return 0
    if row.project_state == "active" and row.approved_milestones > 0:
        return 1
    if row.project_state == "active" and (
        row.pending_milestones > 0 or row.rejected_milestones > 0
    ):
        return 2
    if row.project_state == "active":
        return 3
    return 4


def _project_sort_key(
    row: ProjectFactInput,
    mandatory_ids: frozenset[UUID],
    optional_ids: frozenset[UUID],
) -> tuple[object, ...]:
    associated = set(row.associated_skill_ids)
    return (
        -len(associated & mandatory_ids),
        -len(associated & optional_ids),
        _project_tier(row),
        row.enrollment_id.bytes,
    )


def build_resume_body(
    inputs: ResumeGenerationInputs,
) -> tuple[dict[str, object], str, int]:
    """Deterministically generate and fingerprint a schema-1 factual ResumeBody."""
    seen_skills: set[UUID] = set()
    unique_skills: list[SkillFactInput] = []
    for sk in inputs.skills:
        if sk.skill_id in seen_skills:
            raise ResumeError("duplicate_skill_input")
        seen_skills.add(sk.skill_id)
        unique_skills.append(sk)
    if (
        len(inputs.education) > MAX_EDUCATION_ENTRIES
        or len(inputs.experience) > MAX_EXPERIENCE_ENTRIES
        or len(inputs.certifications) > MAX_CERTIFICATION_ENTRIES
        or len(inputs.awards) > MAX_AWARD_ENTRIES
        or len(inputs.achievements) > MAX_ACHIEVEMENT_ENTRIES
        or len(inputs.contact_fields) > MAX_CONTACT_FIELDS
    ):
        raise ResumeError("resume_section_limit")
    if any(len(v) > MAX_CONTACT_VALUE_CHARS for v in inputs.contact_fields.values()):
        raise ResumeError("contact_value_limit")
    if len(unique_skills) > MAX_SKILLS:
        raise ResumeError("skill_section_limit")
    if len(inputs.projects) > MAX_PROJECT_ENTRIES:
        raise ResumeError("project_section_limit")
    ordered_skills = sorted(unique_skills, key=_skill_sort_key)
    ordered_projects = sorted(
        inputs.projects,
        key=lambda p: _project_sort_key(
            p, inputs.mandatory_skill_ids, inputs.optional_skill_ids
        ),
    )

    body = ResumeBody(
        schema_version=1,
        template_id=TEMPLATE_ID,
        algorithm_version=ALGORITHM_VERSION,
        header=ResumeHeader(
            display_name=inputs.display_name,
            education_year=inputs.education_year,
            contact_fields=dict(sorted(inputs.contact_fields.items())),
        ),
        target_context=ResumeTargetContext(
            career_enrollment_id=(
                str(inputs.career_enrollment_id)
                if inputs.career_enrollment_id
                else None
            ),
            role_version_id=(
                str(inputs.role_version_id) if inputs.role_version_id else None
            ),
            role_title=inputs.role_title,
            graph_version_id=(
                str(inputs.graph_version_id) if inputs.graph_version_id else None
            ),
            model_id=str(inputs.model_id) if inputs.model_id else None,
            model_version=inputs.model_version,
        ),
        education=inputs.education,
        experience=inputs.experience,
        certifications=inputs.certifications,
        awards=inputs.awards,
        achievements=tuple(
            AchievementEntry(
                title=a.title,
                description=a.description,
                portfolio_artifact_id=(
                    str(a.portfolio_artifact_id) if a.portfolio_artifact_id else None
                ),
                provenance=a.provenance,
            )
            for a in inputs.achievements
        ),
        skills=tuple(
            ResumeSkillEntry(
                skill_id=str(s.skill_id),
                skill_name=s.skill_name,
                is_required=s.is_required,
                role_weight=str(s.role_weight),
                evidence_status=s.evidence_status,
                independent_evidence_count=s.independent_evidence_count,
                source_ids=tuple(str(src) for src in sorted(set(s.source_ids))),
            )
            for s in ordered_skills
        ),
        projects=tuple(
            ResumeProjectEntry(
                enrollment_id=str(p.enrollment_id),
                portfolio_artifact_id=(
                    str(p.portfolio_artifact_id) if p.portfolio_artifact_id else None
                ),
                content_version_id=str(p.content_version_id),
                title=p.title,
                project_state=p.project_state,  # type: ignore[arg-type]
                milestone_counts=MilestoneCounts(
                    total=p.total_milestones,
                    approved=p.approved_milestones,
                    pending=p.pending_milestones,
                    rejected=p.rejected_milestones,
                    not_submitted=p.not_submitted_milestones,
                ),
                rubric_review_basis=p.rubric_review_basis,
                associated_skill_ids=tuple(
                    str(sid) for sid in sorted(set(p.associated_skill_ids))
                ),
                student_summary=p.student_summary,
                external_url=p.external_url,
                external_url_status=(
                    "unverified_external_reference" if p.external_url else "none"
                ),
                object_key=p.object_key,
                object_key_status=(
                    "placeholder_metadata_only" if p.object_key else "none"
                ),
            )
            for p in ordered_projects
        ),
        unavailable_capabilities=UNAVAILABLE_RESUME_CAPABILITIES,
    )
    return validate_and_fingerprint_body(body.model_dump(mode="json"))


def export_json(record: ResumeDraftRecord) -> ResumeJsonExport:
    return ResumeJsonExport(
        resume_id=record.id,
        lineage_id=record.lineage_id,
        version=record.version,
        state=record.state,
        export_format=EXPORT_FORMAT,
        body_fingerprint=record.body_fingerprint,
        body=dict(record.body),
    )
