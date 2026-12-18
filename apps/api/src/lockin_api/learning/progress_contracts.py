"""FR-05/06/09: exact unverified activity, never assessment or mastery."""

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    model_validator,
)

MAX_STATE_BYTES = 65536
MAX_REPORTED_INTERVALS = 128
MAX_STORED_INTERVALS = 1024
MAX_REVISION = 9223372036854775807
Milliseconds = Annotated[int, Field(strict=True, ge=0, le=604800000)]
Interval = tuple[Milliseconds, Milliseconds]
ContentKind = Literal[
    "lesson", "video", "visualizer", "quiz", "problem", "paper", "project", "interview"
]


class LearningError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def normalize_intervals(
    intervals: tuple[Interval, ...],
    duration_ms: int,
    *,
    maximum: int = MAX_REPORTED_INTERVALS,
) -> tuple[Interval, ...]:
    if (
        type(duration_ms) is not int
        or not 1 <= duration_ms <= 604800000
        or type(intervals) is not tuple
        or len(intervals) > maximum
    ):
        raise LearningError("interval_bounds")
    for pair in intervals:
        if (
            type(pair) is not tuple
            or len(pair) != 2
            or any(type(v) is not int for v in pair)
            or not 0 <= pair[0] < pair[1] <= duration_ms
        ):
            raise LearningError("interval_invalid")
    merged: list[Interval] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    if len(merged) > MAX_STORED_INTERVALS:
        raise LearningError("interval_fragmentation")
    return tuple(merged)


class StateBase(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")
    schema_version: Literal[1]

    @model_validator(mode="after")
    def version_valid(self):
        if type(self.schema_version) is not int:
            raise ValueError("version_invalid")
        return self


class ActivityState(StateBase):
    kind: Literal[
        "lesson", "visualizer", "quiz", "problem", "paper", "project", "interview"
    ]
    resume_marker: Annotated[int, Field(strict=True, ge=0, le=1000000)] = 0


class VideoState(StateBase):
    kind: Literal["video"]
    duration_ms: Annotated[int, Field(strict=True, ge=1, le=604800000)]
    playback_position_ms: Milliseconds = 0
    watched_intervals: Annotated[tuple[Interval, ...], Field(max_length=1024)] = ()

    @model_validator(mode="after")
    def positions_valid(self):
        if (
            self.playback_position_ms > self.duration_ms
            or normalize_intervals(
                self.watched_intervals, self.duration_ms, maximum=1024
            )
            != self.watched_intervals
        ):
            raise ValueError("video_state_invalid")
        return self

    @property
    def watched_ms(self) -> int:
        return sum(end - start for start, end in self.watched_intervals)


ProgressState = ActivityState | VideoState
STATE_ADAPTER = TypeAdapter(Annotated[ProgressState, Field(discriminator="kind")])


def encode_state(state: ProgressState) -> dict[str, object]:
    try:
        validated = type(state).model_validate(
            state.model_dump(mode="python", warnings=False)
        )
    except ValueError:
        raise LearningError("state_invalid") from None
    body = validated.model_dump(mode="json")
    if len(json.dumps(body, ensure_ascii=True).encode()) > MAX_STATE_BYTES:
        raise LearningError("state_limit")
    return body


def decode_state(body: dict[str, object]) -> ProgressState:
    try:
        encoded = json.dumps(body, ensure_ascii=True, allow_nan=False)
        if len(encoded.encode()) > MAX_STATE_BYTES:
            raise LearningError("state_limit")
        return STATE_ADAPTER.validate_json(encoded)
    except (ValidationError, ValueError, TypeError):
        raise LearningError("state_invalid") from None


def update_video(
    state: VideoState,
    *,
    duration_ms: int,
    position_ms: int,
    intervals: tuple[Interval, ...],
) -> VideoState:
    if (
        type(position_ms) is not int
        or not 0 <= position_ms <= state.duration_ms
        or type(duration_ms) is not int
        or duration_ms != state.duration_ms
    ):
        raise LearningError("video_duration_or_position_invalid")
    report = normalize_intervals(intervals, duration_ms)
    merged = normalize_intervals(
        state.watched_intervals + report,
        duration_ms,
        maximum=MAX_STORED_INTERVALS + MAX_REPORTED_INTERVALS,
    )
    return VideoState(
        schema_version=1,
        kind="video",
        duration_ms=duration_ms,
        playback_position_ms=position_ms,
        watched_intervals=merged,
    )


@dataclass(frozen=True, slots=True)
class ProgressRecord:
    version_id: UUID
    kind: str
    status: str
    revision: int
    state: ProgressState
    first_activity_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    activity_count: int
    currently_eligible: bool
    replayed: bool = False
