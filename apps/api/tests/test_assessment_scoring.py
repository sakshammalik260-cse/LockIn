"""FR-08/09/13/14: pure deterministic scoring, contracts and boundary unit tests."""

from __future__ import annotations

from dataclasses import fields
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from lockin_api.application.workflows import assessment_engine
from lockin_api.catalog.governance_contracts import AnswerSpec, validate_scoring_spec
from lockin_api.learning.assessment_contracts import (
    MAX_ANSWER_BYTES,
    AssessmentError,
    AttemptRecord,
    AttemptResultRecord,
    CodeRunRecord,
    FeedbackRecord,
    GradingResultEnvelope,
    MasteryHandoffRecord,
    SubmissionEnvelope,
    decode_submission,
    encode_submission,
    parse_answer_input,
    validate_source_metadata,
)
from lockin_api.learning.progress_contracts import LearningError
from lockin_api.learning.scoring import (
    SCORING_ALGORITHM_VERSION,
    MultipleChoiceRule,
    NumericalRule,
    ShortAnswerRule,
    SingleChoiceRule,
    StructuredObjectiveRule,
    TrueFalseRule,
    rule_from_answer_spec,
    score_assessment,
    validate_submission_against_spec,
)

from .assessment_fixtures import synthetic_domain_fixtures


def _sub(answers: dict[str, dict[str, Any]]) -> SubmissionEnvelope:
    return SubmissionEnvelope(
        schema_version=1,
        answers={k: parse_answer_input(v) for k, v in answers.items()},
    )


def test_deterministic_scoring_all_question_types_and_rounding() -> None:
    rules = (
        SingleChoiceRule(
            question_id="q_sc",
            correct_options=("B",),
            declared_options=("A", "B", "C"),
            weight=Decimal("1.000000"),
        ),
        MultipleChoiceRule(
            question_id="q_mc",
            correct_options=frozenset({"A", "C"}),
            declared_options=frozenset({"A", "B", "C"}),
            weight=Decimal("2.000000"),
        ),
        TrueFalseRule(
            question_id="q_tf", correct_value=True, weight=Decimal("1.000000")
        ),
        NumericalRule(
            question_id="q_num_exact",
            correct_value=Decimal("2.5"),
            weight=Decimal("1.000000"),
        ),
        ShortAnswerRule(
            question_id="q_short",
            correct_answers=("O(log n)",),
            accepted_alternatives=("logarithmic",),
            allow_alternatives=True,
            weight=Decimal("2.000000"),
        ),
        StructuredObjectiveRule(
            question_id="q_struct",
            expected_fields={"complexity": "O(n)", "stable": "yes"},
            weight=Decimal("2.000000"),
        ),
    )
    sub = _sub(
        {
            "q_sc": {"answer_type": "single_choice", "value": "B"},
            "q_mc": {"answer_type": "multiple_choice", "values": ["C", "A"]},
            "q_tf": {"answer_type": "true_false", "value": True},
            "q_num_exact": {"answer_type": "numerical", "value": "2.50"},
            "q_short": {"answer_type": "short_answer", "value": " logarithmic "},
            "q_struct": {
                "answer_type": "structured_objective",
                "fields": {"stable": "yes", "complexity": " O(n) "},
            },
        }
    )
    first = score_assessment(rules, sub)
    second = score_assessment(rules, sub)
    assert first == second
    assert first.algorithm_version == SCORING_ALGORITHM_VERSION
    assert first.earned_points == Decimal("9.000000")
    assert first.max_points == Decimal("9.000000")
    assert first.normalized_score == Decimal("1.000000")
    assert first.unanswered_count == 0
    assert first.correct_count == 6


def test_weighted_rounding_partial_credit_and_numerical_tolerances() -> None:
    rules = (
        MultipleChoiceRule(
            question_id="mc_exact_only",
            correct_options=frozenset({"A", "B"}),
            weight=Decimal("2.000000"),
        ),
        MultipleChoiceRule(
            question_id="mc_explicit_partial",
            correct_options=frozenset({"A", "B"}),
            declared_options=frozenset({"A", "B", "C"}),
            partial_credit_table=((frozenset({"A"}), Decimal("1.000000")),),
            weight=Decimal("2.000000"),
        ),
        NumericalRule(
            question_id="num_abs",
            correct_value=Decimal("10.00"),
            abs_tolerance=Decimal("0.05"),
            weight=Decimal("1.000000"),
        ),
        NumericalRule(
            question_id="num_rel",
            correct_value=Decimal("100.0"),
            rel_tolerance=Decimal("0.02"),
            weight=Decimal("2.000000"),
        ),
    )
    sub = _sub(
        {
            "mc_exact_only": {"answer_type": "multiple_choice", "values": ["A"]},
            "mc_explicit_partial": {"answer_type": "multiple_choice", "values": ["A"]},
            "num_abs": {"answer_type": "numerical", "value": "10.05"},
            "num_rel": {"answer_type": "numerical", "value": "102.0"},
        }
    )
    summary = score_assessment(rules, sub)
    outcomes = {o.question_id: o for o in summary.question_outcomes}
    assert outcomes["mc_exact_only"].earned_points == Decimal("0.000000")
    assert outcomes["mc_explicit_partial"].earned_points == Decimal("1.000000")
    assert not outcomes["mc_explicit_partial"].is_correct
    assert outcomes["num_abs"].is_correct
    assert outcomes["num_rel"].is_correct
    assert summary.earned_points == Decimal("4.000000")
    assert summary.max_points == Decimal("7.000000")
    # 4 / 7 = 0.5714285714... -> ROUND_HALF_EVEN 0.571429
    assert summary.normalized_score == Decimal("0.571429")

    outside = _sub(
        {
            "num_abs": {"answer_type": "numerical", "value": "10.050001"},
            "num_rel": {"answer_type": "numerical", "value": "102.0001"},
        }
    )
    summary_outside = score_assessment(rules, outside)
    assert summary_outside.earned_points == Decimal("0.000000")
    assert summary_outside.unanswered_count == 2


