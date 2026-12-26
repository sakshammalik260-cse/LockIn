"""FR-14/15, NFR-01/03/06/08: real PostgreSQL revision/history/report acceptance."""

from __future__ import annotations

import json
import platform
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from inspect import unwrap
from pathlib import Path
from threading import Barrier
from time import perf_counter
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from alembic import command as alembic_command
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from lockin_api.application.workflows import revision_engine as workflow
from lockin_api.application.workflows import student_learning as learning
from lockin_api.application.workflows.content_governance import retire_content
from lockin_api.db.provision import admin_connection, provision_database
from lockin_api.intelligence import revision_service as service
from lockin_api.intelligence import service as mastery
from lockin_api.intelligence.revision_contracts import (
    RevisionError,
    calculate_next_review,
    initialize,
    local_midnight,
)
from lockin_api.intelligence.revision_models import RevisionHistory

from .revision_fixtures import (
    accepted_distinct_skills,
    publish_fresh_quizzes,
    seed_reschedules,
    seed_schedules,
)
from .test_assessment_integration import _student
from .test_mastery_integration import _another_quiz, _attempt
from .test_mastery_integration import mastery_db as mastery_db_fixture
from .test_student_learning_integration import _capture

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def revision_world():
    Path("reports/task0056A-benchmarks.json").write_text(
        json.dumps({"environment": platform.platform(), "measurements": []}) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    fixture = unwrap(mastery_db_fixture)()
    try:
        yield next(fixture)
    finally:
        fixture.close()


@pytest.fixture
def revision_db(revision_world):
    with Session(revision_world[0]) as session, session.begin():
        student = _student(session)
    return (*revision_world[:2], student, *revision_world[3:])


@contextmanager
def _scope(db):
    with (
        Session(db[0]) as session,
        session.begin(),
        learning.synthetic_student_scope(session, db[2]) as scope,
    ):
        yield session, scope


def _call(db, function, *args, **kwargs):
    with _scope(db) as (_, scope):
        return function(scope, *args, **kwargs)


def _init(db):
    observation = _attempt(db).admission.evidence
    assert observation is not None
    result = _call(
        db,
        workflow.initialize_revision_schedule,
        observation.skill_id,
        observation.id,
        command_id=uuid4(),
    )
    return observation, result


def _due_opportunity(db, current):
    """Wait for an explicit trusted DB instant, never use sleeps for race ordering."""
    with _scope(db) as (session, scope):
        due = service.clock(session) + timedelta(seconds=1)
        changed = workflow.reschedule_revision(
            scope, db[8][1], due, expected_revision=current.revision, command_id=uuid4()
        )
    started = perf_counter()
    with Session(db[0]) as session, session.begin():
        while service.clock(session) < due:
            assert perf_counter() - started < 3
    return changed


def _as_of(db):
    with Session(db[0]) as session, session.begin():
        return service.clock(session)


def _week(db, as_of):
    with Session(db[0]) as session, session.begin():
        timezone = service.profile_timezone(session, db[2])
    from zoneinfo import ZoneInfo

    day = as_of.astimezone(ZoneInfo(timezone)).date()
    return day - timedelta(days=day.weekday())


def test_revision_initialization_exact_provenance_and_unknown(revision_db):
    db = revision_db
    with _scope(db) as (session, scope):
        diagnostics = workflow.get_revision_diagnostics(scope, db[8][1], db[9].id)
        assert (
            diagnostics.schedule is None
            and diagnostics.mastery.estimate.probability is None
        )
        assert diagnostics.retention_status.startswith("unavailable")
        before = service.list_revision_queue(
            session, db[2], as_of=service.clock(session), filter="unscheduled"
        )
        assert db[8][1] in {i.skill_id for i in before.items}
    ev = _attempt(db).admission.evidence
    with _scope(db) as (session, _):
        unscheduled = service.list_revision_queue(
            session, db[2], as_of=service.clock(session), filter="unscheduled"
        )
        assert (
            next(i for i in unscheduled.items if i.skill_id == ev.skill_id).reason
            == "eligible_evidence_schedule_not_initialized"
        )
        required = service.list_revision_queue(
            session,
            db[2],
            as_of=service.clock(session),
            filter="further_assessment_required",
        )
        assert ev.skill_id not in {i.skill_id for i in required.items}
    result = _call(
        db,
        workflow.initialize_revision_schedule,
        ev.skill_id,
        ev.id,
        command_id=uuid4(),
    )
    state = result.current
    assert (
        state.review_count
        == state.successful_reviews
        == state.unsuccessful_reviews
        == 0
    )
    assert state.last_review_at is None and state.last_event_id == ev.id
    assert state.due_at == ev.occurred_at + timedelta(days=1)
    assert result.original.evidence_event_id == ev.id
    with _scope(db) as (session, _):
        assert (
            service.reconstruct_revision(session, db[2], ev.skill_id, as_of=_as_of(db))
            == state
        )
        with pytest.raises(RevisionError, match="evidence_consumed"):
            workflow.record_review(
                _,
                ev.skill_id,
                ev.id,
                expected_revision=state.revision,
                command_id=uuid4(),
            )


def test_revision_real_review_early_reschedule_and_exact_outcome(revision_db):
    db = revision_db
    _, initial = _init(db)
    fresh = _another_quiz(db)
    early = _attempt(db, quiz=fresh, correct=False).admission.evidence
    rejected = _call(
        db,
        workflow.record_review,
        early.skill_id,
        early.id,
        expected_revision=1,
        command_id=uuid4(),
    )
    assert rejected.reason == "early_review" and rejected.original is None
    again = _call(
        db,
        workflow.record_review,
        early.skill_id,
        early.id,
        expected_revision=1,
        command_id=uuid4(),
    )
    assert again.reason == "early_review"
    changed = _due_opportunity(db, initial.current)
    assert changed.current.review_count == 0 and changed.current.interval_days == 1
    assert changed.current.last_event_id == initial.current.last_event_id
    quiz = _another_quiz(db)
    ev = _attempt(db, quiz=quiz, correct=False).admission.evidence
    reviewed = _measure(
        db,
        "review_one",
        lambda: _call(
            db,
            workflow.record_review,
            ev.skill_id,
            ev.id,
            expected_revision=2,
            command_id=uuid4(),
        ),
        bound=1,
    )
    assert (
        reviewed.current.interval_days == 1
        and reviewed.current.unsuccessful_reviews == 1
    )
    assert reviewed.current.last_review_at == ev.occurred_at
    assert reviewed.current.due_at == ev.occurred_at + timedelta(days=1)
    with pytest.raises(RevisionError, match="historical_transition"):
        _call(
            db,
            workflow.record_review,
            early.skill_id,
            early.id,
            expected_revision=3,
            command_id=uuid4(),
        )
    with _scope(db) as (s, _):
        assert (
            service.reconstruct_revision(s, db[2], ev.skill_id, as_of=ev.occurred_at)
            == reviewed.current
        )


@pytest.mark.parametrize(
    "mode,hints",
    [("independent", 1), ("practice", 0), ("diagnostic", 0), ("revision", 0)],
)
def test_revision_excluded_modes_never_initialize_or_become_mastery(
    revision_db, mode, hints
):
    db = revision_db
    ev = _attempt(db, mode=mode, hints=hints).admission.evidence
    cmd = uuid4()
    result = _call(
        db, workflow.initialize_revision_schedule, ev.skill_id, ev.id, command_id=cmd
    )
    assert (
        result.original is None
        and result.current is None
        and result.reason in {"hint_assisted", "non_independent_mode"}
    )
    with _scope(db) as (s, _):
        assert (
            s.scalar(select(RevisionHistory.id).where(RevisionHistory.user_id == db[2]))
            is None
        )
        assert not s.scalar(
            text(
                "SELECT EXISTS(SELECT 1 FROM lockin.idempotency_keys WHERE caller_id=:u AND key=:k)"
            ),
            {"u": db[2], "k": cmd.hex},
        )
        assert (
            mastery.get_skill_estimate(s, db[2], ev.skill_id, db[9].id).probability
            is None
        )


def test_revision_permanent_retry_conflict_expiry_and_current_projection(revision_db):
    db = revision_db
    ev = _attempt(db).admission.evidence
    cmd = uuid4()
    original = _call(
        db, workflow.initialize_revision_schedule, ev.skill_id, ev.id, command_id=cmd
    )
    later = _call(
        db,
        workflow.reschedule_revision,
        ev.skill_id,
        _as_of(db) + timedelta(days=3),
        expected_revision=1,
        command_id=uuid4(),
    )
    # Existing operations' privileged fixture-aging pattern, only in this owned CI
    # database. No application clock injection or revision/evidence guard bypass.
    with db[0].begin() as s:
        s.execute(
            text(
                "ALTER TABLE lockin.idempotency_keys DISABLE TRIGGER idempotency_guard"
            )
        )
        s.execute(
            text(
                "UPDATE lockin.idempotency_keys SET created_at=created_at-interval '2 days',completed_at=completed_at-interval '2 days',expires_at=expires_at-interval '2 days' WHERE caller_id=:u AND key=:k"
            ),
            {"u": db[2], "k": cmd.hex},
        )
        s.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        s.execute(
            text("ALTER TABLE lockin.idempotency_keys ENABLE TRIGGER idempotency_guard")
        )
    retry = _call(
        db, workflow.initialize_revision_schedule, ev.skill_id, ev.id, command_id=cmd
    )
    assert (
        retry.replayed
        and retry.original == original.original
        and retry.current == later.current
    )
    with pytest.raises(RevisionError, match="idempotency_conflict"):
        _call(
            db,
            workflow.reschedule_revision,
            ev.skill_id,
            _as_of(db) + timedelta(days=5),
            expected_revision=2,
            command_id=cmd,
        )
    with _scope(db) as (s, _):
        assert (
            s.scalar(
                text("SELECT count(*) FROM lockin.revision_history WHERE user_id=:u"),
                {"u": db[2]},
            )
            == 2
        )
        assert (
            s.scalar(
                text(
                    "SELECT count(*) FROM lockin.outbox WHERE user_id=:u AND event_type='revision.transition.recorded'"
                ),
                {"u": db[2]},
            )
            == 2
        )


def test_revision_deferred_commit_failure_and_multiple_transitions(revision_db):
    db = revision_db
    ev = _attempt(db).admission.evidence
    with _scope(db) as (s, scope):
        a = workflow.initialize_revision_schedule(
            scope, ev.skill_id, ev.id, command_id=uuid4()
        )
        b = workflow.reschedule_revision(
            scope,
            ev.skill_id,
            service.clock(s) + timedelta(days=2),
            expected_revision=1,
            command_id=uuid4(),
        )
        c = workflow.reschedule_revision(
            scope,
            ev.skill_id,
            service.clock(s) + timedelta(days=3),
            expected_revision=2,
            command_id=uuid4(),
        )
        assert (a.current.revision, b.current.revision, c.current.revision) == (1, 2, 3)
        s.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    # A projection-only change passes the row guard (valid CAS increment) and is
    # rejected only by the deferred projection/history check at COMMIT.
    with Session(db[0]) as s:
        s.begin()
        changed = s.execute(
            text(
                "UPDATE lockin.revision_states SET revision=revision+1,due_at=due_at+interval '1 hour' WHERE user_id=:u"
            ),
            {"u": db[2]},
        )
        assert changed.rowcount == 1
        with pytest.raises(IntegrityError, match="projection/history inconsistent"):
            s.commit()
    # Repairing by appending a history row that does not follow the immutable
    # predecessor chain is refused immediately; history cannot be rewritten.
    with Session(db[0]) as s, s.begin():
        latest = s.execute(
            text(
                "SELECT revision,resulting_state FROM lockin.revision_history WHERE user_id=:u ORDER BY revision DESC LIMIT 1"
            ),
            {"u": db[2]},
        ).one()
        with (
            pytest.raises(IntegrityError, match="predecessor invalid"),
            s.begin_nested(),
        ):
            s.execute(
                text(
                    "INSERT INTO lockin.revision_history(user_id,skill_id,revision,command_id,command_fingerprint,kind,effective_at,algorithm_version,configuration_schema_version,configuration,configuration_fingerprint,previous_state,resulting_state) SELECT user_id,skill_id,:r,gen_random_uuid(),repeat('0',64),'reschedule',clock_timestamp(),algorithm_version,configuration_schema_version,configuration,configuration_fingerprint,'{}'::jsonb,resulting_state FROM lockin.revision_history WHERE user_id=:u AND revision=:r-1"
                ),
                {"u": db[2], "r": latest.revision + 1},
            )
    with _scope(db) as (s, _):
        assert service.get_revision_schedule(s, db[2], ev.skill_id).revision == 3
        for sql in (
            "UPDATE lockin.revision_history SET correct=false",
            "DELETE FROM lockin.revision_history",
            "TRUNCATE lockin.revision_history CASCADE",
            "DELETE FROM lockin.revision_states",
        ):
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(text(sql))


def test_revision_atomic_rollback_and_validation_identity_not_reserved(revision_db):
    db = revision_db
    ev = _attempt(db).admission.evidence
    cmd = uuid4()
    with pytest.raises(RuntimeError, match="caller rollback"), _scope(db) as (_, scope):
        workflow.initialize_revision_schedule(scope, ev.skill_id, ev.id, command_id=cmd)
        raise RuntimeError("caller rollback")
    with _scope(db) as (s, _):
        assert service.get_revision_schedule(s, db[2], ev.skill_id) is None
    successful = _call(
        db, workflow.initialize_revision_schedule, ev.skill_id, ev.id, command_id=cmd
    )
    failed_cmd = uuid4()
    with pytest.raises(RevisionError, match="due_not_future"):
        _call(
            db,
            workflow.reschedule_revision,
            ev.skill_id,
            ev.occurred_at,
            expected_revision=1,
            command_id=failed_cmd,
        )
    changed = _call(
        db,
        workflow.reschedule_revision,
        ev.skill_id,
        _as_of(db) + timedelta(days=2),
        expected_revision=1,
        command_id=failed_cmd,
    )
    assert changed.current.revision == successful.current.revision + 1


def test_revision_source_ownership_and_student_isolation(revision_db, revision_world):
    db = revision_db
    ev, _ = _init(db)
    other = (*db[:2], revision_world[2], *db[3:])
    result = _call(
        other,
        workflow.initialize_revision_schedule,
        ev.skill_id,
        ev.id,
        command_id=uuid4(),
    )
    assert result.reason == "evidence_unavailable"
    with _scope(other) as (s, _):
        assert service.get_revision_schedule(s, other[2], ev.skill_id) is None
        assert not service.list_review_history(s, other[2], ev.skill_id).items
    with pytest.raises(RevisionError, match="source_skill_mismatch"):
        _call(
            db,
            workflow.initialize_revision_schedule,
            db[8][2],
            ev.id,
            command_id=uuid4(),
        )


def test_revision_queue_filters_cursors_mastery_and_fresh_resources(revision_db):
    db = revision_db
    _ev, initial = _init(db)
    now = _as_of(db)
    with _scope(db) as (s, scope):
        upcoming = workflow.list_revision_queue(
            scope, as_of=now, filter="upcoming", model_id=db[9].id, limit=1
        )
        assert upcoming.items[0].schedule == initial.current
        assert (
            upcoming.items[0].retention_probability is None
            and upcoming.items[0].mastery.estimate.probability is not None
        )
        assert db[4].id not in upcoming.items[0].resource_version_ids
        for filter in ("due_now", "due_today", "overdue"):
            page = service.list_revision_queue(
                s, db[2], as_of=initial.current.due_at, filter=filter
            )
            assert bool(page.items) == (filter != "overdue")
        first = service.list_revision_queue(
            s, db[2], as_of=now, filter="unscheduled", limit=1
        )
        assert first.next_cursor and not first.complete
        second = service.list_revision_queue(
            s, db[2], as_of=now, filter="unscheduled", limit=1, cursor=first.next_cursor
        )
        assert first.items[0].skill_id != second.items[0].skill_id
        with pytest.raises(RevisionError, match="cursor_invalid"):
            service.list_revision_queue(
                s,
                db[2],
                as_of=now + timedelta(seconds=1),
                filter="unscheduled",
                cursor=first.next_cursor,
            )
        for limit in (0, 101, True):
            with pytest.raises(RevisionError):
                service.list_revision_queue(s, db[2], as_of=now, limit=limit)


def test_revision_historical_reporting_reproducibility_and_idempotency(revision_db):
    db = revision_db
    ev, initial = _init(db)
    before = _as_of(db)
    _call(
        db,
        workflow.reschedule_revision,
        ev.skill_id,
        before + timedelta(days=5),
        expected_revision=1,
        command_id=uuid4(),
    )
    week = _week(db, before)
    cmd = uuid4()
    report = _measure(
        db,
        "report_one_transition",
        lambda: _call(
            db, workflow.generate_weekly_report, week, before, command_id=cmd
        ),
        bound=1,
    )
    raw = json.loads(report.breakdown_json)
    assert raw["inputs"]["schedules"][0]["state"] == initial.current.encode()
    assert (
        raw["counts"]["completed_reviews"] == 0
        and raw["counts"]["initializations"] == 1
    )
    assert raw["counts"]["manual_reschedules"] == 0
    assert raw["counts"] == service.report_counts(raw["inputs"])
    assert report.score is None and report.model_id is None
    assert (
        _call(db, workflow.generate_weekly_report, week, before, command_id=cmd)
        == report
    )
    with pytest.raises(RevisionError, match="unchanged_report"):
        _call(db, workflow.generate_weekly_report, week, before, command_id=uuid4())
    # The same instant in another UTC offset is a serialization difference only:
    # compatible retry for the original command, unchanged_report for a new one.
    shifted = before.astimezone(ZoneInfo("Asia/Kolkata"))
    assert shifted == before and shifted.utcoffset() != before.utcoffset()
    assert (
        _call(db, workflow.generate_weekly_report, week, shifted, command_id=cmd)
        == report
    )
    with pytest.raises(RevisionError, match="unchanged_report"):
        _call(db, workflow.generate_weekly_report, week, shifted, command_id=uuid4())
    later = _call(
        db, workflow.generate_weekly_report, week, _as_of(db), command_id=uuid4()
    )
    assert (
        later.revision == 2
        and json.loads(later.breakdown_json)["counts"]["manual_reschedules"] == 1
    )
    # A changed as_of alone is a semantic input (due/overdue are as_of relative):
    # identical transitions and schedules, distinct labelled report revision.
    alone = _call(
        db,
        workflow.generate_weekly_report,
        week,
        before - timedelta(microseconds=1),
        command_id=uuid4(),
    )
    first_inputs = json.loads(report.breakdown_json)["inputs"]
    alone_inputs = json.loads(alone.breakdown_json)["inputs"]
    assert alone.revision == 3 and alone_inputs["as_of"] != first_inputs["as_of"]
    assert {k: v for k, v in alone_inputs.items() if k != "as_of"} == {
        k: v for k, v in first_inputs.items() if k != "as_of"
    }
    with _scope(db) as (s, _):
        assert service.get_weekly_report(s, db[2], report.id) == report
        for sql in (
            "UPDATE lockin.weekly_reports SET revision=revision+1",
            "DELETE FROM lockin.weekly_reports",
            "TRUNCATE lockin.weekly_reports",
        ):
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(text(sql))


def test_revision_report_timezone_change_future_cutoff_and_namespaces(revision_db):
    db = revision_db
    ev = _attempt(db).admission.evidence
    shared_cmd = uuid4()
    _call(
        db,
        workflow.initialize_revision_schedule,
        ev.skill_id,
        ev.id,
        command_id=shared_cmd,
    )
    now = _as_of(db)
    report = _call(
        db, workflow.generate_weekly_report, _week(db, now), now, command_id=shared_cmd
    )
    with Session(db[0]) as s, s.begin():
        s.execute(
            text(
                "UPDATE lockin.profiles SET timezone='America/New_York' WHERE user_id=:u"
            ),
            {"u": db[2]},
        )
    assert (
        _call(
            db,
            workflow.generate_weekly_report,
            report.week_start,
            now,
            command_id=shared_cmd,
        )
        == report
    )
    new = _call(
        db, workflow.generate_weekly_report, report.week_start, now, command_id=uuid4()
    )
    assert new.timezone == "America/New_York" and new.revision == 2
    with pytest.raises(RevisionError, match="future_as_of"):
        _call(
            db,
            workflow.generate_weekly_report,
            report.week_start,
            now + timedelta(days=30),
            command_id=uuid4(),
        )


@pytest.mark.parametrize("action", ["initialize", "reschedule", "review", "report"])
def test_revision_synchronized_concurrent_commands(revision_db, action):
    db = revision_db
    ev = _attempt(db).admission.evidence
    initial = (
        _call(
            db,
            workflow.initialize_revision_schedule,
            ev.skill_id,
            ev.id,
            command_id=uuid4(),
        )
        if action != "initialize"
        else None
    )
    other_event = None
    if action == "review":
        _due_opportunity(db, initial.current)
        other_event = _attempt(db, quiz=_another_quiz(db)).admission.evidence
    cmd = uuid4()
    now = _as_of(db)
    barrier = Barrier(2)

    def worker():
        barrier.wait(timeout=5)
        if action == "initialize":
            return _call(
                db,
                workflow.initialize_revision_schedule,
                ev.skill_id,
                ev.id,
                command_id=cmd,
            ).original.id
        if action == "reschedule":
            return _call(
                db,
                workflow.reschedule_revision,
                ev.skill_id,
                now + timedelta(days=3),
                expected_revision=1,
                command_id=cmd,
            ).original.id
        if action == "review":
            return _call(
                db,
                workflow.record_review,
                ev.skill_id,
                other_event.id,
                expected_revision=2,
                command_id=cmd,
            ).original.id
        return _call(
            db, workflow.generate_weekly_report, _week(db, now), now, command_id=cmd
        ).id

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: worker(), range(2)))
    assert results[0] == results[1]


