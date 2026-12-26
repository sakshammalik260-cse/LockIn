"""FR-04/FR-25, FR-03/13/16/26, NFR-01/03/04/06: isolated PostgreSQL curriculum tests.

Synthetic institutions, subjects and students only.
"""

import json
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from inspect import unwrap
from pathlib import Path
from threading import Barrier
from time import perf_counter
from uuid import uuid4

import pytest
from alembic import command as alembic
from sqlalchemy import event, insert, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from lockin_api.application.workflows import curriculum_alignment as alignment
from lockin_api.application.workflows import curriculum_subjects as subjects
from lockin_api.application.workflows import planning_engine as plans
from lockin_api.application.workflows import student_learning as learning
from lockin_api.application.workflows.curriculum_alignment import (
    AlignmentError,
    AlignmentRequest,
)
from lockin_api.authorization.service import load_synthetic_actor
from lockin_api.campus import curriculum
from lockin_api.campus import service as campus
from lockin_api.campus.curriculum import SubjectInput
from lockin_api.campus.service import CampusError
from lockin_api.catalog import roles
from lockin_api.catalog.roadmap import build_roadmap
from lockin_api.db.provision import admin_connection, provision_database
from lockin_api.identity.models import UserRole
from lockin_api.identity.service import transition_account

from .test_assessment_integration import _student
from .test_career_switching_integration import (
    _consume,
    _preview,
    _role,
    _scope,
)
from .test_career_switching_integration import db as switch_db
from .test_career_switching_integration import world as switch_world
from .test_mastery_integration import _attempt
from .test_planning_integration import _call, _candidate, _confirm, _now, _setup
from .test_student_learning_integration import _capture

pytestmark = pytest.mark.integration
TABLES = ("curriculum_subjects", "subject_skills")
GUARDS = (
    "guard_curriculum_subject()",
    "guard_subject_skill()",
    "check_curriculum_subject()",
)


@pytest.fixture(scope="module")
def world():
    fixture = unwrap(switch_world)()
    try:
        yield next(fixture)
    finally:
        fixture.close()


@pytest.fixture
def db(world):
    return unwrap(switch_db)(world)


def _subject(skills=(), title="Synthetic subject", term=1):
    return SubjectInput(title=title, term=term, skill_ids=tuple(skills))


@contextmanager
def _acting(db, user=None):
    with Session(db[0]) as session, session.begin():
        yield session, load_synthetic_actor(session, user or db[2])


def _create(db, skills=(), *, user=None, key=None, institution=None, **kwargs):
    with _acting(db, user) as (session, actor):
        return subjects.create_subject(
            session,
            actor,
            _subject(skills, **kwargs),
            key=key or uuid4().hex,
            institution_id=institution,
        )


def _revise(db, subject, skills=(), *, expected=None, user=None, key=None, **kwargs):
    with _acting(db, user) as (session, actor):
        return subjects.revise_subject(
            session,
            actor,
            subject.lineage_id,
            _subject(skills, **kwargs),
            expected_version=subject.version if expected is None else expected,
            key=key or uuid4().hex,
        )


def _get(db, version_id, user=None):
    with _acting(db, user) as (session, actor):
        return subjects.get_subject(session, actor, version_id)


def _history(db, subject, user=None, **kwargs):
    with _acting(db, user) as (session, actor):
        return subjects.list_subject_versions(
            session, actor, subject.lineage_id, **kwargs
        )


def _align(db, role, selected, optional=(), *, user=None, **changes):
    request = AlignmentRequest(
        **{
            "subject_version_ids": tuple(s.id for s in selected),
            "role_version_id": role.id,
            "graph_version_id": role.graph_id,
            "selected_optional_skill_ids": tuple(optional),
            "model_id": db[9].id,
            **changes,
        }
    )
    with _scope(db, _capture(db[0], role.id, optional), user) as (_, scope):
        return alignment.align_curriculum(scope, request)


def _new_student(db):
    with Session(db[0]) as session, session.begin():
        return _student(session)


def _institution(db):
    with Session(db[0]) as session, session.begin():
        return campus.create_institution(
            session, name="Synthetic institution", slug="synthetic-" + uuid4().hex
        )


def _member(db, institution, role="coordinator", user=None, activate=True):
    user = user or _new_student(db)
    with Session(db[0]) as session, session.begin():
        record = campus.create_pending_membership(
            session,
            institution_id=institution.id,
            user_id=user,
            cohort="synthetic",
            membership_role=role,
        )
        if activate:
            record = campus.activate_membership(
                session, record.id, expected_version=record.version
            )
    return user, record


def _campus(db, function, record):
    with Session(db[0]) as session, session.begin():
        return function(session, record.id, expected_version=record.version)


def _rows(db, sql, **parameters):
    with Session(db[0]) as session, session.begin():
        return session.execute(text(sql), parameters).all()


def _count(db, user=None):
    return _rows(
        db,
        "SELECT count(*) FROM lockin.curriculum_subjects WHERE user_id=:u",
        u=user or db[2],
    )[0][0]


