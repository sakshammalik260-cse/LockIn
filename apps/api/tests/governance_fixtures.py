"""Synthetic private metadata, never student answers or runnable submissions."""

from typing import Any


def answer_spec() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "kind": "answers",
        "question_id": "main",
        "correct_answers": ["Synthetic answer"],
        "accepted_alternatives": ["Synthetic alternative"],
        "weight": "1.000000",
        "rubric_refs": [],
        "explanation": "Synthetic reviewed explanation",
        "grading_mode": "alternatives",
    }


def rubric_spec(targets: list[str]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "kind": "rubric",
        "criteria": [
            {
                "target_id": target,
                "description": "Explain the declared deliverable",
                "weight": "1",
            }
            for target in targets
        ],
        "explanation": "Synthetic reviewed criteria",
    }