def test_revision_concurrent_distinct_commands_enforce_cas(revision_db):
    db = revision_db
    ev, _ = _init(db)
    now = _as_of(db)
    barrier = Barrier(2)

    def worker(i):
        barrier.wait(timeout=5)
        try:
            _call(
                db,
                workflow.reschedule_revision,
                ev.skill_id,
                now + timedelta(days=i + 2),
                expected_revision=1,
                command_id=uuid4(),
            )
            return "succeeded"
        except RevisionError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(worker, range(2))) == ["stale_revision", "succeeded"]


def test_revision_read_only_roadmap_and_retired_content(revision_db):
    db = revision_db
    ev, _ = _init(db)
    fresh = _another_quiz(db)
    captured = _capture(db[0], db[3].id)
    with (
        Session(db[0]) as s,
        s.begin(),
        learning.synthetic_student_scope(s, db[2], capture=captured) as scope,
    ):
        enrollment = learning.enroll_student(scope, key="revision-roadmap")
    with _scope(db) as (_, scope):
        page = workflow.get_roadmap_revision_projection(scope, enrollment.id, db[9].id)
        assert (
            page.role_version_id == db[3].id and page.graph_version_id == db[3].graph_id
        )
        assert any(
            i.schedule is not None and i.skill_id == ev.skill_id for i in page.items
        )
        before = page.input_fingerprint
    with Session(db[0]) as s, s.begin():
        retire_content(s, fresh.id, expected_revision=fresh.revision)
    with _scope(db) as (_, scope):
        after = workflow.get_roadmap_revision_projection(scope, enrollment.id, db[9].id)
        assert before == after.input_fingerprint
        assert all(fresh.id not in i.resource_version_ids for i in after.items)


