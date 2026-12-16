"""FR-09/29/NFR-09: private synthetic assessment and asset contracts; no grader."""

import re
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from lockin_api.catalog.content_payloads import (
    ContentError,
    Ids,
    LongText,
    ShortText,
    StrictModel,
    serialize_body,
    validate_url,
)


def finite_weight(value: Decimal) -> Decimal:
    if not value.is_finite() or not Decimal("0.000001") <= value <= Decimal(
        "999999.999999"
    ):
        raise ValueError("weight_invalid")
    exponent = value.as_tuple().exponent
    if not isinstance(exponent, int) or exponent < -6:
        raise ValueError("weight_precision")
    return value


Weight = Annotated[Decimal, Field(allow_inf_nan=False)]


class AnswerSpec(StrictModel):
    schema_version: Literal[1]
    kind: Literal["answers"]
    question_id: Literal["main"]
    correct_answers: Annotated[
        tuple[ShortText, ...], Field(min_length=1, max_length=16)
    ]
    accepted_alternatives: Annotated[tuple[ShortText, ...], Field(max_length=16)]
    weight: Weight
    rubric_refs: Ids
    explanation: LongText
    grading_mode: Literal["exact", "alternatives"]

    @field_validator("weight")
    @classmethod
    def weight_valid(cls, value: Decimal) -> Decimal:
        return finite_weight(value)


class RubricCriterion(StrictModel):
    target_id: ShortText
    description: ShortText
    weight: Weight

    @field_validator("weight")
    @classmethod
    def weight_valid(cls, value: Decimal) -> Decimal:
        return finite_weight(value)


class RubricSpec(StrictModel):
    schema_version: Literal[1]
    kind: Literal["rubric"]
    criteria: Annotated[tuple[RubricCriterion, ...], Field(min_length=1, max_length=32)]
    explanation: LongText


ScoringSpec = AnswerSpec | RubricSpec


def validate_scoring_spec(body: dict[str, object]) -> ScoringSpec:
    if not isinstance(body, dict) or type(body.get("schema_version")) is not int:
        raise ContentError("scoring_spec_invalid")
    encoded = serialize_body(body)
    if len(encoded) > 65536:
        raise ContentError("scoring_spec_size")
    model: type[AnswerSpec | RubricSpec] = (
        AnswerSpec if body.get("kind") == "answers" else RubricSpec
    )
    try:
        spec = model.model_validate_json(encoded)
    except ValidationError:
        raise ContentError("scoring_spec_invalid") from None
    if isinstance(spec, AnswerSpec):
        answers = (*spec.correct_answers, *spec.accepted_alternatives)
        if len(answers) != len(set(answers)) or len(spec.rubric_refs) != len(
            set(spec.rubric_refs)
        ):
            raise ContentError("duplicate_answer_or_reference")
    elif len({c.target_id for c in spec.criteria}) != len(spec.criteria):
        raise ContentError("duplicate_rubric_target")
    return spec


class AssetMetadata(StrictModel):
    kind: Literal["image", "diagram", "document", "video_reference", "attachment"]
    object_key: Annotated[str, Field(min_length=1, max_length=512)]
    mime_type: Annotated[str, Field(min_length=1, max_length=100)]
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    license: ShortText
    source_url: Annotated[str, Field(max_length=2048)] | None = None
    source_identifier: ShortText | None = None

    @field_validator("source_url")
    @classmethod
    def url_valid(cls, value: str | None) -> str | None:
        return validate_url(value)


MIME_TYPES = {
    "image": {"image/png", "image/jpeg", "image/webp"},
    "diagram": {"image/svg+xml", "image/png"},
    "document": {"application/pdf", "text/plain"},
    "video_reference": {"text/uri-list"},
    "attachment": {"application/pdf", "text/plain", "image/png"},
}


def validate_asset_owner(asset: AssetMetadata, version_id: UUID) -> None:
    prefix = f"content/{version_id}/"
    suffix = asset.object_key.removeprefix(prefix)
    if (
        not asset.object_key.startswith(prefix)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,200}", suffix)
        or any(p in {"", ".", ".."} for p in suffix.split("/"))
    ):
        raise ContentError("asset_owner_invalid")
    if asset.mime_type not in MIME_TYPES[asset.kind]:
        raise ContentError("asset_mime_invalid")
    if asset.kind == "video_reference" and (
        not asset.source_url or not asset.source_identifier
    ):
        raise ContentError("asset_source_required")


class CaseSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    ordinal: Annotated[int, Field(strict=True, ge=0, le=63)]
    is_public: bool
    input: Annotated[str, Field(max_length=32768)]
    expected_output: Annotated[str, Field(max_length=32768)]
    weight: Weight

    @field_validator("input", "expected_output", mode="before")
    @classmethod
    def case_text(cls, value: str) -> str:
        if (
            not isinstance(value, str)
            or "\x00" in value
            or len(value.encode("utf-8")) > 32768
        ):
            raise ValueError("case_text_invalid")
        return value

    @field_validator("weight")
    @classmethod
    def weight_valid(cls, value: Decimal) -> Decimal:
        return finite_weight(value)


def validate_cases(cases: tuple[CaseSpec, ...]) -> tuple[CaseSpec, ...]:
    if not 1 <= len(cases) <= 64:
        raise ContentError("case_limit")
    ordered = tuple(sorted(cases, key=lambda c: c.ordinal))
    if [c.ordinal for c in ordered] != list(range(len(ordered))):
        raise ContentError("case_order_invalid")
    if len({c.input for c in ordered}) != len(ordered):
        raise ContentError("duplicate_case_input")
    return ordered
