"""FR-16 / FR-10 (corrective): pure planning contracts, validation and canonical forms.

Every default here is a synthetic, uncalibrated scheduling policy (Task 005.7A P6).
Nothing in this module reads the database or a clock.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from itertools import pairwise
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from lockin_api.intelligence.contracts import fingerprint

ALGORITHM = "planning-greedy-v1"
INPUTS_SCHEMA = "planning-inputs-v1"
SLOT_MINUTES = 15
SLOT = timedelta(minutes=SLOT_MINUTES)
DAY_MINUTES = 1440
MAX_WINDOWS = 64
MAX_COMMITMENTS = 500
MAX_COMMITMENT_SPAN = timedelta(days=14)
MAX_SKILLS = 512
MAX_TASKS = 896  # 28 days x 480 minutes / 15-minute minimum task duration
MAX_BACKLOG = 512
MAX_INPUT_BYTES = 1048576
MAX_TITLE = 200
TASK_KINDS = ("revision", "diagnostic", "lesson", "assessment")
KIND_RANK = {kind: rank for rank, kind in enumerate(TASK_KINDS)}
COMMITMENT_KINDS = ("class", "exam", "rest", "personal", "deadline")
ALWAYS_FIXED = ("class", "exam", "rest")
RELEVANCE = (Decimal(0), Decimal("0.5"), Decimal(1))
WEIGHTS = {
    "gap": Decimal("0.40"),
    "importance": Decimal("0.25"),
    "urgency": Decimal("0.20"),
    "relevance": Decimal("0.15"),
}
PRIORITY_QUANTUM = Decimal("0.000001")
BACKLOG_REASONS = (
    "prerequisite_unmet",
    "no_published_content",
    "capacity_exhausted",
    "horizon_exhausted",
)
# Content payload kinds that satisfy each content-bound task kind.
CONTENT_KIND = {"lesson": "lesson", "assessment": "quiz", "diagnostic": "quiz"}


class PlanningError(Exception):
    def __init__(self, code: str, detail: str | None = None) -> None:
        super().__init__(code if detail is None else f"{code}: {detail}")
        self.code = code
        self.detail = detail


def identifier(value: object) -> UUID:
    if type(value) is not UUID:
        raise PlanningError("identifier_invalid")
    return value


def _int(value: object, low: int, high: int, code: str) -> int:
    if type(value) is not int or not low <= value <= high:
        raise PlanningError(code)
    return value


def instant(value: object) -> datetime:
    if type(value) is not datetime or value.tzinfo is None or value.utcoffset() is None:
        raise PlanningError("timestamp_invalid")
    return value.astimezone(UTC)


def stamp(value: datetime) -> str:
    return instant(value).isoformat(timespec="microseconds")


def zone(name: object) -> ZoneInfo:
    if type(name) is not str or not 1 <= len(name) <= 100:
        raise PlanningError("timezone_invalid")
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise PlanningError("timezone_invalid") from None


def aligned(value: datetime) -> bool:
    value = instant(value)
    return value.second == 0 and value.microsecond == 0 and value.minute % 15 == 0


def decimal_text(value: Decimal) -> str:
    return format(value.normalize(), "f") if value else "0"


# --------------------------------------------------------------------- configuration


@dataclass(frozen=True, slots=True)
class SchedulerConfig:
    """P6 defaults; synthetic and uncalibrated. All durations respect the slot grid."""

    horizon_days: int = 14
    max_daily_study_minutes: int = 240
    max_continuous_minutes: int = 45
    min_break_minutes: int = 15
    lesson_minutes: int = 30
    assessment_minutes: int = 30
    diagnostic_minutes: int = 30
    revision_minutes: int = 15

    def __post_init__(self) -> None:
        _int(self.horizon_days, 7, 28, "config_invalid")
        for name, low, high in (
            ("max_daily_study_minutes", 15, 480),
            ("max_continuous_minutes", 15, 45),
            ("min_break_minutes", 15, 60),
        ):
            value = _int(getattr(self, name), low, high, "config_invalid")
            if value % SLOT_MINUTES:
                raise PlanningError("config_invalid")
        for kind in TASK_KINDS:
            value = _int(self.duration(kind), 15, 45, "config_invalid")
            if value % SLOT_MINUTES or value > self.max_continuous_minutes:
                raise PlanningError("config_invalid")

    def duration(self, kind: str) -> int:
        return int(getattr(self, f"{kind}_minutes"))

    def encode(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "algorithm": ALGORITHM,
            "slot_minutes": SLOT_MINUTES,
            "horizon_days": self.horizon_days,
            "max_daily_study_minutes": self.max_daily_study_minutes,
            "max_continuous_minutes": self.max_continuous_minutes,
            "min_break_minutes": self.min_break_minutes,
            "durations": {k: self.duration(k) for k in TASK_KINDS},
            "weights": {k: decimal_text(v) for k, v in WEIGHTS.items()},
            "lifecycle": "synthetic-uncalibrated",
        }

    def fingerprint(self) -> str:
        return fingerprint(self.encode())

    @classmethod
    def decode(cls, value: object) -> SchedulerConfig:
        if not isinstance(value, dict):
            raise PlanningError("config_invalid")
        durations = value.get("durations")
        if not isinstance(durations, dict) or set(durations) != set(TASK_KINDS):
            raise PlanningError("config_invalid")
        config = cls(
            horizon_days=value.get("horizon_days"),  # type: ignore[arg-type]
            max_daily_study_minutes=value.get("max_daily_study_minutes"),  # type: ignore[arg-type]
            max_continuous_minutes=value.get("max_continuous_minutes"),  # type: ignore[arg-type]
            min_break_minutes=value.get("min_break_minutes"),  # type: ignore[arg-type]
            lesson_minutes=durations["lesson"],
            assessment_minutes=durations["assessment"],
            diagnostic_minutes=durations["diagnostic"],
            revision_minutes=durations["revision"],
        )
        if config.encode() != value:
            raise PlanningError("config_invalid")
        return config


# ----------------------------------------------------------------------- availability


@dataclass(frozen=True, slots=True, order=True)
class Window:
    """Stored half-open local window ``[start_minute, end_minute)`` on ISO weekday-1."""

    weekday: int
    start_minute: int
    end_minute: int

    def __post_init__(self) -> None:
        _int(self.weekday, 0, 6, "availability_invalid")
        _int(self.start_minute, 0, DAY_MINUTES - SLOT_MINUTES, "availability_invalid")
        _int(self.end_minute, SLOT_MINUTES, DAY_MINUTES, "availability_invalid")
        if (
            self.start_minute % SLOT_MINUTES
            or self.end_minute % SLOT_MINUTES
            or self.start_minute >= self.end_minute
        ):
            raise PlanningError("availability_invalid")

    def encode(self) -> list[int]:
        return [self.weekday, self.start_minute, self.end_minute]


def normalize_availability(entries: object) -> tuple[Window, ...]:
    """Normalize local input windows; cross-midnight input splits into two windows.

    Each entry is ``(weekday, start_minute, end_minute)`` with half-open semantics.
    ``end_minute == 1440`` means local midnight at the end of ``weekday``. An end at
    or before the start (other than equal) crosses midnight: ``[start, 1440)`` on
    ``weekday`` and ``[0, end)`` on ``(weekday + 1) % 7`` (Sunday rolls to Monday).
    ``start == end`` is rejected. Touching windows are allowed; overlaps are not.
    """
    if not isinstance(entries, (list, tuple)):
        raise PlanningError("availability_invalid")
    windows: list[Window] = []
    for entry in entries:
        if not isinstance(entry, (list, tuple)) or len(entry) != 3:
            raise PlanningError("availability_invalid")
        weekday, start, end = entry
        _int(weekday, 0, 6, "availability_invalid")
        _int(start, 0, DAY_MINUTES - SLOT_MINUTES, "availability_invalid")
        _int(end, 0, DAY_MINUTES, "availability_invalid")
        if start % SLOT_MINUTES or end % SLOT_MINUTES or start == end:
            raise PlanningError("availability_invalid")
        if start < end:
            windows.append(Window(weekday, start, end))
            continue
        windows.append(Window(weekday, start, DAY_MINUTES))
        if end:
            windows.append(Window((weekday + 1) % 7, 0, end))
    windows.sort()
    if len(windows) > MAX_WINDOWS:
        raise PlanningError("availability_limit")
    for left, right in pairwise(windows):
        if left.weekday == right.weekday and right.start_minute < left.end_minute:
            raise PlanningError("availability_overlap")
    return tuple(windows)


# ------------------------------------------------------------------------ commitments


@dataclass(frozen=True, slots=True)
class Commitment:
    id: UUID
    kind: str
    is_fixed: bool
    starts_at: datetime
    ends_at: datetime

    @property
    def blocks(self) -> bool:
        return self.is_fixed and self.kind != "deadline"

    def encode(self) -> dict[str, object]:
        return {
            "id": str(self.id),
            "kind": self.kind,
            "is_fixed": self.is_fixed,
            "starts_at": stamp(self.starts_at),
            "ends_at": stamp(self.ends_at),
        }


def validate_commitment(
    kind: object, title: object, is_fixed: object, starts_at: object, ends_at: object
) -> tuple[str, str, bool, datetime, datetime]:
    if kind not in COMMITMENT_KINDS or type(is_fixed) is not bool:
        raise PlanningError("commitment_invalid")
    if type(title) is not str or not 1 <= len(title) <= MAX_TITLE or not title.strip():
        raise PlanningError("commitment_invalid")
    start, end = instant(starts_at), instant(ends_at)
    assert isinstance(kind, str)
    if kind in ALWAYS_FIXED and not is_fixed:
        raise PlanningError("commitment_invalid")
    if kind == "deadline":
        if is_fixed or start != end:
            raise PlanningError("commitment_invalid")
    elif not start < end or end - start > MAX_COMMITMENT_SPAN:
        raise PlanningError("commitment_invalid")
    return kind, title, is_fixed, start, end


def blocked_union(
    commitments: tuple[Commitment, ...],
) -> tuple[tuple[datetime, datetime], ...]:
    """Union of hard-block intervals; overlaps never subtract capacity twice."""
    merged: list[list[datetime]] = []
    for c in sorted(
        (c for c in commitments if c.blocks), key=lambda c: (c.starts_at, c.ends_at)
    ):
        start, end = instant(c.starts_at), instant(c.ends_at)
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return tuple((a, b) for a, b in merged)


# ------------------------------------------------------------------- planning inputs


@dataclass(frozen=True, slots=True)
class SkillInput:
    """One resolved-roadmap skill; every value comes from an explicit requirement."""

    skill_id: UUID
    weight: Decimal
    target: Decimal
    semester: int
    effort_minutes: int
    is_required: bool
    parents: tuple[UUID, ...]
    probability: Decimal | None  # None: unknown, never observed zero
    failed_evidence_ids: tuple[UUID, ...] = ()
    revision_due_at: datetime | None = None
    content: dict[str, tuple[UUID, ...]] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class CarryOver:
    task_id: UUID
    skill_id: UUID
    kind: str


@dataclass(frozen=True, slots=True)
class Overrides:
    """Bounded preferences; never able to bypass a hard constraint."""

    relevance: dict[UUID, Decimal] = field(default_factory=dict)
    excluded_optional: frozenset[UUID] = frozenset()
    preference_order: tuple[UUID, ...] = ()

    def encode(self) -> dict[str, object]:
        return {
            "relevance": {
                str(k): decimal_text(v) for k, v in sorted(self.relevance.items())
            },
            "excluded_optional": sorted(str(s) for s in self.excluded_optional),
            "preference_order": [str(s) for s in self.preference_order],
        }


def validate_overrides(overrides: Overrides, skills: tuple[SkillInput, ...]) -> None:
    known = {s.skill_id: s for s in skills}
    if not isinstance(overrides, Overrides):
        raise PlanningError("override_invalid")
    for skill, value in overrides.relevance.items():
        if skill not in known or value not in RELEVANCE:
            raise PlanningError("override_invalid")
    for skill in overrides.excluded_optional:
        if skill not in known or known[skill].is_required:
            raise PlanningError("override_invalid")
    order = overrides.preference_order
    if len(order) != len(set(order)) or any(s not in known for s in order):
        raise PlanningError("override_invalid")


@dataclass(frozen=True, slots=True)
class PlanInputs:
    horizon_start: datetime
    timezone: str
    windows: tuple[Window, ...]
    commitments: tuple[Commitment, ...]
    skills: tuple[SkillInput, ...]
    config: SchedulerConfig
    overrides: Overrides = field(default_factory=Overrides)
    carry_over: tuple[CarryOver, ...] = ()

    @property
    def horizon_end(self) -> datetime:
        return instant(self.horizon_start) + timedelta(days=self.config.horizon_days)


@dataclass(frozen=True, slots=True)
class PlannedTask:
    ordinal: int
    skill_id: UUID
    kind: str
    starts_at: datetime
    ends_at: datetime
    version_id: UUID | None
    priority: Decimal
    reason: str
    provenance: dict[str, object]

    @property
    def duration_minutes(self) -> int:
        return int((self.ends_at - self.starts_at).total_seconds() // 60)


@dataclass(frozen=True, slots=True)
class Backlog:
    skill_id: UUID
    reason: str
    remaining: tuple[str, ...]
    scheduled: tuple[str, ...]

    def encode(self) -> dict[str, object]:
        return {
            "reason": self.reason,
            "remaining": list(self.remaining),
            "scheduled": list(self.scheduled),
        }


@dataclass(frozen=True, slots=True)
class Schedule:
    tasks: tuple[PlannedTask, ...]
    backlog: tuple[Backlog, ...]
    carry_over: dict[str, str]  # prior task id -> regenerated | satisfied | backlog


def quantize(value: Decimal) -> Decimal:
    return value.quantize(PRIORITY_QUANTUM, rounding=ROUND_HALF_EVEN)
