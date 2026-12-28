"""FR-18/NFR-01/03/06: migration 0018, domain boundaries and prior test lock."""

import ast
import hashlib
import json
import re

from alembic.config import Config
from alembic.script import ScriptDirectory
from lockin_api.db import models
from lockin_api.db.base import Base

from scripts import integration

ROOT = integration.ROOT
MIGRATION = ROOT / "database/migrations/versions/0018_projects.py"


def test_projects_approved_slice_and_migration_history() -> None:
    paths = sorted((ROOT / "database/migrations/versions").glob("*.py"))
    assert len(paths) == 20 and paths[17].name == "0018_projects.py"
    previous_16 = b"".join(p.read_bytes().replace(b"\r\n", b"\n") for p in paths[:16])
    assert (
        hashlib.sha256(previous_16).hexdigest()
        == "e5f5556198823a326fac7ac67c5dbe400b59aefcd6c1c8a322ee085c83be02a2"
    )
    chain = ScriptDirectory.from_config(Config("database/alembic.ini"))
    assert chain.get_heads() == ["0020"]
    assert chain.get_revision("0018").down_revision == "0017"
    assert len(models.__all__) == len(Base.metadata.tables) == 52
    assert {"lockin.project_enrollments", "lockin.project_artifacts"} <= set(
        Base.metadata.tables
    )
    for model in (models.ProjectEnrollment, models.ProjectArtifact):
        assert all(fk.ondelete == "NO ACTION" for fk in model.__table__.foreign_keys)


def test_projects_registry_matches_implementation() -> None:
    plan = json.loads(
        (ROOT / "docs/engineering/domain-migration-plan.json").read_text("utf-8")
    )
    entry = next(e for e in plan if e["proposed_revision"] == "0018")
    assert entry["tables_in_create_order"] == [
        "project_enrollments",
        "project_artifacts",
    ]
    assert entry["status"].startswith("IMPLEMENTED")
    owners = json.loads(
        (ROOT / "database/schemas/domain-ownership.json").read_text("utf-8")
    )
    rows = {row["table"]: row for row in owners}
    for table in entry["tables_in_create_order"]:
        assert rows[table]["proposed_owning_domain"] == "projects"
        assert rows[table]["status"].startswith("IMPLEMENTED")


def test_projects_migration_static_fences() -> None:
    text = MIGRATION.read_text(encoding="utf-8")
    downgrade = text[text.index("def downgrade") :]
    assert not re.search(r"drop\s+extension", downgrade, re.IGNORECASE)
    assert "drop table lockin.project_artifacts" in downgrade.lower()
    assert "drop table lockin.project_enrollments" in downgrade.lower()
    assert "%" not in text
    assert "metadata.create_all" not in text
    assert "SECURITY INVOKER" in text
    assert "ENABLE ROW LEVEL SECURITY" in text
    assert "CREATE POLICY" not in text.upper()
    assert (
        "REVOKE ALL ON lockin.project_enrollments, lockin.project_artifacts FROM PUBLIC, lockin_app"
        in text
    )


def test_projects_domain_boundaries_and_operations_unchanged() -> None:
    source = ROOT / "apps/api/src/lockin_api"
    allowed = ("lockin_api.projects", "lockin_api.catalog", "lockin_api.db")
    for path in (source / "projects").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
                "lockin_api."
            ):
                if (
                    path.name == "github.py"
                    and node.module == "lockin_api.integrations.contracts"
                ):
                    # FR-20/27 allow only the approved immutable source projection.
                    assert {item.name for item in node.names} == {
                        "GithubSnapshot",
                        "canonical",
                        "validate_fact",
                    }
                    continue
                assert (node.module or "").startswith(allowed), (
                    f"{path.name}: {node.module}"
                )
    for path in source.rglob("*.py"):
        if path.parent.name in {"projects", "workflows", "db"}:
            continue
        assert "lockin_api.projects" not in path.read_text("utf-8"), path.name
    # FR-18: Operations owns the registry and stays independent of Projects.
    from lockin_api.operations.contracts import EVENT_TYPES, SyntheticEvent

    assert EVENT_TYPES["project.enrolled", 1] is SyntheticEvent


def test_projects_preserves_prior_required_identities() -> None:
    prior = sorted(
        n
        for n in integration.required_names()
        if not n.startswith(
            ("test_projects_", "test_portfolio_resume_", "test_github_")
        )
    )
    assert len(prior) == 377
    assert (
        hashlib.sha256(json.dumps(prior).encode()).hexdigest()
        == "5821564376002c079474a84e4c6d7357544231e672de8e430667f16c40e252d6"
    )