def test_revision_runtime_fence_and_reprovision(revision_db):
    db = revision_db
    infra = db[1]
    runtime = create_engine(
        infra.settings.application_database_url.get_secret_value(), hide_parameters=True
    )
    try:
        with runtime.connect() as c:
            for table in ("revision_states", "revision_history", "weekly_reports"):
                with pytest.raises(DBAPIError), c.begin_nested():
                    c.execute(text("SELECT * FROM lockin." + table))
        with Session(db[0]) as s, s.begin():
            assert s.scalar(
                text(
                    "SELECT bool_and(relrowsecurity AND NOT relforcerowsecurity) FROM pg_class WHERE oid IN ('lockin.revision_states'::regclass,'lockin.revision_history'::regclass,'lockin.weekly_reports'::regclass)"
                )
            )
            assert (
                s.scalar(
                    text(
                        "SELECT count(*) FROM pg_policies WHERE schemaname='lockin' AND tablename IN ('revision_states','revision_history','weekly_reports')"
                    )
                )
                == 0
            )
            s.execute(
                text("GRANT SELECT (due_at) ON lockin.revision_states TO lockin_app")
            )
        migrator = make_url(infra.migration.migration_database_url.get_secret_value())
        app = make_url(infra.settings.application_database_url.get_secret_value())
        with admin_connection(infra.admin_values, migrator.database) as c:
            provision_database(c, migrator.password, app.password)
        with Session(db[0]) as s, s.begin():
            assert not s.scalar(
                text(
                    "SELECT has_column_privilege('lockin_app','lockin.revision_states','due_at','SELECT')"
                )
            )
            assert not s.scalar(
                text(
                    "SELECT has_function_privilege('lockin_app','lockin.guard_revision_history()','EXECUTE')"
                )
            )
    finally:
        runtime.dispose()


