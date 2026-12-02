"""FR-04: deterministic, bounded standard-library validator."""

from time import perf_counter
from uuid import UUID

import pytest

from lockin_api.catalog.graph import GraphError, topological


def u(value: int) -> UUID:
    return UUID(int=value)


def test_graph_order_and_cycles() -> None:
    edges = [(u(1), u(3)), (u(2), u(3)), (u(3), u(4))]
    assert (
        topological(edges) == topological(reversed(edges)) == tuple(map(u, range(1, 5)))
    )
    for bad, code in [
        ([(u(1), u(1))], "self_edge"),
        ([(u(1), u(2)), (u(2), u(1))], "cycle"),
        ([(u(1), u(2))] * 2, "duplicate_edge"),
    ]:
        with pytest.raises(GraphError) as error:
            topological(bad)
        assert error.value.code == code


def test_graph_exact_limits_and_over_limits() -> None:
    # 5 outgoing layers x 5000 vertices, with the last rows trimmed to 25000.
    edges = [(u(a), u(a + 1)) for a in range(1, 5000)]
    edges += [
        (u(a), u(b)) for a in range(1, 5001) for b in range(a + 2, min(5001, a + 8))
    ][: 25000 - len(edges)]
    assert len(edges) == 25000
    started = perf_counter()
    result = topological(edges)
    elapsed = perf_counter() - started
    print(
        f"exact-limit pure validation: vertices={len(result)} edges={len(edges)} seconds={elapsed:.6f}"
    )
    assert len(result) == 5000
    assert elapsed < 2
    with pytest.raises(GraphError, match="edge_limit"):
        topological([*edges, (u(4999), u(5000))])
    with pytest.raises(GraphError, match="vertex_limit"):
        topological((u(a), u(a + 1)) for a in range(1, 5001))
    with pytest.raises(GraphError, match="root_limit"):
        topological([], tuple(u(a) for a in range(257)))
    assert len(topological((u(a), u(a + 1)) for a in range(1, 5000))) == 5000


def test_graph_deadlines_and_bounded_diagnostics(monkeypatch) -> None:
    from lockin_api.catalog import graph

    times = iter([0.0, 3.0])
    monkeypatch.setattr(graph, "monotonic", lambda: next(times))
    with pytest.raises(GraphError, match="validation_deadline"):
        topological([(u(1), u(2))])
    monkeypatch.setattr(graph, "monotonic", lambda: 6.0)
    with pytest.raises(GraphError, match="transaction_deadline"):
        graph.Budget(0.0).check()
    assert len(GraphError("cycle", (u(a) for a in range(1000))).identifiers) == 100
