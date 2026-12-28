"""FR-20/23/27, NFR-01/03/06/08. Approved 0020 and exact prior identities."""

import hashlib
import json

from alembic.script import ScriptDirectory
from lockin_api.db import models
from lockin_api.db.base import Base
from lockin_api.operations.contracts import (
    EVENT_TYPES,
    JOB_TYPES,
    SyntheticEvent,
    SyntheticJob,
)

from scripts import integration

ROOT = integration.ROOT


def test_github_schema_ownership_and_chain():
    paths = sorted((ROOT / "database/migrations/versions").glob("*.py"))
    assert len(paths) == 20 and paths[-1].name == "0020_github_integration.py"
    prior = b"".join(p.read_bytes().replace(b"\r\n", b"\n") for p in paths[:19])
    assert (
        hashlib.sha256(prior).hexdigest()
        == "9a1ae4d874a8778348b01f68a897eb4ca8cc7a140f0f7c9c6379db6dbf3b3669"
    )
    chain = ScriptDirectory(str(ROOT / "database/migrations"))
    assert (
        chain.get_heads() == ["0020"]
        and chain.get_revision("0020").down_revision == "0019"
    )
    assert len(models.__all__) == len(Base.metadata.tables) == 52
    plan = json.loads(
        (ROOT / "docs/engineering/domain-migration-plan.json").read_text("utf8")
    )
    entry = next(x for x in plan if x["proposed_revision"] == "0020")
    names = ["integrations", "repository_links", "github_commands", "github_activities"]
    assert entry["tables_in_create_order"] == names
    assert entry["label"] == "github_integration"
    for name in names:
        table = Base.metadata.tables["lockin." + name]
        assert all(fk.ondelete == "NO ACTION" for fk in table.foreign_keys)
    source = json.loads(
        (ROOT / "database/schemas/domain-ownership.json").read_text("utf8")
    )
    assert len(source) == 61
    assert [
        r["table"] for r in source if r["proposed_owning_domain"] == "integrations"
    ] == names[:2]
    extensions = json.loads(
        (ROOT / "database/schemas/approved-extensions.json").read_text("utf8")
    )
    assert [
        r["table"] for r in extensions if r["owning_domain"] == "integrations"
    ] == names[2:]
    assert "github_snapshot" in models.PortfolioArtifact.__table__.columns
    assert "github_snapshot" not in models.ResumeDraft.__table__.columns


def test_github_preserves_required_identities():
    required = integration.required_names()
    prior = sorted(n for n in required if not n.startswith("test_github_"))
    assert len(prior) == 401
    assert (
        hashlib.sha256(json.dumps(prior).encode()).hexdigest()
        == "af3049a46eefe4ec2d84e3a8b6d3257ca5835c58ffcb47ed75b7323232c0209d"
    )
    assert JOB_TYPES == {
        ("synthetic.noop", 1): SyntheticJob,
        ("github.sync", 1): SyntheticJob,
    }
    names = [
        "connection.created",
        "connection.reauthorized",
        "selection.changed",
        "connection.disconnected",
        "sync.completed",
        "sync.failed",
        "sync.cancelled",
    ]
    assert {k: v for k, v in EVENT_TYPES.items() if k[0].startswith("github.")} == {
        ("github." + name, 1): SyntheticEvent for name in names
    }
