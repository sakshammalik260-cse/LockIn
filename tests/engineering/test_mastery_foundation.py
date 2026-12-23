"""FR-09/13/19: mastery boundaries and exact required integration identities."""

import ast
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from scripts import integration

MASTERY_REQUIRED = {
    "test_mastery_concurrent_atomic_grading_retries",
    "test_mastery_five_subject_persisted_synthetic_journeys",
    "test_mastery_stale_revision_and_other_model_pending_projection",
    "test_mastery_late_evidence_temporal_order_and_historical_models",
    "test_mastery_exact_resource_bound_and_measured_workloads",
    "test_mastery_model_configuration_canonical_and_immutable",
    "test_mastery_account_eligibility[suspended]",
    "test_mastery_read_only_roadmap_snapshot_projection",
    "test_mastery_assisted_modes_and_lifetime_item_deduplication",
    "test_mastery_append_only_evidence_and_estimate_revision_guard",
    "test_mastery_safe_diagnostics_and_pagination",
    "test_mastery_atomic_grade_and_impossible_observation_rollback",
    "test_mastery_owner_isolation_and_unsupported_sources",
    "test_mastery_new_admission_rejects_retired_source",
    "test_mastery_outer_transaction_rollback_and_standalone_backfill",
    "test_mastery_account_eligibility[missing]",
    "test_mastery_concurrent_stable_item_first_committer_wins",
    "test_mastery_account_eligibility[pending]",
    "test_mastery_runtime_permission_fence_and_reprovision",
    "test_mastery_idempotent_source_and_retired_content_replay",
    "test_mastery_account_eligibility[deletion_pending]",
    "test_mastery_evidence_constraints_owner_and_exact_provenance",
    "test_mastery_account_eligibility[deleted]",
    "test_mastery_migration_cycle_preserves_sources",
    "test_mastery_concurrent_duplicate_delivery",
    "test_mastery_ambiguous_attribution_keeps_legitimate_grade",
}


def test_mastery_domain_boundaries_and_registered_models() -> None:
    from lockin_api.db import models
    from lockin_api.db.base import Base

    assert len(models.__all__) == len(Base.metadata.tables) == 40
    source = integration.ROOT / "apps/api/src/lockin_api/intelligence"
    forbidden = (
        "lockin_api.application",
        "lockin_api.learning",
        "lockin_api.coding",
        "lockin_api.career",
        "lockin_api.operations",
    )
    for path in source.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith(forbidden)
            elif isinstance(node, ast.Import):
                assert all(not a.name.startswith(forbidden) for a in node.names)


@pytest.mark.parametrize("missing", sorted(MASTERY_REQUIRED))
def test_required_mastery_identity_cannot_be_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    tree = ast.parse(Path(integration.__file__).read_text(encoding="utf-8"))
    required = next(
        ast.literal_eval(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "required" for t in node.targets)
    )
    assert MASTERY_REQUIRED <= required
    monkeypatch.setattr(integration, "ROOT", tmp_path)

    def execute(*args, **kwargs):
        suite = ET.Element("testsuite")
        for name in (required - {missing}) | {"unrelated_passing_case"}:
            ET.SubElement(suite, "testcase", name=name)
        ET.ElementTree(suite).write(tmp_path / "reports/integration.xml")

    monkeypatch.setattr(integration, "execute", execute)
    with pytest.raises(RuntimeError, match="Required integration tests missing"):
        integration.run_tests({})