def _student_state(db):
    """Every row the comparison must never touch, plus operational residue."""
    tables = (
        "enrollments",
        "lesson_progress",
        "attempts",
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
        "outbox",
        "idempotency_keys",
    )
    return {
        table: _rows(
            db,
            f"SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)) FROM lockin.{table} t WHERE user_id=:u",
            u=db[2],
        )[0][0]
        for table in tables
    }


def _race(*operations):
    barrier = Barrier(len(operations), timeout=5)

    def run(operation):
        barrier.wait()
        try:
            return operation()
        except (CampusError, AlignmentError, learning.LearningError) as error:
            return str(error)

    with ThreadPoolExecutor(max_workers=len(operations)) as pool:
        return list(pool.map(run, operations))


# ------------------------------------------------------------- acceptance journeys


def test_curriculum_software_engineering_journey(db):
    a, b, c = db[8]
    first = _create(db, (a,), title="Programming", term=1)
    second = _create(db, (b, a), title="Data structures", term=2)
    empty = _create(db, (), title="Communication", term=1)
    result = _align(db, db[3], (first, second, empty))
    rows = {s.skill_id: s for s in result.skills}
    # One skill in two subjects appears once and is counted once.
    assert rows[a].subject_version_ids == tuple(sorted((first.id, second.id)))
    assert rows[b].subject_version_ids == (second.id,)
    assert result.coverage.mandatory_mapped == result.coverage.mandatory_total == 2
    assert result.coverage.optional_total == 0 and not result.outside_requirements
    assert all(
        s.outcome == "unknown" and s.probability is None and s.gap is None
        for s in result.skills
    )
    assert {s.version_id: s.mapped_skill_count for s in result.subjects} == {
        first.id: 1,
        second.id: 2,
        empty.id: 0,
    }
    assert len(result.roadmap.semesters) == 8
    assert (result.roadmap.role_version_id, result.roadmap.graph_version_id) == (
        db[3].id,
        db[3].graph_id,
    )
    # An unselected optional requirement is not reported as unrelated to the career.
    extra = _create(db, (c,))
    outside = _align(db, db[3], (extra,)).outside_requirements
    assert [(o.skill_id, o.unselected_optional) for o in outside] == [(c, True)]


def test_curriculum_ai_ml_journey_optional_and_prerequisites(db, world):
    a, b, c = db[8]
    d, e, f = world[4]
    selected = (_create(db, (a, c)), _create(db, (b, f)))
    result = _align(db, world[1], selected, (f, c))
    rows = {s.skill_id: s for s in result.skills}
    assert set(rows) == {a, b, c, d, e, f}
    assert rows[e].additional_prerequisite and not rows[e].mapped
    assert not rows[d].mapped and not rows[d].additional_prerequisite
    assert (result.coverage.mandatory_mapped, result.coverage.mandatory_total) == (2, 3)
    assert (result.coverage.optional_mapped, result.coverage.optional_total) == (2, 3)
    assert not rows[a].has_eligible_content
    assert set(result.roadmap.coverage.skills_without_resources) == set(rows)


def test_curriculum_data_science_with_missing_requirements(db, world):
    d = world[4][0]
    result = _align(db, world[2], (_create(db, (d,)),))
    assert result.coverage.mandatory_mapped == 0
    assert result.coverage.mandatory_total == 3
    assert [
        (o.skill_id, o.unselected_optional) for o in result.outside_requirements
    ] == [(d, False)]
    assert result.roadmap.effort.total_minutes == 180
    assert any(s.has_eligible_content for s in result.skills)


@pytest.mark.parametrize("correct", [True, False], ids=["sufficient", "insufficient"])
def test_curriculum_observed_mastery_is_separate_from_mapping(db, world, correct):
    evidence = _attempt(db[:10], correct=correct).admission.evidence
    other = next(s for s in db[8] if s != evidence.skill_id)
    # The synthetic AI/ML role sets a 0.6 target for this skill.
    outcome = "meets_target" if correct else "below_target"
    for selected, mapped in (
        (_create(db, (evidence.skill_id,)), True),
        (_create(db, (other,)), False),
    ):
        row = next(
            s
            for s in _align(db, world[1], (selected,)).skills
            if s.skill_id == evidence.skill_id
        )
        assert row.mapped is mapped and row.outcome == outcome
        assert row.probability is not None
        assert row.next_action == ("none" if correct else "learn")
        assert bool(row.gap) is not correct


# --------------------------------------------------------- identity and history


def test_curriculum_identical_titles_and_exact_history(db):
    a, b, c = db[8]
    one = _create(db, (a,), title="Mathematics")
    two = _create(db, (b,), title="Mathematics")
    assert one.lineage_id == one.id != two.id == two.lineage_id
    assert one.version == two.version == 1
    revised = _revise(db, one, (b, c), title="Mathematics", term=3)
    assert (revised.lineage_id, revised.version) == (one.id, 2)
    assert revised.id != one.id and revised.created_at >= one.created_at
    assert _history(db, one) == (one, revised) and _history(db, two) == (two,)
    assert _history(db, one, after_version=1) == (revised,)
    assert _history(db, one, limit=1) == (one,)
    assert _get(db, one.id) == one

    old = _align(db, db[3], (one,))
    new = _align(db, db[3], (revised,))
    assert old.skills != new.skills
    assert old.mapping_fingerprint != new.mapping_fingerprint
    third = _revise(db, revised, ())
    assert third.skill_ids == ()
    # The earlier version is never replaced by the latest one.
    assert _align(db, db[3], (one,)) == old
    with pytest.raises(AlignmentError, match="subject_version_conflict"):
        _align(db, db[3], (one, revised))
    assert len(_align(db, db[3], (revised, two)).subjects) == 2


