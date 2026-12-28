"""Run real tests in a fresh, disposable Compose project; never use developer data."""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from scripts.quality import verify_junit

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".ci-state/context.json"
KEYS = {
    "POSTGRES_HOST",
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_PORT",
    "VALKEY_PORT",
    "APPLICATION_DATABASE_URL",
    "MIGRATION_DATABASE_URL",
    "REDIS_URL",
    "APP_ENV",
    "APP_DEBUG",
    "CACHE_KEY_NAMESPACE",
    "CORS_ORIGINS",
    "LOG_LEVEL",
}


def docker() -> str:
    found = shutil.which("docker")
    if found:
        return found
    candidate = (
        Path(os.environ.get("LOCALAPPDATA", ""))
        / "Programs/DockerDesktop/resources/bin/docker.exe"
    )
    if os.name == "nt" and candidate.is_file():
        return str(candidate)
    raise RuntimeError(
        "Docker is unavailable; no installation or PATH changes were attempted"
    )


def environment(path: Path) -> dict[str, str]:
    # This generated file has simple URL-safe values, no dotenv interpolation.
    values = dict(
        line.split("=", 1)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    )
    return {
        **{
            key: value
            for key, value in os.environ.items()
            if key not in KEYS and not key.startswith("PG")
        },
        **values,
    }


def redact(value: str, env: dict[str, str]) -> str:
    for key in (
        "POSTGRES_PASSWORD",
        "APPLICATION_DATABASE_URL",
        "MIGRATION_DATABASE_URL",
    ):
        secret = env.get(key)
        if secret:
            value = value.replace(secret, "[REDACTED]")
    # Generated role passwords are stored separately only for redaction.
    for key in ("LOCKIN_CI_APP_PASSWORD", "LOCKIN_CI_MIGRATION_PASSWORD"):
        if env.get(key):
            value = value.replace(env[key], "[REDACTED]")
    return value


def execute(arguments: list[str], env: dict[str, str], *, show: bool = True) -> str:
    result = subprocess.run(
        arguments,
        check=False,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    output = redact(result.stdout + result.stderr, env)
    if show and output:
        print(output, end="" if output.endswith("\n") else "\n", flush=True)
    if result.returncode:
        raise RuntimeError(
            f"Integration command failed with exit code {result.returncode}; see sanitized output"
        )
    return result.stdout


def context() -> tuple[str, Path, dict[str, str]]:
    state = json.loads(STATE.read_text(encoding="utf-8"))
    project = state["project"]
    if not re.fullmatch(r"lockin-ci-[0-9a-f]{32}", project):
        raise RuntimeError("Refusing an invalid isolated project identity")
    expected = ROOT / ".ci-state" / (project + ".env")
    if (
        ROOT / state["env_file"]
    ).resolve() != expected.resolve() or expected.is_symlink():
        raise RuntimeError("Refusing an environment path outside this project's state")
    return project, expected, environment(expected)


def compose(project: str, path: Path) -> list[str]:
    return [
        docker(),
        "compose",
        "--project-name",
        project,
        "--env-file",
        str(path),
        "-f",
        "compose.yaml",
        "-f",
        "compose.ci.yaml",
    ]


def cleanup() -> None:
    if not STATE.exists():
        print("No owned isolated infrastructure requires cleanup.", flush=True)
        return
    project, path, env = context()
    # No volume deletion flags: CI mounts are tmpfs, and developer volumes are untouched.
    authorized = (
        json.loads(STATE.read_text(encoding="utf-8")).get("authorized_cleanup") is True
    )
    if authorized:
        execute([*compose(project, path), "down", "--timeout", "30"], env)
        remaining = execute(
            [
                docker(),
                "ps",
                "-aq",
                "--filter",
                f"label=com.docker.compose.project={project}",
            ],
            env,
            show=False,
        ).strip()
        if remaining:
            raise RuntimeError(
                "Isolated containers remain; state retained for cleanup retry"
            )
    # Only the exact two files created by this runner may be removed.
    if path.resolve().parent != (ROOT / ".ci-state").resolve():
        raise RuntimeError("Unsafe state cleanup path")
    path.unlink()
    STATE.unlink()
    print(
        "Owned CI containers/network cleaned; developer databases and named volumes untouched.",
        flush=True,
    )


# Deterministic integration batches: whole test modules, assigned by name only.
# Every collected integration module must appear in exactly one batch; the union of
# batches must equal the complete collected inventory (see ``partition``).
BATCHES: dict[str, tuple[str, ...]] = {
    "intelligence": (
        "test_mastery_integration.py",
        "test_revision_integration.py",
    ),
    "learning": (
        "test_student_learning_integration.py",
        "test_assessment_integration.py",
        "test_governance_integration.py",
        "test_roadmap_integration.py",
        "test_content_integration.py",
        "test_roles_integration.py",
        "test_projects_integration.py",
        "test_portfolio_resume_integration.py",
        "test_github_portfolio_integration.py",
    ),
    "platform": (
        "test_authorization_integration.py",
        "test_operations_integration.py",
        "test_graph_integration.py",
        "test_integration.py",
        "test_consent_integration.py",
        "test_campus_integration.py",
        "test_identity_integration.py",
        "test_github_integration.py",
        "test_curriculum_integration.py",
    ),
    "planning": (
        "test_planning_integration.py",
        "test_career_switching_integration.py",
        "test_career_readiness_integration.py",
    ),
}
TESTS = "apps/api/tests"


def node_key(module: str, name: str) -> str:
    """Report-independent identity: ``test_x_integration::test_name[param]``."""
    return f"{module}::{name}"


def collect_inventory() -> dict[str, list[str]]:
    """Collect integration node IDs without any database; never uses credentials."""
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-c",
            "apps/api/pyproject.toml",
            TESTS,
            "-m",
            "integration",
            "--collect-only",
            "-q",
            "-p",
            "no:cacheprovider",
        ],
        check=False,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    if result.returncode:
        print(result.stdout + result.stderr, file=sys.stderr, flush=True)
        raise RuntimeError("Integration inventory collection failed")
    return parse_inventory(result.stdout)


