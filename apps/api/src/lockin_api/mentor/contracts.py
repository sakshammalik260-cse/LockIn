"""FR-11, NFR-01/03/04/05/08. Internal schema 1. No provider credentials or tools."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from lockin_api.catalog.content_payloads import validate_url

MAX_REVISION = 2**63 - 1
MAX_ATTEMPTS = 3
DEADLINE = timedelta(seconds=60)
INPUT_TOKENS = 8192
OUTPUT_TOKENS = 1024
MAX_PASSAGES = 6
MAX_ENVELOPE = 64 * 1024


class MentorError(ValueError):
    """Only stable codes may leave a failed workflow."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def canonical(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode("utf8")


def fingerprint(value: object) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def identifier(value: UUID) -> UUID:
    if type(value) is not UUID or not value.int:
        raise ValueError("identifier_invalid")
    return value


def utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timezone_required")
    return value.astimezone(UTC)


def clean(value: str) -> str:
    if not value.strip() or "\x00" in value:
        raise ValueError("text_invalid")
    value.encode("utf8")
    return value


def unique(values: tuple) -> None:
    if len(set(values)) != len(values):
        raise ValueError("duplicate_id")


Id = Annotated[UUID, AfterValidator(identifier)]
Revision = Annotated[int, Field(ge=1, le=MAX_REVISION)]
Time = Annotated[datetime, AfterValidator(utc)]
Name = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,99}$")]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Body = Annotated[str, Field(min_length=1, max_length=8000), AfterValidator(clean)]
Text = Annotated[str, Field(min_length=1, max_length=4000), AfterValidator(clean)]
Handle = Annotated[str, Field(pattern=r"^s[1-6]-[0-9a-f]{32}$")]
HintStep = Annotated[int, Field(ge=1, le=3)]
Mode = Literal["teacher", "doubt", "code_review"]
Speaker = Literal["user", "assistant"]
State = Literal["accepted", "generating", "succeeded", "failed", "cancelled"]
FailureCode = Literal[
    "context_stale",
    "consent_changed",
    "source_unavailable",
    "provider_unavailable",
    "provider_rejected",
    "unsupported",
    "invalid_output",
    "invalid_citation",
    "resource_limit",
    "deadline_exceeded",
    "dispatch_unknown",
]


class Contract(BaseModel):
    model_config = ConfigDict(
        strict=True,
        frozen=True,
        extra="forbid",
        revalidate_instances="always",
        allow_inf_nan=False,
        hide_input_in_errors=True,
    )
    schema_version: Literal[1] = 1

    @field_validator("schema_version", mode="before")
    @classmethod
    def valid_schema_version(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("schema_version_invalid")
        return value

    def encoded(self) -> bytes:
        return canonical(self.model_dump(mode="json"))


class TeachingIntent(StrEnum):
    EXPLAIN = "explain"
    SOCRATIC = "socratic"
    HINT = "hint"
    PRACTICE = "practice"
    CODE_EXPLANATION = "code_explanation"
    MISCONCEPTION = "misconception"
    ROADMAP = "roadmap"
    REVISION = "revision"


class TeachingLevel(StrEnum):
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


class TutorContextSelection(Contract):
    use_learning_context: bool = False
    enrollment_id: Id | None = None
    skill_ids: tuple[Id, ...] = Field(default=(), max_length=8)
    lesson_version_id: Id | None = None
    objective_codes: tuple[Name, ...] = Field(default=(), max_length=8)
    include_progress: bool = False
    include_revision: bool = False
    plan_id: Id | None = None
    task_ids: tuple[Id, ...] = Field(default=(), max_length=5)
    history_ids: tuple[Id, ...] = Field(default=(), max_length=12)

    @model_validator(mode="after")
    def selection(self) -> Self:
        for ids in (
            self.skill_ids,
            self.objective_codes,
            self.task_ids,
            self.history_ids,
        ):
            unique(ids)
        if len(self.history_ids) % 2:
            raise ValueError("history_pair_required")
        if self.use_learning_context != (self.enrollment_id is not None):
            raise ValueError("enrollment_selection_invalid")
        if not self.use_learning_context and (
            self.skill_ids
            or self.include_progress
            or self.include_revision
            or self.plan_id
        ):
            raise ValueError("learning_context_required")
        if self.include_revision and not self.skill_ids:
            raise ValueError("skill_selection_required")
        if bool(self.plan_id) != bool(self.task_ids) or (
            self.task_ids and not self.skill_ids
        ):
            raise ValueError("task_selection_invalid")
        if (
            self.include_progress or self.objective_codes
        ) and not self.lesson_version_id:
            raise ValueError("lesson_selection_required")
        return self


class Turn(Contract):
    client_message_id: Id
    key: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9._-]{0,127}$")]
    expected_revision: Revision
    body: Body
    intent: TeachingIntent = TeachingIntent.EXPLAIN
    level: TeachingLevel = TeachingLevel.BEGINNER
    selection: TutorContextSelection = TutorContextSelection()
    hint_topic_id: Id | None = None
    retry_of_id: Id | None = None
    source_required: bool = False
    assessment_id: Id | None = None

    @model_validator(mode="after")
    def valid_turn(self) -> Self:
        if self.assessment_id:
            raise ValueError("assessment_tutoring_unavailable")
        if (self.intent == TeachingIntent.HINT) != bool(self.hint_topic_id):
            raise ValueError("hint_topic_invalid")
        if self.intent == TeachingIntent.CODE_EXPLANATION and len(self.body) > 4000:
            raise ValueError("code_limit")
        if len(self.body.encode()) > 32768:
            raise ValueError("message_limit")
        return self


