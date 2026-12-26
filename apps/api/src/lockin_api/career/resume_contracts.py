"""FR-23: frozen schema-1 ResumeBody contracts with final P10 section limits."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

TEMPLATE_ID: Literal["structured-factual-v1"] = "structured-factual-v1"
ALGORITHM_VERSION: Literal["resume-generate-factual-v1"] = "resume-generate-factual-v1"
EXPORT_FORMAT: Literal["resume-export-json-v1"] = "resume-export-json-v1"
MAX_RESUME_BYTES = 131072
MAX_EDUCATION_ENTRIES = 16
MAX_EXPERIENCE_ENTRIES = 32
MAX_CERTIFICATION_ENTRIES = 32
MAX_AWARD_ENTRIES = 32
MAX_ACHIEVEMENT_ENTRIES = 64
MAX_PROJECT_ENTRIES = 64
MAX_CONTACT_FIELDS = 16
MAX_CONTACT_VALUE_CHARS = 200
MAX_SKILLS = 256
MAX_TITLE_CHARS = 200
MAX_DESCRIPTION_CHARS = 2000
MAX_PAGE_LIMIT = 100
DEFAULT_PAGE_LIMIT = 20
MAX_REVISION = 9223372036854775807

UNAVAILABLE_RESUME_CAPABILITIES = (
    "pdf_export",
    "docx_export",
    "github_integration",
    "ats_score",
    "employability_score",
    "hiring_probability",
    "proficiency_labels",
    "public_portfolio_hosting",
)

ResumeState = Literal["draft", "finalized"]
Provenance = Literal["self_reported", "reviewed", "assessed"]
SkillEvidenceStatus = Literal[
    "observed_meets_target",
    "observed_below_target",
    "pending_reconstruction",
    "unknown",
    "excluded_only",
    "project_associated_only",
    "learning_resource_only",
]


class ResumeError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def require_uuid(value: object, code: str = "identifier_invalid") -> UUID:
    if type(value) is not UUID:
        raise ResumeError(code)
    return value


def require_limit(limit: int) -> int:
    if type(limit) is not int or not 1 <= limit <= MAX_PAGE_LIMIT:
        raise ResumeError("limit_invalid")
    return limit


def require_revision(value: int) -> int:
    if type(value) is not int or not 1 <= value <= MAX_REVISION:
        raise ResumeError("revision_invalid")
    return value


def require_title(value: object) -> str:
    if (
        type(value) is not str
        or not 1 <= len(value) <= MAX_TITLE_CHARS
        or not value.strip()
        or "\x00" in value
    ):
        raise ResumeError("title_invalid")
    return value


def canonical_json(payload: object) -> str:
    """UTF-8 compact sorted JSON matching PostgreSQL lockin.mastery_canonical."""
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def canonical_fingerprint(payload: object) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def _clean_text(value: str) -> str:
    if not value.strip() or "\x00" in value:
        raise ValueError("text_invalid")
    return value


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    @field_validator("*", mode="after")
    @classmethod
    def no_nul_or_blank(cls, value: object) -> object:
        if isinstance(value, str):
            return _clean_text(value)
        return value


def _validate_contact_fields(value: dict[str, str]) -> dict[str, str]:
    if len(value) > MAX_CONTACT_FIELDS:
        raise ValueError("resume_section_limit:contact_fields")
    for k, v in value.items():
        if not isinstance(k, str) or not isinstance(v, str):
            raise TypeError("contact_invalid")
        _clean_text(k)
        _clean_text(v)
        if len(v) > MAX_CONTACT_VALUE_CHARS:
            raise ValueError("contact_value_limit")
    return value


class ResumeHeader(_Strict):
    display_name: Annotated[str, Field(min_length=1, max_length=100)]
    education_year: Annotated[int, Field(ge=1, le=4)] | None = None
    contact_fields: dict[str, str] = Field(default_factory=dict)

    @field_validator("contact_fields")
    @classmethod
    def clean_contacts(cls, value: dict[str, str]) -> dict[str, str]:
        return _validate_contact_fields(value)


class ResumeTargetContext(_Strict):
    career_enrollment_id: str | None = None
    role_version_id: str | None = None
    role_title: str | None = None
    graph_version_id: str | None = None
    model_id: str | None = None
    model_version: str | None = None


class EducationEntry(_Strict):
    institution: Annotated[str, Field(min_length=1)]
    degree: Annotated[str, Field(min_length=1)]
    field_of_study: str | None = None
    start_year: Annotated[int, Field(ge=1900, le=2200)]
    end_year: Annotated[int, Field(ge=1900, le=2200)] | None = None
    grade: str | None = None
    provenance: Literal["self_reported"] = "self_reported"


class ExperienceEntry(_Strict):
    organization: Annotated[str, Field(min_length=1)]
    role_title: Annotated[str, Field(min_length=1)]
    start_date: Annotated[str, Field(min_length=1)]
    end_date: str | None = None
    summary: Annotated[str, Field(min_length=1, max_length=MAX_DESCRIPTION_CHARS)]
    provenance: Literal["self_reported"] = "self_reported"


class CertificationEntry(_Strict):
    name: Annotated[str, Field(min_length=1)]
    issuer: Annotated[str, Field(min_length=1)]
    issued_date: str | None = None
    credential_ref: str | None = None
    provenance: Literal["self_reported"] = "self_reported"


class AwardEntry(_Strict):
    title: Annotated[str, Field(min_length=1)]
    issuer: Annotated[str, Field(min_length=1)]
    awarded_date: str | None = None
    summary: str | None = None
    provenance: Literal["self_reported"] = "self_reported"


class AchievementEntry(_Strict):
    title: Annotated[str, Field(min_length=1, max_length=MAX_TITLE_CHARS)]
    description: Annotated[str, Field(min_length=1, max_length=MAX_DESCRIPTION_CHARS)]
    portfolio_artifact_id: str | None = None
    provenance: Provenance = "self_reported"


class MilestoneCounts(_Strict):
    total: Annotated[int, Field(ge=0)]
    approved: Annotated[int, Field(ge=0)]
    pending: Annotated[int, Field(ge=0)]
    rejected: Annotated[int, Field(ge=0)]
    not_submitted: Annotated[int, Field(ge=0)]


class ResumeSkillEntry(_Strict):
    skill_id: str
    skill_name: Annotated[str, Field(min_length=1)]
    is_required: bool | None = None
    role_weight: str = "0"
    evidence_status: SkillEvidenceStatus
    independent_evidence_count: Annotated[int, Field(ge=0)] = 0
    source_ids: tuple[str, ...] = ()

    @field_validator("role_weight")
    @classmethod
    def valid_weight(cls, value: str) -> str:
        parsed = Decimal(value)
        if not parsed.is_finite() or parsed < 0:
            raise ValueError("weight_invalid")
        return value


class ResumeProjectEntry(_Strict):
    enrollment_id: str
    portfolio_artifact_id: str | None = None
    content_version_id: str
    title: Annotated[str, Field(min_length=1, max_length=MAX_TITLE_CHARS)]
    project_state: Literal["active", "completed", "cancelled"]
    milestone_counts: MilestoneCounts
    rubric_review_basis: str
    associated_skill_ids: tuple[str, ...] = ()
    student_summary: str | None = None
    external_url: str | None = None
    external_url_status: Literal["none", "unverified_external_reference"] = "none"
    object_key: str | None = None
    object_key_status: Literal["none", "placeholder_metadata_only"] = "none"


class ResumeBody(_Strict):
    schema_version: Literal[1] = 1
    template_id: Literal["structured-factual-v1"] = TEMPLATE_ID
    algorithm_version: Literal["resume-generate-factual-v1"] = ALGORITHM_VERSION
    header: ResumeHeader
    target_context: ResumeTargetContext
    education: Annotated[
        tuple[EducationEntry, ...], Field(max_length=MAX_EDUCATION_ENTRIES)
    ] = ()
    experience: Annotated[
        tuple[ExperienceEntry, ...], Field(max_length=MAX_EXPERIENCE_ENTRIES)
    ] = ()
    certifications: Annotated[
        tuple[CertificationEntry, ...], Field(max_length=MAX_CERTIFICATION_ENTRIES)
    ] = ()
    awards: Annotated[tuple[AwardEntry, ...], Field(max_length=MAX_AWARD_ENTRIES)] = ()
    achievements: Annotated[
        tuple[AchievementEntry, ...], Field(max_length=MAX_ACHIEVEMENT_ENTRIES)
    ] = ()
    skills: Annotated[tuple[ResumeSkillEntry, ...], Field(max_length=MAX_SKILLS)] = ()
    projects: Annotated[
        tuple[ResumeProjectEntry, ...], Field(max_length=MAX_PROJECT_ENTRIES)
    ] = ()
    unavailable_capabilities: tuple[str, ...] = UNAVAILABLE_RESUME_CAPABILITIES


class StudentResumeSections(_Strict):
    """Caller-editable self-reported sections only; never server factual claims."""

    contact_fields: dict[str, str] = Field(default_factory=dict)
    education: Annotated[
        tuple[EducationEntry, ...], Field(max_length=MAX_EDUCATION_ENTRIES)
    ] = ()
    experience: Annotated[
        tuple[ExperienceEntry, ...], Field(max_length=MAX_EXPERIENCE_ENTRIES)
    ] = ()
    certifications: Annotated[
        tuple[CertificationEntry, ...], Field(max_length=MAX_CERTIFICATION_ENTRIES)
    ] = ()
    awards: Annotated[tuple[AwardEntry, ...], Field(max_length=MAX_AWARD_ENTRIES)] = ()
    achievements: Annotated[
        tuple[AchievementEntry, ...], Field(max_length=MAX_ACHIEVEMENT_ENTRIES)
    ] = ()

    @field_validator("contact_fields")
    @classmethod
    def clean_contacts(cls, value: dict[str, str]) -> dict[str, str]:
        return _validate_contact_fields(value)


def _validation_error_code(exc: ValidationError) -> str:
    for err in exc.errors():
        msg = str(err.get("msg", ""))
        if "contact_value_limit" in msg:
            return "contact_value_limit"
        if "resume_section_limit:contact_fields" in msg:
            return "resume_section_limit"
        if err.get("type") == "too_long":
            loc = err.get("loc", ())
            field = loc[0] if loc else ""
            if field == "projects":
                return "project_section_limit"
            if field == "skills":
                return "skill_section_limit"
            if field in {
                "education",
                "experience",
                "certifications",
                "awards",
                "achievements",
            }:
                return "resume_section_limit"
    return "resume_body_invalid"


def validate_and_fingerprint_body(
    raw_body: dict[str, object],
) -> tuple[dict[str, object], str, int]:
    """Validate frozen schema-1 ResumeBody, enforce section limits and 128 KiB UTF-8 cap."""
    try:
        raw_encoded = canonical_json(raw_body)
    except (TypeError, ValueError):
        raise ResumeError("resume_body_invalid") from None
    try:
        parsed = ResumeBody.model_validate_json(raw_encoded)
    except ValidationError as exc:
        raise ResumeError(_validation_error_code(exc)) from None
    dumped = parsed.model_dump(mode="json")
    encoded = canonical_json(dumped)
    byte_len = len(encoded.encode("utf-8"))
    if byte_len > MAX_RESUME_BYTES:
        raise ResumeError("resume_body_limit")
    return dumped, hashlib.sha256(encoded.encode("utf-8")).hexdigest(), byte_len


@dataclass(frozen=True, slots=True)
class ResumeDraftRecord:
    id: UUID
    user_id: UUID
    lineage_id: UUID
    version: int
    state: ResumeState
    title: str
    role_version_id: UUID | None
    graph_version_id: UUID | None
    model_id: UUID | None
    template_id: str
    algorithm_version: str
    body: dict[str, object]
    body_fingerprint: str
    revision: int
    command_id: UUID
    command_fingerprint: str
    created_at: datetime
    updated_at: datetime
    finalized_at: datetime | None
    replayed: bool = False


@dataclass(frozen=True, slots=True)
class ResumeJsonExport:
    """Structured JSON export projection only (P9); no PDF/DOCX rendered."""

    resume_id: UUID
    lineage_id: UUID
    version: int
    state: ResumeState
    export_format: Literal["resume-export-json-v1"]
    body_fingerprint: str
    body: dict[str, object]
    actual_pdf_available: Literal[False] = False
    unavailable_capabilities: tuple[str, ...] = UNAVAILABLE_RESUME_CAPABILITIES