def test_curriculum_current_page_is_stable_and_ordered(db):
    created = sorted((_create(db) for _ in range(5)), key=lambda s: s.lineage_id)
    latest = _revise(db, created[2], (db[8][0],))
    seen, cursor = [], None
    while True:
        with _acting(db) as (session, actor):
            page = subjects.list_subjects(session, actor, cursor=cursor, limit=2)
        seen.extend(page.items)
        cursor = page.next_cursor
        if cursor is None:
            break
    assert seen == [*created[:2], latest, *created[3:]]
    with _acting(db) as (session, actor):
        for limit in (0, 101):
            with pytest.raises(CampusError, match="limit_invalid"):
                subjects.list_subjects(session, actor, limit=limit)


def test_curriculum_concurrent_revisions_and_stale_commands(db):
    a, b, _ = db[8]
    subject = _create(db)
    outcomes = _race(
        lambda: _revise(db, subject, (a,)), lambda: _revise(db, subject, (b,))
    )
    winner = next(o for o in outcomes if not isinstance(o, str))
    assert [o for o in outcomes if isinstance(o, str)] == ["stale_version"]
    assert _history(db, subject) == (subject, winner)
    with pytest.raises(CampusError, match="stale_version"):
        _revise(db, subject, (a, b))
    for expected in (0, True, 2147483648):
        with pytest.raises(CampusError, match="version_invalid"):
            _revise(db, subject, expected=expected)
    assert _history(db, subject) == (subject, winner)


def test_curriculum_idempotent_replay_and_conflict(db):
    a, b, _ = db[8]
    key = uuid4().hex
    outcomes = _race(
        lambda: _create(db, (a,), key=key), lambda: _create(db, (a,), key=key)
    )
    assert outcomes[0] == outcomes[1] == _create(db, (a,), key=key)
    assert _count(db) == 1
    with pytest.raises(CampusError, match="idempotency_conflict"):
        _create(db, (b,), key=key)
    revision = uuid4().hex
    second = _revise(db, outcomes[0], (b,), key=revision)
    assert _revise(db, outcomes[0], (b,), key=revision) == second
    third = _revise(db, second, ())
    # A replay returns the exact original version, not the newest.
    assert _revise(db, outcomes[0], (b,), key=revision) == second != third
    assert _count(db) == 3


# ------------------------------------------------------ sealing and transactions


def test_curriculum_versions_are_sealed_in_the_database(db):
    a, b, c = db[8]
    subject = _create(db, (a, b))
    empty = _create(db)
    with Session(db[0]) as session, session.begin():
        for match, sql in (
            (
                "subject mapping sealed",
                "INSERT INTO lockin.subject_skills VALUES(:s,:c)",
            ),
            (
                "subject mapping sealed",
                "INSERT INTO lockin.subject_skills VALUES(:e,:c)",
            ),
            (
                "subject mapping immutable",
                "UPDATE lockin.subject_skills SET skill_id=:c WHERE subject_id=:s AND skill_id=:a",
            ),
            (
                "subject mapping immutable",
                "DELETE FROM lockin.subject_skills WHERE subject_id=:s AND skill_id=:a",
            ),
            # Replacement that would preserve the count.
            (
                "subject mapping",
                "WITH gone AS (DELETE FROM lockin.subject_skills WHERE subject_id=:s AND skill_id=:a) INSERT INTO lockin.subject_skills VALUES(:s,:c)",
            ),
            ("subject mapping immutable", "TRUNCATE lockin.subject_skills"),
            (
                "curriculum subject immutable",
                "UPDATE lockin.curriculum_subjects SET skill_count=3 WHERE id=:s",
            ),
            (
                "curriculum subject immutable",
                "UPDATE lockin.curriculum_subjects SET title='x' WHERE id=:s",
            ),
            (
                "curriculum subject immutable",
                "DELETE FROM lockin.curriculum_subjects WHERE id=:e",
            ),
            (
                "immutable",
                "TRUNCATE lockin.curriculum_subjects CASCADE",
            ),
        ):
            with pytest.raises(DBAPIError, match=match), session.begin_nested():
                session.execute(
                    text(sql), {"s": subject.id, "e": empty.id, "a": a, "c": c}
                )
    assert _get(db, subject.id) == subject and _get(db, empty.id) == empty


