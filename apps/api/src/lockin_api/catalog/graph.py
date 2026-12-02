"""FR-04: bounded internal graph primitives; no HTTP or credential handling.

Caller owns begin/commit/rollback. Each command requires a clean active Session
and owns a SAVEPOINT so even caught validation failures cannot commit bad edits.
Migration owner SQL remains trusted; database guards do not check acyclicity.
"""

import heapq
import json
import re
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from time import monotonic
from uuid import UUID

from sqlalchemy import delete, insert, select, text, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from lockin_api.catalog.models import GraphVersion, Skill, SkillEdge

MAX_VERTICES = 5000
MAX_EDGES = 25000
MAX_BATCH = 1000
MAX_ROOTS = 256
MAX_BYTES = 1048576
MAX_DIAGNOSTICS = 100
VALIDATION_SECONDS = 2.0
TRANSACTION_SECONDS = 5.0
Edge = tuple[UUID, UUID]


class GraphError(ValueError):
    def __init__(self, code: str, identifiers: Iterable[UUID] = ()) -> None:
        self.code = code
        self.identifiers = tuple(
            str(v) for _, v in zip(range(MAX_DIAGNOSTICS), identifiers)
        )
        super().__init__(code)


@dataclass
class Budget:
    started: float

    def check(self) -> None:
        if monotonic() - self.started >= TRANSACTION_SECONDS:
            raise GraphError("transaction_deadline")


def topological(edges: Iterable[Edge], roots: Sequence[UUID] = ()) -> tuple[UUID, ...]:
    """O(E + V log V) time, O(V+E) memory; cooperative 2s deadline."""
    started = monotonic()
    if len(roots) > MAX_ROOTS:
        raise GraphError("root_limit")
    outgoing: dict[UUID, list[UUID]] = {v: [] for v in roots}
    degree: dict[UUID, int] = dict.fromkeys(roots, 0)
    seen: set[Edge] = set()
    for index, (a, b) in enumerate(edges):
        if index >= MAX_EDGES:
            raise GraphError("edge_limit")
        if a == b:
            raise GraphError("self_edge", (a,))
        if (a, b) in seen:
            raise GraphError("duplicate_edge", (a, b))
        seen.add((a, b))
        outgoing.setdefault(a, []).append(b)
        outgoing.setdefault(b, [])
        degree.setdefault(a, 0)
        degree[b] = degree.get(b, 0) + 1
        if len(degree) > MAX_VERTICES:
            raise GraphError("vertex_limit")
        if monotonic() - started >= VALIDATION_SECONDS:
            raise GraphError("validation_deadline")
    ready = [v for v, count in degree.items() if count == 0]
    heapq.heapify(ready)
    ordered = []
    while ready:
        if monotonic() - started >= VALIDATION_SECONDS:
            raise GraphError("validation_deadline")
        vertex = heapq.heappop(ready)
        ordered.append(vertex)
        for target in outgoing[vertex]:
            degree[target] -= 1
            if degree[target] == 0:
                heapq.heappush(ready, target)
    if len(ordered) != len(degree):
        raise GraphError(
            "cycle", heapq.nsmallest(MAX_DIAGNOSTICS, (v for v in degree if degree[v]))
        )
    return tuple(ordered)


@contextmanager
def command(session: Session) -> Iterator[Budget]:
    if not session.in_transaction() or session.new or session.dirty or session.deleted:
        raise GraphError("clean_transaction_required")
    budget = Budget(monotonic())
    try:
        with session.begin_nested():
            previous = session.execute(
                text(
                    "SELECT current_setting('lock_timeout'), current_setting('statement_timeout')"
                )
            ).one()
            session.execute(text("SET LOCAL lock_timeout='1s'"))
            session.execute(text("SET LOCAL statement_timeout='3s'"))
            yield budget
            budget.check()
            for name, value in zip(("lock_timeout", "statement_timeout"), previous):
                session.execute(
                    text("SELECT set_config(:name,:value,true)"),
                    {"name": name, "value": value},
                )
    except SQLAlchemyError:
        raise GraphError("database_conflict") from None


def lock_graph(session: Session, graph_id: UUID, state: str) -> None:
    # Core rows avoid stale identity-map instances. NO KEY UPDATE is exclusive
    # with other authoring locks while remaining compatible with FK KEY SHARE.
    row = session.execute(
        text("SELECT state FROM lockin.graph_versions WHERE id=:id FOR NO KEY UPDATE"),
        {"id": graph_id},
    ).scalar_one_or_none()
    if row is None:
        raise GraphError("graph_missing")
    if row != state:
        raise GraphError("graph_state")


