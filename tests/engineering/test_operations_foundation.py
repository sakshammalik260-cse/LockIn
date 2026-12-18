"""FR-29/NFR-06/08: exact required operations identities cannot be replaced."""

import ast
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from scripts import integration

OPERATIONS_REQUIRED = {
    "test_operations_schema_constraints",
    "test_operations_job_lifecycle_and_renewal",
    "test_operations_concurrent_job_claims",
    "test_operations_expired_job_recovery_and_stale_fencing",
    "test_operations_retry_limits_and_scheduling",
    "test_operations_job_cancellation",
    "test_operations_transaction_rollback_and_outbox_atomicity",
    "test_operations_concurrent_outbox_claims",
    "test_operations_outbox_duplicate_delivery_and_recovery",
    "test_operations_outbox_terminal_failure",
    "test_operations_idempotency_replay_and_conflict",
    "test_operations_concurrent_idempotency_requests",
    "test_operations_idempotency_interruption_and_incomplete_commit",
    "test_operations_idempotency_expiry_and_fencing",
    "test_operations_audit_append_only_and_metadata",
    "test_operations_usage_exact_and_duplicate_rejection",
    "test_operations_bounded_batch_and_deterministic_order",
    "test_operations_runtime_denial_and_reprovision",
    "test_operations_migration_cycle",
}


@pytest.mark.parametrize("missing", sorted(OPERATIONS_REQUIRED))
def test_required_operations_identity_cannot_be_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    tree = ast.parse(Path(integration.__file__).read_text(encoding="utf-8"))
    required = next(
        ast.literal_eval(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "required" for t in node.targets)
    )
    assert OPERATIONS_REQUIRED <= required
    monkeypatch.setattr(integration, "ROOT", tmp_path)

    def execute(*args, **kwargs):
        suite = ET.Element("testsuite")
        for name in (required - {missing}) | {"unrelated_passing_case"}:
            ET.SubElement(suite, "testcase", name=name)
        ET.ElementTree(suite).write(tmp_path / "reports/integration.xml")

    monkeypatch.setattr(integration, "execute", execute)
    with pytest.raises(RuntimeError, match="Required integration tests missing"):
        integration.run_tests({})
