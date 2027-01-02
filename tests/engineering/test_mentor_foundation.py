"""FR-11, NFR-01/03/04/08. Keep the synthetic engine outside persistence and public routing."""

import ast
import hashlib
import json
from pathlib import Path

from alembic.script import ScriptDirectory
from lockin_api.db import models
from lockin_api.db.base import Base

ROOT = Path(__file__).resolve().parents[2]
API = ROOT / "apps/api/src/lockin_api"


def test_mentor_preserves_registered_inventory_and_linear_migrations():
    migrations = sorted((ROOT / "database/migrations/versions").glob("*.py"))
    assert len(migrations) == 20
    data = b"".join(p.read_bytes().replace(b"\r\n", b"\n") for p in migrations)
    assert (
        hashlib.sha256(data).hexdigest()
        == "a52ad0775956054b05ffbbdf0c16134f96b04bdf6f17592e03fdb1f0844f2d82"
    )
    chain = ScriptDirectory(str(ROOT / "database/migrations"))
    revisions = list(chain.walk_revisions())
    assert chain.get_heads() == ["0020"]
    assert [r.revision for r in revisions] == [f"{i:04}" for i in range(20, 0, -1)]
    assert len(models.__all__) == len(Base.metadata.tables) == 52
    assert (
        not {
            "lockin.conversations",
            "lockin.messages",
            "lockin.mentor_requests",
            "lockin.document_chunks",
        }
        & Base.metadata.tables.keys()
    )


def test_mentor_has_only_read_contracts_and_no_public_entry_point():
    # No path to owner mutations, database sessions, a network adapter or code execution.
    permitted = {
        "lockin_api.authorization.service": {"AccountStatus", "ActorContext", "Role"},
        "lockin_api.catalog.content_payloads": {"validate_url"},
        "lockin_api.operations.contracts": {"USAGE_UNITS"},
    }
    for path in (API / "mentor").glob("*.py"):
        tree = ast.parse(path.read_text("utf8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module in permitted:
                assert {name.name for name in node.names} <= permitted[node.module]
                continue
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                assert module.startswith("lockin_api.mentor.") or module in {
                    "__future__",
                    "collections.abc",
                    "dataclasses",
                    "datetime",
                    "decimal",
                    "enum",
                    "pydantic",
                    "threading",
                    "typing",
                    "uuid",
                }
            if isinstance(node, ast.Import):
                assert {name.name for name in node.names} <= {
                    "hashlib",
                    "json",
                    "unicodedata",
                }
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in {"exec", "eval", "compile", "__import__"}
    for path in (*((API / "api").rglob("*.py")), API / "main.py"):
        assert "lockin_api.mentor" not in path.read_text("utf8")


def test_mentor_preserves_planned_domain_ownership():
    plan = json.loads(
        (ROOT / "docs/engineering/domain-migration-plan.json").read_text("utf8")
    )
    future = [
        item
        for item in plan
        if item["proposed_revision"] in {"0021", "0022", "0023", "0024"}
    ]
    assert [
        (row["proposed_revision"], row["label"], row["linear_down_revision"])
        for row in future
    ] == [
        ("0021", "career_extensions", "0020"),
        ("0022", "community", "0021"),
        ("0023", "mentor", "0022"),
        ("0024", "retrieval", "0023"),
    ]
    assert future[2]["tables_in_create_order"] == ["conversations", "messages"]
    assert future[3]["tables_in_create_order"] == ["document_chunks"]
    owners = json.loads(
        (ROOT / "database/schemas/domain-ownership.json").read_text("utf8")
    )
    domains = {row["table"]: row["proposed_owning_domain"] for row in owners}
    assert domains["usage_events"] == "operations"
    assert domains["conversations"] == domains["messages"] == "mentor"
    assert domains["document_chunks"] == "retrieval"
