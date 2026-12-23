"""planning-greedy-v1: deterministic first-fit scheduling and independent validation.

The scheduler is a greedy heuristic; it makes no claim of global optimality. The
validator (``validate_schedule``) never calls the placement code: it re-derives the
required work from the inputs and checks every constraint on a persisted candidate.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from lockin_api.planning.contracts import (
    BACKLOG_REASONS,
    KIND_RANK,
    MAX_BACKLOG,
    MAX_SKILLS,
    MAX_TASKS,
    SLOT,
    SLOT_MINUTES,
    WEIGHTS,
    Backlog,
    PlanInputs,
    PlannedTask,
    PlanningError,
    Schedule,
    SkillInput,
    aligned,
    blocked_union,
    instant,
    quantize,
    stamp,
    validate_overrides,
    zone,
)

LEARNING = ("lesson", "assessment")


@dataclass(frozen=True, slots=True)
class Slot:
    start: datetime
    local_date: date
    available: bool


def slot_grid(inputs: PlanInputs) -> tuple[Slot, ...]:
    """15-minute UTC slots; a slot is available only if wholly inside a local window.

    The local weekday/date is that of the slot's local start. The slot's local end
    must be on the same local date, or exactly the next local midnight (1440); a slot
    whose wall-clock image runs backwards (fall-back) or past midnight by more than
    the boundary is unavailable. Spring-forward gaps therefore yield no extra slots,
    and a repeated fall-back hour yields slots for both occurrences (still subject to
    the per-local-date cap). Any slot overlapping a hard block is unavailable.
    """
    start = instant(inputs.horizon_start)
    if not aligned(start):
        raise PlanningError("horizon_invalid")
    tz = zone(inputs.timezone)
    blocks = blocked_union(inputs.commitments)
    windows: dict[int, list[tuple[int, int]]] = {}
    for w in inputs.windows:
        windows.setdefault(w.weekday, []).append((w.start_minute, w.end_minute))
    count = inputs.config.horizon_days * 24 * 60 // SLOT_MINUTES
    slots: list[Slot] = []
    b = 0
    for i in range(count):
        s = start + i * SLOT
        e = s + SLOT
        local = s.astimezone(tz)
        offset = local.utcoffset()
        if offset is None or offset.total_seconds() % (SLOT_MINUTES * 60):
            raise PlanningError("timezone_unsupported")
        local_end = e.astimezone(tz)
        begin = local.hour * 60 + local.minute
        if local_end.date() == local.date():
            end: int | None = local_end.hour * 60 + local_end.minute
        elif (
            local_end.date() == local.date() + timedelta(days=1)
            and local_end.hour == 0
            and local_end.minute == 0
        ):
            end = 1440
        else:
            end = None
        free = (
            end is not None
            and begin < end
            and any(
                a <= begin and end <= z for a, z in windows.get(local.weekday(), ())
            )
        )
        while b < len(blocks) and blocks[b][1] <= s:
            b += 1
        if b < len(blocks) and blocks[b][0] < e:
            free = False
        slots.append(Slot(s, local.date(), free))
    return tuple(slots)


# ---------------------------------------------------------------- required work


@dataclass(frozen=True, slots=True)
class Work:
    skill_id: UUID
    kinds: tuple[str, ...]  # ordered; learning kinds only (revision separate)
    revision: bool


def required_work(inputs: PlanInputs) -> dict[UUID, Work]:
    """Work implied by authoritative inputs; unknown mastery yields a diagnostic only."""
    if len(inputs.skills) > MAX_SKILLS:
        raise PlanningError("plan_limit")
    validate_overrides(inputs.overrides, inputs.skills)
    horizon_end = inputs.horizon_end
    work: dict[UUID, Work] = {}
    for s in inputs.skills:
        if s.skill_id in inputs.overrides.excluded_optional:
            continue
        if s.probability is None:
            kinds: tuple[str, ...] = ("diagnostic",)
        elif s.probability >= s.target:
            kinds = ()
        else:
            kinds = LEARNING
        revision = (
            s.revision_due_at is not None and instant(s.revision_due_at) <= horizon_end
        )
        if kinds or revision:
            work[s.skill_id] = Work(s.skill_id, kinds, revision)
    return work


def mastered(skill: SkillInput) -> bool:
    return skill.probability is not None and skill.probability >= skill.target


def corrective_sources(inputs: PlanInputs) -> dict[UUID, list[dict[str, object]]]:
    """P -> triggers: dependent S's latest independent evidence failed, P unmet."""
    by_id = {s.skill_id: s for s in inputs.skills}
    found: dict[UUID, list[dict[str, object]]] = {}
    for s in sorted(inputs.skills, key=lambda x: x.skill_id.bytes):
        if (
            not s.failed_evidence_ids
            or s.skill_id in inputs.overrides.excluded_optional
        ):
            continue
        for parent in sorted(s.parents, key=lambda p: p.bytes):
            p = by_id[parent]
            if mastered(p) or parent in inputs.overrides.excluded_optional:
                continue
            found.setdefault(parent, []).append(
                {
                    "dependent_skill_id": str(s.skill_id),
                    "edge": [str(parent), str(s.skill_id)],
                    "evidence_ids": sorted(str(e) for e in s.failed_evidence_ids),
                }
            )
    return found


