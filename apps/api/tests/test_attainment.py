"""FR-19: approved metrics against vectors worked out by hand, not by the code."""

from dataclasses import replace
from decimal import Decimal, localcontext

import pytest

from lockin_api.intelligence import attainment
from lockin_api.intelligence.attainment import MandatorySkill, assess
from lockin_api.intelligence.contracts import MasteryError, fingerprint

from .roadmap_fixtures import career_fixture, inputs, uid
from .test_readiness import _evaluate, _row


def _assess(*rows):
    """Rows are (weight, target, mastery or None)."""
    return assess(
        tuple(
            MandatorySkill(
                uid(i),
                Decimal(weight),
                Decimal(target),
                None if mastery is None else Decimal(mastery),
            )
            for i, (weight, target, mastery) in enumerate(rows, 1)
        )
    )


def _summary(result):
    value = result.assessed_attainment.percent
    return (
        None if value is None else str(value),
        str(result.evidence_coverage_percent),
        str(result.verified_target_coverage_percent),
    )


MET, UNKNOWN = ("1", "0.8", "0.8"), ("1", "0.8", None)
COUNT = "insufficient_assessed_skills"
COVERAGE = "insufficient_evidence_coverage"
ROLE = "role_below_minimum_mandatory_skills"


@pytest.mark.parametrize(
    ("rows", "expected", "reasons"),
    [
        pytest.param(
            [UNKNOWN] * 5, (None, "0.00", "0.00"), (COUNT, COVERAGE), id="all-unknown"
        ),
        # The critical case: 100% attainment on only 30% of the role.
        pytest.param(
            [MET] * 3 + [UNKNOWN] * 7, ("100.00", "30.00", "30.00"), (), id="exactly-30"
        ),
        # 3 / 10.000001 rounds to 30.00 but is below the threshold.
        pytest.param(
            [MET] * 3 + [("7.000001", "0.8", None)],
            (None, "30.00", "30.00"),
            (COVERAGE,),
            id="just-below-30",
        ),
        pytest.param(
            [MET] * 3 + [("6.999999", "0.8", None)],
            ("100.00", "30.00", "30.00"),
            (),
            id="just-above-30",
        ),
        pytest.param([MET] * 3, ("100.00", "100.00", "100.00"), (), id="three-all-met"),
        pytest.param(
            [MET] * 2 + [UNKNOWN], (None, "66.67", "66.67"), (COUNT,), id="only-two"
        ),
        pytest.param([MET] * 2, (None, "100.00", "100.00"), (ROLE,), id="small-role"),
        pytest.param(
            [UNKNOWN],
            (None, "0.00", "0.00"),
            (ROLE, COVERAGE),
            id="small-role-unknown",
        ),
        # Each is half of its target; none is verified.
        pytest.param(
            [("1", "0.8", "0.4")] * 4,
            ("50.00", "100.00", "0.00"),
            (),
            id="all-below",
        ),
        pytest.param(
            [("1", "0.8", "0")] * 3, ("0.00", "100.00", "0.00"), (), id="observed-zero"
        ),
        # (4*1 + 3*0.5 + 1*0.75) / 8 = 0.78125; coverage 8/10; verified 4/10.
        pytest.param(
            [
                ("4", "0.8", "0.8"),
                ("3", "0.8", "0.4"),
                ("2", "0.8", None),
                ("1", "0.8", "0.6"),
            ],
            ("78.12", "80.00", "40.00"),
            (),
            id="unequal-weights-and-half-even",
        ),
        # Exceeding a target cannot compensate for another: (1 + 1 + 0.5) / 3.
        pytest.param(
            [("1", "0.5", "1"), ("1", "0.5", "1"), ("1", "0.8", "0.4")],
            ("83.33", "100.00", "66.67"),
            (),
            id="capped-at-target",
        ),
        # (1/3 + 1/3 + 1/3 + 0.6054) / 4 = 0.40135 exactly, so 40.135 rounds to 40.14.
        # Decimal division would give 0.999...9 for the thirds and round to 40.13.
        pytest.param(
            [("1", "0.3", "0.1")] * 3 + [("1", "1", "0.6054")],
            ("40.14", "100.00", "0.00"),
            (),
            id="exact-tie-through-thirds",
        ),
    ],
)
def test_attainment_vectors(rows, expected, reasons):
    result = _assess(*rows)
    assert _summary(result) == expected
    found = result.assessed_attainment
    assert found.reasons == reasons
    assert found.status == ("unavailable" if reasons else "available")
    assert found.label == "Attainment on assessed skills"
    with localcontext() as context:
        context.prec = 2  # A caller's Decimal context must not change a result.
        assert _assess(*rows) == result
    assert _assess(*reversed(rows)).assessed_attainment == found


def test_attainment_exact_target_boundary():
    below = "0.799999999999999999"
    rows = [MET, MET, ("1", "0.8", below)]
    result = _assess(*rows)
    # Rounded attainment reads 100.00, but only two targets are met.
    assert _summary(result) == ("100.00", "100.00", "66.67")
    assert (result.mandatory_verified_count, result.mandatory_below_target_count) == (
        2,
        1,
    )
    assert _assess(MET, MET, MET).mandatory_verified_count == 3


