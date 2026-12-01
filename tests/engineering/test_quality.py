"""Regression tests for fail-closed CI gates and owned-resource cleanup."""

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from scripts import ci_tools, integration
from scripts.audit_python import inspect_results
from scripts.quality import verify_junit


def test_junit_accepts_completed_tests(tmp_path: Path) -> None:
    report = tmp_path / "tests.xml"
    report.write_text(
        '<testsuites><testsuite><testcase name="passed"/></testsuite></testsuites>'
    )
    assert verify_junit(report) == 1


@pytest.mark.parametrize("status", ["skipped", "failure", "error"])
def test_junit_rejects_nonpassing_results(tmp_path: Path, status: str) -> None:
    report = tmp_path / "tests.xml"
    report.write_text(
        f'<testsuite><testcase name="infrastructure"><{status}/></testcase></testsuite>'
    )
    with pytest.raises(RuntimeError, match="no skips"):
        verify_junit(report)


def test_junit_rejects_empty_and_insufficient_selection(tmp_path: Path) -> None:
    report = tmp_path / "tests.xml"
    report.write_text("<testsuite/>")
    with pytest.raises(RuntimeError, match="Expected at least"):
        verify_junit(report, minimum=5)
    report.write_text("<testsuite><testcase/></testsuite>")
    with pytest.raises(RuntimeError, match="Expected at least"):
        verify_junit(report, minimum=5)


def test_junit_requires_readable_report(tmp_path: Path) -> None:
    report = tmp_path / "tests.xml"
    with pytest.raises(FileNotFoundError):
        verify_junit(report)
    report.write_text("not XML")
    with pytest.raises(ET.ParseError):
        verify_junit(report)


@pytest.mark.parametrize(
    "results", [None, [], [{}, {}], [None], [{"next_page_token": "more"}]]
)
def test_advisory_gate_rejects_incomplete_results(results: object) -> None:
    with pytest.raises(ValueError):
        inspect_results([{"name": "example", "version": "1"}], results)


def test_advisory_gate_reports_findings() -> None:
    assert inspect_results(
        [{"name": "example", "version": "1"}], [{"vulns": [{"id": "OSV-example"}]}]
    ) == [{"name": "example", "version": "1", "advisories": ["OSV-example"]}]
    assert inspect_results([{"name": "example", "version": "1"}], [{}]) == []
    with pytest.raises(TypeError):
        inspect_results([{"name": "example", "version": "1"}], [{"vulns": "invalid"}])


def state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, authorized: bool = False
) -> tuple[Path, Path]:
    monkeypatch.setattr(integration, "ROOT", tmp_path)
    directory = tmp_path / ".ci-state"
    directory.mkdir()
    path = directory / ("lockin-ci-" + "0" * 32 + ".env")
    path.write_text("POSTGRES_PASSWORD=synthetic-unit-value\n")
    record = directory / "context.json"
    record.write_text(
        json.dumps(
            {
                "project": "lockin-ci-" + "0" * 32,
                "env_file": str(path.relative_to(tmp_path)),
                "authorized_cleanup": authorized,
            }
        )
    )
    monkeypatch.setattr(integration, "STATE", record)
    return record, path


def test_cleanup_before_resource_ownership_never_calls_docker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record, path = state(tmp_path, monkeypatch)
    execute = MagicMock(side_effect=AssertionError("Docker must not run"))
    monkeypatch.setattr(integration, "execute", execute)
    integration.cleanup()
    execute.assert_not_called()
    assert not record.exists() and not path.exists()


def test_cleanup_failure_retains_owned_state_for_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record, path = state(tmp_path, monkeypatch, authorized=True)
    monkeypatch.setattr(integration, "docker", lambda: "docker")
    monkeypatch.setattr(
        integration, "execute", MagicMock(side_effect=RuntimeError("cleanup failed"))
    )
    with pytest.raises(RuntimeError, match="cleanup failed"):
        integration.cleanup()
    assert record.exists() and path.exists()


def test_cleanup_rejects_non_ci_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record, _ = state(tmp_path, monkeypatch)
    record.write_text(json.dumps({"project": "lockin-local", "env_file": ".env"}))
    with pytest.raises(RuntimeError, match="identity"):
        integration.cleanup()


def test_cleanup_rejects_external_environment_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record, _ = state(tmp_path, monkeypatch)
    data = json.loads(record.read_text())
    data["env_file"] = "../outside.env"
    record.write_text(json.dumps(data))
    with pytest.raises(RuntimeError, match="outside"):
        integration.cleanup()


def test_existing_isolated_state_is_never_overwritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record, path = state(tmp_path, monkeypatch)
    before = record.read_bytes(), path.read_bytes()
    with pytest.raises(RuntimeError, match="already has state"):
        integration.isolated()
    assert before == (record.read_bytes(), path.read_bytes())


def test_generated_secrets_are_redacted() -> None:
    env = {
        "POSTGRES_PASSWORD": "bootstrap-unit-only",
        "LOCKIN_CI_APP_PASSWORD": "runtime-unit-only",
        "LOCKIN_CI_MIGRATION_PASSWORD": "migration-unit-only",
    }
    assert (
        integration.redact(
            "bootstrap-unit-only runtime-unit-only migration-unit-only", env
        )
        == "[REDACTED] [REDACTED] [REDACTED]"
    )


def test_download_checksum_failure_cannot_install_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ci_tools, "ROOT", tmp_path)
    folder = tmp_path / ".github"
    folder.mkdir()
    (folder / "ci-tools.json").write_text(
        json.dumps(
            {
                "actionlint": {
                    "version": "1",
                    "repository": "rhysd/actionlint",
                    "assets": {
                        "Linux-x86_64": {"file": "test.tar.gz", "sha256": "0" * 64}
                    },
                }
            }
        )
    )
    monkeypatch.setattr(ci_tools.platform, "system", lambda: "Linux")
    monkeypatch.setattr(ci_tools.platform, "machine", lambda: "x86_64")
    response = MagicMock()
    response.__enter__.return_value.read.return_value = b"untrusted download"
    monkeypatch.setattr(
        ci_tools.urllib.request, "urlopen", lambda *args, **kwargs: response
    )
    with pytest.raises(RuntimeError, match="checksum mismatch"):
        ci_tools.tool("actionlint")
    assert not (tmp_path / ".ci-tools/actionlint-1/actionlint").exists()


def test_ci_environment_drops_inherited_libpq_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PGHOSTADDR", "203.0.113.8")
    monkeypatch.setenv("PGPASSWORD", "synthetic-inherited-value")
    monkeypatch.setenv("POSTGRES_USER", "developer")
    path = tmp_path / "generated.env"
    path.write_text("POSTGRES_HOST=127.0.0.1\nPOSTGRES_USER=lockin_ci_admin\n")
    env = integration.environment(path)
    assert env["POSTGRES_HOST"] == "127.0.0.1"
    assert env["POSTGRES_USER"] == "lockin_ci_admin"
    assert not any(key.startswith("PG") for key in env)