# ------------------------------------------------------------------------ priority


def components(inputs: PlanInputs, skill: SkillInput, kind: str) -> dict[str, Decimal]:
    """Source weights 0.40/0.25/0.20/0.15; each component in [0, 1].

    gap = (target - p) / target clamped; unknown p is treated as gap 1 for a
    diagnostic only (never recorded as observed zero). importance = weight /
    max weight; urgency = revision due proximity, else earlier semester first;
    relevance = bounded override (default 0.5). Denominators come from the
    resolved roadmap universe and are always positive.
    """
    universe = inputs.skills
    top_weight = max(s.weight for s in universe)
    top_semester = max(s.semester for s in universe)
    if top_weight <= 0 or top_semester <= 0:
        raise PlanningError("enrollment_invalid")
    if skill.probability is None:
        gap = Decimal(1)
    else:
        gap = min(
            max((skill.target - skill.probability) / skill.target, Decimal(0)),
            Decimal(1),
        )
    if kind == "revision":
        assert skill.revision_due_at is not None
        days = Decimal(
            (
                instant(skill.revision_due_at) - instant(inputs.horizon_start)
            ).total_seconds()
        ) / Decimal(86400)
        urgency = (
            Decimal(1)
            if days <= 0
            else max(
                Decimal(0), Decimal(1) - days / Decimal(inputs.config.horizon_days)
            )
        )
    else:
        urgency = Decimal(top_semester - skill.semester + 1) / Decimal(top_semester)
    return {
        "gap": quantize(gap),
        "importance": quantize(skill.weight / top_weight),
        "urgency": quantize(urgency),
        "relevance": inputs.overrides.relevance.get(skill.skill_id, Decimal("0.5")),
    }


def score(parts: dict[str, Decimal]) -> Decimal:
    return quantize(sum((WEIGHTS[k] * parts[k] for k in WEIGHTS), Decimal(0)))


# ----------------------------------------------------------------------- placement


class _Calendar:
    def __init__(self, inputs: PlanInputs, slots: tuple[Slot, ...]) -> None:
        self.slots = slots
        self.busy = [False] * len(slots)
        self.used: dict[date, int] = {}
        config = inputs.config
        self.cap = config.max_daily_study_minutes // SLOT_MINUTES
        self.session = config.max_continuous_minutes // SLOT_MINUTES
        self.gap = config.min_break_minutes // SLOT_MINUTES

    def _session_ok(self, t: int, n: int) -> bool:
        """Study slots separated by fewer than ``gap`` free slots form one session."""
        first, last = t, t + n - 1
        moved = True
        while moved:
            moved = False
            for d in range(1, self.gap + 1):
                if first - d >= 0 and self.busy[first - d]:
                    first, moved = first - d, True
                    break
        moved = True
        while moved:
            moved = False
            for d in range(1, self.gap + 1):
                if last + d < len(self.busy) and self.busy[last + d]:
                    last, moved = last + d, True
                    break
        return last - first + 1 <= self.session

    def fits(self, t: int, n: int) -> bool:
        if t < 0 or t + n > len(self.slots):
            return False
        per_day: dict[date, int] = {}
        for k in range(t, t + n):
            if not self.slots[k].available or self.busy[k]:
                return False
            d = self.slots[k].local_date
            per_day[d] = per_day.get(d, 0) + 1
        if any(self.used.get(d, 0) + c > self.cap for d, c in per_day.items()):
            return False
        return self._session_ok(t, n)

    def place(self, earliest: int, n: int) -> int | None:
        for t in range(max(earliest, 0), len(self.slots) - n + 1):
            if self.fits(t, n):
                for k in range(t, t + n):
                    self.busy[k] = True
                    d = self.slots[k].local_date
                    self.used[d] = self.used.get(d, 0) + 1
                return t
        return None

    def horizon_room(self, earliest: int, n: int) -> bool:
        """Is there any run of n available slots at/after earliest (ignoring load)?"""
        run = 0
        for k in range(max(earliest, 0), len(self.slots)):
            run = run + 1 if self.slots[k].available else 0
            if run >= n:
                return True
        return False


