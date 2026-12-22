"""FR-14/15, NFR-06/08: independent scheduling/time/report calculations; synthetic only."""

from dataclasses import FrozenInstanceError, replace
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest

from lockin_api.intelligence.contracts import canonical, fingerprint
from lockin_api.intelligence.revision_contracts import (
    CONFIG,
    CONFIG_FINGERPRINT,
    MAX_REVISION,
    Configuration,
    RevisionError,
    Schedule,
    calculate_next_review,
    initialize,
    instant,
    integer,
    local_midnight,
    stamp,
    week_window,
    zone,
)
from lockin_api.intelligence.revision_service import (
    REPORT_BREAKDOWN_LIMIT,
    breakdown_bytes,
    check_breakdown_size,
    report_counts,
    report_request,
    schedule_request,
)

T = datetime(2024, 2, 28, 23, 30, tzinfo=UTC)
E = UUID(int=1)


def test_revision_initialization_has_no_fabricated_reviews() -> None:
    state = initialize(E, T)
    assert state.due_at == datetime(2024, 2, 29, 23, 30, tzinfo=UTC)
    assert state.last_review_at is None
    assert (
        state.review_count
        == state.successful_reviews
        == state.unsuccessful_reviews
        == 0
    )
    assert Schedule.decode(state.encode()) == state
    with pytest.raises(FrozenInstanceError):
        state.revision = 2  # type: ignore[misc]


@pytest.mark.parametrize("interval", [1, 2, 4, 8, 16, 29, 30])
@pytest.mark.parametrize("correct", [False, True])
def test_revision_independent_integer_reference(interval, correct) -> None:
    state = replace(initialize(E, T), interval_days=interval)
    observed = state.due_at + timedelta(days=12, microseconds=1)
    result = calculate_next_review(
        state, correct, observed, uuid4(), latest_effective_at=T
    )
    # Independent rational expression, without using implementation recurrence helpers.
    reference = int(min(Fraction(interval) + interval, Fraction(30))) if correct else 1
    assert result.interval_days == reference
    assert (result.due_at - observed).total_seconds() == reference * 86400
    assert result.review_count == 1 and result.last_review_at == observed
    assert result.successful_reviews == int(correct)
    assert result.unsuccessful_reviews == int(not correct)


@pytest.mark.parametrize(
    "subject",
    [
        "Python programming",
        "Data structures and algorithms",
        "Java programming",
        "Full-stack web development",
        "Mathematics and machine learning",
    ],
)
def test_revision_five_synthetic_subject_journeys(subject) -> None:
    state = initialize(E, T)
    outcomes = [True] * 7 + [False, False, True, True]
    expected = [2, 4, 8, 16, 30, 30, 30, 1, 1, 2, 4]
    latest = T
    for n, (correct, days) in enumerate(zip(outcomes, expected, strict=True), 2):
        observed = state.due_at
        state = calculate_next_review(
            state, correct, observed, UUID(int=n), latest_effective_at=latest
        )
        assert state.interval_days == days, subject
        latest = observed
    assert (
        state.review_count == 11
        and state.successful_reviews == 9
        and state.unsuccessful_reviews == 2
    )


def test_revision_long_sequence_is_exact_deterministic_and_capped() -> None:
    left = right = initialize(E, T)
    latest = T
    for n in range(2, 10002):
        correct = n % 101 != 0
        observed = left.due_at
        token = UUID(int=n)
        left = calculate_next_review(
            left, correct, observed, token, latest_effective_at=latest
        )
        right = calculate_next_review(
            right, correct, observed, token, latest_effective_at=latest
        )
        assert left == right and 1 <= left.interval_days <= 30
        latest = observed
    assert left.review_count == 10000


@pytest.mark.parametrize("delta", [timedelta(microseconds=-1), timedelta(hours=-12)])
def test_revision_early_observation_never_becomes_on_time_by_waiting(delta) -> None:
    state = initialize(E, T)
    observed = state.due_at + delta
    for _ in range(2):
        with pytest.raises(RevisionError, match="early_review"):
            calculate_next_review(state, True, observed, uuid4(), latest_effective_at=T)
    assert state.review_count == 0


