"""FR-03/04/19/NFR-01/06: actual PostgreSQL role template acceptance tests."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from alembic import command as alembic_command
from sqlalchemy import Numeric, create_engine, func, inspect, select, text
from sqlalchemy.exc import DataError, DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from lockin_api.catalog import graph
from lockin_api.catalog.models import GraphVersion
from lockin_api.catalog.roles import (
    MAX_REVISION,
    Requirement,
    RoleError,
    RoleVersionRecord,
    clone_role_version,
    create_role,
    create_role_draft,
    get_role_version,
    list_published_roles,
    load_role_snapshot,
    publish_role_version,
    replace_role_requirements,
    retire_role_version,
    validate_role_version,
)
from lockin_api.db.base import Base
from lockin_api.db.provision import admin_connection, provision_database

from .test_integration import Infrastructure

pytestmark = pytest.mark.integration
TABLES = ("career_roles", "role_versions", "role_requirements")
FUNCTIONS = ("guard_career_role", "guard_role_version", "guard_role_requirement")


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


def _graph(session: Session, skills: tuple[UUID, ...] | None = None):
    if skills is None:
        skills = tuple(
            graph.create_skill(session, "synthetic-" + uuid4().hex, "Synthetic Skill")
            for _ in range(3)
        )
    number = (session.scalar(select(func.max(GraphVersion.version))) or 0) + 1
    identifier = graph.create_draft(session, number)
    graph.mutate(session, identifier, [(skills[0], skills[1])])
    graph.publish(session, identifier)
    return identifier, skills


def _requirement(
    skill: UUID, *, required: bool = True, semester: int = 1
) -> Requirement:
    return Requirement(skill, Decimal(1), Decimal("0.8"), semester, 60, required)


def _draft(session: Session, graph_id: UUID, skills: tuple[UUID, ...]):
    role = create_role(
        session, slug="synthetic-" + uuid4().hex, title="Synthetic Career"
    )
    draft = create_role_draft(session, role.id, graph_id)
    return replace_role_requirements(
        session,
        draft.id,
        [_requirement(skill) for skill in skills],
        expected_revision=1,
    )


def _historical(session: Session, version_id: UUID) -> RoleVersionRecord:
    record = get_role_version(session, version_id, include_history=True)
    assert record is not None
    return record


def _publish(session: Session, draft, current: UUID | None = None):
    return publish_role_version(
        session, draft.id, expected_revision=draft.revision, expected_current_id=current
    )


def test_role_schema_constraints(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        graph_id, skills = _graph(s)
        draft = _draft(s, graph_id, skills)
        inspector = inspect(s.connection())
        assert len(Base.metadata.tables) == 40
        assert set(TABLES) <= set(inspector.get_table_names(schema="lockin"))
        assert {
            c["name"] for c in inspector.get_columns("role_versions", schema="lockin")
        } == {
            "id",
            "role_id",
            "graph_id",
            "version",
            "state",
            "revision",
            "created_at",
            "published_at",
            "retired_at",
        }
        types = {
            c["name"]: c["type"]
            for c in inspector.get_columns("role_requirements", schema="lockin")
        }
        assert isinstance(types["weight"], Numeric)
        assert isinstance(types["target"], Numeric)
        assert (types["weight"].precision, types["weight"].scale) == (12, 6)
        assert (types["target"].precision, types["target"].scale) == (7, 6)
        indexes = {
            i["name"]: i
            for i in inspector.get_indexes("role_versions", schema="lockin")
        }
        assert indexes["uq_role_versions_published"]["unique"]
        assert "ix_role_versions_graph_id" in indexes
        for statement, params in [
            ("INSERT INTO lockin.career_roles(slug,title) VALUES('BAD','Title')", {}),
            (
                "INSERT INTO lockin.career_roles(slug,title) VALUES(:slug,'Title')",
                {"slug": draft.role.slug},
            ),
            (
                "UPDATE lockin.career_roles SET title='Mutated' WHERE id=:id",
                {"id": draft.role.id},
            ),
            ("DELETE FROM lockin.career_roles WHERE id=:id", {"id": draft.role.id}),
            (
                "INSERT INTO lockin.role_versions(role_id,graph_id,version) VALUES(:role,:graph,0)",
                {"role": draft.role.id, "graph": graph_id},
            ),
            (
                "INSERT INTO lockin.role_versions(role_id,graph_id,version) VALUES(:role,:graph,1)",
                {"role": draft.role.id, "graph": graph_id},
            ),
            (
                "INSERT INTO lockin.role_versions(role_id,graph_id,version) VALUES(:role,:graph,2)",
                {"role": draft.role.id, "graph": uuid4()},
            ),
        ]:
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(text(statement), params)
        for column, value in [
            ("weight", "0"),
            ("weight", "'NaN'"),
            ("weight", "'Infinity'"),
            ("target", "1.000001"),
            ("target", "'NaN'"),
            ("semester", "9"),
            ("effort_minutes", "0"),
            ("is_required", "NULL"),
        ]:
            with pytest.raises((IntegrityError, DataError)) as error, s.begin_nested():
                s.execute(
                    text(
                        f"UPDATE lockin.role_requirements SET {column}={value} WHERE role_version_id=:id"
                    ),
                    {"id": draft.id},
                )
            assert getattr(error.value.orig, "sqlstate", None) in {
                "23514",
                "22003",
                "23502",
            }
        for field in ("skill_id", "role_version_id"):
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(
                    text(
                        f"UPDATE lockin.role_requirements SET {field}=:other WHERE role_version_id=:id"
                    ),
                    {"other": uuid4(), "id": draft.id},
                )
        with pytest.raises(IntegrityError), s.begin_nested():
            s.execute(
                text(
                    "INSERT INTO lockin.role_requirements SELECT * FROM lockin.role_requirements WHERE role_version_id=:id"
                ),
                {"id": draft.id},
            )
        # PostgreSQL itself rounds excess scale; public service rejects it before SQL.
        s.execute(
            text(
                "UPDATE lockin.role_requirements SET target=0.1234567 WHERE role_version_id=:id"
            ),
            {"id": draft.id},
        )
        assert s.scalar(
            text(
                "SELECT min(target) FROM lockin.role_requirements WHERE role_version_id=:id"
            ),
            {"id": draft.id},
        ) == Decimal("0.123457")
        with pytest.raises(RoleError, match="decimal_precision"):
            replace_role_requirements(
                s,
                draft.id,
                [
                    _requirement(skills[0]),
                    replace(_requirement(skills[1]), target=Decimal("0.1234567")),
                ],
                expected_revision=2,
            )
        assert _historical(s, draft.id).revision == 2


def test_role_version_lifecycle(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        graph_id, skills = _graph(s)
        draft = _draft(s, graph_id, skills)
        assert (draft.version, draft.revision, draft.state) == (1, 2, "draft")
        with pytest.raises(RoleError, match="stale_revision"):
            replace_role_requirements(s, draft.id, [], expected_revision=1)
        for column, value in [
            ("graph_id", "gen_random_uuid()"),
            ("version", "2"),
            ("role_id", "gen_random_uuid()"),
            ("created_at", "clock_timestamp()"),
            ("state", "'retired'"),
        ]:
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(
                    text(
                        f"UPDATE lockin.role_versions SET {column}={value},revision=revision+1 WHERE id=:id"
                    ),
                    {"id": draft.id},
                )
        published = _publish(s, draft)
        assert (
            published.revision == 3 and published.published_at >= published.created_at
        )
        for statement in (
            "UPDATE lockin.role_requirements SET target=0.6 WHERE role_version_id=:id",
            "DELETE FROM lockin.role_requirements WHERE role_version_id=:id",
            "DELETE FROM lockin.role_versions WHERE id=:id",
        ):
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(text(statement), {"id": draft.id})
        retired = retire_role_version(s, published.id, expected_revision=3)
        assert retired.published_at is not None and retired.retired_at is not None
        assert retired.revision == 4 and retired.retired_at >= retired.published_at
        with pytest.raises(RoleError, match="draft_required"):
            publish_role_version(
                s, retired.id, expected_revision=4, expected_current_id=None
            )
        cloned = clone_role_version(s, retired.id, graph_id)
        assert (cloned.version, cloned.revision, cloned.state) == (2, 1, "draft")
        assert cloned.requirements == retired.requirements
        with pytest.raises(RoleError, match="revision_invalid"):
            retire_role_version(s, retired.id, expected_revision=MAX_REVISION + 1)
        # Overflow is tested with the actual maximum without bypassing lifecycle guards.
        role = create_role(s, slug="overflow-" + uuid4().hex, title="Synthetic")
        s.execute(
            text(
                "INSERT INTO lockin.role_versions(role_id,graph_id,version) VALUES(:r,:g,2147483647)"
            ),
            {"r": role.id, "g": graph_id},
        )
        with pytest.raises(RoleError, match="version_exhausted"):
            create_role_draft(s, role.id, graph_id)


def test_role_publication_and_graph_binding(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        graph_id, skills = _graph(s)
        draft = _draft(s, graph_id, skills[1:])
        assert "prerequisite_missing" in {
            i.code for i in validate_role_version(s, draft.id)
        }
        with pytest.raises(RoleError, match="prerequisite_missing"):
            _publish(s, draft)
        draft = replace_role_requirements(
            s,
            draft.id,
            [_requirement(skills[0], semester=2), _requirement(skills[1])],
            expected_revision=2,
        )
        with pytest.raises(RoleError, match="semester_order"):
            _publish(s, draft)
        draft = replace_role_requirements(
            s, draft.id, [_requirement(x) for x in skills], expected_revision=3
        )
        published = _publish(s, draft)
        assert published.selectable
        order = [r.skill_id for r in published.requirements]
        assert order.index(skills[0]) < order.index(skills[1])
        snapshot = load_role_snapshot(s, published.id)
        assert snapshot.edges == ((skills[0], skills[1]),)
        graph.retire(s, graph_id)
        assert get_role_version(s, published.id) is None
        assert not _historical(s, published.id).selectable
        assert (
            load_role_snapshot(s, published.id, include_history=True).edges
            == snapshot.edges
        )
        assert all(v.id != published.id for v in list_published_roles(s).items)
        with pytest.raises(RoleError, match="role_unavailable"):
            load_role_snapshot(s, published.id)
        with pytest.raises(graph.GraphError, match="graph_state"):
            graph.prerequisites(s, graph_id, [skills[1]])
        cloned = clone_role_version(s, published.id, graph_id)
        with pytest.raises(RoleError, match="graph_unavailable"):
            _publish(s, cloned, published.id)
        # A new graph and the same immutable skills give an explicitly pinned replacement.
        new_graph, _ = _graph(s, skills)
        replacement = clone_role_version(s, published.id, new_graph)
        with pytest.raises(RoleError, match="current_version_conflict"):
            _publish(s, replacement)
        result = _publish(s, replacement, published.id)
        assert result.graph_id == new_graph and result.selectable
        assert _historical(s, published.id).state == "retired"
        # Stable bounded pagination over every selectable role.
        for _ in range(3):
            _publish(s, _draft(s, new_graph, skills))
        seen: list[UUID] = []
        cursor = None
        while True:
            page = list_published_roles(s, cursor=cursor, limit=2)
            seen.extend(v.role.id for v in page.items)
            cursor = page.next_cursor
            if cursor is None:
                break
        assert seen == sorted(set(seen)) and result.role.id in seen


def test_role_optional_requirements(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        graph_id, skills = _graph(s)
        draft = _draft(s, graph_id, skills)
        draft = replace_role_requirements(
            s,
            draft.id,
            [_requirement(skills[0], required=False), _requirement(skills[1])],
            expected_revision=2,
        )
        with pytest.raises(RoleError, match="mandatory_prerequisite"):
            _publish(s, draft)
        draft = replace_role_requirements(
            s,
            draft.id,
            [
                _requirement(skills[0]),
                _requirement(skills[1], required=False),
                _requirement(skills[2], required=False),
            ],
            expected_revision=3,
        )
        published = _publish(s, draft)
        assert published.mandatory_skill_ids == (skills[0],)
        assert len(published.requirements) == 3
        isolated = _draft(s, graph_id, (skills[2],))
        assert _publish(s, isolated).selectable
        empty = _draft(s, graph_id, ())
        with pytest.raises(RoleError, match="mandatory_missing|requirements_empty"):
            _publish(s, empty)
        with pytest.raises(RoleError, match="skill_missing"):
            replace_role_requirements(
                s, empty.id, [_requirement(uuid4())], expected_revision=2
            )


def test_role_concurrent_edits_and_publication(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        graph_id, skills = _graph(s)
        other_graph, _ = _graph(s, skills)
        draft = _draft(s, graph_id, skills)
        old = _publish(s, draft)
        first = clone_role_version(s, old.id, other_graph)
        second = clone_role_version(s, old.id, graph_id)
    barrier = Barrier(2)

    def publish_one(identifier: UUID) -> str:
        with Session(owner_engine) as s, s.begin():
            barrier.wait(timeout=5)
            try:
                publish_role_version(
                    s, identifier, expected_revision=1, expected_current_id=old.id
                )
                return "ok"
            except RoleError as error:
                return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(publish_one, (first.id, second.id)))
    assert sorted(outcomes) == ["current_version_conflict", "ok"]
    barrier = Barrier(2)

    def allocate(_: int) -> int:
        with Session(owner_engine) as s, s.begin():
            barrier.wait(timeout=5)
            return create_role_draft(s, old.role.id, graph_id).version

    with ThreadPoolExecutor(max_workers=2) as pool:
        versions = list(pool.map(allocate, (0, 1)))
    assert sorted(versions) == [4, 5]
    barrier = Barrier(2)
    with Session(owner_engine) as s, s.begin():
        editable = create_role_draft(s, old.role.id, graph_id)

    def edit(_: int) -> str:
        with Session(owner_engine) as s, s.begin():
            barrier.wait(timeout=5)
            try:
                replace_role_requirements(
                    s,
                    editable.id,
                    [_requirement(x) for x in skills],
                    expected_revision=1,
                )
                return "ok"
            except RoleError as error:
                return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(edit, (0, 1))) == ["ok", "stale_revision"]
    with Session(owner_engine) as s, s.begin():
        assert (
            s.scalar(
                text(
                    "SELECT count(*) FROM lockin.role_versions WHERE role_id=:id AND state='published'"
                ),
                {"id": old.role.id},
            )
            == 1
        )


def test_role_transaction_rollback(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        graph_id, skills = _graph(s)
        published = _publish(s, _draft(s, graph_id, skills))
        new_graph, _ = _graph(s, skills)
        replacement = clone_role_version(s, published.id, new_graph)
    with Session(owner_engine) as s:
        with s.begin():
            _publish(s, replacement, published.id)
            assert _historical(s, published.id).state == "retired"
            s.rollback()
        with s.begin():
            assert get_role_version(s, published.id) is not None
            assert _historical(s, published.id).state == "published"
            assert _historical(s, replacement.id).revision == 1
            before = s.execute(
                text(
                    "SELECT current_setting('lock_timeout'),current_setting('statement_timeout')"
                )
            ).one()
            with pytest.raises(RoleError, match="integrity_conflict"):
                create_role(s, slug=published.role.slug, title="Duplicate")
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
            with pytest.raises(RoleError, match="isolation_unsupported"):
                get_role_version(s, published.id)
    # A real bounded lock failure leaves outer work reusable; no shared Session.
    with Session(owner_engine) as holder, holder.begin():
        holder.execute(
            text("SELECT id FROM lockin.graph_versions WHERE id=:id FOR NO KEY UPDATE"),
            {"id": graph_id},
        )
        with Session(owner_engine) as waiter, waiter.begin():
            waiter.execute(text("SET LOCAL lock_timeout='20ms'"))
            with pytest.raises(RoleError, match="database_conflict"):
                get_role_version(waiter, published.id)
            assert waiter.scalar(text("SHOW lock_timeout")) == "20ms"
            assert waiter.scalar(text("SELECT 1")) == 1


def test_role_runtime_denial_and_reprovision(infrastructure: Infrastructure) -> None:
    from sqlalchemy.engine import make_url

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
                assert c.execute(
                    "SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid=%s::regclass",
                    ("lockin." + table,),
                ).fetchone() == (True, False)
                assert c.execute(
                    "SELECT count(*) FROM pg_policies WHERE schemaname='lockin' AND tablename=%s",
                    (table,),
                ).fetchone() == (0,)
                assert c.execute(
                    "SELECT count(*) FROM pg_class c CROSS JOIN LATERAL aclexplode(coalesce(c.relacl,acldefault('r',c.relowner))) a WHERE c.oid=%s::regclass AND a.grantee=0",
                    ("lockin." + table,),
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
                        ("lockin." + table, privilege),
                    ).fetchone() == (False,)
                assert c.execute(
                    "SELECT count(*) FROM pg_attribute a CROSS JOIN LATERAL aclexplode(a.attacl) x WHERE a.attrelid=%s::regclass AND (x.grantee=0 OR x.grantee=(SELECT oid FROM pg_roles WHERE rolname='lockin_app'))",
                    ("lockin." + table,),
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
            "GRANT SELECT ON lockin.career_roles,lockin.role_versions,lockin.role_requirements TO lockin_app,PUBLIC"
        )
        c.execute(
            "GRANT UPDATE (target) ON lockin.role_requirements TO lockin_app,PUBLIC"
        )
        c.execute(
            "GRANT EXECUTE ON FUNCTION lockin.guard_role_version() TO lockin_app,PUBLIC"
        )
    with admin_connection(infrastructure.admin_values, migration.database) as c:
        provision_database(c, migration.password, runtime.password)
        provision_database(c, migration.password, runtime.password)
    verify()
    engine = create_engine(runtime)
    try:
        for table in TABLES:
            with (
                engine.connect() as runtime_connection,
                pytest.raises(DBAPIError) as error,
            ):
                runtime_connection.execute(text("SELECT * FROM lockin." + table))
            assert getattr(error.value.orig, "sqlstate", None) == "42501"
    finally:
        engine.dispose()


def test_role_migration_cycle(infrastructure: Infrastructure, owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        graph_id, skills = _graph(s)
        _publish(s, _draft(s, graph_id, skills))
    config = infrastructure.alembic()
    alembic_command.check(config)
    alembic_command.downgrade(config, "0006")
    with infrastructure.migration_connection() as c:
        assert c.execute(
            "SELECT version_num FROM lockin.alembic_version"
        ).fetchone() == ("0006",)
        assert c.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname='lockin'"
        ).fetchone() == (11,)
        assert c.execute(
            "SELECT state FROM lockin.graph_versions WHERE id=%s", (graph_id,)
        ).fetchone() == ("published",)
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
        ).fetchone() == ("0015",)
        assert c.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname='lockin'"
        ).fetchone() == (41,)
