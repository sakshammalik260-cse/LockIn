"""FR-18: pure project recommendation, lifecycle, deliverable and review contracts."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

ALGORITHM: Literal["project-recommend-lex-v1"] = "project-recommend-lex-v1"
MAX_CANDIDATES = 512
MAX_SKILLS = 256
MAX_MILESTONES = 32
# FR-18 initial resource policies. Every retained submission counts.
MAX_SUBMISSIONS_PER_MILESTONE = 10
MAX_SUBMISSIONS_PER_ENROLLMENT = 100
MAX_OBJECT_KEY = 512
MAX_EXTERNAL_URL = 2048
MAX_SUMMARY_CHARS = 2000
MAX_REVIEW_NOTES = 2000
MAX_REVIEW_BYTES = 16384
MAX_PAGE_LIMIT = 100
DEFAULT_PAGE_LIMIT = 20
MAX_REVISION = 9223372036854775807

MILESTONE_KEY_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
OBJECT_KEY_RE = re.compile(
    r"^projects/[0-9a-f-]+/[0-9a-f-]+/[a-z][a-z0-9_-]{0,63}/[A-Za-z0-9._-]+$"
)
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

EnrollmentState = Literal["active", "completed", "cancelled"]
ReviewState = Literal["pending", "approved", "rejected"]
MilestoneStatus = Literal[
    "not_submitted",
    "submitted_pending_review",
    "approved",
    "rejected_revision_required",
]
ObservationStatus = Literal[
    "observed", "unknown", "excluded_only", "pending_reconstruction"
]
PrerequisiteStatus = Literal[
    "met",
    "below_target",
    "unknown_mastery",
    "pending_reconstruction",
    "prerequisite_threshold_unspecified",
]
CandidateClassification = Literal[
    "eligible",
    "prerequisites_unmet",
    "prerequisites_need_assessment",
    "outside_role_requirements",
    "exceeds_time_budget",
    "unavailable_or_incompatible",
]

UNAVAILABLE_CAPABILITIES = (
    "difficulty_classification",
    "file_uploads",
    "object_storage",
    "external_url_verification",
    "github_integration",
    "code_execution",
    "automated_deployment",
    "llm_evaluation",
    "project_mastery_evidence",
    "project_readiness_component",
    "overall_career_readiness",
    "public_portfolio_publication",
)

LIMITATIONS = (
    "Versioned synthetic deterministic baseline (project-recommend-lex-v1); not empirically optimized or personalized by a trained model.",
    "Project difficulty is unavailable; estimated_minutes is never mapped to beginner, intermediate or advanced.",
    "Unknown mastery is never treated as satisfied or replaced with a model prior; unknown target skills represent assessment/learning needs, not measured proficiency deficits.",
    "Deliverable metadata is unverified and never uploaded, fetched, cloned or executed.",
    "Synthetic rubric review records a single-shot reviewer decision and never emits mastery evidence or increases career readiness.",
    "Project recommendations and completion do not guarantee skill mastery, employment or career readiness.",
)


class ProjectError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def require_uuid(value: object, code: str = "identifier_invalid") -> UUID:
    if type(value) is not UUID:
        raise ProjectError(code)
    return value


def require_limit(limit: int) -> int:
    if type(limit) is not int or not 1 <= limit <= MAX_PAGE_LIMIT:
        raise ProjectError("limit_invalid")
    return limit


def require_revision(value: int, *, minimum: int = 1) -> int:
    if type(value) is not int or not minimum <= value <= MAX_REVISION:
        raise ProjectError("revision_invalid")
    return value


def require_fingerprint(value: object, code: str = "fingerprint_invalid") -> str:
    if type(value) is not str or not HEX64_RE.fullmatch(value):
        raise ProjectError(code)
    return value


def require_milestone_key(value: object) -> str:
    if type(value) is not str or not MILESTONE_KEY_RE.fullmatch(value):
        raise ProjectError("milestone_key_invalid")
    return value


def canonical_fingerprint(payload: object) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    )
    return hashlib.sha256(encoded.encode("ascii")).hexdigest()


def validate_deliverable_url(value: str | None) -> str | None:
    if value is None:
        return None
    if (
        type(value) is not str
        or not 1 <= len(value) <= MAX_EXTERNAL_URL
        or any(ord(ch) <= 32 for ch in value)
    ):
        raise ProjectError("external_url_invalid")
    try:
        parsed = urlsplit(value)
        valid = (
            parsed.scheme == "https"
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
        )
        _ = parsed.port
    except ValueError:
        raise ProjectError("external_url_invalid") from None
    if not valid or "@" in parsed.netloc:
        raise ProjectError("external_url_invalid")
    return value


def validate_object_key(
    value: str | None, user_id: UUID, enrollment_id: UUID, milestone_key: str
) -> str | None:
    if value is None:
        return None
    if (
        type(value) is not str
        or not 1 <= len(value) <= MAX_OBJECT_KEY
        or ".." in value
        or not OBJECT_KEY_RE.fullmatch(value)
    ):
        raise ProjectError("object_key_invalid")
    prefix = f"projects/{user_id}/{enrollment_id}/{milestone_key}/"
    if not value.startswith(prefix):
        raise ProjectError("object_key_owner_mismatch")
    return value


def validate_plain_text(
    value: str | None, *, maximum: int, code: str, required: bool = False
) -> str | None:
    if value is None:
        if required:
            raise ProjectError(code)
        return None
    if (
        type(value) is not str
        or not 1 <= len(value) <= maximum
        or not value.strip()
        or "\x00" in value
    ):
        raise ProjectError(code)
    return value


@dataclass(frozen=True, slots=True)
class DeliverableMetadata:
    object_key: str | None = None
    external_url: str | None = None
    deliverable_summary: str | None = None

    def validated(
        self, user_id: UUID, enrollment_id: UUID, milestone_key: str
    ) -> DeliverableMetadata:
        key = validate_object_key(
            self.object_key, user_id, enrollment_id, milestone_key
        )
        url = validate_deliverable_url(self.external_url)
        summary = validate_plain_text(
            self.deliverable_summary,
            maximum=MAX_SUMMARY_CHARS,
            code="deliverable_summary_invalid",
        )
        if key is None and url is None and summary is None:
            raise ProjectError("deliverable_metadata_required")
        return DeliverableMetadata(
            object_key=key, external_url=url, deliverable_summary=summary
        )


@dataclass(frozen=True, slots=True)
class RoleSkillTarget:
    skill_id: UUID
    is_required: bool
    weight: Decimal
    target: Decimal


@dataclass(frozen=True, slots=True)
class SkillObservation:
    skill_id: UUID
    status: ObservationStatus
    probability: Decimal | None


@dataclass(frozen=True, slots=True)
class ProjectCandidate:
    content_version_id: UUID
    content_item_id: UUID
    title: str
    graph_version_id: UUID
    estimated_minutes: int
    objective_skill_ids: tuple[UUID, ...]
    mapped_skill_ids: tuple[UUID, ...]
    prerequisite_skill_ids: tuple[UUID, ...]
    milestone_codes: tuple[str, ...]
    rubric_fingerprint: str | None
    currently_eligible: bool
    content_state: str
    graph_state: str


@dataclass(frozen=True, slots=True)
class PrerequisiteCheck:
    skill_id: UUID
    status: PrerequisiteStatus
    observed_probability: Decimal | None
    required_target: Decimal | None


@dataclass(frozen=True, slots=True)
class RankingComponents:
    mandatory_gap_weight: Decimal
    mandatory_gap_count: int
    optional_gap_weight: Decimal
    novelty: Literal[0, 1]
    estimated_minutes: int
    content_version_id: UUID
    mandatory_measured_deficit_skill_ids: tuple[UUID, ...]
    mandatory_assessment_need_skill_ids: tuple[UUID, ...]
    mandatory_pending_reconstruction_skill_ids: tuple[UUID, ...]
    optional_measured_deficit_skill_ids: tuple[UUID, ...]
    optional_assessment_need_skill_ids: tuple[UUID, ...]
    optional_pending_reconstruction_skill_ids: tuple[UUID, ...]
    already_met_role_skill_ids: tuple[UUID, ...]
    non_role_skill_ids: tuple[UUID, ...]


@dataclass(frozen=True, slots=True)
class ProjectEvaluation:
    content_version_id: UUID
    content_item_id: UUID
    title: str
    graph_version_id: UUID
    estimated_minutes: int
    milestone_codes: tuple[str, ...]
    rubric_fingerprint: str | None
    difficulty: None
    difficulty_status: Literal["unavailable"]
    classification: CandidateClassification
    blockers: tuple[str, ...]
    target_skill_ids: tuple[UUID, ...]
    prerequisite_checks: tuple[PrerequisiteCheck, ...]
    ranking: RankingComponents
    novelty_basis: Literal["no_prior_project_enrollment", "prior_project_enrollment"]
    explanation: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RecommendationInputs:
    role_version_id: UUID
    graph_version_id: UUID
    model_id: UUID
    model_version: str
    role_targets: tuple[RoleSkillTarget, ...]
    observations: tuple[SkillObservation, ...]
    prior_enrolled_item_ids: frozenset[UUID]
    candidates: tuple[ProjectCandidate, ...]
    max_estimated_minutes: int | None = None


@dataclass(frozen=True, slots=True)
class RecommendationResult:
    algorithm_version: Literal["project-recommend-lex-v1"]
    role_version_id: UUID
    graph_version_id: UUID
    model_id: UUID
    model_version: str
    max_estimated_minutes: int | None
    recommended: tuple[ProjectEvaluation, ...]
    future_opportunities: tuple[ProjectEvaluation, ...]
    excluded: tuple[ProjectEvaluation, ...]
    unavailable_capabilities: tuple[str, ...]
    limitations: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class EffortProjection:
    """Read-only planning input projection; never mutates study plans."""

    content_version_id: UUID
    content_item_id: UUID
    estimated_minutes: int
    milestone_count: int
    difficulty: None = None
    auto_scheduled: Literal[False] = False


@dataclass(frozen=True, slots=True)
class MilestoneProgress:
    code: str
    ordinal: int
    outcome: str
    status: MilestoneStatus
    submission_count: int
    latest_artifact_id: UUID | None
    approved_artifact_id: UUID | None


@dataclass(frozen=True, slots=True)
class ProjectProgressSummary:
    """Factual milestone counts only; no arbitrary percentage or mastery claim."""

    total_milestones: int
    not_submitted_count: int
    pending_review_count: int
    approved_count: int
    rejected_revision_required_count: int
    all_milestones_approved: bool
    milestones: tuple[MilestoneProgress, ...]


@dataclass(frozen=True, slots=True)
class ProjectEnrollmentRecord:
    id: UUID
    user_id: UUID
    version_id: UUID
    content_item_id: UUID
    content_fingerprint: str
    content_review_revision: int
    career_enrollment_id: UUID | None
    role_version_id: UUID | None
    graph_version_id: UUID
    rubric_fingerprint: str | None
    state: EnrollmentState
    revision: int
    command_id: UUID
    command_fingerprint: str
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    cancelled_at: datetime | None
    replayed: bool = False


@dataclass(frozen=True, slots=True)
class ProjectArtifactRecord:
    id: UUID
    enrollment_id: UUID
    user_id: UUID
    version_id: UUID
    milestone_key: str
    submission_ordinal: int
    object_key: str | None
    external_url: str | None
    deliverable_summary: str | None
    content_fingerprint: str
    submitted_at: datetime
    review_state: ReviewState
    revision: int
    review: dict[str, object] | None
    rubric_fingerprint: str | None
    reviewer_id: UUID | None
    reviewed_at: datetime | None
    command_id: UUID
    command_fingerprint: str
    verification_status: Literal[
        "unverified_metadata", "synthetic_rubric_approved", "synthetic_rubric_rejected"
    ]
    replayed: bool = False


@dataclass(frozen=True, slots=True)
class ProjectDetail:
    enrollment: ProjectEnrollmentRecord
    title: str
    estimated_minutes: int
    difficulty: None
    progress: ProjectProgressSummary
    completion_basis: Literal[
        "active", "reviewed_milestones_approved", "cancelled_by_student"
    ]
    artifacts: tuple[ProjectArtifactRecord, ...]
    historical_content_state: str
    historical_graph_state: str
    matches_current_role: bool | None
    unavailable_capabilities: tuple[str, ...] = UNAVAILABLE_CAPABILITIES


def build_review_payload(
    *,
    artifact_id: UUID,
    reviewer_id: UUID,
    milestone_key: str,
    rubric_fingerprint: str,
    content_fingerprint: str,
    met: bool,
    notes: str,
) -> dict[str, object]:
    require_uuid(artifact_id)
    require_uuid(reviewer_id)
    require_milestone_key(milestone_key)
    require_fingerprint(rubric_fingerprint, "rubric_fingerprint_invalid")
    require_fingerprint(content_fingerprint, "content_fingerprint_invalid")
    if type(met) is not bool:
        raise ProjectError("review_decision_invalid")
    clean_notes = validate_plain_text(
        notes, maximum=MAX_REVIEW_NOTES, code="review_notes_invalid", required=True
    )
    assert clean_notes is not None
    payload: dict[str, object] = {
        "schema_version": 1,
        "kind": "synthetic_rubric_review",
        "target_id": milestone_key,
        "met": met,
        "notes": clean_notes,
        "rubric_fingerprint": rubric_fingerprint,
        "content_fingerprint": content_fingerprint,
        "artifact_id": str(artifact_id),
        "reviewer_id": str(reviewer_id),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if len(encoded) > MAX_REVIEW_BYTES:
        raise ProjectError("review_payload_limit")
    return payload


def derive_milestone_progress(
    milestones: tuple[tuple[str, str], ...],
    artifacts: tuple[ProjectArtifactRecord, ...],
) -> ProjectProgressSummary:
    """Derive unordered milestone progress purely from immutable artifacts."""
    by_milestone: dict[str, list[ProjectArtifactRecord]] = {}
    for artifact in artifacts:
        by_milestone.setdefault(artifact.milestone_key, []).append(artifact)
    rows: list[MilestoneProgress] = []
    not_submitted = pending = approved = rejected = 0
    for ordinal, (code, outcome) in enumerate(milestones, start=1):
        ordered = sorted(
            by_milestone.get(code, ()), key=lambda row: row.submission_ordinal
        )
        if not ordered:
            status: MilestoneStatus = "not_submitted"
            not_submitted += 1
            latest_id = approved_id = None
        else:
            latest = ordered[-1]
            latest_id = latest.id
            approved_row = next(
                (row for row in ordered if row.review_state == "approved"), None
            )
            if approved_row is not None:
                status = "approved"
                approved += 1
                approved_id = approved_row.id
            elif latest.review_state == "pending":
                status = "submitted_pending_review"
                pending += 1
                approved_id = None
            else:
                status = "rejected_revision_required"
                rejected += 1
                approved_id = None
        rows.append(
            MilestoneProgress(
                code=code,
                ordinal=ordinal,
                outcome=outcome,
                status=status,
                submission_count=len(ordered),
                latest_artifact_id=latest_id,
                approved_artifact_id=approved_id,
            )
        )
    return ProjectProgressSummary(
        total_milestones=len(rows),
        not_submitted_count=not_submitted,
        pending_review_count=pending,
        approved_count=approved,
        rejected_revision_required_count=rejected,
        all_milestones_approved=bool(rows) and approved == len(rows),
        milestones=tuple(rows),
    )
