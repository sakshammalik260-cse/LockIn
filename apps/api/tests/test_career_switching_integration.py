"""FR-26, FR-03/04/13/14/16, NFR-01/03/04/06/08: isolated PostgreSQL handoff."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal
from inspect import unwrap
from pathlib import Path
from threading import Barrier, Event
from time import perf_counter
from uuid import uuid4

import pytest
from alembic import command as alembic
from sqlalchemy import event, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from lockin_api.application.workflows import (
    assessment_engine,
    evidence_mastery,
    revision_engine,
)
from lockin_api.application.workflows import career_switching as switch
from lockin_api.application.workflows import planning_engine as plans
from lockin_api.application.workflows import student_learning as learning
from lockin_api.application.workflows.content_governance import retire_content
from lockin_api.career import service as career
from lockin_api.career import switch_service
from lockin_api.career.switching import LIFETIME, SwitchError, SwitchRequest
from lockin_api.catalog import graph, roles
from lockin_api.catalog.models import GraphVersion
from lockin_api.operations import service as ops
from lockin_api.planning import service as planning
from lockin_api.planning.contracts import PlanningError

from .test_assessment_integration import _student
from .test_governance_integration import _publish, _quiz
from .test_mastery_integration import _answer, _attempt
from .test_planning_integration import (
    _call,
    _candidate,
    _confirm,
    _enroll,
    _now,
    _setup,
    planning_world,
)
from .test_revision_integration import _week
from .test_student_learning_integration import _capture

pytestmark = pytest.mark.integration


def _role(session, graph_id, title, requirements):
    role = roles.create_role(session, slug="switch-" + uuid4().hex, title=title)
    draft = roles.create_role_draft(session, role.id, graph_id)
    draft = roles.replace_role_requirements(
        session, draft.id, requirements, expected_revision=draft.revision
    )
    return roles.publish_role_version(
        session, draft.id, expected_revision=draft.revision, expected_current_id=None
    )


@pytest.fixture(scope="module")
def world():
    fixture = unwrap(planning_world)()
    try:
        db = next(fixture)
        with Session(db[0]) as session, session.begin():
            a, b, c = db[8]
            d, e, f = (
                graph.create_skill(session, "switch-" + uuid4().hex, "Synthetic skill")
                for _ in range(3)
            )
            number = session.scalar(
                select(GraphVersion.version)
                .order_by(GraphVersion.version.desc())
                .limit(1)
            )
            new_graph = graph.create_draft(session, number + 1)
            graph.mutate(session, new_graph, [(a, b), (b, d), (e, f)])
            graph.publish(session, new_graph)

            def req(skill, semester, mandatory=True, target="0.8"):
                return roles.Requirement(
                    skill, Decimal(1), Decimal(target), semester, 60, mandatory
                )

            ai = _role(
                session,
                new_graph,
                "AI/ML Engineering",
                (
                    req(a, 1),
                    req(b, 2, target="0.6"),
                    req(d, 3),
                    req(c, 4, False),
                    req(e, 5, False),
                    req(f, 8, False),
                ),
            )
            data = _role(
                session,
                db[3].graph_id,
                "Data Science",
                (req(a, 1), req(b, 2), req(c, 3)),
            )
            full = _role(
                session,
                db[3].graph_id,
                "Full-Stack Development",
                (req(a, 1), req(b, 2), req(d, 3)),
            )
        yield db, ai, data, full, (d, e, f)
    finally:
        fixture.close()


@pytest.fixture
def db(world):
    original = world[0]
    with Session(original[0]) as session, session.begin():
        user = _student(session)
    return (*original[:2], user, *original[3:])


@contextmanager
def _scope(db, capture=None, user=None):
    with (
        Session(db[0]) as s,
        s.begin(),
        learning.synthetic_student_scope(s, user or db[2], capture=capture) as scope,
    ):
        yield s, scope


def _request(db, current, target, optional=()):
    return SwitchRequest(
        enrollment_id=current.id,
        expected_revision=current.revision,
        current_role_version_id=current.role_version_id,
        current_graph_version_id=current.graph_version_id,
        target_role_version_id=target.id,
        target_graph_version_id=target.graph_id,
        selected_optional_skill_ids=optional,
        model_id=db[9].id,
    )


def _preview(db, current, target, optional=(), key=None):
    request = _request(db, current, target, optional)
    with _scope(db, _capture(db[0], target.id, optional)) as (_, scope):
        return switch.preview_switch(scope, request, key=key or uuid4().hex)


def _consume(db, preview, *, key=None, capture=None, user=None):
    request = preview.inputs.request
    if capture is None:
        capture = _capture(
            db[0], request.target_role_version_id, request.selected_optional_skill_ids
        )
    with _scope(db, capture, user) as (_, scope):
        return switch.confirm_switch(
            scope,
            preview.id,
            expected_active_plan_id=preview.inputs.active_plan_id,
            key=key or uuid4().hex,
        )


def _counts(db):
    with Session(db[0]) as session, session.begin():
        return session.execute(
            text("""
            SELECT (SELECT count(*) FROM lockin.enrollments WHERE user_id=:u AND status IN ('active','paused')),
                (SELECT count(*) FROM lockin.enrollments WHERE user_id=:u),
                (SELECT count(*) FROM lockin.plan_versions WHERE user_id=:u AND state='active'),
                (SELECT count(*) FROM lockin.switch_previews WHERE user_id=:u AND confirmed_at IS NOT NULL),
                (SELECT count(*) FROM lockin.outbox WHERE user_id=:u),
                (SELECT count(*) FROM lockin.idempotency_keys WHERE user_id=:u)
        """),
            {"u": db[2]},
        ).one()


def _history(db):
    with Session(db[0]) as session, session.begin():
        return {
            table: session.scalar(
                text(
                    f"SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)) FROM lockin.{table} t WHERE user_id=:u"
                ),
                {"u": db[2]},
            )
            for table in (
                "lesson_progress",
                "attempts",
                "evidence_events",
                "skill_estimates",
                "revision_states",
                "revision_history",
                "weekly_reports",
                "plan_tasks",
            )
        }


def test_switch_software_to_ai_ml(db, world):
    a, b, c = db[8]
    d, e, f = world[4]
    current = _enroll(db, optional=(c,))
    key = uuid4().hex
    preview = _preview(db, current, world[1], (f, c), key)
    assert _preview(db, current, world[1], (c, f), key) == preview
    assert preview.expires_at - preview.created_at == LIFETIME
    assert _call(db, switch.get_switch_preview, preview.id) == preview
    rows = {r.skill_id: r for r in preview.analysis.skills}
    assert rows[a].change == rows[b].change == "shared"
    assert rows[b].target_changed and rows[c].mandatory is False
    assert rows[d].additional_prerequisite is False and rows[e].additional_prerequisite
    assert rows[f].change == "added" and not rows[f].mandatory
    assert all(row.outcome == "unknown" and row.gap is None for row in rows.values())
    assert preview.analysis.effort_minutes.total == 360
    assert preview.analysis.effort_minutes.unknown == 360
    assert preview.analysis.effort_minutes.optional == 180
    assert len(preview.analysis.roadmap.semesters) == 8
    assert set(preview.analysis.roadmap.coverage.skills_without_resources) == set(rows)
    assert _call(db, learning.get_enrollment, current.id) == current
    result = _consume(db, preview)
    new = _call(db, learning.get_enrollment, result.enrollment_id)
    assert new.status == "active" and new.selected_optional_skill_ids == tuple(
        sorted((f, c))
    )
    assert new.graph_version_id == world[1].graph_id
    old = _call(db, learning.get_enrollment, current.id)
    assert old.status == "discontinued" and old.completed_at is None
    assert (
        old.input_fingerprint == current.input_fingerprint
        and old.revision == current.revision + 1
    )
    assert _counts(db)[:4] == (1, 2, 0, 1)


def test_switch_software_to_data_science(db, world):
    current = _enroll(db)
    with pytest.raises(SwitchError, match="same_career"):
        _preview(db, current, db[3])
    preview = _preview(db, current, world[2])
    assert preview.analysis.roadmap.coverage.resource_version_count
    assert {r.skill_id for r in preview.analysis.skills if r.change == "added"} == {
        db[8][2]
    }
    assert _consume(db, preview).enrollment_id != current.id


def test_switch_data_science_to_full_stack(db, world):
    with _scope(db, _capture(db[0], world[2].id)) as (_, scope):
        current = learning.enroll_student(scope, key=uuid4().hex)
    preview = _preview(db, current, world[3])
    assert {r.skill_id for r in preview.analysis.skills if r.change == "removed"} == {
        db[8][2]
    }
    assert {r.skill_id for r in preview.analysis.skills if r.change == "added"} == {
        world[4][0]
    }
    assert _consume(db, preview).enrollment_id != current.id


def test_switch_preserves_all_history_and_requires_new_plan_confirmation(db, world):
    current = _setup(db)
    graded = _attempt(db[:10])
    evidence = graded.admission.evidence
    _call(
        db,
        revision_engine.initialize_revision_schedule,
        evidence.skill_id,
        evidence.id,
        command_id=uuid4(),
    )
    now = _now(db)
    _call(
        db,
        revision_engine.generate_weekly_report,
        _week(db, now),
        now,
        command_id=uuid4(),
    )
    with (
        Session(db[0]) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, db[2], content_version_ids=(db[10][db[8][0]],)
        ) as scope,
    ):
        learning.start_learning_activity(scope, db[10][db[8][0]], key=uuid4().hex)
    active = _confirm(db, _candidate(db, current))
    _call(db, plans.set_task_status, active.tasks[0].id, "done", command_id=uuid4())
    stale = _candidate(db, current)
    before = _history(db)
    assert all(before.values())
    preview = _preview(db, current, world[1])
    observed = next(
        r for r in preview.analysis.skills if r.skill_id == evidence.skill_id
    )
    assert observed.outcome == "meets_target" and observed.revision_relevant
    assert _call(db, plans.get_active_plan).id == active.id
    result = _consume(db, preview)
    assert _history(db) == before
    assert _call(db, plans.get_plan, active.id).state == "superseded"
    assert _call(db, plans.get_active_plan) is None
    with pytest.raises(PlanningError, match="stale_candidate|enrollment_invalid"):
        _confirm(db, stale)
    new = _call(db, learning.get_enrollment, result.enrollment_id)
    replacement = _candidate(db, new)
    assert _call(db, plans.get_active_plan) is None
    assert _confirm(db, replacement).enrollment_id == new.id


def test_switch_replay_and_consumption(db, world):
    preview = _preview(db, _enroll(db), world[1])
    key = uuid4().hex
    result = _consume(db, preview, key=key)
    counts = _counts(db)
    saved = _call(db, switch.get_switch_preview, preview.id)
    assert saved.created_at <= saved.confirmed_at < saved.expires_at
    with Session(db[0]) as s, s.begin():
        events = s.execute(
            text(
                "SELECT event_type,aggregate_id,payload->>'operation_id' FROM lockin.outbox WHERE user_id=:u AND aggregate_id=:id"
            ),
            {"u": db[2], "id": result.enrollment_id},
        ).all()
        assert set(events) == {
            (
                "learning.enrollment.created",
                result.enrollment_id,
                str(result.enrollment_id),
            ),
            ("career.switch.confirmed", result.enrollment_id, str(preview.id)),
        }
    replay = _call(
        db, switch.confirm_switch, preview.id, expected_active_plan_id=None, key=key
    )
    assert replay.replayed and replay.enrollment_id == result.enrollment_id
    assert _counts(db) == counts
    with pytest.raises(SwitchError, match="preview_consumed"):
        _consume(db, preview)
    with pytest.raises(learning.LearningError, match="idempotency_conflict"):
        _call(
            db,
            switch.confirm_switch,
            preview.id,
            expected_active_plan_id=uuid4(),
            key=key,
        )
    assert _counts(db) == counts


def test_switch_cross_student(db, world):
    preview = _preview(db, _enroll(db), world[1])
    with Session(db[0]) as s, s.begin():
        other = _student(s)
    with pytest.raises(SwitchError, match="preview_unavailable"):
        _call(db, switch.get_switch_preview, preview.id, user=other)
    with pytest.raises(SwitchError, match="preview_unavailable"):
        _consume(db, preview, user=other)
    assert _counts(db)[:4] == (1, 1, 0, 0)


def test_switch_inactive_and_revision_change(db, world):
    current = _enroll(db)
    preview = _preview(db, current, world[1])
    paused = _call(
        db, learning.pause_enrollment, current.id, expected_revision=1, key=uuid4().hex
    )
    with pytest.raises(SwitchError, match="enrollment_inactive"):
        _preview(db, paused, world[1])
    with pytest.raises(SwitchError, match="enrollment_inactive"):
        _consume(db, preview)
    _call(
        db, learning.resume_enrollment, current.id, expected_revision=2, key=uuid4().hex
    )
    with pytest.raises(SwitchError, match="enrollment_revision_changed"):
        _consume(db, preview)
    assert _counts(db)[:4] == (1, 1, 0, 0)


def test_switch_stale_plan(db, world):
    current = _setup(db)
    preview = _preview(db, current, world[1])
    active = _confirm(db, _candidate(db, current))
    with pytest.raises(SwitchError, match="plan_changed"):
        _consume(db, preview)
    assert _call(db, plans.get_active_plan).id == active.id


def test_switch_stale_mastery(db, world):
    preview = _preview(db, _enroll(db), world[1])
    _attempt(db[:10])
    before = _history(db)
    with pytest.raises(SwitchError, match="observations_changed"):
        _consume(db, preview)
    assert _history(db) == before and _counts(db)[:4] == (1, 1, 0, 0)


def test_switch_stale_content(db, world):
    current = _enroll(db)
    target = world[1]
    preview = _preview(db, current, target)
    capture = _capture(db[0], target.id)
    with Session(db[0]) as s, s.begin():
        published = _publish(s, _quiz(s, db[6], target.graph_id, db[8][0]), db[7])
    with pytest.raises(SwitchError, match="catalog_changed"):
        _consume(db, preview, capture=capture)
    updated = _preview(db, current, target)
    assert published.id in {
        r.version_id
        for skill in updated.analysis.roadmap.skills
        for r in skill.resources
    }
    with Session(db[0]) as s, s.begin():
        retire_content(s, published.id, expected_revision=published.revision)
    with pytest.raises(SwitchError, match="catalog_changed"):
        _consume(db, updated)
    assert _counts(db)[:4] == (1, 1, 0, 0)


def test_switch_stale_target_and_selection(db, world):
    current = _enroll(db)
    target = world[1]
    preview = _preview(db, current, target)
    with pytest.raises(SwitchError, match="selection_changed"):
        _consume(db, preview, capture=_capture(db[0], target.id, (db[8][2],)))
    with pytest.raises(SwitchError, match="target_changed"):
        _consume(db, preview, capture=_capture(db[0], world[2].id))
    with Session(db[0]) as s, s.begin():
        version = _role(s, target.graph_id, "Synthetic retirement", target.requirements)
    old = _preview(db, current, version)
    capture = _capture(db[0], version.id)
    with Session(db[0]) as s, s.begin():
        roles.retire_role_version(s, version.id, expected_revision=version.revision)
    with pytest.raises(SwitchError, match="target_unavailable"):
        _consume(db, old, capture=capture)
    assert _counts(db)[:4] == (1, 1, 0, 0)


@pytest.mark.parametrize("delta", [-1, 0, 1], ids=["before", "at", "after"])
def test_switch_expiry(db, world, monkeypatch, delta):
    preview = _preview(db, _enroll(db), world[1])
    monkeypatch.setattr(
        planning,
        "clock",
        lambda session: preview.expires_at + timedelta(microseconds=delta),
    )
    if delta < 0:
        _consume(db, preview)
        assert _counts(db)[:4] == (1, 2, 0, 1)
    else:
        with pytest.raises(SwitchError, match="preview_expired"):
            _consume(db, preview)
        assert _counts(db)[:4] == (1, 1, 0, 0)


def test_switch_expiry_during_processing(db, world, monkeypatch):
    current = _setup(db)
    active = _confirm(db, _candidate(db, current))
    preview = _preview(db, current, world[1])
    before = _counts(db)

    def expire(*args):
        switch.require_unexpired(preview.expires_at, preview.expires_at)

    monkeypatch.setattr(switch_service, "consume", expire)
    with pytest.raises(SwitchError, match="preview_expired"):
        _consume(db, preview)
    assert _counts(db) == before
    assert _call(db, plans.get_active_plan).id == active.id
    assert _call(db, learning.get_enrollment, current.id) == current


@pytest.mark.parametrize("step", ["transition", "insert", "plan", "consume", "outbox"])
def test_switch_rollback(db, world, monkeypatch, step):
    current = _setup(db)
    active = _confirm(db, _candidate(db, current))
    preview = _preview(db, current, world[1])
    before = _counts(db)
    history = _history(db)
    key = uuid4().hex
    owner, name = {
        "transition": (career, "_transition"),
        "insert": (career, "_insert_enrollment"),
        "plan": (planning, "supersede_for_career_switch"),
        "consume": (switch_service, "consume"),
        "outbox": (ops, "append_outbox_event"),
    }[step]
    original = getattr(owner, name)

    def fail(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("injected failure")

    with monkeypatch.context() as patch:
        patch.setattr(owner, name, fail)
        with _scope(db, _capture(db[0], world[1].id)) as (_, scope):
            with pytest.raises(RuntimeError, match="injected failure"):
                switch.confirm_switch(
                    scope, preview.id, expected_active_plan_id=active.id, key=key
                )
            assert switch.get_switch_preview(scope, preview.id).confirmed_at is None
            assert learning.get_enrollment(scope, current.id) == current
            assert plans.get_active_plan(scope).id == active.id
    assert _counts(db) == before and _history(db) == history
    assert _consume(db, preview, key=key).enrollment_id != current.id


def test_switch_caller_rollback(db, world):
    current = _enroll(db)
    preview = _preview(db, current, world[1])
    before = _counts(db)
    with (
        pytest.raises(RuntimeError, match="abort"),
        _scope(db, _capture(db[0], world[1].id)) as (_, scope),
    ):
        switch.confirm_switch(
            scope, preview.id, expected_active_plan_id=None, key=uuid4().hex
        )
        raise RuntimeError("abort")
    assert _counts(db) == before
    assert _call(db, switch.get_switch_preview, preview.id).confirmed_at is None


def _race(first, second):
    barrier = Barrier(2, timeout=5)

    def run(operation):
        barrier.wait()
        try:
            return operation()
        except (SwitchError, PlanningError, learning.LearningError) as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as executor:
        return list(executor.map(run, (first, second)))


@pytest.mark.parametrize("kind", ["same", "different", "replay"])
def test_switch_concurrent_confirmations(db, world, kind):
    current = _enroll(db)
    first = _preview(db, current, world[1])
    second = _preview(db, current, world[2]) if kind == "different" else first
    key = uuid4().hex
    results = _race(
        lambda: _consume(db, first, key=key),
        lambda: _consume(db, second, key=key if kind == "replay" else None),
    )
    assert _counts(db)[:4] == (1, 2, 0, 1)
    winners = [r for r in results if isinstance(r, switch.Confirmation)]
    assert len([r for r in winners if not r.replayed]) == 1
    if kind == "replay":
        assert (
            len(winners) == 2 and winners[0].enrollment_id == winners[1].enrollment_id
        )
    else:
        assert len(winners) == 1
        assert (
            "preview_consumed" if kind == "same" else "enrollment_inactive"
        ) in results


@pytest.mark.parametrize("writer", ["pause", "resume", "mastery", "plan"])
def test_switch_concurrent_writers(db, world, writer):
    current = _setup(db)
    draft = _candidate(db, current)
    preview = _preview(db, current, world[1])

    def change():
        if writer == "pause":
            return _call(
                db,
                learning.pause_enrollment,
                current.id,
                expected_revision=1,
                key=uuid4().hex,
            )
        if writer == "plan":
            return _confirm(db, draft)
        with _scope(db) as (_, scope):
            paused = learning.pause_enrollment(
                scope, current.id, expected_revision=1, key=uuid4().hex
            )
            return learning.resume_enrollment(
                scope, current.id, expected_revision=paused.revision, key=uuid4().hex
            )

    capture = _capture(db[0], world[1].id)
    if writer == "mastery":
        ready = Event()

        def mark_waiting(conn, cursor, statement, *args):
            if (
                "app_users WHERE id=ANY" in statement
                and "FOR NO KEY UPDATE" in statement
            ):
                ready.set()

        with ThreadPoolExecutor(1) as pool:
            with (
                Session(db[0]) as s,
                s.begin(),
                learning.synthetic_student_scope(
                    s, db[2], content_version_ids=(db[4].id,)
                ) as scope,
            ):
                attempt = assessment_engine.start_assessment(
                    scope, db[4].id, mode="independent", key=uuid4().hex
                )
                other = evidence_mastery.submit_grade_and_record_evidence(
                    scope,
                    attempt.id,
                    db[9].id,
                    answers=_answer(),
                    expected_attempt_revision=attempt.revision,
                    key=uuid4().hex,
                )
                event.listen(db[0], "before_cursor_execute", mark_waiting)
                try:
                    future = pool.submit(_consume, db, preview, capture=capture)
                    assert ready.wait(5)
                finally:
                    event.remove(db[0], "before_cursor_execute", mark_waiting)
            with pytest.raises(SwitchError, match="observations_changed"):
                future.result(timeout=10)
        assert other.admission.evidence is not None
        assert _counts(db)[:4] == (1, 1, 0, 0)
        return
    outcome, other = _race(lambda: _consume(db, preview, capture=capture), change)
    counts = _counts(db)
    assert counts[0] == 1
    if isinstance(outcome, switch.Confirmation):
        assert counts[1:4] == (2, 0, 1)
        if writer in {"pause", "resume"}:
            assert other == "stale_revision"
        if writer == "plan":
            assert other == "enrollment_invalid"
    else:
        assert (
            outcome
            == {
                "pause": "enrollment_inactive",
                "resume": "enrollment_revision_changed",
                "plan": "plan_changed",
            }[writer]
        )
        assert counts[1:4] == (1, int(writer == "plan"), 0)


def test_switch_concurrent_catalog_retirement(db, world):
    current = _enroll(db)
    with Session(db[0]) as s, s.begin():
        target = _role(s, world[1].graph_id, "Synthetic target", world[1].requirements)
    preview = _preview(db, current, target)
    capture = _capture(db[0], target.id)

    def retire():
        with Session(db[0]) as s, s.begin():
            return roles.retire_role_version(
                s, target.id, expected_revision=target.revision
            )

    outcome, other = _race(lambda: _consume(db, preview, capture=capture), retire)
    assert other.state == "retired"
    assert _counts(db)[:4] == (
        (1, 2, 0, 1) if isinstance(outcome, switch.Confirmation) else (1, 1, 0, 0)
    )
    if isinstance(outcome, str):
        assert outcome == "target_unavailable"


def test_switch_db_guards_and_permissions(db, world):
    preview = _preview(db, _enroll(db), world[1])
    with Session(db[0]) as s, s.begin():
        assert s.scalar(
            text(
                "SELECT relrowsecurity AND NOT relforcerowsecurity FROM pg_class WHERE oid='lockin.switch_previews'::regclass"
            )
        )
        assert (
            s.scalar(
                text(
                    "SELECT count(*) FROM pg_policies WHERE schemaname='lockin' AND tablename='switch_previews'"
                )
            )
            == 0
        )
        assert not s.scalar(
            text(
                "SELECT has_any_column_privilege('lockin_app','lockin.switch_previews','SELECT,INSERT,UPDATE,REFERENCES')"
            )
        )
        assert not s.scalar(
            text(
                "SELECT has_function_privilege('lockin_app','lockin.guard_switch_preview()','EXECUTE')"
            )
        )
        for sql in (
            "UPDATE lockin.switch_previews SET expires_at=now() WHERE id=:id",
            "UPDATE lockin.switch_previews SET result='{}' WHERE id=:id",
            "DELETE FROM lockin.switch_previews WHERE id=:id",
            "TRUNCATE lockin.switch_previews",
        ):
            with (
                pytest.raises(DBAPIError, match="switch preview immutable"),
                s.begin_nested(),
            ):
                s.execute(text(sql), {"id": preview.id})
    _consume(db, preview)
    with (
        Session(db[0]) as s,
        s.begin(),
        pytest.raises(DBAPIError, match="switch preview immutable"),
        s.begin_nested(),
    ):
        s.execute(
            text("UPDATE lockin.switch_previews SET confirmed_at=NULL WHERE id=:id"),
            {"id": preview.id},
        )


def test_switch_measured_preview_and_confirm(db, world):
    current = _setup(db)
    _confirm(db, _candidate(db, current))
    target = world[2]
    measurements = {}
    statements = []

    def count(conn, cursor, statement, *args):
        statements.append(statement.lstrip().split(maxsplit=1)[0].upper())

    event.listen(db[0], "before_cursor_execute", count)
    try:
        start = perf_counter()
        preview = _preview(db, current, target)
        measurements["preview_ms"] = (perf_counter() - start) * 1000
        measurements["preview_statements"] = len(statements)
        measurements["preview_reads"] = statements.count("SELECT") + statements.count(
            "WITH"
        )
        statements.clear()
        start = perf_counter()
        _consume(db, preview)
        measurements["confirm_ms"] = (perf_counter() - start) * 1000
        measurements["confirm_statements"] = len(statements)
        measurements["confirm_reads"] = statements.count("SELECT") + statements.count(
            "WITH"
        )
    finally:
        event.remove(db[0], "before_cursor_execute", count)
    with Session(db[0]) as s, s.begin():
        measurements["bytes"] = s.scalar(
            text(
                "SELECT octet_length(result::text) FROM lockin.switch_previews WHERE id=:id"
            ),
            {"id": preview.id},
        )
    Path("reports/task0057B-benchmarks.json").write_text(
        json.dumps(measurements, indent=2) + "\n", encoding="utf-8"
    )
    print("FR-26 measured", measurements)
    assert 0 < measurements["bytes"] <= 33554432


def test_switch_migration_cycle(db, world):
    current = _setup(db)
    active = _confirm(db, _candidate(db, current))
    preview = _preview(db, current, world[1])
    cfg = db[1].alembic()
    alembic.downgrade(cfg, "0015")
    with Session(db[0]) as s, s.begin():
        assert s.scalar(text("SELECT to_regclass('lockin.switch_previews')")) is None
        assert (
            s.scalar(text("SELECT version_num FROM lockin.alembic_version")) == "0015"
        )
    alembic.upgrade(cfg, "head")
    alembic.check(cfg)
    assert _call(db, plans.get_active_plan).id == active.id
    assert _call(db, learning.get_enrollment, current.id) == current
    with pytest.raises(SwitchError, match="preview_unavailable"):
        _call(db, switch.get_switch_preview, preview.id)
