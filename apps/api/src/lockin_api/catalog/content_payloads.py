"""FR-05/06/17/NFR-09: strict educational JSON contracts; no execution or fetching."""

import json
from collections.abc import Mapping
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)

MAX_BODY_BYTES = 256 * 1024
MAX_DEPTH = 8
MAX_NODES = 10000
KINDS = frozenset(
    {
        "lesson",
        "video",
        "visualizer",
        "quiz",
        "problem",
        "paper",
        "project",
        "interview",
    }
)
ShortText = Annotated[
    str, StringConstraints(min_length=1, max_length=200, pattern=r"\S")
]
LongText = Annotated[
    str, StringConstraints(min_length=1, max_length=50000, pattern=r"\S")
]
OutcomeText = Annotated[
    str, StringConstraints(min_length=1, max_length=1000, pattern=r"\S")
]
Code = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,63}$")]
Minutes = Annotated[int, Field(strict=True, ge=1, le=10080)]
Ids = Annotated[tuple[UUID, ...], Field(max_length=32)]
Difficulty = Literal["beginner", "intermediate", "advanced"]


class ContentError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def validate_url(value: str | None) -> str | None:
    if value is None:
        return None
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= 2048
        or any(ord(c) <= 32 for c in value)
    ):
        raise ValueError("source_url_invalid")
    try:
        parsed = urlsplit(value)
        valid = (
            parsed.scheme == "https"
            and parsed.hostname
            and not parsed.username
            and not parsed.password
        )
        _ = parsed.port
    except ValueError:
        raise ValueError("source_url_invalid") from None
    if not valid:
        raise ValueError("source_url_invalid")
    return value


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    @field_validator("*", mode="after")
    @classmethod
    def clean_text(cls, value):
        if isinstance(value, str) and (not value.strip() or "\x00" in value):
            raise ValueError("text_invalid")
        return value


class Objective(StrictModel):
    code: Code
    outcome: OutcomeText
    skill_ids: Annotated[tuple[UUID, ...], Field(min_length=1, max_length=256)]

    @field_validator("skill_ids")
    @classmethod
    def unique_skills(cls, value: tuple[UUID, ...]) -> tuple[UUID, ...]:
        if len(value) != len(set(value)):
            raise ValueError("duplicate_skill")
        return value


class Envelope(StrictModel):
    schema_version: Literal[1]
    graph_id: UUID
    estimated_minutes: Minutes
    objectives: Annotated[tuple[Objective, ...], Field(min_length=1, max_length=32)]
    prerequisite_skill_ids: Annotated[tuple[UUID, ...], Field(max_length=256)]

    @model_validator(mode="after")
    def unique_envelope(self):
        if type(self.schema_version) is not int:
            raise ValueError("schema_version_invalid")
        if len({o.code for o in self.objectives}) != len(self.objectives):
            raise ValueError("duplicate_objective")
        if len(set(self.prerequisite_skill_ids)) != len(self.prerequisite_skill_ids):
            raise ValueError("duplicate_prerequisite")
        return self


class WorkedExample(StrictModel):
    input_text: LongText
    output_text: LongText
    explanation: LongText


class LessonPayload(Envelope):
    explanation: LongText
    worked_examples: Annotated[
        tuple[WorkedExample, ...], Field(min_length=1, max_length=32)
    ]
    practice_refs: Ids


class VideoPayload(Envelope):
    source_url: Annotated[str, Field(max_length=2048)]
    language: Annotated[
        str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")
    ]
    duration_seconds: Annotated[int, Field(strict=True, ge=1, le=604800)]
    captions_available: bool
    transcript_available: bool

    @field_validator("source_url")
    @classmethod
    def source(cls, value: str) -> str:
        validate_url(value)
        return value


class Section(StrictModel):
    label: ShortText
    locator: ShortText


class PaperPayload(Envelope):
    title: ShortText
    authors: Annotated[tuple[ShortText, ...], Field(min_length=1, max_length=64)]
    publication_year: Annotated[int, Field(strict=True, ge=1000, le=2100)]
    doi: (
        Annotated[
            str, StringConstraints(pattern=r"^10\.[0-9]{4,9}/[^\s]+$", max_length=200)
        ]
        | None
    ) = None
    source_identifier: ShortText | None = None
    source_url: Annotated[str, Field(max_length=2048)]
    license: ShortText
    difficulty: Difficulty
    sections: Annotated[tuple[Section, ...], Field(min_length=1, max_length=128)]

    @field_validator("source_url")
    @classmethod
    def source(cls, value: str) -> str:
        validate_url(value)
        return value


class AssessmentPayload(Envelope):
    prompt: LongText
    examples: Annotated[tuple[WorkedExample, ...], Field(min_length=1, max_length=32)]
    assessment_refs: Ids


