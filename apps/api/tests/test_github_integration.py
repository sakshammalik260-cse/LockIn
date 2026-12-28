"""FR-20/NFR-01/03/06/08, disposable PostgreSQL and fixture-only provider."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from inspect import unwrap
from threading import Barrier
from time import perf_counter
from uuid import uuid4

import pytest
from alembic import command as alembic
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from lockin_api.application.workflows import github as gh
from lockin_api.consent import service as consent
from lockin_api.consent.policy import PolicyCatalogue, SyntheticPolicy
from lockin_api.identity.service import transition_account
from lockin_api.integrations.contracts import Access, Activity, GithubError, Selection
from lockin_api.integrations.provider import (
    Claim,
    Failure,
    Fixture,
    Page,
    Result,
    retrieve,
)
from lockin_api.operations import service as ops
from lockin_api.operations.contracts import OperationsError, SyntheticJob

from .test_assessment_integration import _student
from .test_github import NOW, SUBJECT, account, commit, page, pages, repo
from .test_integration import infrastructure as infra_fixture

pytestmark = pytest.mark.integration
POLICY = PolicyCatalogue(
    (
        SyntheticPolicy(
            purpose="github_integration",
            version="synthetic.github.v1",
            contents="Synthetic fixture access.",
            active=True,
        ),
    )
)


@pytest.fixture(scope="module")
def world():
    source = unwrap(infra_fixture)()
    infra = next(source)
    engine = create_engine(
        infra.migration.migration_database_url.get_secret_value(), hide_parameters=True
    )
    try:
        yield engine, infra
    finally:
        engine.dispose()
        source.close()


@pytest.fixture
def db(world):
    with Session(world[0]) as s, s.begin():
        user = _student(s)
    return (*world, user)


def grant(db, revision=0):
    with Session(db[0]) as s, s.begin():
        return consent.grant(
            s,
            db[2],
            purpose="github_integration",
            policy_version="synthetic.github.v1",
            catalogue=POLICY,
            expected_revision=revision,
            request_id=uuid4(),
        )


def withdraw(db):
    with Session(db[0]) as s, s.begin():
        consent.withdraw(
            s,
            db[2],
            purpose="github_integration",
            policy_version="synthetic.github.v1",
            catalogue=POLICY,
            request_id=uuid4(),
        )


def call(db, fn, *args, **kwargs):
    with Session(db[0]) as s, s.begin():
        return fn(s, db[2], *args, **kwargs)


def cmd(db, fn, *args, **kwargs):
    command_id = kwargs.pop("command_id", uuid4())
    key = kwargs.pop("key", command_id.hex)
    if fn is not gh.disconnect:
        kwargs.setdefault("catalogue", POLICY)
    return call(db, fn, *args, command_id=command_id, key=key, **kwargs)


def connection(db):
    return call(db, gh.get_connection, catalogue=POLICY)


def setup(db, *, private=False):
    grant(db)
    cmd(db, gh.connect, account(subject=db[2].hex))
    return cmd(
        db,
        gh.select_repositories,
        (Selection(provider_repo_id="repo", private_opt_in=private),),
        expected_revision=1,
    )


def submit(db):
    return cmd(db, gh.start_sync, expected_revision=connection(db).revision)


def claim(db, receipt=None, *, lease_seconds=60, page_size=100):
    receipt = receipt or submit(db)
    return call(
        db,
        gh.claim_sync,
        receipt.command_id,
        uuid4(),
        catalogue=POLICY,
        lease_seconds=lease_seconds,
        page_size=page_size,
    )


def observe(ticket: Claim, *, offset=1, **kwargs):
    item = page(
        ticket,
        offset=offset,
        account=account(subject=ticket.subject, offset=offset, login="new-login"),
        **kwargs,
    )
    return retrieve(ticket, Fixture((item,)))


def finish(db, result: Result):
    with Session(db[0]) as s, s.begin():
        return gh.complete_sync(s, result, catalogue=POLICY)


def fail(db, result: Result):
    with Session(db[0]) as s, s.begin():
        return gh.resolve_failure(s, result, catalogue=POLICY)


def sync(db, *, offset=1, **kwargs):
    return finish(db, observe(claim(db), offset=offset, **kwargs))


def rows(db, query, **params):
    with Session(db[0]) as s, s.begin():
        return s.execute(text(query), {"user": db[2], **params}).all()


def events(db):
    return rows(
        db,
        "SELECT event_type,payload,aggregate_id FROM lockin.outbox WHERE user_id=:user AND event_type LIKE 'github.%' ORDER BY created_at,id",
    )


def test_github_schema_and_migration_cycle(world) -> None:
    engine, infra = world
    cfg = infra.alembic()
    alembic.check(cfg)
    with Session(engine) as s, s.begin():
        assert (
            s.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname='lockin'"))
            == 53
        )
        assert (
            s.scalar(text("SELECT version_num FROM lockin.alembic_version")) == "0020"
        )
        for name in (
            "integrations",
            "repository_links",
            "github_commands",
            "github_activities",
        ):
            assert s.execute(
                text(
                    "SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid=to_regclass(:table)"
                ),
                {"table": "lockin." + name},
            ).one() == (True, False)
            assert not s.scalar(
                text(
                    "SELECT count(*) FROM pg_policies WHERE schemaname='lockin' AND tablename=:name"
                ),
                {"name": name},
            )
            assert not s.scalar(
                text(
                    "SELECT count(*) FROM information_schema.role_table_grants WHERE table_schema='lockin' AND table_name=:name AND grantee IN ('lockin_app','PUBLIC')"
                ),
                {"name": name},
            )
            assert not s.scalar(
                text(
                    "SELECT count(*) FROM pg_constraint WHERE contype='f' AND conrelid=to_regclass(:table) AND confdeltype<>'a'"
                ),
                {"table": "lockin." + name},
            )
        for name in ("guard_github", "guard_github_portfolio"):
            assert s.execute(
                text(
                    "SELECT prosecdef,has_function_privilege('lockin_app',oid,'EXECUTE') FROM pg_proc WHERE pronamespace='lockin'::regnamespace AND proname=:name"
                ),
                {"name": name},
            ).one() == (False, False)
    alembic.downgrade(cfg, "0019")
    with Session(engine) as s, s.begin():
        assert (
            s.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname='lockin'"))
            == 49
        )
        assert (
            s.scalar(text("SELECT version_num FROM lockin.alembic_version")) == "0019"
        )
        assert (
            s.scalar(text("SELECT extversion FROM pg_extension WHERE extname='vector'"))
            == "0.8.7"
        )
        assert (
            s.scalar(
                text(
                    "SELECT count(*) FROM information_schema.columns WHERE table_schema='lockin' AND column_name='github_snapshot'"
                )
            )
            == 0
        )
    alembic.upgrade(cfg, "head")
    alembic.check(cfg)


def test_github_consent_connection_and_permanent_replay(db) -> None:
    assert connection(db) is None
    identity = account(subject=db[2].hex)
    with pytest.raises(GithubError, match="consent_required"):
        cmd(db, gh.connect, identity)
    grant(db)
    assert connection(db) is None
    with pytest.raises(GithubError):
        cmd(db, gh.connect, identity, catalogue=PolicyCatalogue())
    receipt = cmd(db, gh.connect, identity)
    assert connection(db).eligible
    assert cmd(db, gh.connect, identity, command_id=receipt.command_id).replayed
    # Same isolated clock fixture used by the existing Operations expiry test.
    with Session(db[0]) as s, s.begin():
        s.execute(
            text(
                "ALTER TABLE lockin.idempotency_keys DISABLE TRIGGER idempotency_guard"
            )
        )
        s.execute(
            text(
                "UPDATE lockin.idempotency_keys SET created_at=created_at-interval '2 days',completed_at=completed_at-interval '2 days',expires_at=expires_at-interval '2 days' WHERE caller_id=:user"
            ),
            {"user": db[2]},
        )
        s.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        s.execute(
            text("ALTER TABLE lockin.idempotency_keys ENABLE TRIGGER idempotency_guard")
        )
    assert cmd(db, gh.connect, identity, command_id=receipt.command_id).replayed
    assert cmd(
        db, gh.connect, identity, command_id=receipt.command_id, key=uuid4().hex
    ).replayed
    with pytest.raises(GithubError, match="command_id_conflict"):
        cmd(
            db,
            gh.connect,
            account(subject=db[2].hex, login="other"),
            command_id=receipt.command_id,
            key=uuid4().hex,
        )
    assert len(events(db)) == 1
    assert rows(
        db,
        "SELECT encrypted_token_ref,scopes FROM lockin.integrations WHERE user_id=:user",
    ) == [(None, [])]
    with Session(db[0]) as s, s.begin():
        for sql in (
            "UPDATE lockin.integrations SET encrypted_token_ref='forbidden' WHERE user_id=:user",
            "UPDATE lockin.integrations SET provider_account_id='other',revision=revision+1 WHERE user_id=:user",
            "UPDATE lockin.github_commands SET outcome='failed' WHERE user_id=:user",
            "DELETE FROM lockin.integrations WHERE user_id=:user",
        ):
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(text(sql), {"user": db[2]})


def test_github_concurrent_subject_ownership(db) -> None:
    with Session(db[0]) as s, s.begin():
        other = (*db[:2], _student(s))
    grant(db)
    grant(other)
    barrier = Barrier(2)

    def worker(target):
        barrier.wait(timeout=5)
        try:
            return cmd(target, gh.connect, account(subject=db[2].hex))
        except OperationsError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, (db, other)))
    assert results.count("integrity_conflict") == 1
    owner = db if connection(db) else other
    rival = other if owner == db else db
    cmd(owner, gh.disconnect, expected_revision=1)
    with pytest.raises(OperationsError, match="integrity_conflict"):
        cmd(rival, gh.connect, account(subject=db[2].hex, login="different"))
    assert connection(rival) is None


def test_github_reauthorization_and_selection_reset(db) -> None:
    setup(db)
    sync(db, repositories=(repo(),))
    before = connection(db)
    assert before.login == "new-login" and before.provider_account_id == db[2].hex
    pending = submit(db)
    withdraw(db)
    assert not connection(db).eligible
    grant(db, 2)
    assert not connection(db).eligible
    with pytest.raises(GithubError, match="subject_mismatch"):
        cmd(
            db,
            gh.reauthorize,
            account(subject=SUBJECT, offset=2),
            expected_revision=before.revision,
        )
    cmd(
        db,
        gh.reauthorize,
        account(subject=db[2].hex, offset=2),
        expected_revision=before.revision,
    )
    after = connection(db)
    assert (
        after.eligible
        and after.revision == before.revision + 1
        and after.checkpoint is None
    )
    assert call(db, gh.list_repositories, catalogue=POLICY) == ()
    assert rows(
        db, "SELECT outcome FROM lockin.github_commands WHERE id=:id", id=pending.id
    ) == [("cancelled",)]
    with pytest.raises(GithubError, match="selection_required"):
        submit(db)
    cmd(
        db,
        gh.select_repositories,
        (Selection(provider_repo_id="repo"),),
        expected_revision=after.revision,
    )
    sync(db, offset=3, repositories=(repo(),))
    assert len(call(db, gh.list_repositories, catalogue=POLICY)) == 1


@pytest.mark.parametrize("status", ["suspended", "deletion_pending"])
def test_github_revocation_inactive_and_terminal(db, status) -> None:
    setup(db)
    withdraw(db)
    with Session(db[0]) as s, s.begin():
        transition_account(s, db[2], status, expected_epoch=1)
    with pytest.raises(GithubError, match="student_ineligible"):
        submit(db)
    receipt = cmd(db, gh.disconnect, expected_revision=2)
    assert cmd(
        db, gh.disconnect, expected_revision=2, command_id=receipt.command_id
    ).replayed
    assert connection(db).revoked_at and not connection(db).eligible
    assert [e[0] for e in events(db)].count("github.connection.disconnected") == 1


def test_github_selection_and_access_denial(db) -> None:
    setup(db)
    sync(db, repositories=(repo(),))
    before = connection(db)
    event_count = len(events(db))
    cmd(
        db,
        gh.select_repositories,
        (Selection(provider_repo_id="repo"),),
        expected_revision=before.revision,
    )
    assert len(events(db)) == event_count and connection(db) == before
    result = observe(
        claim(db), offset=2, repositories=(repo("private-name", private=True),)
    )
    assert result.window is None and result.denied == ("repo",)
    assert fail(db, result).outcome == "failed"
    assert connection(db).checkpoint == before.checkpoint
    assert call(db, gh.list_repositories, catalogue=POLICY) == ()
    assert rows(
        db,
        "SELECT metadata->>'name' FROM lockin.repository_links WHERE integration_id=:id",
        id=before.id,
    ) == [("project",)]
    cmd(
        db,
        gh.select_repositories,
        (Selection(provider_repo_id="repo", private_opt_in=True),),
        expected_revision=connection(db).revision,
    )
    sync(db, offset=3, repositories=(repo(private=True),))
    assert (
        call(db, gh.list_repositories, catalogue=POLICY)[0].repository.visibility
        == "private"
    )
    ticket = claim(db)
    proof = Access(
        provider_account_id=ticket.subject,
        provider_repo_id="repo",
        observed_at=NOW + timedelta(days=4),
        visibility="unknown",
        accessible=False,
    )
    fail(db, observe(ticket, offset=4, access=(proof,)))
    assert not call(db, gh.list_repositories, catalogue=POLICY)
    cmd(db, gh.select_repositories, (), expected_revision=connection(db).revision)
    assert connection(db).checkpoint is None


def test_github_attribution_rename_and_incremental(db) -> None:
    setup(db)
    who = db[2].hex
    pr = Activity(
        provider_repo_id="repo",
        kind="pull_request",
        provider_activity_id="pr",
        occurred_at=NOW,
        submitter_account_id=who,
        state="open",
    )
    records = (
        commit(author=who),
        commit("committer", author=None, committer=who),
        commit("unknown", author=None),
        commit("other", author="other"),
        pr,
    )
    sync(db, repositories=(repo(), repo()), activities=records + records)
    (first,) = call(db, gh.list_repositories, catalogue=POLICY)
    assert first.contributed and not first.owned and first.repository.fork
    activity = call(db, gh.list_contributions, catalogue=POLICY)
    assert (
        len(activity) == 3
        and sum(a.authored for a in activity)
        == sum(a.committed for a in activity)
        == sum(a.submitted for a in activity)
        == 1
    )
    assert not any(a.merged for a in activity)
    merged = pr.model_copy(
        update={"state": "merged", "merged_at": NOW + timedelta(days=1)}
    )
    sync(db, offset=2, repositories=(repo("renamed"),), activities=(merged,))
    (after,) = call(db, gh.list_repositories, catalogue=POLICY)
    assert after.id == first.id and after.repository.name == "renamed"
    assert sum(a.merged for a in call(db, gh.list_contributions, catalogue=POLICY)) == 1
    for offset, item, code in (
        (3, pr, "merge_regression"),
        (3, commit(author="other"), "attribution_conflict"),
        (1, merged, "stale_observation"),
    ):
        result = observe(claim(db), offset=offset, activities=(item,))
        with pytest.raises(GithubError, match=code):
            finish(db, result)
        fail(db, result)
    assert connection(db).checkpoint == "checkpoint-2"
    result = observe(claim(db), offset=2, repositories=(repo("conflicting"),))
    with pytest.raises(GithubError, match="observation_conflict"):
        finish(db, result)
    fail(db, result)


def test_github_concurrent_sync_and_stale_worker(db) -> None:
    setup(db)
    barrier = Barrier(2)

    def worker(_):
        barrier.wait(timeout=5)
        try:
            return submit(db)
        except GithubError as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, range(2)))
    assert results.count("sync_in_progress") == 1
    receipt = next(r for r in results if not isinstance(r, str))
    with Session(db[0]) as s, s.begin():
        assert not ops.claim_jobs(s, uuid4())
    ticket = claim(db, receipt)
    result = observe(ticket, repositories=(repo(),))
    forged = replace(
        result, claim=replace(ticket, lease=replace(ticket.lease, worker_id=uuid4()))
    )
    with pytest.raises(OperationsError, match="lease_lost"):
        finish(db, forged)
    finish(db, result)
    with pytest.raises(GithubError):
        finish(db, result)
    assert len([e for e in events(db) if e[0] == "github.sync.completed"]) == 1


@pytest.mark.parametrize("change", ["withdraw", "suspend", "disconnect", "selection"])
def test_github_inflight_invalidation(db, change) -> None:
    setup(db)
    result = observe(claim(db), repositories=(repo(),))
    if change == "withdraw":
        withdraw(db)
    elif change == "suspend":
        with Session(db[0]) as s, s.begin():
            transition_account(s, db[2], "suspended", expected_epoch=1)
    elif change == "disconnect":
        cmd(db, gh.disconnect, expected_revision=2)
    else:
        cmd(db, gh.select_repositories, (), expected_revision=2)
    with pytest.raises(GithubError):
        finish(db, result)
    if change in ("withdraw", "suspend"):
        assert fail(db, result).outcome == "cancelled"
    assert connection(db).checkpoint is None
    assert rows(
        db,
        "SELECT count(*) FROM lockin.repository_links WHERE integration_id=:id AND metadata<>'{}'",
        id=connection(db).id,
    ) == [(0,)]
    assert [e[0] for e in events(db)].count("github.sync.cancelled") == 1


def test_github_rollback_and_atomic_checkpoint(db) -> None:
    setup(db)
    receipt = submit(db)
    with Session(db[0]) as s, s.begin():
        rolled = gh.claim_sync(s, db[2], receipt.command_id, uuid4(), catalogue=POLICY)
        s.rollback()
    with pytest.raises(GithubError, match="claim_not_committed"):
        retrieve(rolled, Fixture((page(rolled),)))
    with Session(db[0]) as s, s.begin():
        ticket = gh.claim_sync(s, db[2], receipt.command_id, uuid4(), catalogue=POLICY)
        with pytest.raises(GithubError, match="claim_transaction_open"):
            retrieve(ticket, Fixture((page(ticket),)))
    result = observe(
        ticket, repositories=(repo(),), activities=(commit(author=db[2].hex),)
    )
    with Session(db[0]) as s, s.begin():
        gh.complete_sync(s, result, catalogue=POLICY)
        s.rollback()
    assert not call(db, gh.list_repositories, catalogue=POLICY)
    assert not call(db, gh.list_contributions, catalogue=POLICY)
    assert connection(db).checkpoint is None
    assert finish(db, result).outcome == "succeeded"
    assert connection(db).checkpoint == "checkpoint-1"
    assert len([e for e in events(db) if e[0] == "github.sync.completed"]) == 1


def test_github_retry_hints_and_other_jobs(db) -> None:
    setup(db)
    result = retrieve(
        claim(db), Fixture((Failure(code="rate_limited", retry_after=86400),))
    )
    assert fail(db, result).outcome is None
    assert rows(
        db,
        "SELECT max_attempts,round(extract(epoch from run_after-updated_at)) FROM lockin.jobs WHERE id=:job",
        job=result.claim.lease.id,
    ) == [(3, 86400)]
    cmd(db, gh.select_repositories, (), expected_revision=2)
    cmd(
        db,
        gh.select_repositories,
        (Selection(provider_repo_id="repo"),),
        expected_revision=3,
    )
    assert (
        fail(
            db,
            retrieve(
                claim(db), Fixture((Failure(code="rate_limited", retry_after=86401),))
            ),
        ).outcome
        == "failed"
    )
    assert rows(
        db,
        "SELECT attempts->0->>'outcome' FROM lockin.github_commands WHERE user_id=:user AND outcome='failed'",
    ) == [("manual_retry",)]
    with Session(db[0]) as s, s.begin():
        job = ops.enqueue_job(
            s, "synthetic.noop", SyntheticJob(schema_version=1, operation_id=uuid4())
        )
        (running,) = ops.claim_jobs(s, uuid4())
        assert running.id == job.id and running.lease_owner
        lease = replace(result.claim.lease, id=job.id, worker_id=running.lease_owner)
        with pytest.raises(OperationsError, match="retry_hint_unsupported"):
            ops.fail_job(s, lease, "transient", minimum_delay_seconds=500)
        pending = ops.fail_job(s, lease, "transient")
        assert pending.state == "pending"
        assert (pending.run_after - pending.created_at).total_seconds() < 6
        ops.cancel_job(s, job.id)


def test_github_interrupted_recovery_and_terminal_reconciliation(db) -> None:
    setup(db)
    receipt = submit(db)
    for generation in (1, 2, 3):
        ticket = claim(db, receipt, lease_seconds=1)
        assert ticket.lease.generation == generation
        if generation > 1:
            stale = observe(ticket, repositories=(repo(),))
        with Session(db[0]) as s, s.begin():
            job = ops.load_github_job(s, db[2], ticket.lease.id)
            s.execute(
                text("SELECT pg_sleep_until(:deadline)"), {"deadline": job.lease_until}
            )
            recovered = ops.recover_expired_jobs(s)
            current = next(j for j in recovered if j.id == job.id)
            if generation < 3:
                assert current.state == "pending"
        if generation > 1:
            with pytest.raises(OperationsError, match="lease_lost"):
                finish(db, stale)
        if generation < 3:
            with Session(db[0]) as s, s.begin():
                s.execute(
                    text("SELECT pg_sleep_until(:deadline)"),
                    {"deadline": current.run_after},
                )
    assert current.state == "failed"
    call(db, gh.reconcile_terminal)
    call(db, gh.reconcile_terminal)
    assert rows(
        db,
        "SELECT outcome,jsonb_array_length(attempts) FROM lockin.github_commands WHERE id=:id",
        id=receipt.id,
    ) == [("failed", 3)]
    assert len([e for e in events(db) if e[0] == "github.sync.failed"]) == 1
    assert submit(db).outcome is None


def test_github_retry_and_incomplete_windows(db) -> None:
    setup(db)
    receipt = submit(db)
    ticket = claim(db, receipt)
    transient = retrieve(ticket, Fixture((Failure(code="transient"),)))
    assert fail(db, transient).outcome is None
    with Session(db[0]) as s, s.begin():
        job = ops.load_github_job(s, db[2], ticket.lease.id)
        s.execute(text("SELECT pg_sleep_until(:deadline)"), {"deadline": job.run_after})
    ticket = claim(db, receipt)
    incomplete = page(
        ticket,
        account=account(subject=ticket.subject, offset=1),
        repositories=(repo(),),
        complete=False,
        checkpoint=None,
        next_cursor="more",
    )
    result = retrieve(ticket, Fixture((incomplete,)))
    assert result.failure and fail(db, result).outcome == "failed"
    assert not call(db, gh.list_repositories, catalogue=POLICY)
    assert connection(db).checkpoint is None


def test_github_owner_isolation_and_pagination(db) -> None:
    setup(db)
    sync(
        db,
        repositories=(repo(),),
        activities=tuple(commit(str(i), author=db[2].hex) for i in range(99)),
    )
    first = call(db, gh.list_contributions, catalogue=POLICY)
    rest = call(
        db,
        gh.list_contributions,
        catalogue=POLICY,
        limit=100,
        cursor=(first[-1].created_at, first[-1].id),
    )
    assert (
        len(first) == 20
        and len(rest) == 79
        and not {a.id for a in first} & {a.id for a in rest}
    )
    with pytest.raises(GithubError, match="limit_invalid"):
        call(db, gh.list_contributions, catalogue=POLICY, limit=101)
    with Session(db[0]) as s, s.begin():
        other = (*db[:2], _student(s))
    setup(other)
    assert not call(other, gh.list_repositories, catalogue=POLICY)
    assert not call(other, gh.list_contributions, catalogue=POLICY)


@contextmanager
def measure(db, name):
    engine = db[0]
    count = 0
    acquired = None

    def record(conn, cursor, statement, parameters, context, many):
        nonlocal count, acquired
        count += 1
        if (
            acquired is None
            and "lockin.app_users" in statement
            and "FOR NO KEY UPDATE" in statement
        ):
            acquired = perf_counter()

    event.listen(engine, "after_cursor_execute", record)
    started = perf_counter()
    try:
        yield
    finally:
        end = perf_counter()
        event.remove(engine, "after_cursor_execute", record)
        assert acquired is not None
        print(
            "github measured:",
            name,
            {
                "queries": count,
                "db_ms": round((end - started) * 1000, 2),
                "lock_ms": round((end - acquired) * 1000, 2),
            },
        )


def test_github_batch_measurements(db) -> None:
    grant(db)
    with measure(db, "connect"):
        cmd(db, gh.connect, account(subject=db[2].hex))
    withdraw(db)
    grant(db, 2)
    with measure(db, "reauthorize"):
        cmd(db, gh.reauthorize, account(subject=db[2].hex), expected_revision=1)
    with measure(db, "selection"):
        cmd(
            db,
            gh.select_repositories,
            (Selection(provider_repo_id="repo"),),
            expected_revision=2,
        )
    with measure(db, "initial_claim"):
        receipt = cmd(db, gh.start_sync, expected_revision=3)
        ticket = claim(db, receipt)
    result = observe(
        ticket, repositories=(repo(),), activities=(commit(author=db[2].hex),)
    )
    with measure(db, "initial"):
        finish(db, result)
    ticket = claim(db)
    duplicate = observe(
        ticket, repositories=(repo(),), activities=(commit(author=db[2].hex),) * 2
    )
    with measure(db, "duplicates"):
        finish(db, duplicate)
    start = perf_counter()
    with measure(db, "incremental_claim"):
        ticket = claim(db)
    items = tuple(commit(str(i), author=db[2].hex) for i in range(1000))
    fixture = Fixture(
        tuple(
            p.model_copy(
                update={
                    "account": account(subject=db[2].hex, login="new-login", offset=2)
                }
            )
            for p in pages(ticket, items, offset=2)
        )
    )
    pulled = perf_counter()
    raw = tuple(
        fixture.page(p.cursor) for p in fixture.responses if isinstance(p, Page)
    )
    fetched = perf_counter()

    class Preloaded:
        def page(self, cursor: str | None) -> bytes:
            return raw[int(cursor or 0) // 100]

    result = retrieve(ticket, Preloaded())
    validated = perf_counter()
    assert result.window and len(result.window.activities) == 1000
    with measure(db, "incremental_1000"):
        finish(db, result)
    print(
        "github measured: phases",
        {
            "fixture_ms": round((fetched - pulled) * 1000, 2),
            "validation_ms": round((validated - fetched) * 1000, 2),
            "total_ms": round((perf_counter() - start) * 1000, 2),
        },
    )
    ticket = claim(db)
    duplicate = Fixture(
        tuple(
            p.model_copy(
                update={
                    "account": account(subject=db[2].hex, login="new-login", offset=3)
                }
            )
            for p in pages(ticket, items, offset=3)
        )
    )
    updated = retrieve(ticket, duplicate)
    with measure(db, "update_1000"):
        finish(db, updated)
    assert rows(
        db,
        "SELECT count(*) FROM lockin.github_activities WHERE repository_link_id IN (SELECT id FROM lockin.repository_links WHERE integration_id=:id) AND revision=2",
        id=connection(db).id,
    ) == [(1000,)]
    with measure(db, "repositories"):
        assert len(call(db, gh.list_repositories, catalogue=POLICY)) == 1
    with measure(db, "activities"):
        assert len(call(db, gh.list_contributions, catalogue=POLICY, limit=100)) == 100
    ticket = claim(db)
    with Session(db[0]) as s, s.begin():
        ops.cancel_job(s, ticket.lease.id)
    with measure(db, "terminal"):
        call(db, gh.reconcile_terminal)


def test_github_reconciliation_rollback_and_epoch_fence(db, monkeypatch) -> None:
    setup(db)
    record = submit(db)
    ticket = claim(db, record)
    result = observe(
        ticket, repositories=(repo(),), activities=(commit(author=db[2].hex),)
    )
    original = ops.append_outbox_event

    def reject(*args, **kwargs):
        raise OperationsError("event_write_failed")

    monkeypatch.setattr(ops, "append_outbox_event", reject)
    with pytest.raises(OperationsError, match="event_write_failed"):
        finish(db, result)
    monkeypatch.setattr(ops, "append_outbox_event", original)
    assert connection(db).checkpoint is None
    assert not call(db, gh.list_repositories, catalogue=POLICY)
    assert rows(
        db, "SELECT state FROM lockin.jobs WHERE id=:id", id=record.result_id
    ) == [("running",)]
    from lockin_api.identity.service import advance_auth_epoch

    with Session(db[0]) as s, s.begin():
        advance_auth_epoch(s, db[2], expected_epoch=1)
    with pytest.raises(GithubError, match="sync_invalidated"):
        finish(db, result)
    fresh = submit(db)
    assert fresh.id != record.id
    assert rows(
        db, "SELECT outcome FROM lockin.github_commands WHERE id=:id", id=record.id
    ) == [("cancelled",)]
    assert [e[0] for e in events(db)].count("github.sync.cancelled") == 1


def test_github_limits_and_denial_on_incomplete_response(db) -> None:
    setup(db)
    sync(db, repositories=(repo(),))
    before = connection(db)
    ticket = claim(db)
    incomplete = page(
        ticket,
        account=account(subject=ticket.subject, offset=2),
        repositories=(repo(private=True),),
        complete=False,
        checkpoint=None,
        next_cursor="next",
    )
    result = retrieve(ticket, Fixture((incomplete,)))
    assert not result.denied
    fail(db, result)
    assert connection(db) == before
    assert (
        call(db, gh.list_repositories, catalogue=POLICY)[0].repository.visibility
        == "public"
    )
    receipt = submit(db)
    for size in (0, 101):
        with pytest.raises(GithubError, match="page_limit"):
            claim(db, receipt, page_size=size)
    ticket = claim(db, receipt, page_size=1)
    denied = observe(ticket, offset=2, activities=(commit(author=db[2].hex),) * 2)
    assert denied.failure
    assert fail(db, denied).outcome == "failed"
    ticket = claim(db)
    oversized = tuple(
        p.model_copy(update={"account": account(subject=ticket.subject, offset=2)})
        for p in pages(ticket, (commit(author=db[2].hex),) * 1001, offset=2)
    )
    assert fail(db, retrieve(ticket, Fixture(oversized))).outcome == "failed"
    assert connection(db) == before
    assert not call(db, gh.list_contributions, catalogue=POLICY)
