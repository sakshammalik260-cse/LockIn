"""FR-05/06/17/NFR-06: an unrelated passing case cannot replace a content identity."""

import ast
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from scripts import integration

CONTENT_REQUIRED = {
    "test_content_schema_constraints",
    "test_content_all_kinds_and_payloads",
    "test_content_objectives_and_skill_semantics",
    "test_content_draft_versioning_and_lifecycle",
    "test_content_atomic_updates_and_references",
    "test_content_concurrent_allocation_and_edits",
    "test_content_paper_metadata_and_licensing",
    "test_content_pagination_and_filters",
    "test_content_transaction_rollback",
    "test_content_runtime_denial_and_reprovision",
    "test_content_migration_cycle",
}


@pytest.mark.parametrize("missing", sorted(CONTENT_REQUIRED))
def test_required_content_identity_cannot_be_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    tree = ast.parse(Path(integration.__file__).read_text(encoding="utf-8"))
    required = next(
        ast.literal_eval(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "required" for t in node.targets)
    )
    assert CONTENT_REQUIRED <= required
    monkeypatch.setattr(integration, "ROOT", tmp_path)

    def execute(*args, **kwargs):
        suite = ET.Element("testsuite")
        for name in (required - {missing}) | {"unrelated_passing_case"}:
            ET.SubElement(suite, "testcase", name=name)
        ET.ElementTree(suite).write(tmp_path / "reports/integration.xml")

    monkeypatch.setattr(integration, "execute", execute)
    with pytest.raises(RuntimeError, match="Required integration tests missing"):
        integration.run_tests({})