class Citation(Contract):
    version_id: Id
    review_revision: Revision
    review_fingerprint: Digest
    section: Name
    excerpt_digest: Digest
    license: Name
    source_url: str | None = None

    @field_validator("source_url")
    @classmethod
    def valid_link(cls, value: str | None) -> str | None:
        return validate_url(value)


class RetrievedPassage(Contract):
    handle: Handle
    citation: Citation
    excerpt: Body

    @model_validator(mode="after")
    def exact_excerpt(self) -> Self:
        raw = self.excerpt.encode()
        if (
            len(raw) > 2048
            or hashlib.sha256(raw).hexdigest() != self.citation.excerpt_digest
        ):
            raise ValueError("excerpt_invalid")
        return self


class TeachingBlock(Contract):
    kind: Literal[
        "explanation", "question", "hint", "practice", "recommendation", "uncertainty"
    ]
    text: Text
    basis: Literal["source", "inference", "general"] = "general"
    source_index: Annotated[int, Field(ge=1, le=MAX_PASSAGES)] | None = None

    @model_validator(mode="after")
    def basis_matches(self) -> Self:
        if (self.basis == "source") != (self.source_index is not None):
            raise ValueError("block_source_invalid")
        return self


class TutorUsage(Contract):
    input_tokens: Annotated[int, Field(ge=0, le=INPUT_TOKENS)] | None = None
    output_tokens: Annotated[int, Field(ge=0, le=OUTPUT_TOKENS)] | None = None
    estimated_cost_inr: None = None
    actual_cost_inr: None = None


class TutorFailure(Contract):
    code: FailureCode
    retryable: bool = False
    usage: TutorUsage = TutorUsage()

    @model_validator(mode="after")
    def valid_retry(self) -> Self:
        if self.retryable and self.code not in (
            "provider_unavailable",
            "deadline_exceeded",
        ):
            raise ValueError("retry_invalid")
        return self


@dataclass(frozen=True, slots=True)
class Cancellation:
    """Read-only signal. A provider can ignore it, so finalization is fenced."""

    is_cancelled: Callable[[], bool]
    schema_version: Literal[1] = 1

    def __post_init__(self):
        if (
            not callable(self.is_cancelled)
            or type(self.schema_version) is not int
            or self.schema_version != 1
        ):
            raise ValueError("cancellation_invalid")


class TeachingContext(Contract):
    """Reduced provider view. Owner identifiers, grants and priors stay private."""

    role: Name | None = None
    skills: tuple[Text, ...] = Field(default=(), max_length=8)
    objectives: tuple[Text, ...] = Field(default=(), max_length=8)
    progress: Literal["in_progress", "completed", "missing"] | None = None
    due: tuple[Text, ...] = Field(default=(), max_length=5)
    tasks: tuple[Text, ...] = Field(default=(), max_length=5)
    history: tuple[tuple[Speaker, Body], ...] = Field(default=(), max_length=12)

    @model_validator(mode="after")
    def bounded(self) -> Self:
        if len(self.history) % 2 or any(
            speaker != ("user" if i % 2 == 0 else "assistant")
            for i, (speaker, _) in enumerate(self.history)
        ):
            raise ValueError("history_pair_required")
        if sum(len(body.encode()) for _, body in self.history) > 16384:
            raise ValueError("history_limit")
        if len(canonical(self.model_dump(mode="json", exclude={"history"}))) > 8192:
            raise ValueError("context_limit")
        return self