@pytest.mark.parametrize("supplied", [0, 1, 3], ids=["none", "partial", "excess"])
def test_curriculum_incomplete_mapping_cannot_commit(db, supplied):
    subject = uuid4()
    with (
        pytest.raises(DBAPIError, match="subject mapping (incomplete|sealed)"),
        Session(db[0]) as session,
        session.begin(),
    ):
        session.execute(
            text(
                "INSERT INTO lockin.curriculum_subjects(id,user_id,title,term,skill_count) VALUES(:s,:u,'x',1,2)"
            ),
            {"s": subject, "u": db[2]},
        )
        for skill in db[8][:supplied]:
            session.execute(
                text("INSERT INTO lockin.subject_skills VALUES(:s,:k)"),
                {"s": subject, "k": skill},
            )
    assert _count(db) == 0


def test_curriculum_database_rejects_invalid_identity_owner_and_values(db):
    other = _new_student(db)
    mine = _create(db, (db[8][0],))
    institution = _institution(db)
    base = {
        "id": uuid4(),
        "lineage": None,
        "user": db[2],
        "institution": None,
        "title": "Synthetic",
        "term": 1,
        "version": 1,
        "count": 0,
    }
    successor = {"lineage": mine.id, "version": 2}
    with Session(db[0]) as session, session.begin():
        for match, change in (
            ("curriculum lineage invalid", {**successor, "user": other}),
            (
                "curriculum lineage invalid",
                {**successor, "user": None, "institution": institution.id},
            ),
            ("curriculum lineage invalid", {"lineage": uuid4(), "version": 2}),
            ("curriculum version invalid", {**successor, "version": 3}),
            ("root_identity", {"lineage": mine.id}),
            ("one_owner", {"institution": institution.id}),
            ("curriculum owner unavailable", {"user": None}),
            ("curriculum owner unavailable", {"user": uuid4()}),
            ("term_bounded", {"term": 0}),
            ("term_bounded", {"term": 9}),
            ('null value in column "term"', {"term": None}),
            ("title_bounded", {"title": "  "}),
            ("title_bounded", {"title": "x" * 201}),
            ("skill_count_bounded", {"count": 65}),
            ("skill_count_bounded", {"count": -1}),
        ):
            with pytest.raises(DBAPIError, match=match), session.begin_nested():
                session.execute(
                    text(
                        "INSERT INTO lockin.curriculum_subjects(id,lineage_id,user_id,institution_id,title,term,version,skill_count) VALUES(:id,:lineage,:user,:institution,:title,:term,:version,:count)"
                    ),
                    {**base, **change},
                )
        # Database time replaces a supplied timestamp.
        stamp = session.scalar(
            text(
                "INSERT INTO lockin.curriculum_subjects(user_id,title,term,skill_count,created_at) VALUES(:u,'x',1,0,'2000-01-01') RETURNING created_at"
            ),
            {"u": db[2]},
        )
        assert stamp.year > 2000
        with (
            pytest.raises(DBAPIError, match="pk_subject_skills"),
            session.begin_nested(),
        ):
            session.execute(
                text(
                    "WITH s AS (INSERT INTO lockin.curriculum_subjects(id,user_id,title,term,skill_count) VALUES(:s,:u,'x',1,2)) SELECT 1"
                ),
                {"s": base["id"], "u": db[2]},
            )
            session.execute(
                text("INSERT INTO lockin.subject_skills VALUES(:s,:k),(:s,:k)"),
                {"s": base["id"], "k": db[8][0]},
            )


def test_curriculum_failed_creation_rolls_back_everything(db, monkeypatch):
    before = _student_state(db)
    with pytest.raises(CampusError, match="skill_missing"):
        _create(db, (db[8][0], uuid4()))
    key = uuid4().hex

    def fail(*args):
        raise CampusError("injected")

    with monkeypatch.context() as patch, pytest.raises(CampusError, match="injected"):
        patch.setattr(subjects.ops, "complete_idempotent_operation", fail)
        _create(db, db[8], key=key)
    assert _student_state(db) == before
    with (
        Session(db[0]) as session,
        pytest.raises(RuntimeError, match="caller"),
        session.begin(),
    ):
        actor = load_synthetic_actor(session, db[2])
        subjects.create_subject(session, actor, _subject(db[8]), key=key)
        raise RuntimeError("caller")
    assert _student_state(db) == before
    # The key was not consumed by either rolled-back attempt.
    assert _create(db, db[8], key=key).version == 1


# ----------------------------------------------------------------- resource limits


def _seed(db, count, user=None, institution=None):
    with Session(db[0]) as session, session.begin():
        session.execute(
            text(
                "INSERT INTO lockin.curriculum_subjects(user_id,institution_id,title,term,skill_count) SELECT :u,:i,'Seeded',1,0 FROM generate_series(1,:n)"
            ),
            {"u": user, "i": institution, "n": count},
        )


def _bulk_skills(db, count):
    return [
        row[0]
        for row in _rows(
            db,
            "INSERT INTO lockin.skills(slug,title) SELECT 'curriculum-'||replace(gen_random_uuid()::text,'-',''),'Synthetic skill' FROM generate_series(1,:n) RETURNING id",
            n=count,
        )
    ]