def parse_inventory(output: str) -> dict[str, list[str]]:
    inventory: dict[str, list[str]] = {}
    # Node IDs are relative to the apps/api rootdir: ``tests/<module>::<name>``.
    for line in output.splitlines():
        if "::" not in line:
            continue
        path, name = line.split("::", 1)
        module = path.removeprefix("tests/")
        if module == path or "/" in module or not module.endswith(".py"):
            raise RuntimeError("Unexpected integration node identity")
        inventory.setdefault(module, []).append(name)
    if not inventory:
        raise RuntimeError("Integration inventory is empty")
    return inventory


def partition(
    inventory: dict[str, list[str]],
    batches: dict[str, tuple[str, ...]] | None = None,
    required: set[str] | None = None,
) -> dict[str, set[str]]:
    """Prove an exact partition and return each batch's expected node keys."""
    batches = BATCHES if batches is None else batches
    assigned = [module for modules in batches.values() for module in modules]
    if len(assigned) != len(set(assigned)):
        raise RuntimeError("Integration module assigned to more than one batch")
    if any(not modules for modules in batches.values()):
        raise RuntimeError("Integration batch is empty")
    missing = set(assigned) - set(inventory)
    if missing:
        raise RuntimeError(
            "Integration batch names a module without collected tests: "
            + ", ".join(sorted(missing))
        )
    unassigned = set(inventory) - set(assigned)
    if unassigned:
        raise RuntimeError(
            "Collected integration module is not assigned to a batch: "
            + ", ".join(sorted(unassigned))
        )
    expected: dict[str, set[str]] = {}
    for batch, modules in batches.items():
        keys = [
            node_key(module.removesuffix(".py"), name)
            for module in modules
            for name in inventory[module]
        ]
        if len(keys) != len(set(keys)):
            raise RuntimeError("Duplicate integration node identity")
        expected[batch] = set(keys)
    union = set().union(*expected.values())
    if len(union) != sum(len(keys) for keys in expected.values()) or len(union) != sum(
        len(names) for names in inventory.values()
    ):
        raise RuntimeError("Integration batch union does not equal the inventory")
    names = {key.split("::", 1)[1] for key in union}
    if required is not None and not required <= names:
        raise RuntimeError("Required integration tests missing from inventory")
    return expected


def report_keys(report: Path) -> list[str]:
    return [
        node_key(
            case.attrib.get("classname", "").rsplit(".", 1)[-1],
            case.attrib.get("name", ""),
        )
        for case in ET.parse(report).getroot().iter("testcase")
    ]


def verify_inventory(report: Path, expected: set[str]) -> None:
    keys = report_keys(report)
    if len(keys) != len(set(keys)) or set(keys) != expected:
        raise RuntimeError(
            "Integration report inventory does not equal the expected collection"
        )


