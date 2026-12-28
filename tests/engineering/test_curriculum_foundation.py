"""FR-04/25, NFR-01/03/06: approved C1-C5 slice, history and ownership boundaries."""

import ast
import hashlib
import json

from alembic.config import Config
from alembic.script import ScriptDirectory
from lockin_api.db import models
from lockin_api.db.base import Base

from scripts import integration

ROOT = integration.ROOT


def test_curriculum_approved_slice_and_history():
    paths = sorted((ROOT / "database/migrations/versions").glob("*.py"))
    assert len(paths) == 20 and paths[16].name == "0017_curriculum.py"
    previous = b"".join(p.read_bytes().replace(b"\r\n", b"\n") for p in paths[:16])
    assert (
        hashlib.sha256(previous).hexdigest()
        == "e5f5556198823a326fac7ac67c5dbe400b59aefcd6c1c8a322ee085c83be02a2"
    )
    chain = ScriptDirectory.from_config(Config("database/alembic.ini"))
    assert chain.get_heads() == ["0020"]
    assert chain.get_revision("0017").down_revision == "0016"
    assert len(models.__all__) == len(Base.metadata.tables) == 52
    assert set(models.CurriculumSubject.__table__.columns.keys()) == {
        "id",
        "lineage_id",
        "institution_id",
        "user_id",
        "title",
        "term",
        "version",
        "skill_count",
        "created_at",
    }
    assert set(models.SubjectSkill.__table__.columns.keys()) == {
        "subject_id",
        "skill_id",
    }
    for model in (models.CurriculumSubject, models.SubjectSkill):
        assert all(key.ondelete == "NO ACTION" for key in model.__table__.foreign_keys)


def test_curriculum_registry_matches_implementation():
    plan = json.loads(
        (ROOT / "docs/engineering/domain-migration-plan.json").read_text("utf-8")
    )
    entry = next(e for e in plan if e["proposed_revision"] == "0017")
    assert entry["tables_in_create_order"] == ["curriculum_subjects", "subject_skills"]
    assert entry["status"].startswith("IMPLEMENTED")
    owners = json.loads(
        (ROOT / "database/schemas/domain-ownership.json").read_text("utf-8")
    )
    rows = {row["table"]: row for row in owners}
    for table in entry["tables_in_create_order"]:
        assert rows[table]["proposed_owning_domain"] == "campus"
        assert rows[table]["status"].startswith("IMPLEMENTED")


def test_curriculum_domain_boundaries():
    source = ROOT / "apps/api/src/lockin_api"
    allowed = ("lockin_api.campus", "lockin_api.catalog", "lockin_api.identity")
    for path in (source / "campus").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
                "lockin_api."
            ):
                assert node.module.startswith((*allowed, "lockin_api.db")), node.module
    # No other domain may take a dependency on curriculum mappings.
    for path in source.rglob("*.py"):
        if path.parent.name in {"campus", "workflows", "db"}:
            continue
        assert "lockin_api.campus" not in path.read_text("utf-8"), path.name


def test_curriculum_preserves_prior_required_identities():
    prior = sorted(
        n
        for n in integration.required_names()
        if not n.startswith(
            (
                "test_curriculum_",
                "test_readiness_",
                "test_projects_",
                "test_portfolio_resume_",
                "test_github_",
            )
        )
    )
    assert len(prior) == 321
    assert (
        hashlib.sha256(json.dumps(prior).encode()).hexdigest()
        == "aefab06b87be1cafc3e125e5e6eb1e85816f60e13cebfc75203ecca416cccb8f"
    )
