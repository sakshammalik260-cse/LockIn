"""FR-25/28/NFR-01/03/06: real PostgreSQL institution and membership tests."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import psycopg
import pytest
from alembic import command as alembic_command
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from lockin_api.authorization.service import load_synthetic_actor
from lockin_api.campus.service import (
    CampusError,
    activate_membership,
    create_institution,
    create_pending_membership,
    evaluate_effective_membership,
    get_institution,
    get_institution_by_slug,
    get_membership,
    list_institution_memberships,
    list_user_memberships,
    reinstate_institution,
    reinstate_membership,
    retire_institution,
    revoke_membership,
    suspend_institution,
    suspend_membership,
    update_institution,
    update_membership_assignment,
)
from lockin_api.db.provision import admin_connection, provision_database
from lockin_api.identity.service import provision_synthetic_account, transition_account

from .test_integration import Infrastructure

pytestmark = pytest.mark.integration
CAMPUS_TABLES = ("institutions", "memberships")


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


def _create_active_user(session: Session, label: str = "Student") -> UUID:
    user_id = provision_synthetic_account(
        session,
        issuer="synthetic:" + uuid4().hex,
        subject=uuid4().hex,
        display_name=f"Synthetic {label}",
    )
    transition_account(session, user_id, "active", expected_epoch=0)
    return user_id


def test_institution_creation_retrieval_and_constraints(owner_engine) -> None:
    slug = "inst-" + uuid4().hex[:12]
    with Session(owner_engine) as s, s.begin():
        created = create_institution(s, name="National Tech Institute", slug=slug)
        assert created.status == "active"
        assert created.version == 1
        assert created.retired_at is None
        assert created.updated_at >= created.created_at
        assert get_institution(s, created.id) == created
        assert get_institution_by_slug(s, slug) == created
        assert get_institution(s, uuid4()) is None
        assert get_institution_by_slug(s, "missing-" + uuid4().hex[:8]) is None

        with pytest.raises(CampusError, match="institution_conflict"):
            create_institution(s, name="Duplicate Slug", slug=slug)

        updated = update_institution(
            s, created.id, name="National Tech University", expected_version=1
        )
        assert updated.name == "National Tech University"
        assert updated.version == 2
        assert updated.slug == slug
        assert updated.updated_at >= created.updated_at

        with pytest.raises(CampusError, match="stale_version"):
            update_institution(s, created.id, name="Stale Edit", expected_version=1)

    # Raw SQL database constraint and trigger checks.
    with Session(owner_engine) as s:
        for bad_sql, params in [
            (
                "INSERT INTO lockin.institutions(name,slug) VALUES(:n,:s)",
                {"n": "   ", "s": "valid-" + uuid4().hex[:6]},
            ),
            (
                "INSERT INTO lockin.institutions(name,slug) VALUES(:n,:s)",
                {"n": "Valid", "s": "Bad_Slug"},
            ),
            (
                "INSERT INTO lockin.institutions(name,slug,status) VALUES(:n,:s,'suspended')",
                {"n": "Valid", "s": "s-" + uuid4().hex[:6]},
            ),
            (
                "INSERT INTO lockin.institutions(name,slug,version) VALUES(:n,:s,2)",
                {"n": "Valid", "s": "v-" + uuid4().hex[:6]},
            ),
        ]:
            with s.begin(), pytest.raises(IntegrityError):
                s.execute(text(bad_sql), params)
        for bad_update in (
            "UPDATE lockin.institutions SET slug='hijacked' WHERE id=:id",
            "UPDATE lockin.institutions SET version=1 WHERE id=:id",
            "DELETE FROM lockin.institutions WHERE id=:id",
        ):
            with s.begin(), pytest.raises(IntegrityError):
                s.execute(text(bad_update), {"id": created.id})


def test_institution_lifecycle_retirement_and_concurrency(owner_engine) -> None:
    slug = "life-" + uuid4().hex[:12]
    with Session(owner_engine) as s, s.begin():
        inst = create_institution(s, name="Lifecycle Inst", slug=slug)
        with pytest.raises(CampusError, match="institution_transition_invalid"):
            reinstate_institution(s, inst.id, expected_version=1)
        suspended = suspend_institution(s, inst.id, expected_version=1)
        assert suspended.status == "suspended" and suspended.version == 2
        reinstated = reinstate_institution(s, inst.id, expected_version=2)
        assert reinstated.status == "active" and reinstated.version == 3
        retired = retire_institution(s, inst.id, expected_version=3)
        assert retired.status == "retired"
        assert retired.version == 4
        assert retired.retired_at is not None
        assert retired.retired_at >= retired.created_at
        with pytest.raises(CampusError, match="institution_retired"):
            update_institution(s, inst.id, name="Post Retire", expected_version=4)
        for fn in (
            lambda: suspend_institution(s, inst.id, expected_version=4),
            lambda: reinstate_institution(s, inst.id, expected_version=4),
            lambda: retire_institution(s, inst.id, expected_version=4),
        ):
            with pytest.raises(CampusError, match="institution_transition_invalid"):
                fn()

    # Concurrent institution updates serialize via FOR NO KEY UPDATE.
    with Session(owner_engine) as s, s.begin():
        race_inst = create_institution(
            s, name="Race Inst", slug="race-" + uuid4().hex[:12]
        )
    barrier = Barrier(2)

    def race_suspend(action: str) -> str:
        with Session(owner_engine) as s, s.begin():
            barrier.wait(timeout=5)
            try:
                if action == "suspend":
                    suspend_institution(s, race_inst.id, expected_version=1)
                else:
                    retire_institution(s, race_inst.id, expected_version=1)
                return "ok"
            except CampusError as error:
                return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(race_suspend, ("suspend", "retire")))
    assert sorted(outcomes) == ["ok", "stale_version"]


def test_membership_constraints_and_foreign_keys(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        user_id = _create_active_user(s)
        inst = create_institution(s, name="FK Inst", slug="fk-" + uuid4().hex[:12])
        m = create_pending_membership(
            s,
            institution_id=inst.id,
            user_id=user_id,
            cohort="2026-cse",
            membership_role="student",
        )
        assert m.status == "pending" and m.version == 1

    # FK missing targets, NO ACTION parent delete protection, and SQL trigger guards.
    with Session(owner_engine) as s:
        with s.begin(), pytest.raises(CampusError, match="user_missing"):
            create_pending_membership(
                s, institution_id=inst.id, user_id=uuid4(), cohort="2026-cse"
            )
        with s.begin(), pytest.raises(CampusError, match="institution_missing"):
            create_pending_membership(
                s, institution_id=uuid4(), user_id=user_id, cohort="2026-cse"
            )
        for bad_insert, params in [
            (
                "INSERT INTO lockin.memberships(institution_id,user_id,cohort,membership_role) VALUES(:i,:u,'bad cohort','student')",
                {"i": inst.id, "u": user_id},
            ),
            (
                "INSERT INTO lockin.memberships(institution_id,user_id,cohort,membership_role) VALUES(:i,:u,'2026-cse','superadmin')",
                {"i": inst.id, "u": user_id},
            ),
            (
                "INSERT INTO lockin.memberships(institution_id,user_id,cohort,membership_role,status,activated_at) VALUES(:i,:u,'2026-cse','student','active',now())",
                {"i": inst.id, "u": user_id},
            ),
            (
                "INSERT INTO lockin.memberships(institution_id,user_id,cohort,membership_role,version) VALUES(:i,:u,'2026-cse','student',2)",
                {"i": inst.id, "u": user_id},
            ),
        ]:
            with s.begin(), pytest.raises(IntegrityError):
                s.execute(text(bad_insert), params)
        for bad_mutation in (
            "UPDATE lockin.memberships SET user_id=gen_random_uuid() WHERE id=:m",
            "UPDATE lockin.memberships SET institution_id=gen_random_uuid() WHERE id=:m",
            "UPDATE lockin.memberships SET version=1 WHERE id=:m",
            "DELETE FROM lockin.memberships WHERE id=:m",
            "DELETE FROM lockin.institutions WHERE id=:i",
            "DELETE FROM lockin.app_users WHERE id=:u",
        ):
            with s.begin(), pytest.raises(IntegrityError):
                s.execute(
                    text(bad_mutation),
                    {"m": m.id, "i": inst.id, "u": user_id},
                )


def test_membership_multi_institution_and_rejoin_history(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        user_id = _create_active_user(s, "Multi")
        inst_a = create_institution(
            s, name="Inst Alpha", slug="alpha-" + uuid4().hex[:10]
        )
        inst_b = create_institution(
            s, name="Inst Beta", slug="beta-" + uuid4().hex[:10]
        )
        m_a = create_pending_membership(
            s,
            institution_id=inst_a.id,
            user_id=user_id,
            cohort="2026-cse",
            membership_role="student",
        )
        m_a = activate_membership(s, m_a.id, expected_version=1)
        m_b = create_pending_membership(
            s,
            institution_id=inst_b.id,
            user_id=user_id,
            cohort="2026-faculty",
            membership_role="coordinator",
        )
        m_b = activate_membership(s, m_b.id, expected_version=1)

        # Duplicate non-terminal membership in same institution fails across pending/active/suspended.
        with pytest.raises(CampusError, match="membership_conflict"):
            create_pending_membership(
                s,
                institution_id=inst_a.id,
                user_id=user_id,
                cohort="2027-cse",
                membership_role="student",
            )
        m_a = suspend_membership(s, m_a.id, expected_version=2)
        with pytest.raises(CampusError, match="membership_conflict"):
            create_pending_membership(
                s,
                institution_id=inst_a.id,
                user_id=user_id,
                cohort="2027-cse",
                membership_role="student",
            )

        # Revoke m_a; m_b stays active, and user can rejoin inst_a with a new row.
        revoked_a = revoke_membership(s, m_a.id, expected_version=3)
        assert revoked_a.status == "revoked" and revoked_a.revoked_at is not None
        assert get_membership(s, m_b.id).status == "active"  # type: ignore[union-attr]

        rejoined_a = create_pending_membership(
            s,
            institution_id=inst_a.id,
            user_id=user_id,
            cohort="2027-aiml",
            membership_role="coordinator",
        )
        rejoined_a = activate_membership(s, rejoined_a.id, expected_version=1)
        assert rejoined_a.id != revoked_a.id
        assert get_membership(s, revoked_a.id).status == "revoked"  # type: ignore[union-attr]

        # Coordinator membership confers neither global capabilities nor consent.
        actor = load_synthetic_actor(s, user_id)
        assert {r.value for r in actor.roles} == {"student"}
        assert (
            s.scalar(
                text("SELECT count(*) FROM lockin.consents WHERE user_id=:u"),
                {"u": user_id},
            )
            == 0
        )


def test_membership_lifecycle_activation_timestamp_and_parent_guards(
    owner_engine,
) -> None:
    with Session(owner_engine) as s, s.begin():
        user_id = _create_active_user(s, "Life")
        inst = create_institution(
            s, name="Life Inst", slug="life-m-" + uuid4().hex[:10]
        )
        m = create_pending_membership(
            s,
            institution_id=inst.id,
            user_id=user_id,
            cohort="2026-ece",
            membership_role="student",
        )
        assert m.activated_at is None
        with pytest.raises(CampusError, match="membership_transition_invalid"):
            suspend_membership(s, m.id, expected_version=1)
        with pytest.raises(CampusError, match="membership_transition_invalid"):
            reinstate_membership(s, m.id, expected_version=1)

        activated = activate_membership(s, m.id, expected_version=1)
        first_activated_at = activated.activated_at
        assert first_activated_at is not None
        assert first_activated_at >= activated.created_at

        suspended = suspend_membership(s, m.id, expected_version=2)
        assert suspended.activated_at == first_activated_at

        reinstated = reinstate_membership(s, m.id, expected_version=3)
        assert reinstated.status == "active"
        assert reinstated.version == 4
        assert reinstated.activated_at == first_activated_at

        edited = update_membership_assignment(
            s,
            m.id,
            expected_version=4,
            cohort="2026-ece-honors",
            membership_role="coordinator",
        )
        assert edited.cohort == "2026-ece-honors"
        assert edited.membership_role == "coordinator"
        assert edited.version == 5
        with pytest.raises(CampusError, match="stale_version"):
            suspend_membership(s, m.id, expected_version=4)

        revoked = revoke_membership(s, m.id, expected_version=5)
        assert revoked.status == "revoked"
        assert revoked.activated_at == first_activated_at
        assert revoked.revoked_at is not None
        with pytest.raises(CampusError, match="membership_revoked"):
            update_membership_assignment(s, m.id, expected_version=6, cohort="2027-ece")
        for fn in (
            lambda: activate_membership(s, m.id, expected_version=6),
            lambda: suspend_membership(s, m.id, expected_version=6),
            lambda: reinstate_membership(s, m.id, expected_version=6),
            lambda: revoke_membership(s, m.id, expected_version=6),
        ):
            with pytest.raises(CampusError, match="membership_transition_invalid"):
                fn()

    # Inactive user / suspended or retired institution blocks creation & activation,
    # while revocation remains permitted.
    with Session(owner_engine) as s, s.begin():
        pending_user = provision_synthetic_account(
            s,
            issuer="synthetic:" + uuid4().hex,
            subject=uuid4().hex,
            display_name="Pending User",
        )
        active_user = _create_active_user(s, "ParentGuard")
        active_inst = create_institution(
            s, name="Guard Inst", slug="guard-" + uuid4().hex[:10]
        )
        with pytest.raises(CampusError, match="user_unavailable"):
            create_pending_membership(
                s,
                institution_id=active_inst.id,
                user_id=pending_user,
                cohort="2026-cse",
            )
        m_pending = create_pending_membership(
            s,
            institution_id=active_inst.id,
            user_id=active_user,
            cohort="2026-cse",
        )
        transition_account(s, active_user, "suspended", expected_epoch=1)
        with pytest.raises(CampusError, match="user_unavailable"):
            activate_membership(s, m_pending.id, expected_version=1)
        transition_account(s, active_user, "active", expected_epoch=2)

        active_inst = suspend_institution(s, active_inst.id, expected_version=1)
        with pytest.raises(CampusError, match="institution_unavailable"):
            create_pending_membership(
                s,
                institution_id=active_inst.id,
                user_id=active_user,
                cohort="2026-cse",
            )
        with pytest.raises(CampusError, match="institution_unavailable"):
            activate_membership(s, m_pending.id, expected_version=1)

        # Retire institution and move user to deletion_pending; revoke still succeeds.
        retire_institution(s, active_inst.id, expected_version=2)
        transition_account(s, active_user, "deletion_pending", expected_epoch=3)
        revoked_pending = revoke_membership(s, m_pending.id, expected_version=1)
        assert revoked_pending.status == "revoked"


def test_membership_effective_affiliation_and_no_cascade(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        user_id = _create_active_user(s, "Effective")
        inst = create_institution(s, name="Eff Inst", slug="eff-" + uuid4().hex[:10])
        m = create_pending_membership(
            s, institution_id=inst.id, user_id=user_id, cohort="2026-ds"
        )
        eff_pending = evaluate_effective_membership(s, m.id)
        assert not eff_pending.effective and eff_pending.reason == "membership_inactive"

        m = activate_membership(s, m.id, expected_version=1)
        eff_active = evaluate_effective_membership(s, m.id)
        assert eff_active.effective and eff_active.reason == "active"

        # Suspend institution: stored membership stays 'active', effective becomes False.
        inst = suspend_institution(s, inst.id, expected_version=1)
        stored = get_membership(s, m.id)
        assert stored is not None and stored.status == "active"
        eff_inst_susp = evaluate_effective_membership(s, m.id)
        assert (
            not eff_inst_susp.effective
            and eff_inst_susp.reason == "institution_unavailable"
        )

        # Reinstate institution, then suspend user: stored membership remains 'active'.
        inst = reinstate_institution(s, inst.id, expected_version=2)
        assert evaluate_effective_membership(s, m.id).effective
        transition_account(s, user_id, "suspended", expected_epoch=1)
        stored_after_user_susp = get_membership(s, m.id)
        assert (
            stored_after_user_susp is not None
            and stored_after_user_susp.status == "active"
        )
        eff_user_susp = evaluate_effective_membership(s, m.id)
        assert (
            not eff_user_susp.effective and eff_user_susp.reason == "user_unavailable"
        )

        # Retire institution: stored membership still 'active', effective permanently False.
        transition_account(s, user_id, "active", expected_epoch=2)
        retire_institution(s, inst.id, expected_version=3)
        stored_after_retire = get_membership(s, m.id)
        assert (
            stored_after_retire is not None and stored_after_retire.status == "active"
        )
        eff_retired = evaluate_effective_membership(s, m.id)
        assert (
            not eff_retired.effective
            and eff_retired.reason == "institution_unavailable"
        )
        assert not evaluate_effective_membership(s, uuid4()).effective


def test_membership_pagination_filtering_and_rollback(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        inst = create_institution(s, name="Page Inst", slug="page-" + uuid4().hex[:10])
        users = [_create_active_user(s, f"Page{idx}") for idx in range(5)]
        created_ids = []
        for idx, uid in enumerate(users):
            role = "coordinator" if idx == 4 else "student"
            cohort = "2026-a" if idx < 3 else "2026-b"
            m = create_pending_membership(
                s,
                institution_id=inst.id,
                user_id=uid,
                cohort=cohort,
                membership_role=role,
            )
            if idx != 2:
                m = activate_membership(s, m.id, expected_version=1)
            created_ids.append(m.id)

        p1 = list_institution_memberships(s, inst.id, limit=2)
        p2 = list_institution_memberships(s, inst.id, cursor=p1.next_cursor, limit=2)
        p3 = list_institution_memberships(s, inst.id, cursor=p2.next_cursor, limit=2)
        assert len(p1.items) == 2 and p1.next_cursor is not None
        assert len(p2.items) == 2 and p2.next_cursor is not None
        assert len(p3.items) == 1 and p3.next_cursor is None
        seen = [item.id for page in (p1, p2, p3) for item in page.items]
        assert seen == created_ids

        filtered = list_institution_memberships(
            s,
            inst.id,
            cohort="2026-a",
            membership_role="student",
            status="active",
        )
        assert [m.id for m in filtered.items] == [created_ids[0], created_ids[1]]

        # User memberships pagination and effective_only under institution suspension.
        u0_page = list_user_memberships(s, users[0], effective_only=True)
        assert [m.id for m in u0_page.items] == [created_ids[0]]
        suspend_institution(s, inst.id, expected_version=1)
        assert list_institution_memberships(s, inst.id, effective_only=True).items == ()
        assert list_user_memberships(s, users[0], effective_only=True).items == ()
        # Unfiltered listing still shows stored rows without cascading status change.
        assert len(list_institution_memberships(s, inst.id).items) == 5

    # Explicit rollback and savepoint isolation on conflict.
    with Session(owner_engine) as s:
        with s.begin():
            before_count = s.scalar(text("SELECT count(*) FROM lockin.institutions"))
        with pytest.raises(RuntimeError), s.begin():
            create_institution(s, name="Rolled Back", slug="rb-" + uuid4().hex[:10])
            raise RuntimeError("abort outer tx")
        with s.begin():
            assert (
                s.scalar(text("SELECT count(*) FROM lockin.institutions"))
                == before_count
            )
            inst_keep = create_institution(
                s, name="Savepoint Keep", slug="keep-" + uuid4().hex[:10]
            )
            with pytest.raises(CampusError, match="institution_conflict"):
                create_institution(s, name="Dup", slug=inst_keep.slug)
            assert get_institution(s, inst_keep.id) is not None


def test_membership_concurrent_creation_and_races(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        user_id = _create_active_user(s, "Race")
        inst = create_institution(s, name="Race Members", slug="rm-" + uuid4().hex[:10])

    barrier = Barrier(2)

    def join_once(cohort: str) -> str:
        with Session(owner_engine) as s, s.begin():
            barrier.wait(timeout=5)
            try:
                create_pending_membership(
                    s,
                    institution_id=inst.id,
                    user_id=user_id,
                    cohort=cohort,
                    membership_role="student",
                )
                return "ok"
            except CampusError as error:
                return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(join_once, ("2026-cse", "2026-ece")))
    assert sorted(results) == ["membership_conflict", "ok"]

    # Concurrent membership activation vs. account suspension (canonical lock order).
    with Session(owner_engine) as s, s.begin():
        user_b = _create_active_user(s, "LockOrder")
        m_b = create_pending_membership(
            s, institution_id=inst.id, user_id=user_b, cohort="2026-cse"
        )
    barrier = Barrier(2)

    def race_activate_vs_suspend(action: str) -> str:
        with Session(owner_engine) as s, s.begin():
            barrier.wait(timeout=5)
            try:
                if action == "activate":
                    activate_membership(s, m_b.id, expected_version=1)
                else:
                    transition_account(s, user_b, "suspended", expected_epoch=1)
                return f"{action}:ok"
            except CampusError as error:
                return f"{action}:{error.code}"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted(pool.map(race_activate_vs_suspend, ("activate", "suspend")))
    assert outcomes in (
        ["activate:ok", "suspend:ok"],
        ["activate:user_unavailable", "suspend:ok"],
    )


def test_campus_runtime_denial_and_provisioner_rerun(
    infrastructure: Infrastructure,
) -> None:
    with infrastructure.migration_connection() as c:
        for table in CAMPUS_TABLES:
            assert c.execute(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class c "
                "JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname='lockin' AND c.relname=%s",
                (table,),
            ).fetchone() == (True, False)
            assert c.execute(
                "SELECT count(*) FROM pg_policies WHERE schemaname='lockin' AND tablename=%s",
                (table,),
            ).fetchone() == (0,)
            # PUBLIC is an ACL grantee (OID 0), not a pg_roles role name.
            assert c.execute(
                "SELECT count(*) FROM pg_class c "
                "CROSS JOIN LATERAL aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a "
                "WHERE c.oid=%s::regclass AND a.grantee=0",
                ("lockin." + table,),
            ).fetchone() == (0,)
            for principal in ("lockin_app",):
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
                        "SELECT has_table_privilege(%s,%s,%s)",
                        (principal, "lockin." + table, privilege),
                    ).fetchone() == (False,)
        for fn in ("lockin.guard_institution()", "lockin.guard_membership()"):
            assert c.execute(
                "SELECT count(*) FROM pg_proc p "
                "CROSS JOIN LATERAL aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a "
                "WHERE p.oid=%s::regprocedure AND a.grantee=0",
                (fn,),
            ).fetchone() == (0,)
            for principal in ("lockin_app",):
                assert c.execute(
                    "SELECT has_function_privilege(%s,%s,'EXECUTE')",
                    (principal, fn),
                ).fetchone() == (False,)

        # Inject stray privileges, rerun provisioner twice, verify cleanup & catalog SELECT.
        c.execute(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON lockin.institutions, lockin.memberships TO lockin_app"
        )
        c.execute(
            "GRANT EXECUTE ON FUNCTION lockin.guard_institution(), lockin.guard_membership() TO lockin_app"
        )

    migration = make_url(
        infrastructure.migration.migration_database_url.get_secret_value()
    )
    runtime = make_url(
        infrastructure.settings.application_database_url.get_secret_value()
    )
    assert migration.password and runtime.password
    with admin_connection(infrastructure.admin_values, migration.database) as c:
        provision_database(c, migration.password, runtime.password)
        provision_database(c, migration.password, runtime.password)

    with infrastructure.migration_connection() as c:
        for table in CAMPUS_TABLES:
            assert c.execute(
                "SELECT has_table_privilege('lockin_app',%s,'SELECT')",
                ("lockin." + table,),
            ).fetchone() == (False,)
        for fn in ("lockin.guard_institution()", "lockin.guard_membership()"):
            assert c.execute(
                "SELECT has_function_privilege('lockin_app',%s,'EXECUTE')",
                (fn,),
            ).fetchone() == (False,)
        for catalog_table in ("skills", "graph_versions", "skill_edges"):
            assert c.execute(
                "SELECT has_table_privilege('lockin_app',%s,'SELECT')",
                ("lockin." + catalog_table,),
            ).fetchone() == (True,)

    with (
        psycopg.connect(
            runtime.set(drivername="postgresql").render_as_string(hide_password=False),
            connect_timeout=3,
        ) as rc,
        rc.cursor() as cur,
    ):
        for table in CAMPUS_TABLES:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                cur.execute("SELECT count(*) FROM lockin." + table)
            rc.rollback()


def test_campus_migration_cycle(infrastructure: Infrastructure, owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        user_id = _create_active_user(s, "Migration")
    config = infrastructure.alembic()
    alembic_command.check(config)
    alembic_command.downgrade(config, "0005")
    with infrastructure.migration_connection() as c:
        assert c.execute(
            "SELECT version_num FROM lockin.alembic_version"
        ).fetchone() == ("0005",)
        assert c.execute(
            "SELECT to_regclass('lockin.institutions'), to_regclass('lockin.memberships')"
        ).fetchone() == (None, None)
        assert c.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname='lockin'"
        ).fetchone() == (9,)
        assert c.execute(
            "SELECT status FROM lockin.app_users WHERE id=%s", (user_id,)
        ).fetchone() == ("active",)
        assert c.execute(
            "SELECT extversion FROM pg_extension WHERE extname='vector'"
        ).fetchone() == ("0.8.7",)
    alembic_command.upgrade(config, "head")
    alembic_command.upgrade(config, "head")
    alembic_command.check(config)
    with infrastructure.migration_connection() as c:
        assert c.execute(
            "SELECT version_num FROM lockin.alembic_version"
        ).fetchone() == ("0014",)
        assert c.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname='lockin'"
        ).fetchone() == (37,)
        assert c.execute(
            "SELECT has_table_privilege('lockin_app','lockin.institutions','SELECT')"
        ).fetchone() == (False,)
        assert c.execute(
            "SELECT has_table_privilege('lockin_app','lockin.memberships','SELECT')"
        ).fetchone() == (False,)