def test_revision_migration_cycle_preserves_mastery(revision_db):
    # Disposable owned DB only; later tests use fresh students and source identities.
    db = revision_db
    ev = _attempt(db).admission.evidence
    cfg = db[1].alembic()
    alembic_command.downgrade(cfg, "0013")
    alembic_command.upgrade(cfg, "head")
    with Session(db[0]) as s, s.begin():
        assert (
            s.scalar(text("SELECT version_num FROM lockin.alembic_version")) == "0017"
        )
        assert (
            s.scalar(
                text("SELECT id FROM lockin.evidence_events WHERE id=:e"), {"e": ev.id}
            )
            == ev.id
        )


@pytest.mark.parametrize(
    "subject",
    [
        "Python programming",
        "Data structures and algorithms",
        "Java programming",
        "Full-stack web development",
        "Mathematics and machine learning",
    ],
)
def test_revision_five_persisted_subject_journeys(revision_db, subject):
    db = revision_db
    ev, first = _init(db)
    opportunity = _due_opportunity(db, first.current)
    quiz = _another_quiz(db)
    observed = _attempt(db, quiz=quiz).admission.evidence
    result = _call(
        db,
        workflow.record_review,
        observed.skill_id,
        observed.id,
        expected_revision=opportunity.current.revision,
        command_id=uuid4(),
    )
    assert result.current.interval_days == 2 and result.current.review_count == 1, (
        subject
    )
    with _scope(db) as (s, _):
        history = service.list_review_history(s, db[2], ev.skill_id, limit=100)
        assert [h.kind for h in history.items] == ["initialize", "reschedule", "review"]
        assert (
            service.reconstruct_revision(s, db[2], ev.skill_id, as_of=service.clock(s))
            == result.current
        )