def test_zero_point_and_empty_assessments_and_unanswered_handling() -> None:
    empty_summary = score_assessment((), _sub({}))
    assert empty_summary.max_points == Decimal("0.000000")
    assert empty_summary.earned_points == Decimal("0.000000")
    assert empty_summary.normalized_score is None
    assert empty_summary.question_count == 0

    zero_rules = (
        TrueFalseRule(question_id="q0", correct_value=True, weight=Decimal(0)),
    )
    zero_summary = score_assessment(
        zero_rules, _sub({"q0": {"answer_type": "unanswered"}})
    )
    assert zero_summary.max_points == Decimal("0.000000")
    assert zero_summary.earned_points == Decimal("0.000000")
    assert zero_summary.normalized_score is None
    assert zero_summary.unanswered_count == 1


@pytest.mark.parametrize(
    "bad_answer",
    [
        {"answer_type": "unknown_kind", "value": "x"},
        {"answer_type": "single_choice", "value": "   "},
        {"answer_type": "multiple_choice", "values": []},
        {"answer_type": "multiple_choice", "values": ["A", "A"]},
        {"answer_type": "true_false", "value": "true"},
        {"answer_type": "true_false", "value": 1},
        {"answer_type": "numerical", "value": True},
        {"answer_type": "numerical", "value": 1.5},
        {"answer_type": "numerical", "value": "NaN"},
        {"answer_type": "numerical", "value": "Infinity"},
        {"answer_type": "numerical", "value": "-Infinity"},
        {"answer_type": "short_answer", "value": ""},
        {"answer_type": "structured_objective", "fields": {}},
    ],
)
def test_malformed_answers_rejected(bad_answer: dict[str, Any]) -> None:
    with pytest.raises(AssessmentError):
        parse_answer_input(bad_answer)


def test_unknown_question_mismatch_and_invalid_scoring_configs_rejected() -> None:
    rule = SingleChoiceRule(
        question_id="main",
        correct_options=("A",),
        declared_options=("A", "B"),
        weight=Decimal(1),
    )
    with pytest.raises(AssessmentError, match="unknown_question"):
        score_assessment(
            (rule,), _sub({"extra": {"answer_type": "single_choice", "value": "A"}})
        )
    with pytest.raises(AssessmentError, match="answer_type_mismatch"):
        score_assessment(
            (rule,), _sub({"main": {"answer_type": "true_false", "value": True}})
        )
    with pytest.raises(AssessmentError, match="option_invalid"):
        score_assessment(
            (rule,), _sub({"main": {"answer_type": "single_choice", "value": "Z"}})
        )

    for factory in (
        lambda: TrueFalseRule(question_id="q", correct_value=True, weight=Decimal(-1)),
        lambda: TrueFalseRule(
            question_id="q", correct_value=True, weight=Decimal("NaN")
        ),
        lambda: TrueFalseRule(
            question_id="q", correct_value=True, weight=Decimal("Infinity")
        ),
        lambda: TrueFalseRule(
            question_id="q", correct_value=True, weight=Decimal("0.0000001")
        ),
        lambda: NumericalRule(
            question_id="q",
            correct_value=Decimal(1),
            weight=Decimal(1),
            abs_tolerance=Decimal("-0.1"),
        ),
        lambda: MultipleChoiceRule(
            question_id="q",
            correct_options=frozenset({"A"}),
            weight=Decimal(1),
            partial_credit_table=((frozenset({"A"}), Decimal("1.5")),),
        ),
        lambda: SingleChoiceRule(
            question_id="q",
            correct_options=("A", "A"),
            weight=Decimal(1),
        ),
    ):
        with pytest.raises(AssessmentError):
            factory()

    with pytest.raises(AssessmentError, match="duplicate_question_identifier"):
        score_assessment((rule, rule), _sub({}))


