"""FR-19: deterministic skill evaluation, exact coverage and explicitly absent overall readiness."""

import json
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal, localcontext
from uuid import UUID

import pytest
from pydantic import ValidationError

from lockin_api.application.workflows.career_readiness import (
    Activity,
    ReadinessError,
    ReadinessRequest,
    encode_readiness,
    evaluate,
)
from lockin_api.career.switching import Observation, SwitchError
from lockin_api.catalog.roadmap import build_roadmap
from lockin_api.intelligence.contracts import (
    MasteryError,
    ModelRecord,
    Parameters,
    fingerprint,
)

from .roadmap_fixtures import (
    benchmark_inputs,
    career_fixture,
    inputs,
    requirement,
    resource,
    uid,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
MODEL = ModelRecord(uid(900), "bkt", "synthetic-v1", Parameters(), "a" * 64, NOW)


def _observation(skill, value=None, status=None, count=1):
    status = status or ("unknown" if value is None else "observed")
    seen = count if status in {"observed", "pending_reconstruction"} else 0
    return Observation(
        skill,
        status,
        Decimal(value) if value is not None else None,
        seen,
        fingerprint([str(skill), value, status]),
        seen,
        seen,
        1 if status == "excluded_only" else 0,
        0,
        uid(7000) if status == "observed" else None,
        None,
    )


def _evaluate(target, values=None, **kwargs):
    """``values`` maps skill number to a probability or (None, status)."""
    roadmap = build_roadmap(target)
    rows = []
    for skill in sorted(s.requirement.skill_id for s in roadmap.skills):
        value = (values or {}).get(skill.int)
        rows.append(
            _observation(skill, *value)
            if isinstance(value, tuple)
            else _observation(skill, value)
        )
    return evaluate(roadmap, tuple(rows), MODEL, NOW, **kwargs)


def _row(skill, weight, target, semester=1, required=True):
    return replace(
        requirement(skill, semester, required),
        weight=Decimal(weight),
        target=Decimal(target),
    )


def test_readiness_request_bounds():
    base = {
        "role_version_id": uid(1),
        "graph_version_id": uid(2),
        "model_id": uid(3),
    }
    ordered = ReadinessRequest(**base, selected_optional_skill_ids=(uid(9), uid(4)))
    assert ordered.selected_optional_skill_ids == (uid(4), uid(9))
    ReadinessRequest(**base, enrollment_id=uid(5), expected_revision=1)
    for change in (
        {"selected_optional_skill_ids": (uid(1), uid(1))},
        {"selected_optional_skill_ids": tuple(uid(i) for i in range(257))},
        {"enrollment_id": uid(5)},
        {"expected_revision": 1},
        {"enrollment_id": uid(5), "expected_revision": 0},
        {"enrollment_id": uid(5), "expected_revision": True},
        {"model_id": str(uid(3))},
        {"minimum_coverage": Decimal("0.1")},
    ):
        with pytest.raises(ValidationError):
            ReadinessRequest(**{**base, **change})


@pytest.mark.parametrize(
    "title",
    [
        "Synthetic Software Engineer",
        "Synthetic Data Scientist",
        "Synthetic AI/ML Engineer",
    ],
)
def test_readiness_without_evidence_is_unavailable_not_zero(title):
    result = _evaluate(career_fixture(title))
    overall = result.overall_readiness
    assert overall.value is None and overall.status == "unavailable"
    assert overall.reason == "complete_contract_unavailable"
    raw = json.loads(encode_readiness(result))
    assert raw["overall_readiness"]["value"] is None
    assert raw["assessment"]["assessed_attainment"]["percent"] is None
    assert raw["assessment"]["evidence_coverage_percent"] == "0.00"
    assert result.mandatory.unknown_count == result.mandatory.skill_count == 6
    assert result.mandatory.observed_count == result.mandatory.below_target_count == 0
    assert result.mandatory.observed_weight == 0
    assert result.mandatory.total_weight == Decimal("9.0")
    # Neither zero nor the model's 0.30 prior replaces an absent observation.
    assert all(s.probability is None and s.gap is None for s in result.skills)
    assert all("assess" in s.actions for s in result.skills)


def test_readiness_exact_targets_weights_and_gaps():
    """Expected values worked out by hand, including both sides of the boundary."""
    target = inputs(
        (
            _row(1, "3", "0.8"),
            _row(2, "0.000001", "0.8"),
            _row(3, "999999.999999", "0.800001"),
            _row(4, "2.5", "1"),
            _row(5, "1", "0.000001"),
            _row(6, "4", "0.5"),
        )
    )
    result = _evaluate(
        target,
        {
            1: "0.8",
            2: "0.799999999999999999",
            3: "0.8",
            4: "1",
            5: "0",
        },
    )
    rows = {s.skill_id.int: s for s in result.skills}
    assert {k: (s.outcome, s.gap) for k, s in rows.items()} == {
        1: ("meets_target", Decimal(0)),
        2: ("below_target", Decimal("0.000000000000000001")),
        3: ("below_target", Decimal("0.000001")),
        4: ("meets_target", Decimal(0)),
        5: ("below_target", Decimal("0.000001")),
        6: ("unknown", None),
    }
    # An observed zero is a real observation; an unknown is not.
    assert rows[5].probability == 0 and rows[6].probability is None
    coverage = result.mandatory
    assert (coverage.skill_count, coverage.observed_count) == (6, 5)
    assert (coverage.meets_target_count, coverage.below_target_count) == (2, 3)
    # 3 + 0.000001 + 999999.999999 + 2.5 + 1, then + 4 for the unknown skill.
    assert coverage.observed_weight == Decimal("1000006.5")
    assert coverage.total_weight == Decimal("1000010.5")


@pytest.mark.parametrize(
    ("value", "met"), [("0.9", 6), ("0.1", 0)], ids=["all-met", "none-met"]
)
def test_readiness_complete_evidence_still_has_no_score(value, met):
    result = _evaluate(
        career_fixture("Synthetic Software Engineer"),
        dict.fromkeys(range(1, 10), value),
    )
    assert result.mandatory.meets_target_count == met
    assert result.mandatory.below_target_count == 6 - met
    assert result.mandatory.observed_weight == result.mandatory.total_weight
    # Complete evidence yields attainment, still never an overall readiness value.
    assert result.overall_readiness.value is None
    assert result.assessment.evidence_coverage_percent == 100
    assert result.assessment.verified_target_coverage_percent == (100 if met else 0)
    # 0.1 against a 0.8 target is 12.5% of the target for every skill.
    assert result.assessment.assessed_attainment.percent == (
        100 if met else Decimal("12.50")
    )


def test_readiness_optional_skills_never_conceal_mandatory_gaps():
    base = career_fixture("Synthetic Software Engineer")
    selected = _evaluate(base, {7: "0.95", 8: "0.95"})
    unselected = _evaluate(replace(base, selected_optional_skill_ids=()))
    assert selected.mandatory == unselected.mandatory
    assert selected.mandatory.observed_count == 0
    # Selecting skill 8 brings in its optional prerequisite, skill 7.
    assert selected.optional.skill_count == selected.optional.meets_target_count == 2
    assert unselected.optional.skill_count == 0
    assert unselected.optional.total_weight == 0
    ids = [s.skill_id for s in selected.skills]
    assert len(ids) == len(set(ids)) == 8


def test_readiness_all_unobserved_states_stay_distinct():
    target = inputs(tuple(_row(i, "1", "0.8") for i in range(1, 6)))
    result = _evaluate(
        target,
        {
            1: "0.9",
            2: "0.2",
            3: (None, "excluded_only"),
            4: (None, "pending_reconstruction"),
        },
    )
    coverage = result.mandatory
    assert (
        coverage.meets_target_count,
        coverage.below_target_count,
        coverage.unknown_count,
        coverage.excluded_only_count,
        coverage.pending_reconstruction_count,
    ) == (1, 1, 1, 1, 1)
    assert coverage.observed_count == 2 and coverage.observed_weight == 2
    actions = {s.skill_id.int: s.actions for s in result.skills}
    assert actions == {
        1: (),
        2: ("learn", "find_resource"),
        3: ("assess", "find_resource"),
        4: ("reconstruct",),
        5: ("assess", "find_resource"),
    }


def test_readiness_prerequisites_are_diagnosed_without_propagation():
    rows = tuple(_row(i, "1", "0.8", i) for i in range(1, 5))
    edges = ((uid(1), uid(2)), (uid(2), uid(3)), (uid(3), uid(4)))
    result = _evaluate(inputs(rows, edges), {1: "0.9", 3: "0.4", 4: "0.95"})
    found = {
        s.skill_id.int: [(u.skill_id.int, u.outcome) for u in s.unmet_prerequisites]
        for s in result.skills
    }
    assert found == {
        1: [],
        2: [],
        3: [(2, "unknown")],
        4: [(3, "below_target")],
    }
    # Mastery of a dependent skill says nothing about its prerequisite, or vice versa.
    outcomes = {s.skill_id.int: s.outcome for s in result.skills}
    assert outcomes[2] == "unknown" and outcomes[4] == "meets_target"
    actions = {s.skill_id.int: s.actions for s in result.skills}
    assert actions[3][:2] == ("prerequisites", "learn") and actions[4] == ()
    assert result.mandatory.unmet_prerequisite_count == 2


def test_readiness_activity_is_never_evidence():
    target = replace(
        inputs(tuple(_row(i, "1", "0.8") for i in (1, 2))),
        resources=(resource(1, 1), resource(2, 1), resource(3, 2)),
    )
    busy = Activity(
        eligible_resources=frozenset({uid(20001), uid(20002), uid(99999)}),
        completed_resources=frozenset({uid(20001), uid(20003)}),
        pending_tasks=(uid(1), uid(1), uid(77)),
        due_reviews=frozenset({uid(2)}),
    )
    idle, active = _evaluate(target), _evaluate(target, activity=busy)
    first, second = active.skills
    assert first.eligible_resource_ids == (uid(20001), uid(20002))
    assert (first.completed_resource_count, first.pending_task_count) == (1, 2)
    assert (second.completed_resource_count, second.pending_task_count) == (1, 0)
    assert first.actions == ("assess",)
    assert second.review_due and second.actions == ("assess", "find_resource", "review")
    assert active.mandatory.missing_resource_count == 1
    assert idle.mandatory.missing_resource_count == 2
    # No amount of activity observes a skill or changes the mastery inputs.
    assert active.mandatory.observed_count == 0 and active.assessment == idle.assessment
    assert active.mastery_fingerprint == idle.mastery_fingerprint


@pytest.mark.parametrize("value", ["-0.1", "1.1", "NaN", "Infinity"])
def test_readiness_rejects_invalid_probability_without_clamping(value):
    with pytest.raises(MasteryError, match="probability_invalid"):
        _evaluate(inputs(), {1: value})


def test_readiness_rejects_inconsistent_observations():
    for value in ((None, "observed"), ("0.5", "unknown"), ("0.5", "excluded_only")):
        with pytest.raises(ReadinessError, match="observation_invalid"):
            _evaluate(inputs(), {1: value})
    roadmap = build_roadmap(inputs())
    for rows in ((), (_observation(uid(2)),), (_observation(uid(1)),) * 2):
        with pytest.raises(SwitchError, match="observation_set_invalid"):
            evaluate(roadmap, rows, MODEL, NOW)


def test_readiness_is_deterministic_and_version_bound():
    target = career_fixture("Synthetic AI/ML Engineer")
    values = {201: "0.9", 202: "0.3333"}
    first = _evaluate(target, values)
    with localcontext() as context:
        context.prec = 2  # A hostile ambient context must not change any result.
        assert encode_readiness(_evaluate(target, values)) == encode_readiness(first)
    assert (first.role_version_id, first.graph_version_id) == (uid(10201), uid(10203))
    roadmap = build_roadmap(target)
    observations = tuple(
        _observation(s, values.get(s.int))
        for s in sorted(s.requirement.skill_id for s in roadmap.skills)
    )
    other = replace(MODEL, id=uid(901), config_fingerprint="b" * 64)
    assert (
        evaluate(roadmap, observations, other, NOW).mastery_fingerprint
        != first.mastery_fingerprint
        != _evaluate(target, {**values, 203: "0.5"}).mastery_fingerprint
    )


def test_readiness_payload_is_factual_and_learner_safe():
    raw = encode_readiness(_evaluate(inputs(), {1: "0.5"}))
    result = json.loads(raw)
    assert result["unavailable_sources"] == [
        "coding_execution",
        "github",
        "mock_interviews",
        "projects",
    ]
    assert any("Not a hiring prediction" in v for v in result["limitations"])
    names = set()

    def walk(value):
        if isinstance(value, dict):
            names.update(value)
            value = value.values()
        if isinstance(value, list | type({}.values())):
            for item in value:
                walk(item)

    walk(result)
    assert not names & {
        "answer",
        "answers",
        "scoring_spec",
        "notes",
        "model_prior",
        "confidence",
        "score",
        "hiring_probability",
    }


def test_readiness_maximum_pure_role_is_complete():
    target = benchmark_inputs()
    result = _evaluate(target, {i: "0.9" for i in range(1, 257, 2)})
    assert result.mandatory.skill_count == len(result.skills) == 256
    assert result.mandatory.meets_target_count == 128
    assert result.mandatory.observed_weight * 2 == result.mandatory.total_weight == 384
    assert all(isinstance(s.skill_id, UUID) for s in result.skills)