def test_revision_database_midnight_dst_leap_and_invalid_zone(revision_db):
    db = revision_db
    from datetime import date

    with _scope(db) as (s, _):
        for day, tz in [
            (date(2020, 11, 1), "America/Havana"),
            (date(2024, 2, 29), "Asia/Kolkata"),
            (date(2024, 3, 10), "America/New_York"),
        ]:
            assert s.scalar(
                text("SELECT lockin.revision_midnight(:d,:z)"), {"d": day, "z": tz}
            ) == local_midnight(day, tz)
        assert (
            s.scalar(
                text(
                    "SELECT lockin.revision_midnight(DATE '2011-12-30','Pacific/Apia')"
                )
            )
            is None
        )
        s.execute(
            text("UPDATE lockin.profiles SET timezone='Invalid/Zone' WHERE user_id=:u"),
            {"u": db[2]},
        )
        with pytest.raises(RevisionError, match="timezone_invalid"):
            service.list_revision_queue(s, db[2], as_of=service.clock(s))


def test_revision_late_initialization_creates_factual_report_revision(revision_db):
    db = revision_db
    ev = _attempt(db).admission.evidence
    before = _as_of(db)
    week = _week(db, before)
    original = _call(
        db, workflow.generate_weekly_report, week, before, command_id=uuid4()
    )
    assert json.loads(original.breakdown_json)["counts"]["scheduled"] == 0
    _call(
        db,
        workflow.initialize_revision_schedule,
        ev.skill_id,
        ev.id,
        command_id=uuid4(),
    )
    later = _call(db, workflow.generate_weekly_report, week, before, command_id=uuid4())
    assert (
        later.revision == 2
        and json.loads(later.breakdown_json)["counts"]["initializations"] == 1
    )
    assert json.loads(original.breakdown_json)["counts"]["scheduled"] == 0


def _statement_kind(sql: str) -> str:
    """Coarse, deterministic statement class; no parameters or values retained."""
    words = sql.split()
    head = words[0].upper() if words else ""
    if head in {"SAVEPOINT", "RELEASE", "ROLLBACK", "SHOW", "BEGIN", "COMMIT"}:
        return head.lower()
    lowered = " ".join(words).lower()
    if "set_config(" in lowered or "current_setting(" in lowered:
        return "session_setting"
    if "for no key update" in lowered or "for update" in lowered:
        return "row_lock"
    return head.lower() or "empty"


def _measure(db, name, operation, *, bound):
    """Client statement count and wall time, with a statement-class breakdown.

    Counts every statement the engine sends (fixture scope setup, savepoints, session
    settings, locks and the operation itself). Baselines measured with the same
    helper (``scope_baseline``, ``command_baseline``) let the report separate fixed
    scope/transaction overhead from operation statements; nothing is subtracted here.
    """
    count = 0
    kinds = {}

    def statement(_conn, _cursor, sql, *_args):
        nonlocal count
        count += 1
        kind = _statement_kind(sql)
        kinds[kind] = kinds.get(kind, 0) + 1

    event.listen(db[0], "before_cursor_execute", statement)
    started = perf_counter()
    try:
        result = operation()
    finally:
        elapsed = (perf_counter() - started) * 1000
        event.remove(db[0], "before_cursor_execute", statement)
    measurement = {
        "name": name,
        "wall_ms": round(elapsed, 4),
        "client_statements": count,
        "statement_kinds": dict(sorted(kinds.items())),
        "bound": bound,
    }
    _record(measurement)
    return result


def _stored_bytes(db, report):
    with Session(db[0]) as s, s.begin():
        return s.scalar(
            text(
                "SELECT octet_length(breakdown::text) FROM lockin.weekly_reports WHERE id=:i"
            ),
            {"i": report.id},
        )


def _record(measurement):
    name = measurement["name"]
    print("revision measured:", json.dumps(measurement, sort_keys=True))
    path = Path("reports/task0056A-benchmarks.json")
    data = (
        json.loads(path.read_text(encoding="utf-8"))
        if path.exists()
        else {"environment": platform.platform(), "measurements": []}
    )
    data["measurements"] = [m for m in data["measurements"] if m["name"] != name] + [
        measurement
    ]
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