def load_edges(session: Session, graph_id: UUID) -> list[Edge]:
    rows = session.execute(
        select(SkillEdge.prerequisite_id, SkillEdge.skill_id)
        .where(SkillEdge.graph_id == graph_id)
        .order_by(SkillEdge.prerequisite_id, SkillEdge.skill_id)
        .limit(MAX_EDGES + 1)
    ).all()
    if len(rows) > MAX_EDGES:
        raise GraphError("edge_limit")
    return [(a, b) for a, b in rows]


def create_skill(
    session: Session, slug: str, title: str, description: str = ""
) -> UUID:
    if not (1 <= len(slug) <= 100 and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug)):
        raise GraphError("slug_invalid")
    if not title.strip() or len(title) > 200 or len(description) > 10000:
        raise GraphError("text_invalid")
    with command(session):
        return session.execute(
            insert(Skill)
            .values(slug=slug, title=title, description=description)
            .returning(Skill.id)
        ).scalar_one()


def create_draft(session: Session, version: int) -> UUID:
    if (
        isinstance(version, bool)
        or not isinstance(version, int)
        or not 0 < version <= 2147483647
    ):
        raise GraphError("version_invalid")
    with command(session):
        return session.execute(
            insert(GraphVersion)
            .values(version=version, state="draft")
            .returning(GraphVersion.id)
        ).scalar_one()


def mutate(
    session: Session,
    graph_id: UUID,
    additions: Sequence[Edge] = (),
    removals: Sequence[Edge] = (),
) -> tuple[UUID, ...]:
    if len(additions) + len(removals) > MAX_BATCH:
        raise GraphError("batch_limit")
    # Input consists only of UUID pairs, so serialization itself is bounded by
    # the already checked operation count.
    payload = json.dumps(
        [[str(a), str(b)] for a, b in (*additions, *removals)]
    ).encode()
    if len(payload) > MAX_BYTES:
        raise GraphError("input_limit")
    if (
        len(set(additions)) != len(additions)
        or len(set(removals)) != len(removals)
        or set(additions) & set(removals)
    ):
        raise GraphError("duplicate_operation")
    with command(session) as budget:
        lock_graph(session, graph_id, "draft")
        edges = set(load_edges(session, graph_id))
        if any(e not in edges for e in removals):
            raise GraphError("edge_missing")
        edges.difference_update(removals)
        if any(e in edges for e in additions):
            raise GraphError("duplicate_edge")
        # Validate candidate before any writes, then persisted topology too.
        topological(iter(sorted(edges | set(additions))))
        for a, b in removals:
            budget.check()
            session.execute(
                delete(SkillEdge).where(
                    SkillEdge.graph_id == graph_id,
                    SkillEdge.prerequisite_id == a,
                    SkillEdge.skill_id == b,
                )
            )
        if additions:
            session.execute(
                insert(SkillEdge),
                [
                    {"graph_id": graph_id, "prerequisite_id": a, "skill_id": b}
                    for a, b in additions
                ],
            )
        return topological(load_edges(session, graph_id))


def publish(session: Session, graph_id: UUID) -> tuple[UUID, ...]:
    with command(session):
        lock_graph(session, graph_id, "draft")
        edges = load_edges(session, graph_id)
        if not edges:
            raise GraphError("empty_graph")
        ordered = topological(edges)
        session.execute(
            update(GraphVersion)
            .where(GraphVersion.id == graph_id)
            .values(state="published")
        )
        return ordered


def retire(session: Session, graph_id: UUID) -> None:
    with command(session):
        lock_graph(session, graph_id, "published")
        session.execute(
            update(GraphVersion)
            .where(GraphVersion.id == graph_id)
            .values(state="retired")
        )


def prerequisites(
    session: Session, graph_id: UUID, roots: Sequence[UUID]
) -> tuple[UUID, ...]:
    with command(session) as budget:
        lock_graph(session, graph_id, "published")
        edges = load_edges(session, graph_id)
        ordered = topological(edges, roots)
        reverse: dict[UUID, list[UUID]] = {}
        for a, b in edges:
            reverse.setdefault(b, []).append(a)
        visited: set[UUID] = set()
        pending = list(roots)
        while pending:
            budget.check()
            vertex = pending.pop()
            if vertex in visited:
                continue
            visited.add(vertex)
            pending.extend(reverse.get(vertex, ()))
        return tuple(v for v in ordered if v in visited and v not in roots)