def test_persisted_answer_spec_adapter_and_strict_contracts() -> None:
    exact_tf_spec = validate_scoring_spec(
        {
            "schema_version": 1,
            "kind": "answers",
            "question_id": "main",
            "correct_answers": ["true"],
            "accepted_alternatives": [],
            "weight": "1.000000",
            "rubric_refs": [],
            "explanation": "Synthetic TF explanation.",
            "grading_mode": "exact",
        }
    )
    alt_text_spec = validate_scoring_spec(
        {
            "schema_version": 1,
            "kind": "answers",
            "question_id": "main",
            "correct_answers": ["tuple"],
            "accepted_alternatives": ["Python tuple"],
            "weight": "2.000000",
            "rubric_refs": [],
            "explanation": "Synthetic alternatives explanation.",
            "grading_mode": "alternatives",
        }
    )
    validate_submission_against_spec(
        exact_tf_spec,  # type: ignore[arg-type]
        _sub({"main": {"answer_type": "true_false", "value": True}}),
    )
    # No invented tolerance or alternatives on exact TF spec:
    with pytest.raises(AssessmentError, match="answer_type_incompatible"):
        rule_from_answer_spec(
            alt_text_spec,  # type: ignore[arg-type]
            parse_answer_input({"answer_type": "single_choice", "value": "tuple"}),
        )
    with pytest.raises(AssessmentError, match="answer_type_incompatible"):
        rule_from_answer_spec(
            alt_text_spec,  # type: ignore[arg-type]
            parse_answer_input({"answer_type": "true_false", "value": True}),
        )
    # RubricSpec (project/interview) cannot grade as deterministic quiz AnswerSpec:
    rubric = validate_scoring_spec(
        {
            "schema_version": 1,
            "kind": "rubric",
            "criteria": [{"target_id": "t1", "description": "d", "weight": "1"}],
            "explanation": "e",
        }
    )
    with pytest.raises(AssessmentError, match="scoring_spec_unsupported"):
        rule_from_answer_spec(rubric, None)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "fixture", synthetic_domain_fixtures(), ids=lambda f: f.domain_name
)
def test_synthetic_five_assessment_domains(fixture) -> None:
    spec = validate_scoring_spec(fixture.scoring_spec)
    assert isinstance(spec, AnswerSpec)
    correct_sub = _sub({"main": fixture.correct_answer})
    wrong_sub = _sub({"main": fixture.wrong_answer})

    res_ok = score_assessment(
        (rule_from_answer_spec(spec, correct_sub.answers["main"]),),
        correct_sub,
    )
    res_bad = score_assessment(
        (rule_from_answer_spec(spec, wrong_sub.answers["main"]),),
        wrong_sub,
    )
    assert res_ok.earned_points == spec.weight
    assert res_ok.normalized_score == Decimal("1.000000")
    assert res_bad.earned_points == Decimal("0.000000")
    assert res_bad.normalized_score == Decimal("0.000000")

    pure_full = score_assessment(fixture.pure_rules, _sub(fixture.pure_full_answers))
    pure_part = score_assessment(fixture.pure_rules, _sub(fixture.pure_partial_answers))
    assert pure_full.normalized_score == Decimal("1.000000")
    assert Decimal("0.000000") < pure_part.earned_points < pure_part.max_points


def test_submission_encoding_size_limit_and_immutable_dtos() -> None:
    oversized = _sub(
        {
            f"q{i}": {
                "answer_type": "structured_objective",
                "fields": {f"f{j}": "x" * 120 for j in range(12)},
            }
            for i in range(60)
        }
    )
    with pytest.raises(AssessmentError, match="answer_size_limit"):
        encode_submission(oversized)

    valid = _sub({"main": {"answer_type": "short_answer", "value": "tuple"}})
    encoded = encode_submission(valid)
    assert len(str(encoded)) < MAX_ANSWER_BYTES
    assert decode_submission(encoded) == valid

    with pytest.raises(AssessmentError, match="code_language_unsupported"):
        validate_source_metadata(
            language="rust",
            mode="submit",
            source_key="runs/k.py",
            source_sha256="a" * 64,
            source_bytes=12,
        )
    with pytest.raises(AssessmentError, match="source_bytes_invalid"):
        validate_source_metadata(
            language="python",
            mode="submit",
            source_key="runs/k.py",
            source_sha256="a" * 64,
            source_bytes=65537,
        )


def test_learner_safe_dtos_exclude_private_material() -> None:
    forbidden = {
        "correct_answers",
        "accepted_alternatives",
        "scoring_spec",
        "reviewer_id",
        "notes",
        "expected_output",
    }
    for cls in (
        AttemptRecord,
        AttemptResultRecord,
        FeedbackRecord,
        MasteryHandoffRecord,
        CodeRunRecord,
    ):
        assert not forbidden & {f.name for f in fields(cls)}
    assert not forbidden & set(GradingResultEnvelope.model_fields)


def test_assessment_workflow_requires_bound_scope_and_clean_transaction() -> None:
    uid = uuid4()
    with (
        Session() as s,
        pytest.raises(LearningError, match="bound_student_scope_required"),
    ):
        assessment_engine.start_assessment(s, uid, key="k1")  # type: ignore[arg-type]
