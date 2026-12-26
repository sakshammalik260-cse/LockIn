"""FR-19: approved source attainment formula and two separate coverage metrics.

Attainment on assessed skills is not overall career readiness.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from fractions import Fraction
from typing import Literal
from uuid import UUID

from lockin_api.catalog.roles import MAX_REQUIREMENTS
from lockin_api.intelligence.contracts import (
    MasteryError,
    fingerprint,
    identifier,
    probability,
)

ALGORITHM = "assessed-attainment-v1"
POLICY = "readiness-policy-synthetic-v1"
MIN_COVERAGE_PERCENT = Decimal(30)
MIN_ASSESSED_SKILLS = 3
_QUANTUM = Decimal("0.01")
_MIN_VALUE = Decimal("0.000001")
_MAX_WEIGHT = Decimal("999999.999999")

Reason = Literal[
    "role_below_minimum_mandatory_skills",
    "insufficient_assessed_skills",
    "insufficient_evidence_coverage",
    "evidence_pending_reconstruction",
]


def policy_config() -> dict[str, object]:
    """Immutable synthetic policy. A changed value requires a new version."""
    return {
        "schema_version": 1,
        "algorithm": ALGORITHM,
        "policy": POLICY,
        "scope": "mandatory-requirements",
        "minimum_evidence_coverage_percent": str(MIN_COVERAGE_PERCENT),
        "minimum_assessed_skills": MIN_ASSESSED_SKILLS,
        "numeric_policy": {
            "intermediate": "exact-rational",
            "rounding": "ROUND_HALF_EVEN",
            "percent_scale": 2,
        },
        "lifecycle": "synthetic-uncalibrated",
    }


POLICY_FINGERPRINT = fingerprint(policy_config())


@dataclass(frozen=True, slots=True)
class MandatorySkill:
    """``mastery`` is an eligible observed estimate, or None. Never a model prior."""

    skill_id: UUID
    weight: Decimal
    target: Decimal
    mastery: Decimal | None
    pending: bool = False


@dataclass(frozen=True, slots=True)
class AssessedAttainment:
    label: Literal["Attainment on assessed skills"]
    status: Literal["available", "unavailable"]
    percent: Decimal | None
    reasons: tuple[Reason, ...]


@dataclass(frozen=True, slots=True)
class Assessment:
    """The three metrics and their context travel together; none is exposed alone."""

    algorithm_version: str
    policy_version: str
    policy_fingerprint: str
    mandatory_total_count: int
    mandatory_assessed_count: int
    mandatory_verified_count: int
    mandatory_below_target_count: int
    mandatory_unassessed_count: int
    total_weight: Decimal
    assessed_weight: Decimal
    verified_weight: Decimal
    evidence_coverage_percent: Decimal
    verified_target_coverage_percent: Decimal
    assessed_attainment: AssessedAttainment


def _bounded(value: object, maximum: Decimal, code: str) -> Decimal:
    if (
        type(value) is not Decimal
        or not value.is_finite()
        or not _MIN_VALUE <= value <= maximum
    ):
        raise MasteryError(code)
    return value


def percent(ratio: Fraction) -> Decimal:
    """100 * ratio, rounded once, half-even, to two places."""
    if not 0 <= ratio <= 1:
        raise MasteryError("ratio_invalid")
    scaled = round(ratio * 10000)  # Fraction rounding is exact and half-even.
    with localcontext() as context:
        context.prec = 28
        return (Decimal(scaled) / 100).quantize(_QUANTUM, ROUND_HALF_EVEN)


def _decimal(value: Fraction) -> Decimal:
    """Exact for sums of six-place weights."""
    with localcontext() as context:
        context.prec = 28
        return Decimal(int(value * 1000000)) / 1000000


def assess(skills: tuple[MandatorySkill, ...]) -> Assessment:
    """Exact rational evaluation; p / t may have no finite decimal expansion.

    attainment = sum(w * min(p / t, 1) for assessed) / sum(w for assessed)
    """
    if not 1 <= len(skills) <= MAX_REQUIREMENTS:
        raise MasteryError("requirement_count_invalid")
    if len({s.skill_id for s in skills}) != len(skills):
        raise MasteryError("duplicate_skill")
    total = assessed = verified = attained = Fraction(0)
    assessed_count = verified_count = pending = 0
    for skill in skills:
        identifier(skill.skill_id)
        weight = Fraction(_bounded(skill.weight, _MAX_WEIGHT, "weight_invalid"))
        target = Fraction(_bounded(skill.target, Decimal(1), "target_invalid"))
        if weight * 1000000 % 1:
            raise MasteryError("weight_invalid")
        total += weight
        pending += skill.pending
        if skill.mastery is None:
            continue
        if type(skill.mastery) is not Decimal or skill.pending:
            raise MasteryError("mastery_invalid")
        observed = Fraction(probability(skill.mastery))
        assessed += weight
        assessed_count += 1
        attained += weight * min(observed / target, Fraction(1))
        if observed >= target:
            verified += weight
            verified_count += 1
    reasons: list[Reason] = []
    if len(skills) < MIN_ASSESSED_SKILLS:
        reasons.append("role_below_minimum_mandatory_skills")
    elif assessed_count < MIN_ASSESSED_SKILLS:
        reasons.append("insufficient_assessed_skills")
    # Compared exactly, before any rounding; equality satisfies the condition.
    if assessed * 100 < Fraction(MIN_COVERAGE_PERCENT) * total:
        reasons.append("insufficient_evidence_coverage")
    if pending:
        reasons.append("evidence_pending_reconstruction")
    return Assessment(
        ALGORITHM,
        POLICY,
        POLICY_FINGERPRINT,
        len(skills),
        assessed_count,
        verified_count,
        assessed_count - verified_count,
        len(skills) - assessed_count,
        _decimal(total),
        _decimal(assessed),
        _decimal(verified),
        percent(assessed / total),
        percent(verified / total),
        AssessedAttainment(
            "Attainment on assessed skills",
            "unavailable" if reasons else "available",
            None if reasons else percent(attained / assessed),
            tuple(reasons),
        ),
    )