def test_revision_exact_history_bound_and_measured_replay(revision_db):
    db = revision_db
    ev = _attempt(db).admission.evidence
    # Fixed-overhead baselines: an empty synthetic student scope, and one owner-port
    # primary-key read (scope + command savepoint/settings/student lock + 1 read).
    _measure(db, "scope_baseline", lambda: _call(db, lambda _scope: None), bound=0)
    _measure(
        db,
        "command_baseline",
        lambda: _call(
            db,
            lambda scope: service.get_revision_schedule(
                learning._require(scope), db[2], ev.skill_id
            ),
        ),
        bound=1,
    )
    result = _measure(
        db,
        "initialize_one",
        lambda: _call(
            db,
            workflow.initialize_revision_schedule,
            ev.skill_id,
            ev.id,
            command_id=uuid4(),
        ),
        bound=1,
    )
    with Session(db[0]) as s, s.begin():
        seed_reschedules(s, db[2], ev.skill_id, until=998)
    with _scope(db) as (s, _):
        prior = service.get_revision_schedule(s, db[2], ev.skill_id)
    _due_opportunity(db, prior)
    fresh = _attempt(db, quiz=_another_quiz(db)).admission.evidence
    final = _measure(
        db,
        "review_at_history_limit",
        lambda: _call(
            db,
            workflow.record_review,
            ev.skill_id,
            fresh.id,
            expected_revision=999,
            command_id=uuid4(),
        ),
        bound=1000,
    )
    assert final.current.revision == 1000 and final.current.review_count == 1
    with pytest.raises(RevisionError, match="history_limit"):
        _call(
            db,
            workflow.reschedule_revision,
            ev.skill_id,
            final.current.due_at + timedelta(days=1),
            expected_revision=1000,
            command_id=uuid4(),
        )

    def reconstruction():
        with _scope(db) as (s, _):
            return service.reconstruct_revision(
                s, db[2], ev.skill_id, as_of=service.clock(s)
            )

    def first_reconstruction():
        with _scope(db) as (s, _):
            return service.reconstruct_revision(
                s, db[2], ev.skill_id, as_of=ev.occurred_at
            )

    assert (
        _measure(db, "reconstruct_one", first_reconstruction, bound=1) == result.current
    )

    assert _measure(db, "reconstruct_1000", reconstruction, bound=1000) == final.current

    def page():
        with _scope(db) as (s, _):
            return service.list_review_history(s, db[2], ev.skill_id, limit=100)

    assert len(_measure(db, "history_page_100", page, bound=100).items) == 100
    now = _as_of(db)
    report = _measure(
        db,
        "report_1000_transitions",
        lambda: _call(
            db, workflow.generate_weekly_report, _week(db, now), now, command_id=uuid4()
        ),
        bound=1000,
    )
    assert len(json.loads(report.breakdown_json)["inputs"]["history"]) == 1000
    _record(
        {"name": "report_1000_transitions_bytes", "bytes": _stored_bytes(db, report)}
    )
    # Limit plus one from transition inputs alone: one more real initialization on
    # a second skill gives 1,001 in-window transitions over only two schedules.
    with Session(db[0]) as s, s.begin():
        extra = accepted_distinct_skills(s, db, 1)[0]
    _call(
        db,
        workflow.initialize_revision_schedule,
        extra[1],
        extra[0],
        command_id=uuid4(),
    )
    with pytest.raises(RevisionError, match="report_limit"):
        _call(
            db,
            workflow.generate_weekly_report,
            _week(db, now),
            _as_of(db),
            command_id=uuid4(),
        )
    with _scope(db) as (s, _):
        sources = s.scalar(
            text("SELECT lockin.revision_report_sources(:u,:a,:s,:e)"),
            {
                "u": db[2],
                "a": service.clock(s),
                "s": now - timedelta(days=1),
                "e": now + timedelta(days=1),
            },
        )
        assert len(sources["history"]) == 1001 and len(sources["schedules"]) == 2
    state = initialize(uuid4(), now)

    def pure():
        latest = now
        value = state
        for _ in range(10000):
            observed = value.due_at
            value = calculate_next_review(
                value, True, observed, ev.id, latest_effective_at=latest
            )
            latest = observed
        return value

    assert _measure(db, "pure_10000_reviews", pure, bound=10000).review_count == 10000


def test_revision_schedule_report_bounds_and_batched_measurements(revision_db):
    db = revision_db
    with Session(db[0]) as s, s.begin():
        observations = accepted_distinct_skills(s, db, 1001)

    def seed():
        with Session(db[0]) as s, s.begin():
            seed_schedules(s, db[2], observations[:1000])

    # 1,000 initializations through every projection/history guard, against
    # committed sources, with the deferred consistency checks at COMMIT.
    _measure(db, "seed_1000_guarded_initializations", seed, bound=1000)
    with Session(db[0]) as s, s.begin():
        # 600 fresh unused resources across scheduled skills: more than one 512-row
        # catalog availability call admits, so batching (not truncation) is exercised.
        fresh = publish_fresh_quizzes(s, db, [r[1] for r in observations[:600]])
        assert len(fresh) == 600
    now = _as_of(db)
    # Older activity window and explicit current state cutoff: 0 transition inputs,
    # exactly 1000 independent historical schedule snapshots, without truncation.
    week = _week(db, now) - timedelta(days=14)
    report = _measure(
        db,
        "report_1000_schedules",
        lambda: _call(
            db, workflow.generate_weekly_report, week, now, command_id=uuid4()
        ),
        bound=1000,
    )
    raw = json.loads(report.breakdown_json)
    assert len(raw["inputs"]["schedules"]) == 1000 and raw["inputs"]["history"] == []
    assert raw["counts"]["scheduled"] == 1000
    missing = set(raw["inputs"]["missing_resource_skills"])
    assert raw["counts"]["missing_resources"] == len(missing) == 400
    assert missing == {str(r[1]) for r in observations[600:1000]}
    stored = _stored_bytes(db, report)
    assert stored == service.breakdown_bytes(raw) <= service.REPORT_BREAKDOWN_LIMIT
    _record({"name": "report_1000_schedules_bytes", "bytes": stored})
    # Full typed keyset walk: due_at then skill UUID, no gaps or duplicates.
    with _scope(db) as (s, _):
        seen, cursor, pages = [], None, 0
        while True:
            page = service.list_revision_queue(
                s, db[2], as_of=now, filter="scheduled", limit=100, cursor=cursor
            )
            pages += 1
            seen.extend((i.schedule.due_at, i.skill_id) for i in page.items)
            if page.complete:
                assert page.next_cursor is None
                break
            cursor = page.next_cursor
        assert pages == 10 and len(seen) == len(set(seen)) == 1000
        assert seen == sorted(seen)
    # Maximum combined input: the current week holds all 1,000 initialization
    # transitions and 1,000 schedule snapshots together, at both ceilings.
    combined = _measure(
        db,
        "report_1000_transitions_1000_schedules",
        lambda: _call(
            db, workflow.generate_weekly_report, _week(db, now), now, command_id=uuid4()
        ),
        bound=1000,
    )
    combined_raw = json.loads(combined.breakdown_json)
    assert (
        len(combined_raw["inputs"]["history"])
        == len(combined_raw["inputs"]["schedules"])
        == combined_raw["counts"]["initializations"]
        == 1000
    )
    assert combined_raw["counts"]["completed_reviews"] == 0
    combined_bytes = _stored_bytes(db, combined)
    assert (
        combined_bytes
        == service.breakdown_bytes(combined_raw)
        <= service.REPORT_BREAKDOWN_LIMIT
    )
    _record(
        {
            "name": "report_1000_transitions_1000_schedules_bytes",
            "bytes": combined_bytes,
        }
    )

    def queue(limit):
        return _call(
            db, workflow.list_revision_queue, as_of=now, limit=limit, model_id=db[9].id
        )

    one = _measure(db, "queue_mastery_one", lambda: queue(1), bound=1)
    hundred = _measure(db, "queue_mastery_100", lambda: queue(100), bound=100)
    assert len(one.items) == 1 and len(hundred.items) == 100 and not hundred.complete

    def mastery_batch():
        with _scope(db) as (s, _):
            return mastery.get_student_skill_summaries(
                s, db[2], tuple(r[1] for r in observations[:100]), db[9].id
            )

    assert len(_measure(db, "mastery_batch_100", mastery_batch, bound=100)) == 100
    with Session(db[0]) as s, s.begin():
        seed_schedules(s, db[2], observations[1000:])
    with pytest.raises(RevisionError, match="report_limit"):
        _call(db, workflow.generate_weekly_report, week, _as_of(db), command_id=uuid4())
    # Both independent bounds are checked: current-week activity also exceeds 1000.
    with _scope(db) as (s, _):
        sources = s.scalar(
            text("SELECT lockin.revision_report_sources(:u,:a,:s,:e)"),
            {
                "u": db[2],
                "a": service.clock(s),
                "s": now - timedelta(days=1),
                "e": now + timedelta(days=1),
            },
        )
        assert len(sources["history"]) == len(sources["schedules"]) == 1001
        with pytest.raises(RevisionError):
            service.list_review_history(s, db[2], observations[0][1], limit=101)


