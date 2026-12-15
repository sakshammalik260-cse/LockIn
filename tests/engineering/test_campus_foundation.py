"""FR-25/28/NFR-01/06: required campus integration cases cannot be silently dropped."""

import ast
from pathlib import Path

import pytest

from scripts import integration

CAMPUS_REQUIRED = {
    "test_institution_creation_retrieval_and_constraints",
    "test_institution_lifecycle_retirement_and_concurrency",
    "test_membership_constraints_and_foreign_keys",
    "test_membership_multi_institution_and_rejoin_history",
    "test_membership_lifecycle_activation_timestamp_and_parent_guards",
    "test_membership_effective_affiliation_and_no_cascade",
    "test_membership_pagination_filtering_and_rollback",
    "test_membership_concurrent_creation_and_races",
    "test_campus_runtime_denial_and_provisioner_rerun",
    "test_campus_migration_cycle",
}


def _required_cases() -> set[str]:
    module = ast.parse(Path(integration.__file__).read_text(encoding="utf-8"))
    return next(
        ast.literal_eval(node.value)
        for node in ast.walk(module)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "required" for t in node.targets)
    )


@pytest.mark.parametrize("name", sorted(CAMPUS_REQUIRED))
def test_required_campus_integration_identity_present(name: str) -> None:
    assert name in _required_cases()
