"""FR-14/15, NFR-01/03/06/08: approved immutable revision contracts."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from lockin_api.intelligence.contracts import MasterySummary, canonical, fingerprint

ALGORITHM = "revision-doubling-v1"
REPORT_ALGORITHM = "revision-weekly-facts-v1"
MAX_HISTORY = 1000
MAX_REVISION = 9223372036854775807
Filter = Literal[
    "scheduled",
    "overdue",
    "due_now",
    "due_today",
    "upcoming",
    "unscheduled",
    "further_assessment_required",
]
FILTERS = frozenset(Filter.__args__)  # type: ignore[attr-defined]


class RevisionError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def identifier(value: object) -> None:
    if type(value) is not UUID:
        raise RevisionError("identifier_invalid")


def integer(value: int, low: int = 0, high: int = MAX_REVISION) -> None:
    if type(value) is not int or not low <= value <= high:
        raise RevisionError("integer_invalid")


def instant(value: datetime) -> datetime:
    if type(value) is not datetime or value.tzinfo is None or value.utcoffset() is None:
        raise RevisionError("timestamp_invalid")
    try:
        return value.astimezone(UTC)
    except (OverflowError, ValueError):
        raise RevisionError("timestamp_overflow") from None


def stamp(value: datetime) -> str:
    return instant(value).isoformat(timespec="microseconds")


def zone(value: str) -> ZoneInfo:
    if type(value) is not str or not 1 <= len(value) <= 100:
        raise RevisionError("timezone_invalid")
    try:
        return ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise RevisionError("timezone_invalid") from None


@dataclass(frozen=True, slots=True)
class Configuration:
    algorithm: str = ALGORITHM
    schema_version: int = 1
    initial_days: int = 1
    minimum_days: int = 1
    maximum_days: int = 30
    success_multiplier: int = 2

    def __post_init__(self) -> None:
        values = (
            self.schema_version,
            self.initial_days,
            self.minimum_days,
            self.maximum_days,
            self.success_multiplier,
        )
        if (
            self.algorithm != ALGORITHM
            or any(type(v) is not int for v in values)
            or values != (1, 1, 1, 30, 2)
        ):
            raise RevisionError("configuration_unsupported")

    def encode(self) -> dict:
        return {
            "schema_version": 1,
            "algorithm": self.algorithm,
            "initial_days": 1,
            "minimum_days": 1,
            "maximum_days": 30,
            "success_multiplier": 2,
            "eligibility": "accepted-independent-fresh-main-v1",
            "time_policy": "utc-elapsed-reject-early-historical-v1",
            "lifecycle": "synthetic-uncalibrated",
        }


CONFIG = Configuration()
CONFIG_FINGERPRINT = fingerprint(CONFIG.encode())
REPORT_CONFIG = {
    "schema_version": 1,
    "algorithm": REPORT_ALGORITHM,
    "activity_axis": "effective_at",
    "state_axis": "effective_at-recorded-by-capture",
    "week": "local-monday-half-open",
    "midnight": "earliest-valid-or-reject-gap",
    "as_of": "exact-semantic-instant",
    "unavailable_activity": "outside-scope",
}


@dataclass(frozen=True, slots=True)
class Schedule:
    interval_days: int
    due_at: datetime
    last_event_id: UUID
    initialized_at: datetime
    last_review_at: datetime | None = None
    review_count: int = 0
    successful_reviews: int = 0
    unsuccessful_reviews: int = 0
    revision: int = 1

    def __post_init__(self) -> None:
        integer(self.interval_days, 1, 30)
        integer(self.revision, 1)
        for n in (
            self.review_count,
            self.successful_reviews,
            self.unsuccessful_reviews,
        ):
            integer(n)
        identifier(self.last_event_id)
        instant(self.due_at)
        instant(self.initialized_at)
        if self.last_review_at is not None:
            instant(self.last_review_at)
            if instant(self.last_review_at) < instant(self.initialized_at):
                raise RevisionError("state_invalid")
        if (
            instant(self.due_at) <= instant(self.initialized_at)
            or self.review_count >= self.revision
        ):
            raise RevisionError("state_invalid")
        if self.review_count != self.successful_reviews + self.unsuccessful_reviews or (
            self.last_review_at is None
        ) != (self.review_count == 0):
            raise RevisionError("state_invalid")

    def encode(self) -> dict:
        return {
            "schema_version": 1,
            "interval_days": self.interval_days,
            "due_at": stamp(self.due_at),
            "last_event_id": str(self.last_event_id),
            "initialized_at": stamp(self.initialized_at),
            "last_review_at": stamp(self.last_review_at)
            if self.last_review_at
            else None,
            "review_count": self.review_count,
            "successful_reviews": self.successful_reviews,
            "unsuccessful_reviews": self.unsuccessful_reviews,
            "revision": self.revision,
        }

    @classmethod
    def decode(cls, raw: dict) -> Schedule:
        if type(raw) is not dict:
            raise RevisionError("state_invalid")
        try:
            if type(raw.get("schema_version")) is not int or raw["schema_version"] != 1:
                raise RevisionError("state_invalid")
            parsed = cls(
                interval_days=raw["interval_days"],
                due_at=datetime.fromisoformat(raw["due_at"]),
                last_event_id=UUID(raw["last_event_id"]),
                initialized_at=datetime.fromisoformat(raw["initialized_at"]),
                last_review_at=datetime.fromisoformat(raw["last_review_at"])
                if raw["last_review_at"]
                else None,
                review_count=raw["review_count"],
                successful_reviews=raw["successful_reviews"],
                unsuccessful_reviews=raw["unsuccessful_reviews"],
                revision=raw["revision"],
            )
            if raw != parsed.encode() or len(canonical(raw).encode()) > 8192:
                raise RevisionError("state_invalid")
            return parsed
        except (KeyError, TypeError, ValueError):
            raise RevisionError("state_invalid") from None


def plus_days(value: datetime, days: int) -> datetime:
    try:
        return instant(value) + timedelta(days=days)
    except OverflowError:
        raise RevisionError("timestamp_overflow") from None


def initialize(
    event_id: UUID, observed_at: datetime, config: Configuration = CONFIG
) -> Schedule:
    if type(config) is not Configuration:
        raise RevisionError("configuration_unsupported")
    return Schedule(1, plus_days(observed_at, 1), event_id, instant(observed_at))


def calculate_next_review(
    previous: Schedule,
    correct: bool,
    observed_at: datetime,
    event_id: UUID,
    *,
    latest_effective_at: datetime,
    config: Configuration = CONFIG,
) -> Schedule:
    if type(previous) is not Schedule or type(correct) is not bool:
        raise RevisionError("outcome_invalid")
    if type(config) is not Configuration:
        raise RevisionError("configuration_unsupported")
    observed = instant(observed_at)
    if observed < instant(latest_effective_at):
        raise RevisionError("historical_transition")
    if observed < instant(previous.due_at):
        raise RevisionError("early_review")
    if previous.revision == MAX_REVISION or previous.review_count == MAX_REVISION:
        raise RevisionError("counter_overflow")
    interval = min(previous.interval_days * 2, 30) if correct else 1
    return replace(
        previous,
        interval_days=interval,
        due_at=plus_days(observed, interval),
        last_event_id=event_id,
        last_review_at=observed,
        review_count=previous.review_count + 1,
        successful_reviews=previous.successful_reviews + int(correct),
        unsuccessful_reviews=previous.unsuccessful_reviews + int(not correct),
        revision=previous.revision + 1,
    )


def local_midnight(day: date, timezone: str) -> datetime:
    z = zone(timezone)
    naive = datetime.combine(day, datetime.min.time())
    valid = []
    for fold in (0, 1):
        try:
            candidate = naive.replace(tzinfo=z, fold=fold).astimezone(UTC)
        except OverflowError:
            raise RevisionError("timestamp_overflow") from None
        if candidate.astimezone(z).replace(tzinfo=None) == naive:
            valid.append(candidate)
    if not valid:
        raise RevisionError("nonexistent_local_midnight")
    return min(valid)


def week_window(monday: date, timezone: str) -> tuple[datetime, datetime]:
    if type(monday) is not date or monday.weekday() != 0:
        raise RevisionError("week_invalid")
    try:
        return local_midnight(monday, timezone), local_midnight(
            monday + timedelta(days=7), timezone
        )
    except OverflowError:
        raise RevisionError("timestamp_overflow") from None


@dataclass(frozen=True, slots=True)
class Transition:
    id: UUID
    user_id: UUID
    skill_id: UUID
    command_id: UUID
    kind: str
    effective_at: datetime
    recorded_at: datetime
    evidence_event_id: UUID | None
    correct: bool | None
    previous: Schedule | None
    result: Schedule


@dataclass(frozen=True, slots=True)
class TransitionResult:
    original: Transition | None
    current: Schedule | None
    reason: str | None = None
    replayed: bool = False


@dataclass(frozen=True, slots=True)
class QueueCursor:
    user_id: UUID
    filter: str
    as_of: datetime
    timezone: str
    due_at: datetime | None
    skill_id: UUID


@dataclass(frozen=True, slots=True)
class QueueItem:
    skill_id: UUID
    schedule: Schedule | None
    local_due_date: date | None
    overdue_seconds: float | None
    reason: str
    mastery: MasterySummary | None = None
    retention_probability: None = None
    resource_version_ids: tuple[UUID, ...] = ()
    resource_reason: str = "not_projected"


@dataclass(frozen=True, slots=True)
class QueuePage:
    items: tuple[QueueItem, ...]
    next_cursor: QueueCursor | None
    complete: bool
    live: bool = True


@dataclass(frozen=True, slots=True)
class HistoryPage:
    items: tuple[Transition, ...]
    next_revision: int | None


@dataclass(frozen=True, slots=True)
class Report:
    id: UUID
    user_id: UUID
    week_start: date
    timezone: str
    window_start: datetime
    window_end: datetime
    as_of: datetime
    revision: int
    command_id: UUID
    breakdown_json: str
    source_fingerprint: str
    created_at: datetime
    score: None = None
    model_id: None = None