def run_tests(
    env: dict[str, str],
    batch: str | None = None,
    expected: set[str] | None = None,
) -> None:
    report = ROOT / (
        f"reports/integration-{batch}.xml" if batch else "reports/integration.xml"
    )
    report.parent.mkdir(exist_ok=True)
    paths = [f"{TESTS}/{module}" for module in BATCHES[batch]] if batch else [TESTS]
    try:
        execute(
            [
                sys.executable,
                "-m",
                "pytest",
                "-c",
                "apps/api/pyproject.toml",
                *paths,
                "-m",
                "integration",
                "-W",
                "error",
                "-p",
                "no:cacheprovider",
                "--tb=short",
                "-rP",
                "--basetemp",
                str(
                    Path(tempfile.gettempdir())
                    / ("lockin-integration-" + uuid.uuid4().hex)
                ),
                f"--junitxml={report.relative_to(ROOT).as_posix()}",
            ],
            env,
        )
        verify_junit(report, minimum=len(expected) if batch and expected else 401)
        required = {
            "test_revision_atomic_rollback_and_validation_identity_not_reserved",
            "test_revision_concurrent_distinct_commands_enforce_cas",
            "test_revision_concurrent_distinct_initialize_and_report",
            "test_revision_database_guard_rejects_ineligible_sources",
            "test_revision_database_midnight_dst_leap_and_invalid_zone",
            "test_revision_deferred_commit_failure_and_multiple_transitions",
            "test_revision_exact_history_bound_and_measured_replay",
            "test_revision_excluded_modes_never_initialize_or_become_mastery[diagnostic-0]",
            "test_revision_excluded_modes_never_initialize_or_become_mastery[independent-1]",
            "test_revision_excluded_modes_never_initialize_or_become_mastery[practice-0]",
            "test_revision_excluded_modes_never_initialize_or_become_mastery[revision-0]",
            "test_revision_five_persisted_subject_journeys[Data structures and algorithms]",
            "test_revision_five_persisted_subject_journeys[Full-stack web development]",
            "test_revision_five_persisted_subject_journeys[Java programming]",
            "test_revision_five_persisted_subject_journeys[Mathematics and machine learning]",
            "test_revision_five_persisted_subject_journeys[Python programming]",
            "test_revision_historical_reporting_reproducibility_and_idempotency",
            "test_revision_initialization_exact_provenance_and_unknown",
            "test_revision_late_initialization_creates_factual_report_revision",
            "test_revision_migration_cycle_preserves_mastery",
            "test_revision_permanent_retry_conflict_expiry_and_current_projection",
            "test_revision_queue_filters_cursors_mastery_and_fresh_resources",
            "test_revision_read_only_roadmap_and_retired_content",
            "test_revision_real_review_early_reschedule_and_exact_outcome",
            "test_revision_report_timezone_change_future_cutoff_and_namespaces",
            "test_revision_runtime_fence_and_reprovision",
            "test_revision_schedule_report_bounds_and_batched_measurements",
            "test_revision_source_ownership_and_student_isolation",
            "test_revision_storage_ceilings_exact_and_plus_one",
            "test_revision_synchronized_concurrent_commands[initialize]",
            "test_revision_synchronized_concurrent_commands[report]",
            "test_revision_synchronized_concurrent_commands[reschedule]",
            "test_revision_synchronized_concurrent_commands[review]",
            "test_mastery_concurrent_atomic_grading_retries",
            "test_mastery_five_subject_persisted_synthetic_journeys",
            "test_mastery_stale_revision_and_other_model_pending_projection",
            "test_mastery_account_eligibility[deleted]",
            "test_mastery_account_eligibility[deletion_pending]",
            "test_mastery_account_eligibility[missing]",
            "test_mastery_account_eligibility[pending]",
            "test_mastery_account_eligibility[suspended]",
            "test_mastery_ambiguous_attribution_keeps_legitimate_grade",
            "test_mastery_append_only_evidence_and_estimate_revision_guard",
            "test_mastery_assisted_modes_and_lifetime_item_deduplication",
            "test_mastery_atomic_grade_and_impossible_observation_rollback",
            "test_mastery_concurrent_duplicate_delivery",
            "test_mastery_concurrent_stable_item_first_committer_wins",
            "test_mastery_evidence_constraints_owner_and_exact_provenance",
            "test_mastery_exact_resource_bound_and_measured_workloads",
            "test_mastery_idempotent_source_and_retired_content_replay",
            "test_mastery_late_evidence_temporal_order_and_historical_models",
            "test_mastery_migration_cycle_preserves_sources",
            "test_mastery_model_configuration_canonical_and_immutable",
            "test_mastery_new_admission_rejects_retired_source",
            "test_mastery_outer_transaction_rollback_and_standalone_backfill",
            "test_mastery_owner_isolation_and_unsupported_sources",
            "test_mastery_read_only_roadmap_snapshot_projection",
            "test_mastery_runtime_permission_fence_and_reprovision",
            "test_mastery_safe_diagnostics_and_pagination",
            "test_transaction_shared_connection_rejected",
            "test_transaction_physical_boundary[commit]",
            "test_transaction_physical_boundary[rollback]",
            "test_transaction_physical_boundary[replacement]",
            "test_transaction_physical_boundary[savepoint]",
            "test_transaction_unexpected_cleanup",
            "test_transaction_external_session_before_install",
            "test_transaction_external_savepoint_interference[rollback]",
            "test_transaction_external_savepoint_interference[release]",
            "test_transaction_all_exception_paths[1-ValueError]",
            "test_transaction_all_exception_paths[2-ValueError]",
            "test_transaction_all_exception_paths[3-ValueError]",
            "test_transaction_all_exception_paths[3-TypeError]",
            "test_transaction_all_exception_paths[1-OSError]",
            "test_transaction_all_exception_paths[3-KeyboardInterrupt]",
            "test_transaction_all_exception_paths[1-CancelledError]",
            "test_transaction_verification_mismatch[installation]",
            "test_transaction_verification_mismatch[cleanup]",
            "test_transaction_primary_error_survives_cleanup[ValueError]",
            "test_transaction_primary_error_survives_cleanup[KeyboardInterrupt]",
            "test_transaction_discard_failure_fallback[connection]",
            "test_transaction_discard_failure_fallback[session]",
            "test_transaction_pool_unexpected_failure[checkout-ValueError]",
            "test_transaction_pool_unexpected_failure[checkout-OSError]",
            "test_transaction_pool_unexpected_failure[reset-ValueError]",
            "test_transaction_pool_unexpected_failure[reset-OSError]",
            "test_transaction_supported_service_savepoints",
            "test_transaction_anonymous_after_failure",
            "test_transaction_premature_commit_rolls_back_write[session]",
            "test_transaction_premature_commit_rolls_back_write[connection]",
            "test_authorization_ownership_and_default_denial",
            "test_authorization_inactive_accounts[pending]",
            "test_authorization_inactive_accounts[suspended]",
            "test_authorization_inactive_accounts[deletion_pending]",
            "test_authorization_inactive_accounts[deleted]",
            "test_authorization_inactive_accounts[missing]",
            "test_authorization_epoch_and_consent",
            "test_authorization_connection_reuse_and_cleanup",
            "test_authorization_context_failures[installation]",
            "test_authorization_context_failures[cleanup]",
            "test_authorization_pool_reset_failure[checkout]",
            "test_authorization_pool_reset_failure[reset]",
            "test_authorization_ended_transaction_rejected[commit]",
            "test_authorization_ended_transaction_rejected[rollback]",
            "test_authorization_ended_transaction_rejected[failed_sql]",
            "test_authorization_lifecycle_lock_boundary",
            "test_authorization_rls_predicates_and_forgery",
            "test_authorization_rls_columns_owner_and_force",
            "test_authorization_permission_fence_and_reprovision",
            "test_migration_upgrade_downgrade_repeated_upgrade",
            "test_authenticated_runtime_and_vector",
            "test_migration_owner_and_default_dml_privileges",
            "test_real_cache_ping_and_unique_key_cleanup",
            "test_real_readiness_and_unavailable_dependencies",
            "test_graph_integrity_and_atomicity",
            "test_graph_permissions_and_reprovision",
            "test_graph_opposing_edges",
            "test_graph_publication_mutation_retirement_races",
            "test_graph_database_exact_limits",
            "test_identity_atomic_provisioning",
            "test_identity_lifecycle_and_epochs",
            "test_identity_database_constraints",
            "test_identity_runtime_denial_and_rls",
            "test_identity_provisioner_rerun",
            "test_identity_concurrent_provisioning_and_epoch",
            "test_identity_migration_cycle",
            "test_consent_schema_constraints",
            "test_consent_ordering_and_effective_policy",
            "test_consent_idempotent_historical_receipts",
            "test_consent_concurrent_identical_requests",
            "test_consent_concurrent_conflicting_requests",
            "test_consent_concurrent_grants",
            "test_consent_conflicting_request_orders[True]",
            "test_consent_conflicting_request_orders[False]",
            "test_consent_grant_withdrawal_races[True]",
            "test_consent_grant_withdrawal_races[False]",
            "test_consent_lifecycle_serialization[True]",
            "test_consent_lifecycle_serialization[False]",
            "test_consent_account_states[pending]",
            "test_consent_account_states[suspended]",
            "test_consent_account_states[deletion_pending]",
            "test_consent_account_states[deleted]",
            "test_consent_account_states[missing]",
            "test_consent_rollback_savepoints_and_timeouts",
            "test_consent_database_generation_and_append_only",
            "test_consent_database_failure_savepoint",
            "test_consent_revision_overflow",
            "test_consent_runtime_denial_and_rls",
            "test_consent_provisioner_rerun",
            "test_consent_migration_cycle",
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
            "test_role_schema_constraints",
            "test_role_version_lifecycle",
            "test_role_publication_and_graph_binding",
            "test_role_optional_requirements",
            "test_role_concurrent_edits_and_publication",
            "test_role_transaction_rollback",
            "test_role_runtime_denial_and_reprovision",
            "test_role_migration_cycle",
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
            "test_roadmap_published_catalog_and_all_kinds",
            "test_roadmap_optional_and_exact_effort",
            "test_roadmap_draft_retired_and_license_exclusion",
            "test_roadmap_historical_versions_and_exact_pins",
            "test_roadmap_graph_compatibility_and_retirement",
            "test_roadmap_provenance_and_reference_gates",
            "test_roadmap_private_projection_exclusions",
            "test_roadmap_bounded_queries_and_overflow",
            "test_roadmap_readonly_transaction_and_snapshot",
            "test_roadmap_deterministic_read_and_no_writes",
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
            "test_learning_current_eligibility_rejected[draft]",
            "test_learning_current_eligibility_rejected[retired]",
            "test_learning_current_eligibility_rejected[reviewer_suspended]",
            "test_learning_database_state_and_completion_guards",
            "test_learning_snapshot_database_quota_and_storage",
            "test_learning_schema_constraints_and_snapshot_immutability",
            "test_learning_enrollment_lifecycle_and_one_open_slot",
            "test_learning_concurrent_enrollment_creation",
            "test_learning_ineligible_accounts[pending]",
            "test_learning_ineligible_accounts[suspended]",
            "test_learning_ineligible_accounts[deletion_pending]",
            "test_learning_ineligible_accounts[deleted]",
            "test_learning_ownership_bound_capability_and_cleanup",
            "test_learning_capture_retirement_and_replacement_rejected",
            "test_learning_snapshot_replay_after_role_and_content_retirement",
            "test_learning_exploration_preserves_active_enrollment",
            "test_learning_standalone_all_content_kinds[interview]",
            "test_learning_standalone_all_content_kinds[lesson]",
            "test_learning_standalone_all_content_kinds[paper]",
            "test_learning_standalone_all_content_kinds[problem]",
            "test_learning_standalone_all_content_kinds[project]",
            "test_learning_standalone_all_content_kinds[quiz]",
            "test_learning_standalone_all_content_kinds[video]",
            "test_learning_standalone_all_content_kinds[visualizer]",
            "test_learning_video_seeks_replay_and_monotone_completion",
            "test_learning_stale_and_concurrent_progress_updates",
            "test_learning_retirement_replacement_history_and_resume",
            "test_learning_roadmap_shared_resource_and_optional_activity",
            "test_learning_empty_and_missing_resource_paths_not_complete",
            "test_learning_synthetic_journeys[Python programming]",
            "test_learning_synthetic_journeys[Data structures and algorithms]",
            "test_learning_synthetic_journeys[Full-stack web development]",
            "test_learning_atomic_rollback_idempotency_and_events",
            "test_learning_private_projection_and_bounded_history_queries",
            "test_learning_runtime_permission_fence_and_reprovision",
            "test_learning_migration_cycle_preserves_catalog_and_operations",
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
            "test_switch_caller_rollback",
            "test_switch_concurrent_catalog_retirement",
            "test_switch_concurrent_confirmations[different]",
            "test_switch_concurrent_confirmations[replay]",
            "test_switch_concurrent_confirmations[same]",
            "test_switch_concurrent_writers[mastery]",
            "test_switch_concurrent_writers[pause]",
            "test_switch_concurrent_writers[plan]",
            "test_switch_concurrent_writers[resume]",
            "test_switch_cross_student",
            "test_switch_data_science_to_full_stack",
            "test_switch_db_guards_and_permissions",
            "test_switch_expiry[after]",
            "test_switch_expiry[at]",
            "test_switch_expiry[before]",
            "test_switch_expiry_during_processing",
            "test_switch_inactive_and_revision_change",
            "test_switch_measured_preview_and_confirm",
            "test_switch_migration_cycle",
            "test_switch_preserves_all_history_and_requires_new_plan_confirmation",
            "test_switch_replay_and_consumption",
            "test_switch_rollback[consume]",
            "test_switch_rollback[insert]",
            "test_switch_rollback[outbox]",
            "test_switch_rollback[plan]",
            "test_switch_rollback[transition]",
            "test_switch_software_to_ai_ml",
            "test_switch_software_to_data_science",
            "test_switch_stale_content",
            "test_switch_stale_mastery",
            "test_switch_stale_plan",
            "test_switch_stale_target_and_selection",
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
            "test_readiness_activity_and_plans_are_not_evidence",
            "test_readiness_assisted_attempt_is_excluded",
            "test_readiness_changes_no_student_state_or_report",
            "test_readiness_concurrent_career_switch",
            "test_readiness_concurrent_role_retirement",
            "test_readiness_curriculum_mapping_is_not_evidence",
            "test_readiness_due_review_is_an_action_only",
            "test_readiness_enrollment_pins_and_revision",
            "test_readiness_is_live_and_new_evidence_changes_the_fingerprint",
            "test_readiness_maximum_role_and_measurements",
            "test_readiness_models_are_never_mixed",
            "test_readiness_no_evidence_for_every_career",
            "test_readiness_rejects_changed_target_and_selection",
            "test_readiness_retired_role_only_through_enrollment",
            "test_readiness_same_evidence_different_careers",
            "test_readiness_serializes_with_mastery_and_enrollment_changes",
            "test_readiness_student_isolation",
            "test_readiness_substantial_and_mixed_mastery",
            "test_readiness_survives_career_switch",
            "test_readiness_unmet_prerequisites_and_missing_resources",
            "test_readiness_three_of_ten_is_not_complete_readiness",
            "test_readiness_duplicate_evidence_does_not_change_metrics",
            "test_curriculum_account_lifecycle_and_roles",
            "test_curriculum_ai_ml_journey_optional_and_prerequisites",
            "test_curriculum_comparison_changes_no_student_state_or_plan",
            "test_curriculum_comparison_serializes_with_mastery_and_revision",
            "test_curriculum_concurrent_membership_revocation",
            "test_curriculum_concurrent_revisions_and_stale_commands",
            "test_curriculum_current_page_is_stable_and_ordered",
            "test_curriculum_data_science_with_missing_requirements",
            "test_curriculum_database_rejects_invalid_identity_owner_and_values",
            "test_curriculum_failed_creation_rolls_back_everything",
            "test_curriculum_history_survives_career_switch",
            "test_curriculum_idempotent_replay_and_conflict",
            "test_curriculum_identical_titles_and_exact_history",
            "test_curriculum_incomplete_mapping_cannot_commit[excess]",
            "test_curriculum_incomplete_mapping_cannot_commit[none]",
            "test_curriculum_incomplete_mapping_cannot_commit[partial]",
            "test_curriculum_institution_authoring_and_isolation",
            "test_curriculum_institution_subject_limit",
            "test_curriculum_mapping_limit_exact_and_plus_one",
            "test_curriculum_maximum_selection_and_measurements",
            "test_curriculum_migration_cycle_preserves_prior_data",
            "test_curriculum_observed_mastery_is_separate_from_mapping[insufficient]",
            "test_curriculum_observed_mastery_is_separate_from_mapping[sufficient]",
            "test_curriculum_rejects_invalid_selection_and_target",
            "test_curriculum_requires_active_institution[retired]",
            "test_curriculum_requires_active_institution[suspended]",
            "test_curriculum_requires_active_membership[pending]",
            "test_curriculum_requires_active_membership[revoked]",
            "test_curriculum_requires_active_membership[suspended]",
            "test_curriculum_runtime_permission_fence_and_reprovision",
            "test_curriculum_software_engineering_journey",
            "test_curriculum_student_isolation",
            "test_curriculum_subject_limit_is_atomic_and_ignores_versions",
            "test_curriculum_versions_are_sealed_in_the_database",
            "test_projects_career_switching_and_readiness_mastery_boundaries",
            "test_projects_concurrency_matrix",
            "test_projects_history_preserved_on_retirement_and_replacement",
            "test_projects_idempotency_permanent_command_rollback_and_isolation",
            "test_projects_j9_milestone_limit",
            "test_projects_j9_enrollment_limit",
            "test_projects_j9_final_slot_races",
            "test_projects_j9_lifecycle_outbox",
            "test_projects_max_catalog_and_performance_measurements",
            "test_projects_migration_downgrade_and_reupgrade",
            "test_projects_schema_guards_fks_rls_and_runtime_fence",
            "test_projects_selection_unordered_milestones_resubmission_and_review",
            "test_projects_synthetic_career_recommendations_and_gap_ranking",
            "test_projects_unavailable_capabilities_and_projection",
            "test_portfolio_resume_concurrency_matrix",
            "test_portfolio_resume_journeys_versioning_retirement_and_boundaries",
            "test_portfolio_resume_migration_downgrade_and_reupgrade",
            "test_portfolio_resume_p10_outbox_events_atomicity_and_replay",
            "test_portfolio_resume_p10_section_limits_generation_and_export",
            "test_portfolio_resume_performance_measurements",
            "test_portfolio_resume_provenance_sources_isolation_and_archival",
            "test_portfolio_resume_schema_guards_fks_rls_and_runtime_fence",
            "test_portfolio_resume_share_links_consent_ttl_and_replay",
            "test_portfolio_resume_unicode_canonical_128kib_and_rollback",
            "test_github_schema_and_migration_cycle",
            "test_github_consent_connection_and_permanent_replay",
            "test_github_concurrent_subject_ownership",
            "test_github_reauthorization_and_selection_reset",
            "test_github_revocation_inactive_and_terminal[suspended]",
            "test_github_revocation_inactive_and_terminal[deletion_pending]",
            "test_github_selection_and_access_denial",
            "test_github_attribution_rename_and_incremental",
            "test_github_concurrent_sync_and_stale_worker",
            "test_github_inflight_invalidation[withdraw]",
            "test_github_inflight_invalidation[suspend]",
            "test_github_inflight_invalidation[disconnect]",
            "test_github_inflight_invalidation[selection]",
            "test_github_rollback_and_atomic_checkpoint",
            "test_github_retry_hints_and_other_jobs",
            "test_github_interrupted_recovery_and_terminal_reconciliation",
            "test_github_retry_and_incomplete_windows",
            "test_github_owner_isolation_and_pagination",
            "test_github_batch_measurements",
            "test_github_reconciliation_rollback_and_epoch_fence",
            "test_github_limits_and_denial_on_incomplete_response",
            "test_github_portfolio_source_change_race",
            "test_github_portfolio_private_snapshot_and_preview",
            "test_github_portfolio_immutable_stale_and_disconnect",
            "test_github_portfolio_access_and_owner_isolation",
            "test_github_portfolio_concurrent_selection_and_frozen_resume",
            "test_github_portfolio_preview_limit",
        }
        present = {
            c.attrib.get("name") for c in ET.parse(report).getroot().iter("testcase")
        }
        if expected is not None:
            required &= {key.split("::", 1)[1] for key in expected}
        if not required.issubset(present):
            raise RuntimeError("Required integration tests missing from report")
        if expected is not None:
            verify_inventory(report, expected)
    finally:
        if report.exists():
            content = report.read_text(encoding="utf-8")
            sanitized = redact(content, env)
            if sanitized != content:
                report.write_text(sanitized, encoding="utf-8")
                raise RuntimeError(
                    "Sensitive generated credentials were redacted from the test report; gate failed"
                )


