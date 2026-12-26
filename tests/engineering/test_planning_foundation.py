"""FR-16, FR-10 corrective, NFR-04/06: planning inventory, scope and migration fences."""

import ast
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from scripts import integration

PLANNING_REQUIRED = {
    "test_planning_availability_deferred_guard_rejects_partial_set",
    "test_planning_availability_split_overlap_and_revision_cas",
    "test_planning_backlog_guard_membership_uniqueness",
    "test_planning_commitment_constraints_and_markers",
    "test_planning_concurrent_confirm_single_active",
    "test_planning_concurrent_inputs_change_rejects_stale",
    "test_planning_confirm_cas_prior_inputs_elapsed",
    "test_planning_confirm_revalidates_tampered_candidate",
    "test_planning_corrective_task_provenance_and_order",
    "test_planning_database_rejects_prerequisite_inversion",
    "test_planning_dst_horizon_and_daily_cap",
    "test_planning_exam_rest_zero_availability_never_overbook",
    "test_planning_guard_rejects_foreign_enrollment_and_graph",
    "test_planning_idempotent_replay_and_rollback",
    "test_planning_immutability_and_status_transitions",
    "test_planning_measured_candidate_and_confirm",
    "test_planning_migration_cycle_preserves_revision_and_operations",
    "test_planning_missed_tasks_replan_preserves_history",
    "test_planning_overrides_bounded",
    "test_planning_runtime_permission_fence_and_reprovision",
    "test_planning_storage_ceilings_exact_and_plus_one",
    "test_planning_task_done_never_awards_mastery",
    "test_planning_tenant_isolation_and_not_found",
}
ROOT = integration.ROOT
MIGRATION = ROOT / "database/migrations/versions/0015_planning.py"
PLANNING = ROOT / "apps/api/src/lockin_api/planning"


def _required() -> set[str]:
    source = ast.parse(Path(integration.__file__).read_text(encoding="utf-8"))
    return next(
        ast.literal_eval(n.value)
        for n in ast.walk(source)
        if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "required" for t in n.targets)
    )


@pytest.mark.parametrize("missing", sorted(PLANNING_REQUIRED))
def test_planning_required_identity_cannot_be_replaced(tmp_path, monkeypatch, missing):
    required = _required()
    assert PLANNING_REQUIRED <= required and len(required) == 391
    monkeypatch.setattr(integration, "ROOT", tmp_path)

    def execute(*args, **kwargs):
        suite = ET.Element("testsuite")
        for name in (required - {missing}) | {"unrelated_passing_case"}:
            ET.SubElement(suite, "testcase", name=name)
        path = tmp_path / "reports/integration.xml"
        path.parent.mkdir(exist_ok=True)
        ET.ElementTree(suite).write(path, encoding="utf-8")

    monkeypatch.setattr(integration, "execute", execute)
    with pytest.raises(RuntimeError, match="Required integration tests missing"):
        integration.run_tests({})


def test_planning_inventory_matches_module_and_batch():
    source = (ROOT / "apps/api/tests/test_planning_integration.py").read_text(
        encoding="utf-8"
    )
    defined = set(re.findall(r"^def (test_planning_\w+)\(", source, re.MULTILINE))
    assert defined == PLANNING_REQUIRED
    assert integration.BATCHES["planning"] == (
        "test_planning_integration.py",
        "test_career_switching_integration.py",
        "test_career_readiness_integration.py",
    )


def test_planning_approved_scope_and_migration_chain():
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from lockin_api.db import models
    from lockin_api.db.base import Base

    assert len(models.__all__) == len(Base.metadata.tables) == 45
    planning = {"availability", "commitments", "plan_versions", "plan_tasks"}
    assert planning <= {t.name for t in Base.metadata.tables.values()}
    scripts = ScriptDirectory.from_config(Config("database/alembic.ini"))
    revisions = list(scripts.walk_revisions())
    assert len(revisions) == 18 and scripts.get_heads() == ["0018"]
    assert scripts.get_revision("0015").down_revision == "0014"


def test_planning_migration_static_fences():
    text = MIGRATION.read_text(encoding="utf-8")
    downgrade = text[text.index("def downgrade") :]
    assert not re.search(r"drop\s+extension", downgrade, re.IGNORECASE)
    assert "drop table lockin.plan_tasks" in downgrade.lower()
    assert "%" not in text  # CHECK modulo uses mod(); no driver escaping hazards
    assert "metadata.create_all" not in text
    for table in ("availability", "commitments", "plan_versions", "plan_tasks"):
        assert f"ALTER TABLE lockin.{table} ENABLE ROW LEVEL SECURITY" in text
    assert (
        "REVOKE ALL ON lockin.availability,lockin.commitments,"
        "lockin.plan_versions,lockin.plan_tasks FROM PUBLIC,lockin_app" in text
    )
    assert not re.search(r"\bGRANT\b", text)


def test_planning_domain_boundaries():
    forbidden = (
        "lockin_api.application",
        "lockin_api.learning",
        "lockin_api.coding",
        "lockin_api.operations",
        "lockin_api.api",
    )
    pure = ("contracts.py", "scheduler.py")
    for path in PLANNING.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = (
                [node.module or ""]
                if isinstance(node, ast.ImportFrom)
                else [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else []
            )
            for name in names:
                assert not name.startswith(forbidden), (path.name, name)
                if path.name in pure:
                    # Pure scheduling: no database, ORM or service imports.
                    assert not name.startswith(("sqlalchemy", "lockin_api.db")), (
                        path.name,
                        name,
                    )
                    assert name in {
                        "",
                        "lockin_api.planning.contracts",
                        "lockin_api.intelligence.contracts",
                    } or not name.startswith("lockin_api"), (path.name, name)


def test_planning_has_no_public_endpoint_or_provider():
    api = ROOT / "apps/api/src/lockin_api/api"
    for path in api.rglob("*.py"):
        assert "planning" not in path.read_text(encoding="utf-8"), path