class VisualizerConfig(StrictModel):
    operation: Literal["iterate", "linear_search"]
    values: Annotated[
        tuple[Annotated[int, Field(strict=True, ge=-1000000, le=1000000)], ...],
        Field(min_length=1, max_length=100),
    ]
    search_target: (
        Annotated[int, Field(strict=True, ge=-1000000, le=1000000)] | None
    ) = None

    @model_validator(mode="after")
    def operation_fields(self):
        if (self.operation == "linear_search") != (self.search_target is not None):
            raise ValueError("configuration_invalid")
        return self


class VisualizerPayload(Envelope):
    configuration: VisualizerConfig


class Milestone(StrictModel):
    code: Code
    outcome: OutcomeText
    deliverables: Annotated[tuple[OutcomeText, ...], Field(min_length=1, max_length=16)]


class ProjectPayload(Envelope):
    milestones: Annotated[tuple[Milestone, ...], Field(min_length=1, max_length=32)]
    expected_deliverables: Annotated[
        tuple[OutcomeText, ...], Field(min_length=1, max_length=32)
    ]
    rubric_refs: Ids

    @model_validator(mode="after")
    def unique_milestones(self):
        if len({m.code for m in self.milestones}) != len(self.milestones):
            raise ValueError("duplicate_milestone")
        return self


class InterviewPayload(Envelope):
    topic: ShortText
    difficulty: Difficulty
    question_refs: Ids
    rubric_refs: Ids


Payload = (
    LessonPayload
    | VideoPayload
    | PaperPayload
    | AssessmentPayload
    | VisualizerPayload
    | ProjectPayload
    | InterviewPayload
)
PAYLOAD_TYPES: dict[str, type[Envelope]] = {
    "lesson": LessonPayload,
    "video": VideoPayload,
    "paper": PaperPayload,
    "quiz": AssessmentPayload,
    "problem": AssessmentPayload,
    "visualizer": VisualizerPayload,
    "project": ProjectPayload,
    "interview": InterviewPayload,
}


def serialize_body(body: Mapping[str, object]) -> bytes:
    """Bound depth/nodes/text before serialization, including cyclic Python containers."""
    pending: list[tuple[object, int]] = [(dict(body), 1)]
    nodes = 0
    text_bytes = 0
    while pending:
        value, depth = pending.pop()
        nodes += 1
        if depth > MAX_DEPTH:
            raise ContentError("body_depth")
        if nodes > MAX_NODES:
            raise ContentError("body_complexity")
        if isinstance(value, dict):
            for key, child in value.items():
                if not isinstance(key, str):
                    raise ContentError("body_invalid")
                pending.extend(((key, depth + 1), (child, depth + 1)))
        elif isinstance(value, (list, tuple)):
            if len(value) > MAX_NODES:
                raise ContentError("body_complexity")
            pending.extend((child, depth + 1) for child in value)
        elif isinstance(value, str):
            if len(value) > MAX_BODY_BYTES or "\x00" in value:
                raise ContentError("body_invalid")
            try:
                text_bytes += len(value.encode("utf-8"))
            except UnicodeError:
                raise ContentError("body_invalid") from None
            if text_bytes > MAX_BODY_BYTES:
                raise ContentError("body_size")
        elif value is not None and type(value) not in (int, float, bool):
            raise ContentError("body_invalid")
    try:
        encoded = json.dumps(
            body, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError):
        raise ContentError("body_invalid") from None
    if len(encoded) > MAX_BODY_BYTES:
        raise ContentError("body_size")
    return encoded


def validate_payload(kind: str, body: Mapping[str, object]) -> Envelope:
    if not isinstance(kind, str) or kind not in PAYLOAD_TYPES:
        raise ContentError("kind_invalid")
    if not isinstance(body, Mapping):
        raise ContentError("body_object_required")
    if type(body.get("schema_version")) is not int:
        raise ContentError("schema_version_invalid")
    encoded = serialize_body(body)
    try:
        payload = PAYLOAD_TYPES[kind].model_validate_json(encoded)
    except ValidationError:
        raise ContentError("payload_invalid") from None
    # Defaults and canonical UUIDs can change encoding length; cap persisted bytes too.
    serialize_body(payload.model_dump(mode="json"))
    content_references(payload)
    return payload


def content_references(payload: Envelope) -> tuple[tuple[UUID, tuple[str, ...]], ...]:
    groups: list[tuple[tuple[UUID, ...], tuple[str, ...]]] = []
    if isinstance(payload, LessonPayload):
        groups.append((payload.practice_refs, ("quiz", "problem", "project")))
    if isinstance(payload, AssessmentPayload):
        groups.append((payload.assessment_refs, ("quiz", "problem")))
    if isinstance(payload, ProjectPayload):
        groups.append((payload.rubric_refs, ("project", "interview")))
    if isinstance(payload, InterviewPayload):
        groups.extend(
            (
                (payload.question_refs, ("quiz", "problem", "interview")),
                (payload.rubric_refs, ("project", "interview")),
            )
        )
    for identifiers, _ in groups:
        if len(set(identifiers)) != len(identifiers):
            raise ContentError("duplicate_reference")
    return tuple(
        (identifier, kinds)
        for identifiers, kinds in groups
        for identifier in identifiers
    )