class TutorRequest(Contract):
    request_id: Id
    operation_id: Id
    attempt: Annotated[int, Field(ge=1, le=MAX_ATTEMPTS)]
    provider: Name
    model_version: Name
    template_version: Name
    mode: Mode
    intent: TeachingIntent
    level: TeachingLevel
    question: Body
    context: TeachingContext
    passages: tuple[tuple[Handle, Body], ...] = Field(max_length=MAX_PASSAGES)
    hint_step: HintStep | None = None
    deadline_at: Time
    input_limit: Literal[8192] = 8192
    output_limit: Literal[1024] = 1024

    @model_validator(mode="after")
    def limits(self) -> Self:
        if self.request_id == self.operation_id:
            raise ValueError("operation_id_invalid")
        if any(
            handle != f"s{index}-{self.request_id.hex}"
            for index, (handle, _) in enumerate(self.passages, 1)
        ):
            raise ValueError("handle_scope_invalid")
        if (
            self.mode == "code_review"
            and self.intent != TeachingIntent.CODE_EXPLANATION
        ):
            raise ValueError("mode_invalid")
        if (self.intent == TeachingIntent.HINT) != bool(self.hint_step):
            raise ValueError("hint_step_invalid")
        if self.intent == TeachingIntent.CODE_EXPLANATION and len(self.question) > 4000:
            raise ValueError("code_limit")
        if any(len(text.encode()) > 2048 for _, text in self.passages):
            raise ValueError("passage_limit")
        unique(tuple(handle for handle, _ in self.passages))
        if len(self.encoded()) > MAX_ENVELOPE:
            raise ValueError("envelope_limit")
        return self


class TutorResponse(Contract):
    request_id: Id
    operation_id: Id
    provider: Name
    model_version: Name
    blocks: tuple[TeachingBlock, ...] = Field(min_length=1, max_length=8)
    handles: tuple[Handle, ...] = Field(default=(), max_length=MAX_PASSAGES)
    usage: TutorUsage
    finish: Literal["complete"] = "complete"

    def render(self) -> str:
        return "\n".join(
            f"{block.basis}: {block.text}"
            + (f" [{block.source_index}]" if block.source_index else "")
            for block in self.blocks
        )

    @model_validator(mode="after")
    def bounded(self) -> Self:
        if self.request_id == self.operation_id:
            raise ValueError("operation_id_invalid")
        unique(self.handles)
        if sum(b.kind == "practice" for b in self.blocks) > 5:
            raise ValueError("practice_limit")
        if {b.source_index for b in self.blocks if b.source_index} != set(
            range(1, len(self.handles) + 1)
        ):
            raise ValueError("citation_invalid")
        text = self.render()
        if len(text) > 4000 or len(text.encode()) > 16384:
            raise ValueError("response_limit")
        return self


class Conversation(Contract):
    id: Id
    user_id: Id
    creation_id: Id
    mode: Mode
    created_at: Time
    revision: Revision = 1
    state: Literal["open", "closed"] = "open"
    closed_at: Time | None = None

    @model_validator(mode="after")
    def lifecycle(self) -> Self:
        if (self.state == "closed") != bool(self.closed_at) or (
            self.closed_at and self.closed_at < self.created_at
        ):
            raise ValueError("conversation_state_invalid")
        return self


class Message(Contract):
    id: Id
    conversation_id: Id
    user_id: Id
    request_id: Id
    turn_no: Annotated[int, Field(ge=2, le=MAX_REVISION)]
    position: Literal[0, 1]
    speaker: Speaker
    body: Body
    client_message_id: Id | None = None
    citations: tuple[Citation, ...] = Field(default=(), max_length=MAX_PASSAGES)
    created_at: Time

    @model_validator(mode="after")
    def valid_message(self) -> Self:
        if type(self.position) is not int:
            raise ValueError("position_invalid")
        if self.id == self.request_id:
            raise ValueError("message_id_invalid")
        if self.speaker == "user":
            if self.position != 0 or not self.client_message_id or self.citations:
                raise ValueError("user_message_invalid")
        elif (
            self.position != 1
            or self.client_message_id
            or len(self.body) > 4000
            or len(self.body.encode()) > 16384
        ):
            raise ValueError("assistant_message_invalid")
        unique(tuple((c.version_id, c.section) for c in self.citations))
        if len(canonical([c.model_dump(mode="json") for c in self.citations])) > 8192:
            raise ValueError("citations_limit")
        return self


