"""FR-09/13/19: independent rational verification; synthetic, never calibrated."""

from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN, Decimal, Inexact, localcontext
from fractions import Fraction
from itertools import product
from typing import cast
from uuid import uuid4

import pytest

from lockin_api.intelligence import bkt, service
from lockin_api.intelligence.contracts import (
    MAX_EVENTS,
    EvidenceRecord,
    MasteryError,
    ModelRecord,
    Parameters,
    Provenance,
    canonical,
    decimal_text,
    decode_config,
    evidence_fingerprint,
    fingerprint,
    probability,
)


def rational(p: Fraction, correct: bool, params: Parameters) -> Fraction:
    """Independent exact Bayes calculation followed by integer half-even rounding."""
    s, g, t = map(Fraction, (params.slip, params.guess, params.transition))
    mastered = p * ((1 - s) if correct else s)
    unmastered = (1 - p) * (g if correct else (1 - g))
    if mastered + unmastered == 0:
        raise ZeroDivisionError
    posterior = mastered / (mastered + unmastered)
    return posterior + (1 - posterior) * t


def half_even(value: Fraction) -> Decimal:
    scaled = value * 10**18
    q, r = divmod(scaled.numerator, scaled.denominator)
    if r * 2 > scaled.denominator or (r * 2 == scaled.denominator and q % 2):
        q += 1
    return Decimal(f"{q // 10**18}.{q % 10**18:018d}")


@pytest.mark.parametrize(
    "observations",
    [
        (),
        (True,),
        (False,),
        (True, False),
        (False, True),
        tuple([True, False, False] * 333),
    ],
)
def test_bkt_independent_rational_sequences(observations) -> None:
    params = Parameters()
    expected = params.initial_mastery
    for outcome in observations:
        exact = rational(Fraction(expected), outcome, params)
        expected = half_even(exact)
        assert abs(Fraction(expected) - exact) <= Fraction(1, 2 * 10**18)
    assert bkt.replay(observations, params) == (expected if observations else None)
    assert bkt.update(Decimal(".3"), True, params) == Decimal("0.692682926829268293")


@pytest.mark.parametrize(
    "p,s,g,t,outcome",
    [(*p, o) for p in product((0, 1), repeat=4) for o in (False, True)],
)
def test_bkt_boundary_and_impossible_observations(p, s, g, t, outcome) -> None:
    params = Parameters(p, t, g, s)
    try:
        expected = half_even(rational(Fraction(p), outcome, params))
    except ZeroDivisionError:
        with pytest.raises(MasteryError, match="impossible_observation"):
            bkt.update(Decimal(p), outcome, params)
    else:
        assert bkt.update(Decimal(p), outcome, params) == expected


@pytest.mark.parametrize(
    "value",
    [
        True,
        False,
        0.3,
        None,
        "NaN",
        "Infinity",
        "-Infinity",
        "-0.1",
        "1.0001",
        "0.0000000000000000001",
        Decimal("NaN"),
        Decimal("Infinity"),
    ],
)
def test_invalid_mastery_probabilities(value) -> None:
    with pytest.raises(MasteryError):
        probability(value)


def test_mastery_canonical_equivalent_configuration_and_immutability() -> None:
    a = Parameters(
        Decimal(".3000"), Decimal("1e-1"), Decimal("0.200000000"), Decimal("0.1000")
    )
    b = Parameters()
    assert a.config() == b.config()
    assert fingerprint(a.config()) == fingerprint(
        dict(reversed(list(b.config().items())))
    )
    assert decode_config(b.config()) == b
    assert decimal_text(Decimal("-0.000")) == "0"
    assert decimal_text(Decimal("1.00000")) == "1"
    assert canonical({"z": True, "a": [1, "0.3"]}) == '{"a":[1,"0.3"],"z":true}'
    with pytest.raises(FrozenInstanceError):
        a.__setattr__("slip", Decimal(".2"))
    bad = b.config() | {"lifecycle_state": "production"}
    with pytest.raises(MasteryError, match="config_invalid"):
        decode_config(bad)
    with pytest.raises(MasteryError, match="config_invalid"):
        decode_config(b.config() | {"parameter_schema_version": True})


