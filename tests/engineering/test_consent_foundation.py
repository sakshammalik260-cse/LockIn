"""NFR-01/06: required consent cases cannot disappear behind an adequate count."""

import ast
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from scripts import integration


def required_cases() -> set[str]:
    module = ast.parse(Path(integration.__file__).read_text())
    return next(
        ast.literal_eval(node.value)
        for node in ast.walk(module)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "required" for t in node.targets)
    )


@pytest.mark.parametrize(
    "missing",
    [
        "test_identity_runtime_denial_and_rls",
        "test_authorization_context_failures[cleanup]",
        "test_consent_grant_withdrawal_races[False]",
    ],
)
def test_required_integration_identity_cannot_be_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    monkeypatch.setattr(integration, "ROOT", tmp_path)
    cases = required_cases()
    assert missing in cases

    def execute(*args, **kwargs):
        suite = ET.Element("testsuite")
        for name in (cases - {missing}) | {"unrelated_passing_case"}:
            ET.SubElement(suite, "testcase", name=name)
        ET.ElementTree(suite).write(tmp_path / "reports/integration.xml")

    monkeypatch.setattr(integration, "execute", execute)
    with pytest.raises(RuntimeError, match="Required integration tests missing"):
        integration.run_tests({})
