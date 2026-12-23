"""FR-16 / FR-10 corrective: pure planning contracts, scheduler and validator."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from uuid import UUID

import pytest

from lockin_api.planning.contracts import (
    MAX_TASKS,
    Commitment,
    Overrides,
    PlanInputs,
    PlanningError,
    SchedulerConfig,
    SkillInput,
    Window,
    blocked_union,
    normalize_availability,
    validate_commitment,
    zone,
)
from lockin_api.planning.scheduler import (
    build_schedule,
    components,
    required_work,
    score,
    slot_grid,
    validate_schedule,
)

MONDAY = datetime(2027, 1, 4, tzinfo=UTC)  # a Monday, UTC midnight


def U(n: int) -> UUID:
    return UUID(int=n)


def skill(n, *, p="0.3", parents=(), semester=1, weight="1", failed=(), due=None, **kw):
    content = kw.pop(
        "content",
        {
            "lesson": (U(1000 + n),),
            "assessment": (U(2000 + n),),
            "diagnostic": (U(3000 + n),),
        },
    )
    return SkillInput(
        U(n),
        Decimal(weight),
        Decimal("0.8"),
        semester,
        60,
        kw.pop("required", True),
        tuple(U(x) for x in parents),
        None if p is None else Decimal(p),
        tuple(U(x) for x in failed),
        due,
        content,
    )


def plan(skills, *, windows=None, commitments=(), tz="UTC", start=MONDAY, **kw):
    config = kw.pop("config", SchedulerConfig())
    windows = (
        tuple(Window(d, 9 * 60, 17 * 60) for d in range(7))
        if windows is None
        else windows
    )
    return PlanInputs(
        start, tz, windows, tuple(commitments), tuple(skills), config, **kw
    )


# ----------------------------------------------------------------- availability


def test_cross_midnight_split_rollover_and_end_of_day() -> None:
    assert normalize_availability([(6, 1380, 120)]) == (
        Window(0, 0, 120),
        Window(6, 1380, 1440),
    )
    assert normalize_availability([(2, 1320, 0)]) == (Window(2, 1320, 1440),)
    assert normalize_availability([(1, 0, 1440)]) == (Window(1, 0, 1440),)
    assert normalize_availability([]) == ()
    # Touching windows are allowed (half-open).
    assert len(normalize_availability([(0, 60, 120), (0, 120, 180)])) == 2


@pytest.mark.parametrize(
    "entries",
    [
        [(0, 60, 60)],
        [(0, 61, 120)],
        [(7, 0, 60)],
        [(0, 1440, 60)],
        [(0, 0, 1455)],
        [("0", 0, 60)],
        [(0, 0)],
        "bad",
    ],
)
def test_availability_rejects_invalid_entries(entries) -> None:
    with pytest.raises(PlanningError, match="availability_invalid"):
        normalize_availability(entries)


def test_availability_overlap_after_normalization_and_limit() -> None:
    with pytest.raises(PlanningError, match="availability_overlap"):
        normalize_availability([(6, 1380, 120), (0, 60, 180)])
    with pytest.raises(PlanningError, match="availability_overlap"):
        normalize_availability([(3, 60, 180), (3, 120, 240)])
    exact = [(d, m * 15, m * 15 + 15) for d in range(7) for m in range(10)][:64]
    assert len(normalize_availability(exact)) == 64
    with pytest.raises(PlanningError, match="availability_limit"):
        normalize_availability([*exact, (6, 1425, 1440)])


# ------------------------------------------------------------------ commitments


def test_commitment_rules_and_union_counts_once() -> None:
    t = MONDAY + timedelta(hours=10)
    assert validate_commitment("deadline", "Due", False, t, t)[2] is False
    for bad in (
        ("class", "C", False, t, t + timedelta(hours=1)),
        ("deadline", "D", True, t, t),
        ("deadline", "D", False, t, t + timedelta(minutes=1)),
        ("exam", "E", True, t, t),
        ("rest", "R", True, t, t + timedelta(days=14, seconds=1)),
        ("personal", " ", False, t, t + timedelta(hours=1)),
        ("other", "X", True, t, t + timedelta(hours=1)),
    ):
        with pytest.raises(PlanningError, match="commitment_invalid"):
            validate_commitment(*bad)
    assert validate_commitment("rest", "R", True, t, t + timedelta(days=14))[
        4
    ] - t == timedelta(days=14)
    blocks = (
        Commitment(U(1), "exam", True, t, t + timedelta(hours=2)),
        Commitment(U(2), "class", True, t + timedelta(hours=1), t + timedelta(hours=3)),
        Commitment(U(3), "personal", False, t, t + timedelta(hours=8)),
        Commitment(U(4), "deadline", False, t, t),
    )
    assert blocked_union(blocks) == ((t, t + timedelta(hours=3)),)


# ---------------------------------------------------------------- configuration


def test_scheduler_config_bounds_and_roundtrip() -> None:
    config = SchedulerConfig()
    assert SchedulerConfig.decode(config.encode()) == config
    assert config.encode()["lifecycle"] == "synthetic-uncalibrated"
    for bad in (
        {"horizon_days": 6},
        {"horizon_days": 29},
        {"max_daily_study_minutes": 495},
        {"max_daily_study_minutes": 20},
        {"max_continuous_minutes": 60},
        {"min_break_minutes": 10},
        {"lesson_minutes": 60},
        {"revision_minutes": 20},
        {"max_continuous_minutes": 15},  # 30-minute lesson cannot fit
    ):
        with pytest.raises(PlanningError, match="config_invalid"):
            SchedulerConfig(**bad)
    SchedulerConfig(horizon_days=7)
    SchedulerConfig(horizon_days=28, max_daily_study_minutes=480)
    tampered = config.encode() | {"lifecycle": "calibrated"}
    with pytest.raises(PlanningError, match="config_invalid"):
        SchedulerConfig.decode(tampered)


# ------------------------------------------------------------------- slot grid


def test_slots_respect_local_windows_midnight_and_blocks() -> None:
    inputs = plan(
        [skill(1)],
        windows=normalize_availability([(0, 1410, 30)]),  # Mon 23:30 -> Tue 00:30
        tz="Asia/Kolkata",
        config=SchedulerConfig(horizon_days=7),
    )
    grid = slot_grid(inputs)
    tz = zone("Asia/Kolkata")
    free = [s.start.astimezone(tz) for s in grid if s.available]
    assert [f.strftime("%a %H:%M") for f in free] == [
        "Mon 23:30",
        "Mon 23:45",
        "Tue 00:00",
        "Tue 00:15",
    ]
    block = Commitment(
        U(9), "rest", True, free[1].astimezone(UTC), free[2].astimezone(UTC)
    )
    blocked = slot_grid(replace(inputs, commitments=(block,)))
    assert sum(s.available for s in blocked) == 3


def test_dst_spring_gap_and_fall_repeat() -> None:
    windows = tuple(Window(d, 0, 1440) for d in range(7))
    config = SchedulerConfig(horizon_days=7)
    ny = zone("America/New_York")
    spring = plan(
        [skill(1)],
        windows=windows,
        tz="America/New_York",
        config=config,
        start=datetime(2027, 3, 13, 5, tzinfo=UTC),
    )
    per_day: dict = {}
    for s in slot_grid(spring):
        if s.available:
            per_day[s.local_date] = per_day.get(s.local_date, 0) + 1
    gap_day = datetime(2027, 3, 14).date()
    assert per_day[gap_day] == 92  # 23-hour day
    fall = plan(
        [skill(1)],
        windows=windows,
        tz="America/New_York",
        config=config,
        start=datetime(2027, 11, 6, 4, tzinfo=UTC),
    )
    counts: dict = {}
    for s in slot_grid(fall):
        if s.available:
            counts[s.local_date] = counts.get(s.local_date, 0) + 1
    assert (
        counts[datetime(2027, 11, 7).date()] == 99
    )  # 25 hours, one boundary slot excluded
    assert all(s.start.astimezone(ny).utcoffset() is not None for s in slot_grid(fall))


def test_unsupported_offset_and_misaligned_horizon_rejected() -> None:
    with pytest.raises(PlanningError, match="timezone_unsupported"):
        slot_grid(
            plan(
                [skill(1)], tz="Africa/Monrovia", start=datetime(1971, 1, 4, tzinfo=UTC)
            )
        )
    with pytest.raises(PlanningError, match="horizon_invalid"):
        slot_grid(plan([skill(1)], start=MONDAY + timedelta(minutes=5)))
    with pytest.raises(PlanningError, match="timezone_invalid"):
        zone("Not/AZone")


# --------------------------------------------------------------------- priority


def test_priority_components_weights_and_unknown_kept_unknown() -> None:
    a = skill(1, p="0.2", semester=1, weight="2")
    b = skill(2, p=None, semester=8, weight="1")
    inputs = plan([a, b], overrides=Overrides(relevance={U(2): Decimal(1)}))
    pa = components(inputs, a, "lesson")
    assert pa == {
        "gap": Decimal("0.750000"),
        "importance": Decimal("1.000000"),
        "urgency": Decimal("1.000000"),
        "relevance": Decimal("0.5"),
    }
    assert score(pa) == Decimal("0.825000")
    pb = components(inputs, b, "diagnostic")
    assert pb["gap"] == 1 and pb["urgency"] == Decimal("0.125000")
    assert b.probability is None  # unknown is never converted to an observed zero
    work = required_work(inputs)
    assert work[U(2)].kinds == ("diagnostic",) and work[U(1)].kinds == (
        "lesson",
        "assessment",
    )


def test_revision_urgency_and_mastered_skill_only_revises() -> None:
    due = MONDAY + timedelta(days=7)
    m = skill(1, p="0.95", due=due)
    inputs = plan([m])
    assert required_work(inputs)[U(1)].kinds == ()
    assert components(inputs, m, "revision")["urgency"] == Decimal("0.500000")
    overdue = replace(m, revision_due_at=MONDAY - timedelta(days=1))
    assert components(plan([overdue]), overdue, "revision")["urgency"] == 1
    late = replace(m, revision_due_at=MONDAY + timedelta(days=15))
    assert U(1) not in required_work(plan([late]))


def test_overrides_bounded() -> None:
    a, b = skill(1), skill(2, required=False)
    for bad in (
        Overrides(relevance={U(1): Decimal("0.7")}),
        Overrides(relevance={U(9): Decimal(1)}),
        Overrides(excluded_optional=frozenset({U(1)})),
        Overrides(preference_order=(U(1), U(1))),
        Overrides(preference_order=(U(9),)),
    ):
        with pytest.raises(PlanningError, match="override_invalid"):
            required_work(plan([a, b], overrides=bad))
    assert U(2) not in required_work(
        plan([a, b], overrides=Overrides(excluded_optional=frozenset({U(2)})))
    )


# ---------------------------------------------------------------------- schedule


def test_deterministic_greedy_with_breaks_cap_and_validation() -> None:
    skills = [skill(i) for i in range(1, 9)]
    inputs = plan(
        skills, config=SchedulerConfig(horizon_days=7, max_daily_study_minutes=120)
    )
    first, second = build_schedule(inputs), build_schedule(inputs)
    assert first == second
    validate_schedule(inputs, first.tasks, first.backlog)
    by_day: dict = {}
    for t in first.tasks:
        by_day[t.starts_at.date()] = (
            by_day.get(t.starts_at.date(), 0) + t.duration_minutes
        )
    assert max(by_day.values()) <= 120
    busy = sorted(
        t.starts_at + timedelta(minutes=15 * k)
        for t in first.tasks
        for k in range(t.duration_minutes // 15)
    )
    run = 1
    for prev, cur in pairwise(busy):
        run = run + 1 if cur - prev == timedelta(minutes=15) else 1
        assert run <= 3  # 45 continuous minutes, then >= 15 minutes break


def test_prerequisite_order_lesson_before_assessment_and_unknown_parent() -> None:
    inputs = plan(
        [skill(1), skill(2, parents=(1,)), skill(3, p=None), skill(4, parents=(3,))]
    )
    result = build_schedule(inputs)
    validate_schedule(inputs, result.tasks, result.backlog)
    t = {(x.skill_id, x.kind): x for x in result.tasks}
    assert t[(U(1), "lesson")].ends_at <= t[(U(1), "assessment")].starts_at
    assert t[(U(1), "assessment")].ends_at <= t[(U(2), "lesson")].starts_at
    assert (U(3), "diagnostic") in t and (U(4), "lesson") not in t
    backlog = {b.skill_id: b for b in result.backlog}
    assert backlog[U(4)].reason == "prerequisite_unmet"
    assert backlog[U(4)].remaining == ("lesson", "assessment")


def test_corrective_task_provenance_from_failed_dependent() -> None:
    inputs = plan([skill(1, p="0.4"), skill(2, p="0.5", parents=(1,), failed=(77,))])
    result = build_schedule(inputs)
    validate_schedule(inputs, result.tasks, result.backlog)
    lesson = next(x for x in result.tasks if x.skill_id == U(1) and x.kind == "lesson")
    assert lesson.reason == "corrective_prerequisite"
    assert lesson.provenance["corrective"] == [
        {
            "dependent_skill_id": str(U(2)),
            "edge": [str(U(1)), str(U(2))],
            "evidence_ids": [str(U(77))],
        }
    ]
    mastered_parent = plan(
        [skill(1, p="0.9"), skill(2, p="0.5", parents=(1,), failed=(77,))]
    )
    result = build_schedule(mastered_parent)
    assert all(x.reason != "corrective_prerequisite" for x in result.tasks)


def test_backlog_reasons_and_partial_work_preserved() -> None:
    no_content = skill(1, content={"lesson": (), "assessment": (), "diagnostic": ()})
    zero = plan([skill(2)], windows=())
    r = build_schedule(zero)
    assert r.tasks == () and r.backlog[0].reason == "horizon_exhausted"
    r = build_schedule(plan([no_content]))
    assert r.backlog[0].reason == "no_published_content"
    # Lesson fits, assessment content missing: partial work stays in the backlog.
    partial = skill(3, content={"lesson": (U(5),), "assessment": (), "diagnostic": ()})
    inputs = plan([partial])
    r = build_schedule(inputs)
    validate_schedule(inputs, r.tasks, r.backlog)
    assert [t.kind for t in r.tasks] == ["lesson"]
    assert r.backlog[0].remaining == ("assessment",) and r.backlog[0].scheduled == (
        "lesson",
    )
    # One 30-minute window: capacity exhausted after the first task.
    tight = plan([skill(4), skill(5)], windows=(Window(0, 540, 570),))
    r = build_schedule(tight)
    validate_schedule(tight, r.tasks, r.backlog)
    assert {b.reason for b in r.backlog} == {"capacity_exhausted"}


def test_exam_rest_and_zero_availability_never_overbook() -> None:
    exam = Commitment(U(50), "exam", True, MONDAY, MONDAY + timedelta(days=7))
    inputs = plan(
        [skill(1), skill(2)],
        commitments=(exam,),
        config=SchedulerConfig(horizon_days=7),
    )
    r = build_schedule(inputs)
    assert r.tasks == () and {b.reason for b in r.backlog} == {"horizon_exhausted"}
    rest = Commitment(
        U(51), "rest", True, MONDAY + timedelta(hours=9), MONDAY + timedelta(hours=12)
    )
    inputs = plan([skill(1)], commitments=(rest,))
    r = build_schedule(inputs)
    validate_schedule(inputs, r.tasks, r.backlog)
    assert all(
        not (t.starts_at < rest.ends_at and rest.starts_at < t.ends_at) for t in r.tasks
    )


def test_revision_scheduled_at_or_after_due_and_carry_over() -> None:
    from lockin_api.planning.contracts import CarryOver

    due = MONDAY + timedelta(days=2, hours=13)
    inputs = plan(
        [skill(1, p="0.9", due=due), skill(2), skill(3, p="0.95")],
        carry_over=(
            CarryOver(U(500), U(2), "lesson"),
            CarryOver(U(501), U(3), "lesson"),
        ),
    )
    r = build_schedule(inputs)
    validate_schedule(inputs, r.tasks, r.backlog)
    revision = next(t for t in r.tasks if t.kind == "revision")
    assert revision.starts_at >= due and revision.version_id is None
    assert r.carry_over == {str(U(500)): "regenerated", str(U(501)): "satisfied"}
    lesson = next(t for t in r.tasks if t.skill_id == U(2) and t.kind == "lesson")
    assert lesson.provenance["carried_from"] == str(U(500))
    assert sum(1 for t in r.tasks if t.skill_id == U(2) and t.kind == "lesson") == 1


def test_preference_order_breaks_score_ties_before_uuid() -> None:
    a, b = skill(1), skill(2)
    base = build_schedule(plan([a, b], windows=(Window(0, 540, 570),)))
    assert base.tasks[0].skill_id == U(1)
    pinned = build_schedule(
        plan(
            [a, b],
            windows=(Window(0, 540, 570),),
            overrides=Overrides(preference_order=(U(2),)),
        )
    )
    assert pinned.tasks[0].skill_id == U(2)


def test_task_ceiling_exact_and_plus_one() -> None:
    config = SchedulerConfig(
        horizon_days=28,
        max_daily_study_minutes=480,
        lesson_minutes=15,
        assessment_minutes=15,
        diagnostic_minutes=15,
    )
    skills = [skill(10 + i, p="0.1") for i in range(449)]
    windows = tuple(Window(d, 0, 1440) for d in range(7))
    inputs = plan(skills, windows=windows, config=config)
    r = build_schedule(inputs)
    assert len(r.tasks) == MAX_TASKS == 896
    assert [b.reason for b in r.backlog] == ["capacity_exhausted"]
    validate_schedule(inputs, r.tasks, r.backlog)


@pytest.mark.parametrize(
    "mutate",
    [
        "availability",
        "overlap",
        "duration",
        "content",
        "order",
        "prerequisite",
        "completeness",
        "corrective",
        "cap",
    ],
)
def test_validator_rejects_tampered_candidates(mutate) -> None:
    inputs = plan(
        [skill(1, p="0.4"), skill(2, parents=(1,), failed=(70,)), skill(3)],
        config=SchedulerConfig(horizon_days=7, max_daily_study_minutes=180),
    )
    r = build_schedule(inputs)
    validate_schedule(inputs, r.tasks, r.backlog)
    tasks, backlog = list(r.tasks), list(r.backlog)
    first = tasks[0]
    if mutate == "availability":
        tasks[0] = replace(
            first, starts_at=MONDAY, ends_at=MONDAY + timedelta(minutes=30)
        )
        tasks.sort(key=lambda t: t.starts_at)
        tasks = [replace(t, ordinal=i + 1) for i, t in enumerate(tasks)]
    elif mutate == "overlap":
        tasks[1] = replace(tasks[1], starts_at=first.starts_at, ends_at=first.ends_at)
    elif mutate == "duration":
        tasks[0] = replace(first, ends_at=first.ends_at + timedelta(minutes=15))
    elif mutate == "content":
        tasks[0] = replace(first, version_id=U(99999))
    elif mutate == "order":
        tasks[0], tasks[1] = replace(tasks[1], ordinal=1), replace(first, ordinal=2)
    elif mutate == "prerequisite":
        tasks = [
            t for t in tasks if not (t.skill_id == U(1) and t.kind == "assessment")
        ]
        tasks = [replace(t, ordinal=i + 1) for i, t in enumerate(tasks)]
    elif mutate == "completeness":
        backlog = []
        tasks = tasks[:-1]
    elif mutate == "corrective":
        i = next(
            i for i, t in enumerate(tasks) if t.reason == "corrective_prerequisite"
        )
        tasks[i] = replace(tasks[i], reason="learning_gap", provenance={})
    elif mutate == "cap":
        inputs = replace(
            inputs, config=SchedulerConfig(horizon_days=7, max_daily_study_minutes=60)
        )
    with pytest.raises(PlanningError, match="candidate_invalid"):
        validate_schedule(inputs, tuple(tasks), tuple(backlog))