def _index(inputs: PlanInputs, moment: datetime) -> int:
    delta = instant(moment) - instant(inputs.horizon_start)
    seconds = delta.total_seconds()
    whole = int(seconds // (SLOT_MINUTES * 60))
    return whole + (1 if seconds % (SLOT_MINUTES * 60) else 0)


def build_schedule(inputs: PlanInputs) -> Schedule:
    """Deterministic greedy first-fit with prerequisite precedence (Kahn + priority)."""
    work = required_work(inputs)
    slots = slot_grid(inputs)
    calendar = _Calendar(inputs, slots)
    by_id = {s.skill_id: s for s in inputs.skills}
    corrective = corrective_sources(inputs)
    pin = {s: i for i, s in enumerate(inputs.overrides.preference_order)}
    carried = {(c.skill_id, c.kind): c.task_id for c in inputs.carry_over}
    used_versions: set[UUID] = set()
    placed: dict[tuple[UUID, str], tuple[int, int]] = {}
    backlog: dict[UUID, str] = {}
    satisfied_end: dict[UUID, int] = {
        s.skill_id: 0 for s in inputs.skills if mastered(s)
    }
    blocked: set[UUID] = set()
    tasks: list[tuple[int, int, UUID, str, UUID | None, Decimal, str, dict]] = []

    def key(skill: UUID, kind: str) -> tuple[object, ...]:
        return (
            -score(components(inputs, by_id[skill], kind)),
            pin.get(skill, len(pin)),
            skill.bytes,
            KIND_RANK[kind],
        )

    heap: list[tuple[tuple[object, ...], UUID, str]] = []
    pending_parents: dict[UUID, set[UUID]] = {}
    children: dict[UUID, list[UUID]] = {}
    for skill, w in work.items():
        if w.revision:
            heapq.heappush(heap, (key(skill, "revision"), skill, "revision"))
        if not w.kinds:
            continue
        if w.kinds == ("diagnostic",):
            heapq.heappush(heap, (key(skill, "diagnostic"), skill, "diagnostic"))
            continue
        unmet = {p for p in by_id[skill].parents if p not in satisfied_end}
        pending_parents[skill] = unmet
        for p in unmet:
            children.setdefault(p, []).append(skill)
        if not unmet:
            heapq.heappush(heap, (key(skill, "lesson"), skill, "lesson"))

    def fail_dependents(skill: UUID) -> None:
        stack = list(children.get(skill, ()))
        while stack:
            child = stack.pop()
            if child in blocked or child in backlog:
                continue
            blocked.add(child)
            mark(child, "prerequisite_unmet")
            stack.extend(children.get(child, ()))

    def mark(skill: UUID, reason: str) -> None:
        """Keep the highest-precedence reason (BACKLOG_REASONS order)."""
        current = backlog.get(skill)
        if current is None or BACKLOG_REASONS.index(reason) < BACKLOG_REASONS.index(
            current
        ):
            backlog[skill] = reason

    def content(skill: UUID, kind: str) -> UUID | None:
        for version in by_id[skill].content.get(kind, ()):
            if version not in used_versions:
                return version
        return None

    def put(skill: UUID, kind: str, earliest: int, reason: str) -> int | None:
        n = inputs.config.duration(kind) // SLOT_MINUTES
        version: UUID | None = None
        if kind != "revision":
            version = content(skill, kind)
            if version is None:
                mark(skill, "no_published_content")
                return None
        t = calendar.place(earliest, n)
        if t is None:
            mark(
                skill,
                "capacity_exhausted"
                if calendar.horizon_room(earliest, n)
                else "horizon_exhausted",
            )
            return None
        if version is not None:
            used_versions.add(version)
        parts = components(inputs, by_id[skill], kind)
        provenance: dict[str, object] = {
            "priority_components": {k: str(v) for k, v in parts.items()},
            "parents": sorted(str(p) for p in by_id[skill].parents),
        }
        if kind != "revision" and skill in corrective:
            provenance["corrective"] = corrective[skill]
            reason = "corrective_prerequisite"
        if kind == "revision":
            provenance["revision_due_at"] = stamp(by_id[skill].revision_due_at)  # type: ignore[arg-type]
        if (skill, kind) in carried:
            provenance["carried_from"] = str(carried[(skill, kind)])
        placed[(skill, kind)] = (t, t + n)
        tasks.append((t, t + n, skill, kind, version, score(parts), reason, provenance))
        return t + n

    while heap:
        _, skill, kind = heapq.heappop(heap)
        if kind == "revision":
            due = by_id[skill].revision_due_at
            assert due is not None
            put(skill, "revision", _index(inputs, due), "revision_due")
            continue
        if kind == "diagnostic":
            put(skill, "diagnostic", 0, "diagnostic_unknown")
            continue
        if skill in blocked:
            continue
        earliest = max((satisfied_end[p] for p in by_id[skill].parents), default=0)
        end = put(skill, "lesson", earliest, "learning_gap")
        if end is not None:
            end = put(skill, "assessment", end, "learning_gap")
        if end is None:
            fail_dependents(skill)
            continue
        satisfied_end[skill] = end
        for child in children.get(skill, ()):
            if child in blocked:
                continue
            pending_parents[child].discard(skill)
            if not pending_parents[child]:
                heapq.heappush(heap, (key(child, "lesson"), child, "lesson"))

    # Any learning group never released (a parent was unknown or blocked).
    for skill, w in work.items():
        if (
            w.kinds == LEARNING
            and (skill, "lesson") not in placed
            and skill not in backlog
        ):
            mark(skill, "prerequisite_unmet")
    ordered = sorted(tasks, key=lambda x: (x[0], KIND_RANK[x[3]], x[2].bytes))
    if len(ordered) > MAX_TASKS:
        raise PlanningError("plan_limit")
    planned = tuple(
        PlannedTask(
            i + 1,
            skill,
            kind,
            slots[t].start,
            slots[t].start + (e - t) * SLOT,
            version,
            priority,
            reason,
            provenance,
        )
        for i, (t, e, skill, kind, version, priority, reason, provenance) in enumerate(
            ordered
        )
    )
    entries = []
    for skill in sorted(backlog, key=lambda s: s.bytes):
        w = work[skill]
        expected = w.kinds + (("revision",) if w.revision else ())
        done = tuple(k for k in expected if (skill, k) in placed)
        remaining = tuple(k for k in expected if (skill, k) not in placed)
        if remaining:
            entries.append(Backlog(skill, backlog[skill], remaining, done))
    # A revision that could not be placed is also remaining work for its skill.
    listed = {b.skill_id for b in entries}
    for skill, w in sorted(work.items(), key=lambda x: x[0].bytes):
        if skill in listed or not w.revision or (skill, "revision") in placed:
            continue
        raise PlanningError("internal_backlog_inconsistent")
    entries.sort(key=lambda b: b.skill_id.bytes)
    if len(entries) > MAX_BACKLOG:
        raise PlanningError("plan_limit")
    dispositions: dict[str, str] = {}
    backlog_kinds = {(b.skill_id, k) for b in entries for k in b.remaining}
    for c in inputs.carry_over:
        if (c.skill_id, c.kind) in placed:
            dispositions[str(c.task_id)] = "regenerated"
        elif (c.skill_id, c.kind) in backlog_kinds:
            dispositions[str(c.task_id)] = "backlog"
        else:
            dispositions[str(c.task_id)] = "satisfied"
    return Schedule(planned, tuple(entries), dispositions)


# ---------------------------------------------------------------------- validation


def _reject(detail: str) -> PlanningError:
    return PlanningError("candidate_invalid", detail)


def validate_schedule(
    inputs: PlanInputs,
    tasks: tuple[PlannedTask, ...],
    backlog: tuple[Backlog, ...],
) -> None:
    """Independently validate a persisted candidate against authoritative inputs."""
    work = required_work(inputs)
    slots = slot_grid(inputs)
    by_id = {s.skill_id: s for s in inputs.skills}
    config = inputs.config
    start, end = instant(inputs.horizon_start), inputs.horizon_end
    if len(tasks) > MAX_TASKS or len(backlog) > MAX_BACKLOG:
        raise _reject("bounds")
    if [t.ordinal for t in tasks] != list(range(1, len(tasks) + 1)):
        raise _reject("ordinals")
    if list(tasks) != sorted(
        tasks, key=lambda t: (t.starts_at, KIND_RANK.get(t.kind, 99), t.skill_id.bytes)
    ):
        raise _reject("order")
    occupied: dict[int, UUID] = {}
    per_day: dict[date, int] = {}
    seen: dict[tuple[UUID, str], PlannedTask] = {}
    versions: set[UUID] = set()
    for t in tasks:
        if t.kind not in KIND_RANK or t.skill_id not in by_id:
            raise _reject("kind_or_skill")
        if (t.skill_id, t.kind) in seen:
            raise _reject("duplicate_work")
        seen[(t.skill_id, t.kind)] = t
        w = work.get(t.skill_id)
        expected = () if w is None else w.kinds + (("revision",) if w.revision else ())
        if t.kind not in expected:
            raise _reject("unrequired_work")
        if not (aligned(t.starts_at) and aligned(t.ends_at)):
            raise _reject("alignment")
        if t.duration_minutes != config.duration(t.kind):
            raise _reject("duration")
        if not (start <= instant(t.starts_at) and instant(t.ends_at) <= end):
            raise _reject("horizon")
        first = _index(inputs, t.starts_at)
        n = t.duration_minutes // SLOT_MINUTES
        for k in range(first, first + n):
            if not slots[k].available:
                raise _reject("availability_or_block")
            if k in occupied:
                raise _reject("overlap")
            occupied[k] = t.skill_id
            per_day[slots[k].local_date] = per_day.get(slots[k].local_date, 0) + 1
        if t.kind == "revision":
            due = by_id[t.skill_id].revision_due_at
            if (
                t.version_id is not None
                or due is None
                or instant(t.starts_at) < instant(due)
            ):
                raise _reject("revision_due")
        else:
            if t.version_id is None or t.version_id not in by_id[
                t.skill_id
            ].content.get(t.kind, ()):
                raise _reject("content")
            if t.version_id in versions:
                raise _reject("content_reuse")
            versions.add(t.version_id)
    cap = config.max_daily_study_minutes // SLOT_MINUTES
    if any(count > cap for count in per_day.values()):
        raise _reject("daily_cap")
    session = config.max_continuous_minutes // SLOT_MINUTES
    gap = config.min_break_minutes // SLOT_MINUTES
    busy = sorted(occupied)
    run_start = prev = None
    for k in busy:
        if prev is None or k - prev - 1 >= gap:
            run_start = k
        assert run_start is not None
        if k - run_start + 1 > session:
            raise _reject("break")
        prev = k
    # Lesson before assessment; prerequisite order for learning work.
    for (skill, kind), t in seen.items():
        if kind == "assessment":
            lesson = seen.get((skill, "lesson"))
            if lesson is None or lesson.ends_at > t.starts_at:
                raise _reject("lesson_before_assessment")
        if kind == "lesson":
            if (skill, "assessment") not in seen:
                pass  # partial work is legal; it must be in the backlog (below)
            for parent in by_id[skill].parents:
                p = by_id[parent]
                if mastered(p):
                    continue
                done = seen.get((parent, "assessment"))
                if done is None or (parent, "lesson") not in seen:
                    raise _reject("prerequisite_order")
                if done.ends_at > t.starts_at:
                    raise _reject("prerequisite_order")
    # Completeness: every required item is either scheduled or in the backlog.
    listed: dict[UUID, Backlog] = {}
    for b in backlog:
        if b.skill_id in listed or b.reason not in BACKLOG_REASONS:
            raise _reject("backlog_entry")
        listed[b.skill_id] = b
    for skill, w in work.items():
        expected = w.kinds + (("revision",) if w.revision else ())
        scheduled = tuple(k for k in expected if (skill, k) in seen)
        remaining = tuple(k for k in expected if (skill, k) not in seen)
        entry = listed.pop(skill, None)
        if remaining:
            if (
                entry is None
                or entry.remaining != remaining
                or entry.scheduled != scheduled
            ):
                raise _reject("completeness")
        elif entry is not None:
            raise _reject("completeness")
    if listed:
        raise _reject("backlog_unrequired")
    # Corrective provenance must be derivable from the inputs.
    corrective = corrective_sources(inputs)
    for t in tasks:
        claimed = t.provenance.get("corrective")
        derived = None if t.kind == "revision" else corrective.get(t.skill_id)
        if claimed != derived or (t.reason == "corrective_prerequisite") != (
            derived is not None
        ):
            raise _reject("corrective_provenance")
