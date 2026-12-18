"""FR-09/13/14: pure deterministic scoring engine, zero AI/DB/IO side effects.

Arithmetic uses exact Python Decimal quantized to 6 fractional places
(SCORE_QUANTUM = Decimal('0.000001')) with ROUND_HALF_EVEN. Persisted
question_keys.AnswerSpec maps strictly to exact or accepted-alternatives
rules without inventing partial-credit formulas, negative marking or
numerical tolerances.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from typing import Literal

from lockin_api.catalog.governance_contracts import AnswerSpec
from lockin_api.learning.assessment_contracts import (
    MAX_QUESTION_COUNT,
    AnswerInput,
    AssessmentError,
    MultipleChoiceInput,
    NumericalInput,
    QuestionOutcomeDTO,
    ShortAnswerInput,
    SingleChoiceInput,
    StructuredObjectiveInput,
    SubmissionEnvelope,
    TrueFalseInput,
    UnansweredInput,
)

SCORING_ALGORITHM_VERSION: Literal["deterministic-v1"] = "deterministic-v1"
SCORE_QUANTUM = Decimal("0.000001")
ZERO = Decimal("0.000000")
ONE = Decimal("1.000000")
MAX_WEIGHT = Decimal("999999.999999")
ROUNDING_MODE = ROUND_HALF_EVEN


def _valid_decimal(
    value: Decimal,
    *,
    allow_zero: bool,
    maximum: Decimal = MAX_WEIGHT,
    code: str = "scoring_config_invalid",
) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise AssessmentError(code)
    exponent = value.as_tuple().exponent
    if not isinstance(exponent, int) or exponent < -6:
        raise AssessmentError(code)
    low = ZERO if allow_zero else SCORE_QUANTUM
    if not low <= value <= maximum:
        raise AssessmentError(code)
    return value.quantize(SCORE_QUANTUM, rounding=ROUNDING_MODE)


def _valid_nonempty_str(value: str, code: str = "scoring_config_invalid") -> str:
    if type(value) is not str:
        raise AssessmentError(code)
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 500:
        raise AssessmentError(code)
    return cleaned


@dataclass(frozen=True, slots=True)
class SingleChoiceRule:
    question_id: str
    correct_options: tuple[str, ...]
    weight: Decimal
    declared_options: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        _valid_nonempty_str(self.question_id)
        object.__setattr__(self, "weight", _valid_decimal(self.weight, allow_zero=True))
        if not self.correct_options:
            raise AssessmentError("scoring_config_invalid")
        cleaned_correct = tuple(_valid_nonempty_str(v) for v in self.correct_options)
        if len(cleaned_correct) != len(set(cleaned_correct)):
            raise AssessmentError("duplicate_option_identifier")
        object.__setattr__(self, "correct_options", cleaned_correct)
        if self.declared_options is not None:
            cleaned_opts = tuple(_valid_nonempty_str(v) for v in self.declared_options)
            if len(cleaned_opts) != len(set(cleaned_opts)) or not cleaned_opts:
                raise AssessmentError("duplicate_option_identifier")
            if not set(cleaned_correct) <= set(cleaned_opts):
                raise AssessmentError("scoring_config_invalid")
            object.__setattr__(self, "declared_options", cleaned_opts)


@dataclass(frozen=True, slots=True)
class MultipleChoiceRule:
    question_id: str
    correct_options: frozenset[str]
    weight: Decimal
    declared_options: frozenset[str] | None = None
    partial_credit_table: tuple[tuple[frozenset[str], Decimal], ...] | None = None

    def __post_init__(self) -> None:
        _valid_nonempty_str(self.question_id)
        w = _valid_decimal(self.weight, allow_zero=True)
        object.__setattr__(self, "weight", w)
        if not self.correct_options:
            raise AssessmentError("scoring_config_invalid")
        cleaned_correct = frozenset(
            _valid_nonempty_str(v) for v in self.correct_options
        )
        object.__setattr__(self, "correct_options", cleaned_correct)
        if self.declared_options is not None:
            cleaned_opts = frozenset(
                _valid_nonempty_str(v) for v in self.declared_options
            )
            if not cleaned_opts or not cleaned_correct <= cleaned_opts:
                raise AssessmentError("scoring_config_invalid")
            object.__setattr__(self, "declared_options", cleaned_opts)
        if self.partial_credit_table is not None:
            seen_sets: set[frozenset[str]] = set()
            normalized_entries: list[tuple[frozenset[str], Decimal]] = []
            for subset, award in self.partial_credit_table:
                if not subset:
                    raise AssessmentError("scoring_config_invalid")
                key_set = frozenset(_valid_nonempty_str(v) for v in subset)
                if key_set in seen_sets:
                    raise AssessmentError("scoring_config_invalid")
                if (
                    self.declared_options is not None
                    and not key_set <= self.declared_options
                ):
                    raise AssessmentError("scoring_config_invalid")
                seen_sets.add(key_set)
                award_q = _valid_decimal(award, allow_zero=True, maximum=w)
                normalized_entries.append((key_set, award_q))
            object.__setattr__(self, "partial_credit_table", tuple(normalized_entries))


@dataclass(frozen=True, slots=True)
class TrueFalseRule:
    question_id: str
    correct_value: bool
    weight: Decimal

    def __post_init__(self) -> None:
        _valid_nonempty_str(self.question_id)
        if type(self.correct_value) is not bool:
            raise AssessmentError("scoring_config_invalid")
        object.__setattr__(self, "weight", _valid_decimal(self.weight, allow_zero=True))


@dataclass(frozen=True, slots=True)
class NumericalRule:
    question_id: str
    correct_value: Decimal
    weight: Decimal
    abs_tolerance: Decimal | None = None
    rel_tolerance: Decimal | None = None

    def __post_init__(self) -> None:
        _valid_nonempty_str(self.question_id)
        if (
            type(self.correct_value) is bool
            or not isinstance(self.correct_value, Decimal)
            or not self.correct_value.is_finite()
        ):
            raise AssessmentError("scoring_config_invalid")
        object.__setattr__(self, "weight", _valid_decimal(self.weight, allow_zero=True))
        if self.abs_tolerance is not None and (
            type(self.abs_tolerance) is bool
            or not isinstance(self.abs_tolerance, Decimal)
            or not self.abs_tolerance.is_finite()
            or self.abs_tolerance < Decimal(0)
        ):
            raise AssessmentError("scoring_config_invalid")
        if self.rel_tolerance is not None and (
            type(self.rel_tolerance) is bool
            or not isinstance(self.rel_tolerance, Decimal)
            or not self.rel_tolerance.is_finite()
            or self.rel_tolerance < Decimal(0)
        ):
            raise AssessmentError("scoring_config_invalid")


@dataclass(frozen=True, slots=True)
class ShortAnswerRule:
    question_id: str
    correct_answers: tuple[str, ...]
    weight: Decimal
    accepted_alternatives: tuple[str, ...] = ()
    allow_alternatives: bool = False

    def __post_init__(self) -> None:
        _valid_nonempty_str(self.question_id)
        object.__setattr__(self, "weight", _valid_decimal(self.weight, allow_zero=True))
        if not self.correct_answers:
            raise AssessmentError("scoring_config_invalid")
        c = tuple(_valid_nonempty_str(v) for v in self.correct_answers)
        a = tuple(_valid_nonempty_str(v) for v in self.accepted_alternatives)
        if len(set(c) | set(a)) != len(c) + len(a):
            raise AssessmentError("scoring_config_invalid")
        object.__setattr__(self, "correct_answers", c)
        object.__setattr__(self, "accepted_alternatives", a)


@dataclass(frozen=True, slots=True)
class StructuredObjectiveRule:
    question_id: str
    expected_fields: dict[str, str]
    weight: Decimal

    def __post_init__(self) -> None:
        _valid_nonempty_str(self.question_id)
        object.__setattr__(self, "weight", _valid_decimal(self.weight, allow_zero=True))
        if not self.expected_fields:
            raise AssessmentError("scoring_config_invalid")
        cleaned = {
            _valid_nonempty_str(k): _valid_nonempty_str(v)
            for k, v in sorted(self.expected_fields.items())
        }
        object.__setattr__(self, "expected_fields", cleaned)


QuestionRule = (
    SingleChoiceRule
    | MultipleChoiceRule
    | TrueFalseRule
    | NumericalRule
    | ShortAnswerRule
    | StructuredObjectiveRule
)


@dataclass(frozen=True, slots=True)
class ScoreSummary:
    algorithm_version: Literal["deterministic-v1"]
    question_outcomes: tuple[QuestionOutcomeDTO, ...]
    earned_points: Decimal
    max_points: Decimal
    normalized_score: Decimal | None
    unanswered_count: int
    correct_count: int
    question_count: int


def _score_question(
    rule: QuestionRule, submitted: AnswerInput | None
) -> QuestionOutcomeDTO:
    qid = rule.question_id
    weight = rule.weight
    if submitted is None or isinstance(submitted, UnansweredInput):
        return QuestionOutcomeDTO(
            question_id=qid,
            answer_type="unanswered",
            is_correct=False,
            unanswered=True,
            earned_points=ZERO,
            max_points=weight,
        )

    if isinstance(rule, SingleChoiceRule):
        if not isinstance(submitted, SingleChoiceInput):
            raise AssessmentError("answer_type_mismatch")
        if (
            rule.declared_options is not None
            and submitted.value not in rule.declared_options
        ):
            raise AssessmentError("option_invalid")
        ok = submitted.value in rule.correct_options
        return QuestionOutcomeDTO(
            question_id=qid,
            answer_type="single_choice",
            is_correct=ok,
            unanswered=False,
            earned_points=weight if ok else ZERO,
            max_points=weight,
        )

    if isinstance(rule, MultipleChoiceRule):
        if not isinstance(submitted, MultipleChoiceInput):
            raise AssessmentError("answer_type_mismatch")
        selected = frozenset(submitted.values)
        if rule.declared_options is not None and not selected <= rule.declared_options:
            raise AssessmentError("option_invalid")
        if selected == rule.correct_options:
            earned = weight
            ok = True
        elif rule.partial_credit_table is not None:
            earned = ZERO
            for candidate, award in rule.partial_credit_table:
                if selected == candidate:
                    earned = min(award, weight)
                    break
            ok = False
        else:
            earned = ZERO
            ok = False
        return QuestionOutcomeDTO(
            question_id=qid,
            answer_type="multiple_choice",
            is_correct=ok,
            unanswered=False,
            earned_points=earned,
            max_points=weight,
        )

    if isinstance(rule, TrueFalseRule):
        if not isinstance(submitted, TrueFalseInput):
            raise AssessmentError("answer_type_mismatch")
        ok = submitted.value is rule.correct_value
        return QuestionOutcomeDTO(
            question_id=qid,
            answer_type="true_false",
            is_correct=ok,
            unanswered=False,
            earned_points=weight if ok else ZERO,
            max_points=weight,
        )

    if isinstance(rule, NumericalRule):
        if not isinstance(submitted, NumericalInput):
            raise AssessmentError("answer_type_mismatch")
        val = Decimal(submitted.value)
        if rule.abs_tolerance is None and rule.rel_tolerance is None:
            ok = val == rule.correct_value
        else:
            diff = abs(val - rule.correct_value)
            abs_lim = (
                rule.abs_tolerance if rule.abs_tolerance is not None else Decimal(0)
            )
            rel_lim = (
                rule.rel_tolerance * abs(rule.correct_value)
                if rule.rel_tolerance is not None
                else Decimal(0)
            )
            ok = diff <= max(abs_lim, rel_lim)
        return QuestionOutcomeDTO(
            question_id=qid,
            answer_type="numerical",
            is_correct=ok,
            unanswered=False,
            earned_points=weight if ok else ZERO,
            max_points=weight,
        )

    if isinstance(rule, ShortAnswerRule):
        if not isinstance(submitted, ShortAnswerInput):
            raise AssessmentError("answer_type_mismatch")
        ok = submitted.value in rule.correct_answers or (
            rule.allow_alternatives and submitted.value in rule.accepted_alternatives
        )
        return QuestionOutcomeDTO(
            question_id=qid,
            answer_type="short_answer",
            is_correct=ok,
            unanswered=False,
            earned_points=weight if ok else ZERO,
            max_points=weight,
        )

    if isinstance(rule, StructuredObjectiveRule):
        if not isinstance(submitted, StructuredObjectiveInput):
            raise AssessmentError("answer_type_mismatch")
        ok = submitted.fields == rule.expected_fields
        return QuestionOutcomeDTO(
            question_id=qid,
            answer_type="structured_objective",
            is_correct=ok,
            unanswered=False,
            earned_points=weight if ok else ZERO,
            max_points=weight,
        )

    raise AssessmentError("scoring_rule_unsupported")


def score_assessment(
    rules: tuple[QuestionRule, ...], submission: SubmissionEnvelope
) -> ScoreSummary:
    if len(rules) > MAX_QUESTION_COUNT:
        raise AssessmentError("question_limit")
    if type(submission) is not SubmissionEnvelope:
        raise AssessmentError("answer_malformed")
    by_id: dict[str, QuestionRule] = {}
    for rule in rules:
        if rule.question_id in by_id:
            raise AssessmentError("duplicate_question_identifier")
        by_id[rule.question_id] = rule
    unknown = set(submission.answers) - set(by_id)
    if unknown:
        raise AssessmentError("unknown_question")

    outcomes: list[QuestionOutcomeDTO] = []
    earned_sum = ZERO
    max_sum = ZERO
    unanswered_count = 0
    correct_count = 0

    for rule in rules:
        outcome = _score_question(rule, submission.answers.get(rule.question_id))
        if outcome.earned_points > outcome.max_points or outcome.earned_points < ZERO:
            raise AssessmentError("scoring_bounds_violation")
        outcomes.append(outcome)
        earned_sum += outcome.earned_points
        max_sum += outcome.max_points
        if outcome.unanswered:
            unanswered_count += 1
        if outcome.is_correct:
            correct_count += 1

    earned_q = min(
        earned_sum.quantize(SCORE_QUANTUM, rounding=ROUNDING_MODE),
        max_sum.quantize(SCORE_QUANTUM, rounding=ROUNDING_MODE),
    )
    max_q = max_sum.quantize(SCORE_QUANTUM, rounding=ROUNDING_MODE)
    normalized = (
        (earned_q / max_q).quantize(SCORE_QUANTUM, rounding=ROUNDING_MODE)
        if max_q > Decimal(0)
        else None
    )
    if normalized is not None and normalized > ONE:
        normalized = ONE

    return ScoreSummary(
        algorithm_version=SCORING_ALGORITHM_VERSION,
        question_outcomes=tuple(outcomes),
        earned_points=earned_q,
        max_points=max_q,
        normalized_score=normalized,
        unanswered_count=unanswered_count,
        correct_count=correct_count,
        question_count=len(rules),
    )


def rule_from_answer_spec(spec: AnswerSpec, answer: AnswerInput | None) -> QuestionRule:
    """Adapt persisted QuestionKey AnswerSpec strictly without inventing fields."""
    if type(spec) is not AnswerSpec:
        raise AssessmentError("scoring_spec_unsupported")
    if answer is None or isinstance(answer, (UnansweredInput, ShortAnswerInput)):
        return ShortAnswerRule(
            question_id=spec.question_id,
            correct_answers=spec.correct_answers,
            accepted_alternatives=spec.accepted_alternatives,
            allow_alternatives=(spec.grading_mode == "alternatives"),
            weight=spec.weight,
        )
    if isinstance(answer, SingleChoiceInput):
        if (
            spec.grading_mode != "exact"
            or spec.accepted_alternatives
            or len(spec.correct_answers) != 1
        ):
            raise AssessmentError("answer_type_incompatible")
        return SingleChoiceRule(
            question_id=spec.question_id,
            correct_options=spec.correct_answers,
            weight=spec.weight,
        )
    if isinstance(answer, MultipleChoiceInput):
        if spec.grading_mode != "exact" or spec.accepted_alternatives:
            raise AssessmentError("answer_type_incompatible")
        return MultipleChoiceRule(
            question_id=spec.question_id,
            correct_options=frozenset(spec.correct_answers),
            weight=spec.weight,
            partial_credit_table=None,
        )
    if isinstance(answer, TrueFalseInput):
        if (
            spec.grading_mode != "exact"
            or spec.accepted_alternatives
            or len(spec.correct_answers) != 1
            or spec.correct_answers[0] not in {"true", "false"}
        ):
            raise AssessmentError("answer_type_incompatible")
        return TrueFalseRule(
            question_id=spec.question_id,
            correct_value=(spec.correct_answers[0] == "true"),
            weight=spec.weight,
        )
    if isinstance(answer, NumericalInput):
        if (
            spec.grading_mode != "exact"
            or spec.accepted_alternatives
            or len(spec.correct_answers) != 1
        ):
            raise AssessmentError("answer_type_incompatible")
        try:
            target = Decimal(spec.correct_answers[0])
        except InvalidOperation:
            raise AssessmentError("answer_type_incompatible") from None
        if not target.is_finite():
            raise AssessmentError("answer_type_incompatible")
        return NumericalRule(
            question_id=spec.question_id,
            correct_value=target,
            weight=spec.weight,
            abs_tolerance=None,
            rel_tolerance=None,
        )
    if isinstance(answer, StructuredObjectiveInput):
        if (
            spec.grading_mode != "exact"
            or spec.accepted_alternatives
            or len(spec.correct_answers) != 1
        ):
            raise AssessmentError("answer_type_incompatible")
        try:
            raw_obj = json.loads(spec.correct_answers[0])
        except ValueError:
            raise AssessmentError("answer_type_incompatible") from None
        if (
            not isinstance(raw_obj, dict)
            or not raw_obj
            or any(type(k) is not str or type(v) is not str for k, v in raw_obj.items())
        ):
            raise AssessmentError("answer_type_incompatible")
        return StructuredObjectiveRule(
            question_id=spec.question_id,
            expected_fields=raw_obj,
            weight=spec.weight,
        )
    raise AssessmentError("answer_type_unsupported")


def validate_submission_against_spec(
    spec: AnswerSpec, submission: SubmissionEnvelope
) -> None:
    """Validate submission shape/compatibility against a quiz AnswerSpec without grading."""
    unknown = set(submission.answers) - {spec.question_id}
    if unknown:
        raise AssessmentError("unknown_question")
    rule_from_answer_spec(spec, submission.answers.get(spec.question_id))