def test_curriculum_mapping_limit_exact_and_plus_one(db):
    skills = _bulk_skills(db, 65)
    assert len(_create(db, skills[:64]).skill_ids) == 64
    with pytest.raises(ValueError, match="at most 64"):
        _subject(skills)
    bypass = SubjectInput.model_construct(title="x", term=1, skill_ids=tuple(skills))
    with (
        _acting(db) as (session, actor),
        pytest.raises(CampusError, match="subject_invalid"),
    ):
        subjects.create_subject(session, actor, bypass, key=uuid4().hex)
    assert _count(db) == 1


def test_curriculum_subject_limit_is_atomic_and_ignores_versions(db):
    subject = _create(db)
    for _ in range(3):
        subject = _revise(db, subject)
    # 254 further identities leave exactly one free slot, despite 258 stored rows.
    _seed(db, 254, user=db[2])
    outcomes = _race(lambda: _create(db), lambda: _create(db), lambda: _create(db))
    assert outcomes.count("subject_limit") == 2
    assert _count(db) == 259
    with pytest.raises(CampusError, match="subject_limit"):
        _create(db)
    with pytest.raises(DBAPIError, match="curriculum subject limit"):
        _seed(db, 1, user=db[2])
    assert _count(db) == 259
    assert _revise(db, subject).version == 5
    # Another owner has an independent allowance.
    assert _create(db, user=_new_student(db)).version == 1


def test_curriculum_institution_subject_limit(db):
    institution = _institution(db)
    coordinator, _ = _member(db, institution)
    _seed(db, 255, institution=institution.id)
    last = _create(db, user=coordinator, institution=institution.id)
    with pytest.raises(CampusError, match="subject_limit"):
        _create(db, user=coordinator, institution=institution.id)
    assert _revise(db, last, user=coordinator).version == 2
    assert _create(db, user=coordinator).institution_id is None


