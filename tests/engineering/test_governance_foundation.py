"""FR-09/29/NFR-09: an unrelated passing case cannot replace a governance identity."""

import ast
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from scripts import integration

GOVERNANCE_REQUIRED = {
    "test_governance_schema_constraints",
    "test_governance_reviewer_eligibility",
    "test_governance_review_lifecycle_and_history",
    "test_governance_fingerprint_and_edit_invalidation",
    "test_governance_assets_and_assessments",
    "test_governance_publication_and_rollback",
    "test_governance_graph_license_and_reference_gates",
    "test_governance_concurrent_review_and_publication",
    "test_governance_learner_projection_exclusions",
    "test_governance_transactions_and_timeouts",
    "test_governance_runtime_denial_and_reprovision",
    "test_governance_migration_cycle",
}


def test_governance_preserves_private_domain_ownership() -> None:
    from lockin_api.coding.models import JudgeCase
    from lockin_api.learning.models import QuestionKey

    assert QuestionKey.__module__ == "lockin_api.learning.models"
    assert JudgeCase.__module__ == "lockin_api.coding.models"
    catalog = integration.ROOT / "apps/api/src/lockin_api/catalog"
    for path in catalog.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = (
                [node.module or ""]
                if isinstance(node, ast.ImportFrom)
                else [alias.name for alias in node.names]
                if isinstance(node, ast.Import)
                else []
            )
            assert not any(
                name.startswith(
                    (
                        "lockin_api.learning",
                        "lockin_api.coding",
                        "lockin_api.application",
                    )
                )
                for name in names
            )


@pytest.mark.parametrize("missing", sorted(GOVERNANCE_REQUIRED))
def test_required_governance_identity_cannot_be_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    tree = ast.parse(Path(integration.__file__).read_text(encoding="utf-8"))
    required = next(
        ast.literal_eval(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "required" for t in node.targets)
    )
    assert GOVERNANCE_REQUIRED <= required
    monkeypatch.setattr(integration, "ROOT", tmp_path)

    def execute(*args, **kwargs):
        suite = ET.Element("testsuite")
        for name in (required - {missing}) | {"unrelated_passing_case"}:
            ET.SubElement(suite, "testcase", name=name)
        ET.ElementTree(suite).write(tmp_path / "reports/integration.xml")

    monkeypatch.setattr(integration, "execute", execute)
    with pytest.raises(RuntimeError, match="Required integration tests missing"):
        integration.run_tests({})