def smoke() -> None:
    # App imports occur only in the configured subprocess, never during cleanup.
    from fastapi.testclient import TestClient
    from lockin_api.cache.client import create_cache_client
    from lockin_api.core.config import load_settings
    from lockin_api.db.engine import create_database_engine
    from lockin_api.main import create_app
    from sqlalchemy import text

    settings = load_settings()
    engine = create_database_engine(settings)
    cache = create_cache_client(settings)
    try:
        with engine.connect() as connection:
            assert (
                connection.execute(text("SELECT current_user")).scalar_one()
                == "lockin_app"
            )
            version = connection.execute(text("SHOW server_version")).scalar_one()
            assert version.startswith("17.12")
            assert (
                connection.execute(
                    text("SELECT extversion FROM pg_extension WHERE extname='vector'")
                ).scalar_one()
                == "0.8.7"
            )
        assert cache.ping()
        with TestClient(create_app(settings)) as client:
            assert client.get("/health/ready").status_code == 200
        print(
            "PostgreSQL 17.12, vector 0.8.7, Valkey PING and application readiness verified."
        )
    finally:
        try:
            cache.close()
        finally:
            engine.dispose()


def required_names() -> set[str]:
    """The explicit required-name allowlist literal inside ``run_tests``."""
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    return next(
        ast.literal_eval(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "required" for t in node.targets)
    )


