"""FR-09/13/19, NFR-01/03/08: immutable, learner-safe mastery contracts."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Literal
from uuid import UUID

IMPLEMENTATION = "bkt-decimal-v1"
ATTRIBUTION = "single-skill-main-v1"
ELIGIBILITY = "independent-stable-item-v1"
MAX_EVENTS = 1000
MAX_BATCH = 100
MAX_REVISION = 9223372036854775807
LIMITATIONS = (
    "Synthetic uncalibrated BKT model output; not verified proficiency.",
    "Counts, diversity and recency are descriptive, not calibrated confidence.",
    "Single main question and one directly mapped skill only; no graph propagation.",
    "Assisted and other non-independent observations are excluded from BKT.",
)


class MasteryError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def identifier(value: object) -> None:
    if type(value) is not UUID:
        raise MasteryError("identifier_invalid")


def limit_value(value: int, maximum: int = MAX_BATCH) -> None:
    if type(value) is not int or not 1 <= value <= maximum:
        raise MasteryError("limit_invalid")


def timestamp(value: datetime) -> str:
    if type(value) is not datetime or value.tzinfo is None or value.utcoffset() is None:
        raise MasteryError("timestamp_invalid")
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def probability(value: object) -> Decimal:
    if type(value) not in (Decimal, str, int) or (
        type(value) is str and len(value) > 100
    ):
        raise MasteryError("probability_invalid")
    try:
        result = Decimal(value)  # type: ignore[arg-type]
    except (InvalidOperation, ValueError):
        raise MasteryError("probability_invalid") from None
    if not result.is_finite() or not 0 <= result <= 1:
        raise MasteryError("probability_invalid")
    # Count effective fractional places without the caller's Decimal context.
    digits = list(result.as_tuple().digits)
    exponent = result.as_tuple().exponent
    assert isinstance(exponent, int)
    while digits and digits[-1] == 0:
        digits.pop()
        exponent += 1
    if digits and exponent < -18:
        raise MasteryError("parameter_precision")
    return result


def decimal_text(value: Decimal) -> str:
    value = probability(value)
    if value == 0:
        return "0"
    result = format(value, "f")
    return result.rstrip("0").rstrip(".") if "." in result else result


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def fingerprint(value: object) -> str:
    return hashlib.sha256(canonical(value).encode("ascii")).hexdigest()


@dataclass(frozen=True, slots=True)
class Parameters:
    initial_mastery: Decimal = Decimal("0.30")
    transition: Decimal = Decimal("0.10")
    guess: Decimal = Decimal("0.20")
    slip: Decimal = Decimal("0.10")

    def __post_init__(self) -> None:
        for name in ("initial_mastery", "transition", "guess", "slip"):
            object.__setattr__(self, name, probability(getattr(self, name)))

    def config(self) -> dict[str, object]:
        return {
            "algorithm_id": "bkt",
            "implementation_version": IMPLEMENTATION,
            "parameter_schema_version": 1,
            "parameters": {
                n: decimal_text(getattr(self, n))
                for n in ("initial_mastery", "transition", "guess", "slip")
            },
            "numeric_policy": {
                "precision": 50,
                "rounding": "ROUND_HALF_EVEN",
                "probability_scale": 18,
            },
            "attribution_policy_version": ATTRIBUTION,
            "eligibility_policy_version": ELIGIBILITY,
            "lifecycle_state": "synthetic",
            "provenance": "explicit-synthetic-configuration",
        }


def decode_config(raw: dict[str, object]) -> Parameters:
    try:
        if type(raw.get("parameter_schema_version")) is not int:
            raise MasteryError("config_invalid")
        p = raw["parameters"]
        if not isinstance(p, dict) or set(p) != {
            "initial_mastery",
            "transition",
            "guess",
            "slip",
        }:
            raise MasteryError("config_invalid")
        parsed = Parameters(**p)
        if raw != parsed.config() or len(canonical(raw).encode()) > 8192:
            raise MasteryError("config_invalid")
        return parsed
    except (KeyError, TypeError, ValueError):
        raise MasteryError("config_invalid") from None


def version_name(value: str) -> None:
    if (
        type(value) is not str
        or re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,99}", value) is None
    ):
        raise MasteryError("model_version_invalid")


@dataclass(frozen=True, slots=True)
class ModelRecord:
    id: UUID
    family: str
    version: str
    parameters: Parameters
    config_fingerprint: str
    created_at: datetime
    algorithm_id: str = "bkt"
    implementation_version: str = IMPLEMENTATION
    parameter_schema_version: int = 1
    lifecycle_state: str = "synthetic"


@dataclass(frozen=True, slots=True)
class Provenance:
    content_fingerprint: str
    content_review_revision: int
    objective_codes: tuple[str, ...]
    scoring_algorithm_version: str
    grading_provenance: str
    earned_points: str
    max_points: str
    assessment_mode: str
    hints_used: int

    def encode(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "content_fingerprint": self.content_fingerprint,
            "content_review_revision": self.content_review_revision,
            "objective_codes": list(self.objective_codes),
            "scoring_algorithm_version": self.scoring_algorithm_version,
            "grading_provenance": self.grading_provenance,
            "earned_points": self.earned_points,
            "max_points": self.max_points,
            "assessment_mode": self.assessment_mode,
            "hints_used": self.hints_used,
            "attribution_policy_version": ATTRIBUTION,
            "eligibility_policy_version": ELIGIBILITY,
        }

    @classmethod
    def decode(cls, raw: dict) -> Provenance:
        return cls(
            raw["content_fingerprint"],
            raw["content_review_revision"],
            tuple(raw["objective_codes"]),
            raw["scoring_algorithm_version"],
            raw["grading_provenance"],
            raw["earned_points"],
            raw["max_points"],
            raw["assessment_mode"],
            raw["hints_used"],
        )


@dataclass(frozen=True, slots=True)
class EvidenceRecord:
    id: UUID
    user_id: UUID
    skill_id: UUID
    attempt_id: UUID
    content_version_id: UUID
    item_id: UUID
    correct: bool
    independent: bool
    occurred_at: datetime
    recorded_at: datetime
    event_seq: int
    provenance: Provenance
    question_id: str = "main"
    source_type: str = "assessment"
    evidence_schema_version: int = 1

    @property
    def source_id(self) -> UUID:
        return self.attempt_id

    @property
    def exclusion_reason(self) -> str | None:
        if self.independent:
            return None
        return "hint_assisted" if self.provenance.hints_used else "non_independent_mode"

    def token(self) -> dict[str, object]:
        return {
            "id": str(self.id),
            "correct": self.correct,
            "occurred_at": timestamp(self.occurred_at),
            "event_seq": self.event_seq,
            "provenance": self.provenance.encode(),
        }


def evidence_fingerprint(events: tuple[EvidenceRecord, ...]) -> str:
    return fingerprint([e.token() for e in events if e.independent])


@dataclass(frozen=True, slots=True)
class EstimateRecord:
    user_id: UUID
    skill_id: UUID
    model_id: UUID
    probability: Decimal | None
    evidence_count: int
    distinct_items: int
    last_event_seq: int
    last_evidence_id: UUID | None
    last_evidence_at: datetime | None
    evidence_fingerprint: str
    revision: int
    updated_at: datetime | None


@dataclass(frozen=True, slots=True)
class EvidencePage:
    items: tuple[EvidenceRecord, ...]
    next_cursor: tuple[datetime, int] | None


@dataclass(frozen=True, slots=True)
class MasterySummary:
    estimate: EstimateRecord
    model_prior: Decimal
    independent_count: int
    assisted_count: int
    other_excluded_count: int
    last_recorded_observation: datetime | None
    limitations: tuple[str, ...] = LIMITATIONS

    @property
    def status(
        self,
    ) -> Literal["observed", "unknown", "excluded_only", "pending_reconstruction"]:
        if self.estimate.evidence_count != self.independent_count:
            return "pending_reconstruction"
        if self.estimate.evidence_count:
            return "observed"
        return (
            "excluded_only"
            if self.assisted_count + self.other_excluded_count
            else "unknown"
        )


@dataclass(frozen=True, slots=True)
class EstimatePage:
    items: tuple[MasterySummary, ...]
    next_cursor: UUID | None


@dataclass(frozen=True, slots=True)
class ObservationChange:
    evidence_id: UUID
    correct: bool
    before: Decimal
    after: Decimal
    explanation: str


@dataclass(frozen=True, slots=True)
class Diagnostics:
    summary: MasterySummary
    changes: tuple[ObservationChange, ...]
    excluded: tuple[tuple[UUID, str], ...]


@dataclass(frozen=True, slots=True)
class Reconstruction:
    estimate: EstimateRecord
    observation_cutoff: datetime | None
    recording_cutoff: datetime | None
    view: str


@dataclass(frozen=True, slots=True)
class AdmissionResult:
    evidence: EvidenceRecord | None
    estimate: EstimateRecord | None
    reason: str | None
    replayed: bool = False


@dataclass(frozen=True, slots=True)
class SourceProof:
    """Internal application-to-intelligence port, also verified by SQL guards."""

    user_id: UUID
    skill_id: UUID
    attempt_id: UUID
    content_version_id: UUID
    item_id: UUID
    correct: bool
    independent: bool
    occurred_at: datetime
    provenance: Provenance
