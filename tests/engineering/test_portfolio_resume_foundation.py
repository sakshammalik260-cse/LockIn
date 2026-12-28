"""FR-23/FR-27, NFR-01/03/06: migration 0019, ownership, fences and identity lock."""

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
MIGRATION = ROOT / "database/migrations/versions/0019_portfolio_resume.py"


def test_portfolio_resume_approved_slice_and_history() -> None:
    paths = sorted((ROOT / "database/migrations/versions").glob("*.py"))
    assert (
        len(paths) == 20
        and paths[18].name == "0019_portfolio_resume.py"
        and paths[-1].name == "0020_github_integration.py"
    )
    previous_18 = b"".join(p.read_bytes().replace(b"\r\n", b"\n") for p in paths[:18])
    assert (
        hashlib.sha256(previous_18).hexdigest()
        == "c8ff785fcf7fbb6eb58394b7ea8d3fbcdc291d9ea07ecc0e291cc95acab982a0"
    )
    chain = ScriptDirectory.from_config(Config("database/alembic.ini"))
    assert chain.get_heads() == ["0020"]
    assert chain.get_revision("0019").down_revision == "0018"
    assert len(models.__all__) == len(Base.metadata.tables) == 52
    assert {
        "lockin.portfolio_artifacts",
        "lockin.share_links",
        "lockin.resume_drafts",
    } <= set(Base.metadata.tables)
    for model in (models.PortfolioArtifact, models.ShareLink, models.ResumeDraft):
        assert all(fk.ondelete == "NO ACTION" for fk in model.__table__.foreign_keys)


def test_portfolio_resume_registry_matches_implementation() -> None:
    plan = json.loads(
        (ROOT / "docs/engineering/domain-migration-plan.json").read_text("utf-8")
    )
    entry = next(e for e in plan if e["proposed_revision"] == "0019")
    assert entry["tables_in_create_order"] == [
        "portfolio_artifacts",
        "share_links",
        "resume_drafts",
    ]
    assert entry["status"].startswith("IMPLEMENTED")
    owners = json.loads(
        (ROOT / "database/schemas/domain-ownership.json").read_text("utf-8")
    )
    rows = {row["table"]: row for row in owners}
    assert rows["portfolio_artifacts"]["proposed_owning_domain"] == "projects"
    assert rows["share_links"]["proposed_owning_domain"] == "projects"
    assert rows["resume_drafts"]["proposed_owning_domain"] == "career"
    for table in entry["tables_in_create_order"]:
        assert rows[table]["status"].startswith("IMPLEMENTED")


def test_portfolio_resume_migration_static_fences() -> None:
    text = MIGRATION.read_text(encoding="utf-8")
    downgrade = text[text.index("def downgrade") :]
    assert not re.search(r"drop\s+extension", downgrade, re.IGNORECASE)
    for table in ("share_links", "portfolio_artifacts", "resume_drafts"):
        assert f"drop table lockin.{table}" in downgrade.lower()
    assert "%" not in text
    assert "metadata.create_all" not in text
    assert "SECURITY INVOKER" in text
    assert "ENABLE ROW LEVEL SECURITY" in text
    assert "CREATE POLICY" not in text.upper()
    assert (
        "REVOKE ALL ON lockin.portfolio_artifacts, lockin.share_links, lockin.resume_drafts FROM PUBLIC, lockin_app"
        in text
    )


def test_portfolio_resume_boundaries_and_operations_held() -> None:
    from lockin_api.operations.contracts import EVENT_TYPES, SyntheticEvent

    source = ROOT / "apps/api/src/lockin_api"
    assert not (source / "portfolio").exists()
    for path in (source / "career").glob("resume_*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
                "lockin_api."
            ):
                assert (node.module or "").startswith(
                    ("lockin_api.career", "lockin_api.db")
                ), f"{path.name}: {node.module}"
    for path in (source / "projects").glob("portfolio_*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
                "lockin_api."
            ):
                assert (node.module or "").startswith(
                    ("lockin_api.projects", "lockin_api.db")
                ), f"{path.name}: {node.module}"
    expected_events = {
        ("portfolio.artifact.created", 1),
        ("portfolio.artifact.updated", 1),
        ("portfolio.artifact.archived", 1),
        ("portfolio.share.created", 1),
        ("portfolio.share.revoked", 1),
        ("resume.draft.created", 1),
        ("resume.draft.updated", 1),
        ("resume.draft.finalized", 1),
    }
    registered = {
        key for key in EVENT_TYPES if key[0].startswith(("portfolio.", "resume."))
    }
    assert registered == expected_events
    for key in expected_events:
        assert EVENT_TYPES[key] is SyntheticEvent


def test_portfolio_resume_preserves_prior_required_identities() -> None:
    prior = sorted(
        n
        for n in integration.required_names()
        if not n.startswith(("test_portfolio_resume_", "test_github_"))
    )
    assert len(prior) == 391
    assert (
        hashlib.sha256(json.dumps(prior).encode()).hexdigest()
        == "a2f257ad91a3cbd9548f402b12a9fc456662445f294c218fb4da1fb7319981d1"
    )
