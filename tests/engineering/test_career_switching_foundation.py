"""FR-26, NFR-01/03/06: approved migration slice and exact inventory."""

import hashlib
import json

from alembic.config import Config
from alembic.script import ScriptDirectory
from lockin_api.db import models
from lockin_api.db.base import Base

from scripts import integration


def test_switch_approved_slice_and_history():
    root = integration.ROOT
    paths = sorted((root / "database/migrations/versions").glob("*.py"))
    assert len(paths) == 20
    assert paths[15].name == "0016_career_switching.py"
    previous = b"".join(
        path.read_bytes().replace(b"\r\n", b"\n") for path in paths[:15]
    )
    assert (
        hashlib.sha256(previous).hexdigest()
        == "32f67c3289c224ced225a0b364968df92a9d1a732ca664a53c778e976a6afb62"
    )
    chain = ScriptDirectory.from_config(Config("database/alembic.ini"))
    assert chain.get_heads() == ["0020"]
    assert chain.get_revision("0016").down_revision == "0015"
    assert len(models.__all__) == len(Base.metadata.tables) == 52
    assert set(models.SwitchPreview.__table__.columns.keys()) == {
        "id",
        "user_id",
        "role_version_id",
        "input_hash",
        "result",
        "expires_at",
        "confirmed_at",
    }
    plan = json.loads(
        (root / "docs/engineering/domain-migration-plan.json").read_text(
            encoding="utf-8"
        )
    )
    owners = json.loads(
        (root / "database/schemas/domain-ownership.json").read_text(encoding="utf-8")
    )
    assert plan[14]["tables_in_create_order"] == ["switch_previews"]
    assert plan[15]["tables_in_create_order"] == [
        "curriculum_subjects",
        "subject_skills",
    ]
    by_table = {row["table"]: row for row in owners}
    assert by_table["switch_previews"]["proposed_owning_domain"] == "career"
    for entry in plan[14:16]:
        for table in entry["tables_in_create_order"]:
            assert by_table[table]["migration_plan_id"] == entry["proposed_revision"]
    assert {
        "lockin.curriculum_subjects",
        "lockin.subject_skills",
    } <= Base.metadata.tables.keys()


def test_switch_preserves_prior_required_identities():
    names = {
        name
        for name in integration.required_names()
        if not name.startswith(
            (
                "test_curriculum_",
                "test_readiness_",
                "test_projects_",
                "test_portfolio_resume_",
                "test_github_",
            )
        )
    }
    prior = sorted(name for name in names if not name.startswith("test_switch_"))
    assert len(prior) == 289
    assert (
        hashlib.sha256(json.dumps(prior).encode()).hexdigest()
        == "0c636ff0a2e17bb9d85431c8dba99c12fd875a6c688134f096dcaf28dbbadbd1"
    )
    assert len(names) == 321
    required = integration.required_names()
    assert len(required) == len(
        set().union(
            *integration.partition(
                integration.collect_inventory(), required=required
            ).values()
        )
    )