def test_attainment_counts_weights_and_unknown_are_distinct():
    result = _assess(
        ("2.5", "0.8", "0.9"),
        ("0.000001", "0.8", "0.1"),
        ("999999.999999", "1", "0.5"),
        ("4", "0.8", None),
    )
    assert (
        result.mandatory_total_count,
        result.mandatory_assessed_count,
        result.mandatory_verified_count,
        result.mandatory_below_target_count,
        result.mandatory_unassessed_count,
    ) == (4, 3, 1, 2, 1)
    assert result.total_weight == Decimal("1000006.5")
    assert result.assessed_weight == Decimal("1000002.5")
    assert result.verified_weight == Decimal("2.5")


def test_attainment_pending_evidence_withholds_the_value():
    rows = tuple(
        MandatorySkill(uid(i), Decimal(1), Decimal("0.8"), Decimal("0.9"))
        for i in range(1, 5)
    )
    pending = replace(rows[3], mastery=None, pending=True)
    result = assess((*rows[:3], pending))
    assert result.assessed_attainment.percent is None
    assert result.assessed_attainment.reasons == ("evidence_pending_reconstruction",)
    assert result.evidence_coverage_percent == 75
    with pytest.raises(MasteryError, match="mastery_invalid"):
        assess((*rows[:3], replace(rows[3], pending=True)))


def test_attainment_rejects_invalid_inputs_and_duplicates():
    valid = MandatorySkill(uid(1), Decimal(1), Decimal("0.8"), Decimal("0.5"))
    for field, values, code in (
        (
            "weight",
            ("0", "-1", "NaN", "Infinity", "1000000", "0.0000001", "1.0000001"),
            "weight_invalid",
        ),
        ("target", ("0", "-0.1", "1.000001", "NaN"), "target_invalid"),
        ("mastery", ("-0.1", "1.1", "NaN", "Infinity"), "probability_invalid"),
    ):
        for value in values:
            with pytest.raises(MasteryError, match=code):
                assess((replace(valid, **{field: Decimal(value)}),))
    for change in ({"weight": 1.0}, {"target": 0.8}, {"mastery": 0.5}):
        with pytest.raises(MasteryError, match="invalid"):
            assess((replace(valid, **change),))
    with pytest.raises(MasteryError, match="duplicate_skill"):
        assess((valid, valid, valid))
    for count in (0, 257):
        with pytest.raises(MasteryError, match="requirement_count_invalid"):
            assess(tuple(replace(valid, skill_id=uid(i)) for i in range(count)))


def test_attainment_maximum_role_with_distinct_targets():
    """Each p is half of its own target, so attainment is exactly one half."""
    rows = [
        (str(i), f"0.{500000 + 2 * i}", f"0.{250000 + i}" if i % 2 else None)
        for i in range(1, 257)
    ]
    # Odd weights 1..255 sum to 128^2 = 16384; all weights sum to 256*257/2 = 32896.
    assert _summary(_assess(*rows)) == ("50.00", "49.81", "0.00")


def test_attainment_policy_is_versioned_and_synthetic():
    config = attainment.policy_config()
    assert config["minimum_evidence_coverage_percent"] == "30"
    assert config["minimum_assessed_skills"] == 3
    assert config["lifecycle"] == "synthetic-uncalibrated"
    # A changed threshold must come with a new policy version.
    assert attainment.POLICY == "readiness-policy-synthetic-v1"
    assert attainment.POLICY_FINGERPRINT == fingerprint(config)
    assert (
        attainment.POLICY_FINGERPRINT
        == "6a3a8b5341f64f856ee10c5005dbcd9fd77faff91b9ca56313e7a398c1a7e895"
    )


@pytest.mark.parametrize("mastery", ["0.99", None], ids=["high", "unknown"])
def test_attainment_ignores_optional_skills(mastery):
    base = career_fixture("Synthetic Software Engineer")
    observed = {1: "0.9", 2: "0.9"}
    optional = {7: mastery, 8: mastery} if mastery else {}
    result = _evaluate(base, {**observed, **optional})
    alone = _evaluate(replace(base, selected_optional_skill_ids=()), observed)
    assert result.assessment == alone.assessment
    # High optional mastery cannot supply the missing third assessed skill.
    assert result.assessment.mandatory_assessed_count == 2
    assert result.assessment.assessed_attainment.reasons == (COUNT,)
    assert result.optional.observed_count == (2 if mastery else 0)


def test_attainment_critical_case_is_not_overall_readiness():
    target = inputs(tuple(_row(i, "1", "0.8") for i in range(1, 11)))
    result = _evaluate(target, {1: "0.8", 2: "0.9", 3: "1"})
    assert _summary(result.assessment) == ("100.00", "30.00", "30.00")
    assert result.overall_readiness.value is None
    assert result.overall_readiness.status == "unavailable"
    assert result.mandatory.unknown_count == 7
    assert result.mandatory.below_target_count == 0
