"""FR-03/04/NFR-06: an unrelated passing case cannot replace a role identity."""

import ast
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from scripts import integration

ROLE_REQUIRED = {
    "test_role_schema_constraints",
    "test_role_version_lifecycle",
    "test_role_publication_and_graph_binding",
    "test_role_optional_requirements",
    "test_role_concurrent_edits_and_publication",
    "test_role_transaction_rollback",
    "test_role_runtime_denial_and_reprovision",
    "test_role_migration_cycle",
}


@pytest.mark.parametrize("missing", sorted(ROLE_REQUIRED))
def test_required_role_identity_cannot_be_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    tree = ast.parse(Path(integration.__file__).read_text(encoding="utf-8"))
    required = next(
        ast.literal_eval(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "required" for t in node.targets)
    )
    assert ROLE_REQUIRED <= required
    monkeypatch.setattr(integration, "ROOT", tmp_path)

    def execute(*args, **kwargs):
        suite = ET.Element("testsuite")
        for name in (required - {missing}) | {"unrelated_passing_case"}:
            ET.SubElement(suite, "testcase", name=name)
        ET.ElementTree(suite).write(tmp_path / "reports/integration.xml")

    monkeypatch.setattr(integration, "execute", execute)
    with pytest.raises(RuntimeError, match="Required integration tests missing"):
        integration.run_tests({})
