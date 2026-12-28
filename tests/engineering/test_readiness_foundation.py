"""FR-19, NFR-01/03: read-only readiness slice, approval fence and prior identities."""

import ast
import hashlib
import json
from typing import get_type_hints

from lockin_api.application.workflows import career_readiness
from lockin_api.db import models
from lockin_api.db.base import Base
from lockin_api.intelligence import attainment

from scripts import integration

ROOT = integration.ROOT
SOURCE = ROOT / "apps/api/src/lockin_api"


def test_readiness_adds_no_persistence():
    paths = sorted((ROOT / "database/migrations/versions").glob("*.py"))
    assert (
        len(paths) == 20
        and paths[18].name == "0019_portfolio_resume.py"
        and paths[-1].name == "0020_github_integration.py"
    )
    assert len(models.__all__) == len(Base.metadata.tables) == 52
    assert not [t for t in Base.metadata.tables if "readiness" in t]
    plan = json.loads(
        (ROOT / "docs/engineering/domain-migration-plan.json").read_text("utf-8")
    )
    following = next(e for e in plan if e["proposed_revision"] == "0018")
    assert following["tables_in_create_order"] == [
        "project_enrollments",
        "project_artifacts",
    ]


def test_readiness_score_stays_fenced_until_approved():
    """Only assessed attainment is approved; overall readiness has no value type."""
    hints = get_type_hints(career_readiness.OverallReadiness)
    assert hints["value"] is type(None)
    assert career_readiness.OverallReadiness().status == "unavailable"
    fields = get_type_hints(career_readiness.Readiness)
    assert "score" not in fields and fields["assessment"] is attainment.Assessment
    proposal = ROOT / "docs/engineering/task-005.7D-scoring-proposal.md"
    text = proposal.read_text("utf-8")
    assert "APPROVED WITH CONDITIONS" in text
    assert "not overall career readiness" in text


def test_readiness_workflow_is_read_only():
    tree = ast.parse(
        (SOURCE / "application/workflows/career_readiness.py").read_text("utf-8")
    )
    called = {
        node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute | ast.Name)
    }
    assert not called & {
        "add",
        "commit",
        "delete",
        "flush",
        "insert",
        "rollback",
        "text",
        "update",
        "append_outbox_event",
        "begin_idempotent_operation",
    }
    # Curriculum mappings are not an input to readiness.
    imported = {
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
    }
    assert not [m for m in imported if "campus" in str(m) or "curriculum" in str(m)]


def test_readiness_preserves_prior_required_identities():
    prior = sorted(
        n
        for n in integration.required_names()
        if not n.startswith(
            (
                "test_readiness_",
                "test_projects_",
                "test_portfolio_resume_",
                "test_github_",
            )
        )
    )
    assert len(prior) == 355
    assert (
        hashlib.sha256(json.dumps(prior).encode()).hexdigest()
        == "6e4f256fdf809ada8def2cb95f6e8c62e10e0a5c04bf27967e0186f9f2e1a5f1"
    )
