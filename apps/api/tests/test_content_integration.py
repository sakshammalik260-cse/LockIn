"""FR-05/06/17/NFR-01/06/09: real PostgreSQL draft content acceptance."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from decimal import Decimal
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from alembic import command as alembic_command
from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DataError, DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from lockin_api.catalog import graph
from lockin_api.catalog.content import (
    TaughtSkill,
    clone_content_version,
    create_content_draft,
    create_content_item,
    get_content_draft,
    list_content_items,
    list_content_versions,
    replace_content_skills,
    update_content_draft,
    validate_content_draft,
)
from lockin_api.catalog.content_payloads import KINDS, ContentError
from lockin_api.catalog.models import GraphVersion
from lockin_api.db.base import Base
from lockin_api.db.provision import admin_connection, provision_database
from lockin_api.identity.service import provision_synthetic_account

from .content_fixtures import LICENSE, SOURCE, TITLE, content_body
from .test_integration import Infrastructure

pytestmark = pytest.mark.integration
TABLES = ("content_items", "content_versions", "content_skills")
FUNCTIONS = ("guard_content_item", "guard_content_version", "guard_content_skill")


@pytest.fixture
def owner_engine(infrastructure: Infrastructure):
    engine = create_engine(
        infrastructure.migration.migration_database_url.get_secret_value(),
        hide_parameters=True,
    )
    try:
        yield engine
    finally:
        engine.dispose()


def _catalog(s: Session):
    author = provision_synthetic_account(
        s,
        issuer="synthetic:" + uuid4().hex,
        subject=uuid4().hex,
        display_name="Synthetic Author",
    )
    skills = tuple(
        graph.create_skill(s, "content-" + uuid4().hex, "Synthetic Skill")
        for _ in range(3)
    )
    number = (s.scalar(select(func.max(GraphVersion.version))) or 0) + 1
    graph_id = graph.create_draft(s, number)
    graph.mutate(s, graph_id, [(skills[0], skills[1])])
    graph.publish(s, graph_id)
    return author, graph_id, skills


def _draft(s: Session, kind, author, graph_id, skill):
    item = create_content_item(s, kind=kind, slug="content-" + uuid4().hex)
    return create_content_draft(
        s,
        item.id,
        author_id=author,
        title=TITLE,
        body=content_body(kind, graph_id, skill),
        license=LICENSE,
        source_url=SOURCE if kind in ("video", "paper") else None,
        skills=[TaughtSkill(skill)],
    )


def test_content_schema_constraints(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        author, graph_id, skills = _catalog(s)
        draft = _draft(s, "lesson", author, graph_id, skills[1])
        inspector = inspect(s.connection())
        assert len(Base.metadata.tables) == 33
        assert set(TABLES) <= set(inspector.get_table_names(schema="lockin"))
        assert {
            c["name"]
            for c in inspector.get_columns("content_versions", schema="lockin")
        } == {
            "id",
            "item_id",
            "version",
            "revision",
            "review_revision",
            "review_fingerprint",
            "title",
            "body",
            "source_url",
            "license",
            "state",
            "author_id",
            "created_at",
        }
        assert {
            i["name"]
            for i in inspector.get_indexes("content_versions", schema="lockin")
        } >= {
            "content_lookup",
            "one_published_content",
            "ix_content_versions_author_id",
        }
        statements = [
            (
                "INSERT INTO lockin.content_items(kind,slug) VALUES('article','synthetic-bad')",
                {},
            ),
            ("INSERT INTO lockin.content_items(kind,slug) VALUES('lesson','BAD')", {}),
            (
                "INSERT INTO lockin.content_items(kind,slug) VALUES('lesson',:slug)",
                {"slug": draft.item.slug},
            ),
            (
                "INSERT INTO lockin.content_versions(item_id,version,title,body,license) VALUES(:item,2,'Synthetic','[]','CC-BY-4.0')",
                {"item": draft.item.id},
            ),
            (
                "INSERT INTO lockin.content_versions(item_id,version,title,body,license) VALUES(:item,0,'Synthetic','{}','CC-BY-4.0')",
                {"item": draft.item.id},
            ),
            (
                "INSERT INTO lockin.content_versions(item_id,version,title,body,license) VALUES(:item,1,'Synthetic','{}','CC-BY-4.0')",
                {"item": draft.item.id},
            ),
            (
                "INSERT INTO lockin.content_versions(item_id,version,title,body,license,author_id) VALUES(:item,2,'Synthetic','{}','CC-BY-4.0',:author)",
                {"item": draft.item.id, "author": uuid4()},
            ),
            (
                "UPDATE lockin.content_versions SET license='',revision=revision+1 WHERE id=:id",
                {"id": draft.id},
            ),
            (
                "UPDATE lockin.content_versions SET source_url='http://example.test',revision=revision+1 WHERE id=:id",
                {"id": draft.id},
            ),
            (
                "INSERT INTO lockin.content_skills(content_version_id,skill_id) VALUES(:id,:skill)",
                {"id": draft.id, "skill": uuid4()},
            ),
            (
                "INSERT INTO lockin.content_skills SELECT * FROM lockin.content_skills WHERE content_version_id=:id",
                {"id": draft.id},
            ),
        ]
        for statement, values in statements:
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(text(statement), values)
        for value in ("0", "'NaN'", "'Infinity'", "1000000"):
            with pytest.raises((IntegrityError, DataError)) as error, s.begin_nested():
                s.execute(
                    text(
                        f"UPDATE lockin.content_skills SET weight={value} WHERE content_version_id=:id"
                    ),
                    {"id": draft.id},
                )
            assert getattr(error.value.orig, "sqlstate", None) in {"23514", "22003"}
        # Direct NUMERIC writes round; the service precision contract rejects them.
        s.execute(
            text(
                "UPDATE lockin.content_skills SET weight=0.1234567 WHERE content_version_id=:id"
            ),
            {"id": draft.id},
        )
        assert s.scalar(
            text(
                "SELECT weight FROM lockin.content_skills WHERE content_version_id=:id"
            ),
            {"id": draft.id},
        ) == Decimal("0.123457")
        with pytest.raises(ContentError, match="weight_precision"):
            replace_content_skills(
                s,
                draft.id,
                [TaughtSkill(skills[1], Decimal("0.1234567"))],
                expected_revision=1,
            )


def test_content_all_kinds_and_payloads(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        author, graph_id, skills = _catalog(s)
        for kind in sorted(KINDS):
            draft = _draft(s, kind, author, graph_id, skills[1])
            assert draft.item.kind == kind and draft.state == "draft"
            assert draft.revision == draft.version == 1 and draft.author_id == author
            assert validate_content_draft(s, draft.id) == get_content_draft(s, draft.id)
            malformed = draft.body.model_dump(mode="json")
            malformed["private_answers"] = ["synthetic"]
            with pytest.raises(ContentError, match="payload_invalid"):
                update_content_draft(
                    s,
                    draft.id,
                    expected_revision=1,
                    title=TITLE,
                    body=malformed,
                    license=LICENSE,
                    source_url=draft.source_url,
                )
            assert get_content_draft(s, draft.id).revision == 1
        assert (
            s.scalar(
                text(
                    "SELECT count(*) FROM lockin.content_versions WHERE state <> 'draft'"
                )
            )
            == 0
        )


def test_content_objectives_and_skill_semantics(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        author, graph_id, skills = _catalog(s)
        draft = _draft(s, "lesson", author, graph_id, skills[1])
        body = draft.body.model_dump(mode="json")
        body["prerequisite_skill_ids"] = [str(skills[0])]
        changed = update_content_draft(
            s, draft.id, expected_revision=1, title=TITLE, body=body, license=LICENSE
        )
        assert changed.body.prerequisite_skill_ids == (skills[0],)
        assert [r.skill_id for r in changed.skills] == [skills[1]]
        with pytest.raises(ContentError, match="objective_not_taught"):
            replace_content_skills(
                s, draft.id, [TaughtSkill(skills[0])], expected_revision=2
            )
        bad = deepcopy(body)
        bad["prerequisite_skill_ids"] = [str(uuid4())]
        with pytest.raises(ContentError, match="skill_missing"):
            update_content_draft(
                s, draft.id, expected_revision=2, title=TITLE, body=bad, license=LICENSE
            )
        bad = deepcopy(body)
        bad["objectives"].append(bad["objectives"][0])
        with pytest.raises(ContentError, match="payload_invalid"):
            update_content_draft(
                s, draft.id, expected_revision=2, title=TITLE, body=bad, license=LICENSE
            )
        with pytest.raises(ContentError, match="author_missing"):
            create_content_draft(
                s,
                draft.item.id,
                author_id=uuid4(),
                title=TITLE,
                body=body,
                license=LICENSE,
                skills=[TaughtSkill(skills[1])],
            )
        # A skill absent from all graph edges remains a valid taught objective.
        assert (
            _draft(s, "lesson", author, graph_id, skills[2]).skills[0].skill_id
            == skills[2]
        )
        assert get_content_draft(s, draft.id) == changed


def test_content_draft_versioning_and_lifecycle(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        author, graph_id, skills = _catalog(s)
        draft = _draft(s, "lesson", author, graph_id, skills[1])
        clone = clone_content_version(s, draft.id, author_id=author)
        assert (clone.version, clone.revision, clone.state) == (2, 1, "draft")
        assert clone.body == draft.body and clone.skills == draft.skills
        for state in ("review", "approved", "published", "retired"):
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(
                    text(
                        "UPDATE lockin.content_versions SET state=:state,revision=revision+1 WHERE id=:id"
                    ),
                    {"state": state, "id": draft.id},
                )
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(
                    text(
                        "INSERT INTO lockin.content_versions(item_id,version,title,body,license,state) VALUES(:item,3,'Synthetic','{}','Synthetic',:state)"
                    ),
                    {"item": draft.item.id, "state": state},
                )
        for statement, values in [
            (
                "UPDATE lockin.content_items SET kind='paper' WHERE id=:id",
                {"id": draft.item.id},
            ),
            (
                "UPDATE lockin.content_items SET slug='changed' WHERE id=:id",
                {"id": draft.item.id},
            ),
            ("DELETE FROM lockin.content_items WHERE id=:id", {"id": draft.item.id}),
            ("DELETE FROM lockin.content_versions WHERE id=:id", {"id": draft.id}),
            (
                "UPDATE lockin.content_versions SET version=9,revision=revision+1 WHERE id=:id",
                {"id": draft.id},
            ),
            (
                "UPDATE lockin.content_versions SET title='Changed' WHERE id=:id",
                {"id": draft.id},
            ),
        ]:
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(text(statement), values)
        body = draft.body.model_dump(mode="json")
        body["graph_id"] = str(uuid4())
        with pytest.raises(ContentError, match="graph_pinned"):
            update_content_draft(
                s,
                draft.id,
                expected_revision=1,
                title=TITLE,
                body=body,
                license=LICENSE,
            )
        # Clone may pin another existing graph; existing draft graph never changes.
        _, another_graph, _ = _catalog(s)
        rebound = clone_content_version(
            s, draft.id, author_id=author, graph_id=another_graph
        )
        assert rebound.body.graph_id == another_graph
        graph.retire(s, graph_id)
        assert get_content_draft(s, draft.id).body.graph_id == graph_id
        assert get_content_draft(s, draft.id).state == "draft"


def test_content_atomic_updates_and_references(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        author, graph_id, skills = _catalog(s)
        draft = _draft(s, "lesson", author, graph_id, skills[1])
        body = draft.body.model_dump(mode="json")
        body["objectives"][0]["skill_ids"] = [str(skills[2])]
        with pytest.raises(ContentError, match="objective_not_taught"):
            update_content_draft(
                s,
                draft.id,
                expected_revision=1,
                title="Should roll back",
                body=body,
                license=LICENSE,
            )
        assert get_content_draft(s, draft.id) == draft
        valid = update_content_draft(
            s,
            draft.id,
            expected_revision=1,
            title="Changed",
            body=body,
            license=LICENSE,
            skills=[TaughtSkill(skills[2])],
        )
        assert valid.revision == 2 and valid.body.objectives[0].skill_ids == (
            skills[2],
        )
        assert valid.skills[0].skill_id == skills[2]
        for reference in (uuid4(), _draft(s, "video", author, graph_id, skills[2]).id):
            bad = valid.body.model_dump(mode="json")
            bad["practice_refs"] = [str(reference)]
            with pytest.raises(ContentError, match="content_reference_invalid"):
                update_content_draft(
                    s,
                    draft.id,
                    expected_revision=2,
                    title="Bad",
                    body=bad,
                    license=LICENSE,
                )
            assert get_content_draft(s, draft.id) == valid
        question = _draft(s, "quiz", author, graph_id, skills[2])
        good = valid.body.model_dump(mode="json")
        good["practice_refs"] = [str(question.id)]
        updated = update_content_draft(
            s,
            draft.id,
            expected_revision=2,
            title="Changed",
            body=good,
            license=LICENSE,
        )
        assert updated.revision == 3
        with pytest.raises(ContentError, match="stale_revision"):
            replace_content_skills(s, draft.id, updated.skills, expected_revision=2)


def test_content_concurrent_allocation_and_edits(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        author, graph_id, skills = _catalog(s)
        draft = _draft(s, "lesson", author, graph_id, skills[1])
    barrier = Barrier(2)

    def allocate(_: int) -> int:
        with Session(owner_engine) as s, s.begin():
            barrier.wait(timeout=5)
            return clone_content_version(s, draft.id, author_id=author).version

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(allocate, (0, 1))) == [2, 3]
    barrier = Barrier(2)

    def edit(_: int) -> str:
        with Session(owner_engine) as s, s.begin():
            barrier.wait(timeout=5)
            try:
                update_content_draft(
                    s,
                    draft.id,
                    expected_revision=1,
                    title="Race",
                    body=draft.body.model_dump(mode="json"),
                    license=LICENSE,
                )
                return "ok"
            except ContentError as error:
                return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(edit, (0, 1))) == ["ok", "stale_revision"]
    with Session(owner_engine) as s, s.begin():
        assert get_content_draft(s, draft.id).revision == 2


def test_content_paper_metadata_and_licensing(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        author, graph_id, skills = _catalog(s)
        draft = _draft(s, "paper", author, graph_id, skills[1])
        for changes, code in [
            ({"license": "Different"}, "paper_metadata_conflict"),
            ({"title": "Different"}, "paper_metadata_conflict"),
            (
                {"source_url": "https://example.test/different"},
                "source_metadata_conflict",
            ),
            ({"license": " "}, "metadata_invalid"),
        ]:
            args = {
                "title": TITLE,
                "body": draft.body.model_dump(mode="json"),
                "license": LICENSE,
                "source_url": SOURCE,
            }
            args.update(changes)
            with pytest.raises(ContentError, match=code):
                update_content_draft(s, draft.id, expected_revision=1, **args)
        assert get_content_draft(s, draft.id) == draft
        invalid = draft.body.model_dump(mode="json")
        invalid["authors"] = []
        with pytest.raises(ContentError, match="payload_invalid"):
            update_content_draft(
                s,
                draft.id,
                expected_revision=1,
                title=TITLE,
                body=invalid,
                license=LICENSE,
                source_url=SOURCE,
            )


def test_content_pagination_and_filters(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        author, graph_id, skills = _catalog(s)
        draft = _draft(s, "lesson", author, graph_id, skills[2])
        _draft(s, "video", author, graph_id, skills[2])
        for _ in range(4):
            clone_content_version(s, draft.id, author_id=author)
        page = list_content_items(s, kind="lesson", skill_id=skills[2], limit=1)
        assert [i.id for i in page.items] == [
            draft.item.id
        ] and page.next_cursor is None
        seen: list[UUID] = []
        cursor = None
        while True:
            result = list_content_items(s, cursor=cursor, limit=3)
            seen.extend(i.id for i in result.items)
            cursor = result.next_cursor
            if cursor is None:
                break
        assert seen == sorted(set(seen)) and draft.item.id in seen
        versions: list[int] = []
        cursor = None
        while True:
            history = list_content_versions(s, draft.item.id, cursor=cursor, limit=2)
            versions.extend(v.version for v in history.items)
            cursor = history.next_cursor
            if cursor is None:
                break
        assert versions == [1, 2, 3, 4, 5]


def test_content_transaction_rollback(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        author, graph_id, skills = _catalog(s)
        draft = _draft(s, "lesson", author, graph_id, skills[1])
    with Session(owner_engine) as s:
        with s.begin():
            update_content_draft(
                s,
                draft.id,
                expected_revision=1,
                title="Rolled back",
                body=draft.body.model_dump(mode="json"),
                license=LICENSE,
            )
            s.rollback()
        with s.begin():
            assert get_content_draft(s, draft.id) == draft
            before = s.execute(
                text(
                    "SELECT current_setting('lock_timeout'),current_setting('statement_timeout')"
                )
            ).one()
            with pytest.raises(ContentError, match="integrity_conflict"):
                create_content_item(s, kind="lesson", slug=draft.item.slug)
            assert (
                s.execute(
                    text(
                        "SELECT current_setting('lock_timeout'),current_setting('statement_timeout')"
                    )
                ).one()
                == before
            )
            assert s.scalar(text("SELECT 1")) == 1
        with s.begin():
            s.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
            with pytest.raises(ContentError, match="isolation_unsupported"):
                get_content_draft(s, draft.id)
    with Session(owner_engine) as holder, holder.begin():
        holder.execute(
            text("SELECT id FROM lockin.graph_versions WHERE id=:id FOR NO KEY UPDATE"),
            {"id": graph_id},
        )
        with Session(owner_engine) as waiter, waiter.begin():
            waiter.execute(text("SET LOCAL lock_timeout='20ms'"))
            with pytest.raises(ContentError, match="database_conflict"):
                get_content_draft(waiter, draft.id)
            assert waiter.scalar(text("SHOW lock_timeout")) == "20ms"
            assert waiter.scalar(text("SELECT 1")) == 1


def test_content_runtime_denial_and_reprovision(infrastructure: Infrastructure) -> None:
    migration = make_url(
        infrastructure.migration.migration_database_url.get_secret_value()
    )
    runtime = make_url(
        infrastructure.settings.application_database_url.get_secret_value()
    )
    assert migration.password and runtime.password

    def verify() -> None:
        with infrastructure.migration_connection() as c:
            for table in TABLES:
                name = "lockin." + table
                assert c.execute(
                    "SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid=%s::regclass",
                    (name,),
                ).fetchone() == (True, False)
                assert c.execute(
                    "SELECT count(*) FROM pg_policies WHERE schemaname='lockin' AND tablename=%s",
                    (table,),
                ).fetchone() == (0,)
                assert c.execute(
                    "SELECT count(*) FROM pg_class c CROSS JOIN LATERAL aclexplode(coalesce(c.relacl,acldefault('r',c.relowner))) a WHERE c.oid=%s::regclass AND a.grantee=0",
                    (name,),
                ).fetchone() == (0,)
                for privilege in (
                    "SELECT",
                    "INSERT",
                    "UPDATE",
                    "DELETE",
                    "TRUNCATE",
                    "REFERENCES",
                    "TRIGGER",
                ):
                    assert c.execute(
                        "SELECT has_table_privilege('lockin_app',%s,%s)",
                        (name, privilege),
                    ).fetchone() == (False,)
                assert c.execute(
                    "SELECT count(*) FROM pg_attribute a CROSS JOIN LATERAL aclexplode(a.attacl) x WHERE a.attrelid=%s::regclass AND (x.grantee=0 OR x.grantee=(SELECT oid FROM pg_roles WHERE rolname='lockin_app'))",
                    (name,),
                ).fetchone() == (0,)
            for fn in FUNCTIONS:
                name = "lockin." + fn + "()"
                assert c.execute(
                    "SELECT has_function_privilege('lockin_app',%s,'EXECUTE')", (name,)
                ).fetchone() == (False,)
                assert c.execute(
                    "SELECT count(*) FROM pg_proc p CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a WHERE p.oid=%s::regprocedure AND a.grantee=0",
                    (name,),
                ).fetchone() == (0,)
            for table in ("skills", "graph_versions", "skill_edges"):
                assert c.execute(
                    "SELECT has_table_privilege('lockin_app',%s,'SELECT')",
                    ("lockin." + table,),
                ).fetchone() == (True,)

    verify()
    with infrastructure.migration_connection() as c:
        c.execute(
            "GRANT SELECT ON lockin.content_items,lockin.content_versions,lockin.content_skills TO lockin_app,PUBLIC"
        )
        c.execute("GRANT UPDATE (body) ON lockin.content_versions TO lockin_app,PUBLIC")
        c.execute(
            "GRANT EXECUTE ON FUNCTION lockin.guard_content_version() TO lockin_app,PUBLIC"
        )
    with admin_connection(infrastructure.admin_values, migration.database) as c:
        provision_database(c, migration.password, runtime.password)
        provision_database(c, migration.password, runtime.password)
    verify()
    engine = create_engine(runtime)
    try:
        for table in TABLES:
            with engine.connect() as connection, pytest.raises(DBAPIError) as error:
                connection.execute(text("SELECT * FROM lockin." + table))
            assert getattr(error.value.orig, "sqlstate", None) == "42501"
    finally:
        engine.dispose()


def test_content_migration_cycle(infrastructure: Infrastructure, owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        author, graph_id, skills = _catalog(s)
        _draft(s, "lesson", author, graph_id, skills[1])
    config = infrastructure.alembic()
    alembic_command.check(config)
    alembic_command.downgrade(config, "0007")
    with infrastructure.migration_connection() as c:
        assert c.execute(
            "SELECT version_num FROM lockin.alembic_version"
        ).fetchone() == ("0007",)
        assert c.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname='lockin'"
        ).fetchone() == (14,)
        assert c.execute(
            "SELECT state FROM lockin.graph_versions WHERE id=%s", (graph_id,)
        ).fetchone() == ("published",)
        assert c.execute(
            "SELECT id FROM lockin.app_users WHERE id=%s", (author,)
        ).fetchone() == (author,)
        assert c.execute(
            "SELECT extversion FROM pg_extension WHERE extname='vector'"
        ).fetchone() == ("0.8.7",)
        for table in TABLES:
            assert c.execute(
                "SELECT to_regclass(%s)", ("lockin." + table,)
            ).fetchone() == (None,)
    alembic_command.upgrade(config, "head")
    alembic_command.upgrade(config, "head")
    alembic_command.check(config)
    with infrastructure.migration_connection() as c:
        assert c.execute(
            "SELECT version_num FROM lockin.alembic_version"
        ).fetchone() == ("0013",)
        assert c.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname='lockin'"
        ).fetchone() == (34,)
