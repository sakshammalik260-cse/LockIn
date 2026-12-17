"""FR-03/04: preserve the exact required PostgreSQL roadmap identities."""

import ast
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from scripts import integration

ROADMAP_REQUIRED = {
    "test_roadmap_published_catalog_and_all_kinds",
    "test_roadmap_optional_and_exact_effort",
    "test_roadmap_draft_retired_and_license_exclusion",
    "test_roadmap_historical_versions_and_exact_pins",
    "test_roadmap_graph_compatibility_and_retirement",
    "test_roadmap_provenance_and_reference_gates",
    "test_roadmap_private_projection_exclusions",
    "test_roadmap_bounded_queries_and_overflow",
    "test_roadmap_readonly_transaction_and_snapshot",
    "test_roadmap_deterministic_read_and_no_writes",
}


@pytest.mark.parametrize("missing", sorted(ROADMAP_REQUIRED))
def test_required_roadmap_identity_cannot_be_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    tree = ast.parse(Path(integration.__file__).read_text(encoding="utf-8"))
    required = next(
        ast.literal_eval(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "required" for t in node.targets)
    )
    assert ROADMAP_REQUIRED <= required
    monkeypatch.setattr(integration, "ROOT", tmp_path)

    def execute(*args, **kwargs):
        suite = ET.Element("testsuite")
        for name in (required - {missing}) | {"unrelated_passing_case"}:
            ET.SubElement(suite, "testcase", name=name)
        ET.ElementTree(suite).write(tmp_path / "reports/integration.xml")

    monkeypatch.setattr(integration, "execute", execute)
    with pytest.raises(RuntimeError, match="Required integration tests missing"):
        integration.run_tests({})
