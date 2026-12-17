"""FR-03: synthetic examples only, never reviewed production curricula."""

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from lockin_api.catalog.content import TaughtSkill
from lockin_api.catalog.roadmap_contracts import ResourceSnapshot, RoadmapInputs
from lockin_api.catalog.roles import (
    Requirement,
    RoleRecord,
    RoleSnapshot,
    RoleVersionRecord,
)


def uid(value: int) -> UUID:
    return UUID(int=value)


def requirement(skill: int, semester: int = 1, required: bool = True) -> Requirement:
    return Requirement(
        uid(skill), Decimal("1.5"), Decimal("0.8"), semester, skill * 10, required
    )


def inputs(
    rows: tuple[Requirement, ...] | None = None,
    edges: tuple[tuple[UUID, UUID], ...] = (),
    title: str = "Synthetic Software Engineer",
) -> RoadmapInputs:
    stamp = datetime(2026, 1, 1, tzinfo=UTC)
    version = RoleVersionRecord(
        uid(10001),
        RoleRecord(uid(10002), "synthetic-career", title, "Test fixture"),
        uid(10003),
        "published",
        1,
        "published",
        3,
        stamp,
        stamp,
        None,
        rows if rows is not None else (requirement(1),),
    )
    return RoadmapInputs(RoleSnapshot(version, edges))


def resource(number: int = 1, skill: int = 1, kind: str = "lesson") -> ResourceSnapshot:
    return ResourceSnapshot(
        uid(20000 + number),
        uid(30000 + number),
        1,
        kind,
        uid(10003),
        "published",
        "published",
        (TaughtSkill(uid(skill), Decimal(1)),),
        (),
        30,
        "CC-BY-4.0",
        (),
        "a" * 64,
        "a" * 64,
        True,
        True,
    )


def career_fixture(title: str) -> RoadmapInputs:
    # Labels explain synthetic identities; these are not reviewed curricula.
    tracks = {
        "Synthetic Software Engineer": (
            0,
            (
                "programming",
                "data structures",
                "algorithms",
                "APIs",
                "testing",
                "system design",
                "databases",
                "distributed systems",
                "mobile",
            ),
        ),
        "Synthetic Data Scientist": (
            100,
            (
                "programming",
                "statistics",
                "data wrangling",
                "exploration",
                "evaluation",
                "applied modeling",
                "SQL",
                "data pipelines",
                "communication",
            ),
        ),
        "Synthetic AI/ML Engineer": (
            200,
            (
                "programming",
                "linear algebra",
                "probability",
                "machine learning",
                "evaluation",
                "serving",
                "tensor tools",
                "deep learning",
                "NLP",
            ),
        ),
    }
    offset, labels = tracks.get(title, tracks["Synthetic Software Engineer"])
    rows = tuple(
        replace(requirement(i + offset, min(i, 8), i <= 6), effort_minutes=i * 10)
        for i in range(1, len(labels) + 1)
    )
    edges = tuple(
        (uid(a + offset), uid(b + offset))
        for a, b in ((1, 2), (1, 3), (2, 4), (3, 4), (4, 5), (5, 6), (2, 7), (7, 8))
    )
    data = inputs(rows, edges, title)
    version = replace(
        data.role.version,
        id=uid(10001 + offset),
        role=replace(data.role.version.role, id=uid(10002 + offset)),
        graph_id=uid(10003 + offset),
    )
    return replace(
        data,
        role=replace(data.role, version=version),
        selected_optional_skill_ids=(uid(8 + offset),),
    )


def benchmark_inputs() -> RoadmapInputs:
    # Exact existing graph limits, exact role bound, exact resource-port bound.
    edges = [(uid(i), uid(i + 1)) for i in range(1, 5000)]
    for gap in range(2, 8):
        for i in range(1, 5001 - gap):
            if len(edges) == 25000:
                break
            edges.append((uid(i), uid(i + gap)))
        if len(edges) == 25000:
            break
    rows = tuple(requirement(i, (i - 1) // 32 + 1) for i in range(1, 257))
    return replace(
        inputs(rows, tuple(edges)),
        resources=tuple(resource(i, (i - 1) % 256 + 1) for i in range(1, 513)),
    )