def test_bkt_ambient_context_and_quantized_absorbing_boundary() -> None:
    params = Parameters()
    expected = bkt.update(Decimal(".3"), True, params)
    with localcontext() as ctx:
        ctx.prec = 3
        ctx.rounding = ROUND_DOWN
        ctx.traps[Inexact] = True
        assert bkt.update(Decimal(".3"), True, params) == expected
    assert bkt.replay((True,) * 1000, params) == Decimal(1)
    # Approved quantization can reach exactly 1. With nonzero slip it remains 1.
    assert bkt.update(Decimal(1), False, params) == Decimal(1)
    with pytest.raises(MasteryError, match="impossible_observation"):
        bkt.update(Decimal(1), False, Parameters(slip=Decimal(0)))
    with pytest.raises(MasteryError, match="observation_invalid"):
        bkt.update(Decimal(".3"), cast(bool, 1), params)


def _events(outcomes):
    user, skill, model = uuid4(), uuid4(), uuid4()
    params = Parameters()
    m = ModelRecord(
        model,
        "bkt",
        "synthetic-v1",
        params,
        fingerprint(params.config()),
        datetime.now(UTC),
    )
    provenance = Provenance(
        "a" * 64,
        1,
        ("understand",),
        "deterministic-v1",
        "deterministic-v1:" + "a" * 64,
        "1.000000",
        "1.000000",
        "independent",
        0,
    )
    events = tuple(
        EvidenceRecord(
            uuid4(),
            user,
            skill,
            uuid4(),
            uuid4(),
            uuid4(),
            correct,
            True,
            datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=i),
            datetime(2026, 1, 2, tzinfo=UTC),
            i + 1,
            provenance,
        )
        for i, correct in enumerate(outcomes)
    )
    return m, service._unknown(user, skill, model), events


@pytest.mark.parametrize(
    "subject,journey",
    [
        ("Python programming", (False, True, True, True)),
        ("Data structures and algorithms", (False, False, True, True, True)),
        ("Java programming", (True, False, True, True)),
        ("Full-stack web development", (True, True, False, True)),
        (
            "Mathematics and machine learning fundamentals",
            (False, True, False, True, True),
        ),
    ],
)
def test_synthetic_mastery_learning_journeys(subject, journey) -> None:
    model, unknown, events = _events(journey)
    full = service.calculate(events, model, unknown)
    previous = unknown
    for end in range(1, len(events) + 1):
        previous = service.calculate(events[:end], model, previous)
    assert previous == full
    assert full.probability == bkt.replay(journey, model.parameters)
    assert unknown.probability is None and unknown.evidence_count == 0
    assert full.evidence_count == full.distinct_items == len(journey)
    # A late event inserted before an already processed prefix forces reconstruction.
    late_first = service.calculate(events[1:], model, unknown)
    assert service.calculate(events, model, late_first) == full
    assisted = replace(
        events[0],
        independent=False,
        provenance=replace(events[0].provenance, hints_used=1),
    )
    included = (assisted, *events[1:])
    assert service.calculate(included, model, unknown).probability == bkt.replay(
        journey[1:], model.parameters
    )
    assert assisted.correct == events[0].correct
    assert evidence_fingerprint(included) == evidence_fingerprint(events[1:])


def test_mastery_order_scope_duplicates_and_bound() -> None:
    model, unknown, events = _events((True, False))
    equal = (events[0], replace(events[1], occurred_at=events[0].occurred_at))
    assert service.calculate(equal, model, unknown).last_evidence_id == events[1].id
    for invalid in (events[::-1], (events[0], events[0])):
        with pytest.raises(MasteryError, match="evidence_order_invalid"):
            service.calculate(invalid, model, unknown)
    with pytest.raises(MasteryError, match="evidence_scope_invalid"):
        service.calculate(events, model, replace(unknown, user_id=uuid4()))
    with pytest.raises(MasteryError, match="replay_limit"):
        service.calculate((events[0],) * (MAX_EVENTS + 1), model, unknown)


def test_mastery_parameter_versions_are_not_reinterpreted() -> None:
    model, unknown, events = _events((True, False, True))
    other = replace(
        model, id=uuid4(), parameters=Parameters(initial_mastery=Decimal(".6"))
    )
    with pytest.raises(MasteryError, match="evidence_scope_invalid"):
        service.calculate(events, other, unknown)
    original = service.calculate(events, model, unknown)
    rebuilt = service.calculate(events, other, replace(unknown, model_id=other.id))
    assert rebuilt.probability != original.probability