class GenerationAttempt(Contract):
    number: Annotated[int, Field(ge=1, le=MAX_ATTEMPTS)]
    operation_id: Id
    claim_revision: Revision
    started_at: Time
    ended_at: Time | None = None
    outcome: Literal[
        "started",
        "succeeded",
        "transient",
        "permanent",
        "invalid",
        "cancelled",
        "timeout",
        "unknown",
    ] = "started"
    usage: TutorUsage = TutorUsage()

    @model_validator(mode="after")
    def lifecycle(self) -> Self:
        if self.claim_revision != self.number * 2:
            raise ValueError("claim_revision_invalid")
        if (self.outcome == "started") != (self.ended_at is None):
            raise ValueError("attempt_state_invalid")
        if self.ended_at and self.ended_at < self.started_at:
            raise ValueError("attempt_time_invalid")
        if self.ended_at is None and self.usage != TutorUsage():
            raise ValueError("premature_usage")
        return self


class MentorRequest(Contract):
    id: Id
    user_id: Id
    conversation_id: Id
    turn_no: Annotated[int, Field(ge=2, le=MAX_REVISION)]
    client_message_id: Id
    intent: TeachingIntent
    level: TeachingLevel
    hint_topic_id: Id | None = None
    hint_step: HintStep | None = None
    retry_of_id: Id | None = None
    auth_epoch: Annotated[int, Field(ge=0, le=MAX_REVISION)]
    request_fingerprint: Digest
    context_fingerprint: Digest
    provider: Name
    model_version: Name
    template_version: Name
    retrieval_version: Literal["lesson-match-v1"] = "lesson-match-v1"
    created_at: Time
    deadline_at: Time
    revision: Revision = 1
    state: State = "accepted"
    attempts: tuple[GenerationAttempt, ...] = Field(default=(), max_length=MAX_ATTEMPTS)
    finished_at: Time | None = None
    failure: TutorFailure | None = None
    assistant_id: Id | None = None

    @model_validator(mode="after")
    def lifecycle(self) -> Self:
        if self.deadline_at - self.created_at != DEADLINE or (
            self.finished_at and self.finished_at < self.created_at
        ):
            raise ValueError("request_time_invalid")
        if (self.intent == TeachingIntent.HINT) != bool(self.hint_topic_id) or bool(
            self.hint_step
        ) != bool(self.hint_topic_id):
            raise ValueError("hint_invalid")
        if (self.state == "failed") != bool(self.failure) or (
            self.state == "succeeded"
        ) != bool(self.assistant_id):
            raise ValueError("request_result_invalid")
        if (self.state in ("failed", "cancelled", "succeeded")) != bool(
            self.finished_at
        ):
            raise ValueError("request_state_invalid")
        if self.state == "succeeded" and (
            not self.finished_at or self.finished_at >= self.deadline_at
        ):
            raise ValueError("deadline_exceeded")
        if self.retry_of_id == self.id or self.assistant_id == self.id:
            raise ValueError("retry_invalid")
        unique(tuple(a.operation_id for a in self.attempts))
        previous = self.created_at
        for number, attempt in enumerate(self.attempts, 1):
            if (
                attempt.number != number
                or attempt.claim_revision != number * 2
                or not previous <= attempt.started_at < self.deadline_at
            ):
                raise ValueError("attempt_order_invalid")
            if number < len(self.attempts) and attempt.outcome != "transient":
                raise ValueError("attempt_retry_invalid")
            previous = attempt.ended_at or attempt.started_at
        last = self.attempts[-1].outcome if self.attempts else None
        if self.state == "cancelled" and last not in (None, "cancelled", "transient"):
            raise ValueError("attempt_state_invalid")
        if self.state == "failed" and last == "cancelled":
            raise ValueError("attempt_state_invalid")
        if (
            self.finished_at
            and last not in (None, "transient")
            and self.finished_at != previous
        ):
            raise ValueError("attempt_time_invalid")
        if (
            self.failure
            and last == "unknown"
            and self.failure.code != "dispatch_unknown"
        ):
            raise ValueError("attempt_state_invalid")
        if self.failure and self.failure.retryable and last not in (None, "transient"):
            raise ValueError("retry_invalid")
        if (self.state == "generating") != (last == "started") or (
            self.state == "succeeded"
        ) != (last == "succeeded"):
            raise ValueError("attempt_state_invalid")
        if self.state == "accepted" and (
            last not in (None, "transient") or len(self.attempts) >= MAX_ATTEMPTS
        ):
            raise ValueError("attempt_limit")
        if self.finished_at and self.finished_at < previous:
            raise ValueError("request_time_invalid")
        expected = 1 + 2 * len(self.attempts)
        if self.state == "generating":
            expected -= 1
        elif self.finished_at and (
            last is None
            or (
                last == "transient"
                and (
                    self.state == "cancelled"
                    or (self.failure and self.failure.code != "provider_unavailable")
                )
            )
        ):
            expected += 1
        if self.revision != expected:
            raise ValueError("request_revision_invalid")
        return self
