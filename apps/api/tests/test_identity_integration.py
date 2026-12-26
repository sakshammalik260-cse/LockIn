"""FR-01/NFR-01/03: real private persistence; synthetic identities only."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from lockin_api.db.provision import admin_connection, provision_database
from lockin_api.identity.service import (
    IdentityError,
    advance_auth_epoch,
    provision_synthetic_account,
    transition_account,
)

from .test_integration import Infrastructure

pytestmark = pytest.mark.integration
PRIVATE = ("app_users", "auth_identities", "profiles", "user_roles")


def account(session: Session, issuer: str | None = None, subject: str | None = None):
    return provision_synthetic_account(
        session,
        issuer=issuer or "synthetic:" + uuid4().hex,
        subject=subject or uuid4().hex,
        display_name="Synthetic student",
    )


def counts(session: Session):
    return tuple(
        session.scalar(text("SELECT count(*) FROM lockin." + table))
        for table in PRIVATE
    )


def test_identity_atomic_provisioning(infrastructure: Infrastructure) -> None:
    engine = create_engine(
        infrastructure.migration.migration_database_url.get_secret_value(),
        hide_parameters=True,
    )
    try:
        issuer = "synthetic:" + uuid4().hex
        with Session(engine) as s, s.begin():
            a = account(s, issuer, "Subject")
            b = account(s, issuer + "-other", "Subject")
            c = account(s, issuer, "subject")
            d = account(s, issuer.upper(), "Subject")
            assert len({a, b, c, d}) == 4
            assert s.execute(
                text(
                    "SELECT status,auth_epoch,deleted_at FROM lockin.app_users WHERE id=:id"
                ),
                {"id": a},
            ).one() == ("pending", 0, None)
            assert s.execute(
                text("SELECT role FROM lockin.user_roles WHERE user_id=:id"), {"id": a}
            ).scalars().all() == ["student"]
            assert s.execute(
                text(
                    "SELECT adult_confirmed,preferences FROM lockin.profiles WHERE user_id=:id"
                ),
                {"id": a},
            ).one() == (False, {})
            before = counts(s)
            with pytest.raises(IdentityError, match="persistence_conflict"):
                account(s, issuer, "Subject")
            assert counts(s) == before  # all three preceding inserts were rolled back
            # One-to-many is supported in storage, not exposed as account linking.
            s.execute(
                text(
                    "INSERT INTO lockin.auth_identities(issuer,subject,user_id) VALUES(:i,:s,:u)"
                ),
                {"i": issuer, "s": "second-mapping", "u": a},
            )
            assert (
                s.scalar(
                    text(
                        "SELECT count(*) FROM lockin.auth_identities WHERE user_id=:u"
                    ),
                    {"u": a},
                )
                == 2
            )
        with Session(engine) as s:
            with s.begin():
                before = counts(s)
            with pytest.raises(RuntimeError), s.begin():
                account(s)
                raise RuntimeError("synthetic rollback")
            with s.begin():
                assert counts(s) == before
    finally:
        engine.dispose()


def test_identity_lifecycle_and_epochs(infrastructure: Infrastructure) -> None:
    engine = create_engine(
        infrastructure.migration.migration_database_url.get_secret_value(),
        hide_parameters=True,
    )
    try:
        with Session(engine) as s, s.begin():
            a = account(s)
            assert transition_account(s, a, "active", expected_epoch=0) == 1
            assert transition_account(s, a, "suspended", expected_epoch=1) == 2
            assert transition_account(s, a, "active", expected_epoch=2) == 3
            assert advance_auth_epoch(s, a, expected_epoch=3) == 4
            with pytest.raises(IdentityError, match="stale_epoch"):
                advance_auth_epoch(s, a, expected_epoch=3)
            assert transition_account(s, a, "deletion_pending", expected_epoch=4) == 5
            for target in ("active", "deleted", "pending"):
                with pytest.raises(IdentityError, match="transition_invalid"):
                    transition_account(s, a, target, expected_epoch=5)
            assert s.execute(
                text(
                    "SELECT status,auth_epoch,deleted_at FROM lockin.app_users WHERE id=:id"
                ),
                {"id": a},
            ).one() == ("deletion_pending", 5, None)
        # Completion is privileged fixture SQL only; no completion/restore primitive.
        with engine.begin() as c:
            c.execute(
                text(
                    "UPDATE lockin.app_users SET status='deleted',auth_epoch=auth_epoch+1 WHERE id=:id"
                ),
                {"id": a},
            )
            assert (
                c.scalar(
                    text(
                        "SELECT deleted_at >= created_at FROM lockin.app_users WHERE id=:id"
                    ),
                    {"id": a},
                )
                is True
            )
        statements = [
            "UPDATE lockin.app_users SET status='active',auth_epoch=auth_epoch+1 WHERE id=:id",
            "UPDATE lockin.app_users SET auth_epoch=auth_epoch+1 WHERE id=:id",
            "DELETE FROM lockin.app_users WHERE id=:id",
        ]
        for sql in statements:
            with pytest.raises(IntegrityError), engine.begin() as c:
                c.execute(text(sql), {"id": a})
        for state in ("pending", "suspended"):
            with Session(engine) as s, s.begin():
                b = account(s)
                epoch = 0
                if state == "suspended":
                    transition_account(s, b, "active", expected_epoch=0)
                    epoch = transition_account(s, b, "suspended", expected_epoch=1)
                transition_account(s, b, "deletion_pending", expected_epoch=epoch)
    finally:
        engine.dispose()


def test_identity_database_constraints(infrastructure: Infrastructure) -> None:
    engine = create_engine(
        infrastructure.migration.migration_database_url.get_secret_value(),
        hide_parameters=True,
    )
    try:
        with Session(engine) as s, s.begin():
            a = account(s)
            b = account(s)
        bad = [
            "UPDATE lockin.app_users SET id=:b WHERE id=:a",
            "UPDATE lockin.app_users SET created_at=created_at+interval '1 second' WHERE id=:a",
            "UPDATE lockin.app_users SET status='active' WHERE id=:a",
            "UPDATE lockin.app_users SET auth_epoch=-1 WHERE id=:a",
            "UPDATE lockin.app_users SET auth_epoch=5 WHERE id=:a",
            "UPDATE lockin.app_users SET deleted_at=now() WHERE id=:a",
            "INSERT INTO lockin.app_users(status) VALUES('admin')",
            "INSERT INTO lockin.app_users(status) VALUES('active')",
            "UPDATE lockin.profiles SET user_id=:b WHERE user_id=:a",
            "UPDATE lockin.profiles SET preferences='[]'::jsonb WHERE user_id=:a",
            "UPDATE lockin.profiles SET preferences=jsonb_build_object('role','admin') WHERE user_id=:a",
            "UPDATE lockin.profiles SET display_name=repeat('x',101) WHERE user_id=:a",
            "UPDATE lockin.profiles SET display_name=' ' WHERE user_id=:a",
            "UPDATE lockin.profiles SET timezone='' WHERE user_id=:a",
            "UPDATE lockin.profiles SET locale='?' WHERE user_id=:a",
            "UPDATE lockin.profiles SET education_year=5 WHERE user_id=:a",
            "UPDATE lockin.profiles SET availability_revision=-1 WHERE user_id=:a",
            "UPDATE lockin.auth_identities SET user_id=:b WHERE user_id=:a",
            "UPDATE lockin.auth_identities SET subject='changed' WHERE user_id=:a",
            "DELETE FROM lockin.auth_identities WHERE user_id=:a",
            "INSERT INTO lockin.auth_identities(issuer,subject,user_id) VALUES('synthetic:no-parent','s',:missing)",
            "INSERT INTO lockin.auth_identities(issuer,subject,user_id) VALUES(repeat('i',513),'s',:a)",
            "INSERT INTO lockin.auth_identities(issuer,subject,user_id) VALUES('synthetic:test',repeat('s',256),:a)",
            "INSERT INTO lockin.user_roles VALUES(:a,'root')",
            "INSERT INTO lockin.user_roles VALUES(:a,'student')",
            "UPDATE lockin.user_roles SET role='admin' WHERE user_id=:a",
            "DELETE FROM lockin.user_roles WHERE user_id=:a",
        ]
        for sql in bad:
            with pytest.raises(IntegrityError), engine.begin() as c:
                c.execute(text(sql), {"a": a, "b": b, "missing": uuid4()})
        with engine.connect() as c:
            assert (
                c.scalar(
                    text(
                        "SELECT collation_name FROM information_schema.columns WHERE table_schema='lockin' AND table_name='auth_identities' AND column_name='issuer'"
                    )
                )
                == "C"
            )
            assert set(
                c.scalars(
                    text(
                        "SELECT indexname FROM pg_indexes WHERE schemaname='lockin' AND tablename='auth_identities'"
                    )
                )
            ) == {"pk_auth_identities", "ix_auth_identities_user_id"}
    finally:
        engine.dispose()


def test_identity_runtime_denial_and_rls(infrastructure: Infrastructure) -> None:
    i = infrastructure
    url = make_url(i.settings.application_database_url.get_secret_value()).set(
        drivername="postgresql"
    )
    for table in PRIVATE:
        for sql in (
            "INSERT INTO lockin." + table + " DEFAULT VALUES",
            "SELECT * FROM lockin." + table,
            "DELETE FROM lockin." + table,
            "UPDATE lockin."
            + table
            + " SET "
            + ("id=id" if table == "app_users" else "user_id=user_id"),
        ):
            with (
                pytest.raises(psycopg.errors.InsufficientPrivilege),
                psycopg.connect(url.render_as_string(hide_password=False)) as c,
            ):
                c.execute(sql)
    # Transaction-local test grants isolate RLS from ACL denial. No policies,
    # production roles or persistent grants are added. Administrator SET ROLE
    # is confined to this disposable database and rolled back entirely.
    database = make_url(i.migration.migration_database_url.get_secret_value()).database
    assert database and database.startswith("lockin_test_")
    with admin_connection(i.admin_values, database) as c:
        try:
            for table in PRIVATE:
                c.execute(
                    "GRANT SELECT,INSERT,UPDATE,DELETE ON lockin."
                    + table
                    + " TO lockin_app"
                )
            rows = c.execute(
                "SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='lockin' AND relname=ANY(%s)",
                (list(PRIVATE),),
            ).fetchall()
            assert len(rows) == 4 and all(
                enabled and not forced for _, enabled, forced in rows
            )
            assert c.execute(
                "SELECT count(*) FROM pg_policies WHERE schemaname='lockin' AND tablename=ANY(%s)",
                (list(PRIVATE),),
            ).fetchone() == (0,)
            c.execute("SET LOCAL ROLE lockin_app")
            for table in PRIVATE:
                assert c.execute("SELECT * FROM lockin." + table).fetchall() == []
            c.execute("SELECT set_config('lockin.actor_id',%s,true)", (str(uuid4()),))
            for table in PRIVATE:
                assert c.execute("SELECT * FROM lockin." + table).fetchall() == []
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
                c.execute("INSERT INTO lockin.app_users DEFAULT VALUES")
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
                c.execute("SET LOCAL row_security=off")
                c.execute("SELECT * FROM lockin.app_users")
        finally:
            c.rollback()
    with psycopg.connect(url.render_as_string(hide_password=False)) as c:
        assert c.execute(
            "SELECT has_table_privilege(current_user,'lockin.app_users','SELECT')"
        ).fetchone() == (False,)


def test_identity_provisioner_rerun(infrastructure: Infrastructure) -> None:
    i = infrastructure
    mu = make_url(i.migration.migration_database_url.get_secret_value())
    au = make_url(i.settings.application_database_url.get_secret_value())
    assert mu.password and au.password
    with i.migration_connection() as c:
        c.execute("GRANT SELECT(display_name) ON lockin.profiles TO lockin_app")
        c.execute("GRANT EXECUTE ON FUNCTION lockin.guard_account() TO lockin_app")
    with admin_connection(i.admin_values, mu.database) as c:
        provision_database(c, mu.password, au.password)
        provision_database(c, mu.password, au.password)
    with i.migration_connection() as c:
        for table in PRIVATE:
            for permission in (
                "SELECT",
                "INSERT",
                "UPDATE",
                "DELETE",
                "TRUNCATE",
                "REFERENCES",
                "TRIGGER",
            ):
                assert c.execute(
                    "SELECT has_table_privilege(%s,%s,%s)",
                    ("lockin_app", "lockin." + table, permission),
                ).fetchone() == (False,)
        assert c.execute(
            "SELECT has_any_column_privilege('lockin_app','lockin.profiles','SELECT')"
        ).fetchone() == (False,)
        assert c.execute(
            "SELECT has_function_privilege('lockin_app','lockin.guard_account()','EXECUTE')"
        ).fetchone() == (False,)
        for table in ("skills", "graph_versions", "skill_edges"):
            assert c.execute(
                "SELECT has_table_privilege(%s,%s,%s)",
                ("lockin_app", "lockin." + table, "SELECT"),
            ).fetchone() == (True,)


def test_identity_concurrent_provisioning_and_epoch(
    infrastructure: Infrastructure,
) -> None:
    engine = create_engine(
        infrastructure.migration.migration_database_url.get_secret_value(),
        hide_parameters=True,
    )
    try:
        issuer = "synthetic:" + uuid4().hex
        barrier = Barrier(2)

        def create():
            with Session(engine) as s, s.begin():
                barrier.wait(timeout=5)
                try:
                    return str(account(s, issuer, "duplicate"))
                except IdentityError as e:
                    return e.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(lambda _: create(), range(2)))
        assert result.count("persistence_conflict") == 1
        with Session(engine) as s, s.begin():
            assert (
                s.scalar(
                    text("SELECT count(*) FROM lockin.auth_identities WHERE issuer=:i"),
                    {"i": issuer},
                )
                == 1
            )
            # No orphan parent/profile/role from the losing transaction.
            assert (
                s.scalar(
                    text(
                        "SELECT count(*) FROM lockin.app_users u WHERE NOT EXISTS(SELECT 1 FROM lockin.auth_identities a WHERE a.user_id=u.id)"
                    )
                )
                == 0
            )
            a = account(s)
            transition_account(s, a, "active", expected_epoch=0)
        barrier = Barrier(2)

        def change(target):
            with Session(engine) as s, s.begin():
                barrier.wait(timeout=5)
                try:
                    transition_account(s, a, target, expected_epoch=1)
                    return "ok"
                except IdentityError as e:
                    return e.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(change, ("suspended", "deletion_pending")))
        assert sorted(result) == ["ok", "stale_epoch"]
        with Session(engine) as s, s.begin():
            assert (
                s.scalar(
                    text("SELECT auth_epoch FROM lockin.app_users WHERE id=:a"),
                    {"a": a},
                )
                == 2
            )
    finally:
        engine.dispose()


def test_identity_migration_cycle(infrastructure: Infrastructure) -> None:
    config = infrastructure.alembic()
    command.check(config)
    with infrastructure.migration_connection() as c:
        marker = c.execute(
            "INSERT INTO lockin.skills(slug,title) VALUES(%s,'Synthetic migration marker') RETURNING id",
            ("migration-" + uuid4().hex,),
        ).fetchone()
        assert marker is not None
    command.downgrade(config, "0003")
    with infrastructure.migration_connection() as c:
        assert c.execute(
            "SELECT version_num FROM lockin.alembic_version"
        ).fetchone() == ("0003",)
        assert c.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname='lockin'"
        ).fetchone() == (4,)
        assert c.execute(
            "SELECT extversion FROM pg_extension WHERE extname='vector'"
        ).fetchone() == ("0.8.7",)
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    command.check(config)
    with infrastructure.migration_connection() as c:
        assert c.execute(
            "SELECT version_num FROM lockin.alembic_version"
        ).fetchone() == ("0017",)
        assert c.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname='lockin'"
        ).fetchone() == (44,)
        assert c.execute(
            "SELECT count(*) FROM lockin.skills WHERE id=%s", (marker[0],)
        ).fetchone() == (1,)
