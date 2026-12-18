"""FR-08/09/13/14: typed assessment contracts and learner-safe projections.

Private answer keys, accepted alternatives, hidden judge cases and reviewer
notes never appear in submission envelopes, stored grading_result JSONB or
student feedback/result DTOs.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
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

from lockin_api.learning.progress_contracts import LearningError

MAX_ANSWER_BYTES = 65536
MAX_RESULT_BYTES = 65536
MAX_QUESTION_COUNT = 64
MAX_OPTIONS = 16
MAX_ATTEMPT_REVISION = 9223372036854775807
ALLOWED_MODES = frozenset({"practice", "diagnostic", "independent", "revision"})
ALLOWED_ATTEMPT_STATUSES = frozenset(
    {"in_progress", "submitted", "graded", "failed", "cancelled"}
)
ALLOWED_CODE_MODES = frozenset({"custom", "sample", "submit"})
ALLOWED_CODE_LANGUAGES = frozenset({"python", "java", "cpp", "javascript"})
ALLOWED_CODE_STATES = frozenset(
    {"queued", "running", "succeeded", "failed", "cancelled"}
)

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_SOURCE_KEY_RE = re.compile(r"^\S{1,512}$")


class AssessmentError(LearningError):
    """Typed assessment and scoring failure."""


def _clean_text(value: str, *, maximum: int, code: str) -> str:
    if type(value) is not str:
        raise AssessmentError(code)
    cleaned = value.strip()
    if not cleaned or len(cleaned) > maximum:
        raise AssessmentError(code)
    return cleaned


def _clean_id(value: str, code: str = "identifier_invalid") -> str:
    if type(value) is not str or not _ID_RE.fullmatch(value):
        raise AssessmentError(code)
    return value


class StrictAssessmentModel(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")


class UnansweredInput(StrictAssessmentModel):
    answer_type: Literal["unanswered"]


class SingleChoiceInput(StrictAssessmentModel):
    answer_type: Literal["single_choice"]
    value: Annotated[str, Field(min_length=1, max_length=200)]

    @field_validator("value")
    @classmethod
    def _clean(cls, v: str) -> str:
        return _clean_text(v, maximum=200, code="answer_malformed")


class MultipleChoiceInput(StrictAssessmentModel):
    answer_type: Literal["multiple_choice"]
    values: Annotated[tuple[str, ...], Field(min_length=1, max_length=MAX_OPTIONS)]

    @field_validator("values", mode="before")
    @classmethod
    def _coerce_list(cls, vals: object) -> object:
        return tuple(vals) if isinstance(vals, list) else vals

    @field_validator("values")
    @classmethod
    def _clean_unique(cls, vals: tuple[str, ...]) -> tuple[str, ...]:
        cleaned = tuple(
            _clean_text(v, maximum=200, code="answer_malformed") for v in vals
        )
        if len(cleaned) != len(set(cleaned)):
            raise AssessmentError("duplicate_option_identifier")
        return cleaned


class TrueFalseInput(StrictAssessmentModel):
    answer_type: Literal["true_false"]
    value: bool


class NumericalInput(StrictAssessmentModel):
    answer_type: Literal["numerical"]
    value: str | int | Decimal

    @field_validator("value")
    @classmethod
    def _finite_number(cls, v: str | int | Decimal) -> str:
        if type(v) is bool or isinstance(v, float):
            raise AssessmentError("numerical_invalid")
        if type(v) is int:
            return str(v)
        if isinstance(v, Decimal):
            if not v.is_finite():
                raise AssessmentError("numerical_invalid")
            return str(v)
        if not isinstance(v, str):
            raise AssessmentError("numerical_invalid")
        cleaned = _clean_text(v, maximum=64, code="numerical_invalid")
        try:
            parsed = Decimal(cleaned)
        except InvalidOperation:
            raise AssessmentError("numerical_invalid") from None
        if not parsed.is_finite():
            raise AssessmentError("numerical_invalid")
        return cleaned


class ShortAnswerInput(StrictAssessmentModel):
    answer_type: Literal["short_answer"]
    value: Annotated[str, Field(min_length=1, max_length=500)]

    @field_validator("value")
    @classmethod
    def _clean(cls, v: str) -> str:
        return _clean_text(v, maximum=500, code="answer_malformed")


class StructuredObjectiveInput(StrictAssessmentModel):
    answer_type: Literal["structured_objective"]
    fields: Annotated[dict[str, str], Field(min_length=1, max_length=16)]

    @field_validator("fields")
    @classmethod
    def _clean_fields(cls, mapping: dict[str, str]) -> dict[str, str]:
        cleaned: dict[str, str] = {}
        for key in sorted(mapping):
            k = _clean_id(key, code="answer_malformed")
            v = _clean_text(mapping[key], maximum=500, code="answer_malformed")
            cleaned[k] = v
        return cleaned


AnswerInput = Annotated[
    UnansweredInput
    | SingleChoiceInput
    | MultipleChoiceInput
    | TrueFalseInput
    | NumericalInput
    | ShortAnswerInput
    | StructuredObjectiveInput,
    Field(discriminator="answer_type"),
]

_ANSWER_ADAPTER: TypeAdapter[AnswerInput] = TypeAdapter(AnswerInput)


def parse_answer_input(raw: object) -> AnswerInput:
    try:
        return _ANSWER_ADAPTER.validate_python(raw)
    except AssessmentError:
        raise
    except ValidationError as exc:
        for err in exc.errors():
            ctx_err = err.get("ctx", {}).get("error")
            if isinstance(ctx_err, AssessmentError):
                raise ctx_err from None
        raise AssessmentError("answer_malformed") from None
    except (ValueError, TypeError):
        raise AssessmentError("answer_malformed") from None


class SubmissionEnvelope(StrictAssessmentModel):
    schema_version: Literal[1] = 1
    answers: Annotated[dict[str, AnswerInput], Field(max_length=MAX_QUESTION_COUNT)] = (
        Field(default_factory=dict)
    )

    @field_validator("answers")
    @classmethod
    def _validate_keys(cls, mapping: dict[str, AnswerInput]) -> dict[str, AnswerInput]:
        return {
            _clean_id(k, code="question_identifier_invalid"): mapping[k]
            for k in sorted(mapping)
        }

    @model_validator(mode="after")
    def _check_schema(self) -> SubmissionEnvelope:
        if type(self.schema_version) is not int:
            raise AssessmentError("answer_malformed")
        return self


def encode_submission(envelope: SubmissionEnvelope) -> dict[str, object]:
    if type(envelope) is not SubmissionEnvelope:
        raise AssessmentError("answer_malformed")
    revalidated = SubmissionEnvelope.model_validate(
        envelope.model_dump(mode="python", warnings=False)
    )
    payload_dict: dict[str, object] = revalidated.model_dump(mode="json")
    raw = json.dumps(
        payload_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    )
    if len(raw.encode("utf-8")) > MAX_ANSWER_BYTES:
        raise AssessmentError("answer_size_limit")
    return payload_dict


def decode_submission(raw: object) -> SubmissionEnvelope:
    if not isinstance(raw, dict) or type(raw.get("schema_version")) is not int:
        raise AssessmentError("answer_malformed")
    try:
        encoded = json.dumps(
            raw, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        )
        if len(encoded.encode("utf-8")) > MAX_ANSWER_BYTES:
            raise AssessmentError("answer_size_limit")
        return SubmissionEnvelope.model_validate_json(encoded)
    except AssessmentError:
        raise
    except (ValidationError, ValueError, TypeError):
        raise AssessmentError("answer_malformed") from None


class StoredQuestionOutcome(StrictAssessmentModel):
    question_id: str
    answer_type: str
    is_correct: bool
    unanswered: bool
    earned_points: str
    max_points: str


class GradingResultEnvelope(StrictAssessmentModel):
    schema_version: Literal[1] = 1
    algorithm_version: Annotated[str, Field(min_length=1, max_length=64)]
    question_outcomes: Annotated[
        tuple[StoredQuestionOutcome, ...], Field(max_length=MAX_QUESTION_COUNT)
    ]
    earned_points: str
    max_points: str
    normalized_score: str | None
    unanswered_count: Annotated[int, Field(strict=True, ge=0, le=MAX_QUESTION_COUNT)]
    correct_count: Annotated[int, Field(strict=True, ge=0, le=MAX_QUESTION_COUNT)]
    question_count: Annotated[int, Field(strict=True, ge=0, le=MAX_QUESTION_COUNT)]
    objective_codes: Annotated[tuple[str, ...], Field(max_length=32)]
    skill_ids: Annotated[tuple[str, ...], Field(max_length=64)]
    content_fingerprint: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    content_review_revision: Annotated[int, Field(strict=True, ge=1)]


def encode_grading_result(envelope: GradingResultEnvelope) -> dict[str, object]:
    payload_dict: dict[str, object] = envelope.model_dump(mode="json")
    raw = json.dumps(
        payload_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    )
    if len(raw.encode("utf-8")) > MAX_RESULT_BYTES:
        raise AssessmentError("grading_result_size_limit")
    return payload_dict


def decode_grading_result(raw: object) -> GradingResultEnvelope:
    if not isinstance(raw, dict) or type(raw.get("schema_version")) is not int:
        raise AssessmentError("grading_result_invalid")
    try:
        return GradingResultEnvelope.model_validate_json(json.dumps(raw))
    except (ValidationError, ValueError, TypeError):
        raise AssessmentError("grading_result_invalid") from None


@dataclass(frozen=True, slots=True)
class QuestionOutcomeDTO:
    question_id: str
    answer_type: str
    is_correct: bool
    unanswered: bool
    earned_points: Decimal
    max_points: Decimal


@dataclass(frozen=True, slots=True)
class AttemptRecord:
    id: UUID
    user_id: UUID
    version_id: UUID
    content_kind: str
    mode: str
    status: str
    revision: int
    content_fingerprint: str
    content_review_revision: int
    hints_used: int
    independent: bool
    answers: dict[str, AnswerInput]
    created_at: datetime
    updated_at: datetime
    submitted_at: datetime | None
    graded_at: datetime | None
    cancelled_at: datetime | None
    content_eligible: bool
    replayed: bool = False


@dataclass(frozen=True, slots=True)
class AttemptResultRecord:
    attempt_id: UUID
    user_id: UUID
    version_id: UUID
    mode: str
    status: str
    revision: int
    content_fingerprint: str
    content_review_revision: int
    hints_used: int
    independent: bool
    scoring_algorithm_version: str
    earned_points: Decimal
    max_points: Decimal
    normalized_score: Decimal | None
    unanswered_count: int
    correct_count: int
    question_count: int
    question_outcomes: tuple[QuestionOutcomeDTO, ...]
    objective_codes: tuple[str, ...]
    skill_ids: tuple[UUID, ...]
    submitted_at: datetime
    graded_at: datetime
    content_eligible: bool
    replayed: bool = False


@dataclass(frozen=True, slots=True)
class FeedbackRecord:
    attempt_id: UUID
    version_id: UUID
    earned_points: Decimal
    max_points: Decimal
    normalized_score: Decimal | None
    unanswered_count: int
    correctness_summary: str
    question_outcomes: tuple[QuestionOutcomeDTO, ...]
    approved_explanation: str | None
    learning_objectives: tuple[str, ...]
    skill_ids: tuple[UUID, ...]
    answers_released: bool


@dataclass(frozen=True, slots=True)
class MasteryHandoffRecord:
    """Stable read-only contract for Task 005.5D evidence admission; not mastery."""

    student_id: UUID
    attempt_id: UUID
    content_version_id: UUID
    content_item_id: UUID
    content_fingerprint: str
    content_review_revision: int
    question_ids: tuple[str, ...]
    learning_objectives: tuple[str, ...]
    skill_ids: tuple[UUID, ...]
    earned_points: Decimal
    max_points: Decimal
    normalized_score: Decimal | None
    independent: bool
    scoring_algorithm_version: str
    grading_provenance: str
    completed_at: datetime


@dataclass(frozen=True, slots=True)
class AttemptHistoryPage:
    items: tuple[AttemptRecord, ...]
    next_cursor: tuple[datetime, UUID] | None


@dataclass(frozen=True, slots=True)
class CodeRunRecord:
    id: UUID
    user_id: UUID
    version_id: UUID
    attempt_id: UUID | None
    job_id: UUID | None
    mode: str
    language: str
    source_key: str
    source_sha256: str
    source_bytes: int
    content_fingerprint: str
    state: str
    revision: int
    verdict: str | None
    public_result: dict[str, object] | None
    execution_available: bool
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    replayed: bool = False


def validate_source_metadata(
    *, language: str, mode: str, source_key: str, source_sha256: str, source_bytes: int
) -> None:
    if type(language) is not str or language not in ALLOWED_CODE_LANGUAGES:
        raise AssessmentError("code_language_unsupported")
    if type(mode) is not str or mode not in ALLOWED_CODE_MODES:
        raise AssessmentError("code_mode_invalid")
    if type(source_key) is not str or not _SOURCE_KEY_RE.fullmatch(source_key):
        raise AssessmentError("source_key_invalid")
    if type(source_sha256) is not str or not _SHA_RE.fullmatch(source_sha256):
        raise AssessmentError("source_sha256_invalid")
    if type(source_bytes) is not int or not 1 <= source_bytes <= 65536:
        raise AssessmentError("source_bytes_invalid")
