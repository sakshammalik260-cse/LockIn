"""Synthetic assessment domain fixtures (never production curriculum)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from lockin_api.learning.scoring import (
    NumericalRule,
    QuestionRule,
    ShortAnswerRule,
    SingleChoiceRule,
    TrueFalseRule,
)


@dataclass(frozen=True, slots=True)
class SyntheticDomainFixture:
    domain_name: str
    slug_prefix: str
    prompt: str
    scoring_spec: dict[str, Any]
    correct_answer: dict[str, Any]
    wrong_answer: dict[str, Any]
    explanation: str
    pure_rules: tuple[QuestionRule, ...]
    pure_full_answers: dict[str, dict[str, Any]]
    pure_partial_answers: dict[str, dict[str, Any]]


def synthetic_domain_fixtures() -> tuple[SyntheticDomainFixture, ...]:
    """Five explicitly synthetic test fixtures per Task 005.5C section 14."""
    return (
        SyntheticDomainFixture(
            domain_name="Python programming fundamentals",
            slug_prefix="py-fund",
            prompt="Synthetic fixture: identify immutable sequence syntax in Python.",
            scoring_spec={
                "schema_version": 1,
                "kind": "answers",
                "question_id": "main",
                "correct_answers": ["tuple"],
                "accepted_alternatives": ["Python tuple"],
                "weight": "2.000000",
                "rubric_refs": [],
                "explanation": "Synthetic explanation: tuples preserve element order immutably.",
                "grading_mode": "alternatives",
            },
            correct_answer={"answer_type": "short_answer", "value": "Python tuple"},
            wrong_answer={"answer_type": "short_answer", "value": "list"},
            explanation="Synthetic explanation: tuples preserve element order immutably.",
            pure_rules=(
                ShortAnswerRule(
                    question_id="q1",
                    correct_answers=("tuple",),
                    accepted_alternatives=("Python tuple",),
                    allow_alternatives=True,
                    weight=Decimal("2.000000"),
                ),
                TrueFalseRule(
                    question_id="q2", correct_value=False, weight=Decimal("1.000000")
                ),
            ),
            pure_full_answers={
                "q1": {"answer_type": "short_answer", "value": "tuple"},
                "q2": {"answer_type": "true_false", "value": False},
            },
            pure_partial_answers={
                "q1": {"answer_type": "short_answer", "value": "Python tuple"},
                "q2": {"answer_type": "unanswered"},
            },
        ),
        SyntheticDomainFixture(
            domain_name="Data structures and algorithms",
            slug_prefix="dsa-core",
            prompt="Synthetic fixture: binary search worst-case comparison bound.",
            scoring_spec={
                "schema_version": 1,
                "kind": "answers",
                "question_id": "main",
                "correct_answers": ["B"],
                "accepted_alternatives": [],
                "weight": "3.000000",
                "rubric_refs": [],
                "explanation": "Synthetic explanation: halving sorted ranges yields logarithmic depth.",
                "grading_mode": "exact",
            },
            correct_answer={"answer_type": "single_choice", "value": "B"},
            wrong_answer={"answer_type": "single_choice", "value": "A"},
            explanation="Synthetic explanation: halving sorted ranges yields logarithmic depth.",
            pure_rules=(
                SingleChoiceRule(
                    question_id="q1",
                    correct_options=("B",),
                    declared_options=("A", "B", "C", "D"),
                    weight=Decimal("3.000000"),
                ),
                NumericalRule(
                    question_id="q2",
                    correct_value=Decimal(4),
                    weight=Decimal("1.000000"),
                ),
            ),
            pure_full_answers={
                "q1": {"answer_type": "single_choice", "value": "B"},
                "q2": {"answer_type": "numerical", "value": 4},
            },
            pure_partial_answers={
                "q1": {"answer_type": "single_choice", "value": "B"},
                "q2": {"answer_type": "numerical", "value": 5},
            },
        ),
        SyntheticDomainFixture(
            domain_name="Java object-oriented programming",
            slug_prefix="java-oop",
            prompt="Synthetic fixture: determine whether interfaces support multiple inheritance of type.",
            scoring_spec={
                "schema_version": 1,
                "kind": "answers",
                "question_id": "main",
                "correct_answers": ["true"],
                "accepted_alternatives": [],
                "weight": "1.500000",
                "rubric_refs": [],
                "explanation": "Synthetic explanation: classes may implement multiple interfaces.",
                "grading_mode": "exact",
            },
            correct_answer={"answer_type": "true_false", "value": True},
            wrong_answer={"answer_type": "true_false", "value": False},
            explanation="Synthetic explanation: classes may implement multiple interfaces.",
            pure_rules=(
                TrueFalseRule(
                    question_id="q1", correct_value=True, weight=Decimal("1.500000")
                ),
                SingleChoiceRule(
                    question_id="q2",
                    correct_options=("implements",),
                    weight=Decimal("1.500000"),
                ),
            ),
            pure_full_answers={
                "q1": {"answer_type": "true_false", "value": True},
                "q2": {"answer_type": "single_choice", "value": "implements"},
            },
            pure_partial_answers={
                "q1": {"answer_type": "true_false", "value": True},
                "q2": {"answer_type": "single_choice", "value": "extends"},
            },
        ),
        SyntheticDomainFixture(
            domain_name="Full-stack web development",
            slug_prefix="fullstack",
            prompt="Synthetic fixture: choose exact idempotent HTTP status-independent method set.",
            scoring_spec={
                "schema_version": 1,
                "kind": "answers",
                "question_id": "main",
                "correct_answers": ["GET", "PUT"],
                "accepted_alternatives": [],
                "weight": "4.000000",
                "rubric_refs": [],
                "explanation": "Synthetic explanation: GET and PUT satisfy idempotent request semantics.",
                "grading_mode": "exact",
            },
            correct_answer={"answer_type": "multiple_choice", "values": ["PUT", "GET"]},
            wrong_answer={"answer_type": "multiple_choice", "values": ["GET"]},
            explanation="Synthetic explanation: GET and PUT satisfy idempotent request semantics.",
            pure_rules=(
                SingleChoiceRule(
                    question_id="q1",
                    correct_options=("409",),
                    weight=Decimal("1.000000"),
                ),
                ShortAnswerRule(
                    question_id="q2",
                    correct_answers=("etag",),
                    weight=Decimal("2.000000"),
                ),
            ),
            pure_full_answers={
                "q1": {"answer_type": "single_choice", "value": "409"},
                "q2": {"answer_type": "short_answer", "value": "etag"},
            },
            pure_partial_answers={
                "q1": {"answer_type": "single_choice", "value": "409"},
                "q2": {"answer_type": "unanswered"},
            },
        ),
        SyntheticDomainFixture(
            domain_name="Mathematics for machine learning",
            slug_prefix="math-ml",
            prompt="Synthetic fixture: compute L2 norm squared of vector [3, 4].",
            scoring_spec={
                "schema_version": 1,
                "kind": "answers",
                "question_id": "main",
                "correct_answers": ["25"],
                "accepted_alternatives": [],
                "weight": "2.500000",
                "rubric_refs": [],
                "explanation": "Synthetic explanation: 3 squared plus 4 squared equals 25.",
                "grading_mode": "exact",
            },
            correct_answer={"answer_type": "numerical", "value": "25.00"},
            wrong_answer={"answer_type": "numerical", "value": "5"},
            explanation="Synthetic explanation: 3 squared plus 4 squared equals 25.",
            pure_rules=(
                NumericalRule(
                    question_id="q1",
                    correct_value=Decimal(25),
                    weight=Decimal("2.000000"),
                ),
                NumericalRule(
                    question_id="q2",
                    correct_value=Decimal("0.5"),
                    abs_tolerance=Decimal("0.01"),
                    weight=Decimal("2.000000"),
                ),
            ),
            pure_full_answers={
                "q1": {"answer_type": "numerical", "value": "25.0"},
                "q2": {"answer_type": "numerical", "value": "0.51"},
            },
            pure_partial_answers={
                "q1": {"answer_type": "numerical", "value": "25"},
                "q2": {"answer_type": "numerical", "value": "0.52"},
            },
        ),
    )