def plan_batches(selected: str | None) -> dict[str, set[str]]:
    expected = partition(collect_inventory(), required=required_names())
    if selected is not None and selected not in expected:
        raise RuntimeError("Unknown integration batch")
    print(
        "Integration partition verified: "
        + ", ".join(f"{name}={len(keys)}" for name, keys in expected.items())
        + f"; total={sum(len(keys) for keys in expected.values())}",
        flush=True,
    )
    return expected


def merge_reports(expected: dict[str, set[str]]) -> None:
    """Merge every batch report and prove the union equals the full inventory."""
    merged = ET.Element("testsuites")
    for batch in expected:
        path = ROOT / f"reports/integration-{batch}.xml"
        if not path.is_file():
            raise RuntimeError(f"Integration report missing for batch {batch}")
        root = ET.parse(path).getroot()
        suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
        merged.extend(suites)
    target = ROOT / "reports/integration.xml"
    ET.ElementTree(merged).write(target, encoding="utf-8", xml_declaration=True)
    total = set().union(*expected.values())
    verify_junit(target, minimum=max(401, len(total)))
    verify_inventory(target, total)
    if not required_names() <= {key.split("::", 1)[1] for key in total}:
        raise RuntimeError("Required integration tests missing from report")


def isolated_all() -> None:
    expected = plan_batches(None)
    timings: dict[str, float] = {}
    for batch, keys in expected.items():
        started = time.monotonic()
        isolated(batch, keys)
        timings[batch] = round(time.monotonic() - started, 1)
        print(f"Integration batch {batch}: {timings[batch]}s wall", flush=True)
    merge_reports(expected)
    (ROOT / "reports/integration-timings.json").write_text(
        json.dumps(timings, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"Integration batches passed; merged {sum(map(len, expected.values()))} identities",
        flush=True,
    )


def isolated(batch: str | None = None, expected: set[str] | None = None) -> None:
    if batch is not None and expected is None:
        expected = plan_batches(batch)[batch]
    if STATE.exists():
        raise RuntimeError(
            "An isolated run already has state; run explicit cleanup before retrying"
        )
    identity = uuid.uuid4().hex
    project = "lockin-ci-" + identity
    database = "lockin_test_ci_" + identity
    path = ROOT / ".ci-state" / (project + ".env")
    path.parent.mkdir(exist_ok=True)
    values = {
        "POSTGRES_HOST": "127.0.0.1",
        "POSTGRES_DB": database,
        "POSTGRES_USER": "lockin_ci_admin",
        "POSTGRES_PASSWORD": secrets.token_urlsafe(32),
        "POSTGRES_PORT": "0",
        "VALKEY_PORT": "0",
        "APP_ENV": "testing",
        "APP_DEBUG": "false",
        "CORS_ORIGINS": "[]",
        "LOG_LEVEL": "INFO",
        "CACHE_KEY_NAMESPACE": "lockin:test:ci:" + identity,
        "LOCKIN_RUN_INTEGRATION": "1",
        "LOCKIN_CI_APP_PASSWORD": secrets.token_urlsafe(32),
        "LOCKIN_CI_MIGRATION_PASSWORD": secrets.token_urlsafe(32),
    }
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
        stream.write(
            "\n".join(f"{key}={value}" for key, value in values.items()) + "\n"
        )
    with STATE.open("x", encoding="utf-8") as stream:
        json.dump(
            {
                "project": project,
                "env_file": str(path.relative_to(ROOT)),
                "authorized_cleanup": False,
            },
            stream,
        )
    try:
        env = environment(path)
        arguments = compose(project, path)
        if (
            execute(
                [docker(), "info", "--format", "{{.OSType}}"], env, show=False
            ).strip()
            != "linux"
        ):
            raise RuntimeError("Linux containers are required")
        if execute(
            [
                docker(),
                "ps",
                "-aq",
                "--filter",
                f"label=com.docker.compose.project={project}",
            ],
            env,
            show=False,
        ).strip():
            raise RuntimeError("Refusing to reuse existing project containers")
        config = json.loads(
            execute([*arguments, "config", "--format", "json"], env, show=False)
        )
        if config.get("volumes") or any(
            mount["type"] == "volume"
            for service in config["services"].values()
            for mount in service.get("volumes", [])
        ):
            raise RuntimeError("Isolated integration must not attach named volumes")
        for service in config["services"].values():
            if "@sha256:" not in service["image"] or any(
                port.get("host_ip") != "127.0.0.1" for port in service["ports"]
            ):
                raise RuntimeError("Image pin or loopback binding missing")
        execute([*arguments, "pull", "--quiet"], env)
        STATE.write_text(
            json.dumps(
                {
                    "project": project,
                    "env_file": str(path.relative_to(ROOT)),
                    "authorized_cleanup": True,
                }
            ),
            encoding="utf-8",
        )
        execute([*arguments, "up", "-d", "--wait", "--wait-timeout", "120"], env)
        for service, port, key in [
            ("postgres", "5432", "POSTGRES_PORT"),
            ("valkey", "6379", "VALKEY_PORT"),
        ]:
            binding = execute(
                [*arguments, "port", service, port], env, show=False
            ).strip()
            if not binding.startswith("127.0.0.1:"):
                raise RuntimeError("Unexpected published address")
            values[key] = binding.rsplit(":", 1)[1]
        values["APPLICATION_DATABASE_URL"] = (
            f"postgresql+psycopg://lockin_app:{values['LOCKIN_CI_APP_PASSWORD']}@127.0.0.1:{values['POSTGRES_PORT']}/{database}"
        )
        values["MIGRATION_DATABASE_URL"] = (
            f"postgresql+psycopg://lockin_migrator:{values['LOCKIN_CI_MIGRATION_PASSWORD']}@127.0.0.1:{values['POSTGRES_PORT']}/{database}"
        )
        values["REDIS_URL"] = f"redis://127.0.0.1:{values['VALKEY_PORT']}/0"
        with path.open("w", encoding="utf-8", newline="\n") as stream:
            stream.write(
                "\n".join(f"{key}={value}" for key, value in values.items()) + "\n"
            )
        env = environment(path)
        execute([sys.executable, "-m", "lockin_api.db.provision"], env)
        for operation in (["upgrade", "head"], ["check"]):
            execute(
                [
                    sys.executable,
                    "-m",
                    "alembic",
                    "-c",
                    "database/alembic.ini",
                    *operation,
                ],
                env,
            )
        execute([sys.executable, "-m", "scripts.integration", "smoke"], env)
        run_tests(env, batch, expected)
    finally:
        cleanup()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=["isolated", "cleanup", "smoke", "verify-partition"]
    )
    parser.add_argument("--batch", choices=sorted(BATCHES))
    args = parser.parse_args()
    try:
        if args.command == "isolated":
            if args.batch:
                isolated(args.batch)
            else:
                isolated_all()
        elif args.command == "verify-partition":
            plan_batches(args.batch)
        else:
            {"cleanup": cleanup, "smoke": smoke}[args.command]()
    except (
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        subprocess.SubprocessError,
    ) as error:
        # Errors from command execution have already been sanitized; no environment dumps.
        print(
            f"Isolated integration failed ({type(error).__name__}). Check sanitized command output and owned state.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