def test_revision_historical_input_and_manual_same_day_exception() -> None:
    state = initialize(E, T)
    manual = replace(state, due_at=T + timedelta(hours=1), revision=2)
    reviewed = calculate_next_review(
        manual, True, manual.due_at, uuid4(), latest_effective_at=T
    )
    assert reviewed.last_review_at is not None
    assert reviewed.last_review_at.date() == T.date() + timedelta(
        days=1
    )  # UTC midnight crossed
    assert reviewed.interval_days == 2
    with pytest.raises(RevisionError, match="historical_transition"):
        calculate_next_review(
            state,
            True,
            state.due_at,
            uuid4(),
            latest_effective_at=state.due_at + timedelta(seconds=1),
        )


@pytest.mark.parametrize("bad", [True, False, 0, -1, 31, 1.5, "1", None])
def test_revision_invalid_intervals(bad) -> None:
    with pytest.raises(RevisionError):
        replace(initialize(E, T), interval_days=bad)


@pytest.mark.parametrize("bad", [True, False, -1, 1.5, "1", MAX_REVISION + 1])
def test_revision_invalid_integer_contract(bad) -> None:
    with pytest.raises(RevisionError):
        integer(bad)


@pytest.mark.parametrize("bad", [0, 1, None, "true"])
def test_revision_binary_correctness_has_no_rating_conversion(bad) -> None:
    state = initialize(E, T)
    with pytest.raises(RevisionError, match="outcome_invalid"):
        calculate_next_review(state, bad, state.due_at, uuid4(), latest_effective_at=T)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"algorithm": "fsrs"},
        {"schema_version": True},
        {"maximum_days": 31},
        {"initial_days": 2},
        {"success_multiplier": 1.5},
    ],
)
def test_revision_configuration_is_exact(kwargs) -> None:
    with pytest.raises(RevisionError, match="configuration_unsupported"):
        Configuration(**kwargs)
    assert CONFIG_FINGERPRINT == fingerprint(CONFIG.encode())
    assert (
        fingerprint(dict(reversed(list(CONFIG.encode().items())))) == CONFIG_FINGERPRINT
    )


def test_revision_overflow_and_invalid_state() -> None:
    with pytest.raises(RevisionError, match="timestamp_overflow"):
        initialize(E, datetime.max.replace(tzinfo=UTC))
    state = replace(initialize(E, T), revision=MAX_REVISION)
    with pytest.raises(RevisionError, match="counter_overflow"):
        calculate_next_review(state, True, state.due_at, uuid4(), latest_effective_at=T)
    with pytest.raises(RevisionError, match="state_invalid"):
        replace(state, review_count=1)
    with pytest.raises(RevisionError, match="state_invalid"):
        Schedule.decode(state.encode() | {"private_answer": "forbidden"})


@pytest.mark.parametrize("bad", [datetime(2024, 1, 1), "2024-01-01", None])
def test_revision_rejects_naive_or_invalid_absolute_time(bad) -> None:
    with pytest.raises(RevisionError, match="timestamp_invalid"):
        instant(bad)


@pytest.mark.parametrize(
    "timezone,monday,hours",
    [
        ("America/New_York", date(2024, 3, 4), 167),
        ("America/New_York", date(2024, 10, 28), 169),
        ("Asia/Kolkata", date(2024, 2, 26), 168),
    ],
)
def test_revision_local_week_dst_and_leap_boundaries(timezone, monday, hours) -> None:
    start, end = week_window(monday, timezone)
    assert (end - start).total_seconds() == hours * 3600
    assert start.astimezone(ZoneInfo(timezone)).date() == monday
    assert end.astimezone(ZoneInfo(timezone)).date() == monday + timedelta(days=7)


