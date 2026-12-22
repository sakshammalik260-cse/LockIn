"""FR-14/15: exact required PostgreSQL inventory and approved scope boundary."""

import ast
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from scripts import integration

REVISION_REQUIRED = {
    "test_revision_initialization_exact_provenance_and_unknown",
    "test_revision_permanent_retry_conflict_expiry_and_current_projection",
    "test_revision_five_persisted_subject_journeys[Data structures and algorithms]",
    "test_revision_late_initialization_creates_factual_report_revision",
    "test_revision_excluded_modes_never_initialize_or_become_mastery[independent-1]",
    "test_revision_deferred_commit_failure_and_multiple_transitions",
    "test_revision_migration_cycle_preserves_mastery",
    "test_revision_five_persisted_subject_journeys[Full-stack web development]",
    "test_revision_five_persisted_subject_journeys[Mathematics and machine learning]",
    "test_revision_source_ownership_and_student_isolation",
    "test_revision_report_timezone_change_future_cutoff_and_namespaces",
    "test_revision_synchronized_concurrent_commands[review]",
    "test_revision_schedule_report_bounds_and_batched_measurements",
    "test_revision_database_midnight_dst_leap_and_invalid_zone",
    "test_revision_synchronized_concurrent_commands[report]",
    "test_revision_atomic_rollback_and_validation_identity_not_reserved",
    "test_revision_five_persisted_subject_journeys[Python programming]",
    "test_revision_synchronized_concurrent_commands[reschedule]",
    "test_revision_excluded_modes_never_initialize_or_become_mastery[revision-0]",
    "test_revision_runtime_fence_and_reprovision",
    "test_revision_five_persisted_subject_journeys[Java programming]",
    "test_revision_read_only_roadmap_and_retired_content",
    "test_revision_real_review_early_reschedule_and_exact_outcome",
    "test_revision_excluded_modes_never_initialize_or_become_mastery[diagnostic-0]",
    "test_revision_queue_filters_cursors_mastery_and_fresh_resources",
    "test_revision_exact_history_bound_and_measured_replay",
    "test_revision_historical_reporting_reproducibility_and_idempotency",
    "test_revision_excluded_modes_never_initialize_or_become_mastery[practice-0]",
    "test_revision_synchronized_concurrent_commands[initialize]",
    "test_revision_concurrent_distinct_commands_enforce_cas",
    "test_revision_concurrent_distinct_initialize_and_report",
    "test_revision_storage_ceilings_exact_and_plus_one",
    "test_revision_database_guard_rejects_ineligible_sources",
}


def test_revision_approved_scope_and_migration_chain():
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from lockin_api.db import models
    from lockin_api.db.base import Base

    assert len(models.__all__) == len(Base.metadata.tables) == 36
    scripts = ScriptDirectory.from_config(Config("database/alembic.ini"))
    revisions = list(scripts.walk_revisions())
    assert len(revisions) == 14 and scripts.get_heads() == ["0014"]
    assert {r.revision: r.down_revision for r in revisions} == {
        f"{i:04}": f"{i - 1:04}" if i > 1 else None for i in range(1, 15)
    }


@pytest.mark.parametrize("missing", sorted(REVISION_REQUIRED))
def test_revision_required_identity_cannot_be_replaced(tmp_path, monkeypatch, missing):
    source = ast.parse(Path(integration.__file__).read_text(encoding="utf-8"))
    required = next(
        ast.literal_eval(n.value)
        for n in ast.walk(source)
        if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "required" for t in n.targets)
    )
    assert REVISION_REQUIRED <= required and len(required) == 266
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