def test_curriculum_maximum_selection_and_measurements(db):
    """128 subjects x 64 distinct skills; 129 is rejected. Records measurements."""
    skills = [*db[8], *_bulk_skills(db, 8192 - 3)]
    with Session(db[0]) as session, session.begin():
        ids = session.scalars(
            text(
                "INSERT INTO lockin.curriculum_subjects(user_id,title,term,skill_count) SELECT :u,'Maximum',1,64 FROM generate_series(1,128) RETURNING id"
            ),
            {"u": db[2]},
        ).all()
        session.execute(
            text(
                "INSERT INTO lockin.subject_skills SELECT (CAST(:s AS uuid[]))[(i-1)/64+1],k FROM unnest(CAST(:k AS uuid[])) WITH ORDINALITY t(k,i)"
            ),
            {"s": ids, "k": skills},
        )
    extra = _create(db)
    two = tuple(_create(db, (s,)).id for s in db[8][:2])
    captured = _capture(db[0], db[3].id)
    statements = []

    def record(connection, cursor, statement, *args):
        statements.append(statement)

    def measured(selected):
        request = AlignmentRequest(
            subject_version_ids=tuple(selected),
            role_version_id=db[3].id,
            graph_version_id=db[3].graph_id,
            model_id=db[9].id,
        )
        timings = []
        for _ in range(5):
            with _scope(db, captured) as (_, scope):
                statements.clear()
                start = perf_counter()
                result = alignment.align_curriculum(scope, request)
                timings.append((perf_counter() - start) * 1000)
                count = len(statements)
                mapping = sum("FROM lockin.subject_skills" in s for s in statements)
        with _scope(db, captured) as (session, scope):
            start = perf_counter()
            curriculum.read_versions(session, db[2], request.subject_version_ids)
            read = perf_counter()
            roadmap = build_roadmap(captured)
            built = perf_counter()
            required = tuple(sorted(s.requirement.skill_id for s in roadmap.skills))
            alignment._observations(session, db[2], required, db[9].id)
            stages = {
                "mapping_read_ms": (read - start) * 1000,
                "roadmap_projection_ms": (built - read) * 1000,
                "mastery_read_ms": (perf_counter() - built) * 1000,
            }
            tracemalloc.start()
            try:
                alignment.align_curriculum(scope, request)
                peak = tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()
        return result, {
            "alignment_ms": sorted(timings),
            "statements": count,
            "mapping_queries": mapping,
            "canonical_bytes": len(alignment.encode_alignment(result)),
            "peak_traced_bytes": peak,
            **stages,
        }

    event.listen(db[0], "before_cursor_execute", record)
    try:
        small, representative = measured(two)
        large, maximum = measured(ids)
        statements.clear()
        start = perf_counter()
        created = _create(db, skills[:64])
        write = {
            "create_64_mappings_ms": (perf_counter() - start) * 1000,
            "statements": len(statements),
        }
    finally:
        event.remove(db[0], "before_cursor_execute", record)
    # The number of selected subjects does not change the number of queries.
    assert representative["statements"] == maximum["statements"]
    assert representative["mapping_queries"] == maximum["mapping_queries"] == 1
    assert len(created.skill_ids) == 64 and small.coverage.mandatory_mapped == 2
    # Nothing is truncated.
    assert sum(s.mapped_skill_count for s in large.subjects) == 8192
    mapped = sum(s.mapped for s in large.skills)
    assert mapped + len(large.outside_requirements) == 8192
    with pytest.raises(ValueError, match="at most 128"):
        measured((*ids, extra.id))
    report = {"representative": representative, "maximum": maximum, "write": write}
    print("FR-25 measured", json.dumps(report))
    Path("reports/task0057C-benchmarks.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )


# ------------------------------------------------------- ownership and institutions


def test_curriculum_student_isolation(db):
    subject = _create(db, (db[8][0],))
    other = _new_student(db)
    institution = _institution(db)
    coordinator, _ = _member(db, institution)
    _member(db, institution, "student", user=db[2])
    # Sharing an institution discloses nothing about a student's own subjects.
    for user in (other, coordinator):
        for operation in (
            lambda user=user: _get(db, subject.id, user),
            lambda user=user: _history(db, subject, user),
            lambda user=user: _revise(db, subject, user=user),
        ):
            with pytest.raises(CampusError, match="subject_unavailable"):
                operation()
        with pytest.raises(AlignmentError, match="subject_unavailable"):
            _align(db, db[3], (subject,), user=user)
    with pytest.raises(CampusError, match="subject_unavailable"):
        _get(db, uuid4())
    assert _history(db, subject) == (subject,)


def test_curriculum_institution_authoring_and_isolation(db):
    a, b, _ = db[8]
    here, there = _institution(db), _institution(db)
    coordinator, _ = _member(db, here)
    foreign, _ = _member(db, there)
    member, _ = _member(db, here, "student", user=db[2])
    outsider = _new_student(db)
    with Session(db[0]) as session, session.begin():
        # A global role alone never confers institution authority.
        session.execute(insert(UserRole).values(user_id=outsider, role="campus"))
        session.execute(insert(UserRole).values(user_id=outsider, role="admin"))
    subject = _create(db, (a,), user=coordinator, institution=here.id)
    assert subject.institution_id == here.id
    for user in (foreign, member, outsider):
        with pytest.raises(CampusError, match="coordinator_required"):
            _create(db, user=user, institution=here.id)
        with pytest.raises(CampusError, match="subject_unavailable"):
            _revise(db, subject, user=user)
    with pytest.raises(CampusError, match="coordinator_required"):
        _create(db, user=coordinator, institution=uuid4())
    for user in (foreign, outsider):
        with pytest.raises(CampusError, match="subject_unavailable"):
            _get(db, subject.id, user)
        with _acting(db, user) as (session, actor):
            assert not subjects.list_subjects(
                session, actor, institution_id=here.id
            ).items
    second, _ = _member(db, here)
    revised = _revise(db, subject, (b,), user=second)
    assert _history(db, subject, member) == (subject, revised)
    with _acting(db, member) as (session, actor):
        page = subjects.list_subjects(session, actor, institution_id=here.id)
        assert page.items == (revised,)
        # Membership is not a curriculum selection.
        assert not subjects.list_subjects(session, actor).items
    own = _create(db, (b,))
    result = _align(db, db[3], (subject, own))
    assert {s.institution_id for s in result.subjects} == {here.id, None}
    assert result.coverage.mandatory_mapped == 2


@pytest.mark.parametrize("state", ["pending", "suspended", "revoked"])
def test_curriculum_requires_active_membership(db, state):
    institution = _institution(db)
    author, _ = _member(db, institution)
    subject = _create(db, (db[8][0],), user=author, institution=institution.id)
    user, record = _member(db, institution, activate=state != "pending")
    if state != "pending":
        assert _get(db, subject.id, user) == subject
        change = (
            campus.suspend_membership
            if state == "suspended"
            else campus.revoke_membership
        )
        _campus(db, change, record)
    with pytest.raises(CampusError, match="coordinator_required"):
        _create(db, user=user, institution=institution.id)
    with pytest.raises(CampusError, match="subject_unavailable"):
        _revise(db, subject, user=user)
    with pytest.raises(CampusError, match="subject_unavailable"):
        _get(db, subject.id, user)
    with pytest.raises(AlignmentError, match="subject_unavailable"):
        _align(db, db[3], (subject,), user=user)
    assert _history(db, subject, author) == (subject,)


@pytest.mark.parametrize("state", ["suspended", "retired"])
def test_curriculum_requires_active_institution(db, state):
    institution = _institution(db)
    coordinator, _ = _member(db, institution)
    key = uuid4().hex
    subject = _create(db, user=coordinator, institution=institution.id, key=key)
    change = (
        campus.suspend_institution
        if state == "suspended"
        else campus.retire_institution
    )
    record = _campus(db, change, institution)
    for operation in (
        lambda: _create(db, user=coordinator, institution=institution.id),
        # Authority is rechecked before a completed command is replayed.
        lambda: _create(db, user=coordinator, institution=institution.id, key=key),
        lambda: _revise(db, subject, user=coordinator),
    ):
        with pytest.raises(CampusError, match="institution_unavailable"):
            operation()
    with pytest.raises(CampusError, match="subject_unavailable"):
        _get(db, subject.id, coordinator)
    with pytest.raises(DBAPIError, match="curriculum owner unavailable"):
        _seed(db, 1, institution=institution.id)
    # Rows are retained; reinstating restores access to the same history.
    if state == "suspended":
        _campus(db, campus.reinstate_institution, record)
        assert _get(db, subject.id, coordinator) == subject


def test_curriculum_account_lifecycle_and_roles(db):
    subject = _create(db)
    with Session(db[0]) as session, session.begin():
        actor = load_synthetic_actor(session, db[2])
    with Session(db[0]) as session, session.begin():
        transition_account(session, db[2], "suspended", expected_epoch=actor.auth_epoch)
    with (
        Session(db[0]) as session,
        session.begin(),
        pytest.raises(CampusError, match="actor_unavailable"),
    ):
        subjects.revise_subject(
            session,
            actor,
            subject.id,
            _subject(),
            expected_version=1,
            key=uuid4().hex,
        )
    with pytest.raises(DBAPIError, match="curriculum owner unavailable"):
        _seed(db, 1, user=db[2])
    with Session(db[0]) as session, session.begin():
        # Provisioning always assigns the student role, so build this account directly.
        staff = session.scalar(
            text("INSERT INTO lockin.app_users DEFAULT VALUES RETURNING id")
        )
        session.execute(insert(UserRole).values(user_id=staff, role="campus"))
        transition_account(session, staff, "active", expected_epoch=0)
    with pytest.raises(CampusError, match="student_required"):
        _create(db, user=staff)


def test_curriculum_concurrent_membership_revocation(db):
    institution = _institution(db)
    coordinator, record = _member(db, institution)
    created, revoked = _race(
        lambda: _create(db, user=coordinator, institution=institution.id),
        lambda: _campus(db, campus.revoke_membership, record),
    )
    assert revoked.status == "revoked"
    stored = _rows(
        db,
        "SELECT count(*) FROM lockin.curriculum_subjects WHERE institution_id=:i",
        i=institution.id,
    )[0][0]
    assert stored == (0 if created == "coordinator_required" else 1)
    with pytest.raises(CampusError, match="coordinator_required"):
        _create(db, user=coordinator, institution=institution.id)


# --------------------------------------------------------- comparison boundaries


def test_curriculum_rejects_invalid_selection_and_target(db, world):
    subject = _create(db, (db[8][0],))
    for changes, code in (
        ({"subject_version_ids": (subject.id, uuid4())}, "subject_unavailable"),
        ({"role_version_id": world[1].id}, "target_changed"),
        ({"graph_version_id": world[1].graph_id}, "target_changed"),
        ({"selected_optional_skill_ids": (db[8][2],)}, "selection_changed"),
        ({"model_id": uuid4()}, "model"),
    ):
        with pytest.raises(AlignmentError, match=code):
            _align(db, db[3], (subject,), **changes)
    with pytest.raises(ValueError, match="duplicate_identifier"):
        _align(db, db[3], (subject, subject))
    with Session(db[0]) as session, session.begin():
        role = _role(session, db[3].graph_id, "Synthetic", world[2].requirements)
    captured = _capture(db[0], role.id)
    with Session(db[0]) as session, session.begin():
        roles.retire_role_version(session, role.id, expected_revision=role.revision)
    request = AlignmentRequest(
        subject_version_ids=(subject.id,),
        role_version_id=role.id,
        graph_version_id=role.graph_id,
        model_id=db[9].id,
    )
    with (
        _scope(db, captured) as (_, scope),
        pytest.raises(AlignmentError, match="target_unavailable"),
    ):
        alignment.align_curriculum(scope, request)
    with (
        _scope(db) as (_, scope),
        pytest.raises(AlignmentError, match="capture_required"),
    ):
        alignment.align_curriculum(scope, request)


def test_curriculum_comparison_changes_no_student_state_or_plan(db):
    a, b, _ = db[8]
    enrollment = _setup(db)
    _attempt(db[:10])
    active = _confirm(db, _candidate(db, enrollment))
    now = _now(db)
    # University classes use the existing commitment contract, unrelated to subjects.
    _call(
        db,
        plans.add_commitment,
        kind="class",
        title="Synthetic class",
        is_fixed=True,
        starts_at=now + timedelta(hours=3),
        ends_at=now + timedelta(hours=4),
        command_id=uuid4(),
    )
    subject = _create(db, (a, b))
    before = _student_state(db)
    first = _align(db, db[3], (subject,))
    assert _align(db, db[3], (subject,)) == first
    assert _student_state(db) == before
    assert _call(db, plans.get_active_plan) == active
    draft = _candidate(db, enrollment)
    _align(db, db[3], (subject,))
    assert _call(db, plans.get_active_plan).id == active.id
    assert _confirm(db, draft).state == "active"


def test_curriculum_history_survives_career_switch(db, world):
    a, b, _ = db[8]
    enrollment = _setup(db)
    _attempt(db[:10])
    subject = _create(db, (a, b))
    revised = _revise(db, subject, (a,))
    stored = _rows(db, "SELECT count(*) FROM lockin.subject_skills")
    before = _align(db, db[3], (subject,))
    _consume(db, _preview(db, enrollment, world[1]))
    assert _history(db, subject) == (subject, revised)
    assert _rows(db, "SELECT count(*) FROM lockin.subject_skills") == stored
    assert _align(db, db[3], (subject,)) == before
    after = _align(db, world[1], (subject,))
    assert after.mapping_fingerprint == before.mapping_fingerprint
    assert after.subjects == before.subjects
    assert after.coverage.mandatory_total == 3 and before.coverage.mandatory_total == 2


def test_curriculum_comparison_serializes_with_mastery_and_revision(db):
    subject = _create(db, (db[8][0],))
    result, evidence, revised = _race(
        lambda: _align(db, db[3], (subject,)),
        lambda: _attempt(db[:10]),
        lambda: _revise(db, subject, ()),
    )
    assert not any(isinstance(o, str) for o in (result, evidence, revised))
    # The exact selected version is used whatever the commit order.
    assert result.subjects[0].version_id == subject.id
    assert result.coverage.mandatory_mapped == 1
    skill = evidence.admission.evidence.skill_id
    row = next(s for s in result.skills if s.skill_id == skill)
    assert row.outcome in {"unknown", "below_target"}
    assert _align(db, db[3], (revised,)).coverage.mandatory_mapped == 0


# ----------------------------------------------------- permissions and migration


def test_curriculum_runtime_permission_fence_and_reprovision(db):
    infrastructure = db[1]

    def denied(connection):
        for table in TABLES:
            assert connection.execute(
                "SELECT relrowsecurity,relforcerowsecurity,(SELECT count(*) FROM pg_policies WHERE schemaname='lockin' AND tablename=%s) FROM pg_class WHERE oid=%s::regclass",
                (table, "lockin." + table),
            ).fetchone() == (True, False, 0)
            assert connection.execute(
                "SELECT has_table_privilege('lockin_app',%s,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER') OR has_any_column_privilege('lockin_app',%s,'SELECT,INSERT,UPDATE,REFERENCES')",
                ("lockin." + table,) * 2,
            ).fetchone() == (False,)
            assert connection.execute(
                "SELECT count(*) FROM pg_class c CROSS JOIN LATERAL aclexplode(coalesce(c.relacl,acldefault('r',c.relowner))) a WHERE c.oid=%s::regclass AND a.grantee=0",
                ("lockin." + table,),
            ).fetchone() == (0,)
        for guard in GUARDS:
            assert connection.execute(
                "SELECT has_function_privilege('lockin_app',%s,'EXECUTE'),prosecdef FROM pg_proc WHERE oid=%s::regprocedure",
                ("lockin." + guard,) * 2,
            ).fetchone() == (False, False)

    with infrastructure.migration_connection() as connection:
        denied(connection)
        connection.execute(
            "GRANT SELECT,INSERT ON lockin.curriculum_subjects,lockin.subject_skills TO lockin_app"
        )
        connection.execute(
            "GRANT EXECUTE ON FUNCTION lockin.guard_subject_skill() TO lockin_app"
        )
    migration = make_url(
        infrastructure.migration.migration_database_url.get_secret_value()
    )
    runtime = make_url(
        infrastructure.settings.application_database_url.get_secret_value()
    )
    with admin_connection(
        infrastructure.admin_values, migration.database
    ) as connection:
        provision_database(connection, migration.password, runtime.password)
    with infrastructure.migration_connection() as connection:
        denied(connection)


def test_curriculum_migration_cycle_preserves_prior_data(db):
    enrollment = _setup(db)
    active = _confirm(db, _candidate(db, enrollment))
    subject = _create(db, (db[8][0],))
    config = db[1].alembic()
    alembic.check(config)
    alembic.downgrade(config, "0016")
    assert _rows(
        db,
        "SELECT (SELECT version_num FROM lockin.alembic_version),to_regclass('lockin.curriculum_subjects')::text,to_regclass('lockin.subject_skills')::text,(SELECT count(*) FROM pg_proc WHERE proname IN ('guard_curriculum_subject','guard_subject_skill','check_curriculum_subject')),(SELECT count(*) FROM pg_tables WHERE schemaname='lockin'),(SELECT count(*) FROM pg_extension WHERE extname='vector')",
    ) == [("0016", None, None, 0, 42, 1)]
    alembic.upgrade(config, "head")
    alembic.check(config)
    assert _rows(
        db,
        "SELECT (SELECT version_num FROM lockin.alembic_version),(SELECT count(*) FROM pg_tables WHERE schemaname='lockin')",
    ) == [("0017", 44)]
    assert _call(db, plans.get_active_plan) == active
    assert _call(db, learning.get_enrollment, enrollment.id) == enrollment
    with pytest.raises(CampusError, match="subject_unavailable"):
        _get(db, subject.id)
    assert _create(db, (db[8][0],)).version == 1
    assert curriculum.MAX_SUBJECTS == 256
