"""FR-16, FR-10 corrective, NFR-01/03/04/06/08: real PostgreSQL planning acceptance."""

from __future__ import annotations

import json
import platform
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal
from inspect import unwrap
from pathlib import Path
from threading import Barrier, Event
from time import perf_counter, sleep
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from alembic import command as alembic_command
from sqlalchemy import create_engine, event, insert, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from lockin_api.application.workflows import assessment_engine as ae
from lockin_api.application.workflows import evidence_mastery, revision_engine
from lockin_api.application.workflows import planning_engine as workflow
from lockin_api.application.workflows import student_learning as learning
from lockin_api.db.provision import admin_connection, provision_database
from lockin_api.intelligence.contracts import fingerprint
from lockin_api.planning import service as planning
from lockin_api.planning.contracts import (
    MAX_INPUT_BYTES,
    MAX_TASKS,
    Overrides,
    PlanningError,
    SchedulerConfig,
    Window,
    stamp,
)
from lockin_api.planning.models import Availability, PlanTask, PlanVersion

from .revision_fixtures import publish_fresh_quizzes
from .test_assessment_integration import _student
from .test_mastery_integration import _answer, _attempt
from .test_mastery_integration import mastery_db as mastery_db_fixture
from .test_roadmap_integration import _other_resource
from .test_student_learning_integration import _capture

pytestmark = pytest.mark.integration
REPORT = Path("reports/task0057A-benchmarks.json")
ALL_DAY = [(d, 0, 1440) for d in range(7)]


