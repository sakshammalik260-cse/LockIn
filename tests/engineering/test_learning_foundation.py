"""FR-02/03/05/06/09/NFR-06/08: exact required learning identities cannot be replaced."""

import ast
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from scripts import integration

LEARNING_REQUIRED = {
    "test_learning_synthetic_journeys[Full-stack web development]",
    "test_learning_standalone_all_content_kinds[project]",
    "test_learning_synthetic_journeys[Data structures and algorithms]",
    "test_learning_enrollment_lifecycle_and_one_open_slot",
    "test_learning_ineligible_accounts[pending]",
    "test_learning_schema_constraints_and_snapshot_immutability",
    "test_learning_snapshot_database_quota_and_storage",
    "test_learning_retirement_replacement_history_and_resume",
    "test_learning_empty_and_missing_resource_paths_not_complete",
    "test_learning_private_projection_and_bounded_history_queries",
    "test_learning_snapshot_replay_after_role_and_content_retirement",
    "test_learning_atomic_rollback_idempotency_and_events",
    "test_learning_current_eligibility_rejected[draft]",
    "test_learning_concurrent_enrollment_creation",
    "test_learning_migration_cycle_preserves_catalog_and_operations",
    "test_learning_synthetic_journeys[Python programming]",
    "test_learning_exploration_preserves_active_enrollment",
    "test_learning_standalone_all_content_kinds[interview]",
    "test_learning_standalone_all_content_kinds[paper]",
    "test_learning_database_state_and_completion_guards",
    "test_learning_video_seeks_replay_and_monotone_completion",
    "test_learning_standalone_all_content_kinds[lesson]",
    "test_learning_standalone_all_content_kinds[quiz]",
    "test_learning_current_eligibility_rejected[reviewer_suspended]",
    "test_learning_ineligible_accounts[suspended]",
    "test_learning_standalone_all_content_kinds[problem]",
    "test_learning_standalone_all_content_kinds[visualizer]",
    "test_learning_ineligible_accounts[deleted]",
    "test_learning_capture_retirement_and_replacement_rejected",
    "test_learning_standalone_all_content_kinds[video]",
    "test_learning_roadmap_shared_resource_and_optional_activity",
    "test_learning_ownership_bound_capability_and_cleanup",
    "test_learning_runtime_permission_fence_and_reprovision",
    "test_learning_current_eligibility_rejected[retired]",
    "test_learning_stale_and_concurrent_progress_updates",
    "test_learning_ineligible_accounts[deletion_pending]",
}


@pytest.mark.parametrize("missing", sorted(LEARNING_REQUIRED))
def test_required_learning_identity_cannot_be_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    tree = ast.parse(Path(integration.__file__).read_text(encoding="utf-8"))
    required = next(
        ast.literal_eval(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "required" for t in node.targets)
    )
    assert LEARNING_REQUIRED <= required
    monkeypatch.setattr(integration, "ROOT", tmp_path)

    def execute(*args, **kwargs):
        suite = ET.Element("testsuite")
        for name in (required - {missing}) | {"unrelated_passing_case"}:
            ET.SubElement(suite, "testcase", name=name)
        ET.ElementTree(suite).write(tmp_path / "reports/integration.xml")

    monkeypatch.setattr(integration, "execute", execute)
    with pytest.raises(RuntimeError, match="Required integration tests missing"):
        integration.run_tests({})
