"""FR-04/NFR-01/06: real PostgreSQL integrity, security and races."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from time import monotonic, perf_counter
from uuid import uuid4

import psycopg
import pytest
from alembic import command as alembic_command
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from lockin_api.catalog.graph import (
    GraphError,
    create_draft,
    create_skill,
    mutate,
    prerequisites,
    publish,
    retire,
)
from lockin_api.db.provision import admin_connection, provision_database

from .test_integration import Infrastructure

pytestmark = pytest.mark.integration


def engine_for(i: Infrastructure):
    return create_engine(
        i.migration.migration_database_url.get_secret_value(), hide_parameters=True
    )


def seed(engine):
    with Session(engine) as s, s.begin():
        a = create_skill(s, "a-" + uuid4().hex, "A")
        b = create_skill(s, "b-" + uuid4().hex, "B")
        c = create_skill(s, "c-" + uuid4().hex, "C")
        g = create_draft(s, int(uuid4().int % 2000000000) + 1)
    return g, a, b, c


def test_graph_integrity_and_atomicity(infrastructure: Infrastructure) -> None:
    engine = engine_for(infrastructure)
    try:
        g, a, b, c = seed(engine)
        with Session(engine) as s, s.begin():
            mutate(s, g, [(a, b)])
            with pytest.raises(GraphError, match="cycle"):
                mutate(s, g, [(b, a)])
            with pytest.raises(GraphError, match="database_conflict"):
                mutate(s, g, [(b, uuid4())])
            # Catching errors and committing must still retain only valid edges.
            assert (
                s.scalar(
                    text("SELECT count(*) FROM lockin.skill_edges WHERE graph_id=:g"),
                    {"g": g},
                )
                == 1
            )
            mutate(s, g, [(b, c)])
            publish(s, g)
            assert prerequisites(s, g, [c]) == (a, b)
        for statement in [
            "UPDATE lockin.skills SET title=title WHERE id=:a",
            "INSERT INTO lockin.skills(slug,title) VALUES(repeat('a',101),'x')",
            "INSERT INTO lockin.skills(slug,title) VALUES('too-long-title',repeat('a',201))",
            "INSERT INTO lockin.skills(slug,title,description) VALUES('too-long-description','x',repeat('a',10001))",
            "INSERT INTO lockin.skill_edges VALUES(:g,:a,:a)",
            "INSERT INTO lockin.skill_edges SELECT graph_id,prerequisite_id,skill_id FROM lockin.skill_edges WHERE graph_id=:g",
            "INSERT INTO lockin.graph_versions(version,state) SELECT version,'draft' FROM lockin.graph_versions WHERE id=:g",
            "DELETE FROM lockin.skills WHERE id=:a",
            "DELETE FROM lockin.skill_edges WHERE graph_id=:g",
            "UPDATE lockin.graph_versions SET state='draft' WHERE id=:g",
            "DELETE FROM lockin.graph_versions WHERE id=:g",
            "INSERT INTO lockin.graph_versions(version,state) VALUES(-1,'draft')",
            "INSERT INTO lockin.skills(slug,title) VALUES('Bad Slug','x')",
            "INSERT INTO lockin.skills(slug,title) VALUES('valid',' ')",
            "INSERT INTO lockin.graph_versions(version,state) VALUES(2100000000,'published')",
        ]:
            with pytest.raises(IntegrityError), engine.begin() as connection:
                connection.execute(text(statement), {"a": a, "g": g})
        with Session(engine) as s, s.begin():
            retire(s, g)
            with pytest.raises(GraphError, match="graph_state"):
                mutate(s, g, [(c, a)])
        # Owner SQL can bypass DAG validation, but supported publication rejects it.
        h, x, y, _ = seed(engine)
        with engine.begin() as c0:
            c0.execute(
                text("INSERT INTO lockin.skill_edges VALUES(:g,:a,:b),(:g,:b,:a)"),
                {"g": h, "a": x, "b": y},
            )
        with Session(engine) as s, s.begin(), pytest.raises(GraphError, match="cycle"):
            publish(s, h)
        with engine.connect() as connection:
            assert set(
                connection.scalars(
                    text("SELECT tablename FROM pg_tables WHERE schemaname='lockin'")
                )
            ) == {
                "skills",
                "graph_versions",
                "skill_edges",
                "alembic_version",
                "app_users",
                "auth_identities",
                "profiles",
                "user_roles",
                "consents",
                "institutions",
                "memberships",
                "career_roles",
                "role_versions",
                "role_requirements",
                "content_items",
                "content_versions",
                "content_skills",
                "content_reviews",
                "assets",
                "question_keys",
                "enrollments",
                "career_explorations",
                "lesson_progress",
                "attempts",
                "code_runs",
                "model_versions",
                "evidence_events",
                "skill_estimates",
                "revision_states",
                "revision_history",
                "weekly_reports",
                "availability",
                "commitments",
                "plan_versions",
                "plan_tasks",
                "switch_previews",
                "curriculum_subjects",
                "subject_skills",
                "project_enrollments",
                "project_artifacts",
                "portfolio_artifacts",
                "share_links",
                "resume_drafts",
                "integrations",
                "repository_links",
                "github_commands",
                "github_activities",
                "judge_cases",
                "jobs",
                "outbox",
                "idempotency_keys",
                "audit_events",
                "usage_events",
            }
            indexes = set(
                connection.scalars(
                    text(
                        "SELECT indexname FROM pg_indexes WHERE schemaname='lockin' AND tablename='skill_edges'"
                    )
                )
            )
            assert indexes == {
                "pk_skill_edges",
                "ix_skill_edges_graph_target",
                "ix_skill_edges_prerequisite_id",
                "ix_skill_edges_skill_id",
            }
        alembic_command.check(infrastructure.alembic())
    finally:
        engine.dispose()


def test_graph_permissions_and_reprovision(infrastructure: Infrastructure) -> None:
    i = infrastructure
    with i.migration_connection() as c:
        c.execute("CREATE TABLE lockin.unlisted_probe(id int, value text)")
        c.execute("GRANT SELECT(value) ON lockin.unlisted_probe TO lockin_app")
    mu = make_url(i.migration.migration_database_url.get_secret_value())
    au = make_url(i.settings.application_database_url.get_secret_value())
    assert mu.password and au.password
    with admin_connection(i.admin_values, mu.database) as c:
        provision_database(c, mu.password, au.password)
        provision_database(c, mu.password, au.password)
    with psycopg.connect(
        au.set(drivername="postgresql").render_as_string(hide_password=False)
    ) as c:
        for table in ("skills", "graph_versions", "skill_edges"):
            assert c.execute(
                "SELECT has_table_privilege(current_user,%s,'SELECT')",
                ("lockin." + table,),
            ).fetchone() == (True,)
            for privilege in (
                "INSERT",
                "UPDATE",
                "DELETE",
                "TRUNCATE",
                "REFERENCES",
                "TRIGGER",
            ):
                assert c.execute(
                    "SELECT has_table_privilege(current_user,%s,%s)",
                    ("lockin." + table, privilege),
                ).fetchone() == (False,)
        assert c.execute(
            "SELECT has_any_column_privilege(current_user,'lockin.unlisted_probe','SELECT')"
        ).fetchone() == (False,)
        assert c.execute(
            "SELECT has_function_privilege(current_user,'lockin.guard_edge()','EXECUTE')"
        ).fetchone() == (False,)
    with i.migration_connection() as c:
        c.execute("DROP TABLE lockin.unlisted_probe")


def race(engine, calls):
    barrier = Barrier(len(calls))

    def run(call):
        with Session(engine) as s, s.begin():
            barrier.wait(timeout=10)
            try:
                call(s)
                return "ok"
            except GraphError as e:
                return e.code

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return list(pool.map(run, calls))


def test_graph_opposing_edges(infrastructure: Infrastructure) -> None:
    e = engine_for(infrastructure)
    try:
        g, a, b, _ = seed(e)
        assert sorted(
            race(
                e, [lambda s: mutate(s, g, [(a, b)]), lambda s: mutate(s, g, [(b, a)])]
            )
        ) == ["cycle", "ok"]
        # Hold a real parent lock until the second session's server-side 1s
        # timeout fires. Events coordinate entry; no timing sleeps.
        h, x, y, _ = seed(e)
        entered = Event()
        pid = []

        def blocked_writer():
            with Session(e) as session, session.begin():
                pid.append(session.scalar(text("SELECT pg_backend_pid()")))
                entered.set()
                started = perf_counter()
                try:
                    mutate(session, h, [(x, y)])
                except GraphError as error:
                    assert error.code == "database_conflict"
                else:
                    raise AssertionError("writer ignored parent lock")
                assert (
                    session.scalar(
                        text(
                            "SELECT count(*) FROM lockin.skill_edges WHERE graph_id=:g"
                        ),
                        {"g": h},
                    )
                    == 0
                )
                return perf_counter() - started

        with e.begin() as holder, ThreadPoolExecutor(max_workers=1) as pool:
            holder.execute(
                text(
                    "SELECT id FROM lockin.graph_versions WHERE id=:g FOR NO KEY UPDATE"
                ),
                {"g": h},
            )
            future = pool.submit(blocked_writer)
            assert entered.wait(5)
            observed = False
            deadline = monotonic() + 0.9
            with e.connect() as observer:
                while monotonic() < deadline:
                    if observer.scalar(
                        text("SELECT cardinality(pg_blocking_pids(:pid))"),
                        {"pid": pid[0]},
                    ):
                        observed = True
                        break
            assert observed, "independent writer never blocked on parent"
            elapsed = future.result(timeout=5)
            print(f"parent lock timeout seconds={elapsed:.6f}")
            assert 0.8 <= elapsed < 5
    finally:
        e.dispose()


def test_graph_publication_mutation_retirement_races(
    infrastructure: Infrastructure,
) -> None:
    e = engine_for(infrastructure)
    try:
        g, a, b, c = seed(e)
        with Session(e) as s, s.begin():
            mutate(s, g, [(a, b)])
        result = race(e, [lambda s: publish(s, g), lambda s: publish(s, g)])
        assert sorted(result) == ["graph_state", "ok"]
        assert sorted(
            race(e, [lambda s: retire(s, g), lambda s: mutate(s, g, [(b, c)])])
        ) == ["graph_state", "ok"]
        h, x, y, z = seed(e)
        with Session(e) as s, s.begin():
            mutate(s, h, [(x, y)])
        result = race(e, [lambda s: publish(s, h), lambda s: mutate(s, h, [(y, z)])])
        assert result[0] == "ok" and result[1] in ("ok", "graph_state")
        with Session(e) as s, s.begin():
            assert prerequisites(s, h, [z]) in ((), (x, y))
    finally:
        e.dispose()


def test_graph_database_exact_limits(infrastructure: Infrastructure) -> None:
    e = engine_for(infrastructure)
    try:
        ids = [uuid4() for _ in range(5001)]
        with e.begin() as c:
            c.execute(
                text(
                    "INSERT INTO lockin.skills(id,slug,title) VALUES(:id,:slug,:title)"
                ),
                [
                    {"id": v, "slug": "limit-" + v.hex, "title": "Synthetic"}
                    for v in ids
                ],
            )
        with Session(e) as s, s.begin():
            g = create_draft(s, int(uuid4().int % 2000000000) + 1)
        edges = [(ids[a], ids[a + 1]) for a in range(4999)]
        edges += [
            (ids[a], ids[b])
            for a in range(5000)
            for b in range(a + 2, min(5000, a + 8))
        ][: 25000 - len(edges)]
        started = perf_counter()
        for offset in range(0, len(edges), 1000):
            with Session(e) as s, s.begin():
                mutate(s, g, edges[offset : offset + 1000])
        with Session(e) as s, s.begin():
            elapsed_start = perf_counter()
            assert len(publish(s, g)) == 5000
            print(
                f"exact-limit PostgreSQL publish seconds={perf_counter() - elapsed_start:.6f}"
            )
        print(
            f"exact-limit 25 mutation batches plus publish seconds={perf_counter() - started:.6f}"
        )
        with Session(e) as s, s.begin():
            h = create_draft(s, int(uuid4().int % 2000000000) + 1)
        with e.begin() as c:
            c.execute(
                text("INSERT INTO lockin.skill_edges VALUES(:g,:a,:b)"),
                [{"g": h, "a": a, "b": b} for a, b in edges],
            )
            c.execute(
                text("INSERT INTO lockin.skill_edges VALUES(:g,:a,:b)"),
                {"g": h, "a": ids[4999], "b": ids[5000]},
            )
        with Session(e) as s, s.begin(), pytest.raises(GraphError, match="edge_limit"):
            publish(s, h)
        with Session(e) as s, s.begin(), pytest.raises(GraphError, match="batch_limit"):
            mutate(s, h, [(ids[0], ids[1])] * 1001)
    finally:
        e.dispose()