def test_revision_concurrent_distinct_initialize_and_report(revision_db):
    """Distinct commands race under the student lock: exactly one effect each."""
    db = revision_db
    ev = _attempt(db).admission.evidence
    barrier = Barrier(2)

    def outcome(operation):
        barrier.wait(timeout=5)
        try:
            operation()
            return "succeeded"
        except RevisionError as exc:
            return exc.code

    def initialize_once(_):
        return outcome(
            lambda: _call(
                db,
                workflow.initialize_revision_schedule,
                ev.skill_id,
                ev.id,
                command_id=uuid4(),
            )
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(initialize_once, range(2))) == [
            "stale_revision",
            "succeeded",
        ]
    now = _as_of(db)
    week = _week(db, now)
    barrier.reset()

    def report_once(_):
        return outcome(
            lambda: _call(
                db, workflow.generate_weekly_report, week, now, command_id=uuid4()
            )
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(report_once, range(2))) == [
            "succeeded",
            "unchanged_report",
        ]
    with Session(db[0]) as s, s.begin():
        counts = s.execute(
            text(
                "SELECT (SELECT count(*) FROM lockin.revision_history WHERE user_id=:u),"
                "(SELECT count(*) FROM lockin.weekly_reports WHERE user_id=:u),"
                "(SELECT count(*) FROM lockin.outbox WHERE user_id=:u AND event_type LIKE 'revision.%')"
            ),
            {"u": db[2]},
        ).one()
    assert tuple(counts) == (1, 1, 2)


def test_revision_storage_ceilings_exact_and_plus_one(revision_db):
    """Database CHECK ceilings at exactly the limit and one byte over.

    Guards would reject these synthetic shapes first, so the CHECKs are isolated by
    disabling user triggers inside one owned, always rolled-back transaction (the
    existing fixture-isolation pattern). Guard behaviour is covered elsewhere.
    """
    db = revision_db
    ev = _attempt(db).admission.evidence
    pad = "jsonb_build_object('pad',repeat('x',:n))"
    state_n = 8192 - len('{"pad": ""}')
    report_n = 1048576 - len('{"pad": ""}')
    with db[0].connect() as c:
        tx = c.begin()
        try:
            for table in ("revision_states", "revision_history", "weekly_reports"):
                c.execute(text(f"ALTER TABLE lockin.{table} DISABLE TRIGGER USER"))
            assert (
                c.scalar(text(f"SELECT octet_length(({pad})::text)"), {"n": state_n})
                == 8192
            )
            exact_report = {"pad": "x" * report_n}
            assert (
                c.scalar(text(f"SELECT octet_length(({pad})::text)"), {"n": report_n})
                == service.breakdown_bytes(exact_report)
                == 1048576
            )
            c.execute(
                text(
                    "INSERT INTO lockin.revision_states(user_id,skill_id,due_at,interval_days,last_event_id,algorithm_version,configuration_schema_version,configuration,configuration_fingerprint,revision,initialized_at,review_count,successful_reviews,unsuccessful_reviews) "
                    f"VALUES(:u,:s,now()+interval '1 day',1,:e,'revision-doubling-v1',1,{pad},repeat('a',64),1,now(),0,0,0)"
                ),
                {"u": db[2], "s": ev.skill_id, "e": ev.id, "n": state_n},
            )
            with (
                pytest.raises(IntegrityError, match="config_bounded"),
                c.begin_nested(),
            ):
                c.execute(
                    text(
                        f"UPDATE lockin.revision_states SET configuration={pad} WHERE user_id=:u"
                    ),
                    {"u": db[2], "n": state_n + 1},
                )
            history = (
                "INSERT INTO lockin.revision_history(user_id,skill_id,revision,command_id,command_fingerprint,kind,effective_at,algorithm_version,configuration_schema_version,configuration,configuration_fingerprint,previous_state,resulting_state) "
                "SELECT user_id,skill_id,:r,gen_random_uuid(),repeat('b',64),'reschedule',now(),algorithm_version,1,'{}'::jsonb,repeat('a',64),"
                "jsonb_build_object('pad',repeat('x',:p)),jsonb_build_object('pad',repeat('x',:q)) FROM lockin.revision_states WHERE user_id=:u"
            )
            c.execute(text(history), {"u": db[2], "r": 1, "p": state_n, "q": state_n})
            for revision, previous, result in (
                (2, state_n + 1, 1),
                (3, 1, state_n + 1),
            ):
                with (
                    pytest.raises(IntegrityError, match="snapshots_bounded"),
                    c.begin_nested(),
                ):
                    c.execute(
                        text(history),
                        {"u": db[2], "r": revision, "p": previous, "q": result},
                    )
            report = (
                "INSERT INTO lockin.weekly_reports(user_id,week_start,revision,breakdown,timezone,window_start,window_end,as_of,report_algorithm_version,configuration,configuration_fingerprint,command_id,command_fingerprint) "
                f"VALUES(:u,DATE '2024-01-01',:r,{pad},'UTC',TIMESTAMPTZ '2024-01-01 00:00Z',TIMESTAMPTZ '2024-01-08 00:00Z',now()-interval '1 hour','revision-weekly-facts-v1',CAST(:cfg AS jsonb),repeat('c',64),gen_random_uuid(),repeat('d',64))"
            )
            c.execute(text(report), {"u": db[2], "r": 1, "n": report_n, "cfg": "{}"})
            with (
                pytest.raises(IntegrityError, match="breakdown_bounded"),
                c.begin_nested(),
            ):
                c.execute(
                    text(report), {"u": db[2], "r": 2, "n": report_n + 1, "cfg": "{}"}
                )
            oversized = json.dumps({"pad": "x" * (state_n + 1)})
            with (
                pytest.raises(IntegrityError, match="config_bounded"),
                c.begin_nested(),
            ):
                c.execute(text(report), {"u": db[2], "r": 2, "n": 1, "cfg": oversized})
        finally:
            tx.rollback()
    with Session(db[0]) as s, s.begin():
        assert (
            s.scalar(
                text("SELECT count(*) FROM lockin.revision_states WHERE user_id=:u"),
                {"u": db[2]},
            )
            == 0
        )
        assert s.scalar(
            text(
                "SELECT bool_and(tgenabled='O') FROM pg_trigger WHERE NOT tgisinternal AND tgrelid IN ('lockin.revision_states'::regclass,'lockin.revision_history'::regclass,'lockin.weekly_reports'::regclass)"
            )
        )