@pytest.fixture(scope="module")
def planning_world():
    REPORT.write_text(
        json.dumps({"environment": platform.platform(), "measurements": []}) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    fixture = unwrap(mastery_db_fixture)()
    try:
        world = next(fixture)
        engine, _, _, role, quiz, _, author, reviewer, skills, _ = world
        with Session(engine) as s, s.begin():
            lessons = {
                skill: _other_resource(
                    s, "lesson", author, reviewer, role.graph_id, skill, quiz
                ).id
                for skill in skills
            }
        yield (*world, lessons)
    finally:
        fixture.close()


@pytest.fixture
def planning_db(planning_world):
    """Fresh student per test: two fresh quizzes for skill 0, one for skill 1.

    Layout: engine, infra, student, role, quiz(s1), problem, author, reviewer,
    skills, model, lesson ids {skill: version id}, fresh quizzes (s0, s0, s1).
    """
    with Session(planning_world[0]) as session, session.begin():
        student = _student(session)
        s0, s1 = planning_world[8][:2]
        fresh = publish_fresh_quizzes(session, planning_world, [s0, s0, s1])
        quizzes = tuple(SimpleNamespace(id=v.id) for v, _ in fresh.values())
    return (*planning_world[:2], student, *planning_world[3:], quizzes)


@contextmanager
def _scope(db, user=None):
    with (
        Session(db[0]) as session,
        session.begin(),
        learning.synthetic_student_scope(session, user or db[2]) as scope,
    ):
        yield session, scope


def _call(db, function, *args, user=None, **kwargs):
    with _scope(db, user) as (_, scope):
        return function(scope, *args, **kwargs)


def _enroll(db, user=None, optional=()):
    captured = _capture(db[0], db[3].id, optional)
    with (
        Session(db[0]) as s,
        s.begin(),
        learning.synthetic_student_scope(s, user or db[2], capture=captured) as scope,
    ):
        return learning.enroll_student(scope, key="planning-" + uuid4().hex)


def _now(db):
    with Session(db[0]) as s, s.begin():
        return planning.clock(s)


def _setup(db, user=None, *, quiet_hours=2, windows=ALL_DAY, optional=()):
    """Enrollment, availability and a leading rest block so tasks start later."""
    user = user or db[2]
    enrollment = _enroll(db, user, optional)
    _call(
        db,
        workflow.put_availability,
        windows,
        expected_revision=0,
        command_id=uuid4(),
        user=user,
    )
    if quiet_hours:
        now = _now(db)
        _call(
            db,
            workflow.add_commitment,
            kind="rest",
            title="Quiet start",
            is_fixed=True,
            starts_at=now - timedelta(hours=1),
            ends_at=now + timedelta(hours=quiet_hours),
            command_id=uuid4(),
            user=user,
        )
    return enrollment


def _candidate(db, enrollment, user=None, **kwargs):
    return _call(
        db,
        workflow.create_plan_candidate,
        enrollment.id,
        db[9].id,
        command_id=kwargs.pop("command_id", uuid4()),
        user=user,
        **kwargs,
    )


def _confirm(db, plan, user=None, command_id=None):
    return _call(
        db, workflow.confirm_plan, plan.id, command_id=command_id or uuid4(), user=user
    )


def _record(measurement):
    print("planning measured:", json.dumps(measurement, sort_keys=True))
    data = json.loads(REPORT.read_text(encoding="utf-8"))
    data["measurements"].append(measurement)
    REPORT.write_text(
        json.dumps(data, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


# ------------------------------------------------------------------- availability


def test_planning_availability_split_overlap_and_revision_cas(planning_db):
    db = planning_db
    first = _call(
        db,
        workflow.put_availability,
        [(6, 1380, 120), (2, 540, 600)],
        expected_revision=0,
        command_id=uuid4(),
    )
    assert first.revision == 1 and first.windows == (
        Window(0, 0, 120),
        Window(2, 540, 600),
        Window(6, 1380, 1440),
    )
    with pytest.raises(PlanningError, match="availability_revision_conflict"):
        _call(
            db,
            workflow.put_availability,
            [(1, 60, 120)],
            expected_revision=0,
            command_id=uuid4(),
        )
    with pytest.raises(PlanningError, match="availability_overlap"):
        _call(
            db,
            workflow.put_availability,
            [(6, 1380, 120), (0, 60, 180)],
            expected_revision=1,
            command_id=uuid4(),
        )
    empty = _call(
        db, workflow.put_availability, [], expected_revision=1, command_id=uuid4()
    )
    assert empty.revision == 2 and empty.windows == ()
    touching = _call(
        db,
        workflow.put_availability,
        [(4, 60, 120), (4, 120, 180)],
        expected_revision=2,
        command_id=uuid4(),
    )
    assert touching.revision == 3 and len(touching.windows) == 2
    # Identity owns the revision; planning reads it, never writes profiles.
    with Session(db[0]) as s, s.begin():
        assert planning.profile(s, db[2])[1] == 3


def test_planning_availability_deferred_guard_rejects_partial_set(
    planning_db, monkeypatch
):
    db = planning_db
    _call(
        db, workflow.put_availability, ALL_DAY, expected_revision=0, command_id=uuid4()
    )
    # Database structural consistency: overlap and stale-revision rows fail at COMMIT.
    # Overlap with the stored Monday window at the current revision fails at COMMIT.
    with (
        pytest.raises(DBAPIError, match="availability overlap"),
        Session(db[0]) as s,
        s.begin(),
    ):
        s.execute(
            insert(Availability).values(
                user_id=db[2], weekday=0, start_minute=30, end_minute=90, revision=1
            )
        )
    # A replacement set whose revision does not match the profile fails at COMMIT.
    with (
        pytest.raises(DBAPIError, match="availability set incomplete"),
        Session(db[0]) as s,
        s.begin(),
    ):
        s.execute(
            text("DELETE FROM lockin.availability WHERE user_id=:u"), {"u": db[2]}
        )
        s.execute(
            insert(Availability).values(
                user_id=db[2], weekday=1, start_minute=0, end_minute=60, revision=9
            )
        )
    # Service completeness: a failure after deletion/partial insertion rolls back all.
    original = planning.read_availability

    def partial(session, user):
        revision, windows = original(session, user)
        return revision, windows[:-1]

    monkeypatch.setattr(planning, "read_availability", partial)
    with pytest.raises(PlanningError, match="availability_incomplete"):
        _call(
            db,
            workflow.put_availability,
            [(1, 0, 60), (2, 0, 60)],
            expected_revision=1,
            command_id=uuid4(),
        )
    monkeypatch.undo()
    view = _call(db, workflow.get_availability)
    assert view.revision == 1 and len(view.windows) == 7  # prior set intact
    with Session(db[0]) as s, s.begin(), pytest.raises(DBAPIError, match="immutable"):
        s.execute(
            text(
                "UPDATE lockin.availability SET end_minute=end_minute WHERE user_id=:u"
            ),
            {"u": db[2]},
        )


# -------------------------------------------------------------------- commitments


def test_planning_commitment_constraints_and_markers(planning_db):
    db = planning_db
    now = _now(db)
    deadline = _call(
        db,
        workflow.add_commitment,
        kind="deadline",
        title="Report due",
        is_fixed=False,
        starts_at=now + timedelta(days=1),
        ends_at=now + timedelta(days=1),
        command_id=uuid4(),
    )
    assert deadline.commitment.blocks is False
    for kind, fixed, span in (
        ("class", False, timedelta(hours=1)),
        ("deadline", True, timedelta(0)),
        ("rest", True, timedelta(days=15)),
        ("exam", True, timedelta(0)),
    ):
        with pytest.raises(PlanningError, match="commitment_invalid"):
            _call(
                db,
                workflow.add_commitment,
                kind=kind,
                title="x",
                is_fixed=fixed,
                starts_at=now,
                ends_at=now + span,
                command_id=uuid4(),
            )
    with Session(db[0]) as s, s.begin():
        for sql in (
            "INSERT INTO lockin.commitments(user_id,kind,title,is_fixed,starts_at,ends_at) VALUES (:u,'exam','x',false,now(),now()+interval '1 hour')",
            "INSERT INTO lockin.commitments(user_id,kind,title,is_fixed,starts_at,ends_at) VALUES (:u,'deadline','x',false,now(),now()+interval '1 hour')",
            "INSERT INTO lockin.commitments(user_id,kind,title,is_fixed,starts_at,ends_at) VALUES (:u,'rest','  ',true,now(),now()+interval '1 hour')",
            "UPDATE lockin.commitments SET title='changed' WHERE user_id=:u",
        ):
            with pytest.raises(DBAPIError), s.begin_nested():
                s.execute(text(sql), {"u": db[2]})
    assert _call(
        db, workflow.remove_commitment, deadline.commitment.id, command_id=uuid4()
    )
    with pytest.raises(PlanningError, match="not_found"):
        _call(
            db, workflow.remove_commitment, deadline.commitment.id, command_id=uuid4()
        )


def test_planning_exam_rest_zero_availability_never_overbook(planning_db):
    db = planning_db
    enrollment = _enroll(db)
    zero = _candidate(db, enrollment)  # no availability at all
    assert zero.tasks == () and {b.reason for b in zero.backlog} == {
        "horizon_exhausted"
    }
    _call(
        db, workflow.put_availability, ALL_DAY, expected_revision=0, command_id=uuid4()
    )
    now = _now(db)
    # Two overlapping exam blocks (each within the 14-day span) cover the horizon.
    exams = [
        _call(
            db,
            workflow.add_commitment,
            kind="exam",
            title="Exam block",
            is_fixed=True,
            starts_at=now + start,
            ends_at=now + end,
            command_id=uuid4(),
        )
        for start, end in (
            (timedelta(hours=-1), timedelta(days=8)),
            (timedelta(days=7), timedelta(days=15)),
        )
    ]
    blocked = _candidate(db, enrollment)
    assert blocked.tasks == ()
    assert {b.reason for b in blocked.backlog} == {"horizon_exhausted"}
    for exam in exams:
        _call(db, workflow.remove_commitment, exam.commitment.id, command_id=uuid4())
    for kind in ("rest", "class"):
        _call(
            db,
            workflow.add_commitment,
            kind=kind,
            title=kind,
            is_fixed=True,
            starts_at=now - timedelta(hours=1),
            ends_at=now + timedelta(hours=10),
            command_id=uuid4(),
        )
    plan = _candidate(db, enrollment)
    assert plan.tasks
    assert all(t.task.starts_at >= now + timedelta(hours=10) for t in plan.tasks)


def test_planning_dst_horizon_and_daily_cap(planning_db):
    db = planning_db
    with Session(db[0]) as s, s.begin():
        s.execute(
            text(
                "UPDATE lockin.profiles SET timezone='America/New_York' WHERE user_id=:u"
            ),
            {"u": db[2]},
        )
    enrollment = _setup(db, windows=[(d, 18 * 60, 21 * 60) for d in range(7)])
    config = SchedulerConfig(horizon_days=7, max_daily_study_minutes=45)
    plan = _candidate(db, enrollment, config=config)
    tz = ZoneInfo("America/New_York")
    per_day = {}
    for t in plan.tasks:
        local = t.task.starts_at.astimezone(tz)
        end = t.task.ends_at.astimezone(tz)
        assert (
            18 * 60 <= local.hour * 60 + local.minute
            and end.hour * 60 + end.minute <= 21 * 60
        )
        per_day[local.date()] = per_day.get(local.date(), 0) + t.task.duration_minutes
    assert per_day and max(per_day.values()) <= 45
    assert plan.horizon_end - plan.horizon_start == timedelta(days=7)


# ------------------------------------------------------------------ plan lifecycle


def test_planning_confirm_cas_prior_inputs_elapsed(planning_db):
    db = planning_db
    enrollment = _setup(db)
    first = _candidate(db, enrollment)
    assert first.state == "draft" and first.version == 1 and first.tasks
    assert _call(db, workflow.get_active_plan) is None  # unchanged until confirmed
    active = _confirm(db, first)
    assert active.state == "active"
    assert _confirm(db, first).replayed  # naturally idempotent confirmation
    a = _candidate(db, enrollment)
    b = _candidate(db, enrollment)
    assert a.prior_plan_id == b.prior_plan_id == first.id
    _confirm(db, a)
    with pytest.raises(PlanningError, match="stale_candidate: prior_changed"):
        _confirm(db, b)
    # Inputs change: availability, commitments, evidence, enrollment revision.
    c = _candidate(db, enrollment)
    _call(
        db,
        workflow.put_availability,
        ALL_DAY[:6],
        expected_revision=1,
        command_id=uuid4(),
    )
    with pytest.raises(PlanningError, match="stale_candidate: inputs_changed"):
        _confirm(db, c)
    d = _candidate(db, enrollment)
    _call(
        db,
        workflow.add_commitment,
        kind="class",
        title="New class",
        is_fixed=True,
        starts_at=_now(db) + timedelta(days=3),
        ends_at=_now(db) + timedelta(days=3, hours=2),
        command_id=uuid4(),
    )
    with pytest.raises(PlanningError, match="stale_candidate: inputs_changed"):
        _confirm(db, d)
    e = _candidate(db, enrollment)
    _attempt(db[:10], correct=False, quiz=db[4])
    with pytest.raises(PlanningError, match="stale_candidate: inputs_changed"):
        _confirm(db, e)
    f = _candidate(db, enrollment)
    with _scope(db) as (_, scope):
        paused = learning.pause_enrollment(
            scope, enrollment.id, expected_revision=1, key=uuid4().hex
        )
        learning.resume_enrollment(
            scope, enrollment.id, expected_revision=paused.revision, key=uuid4().hex
        )
    with pytest.raises(PlanningError, match="stale_candidate: inputs_changed"):
        _confirm(db, f)
    # Elapsed: a draft whose first task has started (inserted with past times).
    with Session(db[0]) as s, s.begin():
        current = planning.active_plan(s, db[2])
        assert current is not None and current.id == a.id
    past = _clone_draft(db, a, shift=timedelta(weeks=-3), prior=a.id)
    with pytest.raises(PlanningError, match="stale_candidate: elapsed"):
        _confirm(db, past)
    with Session(db[0]) as s, s.begin():
        assert planning.active_plan(s, db[2]).id == a.id  # type: ignore[union-attr]


def _clone_draft(db, source, *, shift=timedelta(0), prior=None, mutate=None, plan=None):
    """Insert a draft copied from an existing plan; every database guard still applies.

    ``mutate`` edits task rows and ``plan`` edits the plan values before INSERT.
    """
    with Session(db[0]) as s, s.begin():
        row = planning.owned_plan(s, db[2], source.id)
        tasks = s.scalars(
            select(PlanTask)
            .where(PlanTask.plan_id == row.id)
            .order_by(PlanTask.ordinal)
        ).all()
        doc = json.loads(json.dumps(row.inputs))
        start, end = row.horizon_start + shift, row.horizon_end + shift
        doc["horizon"] = [stamp(start), stamp(end)]
        doc["prior_plan"] = (
            None
            if prior is None
            else {
                "id": str(prior),
                "version": s.scalar(
                    select(PlanVersion.version).where(PlanVersion.id == prior)
                ),
            }
        )
        rows = [
            {
                "user_id": db[2],
                "skill_id": t.skill_id,
                "version_id": t.version_id,
                "ordinal": t.ordinal,
                "kind": t.kind,
                "starts_at": t.starts_at + shift,
                "ends_at": t.ends_at + shift,
                "duration_minutes": t.duration_minutes,
                "priority": t.priority,
                "reason": t.reason,
                "provenance": t.provenance,
            }
            for t in tasks
        ]
        if mutate:
            rows = mutate(rows)
        values = {
            "user_id": db[2],
            "enrollment_id": row.enrollment_id,
            "graph_id": row.graph_id,
            "model_id": row.model_id,
            "prior_plan_id": prior,
            "version": planning.next_version(s, db[2]),
            "state": "draft",
            "reason": "test clone",
            "input_hash": fingerprint(doc),
            "unscheduled_skill_ids": list(row.unscheduled_skill_ids),
            "backlog_reasons": row.backlog_reasons,
            "horizon_start": start,
            "horizon_end": end,
            "timezone": row.timezone,
            "scheduler_config": row.scheduler_config,
            "scheduler_config_fingerprint": row.scheduler_config_fingerprint,
            "inputs": doc,
            "task_count": len(rows),
            "command_id": uuid4(),
            "command_fingerprint": "0" * 64,
        }
        if plan:
            values = plan(values)
        plan_id = s.execute(
            insert(PlanVersion).values(**values).returning(PlanVersion.id)
        ).scalar_one()
        if rows:
            s.execute(insert(PlanTask), [r | {"plan_id": plan_id} for r in rows])
    return _call(db, workflow.get_plan, plan_id)


def test_planning_confirm_revalidates_tampered_candidate(planning_db):
    db = planning_db
    enrollment = _setup(db)
    good = _candidate(db, enrollment)

    def no_break(rows):
        # Pull the second task back to touch the first: no overlap, no hard block and
        # the input snapshot is unchanged, so only independent confirm-time validation
        # of the break/continuous-study rule can reject it.
        assert len(rows) >= 2
        length = rows[1]["ends_at"] - rows[1]["starts_at"]
        rows[1] = rows[1] | {
            "starts_at": rows[0]["ends_at"],
            "ends_at": rows[0]["ends_at"] + length,
        }
        return rows

    tampered = _clone_draft(db, good, mutate=no_break)
    with pytest.raises(PlanningError, match="candidate_invalid"):
        _confirm(db, tampered)
    with Session(db[0]) as s, s.begin():
        assert planning.active_plan(s, db[2]) is None
    assert _confirm(db, good).state == "active"


def test_planning_concurrent_confirm_single_active(planning_db):
    db = planning_db
    enrollment = _setup(db)
    drafts = [_candidate(db, enrollment) for _ in range(2)]
    barrier = Barrier(2)

    def run(plan):
        barrier.wait()
        try:
            return _confirm(db, plan).state
        except PlanningError as exc:
            return exc.code

    with ThreadPoolExecutor(2) as pool:
        outcomes = sorted(pool.map(run, drafts))
    assert outcomes == ["active", "stale_candidate"]
    with Session(db[0]) as s, s.begin():
        assert (
            s.scalar(
                select(text("count(*)"))
                .select_from(PlanVersion)
                .where(PlanVersion.user_id == db[2], PlanVersion.state == "active")
            )
            == 1
        )


def test_planning_missed_tasks_replan_preserves_history(planning_db):
    db = planning_db
    enrollment = _setup(db)
    first = _confirm(db, _candidate(db, enrollment))
    before = {t.id: (t.task, t.state) for t in first.tasks}
    _call(
        db, workflow.set_task_status, first.tasks[0].id, "skipped", command_id=uuid4()
    )
    replan = _candidate(db, enrollment)
    carried = {t.task.provenance.get("carried_from") for t in replan.tasks} - {None}
    pending = {str(t.id) for t in first.tasks[1:]}
    assert carried <= pending
    assert set(replan.carry_over) == pending
    assert set(replan.carry_over.values()) <= {"regenerated", "satisfied", "backlog"}
    # No duplicated work: each (skill, kind) appears once in the new candidate.
    pairs = [(t.task.skill_id, t.task.kind) for t in replan.tasks]
    assert len(pairs) == len(set(pairs))
    second = _confirm(db, replan)
    assert second.state == "active"
    old = _call(db, workflow.get_plan, first.id)
    assert old.state == "superseded"
    assert {t.id: (t.task, t.state) for t in old.tasks} == {
        **before,
        first.tasks[0].id: (first.tasks[0].task, "skipped"),
    }


def _observe(db, user=None):
    """Observed, below-target mastery on s0 and s1 with failed independent evidence.

    The first fresh s0 quiz is consumed; one fresh s0 quiz and one fresh s1 quiz
    remain eligible as assessment content. s0 -> s1 is the graph edge.
    """
    base = db[:10] if user is None else (*db[:2], user, *db[3:10])
    first = _attempt(base, correct=False, quiz=db[11][0])
    second = _attempt(base, correct=False, quiz=db[4])
    return first.admission.evidence, second.admission.evidence


def _task(plan, skill, kind):
    return next(
        t for t in plan.tasks if t.task.skill_id == skill and t.task.kind == kind
    )


def _expire(db, command_id):
    """Existing operations fixture-aging pattern, only in this owned CI database."""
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
            {"u": db[2], "k": command_id.hex},
        )
        s.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        s.execute(
            text("ALTER TABLE lockin.idempotency_keys ENABLE TRIGGER idempotency_guard")
        )


def _events(db):
    with Session(db[0]) as s, s.begin():
        return dict(
            s.execute(
                text(
                    "SELECT event_type,count(*) FROM lockin.outbox WHERE user_id=:u AND event_type LIKE 'planning.%' GROUP BY event_type"
                ),
                {"u": db[2]},
            ).all()
        )


# --------------------------------------------------------- concurrency and freshness


def _change_holds_lock_then_confirm(db, plan, change, content=()):
    """The change holds the student/enrollment lock while confirmation starts."""
    pool = ThreadPoolExecutor(1)
    try:
        with (
            Session(db[0]) as s,
            s.begin(),
            learning.synthetic_student_scope(
                s, db[2], content_version_ids=content
            ) as scope,
        ):
            change(scope)

            def run():
                try:
                    return _confirm(db, plan).state
                except PlanningError as exc:
                    return f"{exc.code}: {exc.detail}"

            future = pool.submit(run)
            sleep(0.3)  # below the 1 s lock timeout: confirmation is now waiting
        return future.result(timeout=60)
    finally:
        pool.shutdown()


def _confirm_holds_lock_then_change(db, plan, change, monkeypatch):
    """Confirmation holds its locks; the concurrent change must wait for COMMIT."""
    gathered, original = Event(), workflow.validate_schedule

    def slow(*args, **kwargs):
        gathered.set()
        sleep(0.3)
        return original(*args, **kwargs)

    monkeypatch.setattr(workflow, "validate_schedule", slow)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(_confirm, db, plan)
        assert gathered.wait(30)
        started = perf_counter()
        with _scope(db) as (_, scope):
            change(scope)
        waited = perf_counter() - started
        confirmed = future.result(timeout=60)
    monkeypatch.undo()
    return confirmed, waited


def test_planning_concurrent_inputs_change_rejects_stale(planning_db, monkeypatch):
    db = planning_db
    s0, s1 = db[8][:2]
    enrollment = _setup(db)
    evidence, _ = _observe(db)
    _confirm(db, _candidate(db, enrollment))
    revision = {"availability": 1, "enrollment": 1}

    def availability(scope):
        workflow.put_availability(
            scope,
            ALL_DAY[: 6 if revision["availability"] % 2 else 7],
            expected_revision=revision["availability"],
            command_id=uuid4(),
        )
        revision["availability"] += 1

    def commitment(scope):
        start = planning.clock(learning._require(scope)) + timedelta(days=2)
        workflow.add_commitment(
            scope,
            kind="class",
            title="Concurrent class",
            is_fixed=True,
            starts_at=start,
            ends_at=start + timedelta(hours=1),
            command_id=uuid4(),
        )

    def mastery_evidence(scope):
        att = ae.start_assessment(
            scope, db[11][2].id, mode="independent", key="s-" + uuid4().hex
        )
        evidence_mastery.submit_grade_and_record_evidence(
            scope,
            att.id,
            db[9].id,
            answers=_answer(False),
            expected_attempt_revision=att.revision,
            key="g-" + uuid4().hex,
        )

    def revision_schedule(scope):
        revision_engine.initialize_revision_schedule(
            scope, s0, evidence.id, command_id=uuid4()
        )

    def enrollment_cycle(scope):
        paused = learning.pause_enrollment(
            scope,
            enrollment.id,
            expected_revision=revision["enrollment"],
            key=uuid4().hex,
        )
        resumed = learning.resume_enrollment(
            scope, enrollment.id, expected_revision=paused.revision, key=uuid4().hex
        )
        revision["enrollment"] = resumed.revision

    for name, change, content in (
        ("availability", availability, ()),
        ("commitment", commitment, ()),
        ("mastery", mastery_evidence, (db[11][2].id,)),
        ("revision", revision_schedule, ()),
        ("enrollment", enrollment_cycle, ()),
    ):
        candidate = _candidate(db, enrollment)
        outcome = _change_holds_lock_then_confirm(db, candidate, change, content)
        assert outcome == "stale_candidate: inputs_changed", name
    # Reverse interleaving: confirmation holds the student row and FOR SHARE on the
    # enrollment, so these writers wait and commit only after activation.
    for name, change in (
        ("availability", availability),
        ("enrollment", enrollment_cycle),
    ):
        candidate = _candidate(db, enrollment)
        confirmed, waited = _confirm_holds_lock_then_change(
            db, candidate, change, monkeypatch
        )
        assert confirmed.state == "active", name
        assert waited >= 0.1, name
        later = _candidate(db, enrollment)
        assert later.input_hash != confirmed.input_hash, name
    # Catalog writers do not take the student lock (documented boundary): content
    # published before confirmation is read by the confirm-time gather.
    candidate = _candidate(db, enrollment)
    with Session(db[0]) as s, s.begin():
        _other_resource(s, "lesson", db[6], db[7], db[3].graph_id, s1, db[4])
    with pytest.raises(PlanningError, match="stale_candidate: inputs_changed"):
        _confirm(db, candidate)


def test_planning_backlog_guard_membership_uniqueness(planning_db):
    db = planning_db
    s0, s1, s2 = db[8]
    enrollment = _setup(db)
    source = _candidate(db, enrollment)
    entry = {"reason": "capacity_exhausted", "remaining": ["lesson"], "scheduled": []}
    cases = (
        {"unscheduled_skill_ids": [uuid4()], "backlog_reasons": {str(uuid4()): entry}},
        {"unscheduled_skill_ids": [s0, s0], "backlog_reasons": {str(s0): entry}},
        {"unscheduled_skill_ids": [s0], "backlog_reasons": {str(s1): entry}},
        {
            "unscheduled_skill_ids": [s0],
            "backlog_reasons": {str(s0): entry | {"reason": "bored"}},
        },
        {
            "unscheduled_skill_ids": [s0],
            "backlog_reasons": {str(s0): entry | {"remaining": ["nap"]}},
        },
    )
    for case in cases:
        with pytest.raises(DBAPIError, match="plan backlog invalid"):
            _clone_draft(db, source, plan=lambda v, c=case: v | c)
    # A role-universe member outside the selected set still satisfies membership.
    member = _clone_draft(
        db,
        source,
        plan=lambda v: (
            v | {"unscheduled_skill_ids": [s2], "backlog_reasons": {str(s2): entry}}
        ),
    )
    assert member.state == "draft"
    with pytest.raises(DBAPIError, match="plan input hash invalid"):
        _clone_draft(db, source, plan=lambda v: v | {"input_hash": "0" * 64})
    with pytest.raises(DBAPIError, match="plan input hash invalid"):
        _clone_draft(db, source, plan=lambda v: v | {"timezone": "Asia/Tokyo"})
    with pytest.raises(DBAPIError, match="plan version invalid"):
        _clone_draft(db, source, plan=lambda v: v | {"version": v["version"] + 1})


def test_planning_guard_rejects_foreign_enrollment_and_graph(planning_db):
    db = planning_db
    enrollment = _setup(db)
    source = _candidate(db, enrollment)
    with Session(db[0]) as s, s.begin():
        other = _student(s)
    other_enrollment = _setup(db, other)
    foreign = _call(
        db,
        workflow.create_plan_candidate,
        other_enrollment.id,
        db[9].id,
        command_id=uuid4(),
        user=other,
    )
    for plan in (
        lambda v: v | {"enrollment_id": other_enrollment.id},
        lambda v: v | {"graph_id": uuid4()},
        lambda v: v | {"prior_plan_id": foreign.id},
    ):
        with pytest.raises(DBAPIError, match="plan ownership invalid"):
            _clone_draft(db, source, plan=plan)
    # The service rejects another student's enrollment before any write.
    with pytest.raises(PlanningError, match="enrollment_invalid"):
        _candidate(db, other_enrollment)
    # Enrollment ownership and graph fields cannot change after creation (0011 guard).
    with Session(db[0]) as s, s.begin():
        for column, value in (
            ("user_id", other),
            ("graph_version_id", uuid4()),
            ("role_version_id", uuid4()),
        ):
            with pytest.raises(DBAPIError), s.begin_nested():
                s.execute(
                    text(f"UPDATE lockin.enrollments SET {column}=:v WHERE id=:e"),
                    {"v": value, "e": enrollment.id},
                )


def test_planning_overrides_bounded(planning_db):
    db = planning_db
    s0, s1, s2 = db[8]
    enrollment = _setup(db, optional=(s2,))
    for overrides in (
        Overrides(relevance={s0: Decimal("0.7")}),
        Overrides(relevance={uuid4(): Decimal(1)}),
        Overrides(excluded_optional=frozenset({s0})),
        Overrides(preference_order=(s0, s0)),
        Overrides(preference_order=(uuid4(),)),
    ):
        with pytest.raises(PlanningError, match="override_invalid"):
            _candidate(db, enrollment, overrides=overrides)
    full = _candidate(db, enrollment)
    covered = {t.task.skill_id for t in full.tasks} | {b.skill_id for b in full.backlog}
    assert s2 in covered
    excluded = _candidate(
        db, enrollment, overrides=Overrides(excluded_optional=frozenset({s2}))
    )
    covered = {t.task.skill_id for t in excluded.tasks}
    assert s2 not in covered | {b.skill_id for b in excluded.backlog}
    # Relevance is bounded; a preference reorders ties but never bypasses the
    # leading rest block or availability.
    boosted = _candidate(
        db,
        enrollment,
        overrides=Overrides(
            relevance={s1: Decimal(1), s0: Decimal(0)}, preference_order=(s1, s0)
        ),
    )
    first = _task(boosted, s1, "diagnostic").task
    assert first.provenance["priority_components"]["relevance"] == "1"
    floor = _now(db) + timedelta(hours=1)
    assert all(t.task.starts_at >= floor for t in boosted.tasks)
    assert boosted.tasks[0].task.skill_id == s1
    assert _confirm(db, boosted).state == "active"


def test_planning_corrective_task_provenance_and_order(planning_db):
    db = planning_db
    s0, s1 = db[8][:2]
    enrollment = _setup(db)
    first, second = _observe(db)
    plan = _candidate(db, enrollment)
    lesson0, assess0 = _task(plan, s0, "lesson"), _task(plan, s0, "assessment")
    lesson1 = _task(plan, s1, "lesson")
    assert lesson0.task.reason == "corrective_prerequisite"
    assert lesson0.task.provenance["corrective"] == [
        {
            "dependent_skill_id": str(s1),
            "edge": [str(s0), str(s1)],
            "evidence_ids": [str(second.id)],
        }
    ]
    assert lesson0.task.ends_at <= assess0.task.starts_at
    assert assess0.task.ends_at <= lesson1.task.starts_at
    assert lesson0.task.version_id == db[10][s0]
    # A fresh (never independently attempted) published s0 quiz, not the consumed one.
    assert assess0.task.version_id != db[11][0].id
    with Session(db[0]) as s, s.begin():
        assert s.scalar(
            text(
                "SELECT count(*) FROM lockin.content_versions v JOIN lockin.content_items i ON i.id=v.item_id JOIN lockin.content_skills cs ON cs.content_version_id=v.id WHERE v.id=:v AND v.state='published' AND i.kind='quiz' AND cs.skill_id=:s"
            ),
            {"v": assess0.task.version_id, "s": s0},
        )
    assert first.id != second.id
    assert _confirm(db, plan).state == "active"


def test_planning_database_rejects_prerequisite_inversion(planning_db):
    db = planning_db
    s0, s1 = db[8][:2]
    enrollment = _setup(db)
    _observe(db)
    source = _candidate(db, enrollment)

    def invert(rows):
        a = next(r for r in rows if r["skill_id"] == s0 and r["kind"] == "lesson")
        b = next(r for r in rows if r["skill_id"] == s1 and r["kind"] == "lesson")
        assert a["ends_at"] - a["starts_at"] == b["ends_at"] - b["starts_at"]
        a["starts_at"], b["starts_at"] = b["starts_at"], a["starts_at"]
        a["ends_at"], b["ends_at"] = b["ends_at"], a["ends_at"]
        return rows

    def missing_lesson(rows):
        keep = [r for r in rows if not (r["skill_id"] == s1 and r["kind"] == "lesson")]
        return [r | {"ordinal": i} for i, r in enumerate(keep, 1)]

    def overlap(rows):
        length = rows[1]["ends_at"] - rows[1]["starts_at"]
        rows[1] = rows[1] | {
            "starts_at": rows[0]["starts_at"],
            "ends_at": rows[0]["starts_at"] + length,
        }
        return rows

    def blocked(rows):
        start = source.horizon_start  # inside the leading rest commitment
        length = rows[0]["ends_at"] - rows[0]["starts_at"]
        rows[0] = rows[0] | {"starts_at": start, "ends_at": start + length}
        return rows

    for mutate, message in (
        (invert, "plan prerequisite order invalid"),
        (missing_lesson, "plan prerequisite order invalid"),
        (overlap, "plan task overlap"),
        (blocked, "plan task blocked"),
    ):
        with pytest.raises(DBAPIError, match=message):
            _clone_draft(db, source, mutate=mutate)
    with pytest.raises(DBAPIError, match="plan tasks incomplete"):
        _clone_draft(db, source, plan=lambda v: v | {"task_count": v["task_count"] + 1})


def test_planning_immutability_and_status_transitions(planning_db):
    db = planning_db
    enrollment = _setup(db)
    draft = _candidate(db, enrollment)
    task = draft.tasks[0]
    with pytest.raises(PlanningError, match="invalid_transition"):
        _call(db, workflow.set_task_status, task.id, "done", command_id=uuid4())
    active = _confirm(db, draft)
    with pytest.raises(PlanningError, match="invalid_transition"):
        _call(db, workflow.set_task_status, task.id, "pending", command_id=uuid4())
    done = _call(db, workflow.set_task_status, task.id, "done", command_id=uuid4())
    assert done.state == "done"
    again = _call(db, workflow.set_task_status, task.id, "done", command_id=uuid4())
    assert again.state == "done"  # natural replay
    with pytest.raises(PlanningError, match="invalid_transition"):
        _call(db, workflow.set_task_status, task.id, "skipped", command_id=uuid4())
    statements = (
        ("UPDATE lockin.plan_versions SET reason='x' WHERE id=:p", "plan immutable"),
        (
            "UPDATE lockin.plan_versions SET state='draft',activated_at=NULL WHERE id=:p",
            "transition",
        ),
        ("DELETE FROM lockin.plan_versions WHERE id=:p", "plan immutable"),
        ("UPDATE lockin.plan_tasks SET kind='lesson' WHERE plan_id=:p", "immutable"),
        ("DELETE FROM lockin.plan_tasks WHERE plan_id=:p", "task immutable"),
        ("TRUNCATE lockin.plan_tasks", "immutable"),
        (
            "UPDATE lockin.plan_tasks SET state='pending',state_changed_at=NULL WHERE id=:t",
            "transition",
        ),
    )
    with Session(db[0]) as s, s.begin():
        for sql, message in statements:
            with pytest.raises(DBAPIError, match=message), s.begin_nested():
                s.execute(text(sql), {"p": active.id, "t": task.id})
        # Sealed: no ordinal is free and new tasks need a draft plan.
        with pytest.raises(DBAPIError, match="plan task invalid"), s.begin_nested():
            s.execute(
                insert(PlanTask).values(
                    plan_id=active.id,
                    user_id=db[2],
                    skill_id=task.task.skill_id,
                    version_id=task.task.version_id,
                    ordinal=len(active.tasks) + 1,
                    kind=task.task.kind,
                    starts_at=task.task.starts_at + timedelta(days=1),
                    ends_at=task.task.ends_at + timedelta(days=1),
                    duration_minutes=task.task.duration_minutes,
                    priority=task.task.priority,
                    reason=task.task.reason,
                    provenance=task.task.provenance,
                )
            )
    replan = _confirm(db, _candidate(db, enrollment))
    old = _call(db, workflow.get_plan, active.id)
    assert old.state == "superseded" and replan.state == "active"
    pending = next(t for t in old.tasks if t.state == "pending")
    with pytest.raises(PlanningError, match="invalid_transition"):
        _call(db, workflow.set_task_status, pending.id, "done", command_id=uuid4())
    with pytest.raises(PlanningError, match="invalid_transition"):
        _confirm(db, old)


def test_planning_task_done_never_awards_mastery(planning_db):
    db = planning_db
    s0 = db[8][0]
    enrollment = _setup(db)
    _observe(db)
    plan = _confirm(db, _candidate(db, enrollment))

    def facts():
        with Session(db[0]) as s, s.begin():
            return s.execute(
                text(
                    "SELECT (SELECT count(*) FROM lockin.evidence_events WHERE user_id=:u),(SELECT coalesce(jsonb_agg(to_jsonb(e) ORDER BY e.skill_id),'[]') FROM lockin.skill_estimates e WHERE user_id=:u)"
                ),
                {"u": db[2]},
            ).one()

    before = facts()
    for kind in ("lesson", "assessment"):
        task = _task(plan, s0, kind)
        _call(db, workflow.set_task_status, task.id, "done", command_id=uuid4())
    assert facts() == before
    again = _candidate(db, enrollment)
    # Completion never awards mastery: the skill still needs lesson and assessment.
    kinds = {t.task.kind for t in again.tasks if t.task.skill_id == s0}
    assert kinds >= {"lesson", "assessment"}


def test_planning_tenant_isolation_and_not_found(planning_db):
    db = planning_db
    enrollment = _setup(db)
    plan = _candidate(db, enrollment)
    with Session(db[0]) as s, s.begin():
        other = _student(s)
    now = _now(db)
    mine = _call(
        db,
        workflow.add_commitment,
        kind="class",
        title="Mine",
        is_fixed=True,
        starts_at=now + timedelta(days=1),
        ends_at=now + timedelta(days=1, hours=1),
        command_id=uuid4(),
    )
    calls = (
        lambda: _call(db, workflow.get_plan, plan.id, user=other),
        lambda: _confirm(db, plan, user=other),
        lambda: _call(
            db,
            workflow.set_task_status,
            plan.tasks[0].id,
            "done",
            command_id=uuid4(),
            user=other,
        ),
        lambda: _call(
            db,
            workflow.remove_commitment,
            mine.commitment.id,
            command_id=uuid4(),
            user=other,
        ),
        lambda: _call(db, workflow.get_plan, uuid4()),
    )
    for call in calls:
        with pytest.raises(PlanningError, match="not_found"):
            call()
    assert _call(db, workflow.get_active_plan, user=other) is None
    assert _call(db, workflow.get_availability, user=other).windows == ()
    with pytest.raises(PlanningError, match="enrollment_invalid"):
        _candidate(db, enrollment, user=other)


def test_planning_runtime_permission_fence_and_reprovision(planning_db):
    db = planning_db
    infra = db[1]
    tables = ("availability", "commitments", "plan_versions", "plan_tasks")
    functions = (
        "planning_hash(jsonb)",
        "guard_availability()",
        "check_availability()",
        "guard_commitment()",
        "guard_plan_version()",
        "guard_plan_task()",
        "check_plan()",
    )
    runtime = create_engine(
        infra.settings.application_database_url.get_secret_value(), hide_parameters=True
    )
    try:
        with runtime.connect() as c:
            for table in tables:
                with pytest.raises(DBAPIError), c.begin_nested():
                    c.execute(text("SELECT * FROM lockin." + table))
            with pytest.raises(DBAPIError), c.begin_nested():
                c.execute(text("SELECT lockin.planning_hash('{}'::jsonb)"))
        names = ",".join(f"'lockin.{t}'::regclass" for t in tables)
        with Session(db[0]) as s, s.begin():
            assert s.scalar(
                text(
                    "SELECT bool_and(relrowsecurity AND NOT relforcerowsecurity) FROM pg_class WHERE oid IN ("
                    + names
                    + ")"
                )
            )
            policies = s.scalar(
                text(
                    "SELECT count(*) FROM pg_policies WHERE schemaname='lockin' AND tablename = ANY(:t)"
                ),
                {"t": list(tables)},
            )
            assert policies == 0
            s.execute(
                text(
                    "GRANT SELECT (horizon_start) ON lockin.plan_versions TO lockin_app"
                )
            )
            s.execute(text("GRANT SELECT ON lockin.availability TO lockin_app"))
        migrator = make_url(infra.migration.migration_database_url.get_secret_value())
        app = make_url(infra.settings.application_database_url.get_secret_value())
        with admin_connection(infra.admin_values, migrator.database) as c:
            provision_database(c, migrator.password, app.password)
        with Session(db[0]) as s, s.begin():
            assert not s.scalar(
                text(
                    "SELECT has_column_privilege('lockin_app','lockin.plan_versions','horizon_start','SELECT')"
                )
            )
            for table in tables:
                assert not s.scalar(
                    text(
                        "SELECT has_table_privilege('lockin_app',:t,'SELECT,INSERT,UPDATE,DELETE')"
                    ),
                    {"t": "lockin." + table},
                )
            for function in functions:
                assert not s.scalar(
                    text("SELECT has_function_privilege('lockin_app',:f,'EXECUTE')"),
                    {"f": "lockin." + function},
                )
    finally:
        runtime.dispose()


def test_planning_idempotent_replay_and_rollback(planning_db):
    db = planning_db
    s0 = db[8][0]
    enrollment = _setup(db)
    # Durable candidate identity: same command replays; changed request conflicts.
    command_id = uuid4()
    first = _candidate(db, enrollment, command_id=command_id)
    replay = _candidate(db, enrollment, command_id=command_id)
    assert replay.replayed and replay.id == first.id
    changed = Overrides(relevance={s0: Decimal(1)})
    with pytest.raises(PlanningError, match="idempotency_conflict"):
        _candidate(db, enrollment, command_id=command_id, overrides=changed)
    _expire(db, command_id)
    durable = _candidate(db, enrollment, command_id=command_id)
    assert durable.replayed and durable.id == first.id  # permanent via the plan row
    # Time-bounded availability idempotency: replay within 24 h; CAS after expiry.
    avail, window = uuid4(), [(0, 60, 120)]
    stored = _call(
        db, workflow.put_availability, window, expected_revision=1, command_id=avail
    )
    again = _call(
        db, workflow.put_availability, window, expected_revision=1, command_id=avail
    )
    assert again.replayed and again.revision == stored.revision == 2
    _expire(db, avail)
    with pytest.raises(PlanningError, match="availability_revision_conflict"):
        _call(
            db, workflow.put_availability, window, expected_revision=1, command_id=avail
        )
    # Commitment creation: replay within 24 h; a new row after expiry (documented).
    when = _now(db) + timedelta(days=2)
    spec = {
        "kind": "class",
        "title": "Replay",
        "is_fixed": True,
        "starts_at": when,
        "ends_at": when + timedelta(hours=1),
    }
    made = uuid4()
    one = _call(db, workflow.add_commitment, **spec, command_id=made)
    two = _call(db, workflow.add_commitment, **spec, command_id=made)
    assert two.replayed and two.commitment.id == one.commitment.id
    _expire(db, made)
    three = _call(db, workflow.add_commitment, **spec, command_id=made)
    assert not three.replayed and three.commitment.id != one.commitment.id
    # Failed commands reserve nothing: version, key and plan rows roll back.
    failed = uuid4()
    with pytest.raises(PlanningError, match="enrollment_invalid"):
        _call(db, workflow.create_plan_candidate, uuid4(), db[9].id, command_id=failed)
    with Session(db[0]) as s, s.begin():
        assert not s.scalar(
            text(
                "SELECT count(*) FROM lockin.idempotency_keys WHERE caller_id=:u AND key=:k"
            ),
            {"u": db[2], "k": failed.hex},
        )
        assert planning.next_version(s, db[2]) == 2
    after = _candidate(db, enrollment, command_id=failed)
    assert after.version == 2 and not after.replayed
    events = _events(db)
    assert events["planning.plan.drafted"] == 2
    assert events["planning.availability.replaced"] == 2
    assert events["planning.commitment.changed"] == 3  # rest block + two creations


def test_planning_storage_ceilings_exact_and_plus_one(planning_db):
    db = planning_db
    s0 = db[8][0]
    enrollment = _setup(db, quiet_hours=0)
    source = _candidate(db, enrollment)
    graph = str(source.graph_id)
    slot = timedelta(minutes=15)

    def revisions(count):
        def rows(_):
            return [
                {
                    "user_id": db[2],
                    "skill_id": s0,
                    "version_id": None,
                    "ordinal": i + 1,
                    "kind": "revision",
                    "starts_at": source.horizon_start + i * slot,
                    "ends_at": source.horizon_start + (i + 1) * slot,
                    "duration_minutes": 15,
                    "priority": Decimal("0.5"),
                    "reason": "storage_ceiling_probe",
                    "provenance": {"graph_id": graph},
                }
                for i in range(count)
            ]

        return rows

    started = perf_counter()
    exact = _clone_draft(db, source, mutate=revisions(MAX_TASKS))
    elapsed = (perf_counter() - started) * 1000
    assert len(exact.tasks) == MAX_TASKS == 896
    with pytest.raises(DBAPIError, match="counts_bounded"):
        _clone_draft(db, source, mutate=revisions(MAX_TASKS + 1))
    with Session(db[0]) as s, s.begin():
        definition = s.scalar(
            text(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname='ck_plan_versions_counts_bounded'"
            )
        )
        size = s.scalar(
            text(
                "SELECT sum(pg_column_size(t.*)) FROM lockin.plan_tasks t WHERE plan_id=:p"
            ),
            {"p": exact.id},
        )
    assert "896" in definition and "512" in definition
    _record(
        {
            "name": "storage_896_task_plan",
            "insert_wall_ms": round(elapsed, 4),
            "task_rows": MAX_TASKS,
            "task_row_bytes": int(size),
        }
    )


def test_planning_measured_candidate_and_confirm(planning_db):
    db = planning_db
    enrollment = _setup(db)
    _observe(db)
    counts = {"n": 0}

    def statement(*_args):
        counts["n"] += 1

    results = {}
    for name in ("candidate", "confirm"):
        counts["n"] = 0
        event.listen(db[0], "before_cursor_execute", statement)
        started = perf_counter()
        try:
            if name == "candidate":
                result = _candidate(db, enrollment)
            else:
                result = _confirm(db, results["candidate"])
        finally:
            elapsed = (perf_counter() - started) * 1000
            event.remove(db[0], "before_cursor_execute", statement)
        results[name] = result
        _record(
            {
                "name": name,
                "wall_ms": round(elapsed, 4),
                "client_statements": counts["n"],
                "tasks": len(result.tasks),
            }
        )
    plan = results["confirm"]
    assert plan.state == "active"
    with Session(db[0]) as s, s.begin():
        stored = s.execute(
            text(
                "SELECT octet_length(inputs::text),octet_length(scheduler_config::text),octet_length(backlog_reasons::text) FROM lockin.plan_versions WHERE id=:p"
            ),
            {"p": plan.id},
        ).one()
    assert stored[0] <= MAX_INPUT_BYTES
    _record(
        {
            "name": "snapshot_bytes",
            "inputs": stored[0],
            "scheduler_config": stored[1],
            "backlog_reasons": stored[2],
        }
    )


def test_planning_migration_cycle_preserves_revision_and_operations(planning_db):
    # Disposable owned database only; it is the last test in this module.
    db = planning_db
    enrollment = _setup(db)
    evidence, _ = _observe(db)
    _call(
        db,
        revision_engine.initialize_revision_schedule,
        evidence.skill_id,
        evidence.id,
        command_id=uuid4(),
    )
    _confirm(db, _candidate(db, enrollment))

    def facts():
        with Session(db[0]) as s, s.begin():
            return s.execute(
                text(
                    "SELECT (SELECT count(*) FROM lockin.revision_states),(SELECT count(*) FROM lockin.revision_history),(SELECT count(*) FROM lockin.idempotency_keys),(SELECT count(*) FROM lockin.outbox),(SELECT count(*) FROM lockin.evidence_events),(SELECT availability_revision FROM lockin.profiles WHERE user_id=:u)"
                ),
                {"u": db[2]},
            ).one()

    before = facts()
    cfg = db[1].alembic()
    alembic_command.downgrade(cfg, "0014")
    with Session(db[0]) as s, s.begin():
        version = s.scalar(text("SELECT version_num FROM lockin.alembic_version"))
        assert version == "0014"
        assert s.scalar(text("SELECT to_regclass('lockin.plan_versions')")) is None
        assert s.scalar(
            text("SELECT count(*) FROM pg_extension WHERE extname='vector'")
        )
    alembic_command.upgrade(cfg, "head")
    with Session(db[0]) as s, s.begin():
        version = s.scalar(text("SELECT version_num FROM lockin.alembic_version"))
        assert version == "0018"
    assert facts() == before
