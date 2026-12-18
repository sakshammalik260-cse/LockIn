"""FR-08/09/13/14/NFR-06/08: assessment domain ownership and integration identity lock."""

import ast
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from scripts import integration

ASSESSMENT_REQUIRED = {
    "test_assessment_schema_constraints_and_immutability",
    "test_assessment_ownership_and_ineligible_accounts",
    "test_assessment_lifecycle_save_hint_cancel_and_retake",
    "test_assessment_atomic_submit_grade_rollback_and_progress",
    "test_assessment_idempotency_replay_conflict_and_stale_revision",
    "test_assessment_concurrent_start_and_grading_races",
    "test_assessment_synthetic_five_domains_and_feedback_mastery_handoff",
    "test_assessment_content_replacement_retirement_and_pin_preservation",
    "test_assessment_coding_foundation_and_unsupported_execution",
    "test_assessment_runtime_permission_fence_and_reprovision",
    "test_assessment_migration_cycle_preserves_learning_and_operations",
}


def test_assessment_preserves_ownership_and_no_code_execution() -> None:
    from lockin_api.coding.models import CodeRun
    from lockin_api.learning.models import Attempt

    assert Attempt.__module__ == "lockin_api.learning.models"
    assert CodeRun.__module__ == "lockin_api.coding.models"

    learning_dir = integration.ROOT / "apps/api/src/lockin_api/learning"
    coding_dir = integration.ROOT / "apps/api/src/lockin_api/coding"
    forbidden_calls = {"eval", "exec"}
    forbidden_imports = {"subprocess"}

    for directory, disallowed in (
        (
            learning_dir,
            ("lockin_api.coding", "lockin_api.career", "lockin_api.operations"),
        ),
        (coding_dir, ("lockin_api.career", "lockin_api.operations")),
    ):
        for path in directory.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    assert not mod.startswith(disallowed)
                    assert mod.split(".")[0] not in forbidden_imports
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        assert not alias.name.startswith(disallowed)
                        assert alias.name.split(".")[0] not in forbidden_imports
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    assert node.func.id not in forbidden_calls


@pytest.mark.parametrize("missing", sorted(ASSESSMENT_REQUIRED))
def test_required_assessment_identity_cannot_be_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    tree = ast.parse(Path(integration.__file__).read_text(encoding="utf-8"))
    required = next(
        ast.literal_eval(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "required" for t in node.targets)
    )
    assert ASSESSMENT_REQUIRED <= required
    monkeypatch.setattr(integration, "ROOT", tmp_path)

    def execute(*args, **kwargs):
        suite = ET.Element("testsuite")
        for name in (required - {missing}) | {"unrelated_passing_case"}:
            ET.SubElement(suite, "testcase", name=name)
        ET.ElementTree(suite).write(tmp_path / "reports/integration.xml")

    monkeypatch.setattr(integration, "execute", execute)
    with pytest.raises(RuntimeError, match="Required integration tests missing"):
        integration.run_tests({})