_GUARD_STATE = """
INSERT INTO lockin.revision_states(user_id,skill_id,due_at,interval_days,last_event_id,algorithm_version,configuration_schema_version,configuration,configuration_fingerprint,revision,initialized_at,last_review_at,review_count,successful_reviews,unsuccessful_reviews)
SELECT CAST(:u AS uuid),CAST(:skill AS uuid),occurred_at+interval '24 hours',1,id,'revision-doubling-v1',1,lockin.revision_configuration(),
 encode(sha256(convert_to(lockin.mastery_canonical(lockin.revision_configuration()),'UTF8')),'hex'),1,occurred_at,NULL,0,0,0
FROM lockin.evidence_events WHERE id=:state_event
"""
_GUARD_HISTORY = """
INSERT INTO lockin.revision_history(user_id,skill_id,revision,command_id,command_fingerprint,kind,evidence_event_id,correct,effective_at,algorithm_version,configuration_schema_version,configuration,configuration_fingerprint,previous_state,resulting_state)
SELECT s.user_id,s.skill_id,1,:cmd,
 encode(sha256(convert_to(lockin.mastery_canonical(jsonb_build_object('namespace','revision.schedule.v1','user_id',s.user_id::text,'skill_id',s.skill_id::text,'command_id',CAST(:cmd AS text),
 'action','initialize','expected_revision',0,'evidence_id',CAST(:history_event AS text),'new_due_at',NULL,'configuration_fingerprint',s.configuration_fingerprint)),'UTF8')),'hex'),
 'initialize',:history_event,NULL,s.initialized_at+CAST(:shift AS interval),s.algorithm_version,s.configuration_schema_version,s.configuration,s.configuration_fingerprint,NULL,lockin.revision_snapshot(s)
FROM lockin.revision_states s WHERE s.user_id=:u AND s.skill_id=:skill
"""


def test_revision_database_guard_rejects_ineligible_sources(
    revision_db, revision_world
):
    """The database guard alone (no application checks) enforces exact eligibility."""
    db = revision_db
    valid = _attempt(db).admission.evidence
    assisted = _attempt(db, quiz=_another_quiz(db), hints=1).admission.evidence
    practice = _attempt(db, quiz=_another_quiz(db), mode="practice").admission.evidence
    other = (*db[:2], revision_world[2], *db[3:])
    foreign = _attempt(other).admission.evidence
    assert len({valid.skill_id, assisted.skill_id, practice.skill_id}) == 1
    assert not assisted.independent and not practice.independent
    with Session(db[0]) as s, s.begin():
        # The projection guard refuses a non-independent or foreign evidence pointer.
        for bad in (assisted, practice, foreign):
            with (
                pytest.raises(IntegrityError, match="revision source invalid"),
                s.begin_nested(),
            ):
                s.execute(
                    text(_GUARD_STATE),
                    {"state_event": bad.id, "u": db[2], "skill": valid.skill_id},
                )
        cases = [
            (assisted.id, "0 seconds"),
            (practice.id, "0 seconds"),
            (foreign.id, "0 seconds"),
            (valid.id, "1 microsecond"),
        ]
        for history_event, shift in cases:
            with (
                pytest.raises(IntegrityError, match="revision evidence ineligible"),
                s.begin_nested(),
            ):
                s.execute(
                    text(_GUARD_STATE),
                    {"state_event": valid.id, "u": db[2], "skill": valid.skill_id},
                )
                s.execute(
                    text(_GUARD_HISTORY),
                    {
                        "cmd": uuid4(),
                        "history_event": history_event,
                        "shift": shift,
                        "u": db[2],
                        "skill": valid.skill_id,
                    },
                )
        # Exactly eligible evidence at its observation instant is accepted.
        s.execute(
            text(_GUARD_STATE),
            {"state_event": valid.id, "u": db[2], "skill": valid.skill_id},
        )
        s.execute(
            text(_GUARD_HISTORY),
            {
                "cmd": uuid4(),
                "history_event": valid.id,
                "shift": "0 seconds",
                "u": db[2],
                "skill": valid.skill_id,
            },
        )
        s.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    with _scope(db) as (s, _):
        state = service.get_revision_schedule(s, db[2], valid.skill_id)
        assert state.last_event_id == valid.id and state.review_count == 0
