"""Synthetic educational payloads shared by unit and disposable PostgreSQL tests."""

from typing import Any
from uuid import UUID

SOURCE = "https://example.test/learning/synthetic"
TITLE = "Synthetic Resource"
LICENSE = "CC-BY-4.0"


def content_body(kind: str, graph_id: UUID, skill_id: UUID) -> dict[str, Any]:
    body: dict[str, Any] = {
        "schema_version": 1,
        "graph_id": str(graph_id),
        "estimated_minutes": 30,
        "objectives": [
            {
                "code": "explain",
                "outcome": "Explain a loop with a worked trace.",
                "skill_ids": [str(skill_id)],
            }
        ],
        "prerequisite_skill_ids": [],
    }
    example = {
        "input_text": "Public example input",
        "output_text": "Public example output",
        "explanation": "Trace each visible example step.",
    }
    if kind == "lesson":
        body.update(
            explanation="Explain how a loop traverses an array.",
            worked_examples=[example],
            practice_refs=[],
        )
    elif kind == "video":
        body.update(
            source_url=SOURCE,
            language="en",
            duration_seconds=120,
            captions_available=True,
            transcript_available=False,
        )
    elif kind == "paper":
        body.update(
            title=TITLE,
            authors=["Synthetic Author"],
            publication_year=2026,
            doi="10.1234/synthetic",
            source_url=SOURCE,
            license=LICENSE,
            difficulty="beginner",
            sections=[{"label": "Introduction", "locator": "section-1"}],
        )
    elif kind in ("quiz", "problem"):
        body.update(
            prompt="Explain the next loop iteration.",
            examples=[example],
            assessment_refs=[],
        )
    elif kind == "visualizer":
        body.update(configuration={"operation": "iterate", "values": [1, 2, 3]})
    elif kind == "project":
        body.update(
            milestones=[
                {
                    "code": "trace",
                    "outcome": "Produce a loop trace.",
                    "deliverables": ["Trace table"],
                }
            ],
            expected_deliverables=["Trace table"],
            rubric_refs=[],
        )
    elif kind == "interview":
        body.update(
            topic="Loops", difficulty="beginner", question_refs=[], rubric_refs=[]
        )
    else:
        raise ValueError("unsupported synthetic kind")
    return body
