"""Run real tests in a fresh, disposable Compose project; never use developer data."""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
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


def run_tests(env: dict[str, str]) -> None:
    report = ROOT / "reports/integration.xml"
    report.parent.mkdir(exist_ok=True)
    try:
        execute(
            [
                sys.executable,
                "-m",
                "pytest",
                "-c",
                "apps/api/pyproject.toml",
                "apps/api/tests",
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
                "--junitxml=reports/integration.xml",
            ],
            env,
        )
        verify_junit(report, minimum=266)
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
        }
        present = {
            c.attrib.get("name") for c in ET.parse(report).getroot().iter("testcase")
        }
        if not required.issubset(present):
            raise RuntimeError("Required integration tests missing from report")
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


def isolated() -> None:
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
        run_tests(env)
    finally:
        cleanup()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["isolated", "cleanup", "smoke"])
    args = parser.parse_args()
    try:
        {"isolated": isolated, "cleanup": cleanup, "smoke": smoke}[args.command]()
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
