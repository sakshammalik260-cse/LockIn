"""Task 005.7A Phase A: deterministic, exactly partitioned integration batches."""

from __future__ import annotations

import ast
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from scripts import integration

WORKFLOW = integration.ROOT / ".github/workflows/integration.yml"
INVENTORY = {
    "test_a_integration.py": ["test_one", "test_two[x]"],
    "test_b_integration.py": ["test_three"],
}
BATCHES: dict[str, tuple[str, ...]] = {
    "first": ("test_a_integration.py",),
    "second": ("test_b_integration.py",),
}


def _pair(key: str) -> tuple[str, str]:
    module, name = key.split("::", 1)
    return module, name


def _report(path: Path, cases: list[tuple[str, str]]) -> None:
    suite = ET.Element("testsuite")
    for module, name in cases:
        ET.SubElement(suite, "testcase", classname=f"tests.{module}", name=name)
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(suite).write(path, encoding="utf-8")


def test_repository_partition_is_exact_against_real_collection() -> None:
    required = integration.required_names()
    expected = integration.partition(integration.collect_inventory(), required=required)
    assert list(expected) == ["intelligence", "learning", "platform", "planning"]
    assert all(expected.values())
    union = set().union(*expected.values())
    assert len(union) == sum(map(len, expected.values())) == 391
    assert {key.split("::", 1)[1] for key in union} == required


def test_partition_returns_disjoint_batch_keys() -> None:
    expected = integration.partition(INVENTORY, BATCHES, {"test_one"})
    assert expected == {
        "first": {"test_a_integration::test_one", "test_a_integration::test_two[x]"},
        "second": {"test_b_integration::test_three"},
    }


@pytest.mark.parametrize(
    ("batches", "message"),
    [
        ({"first": ("test_a_integration.py",)}, "not assigned"),
        ({**BATCHES, "third": ("test_a_integration.py",)}, "more than one batch"),
        ({**BATCHES, "third": ("test_c_integration.py",)}, "without collected"),
        ({**BATCHES, "third": ()}, "empty"),
    ],
    ids=["unassigned", "duplicate", "missing", "empty"],
)
def test_partition_rejects_inexact_assignment(batches, message) -> None:
    with pytest.raises(RuntimeError, match=message):
        integration.partition(INVENTORY, batches)


def test_partition_rejects_duplicate_nodes_and_uncollected_required() -> None:
    with pytest.raises(RuntimeError, match="Duplicate"):
        integration.partition(
            {**INVENTORY, "test_b_integration.py": ["test_three", "test_three"]},
            BATCHES,
        )
    with pytest.raises(RuntimeError, match="Required integration tests missing"):
        integration.partition(INVENTORY, BATCHES, {"test_not_collected"})


def test_inventory_parser_accepts_only_top_level_test_modules() -> None:
    output = (
        "tests/test_a.py::test_one\ntests/test_a.py::test_two[p]\n\n3 tests collected\n"
    )
    assert integration.parse_inventory(output) == {
        "test_a.py": ["test_one", "test_two[p]"]
    }
    for bad in ("tests/nested/test_a.py::t", "other/test_a.py::t"):
        with pytest.raises(RuntimeError, match="Unexpected"):
            integration.parse_inventory(bad)
    with pytest.raises(RuntimeError, match="empty"):
        integration.parse_inventory("no tests ran")


@pytest.mark.parametrize(
    "cases",
    [
        [("test_a_integration", "test_one")],
        [
            ("test_a_integration", "test_one"),
            ("test_a_integration", "test_two[x]"),
            ("test_b_integration", "test_three"),
        ],
        [
            ("test_a_integration", "test_one"),
            ("test_a_integration", "test_one"),
            ("test_a_integration", "test_two[x]"),
        ],
    ],
    ids=["missing", "extra", "duplicate"],
)
def test_report_inventory_must_equal_expected(tmp_path: Path, cases) -> None:
    report = tmp_path / "r.xml"
    _report(report, cases)
    with pytest.raises(RuntimeError, match="does not equal"):
        integration.verify_inventory(
            report, {"test_a_integration::test_one", "test_a_integration::test_two[x]"}
        )


def test_batch_run_selects_only_its_modules_and_verifies_exact_inventory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = integration.partition(
        integration.collect_inventory(), required=integration.required_names()
    )["intelligence"]
    monkeypatch.setattr(integration, "ROOT", tmp_path)
    calls: list[list[str]] = []
    extra: list[tuple[str, str]] = []

    def execute(arguments, env, **kwargs):
        calls.append(arguments)
        cases = [tuple(key.split("::", 1)) for key in sorted(expected)] + extra
        _report(tmp_path / "reports/integration-intelligence.xml", cases)

    monkeypatch.setattr(integration, "execute", execute)
    integration.run_tests({}, "intelligence", expected)
    selected = [a for a in calls[0] if a.startswith("apps/api/tests")]
    assert selected == [
        f"apps/api/tests/{m}" for m in integration.BATCHES["intelligence"]
    ]
    assert "--junitxml=reports/integration-intelligence.xml" in calls[0]
    extra.append(("test_roles_integration", "test_unexpected"))
    with pytest.raises(RuntimeError, match="does not equal"):
        integration.run_tests({}, "intelligence", expected)


def test_merged_reports_require_every_batch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = integration.partition(
        integration.collect_inventory(), required=integration.required_names()
    )
    monkeypatch.setattr(integration, "ROOT", tmp_path)
    for batch, keys in expected.items():
        if batch != "platform":
            _report(
                tmp_path / f"reports/integration-{batch}.xml",
                [_pair(k) for k in sorted(keys)],
            )
    with pytest.raises(RuntimeError, match="missing for batch platform"):
        integration.merge_reports(expected)
    _report(
        tmp_path / "reports/integration-platform.xml",
        [_pair(k) for k in sorted(expected["platform"])],
    )
    integration.merge_reports(expected)
    merged = integration.report_keys(tmp_path / "reports/integration.xml")
    assert sorted(merged) == sorted(set().union(*expected.values()))


def test_subprocess_timeout_remains_600_seconds() -> None:
    tree = ast.parse(Path(integration.__file__).read_text(encoding="utf-8"))
    timeouts = {
        kw.value.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        for kw in node.keywords
        if kw.arg == "timeout" and isinstance(kw.value, ast.Constant)
    }
    assert timeouts == {600}


def test_workflow_matrix_matches_batches_and_aggregate_is_fail_closed() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    matrix = re.search(r"batch: \[([^\]]*)\]", text)
    assert matrix is not None
    assert [b.strip() for b in matrix.group(1).split(",")] == list(integration.BATCHES)
    assert "fail-fast: false" in text
    assert text.count("timeout-minutes: 15") == 1
    assert '--batch "$INTEGRATION_BATCH"' in text and "${{ matrix.batch }}\n" in text
    aggregate = text.split("\n  integration:\n", 1)[1]
    assert "name: Infrastructure integration\n" in aggregate
    assert "needs: integration-batch" in aggregate
    assert "if: ${{ always() }}" in aggregate
    assert "permissions: {}" in aggregate
    assert '[ "$BATCH_RESULT" != "success" ]' in aggregate
    assert "pull_request_target" not in text