def test_revision_ambiguous_and_nonexistent_local_midnight() -> None:
    # Havana repeated midnight; select the earliest valid absolute instant.
    assert local_midnight(date(2020, 11, 1), "America/Havana") == datetime(
        2020, 11, 1, 4, tzinfo=UTC
    )
    with pytest.raises(RevisionError, match="nonexistent_local_midnight"):
        local_midnight(date(2011, 12, 30), "Pacific/Apia")
    with pytest.raises(RevisionError, match="nonexistent_local_midnight"):
        local_midnight(date(2018, 11, 4), "America/Sao_Paulo")


def test_revision_elapsed_day_not_local_day_and_timezone_changes() -> None:
    observed = datetime(2024, 3, 9, 12, tzinfo=ZoneInfo("America/New_York"))
    state = initialize(E, observed)
    assert (state.due_at - observed.astimezone(UTC)).total_seconds() == 86400
    assert state.due_at.astimezone(ZoneInfo("America/New_York")).hour == 13
    encoded = state.encode()
    zone("Asia/Kolkata")
    assert state.encode() == encoded
    assert stamp(observed) == "2024-03-09T17:00:00.000000+00:00"


@pytest.mark.parametrize("bad", ["", "Invalid/Zone", "../UTC", None, 1])
def test_revision_invalid_profile_timezone(bad) -> None:
    with pytest.raises(RevisionError, match="timezone_invalid"):
        zone(bad)


def test_revision_command_namespaces_and_semantic_fingerprints() -> None:
    user, skill, cmd = uuid4(), uuid4(), uuid4()
    a = schedule_request(user, skill, cmd, "initialize", 0, E, None)
    b = report_request(user, cmd, date(2024, 2, 26), T)
    assert a["namespace"] != b["namespace"]
    assert fingerprint(a) != fingerprint(a | {"expected_revision": 1})
    assert fingerprint(b) != fingerprint(
        report_request(user, cmd, date(2024, 2, 26), T + timedelta(microseconds=1))
    )
    assert canonical(a) == canonical(dict(reversed(list(a.items()))))


def test_revision_report_independent_counts_no_initialization_credit() -> None:
    inputs = {
        "as_of": stamp(T),
        "history": [
            {"kind": "initialize", "correct": None},
            {"kind": "reschedule", "correct": None},
            {"kind": "review", "correct": True},
            {"kind": "review", "correct": False},
        ],
        "schedules": [
            {"state": {"due_at": stamp(T - timedelta(seconds=1))}},
            {"state": {"due_at": stamp(T)}},
            {"state": {"due_at": stamp(T + timedelta(seconds=1))}},
        ],
        "missing_resource_skills": [str(E)],
    }
    assert report_counts(inputs) == {
        "completed_reviews": 2,
        "successful_reviews": 1,
        "unsuccessful_reviews": 1,
        "initializations": 1,
        "manual_reschedules": 1,
        "scheduled": 3,
        "overdue": 1,
        "due_now": 1,
        "upcoming": 1,
        "missing_resources": 1,
    }


def test_revision_report_breakdown_ceiling_exact_and_plus_one() -> None:
    overhead = breakdown_bytes({"pad": ""})
    assert overhead == len('{"pad": ""}')
    exact = {"pad": "x" * (REPORT_BREAKDOWN_LIMIT - overhead)}
    assert breakdown_bytes(exact) == REPORT_BREAKDOWN_LIMIT == 1048576
    check_breakdown_size(exact)
    over = {"pad": "x" * (REPORT_BREAKDOWN_LIMIT - overhead + 1)}
    with pytest.raises(RevisionError, match="report_size_limit"):
        check_breakdown_size(over)
    # The compact canonical form is smaller, so it must not be the measure used.
    assert len(canonical(over).encode()) < breakdown_bytes(over)
    nested = {"a": [1, True, None, {"b": "\u00e9"}], "c": "d"}
    assert breakdown_bytes(nested) == len(
        '{"a": [1, true, null, {"b": "\u00e9"}], "c": "d"}'.encode()
    )
