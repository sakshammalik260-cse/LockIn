"""FR-19, FR-03/04/13/14/16/26, NFR-01/03/04: isolated PostgreSQL readiness diagnostics.

Synthetic roles, students and evidence only.
"""

import json
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from inspect import unwrap
from pathlib import Path
from threading import Event
from time import perf_counter
from uuid import uuid4

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from lockin_api.application.workflows import career_readiness as readiness
from lockin_api.application.workflows import planning_engine as plans
from lockin_api.application.workflows import revision_engine
from lockin_api.application.workflows import student_learning as learning
from lockin_api.application.workflows.career_readiness import (
    ReadinessError,
    ReadinessRequest,
)
from lockin_api.catalog import roles
from lockin_api.intelligence import attainment
from lockin_api.intelligence import service as mastery
from lockin_api.intelligence.contracts import Parameters
from lockin_api.learning.progress_contracts import LearningError

from .revision_fixtures import accepted_distinct_skills, publish_fresh_quizzes
from .test_career_switching_integration import _consume, _preview, _role, _scope
from .test_career_switching_integration import db as switch_db
from .test_career_switching_integration import world as switch_world
from .test_curriculum_integration import (
    _align,
    _create,
    _new_student,
    _race,
    _rows,
    _student_state,
)
from .test_mastery_integration import _attempt
from .test_planning_integration import (
    _call,
    _candidate,
    _confirm,
    _enroll,
    _now,
    _setup,
)
from .test_revision_integration import _week
from .test_student_learning_integration import _capture

pytestmark = pytest.mark.integration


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


def _request(db, role, optional=(), **changes):
    return ReadinessRequest(
        **{
            "role_version_id": role.id,
            "graph_version_id": role.graph_id,
            "selected_optional_skill_ids": tuple(optional),
            "model_id": db[9].id,
            **changes,
        }
    )


def _evaluate(db, role, optional=(), *, user=None, capture=None, **changes):
    request = _request(db, role, optional, **changes)
    capture = capture or _capture(db[0], role.id, optional)
    with _scope(db, capture, user) as (_, scope):
        return readiness.evaluate_readiness(scope, request)


def _enrolled(db, role, enrollment, *, user=None, optional=(), **changes):
    """Evaluate an enrollment's immutable roadmap; no catalog capture is supplied."""
    request = _request(
        db,
        role,
        optional,
        **{
            "enrollment_id": enrollment.id,
            "expected_revision": enrollment.revision,
            **changes,
        },
    )
    with _scope(db, None, user) as (_, scope):
        return readiness.evaluate_readiness(scope, request)


def _attempted(operation):
    """The shared race helper predates this module's error type."""

    def run():
        try:
            return operation()
        except ReadinessError as error:
            return error.code

    return run


def _by_skill(result):
    return {s.skill_id: s for s in result.skills}


def _observed_skills(db, count):
    """Accepted correct evidence and real estimates (p = 0.692...) per new skill."""
    with Session(db[0]) as session, session.begin():
        skills = [row[1] for row in accepted_distinct_skills(session, db, count)]
        for skill in skills:
            mastery.update_skill_estimate(session, db[2], skill, db[9].id)
    return skills


def _unobserved_skills(db, count):
    return [
        row[0]
        for row in _rows(
            db,
            "INSERT INTO lockin.skills(slug,title) SELECT 'readiness-'||replace(gen_random_uuid()::text,'-',''),'Synthetic skill' FROM generate_series(1,:n) RETURNING id",
            n=count,
        )
    ]


def _new_role(db, requirements, title="Synthetic readiness role"):
    with Session(db[0]) as session, session.begin():
        return _role(session, db[3].graph_id, title, tuple(requirements))


def _requirement(skill, target="0.6", weight="1", mandatory=True, semester=1):
    return roles.Requirement(
        skill, Decimal(weight), Decimal(target), semester, 60, mandatory
    )


# ------------------------------------------------------------- acceptance journeys


def test_readiness_no_evidence_for_every_career(db, world):
    _, ai, data, full, _ = world
    for role, required in ((db[3], 2), (data, 3), (ai, 3), (full, 3)):
        result = _evaluate(db, role)
        assert (result.role_version_id, result.graph_version_id) == (
            role.id,
            role.graph_id,
        )
        assert result.overall_readiness.value is None
        assert result.assessment.assessed_attainment.percent is None
        assert result.assessment.evidence_coverage_percent == 0
        assert result.mandatory.skill_count == required
        assert result.mandatory.unknown_count == required
        assert result.mandatory.independent_evidence_count == 0
        assert result.optional.skill_count == 0
        assert all(s.probability is None and s.gap is None for s in result.skills)
        assert "projects" in result.unavailable_sources


def test_readiness_same_evidence_different_careers(db, world):
    """One 0.692 estimate is below the 0.8 target and above the AI/ML 0.6 target."""
    evidence = _attempt(db[:10]).admission.evidence
    software = _by_skill(_evaluate(db, db[3]))[evidence.skill_id]
    ai = _by_skill(_evaluate(db, world[1]))[evidence.skill_id]
    assert software.probability == ai.probability == Decimal("0.692682926829268293")
    assert (software.target, software.outcome) == (Decimal("0.8"), "below_target")
    assert software.gap == Decimal("0.107317073170731707")
    assert (ai.target, ai.outcome, ai.gap) == (Decimal("0.6"), "meets_target", 0)
    assert software.last_evidence_id == ai.last_evidence_id == evidence.id
    assert software.independent_count == software.distinct_items == 1
    # The unobserved prerequisite is still reported and never inferred.
    assert [u.outcome for u in ai.unmet_prerequisites] == ["unknown"]


def test_readiness_substantial_and_mixed_mastery(db):
    observed = _observed_skills(db, 4)
    role = _new_role(
        db,
        (
            _requirement(observed[0], weight="2.5"),
            _requirement(observed[1], weight="0.000001"),
            _requirement(observed[2], target="0.9", weight="4"),
            _requirement(db[8][0], weight="3"),
            _requirement(observed[3], weight="7", mandatory=False),
        ),
    )
    result = _evaluate(db, role, (observed[3],))
    coverage = result.mandatory
    assert (
        coverage.skill_count,
        coverage.meets_target_count,
        coverage.below_target_count,
        coverage.unknown_count,
    ) == (4, 2, 1, 1)
    assert coverage.observed_weight == Decimal("6.500001")
    assert coverage.total_weight == Decimal("9.500001")
    assert coverage.independent_evidence_count == 3
    # The optional success is reported apart from the mandatory shortfall.
    assert result.optional.meets_target_count == 1
    assert result.optional.observed_weight == 7
    assert result.overall_readiness.value is None
    # 0.692682927 / 0.9 = 0.769647696; (2.500001 + 4 * 0.769647696) / 6.500001
    # = 5.578591786 / 6.500001 = 0.858244. The optional skill is absent.
    assert result.assessment.assessed_attainment.percent == Decimal("85.82")
    assert result.assessment.evidence_coverage_percent == Decimal("68.42")
    assert result.assessment.verified_target_coverage_percent == Decimal("26.32")
    assert _evaluate(db, role).mandatory == coverage


def test_readiness_unmet_prerequisites_and_missing_resources(db, world):
    a, b, c = db[8]
    d, e, f = world[4]
    result = _evaluate(db, world[1], (f, c))
    rows = _by_skill(result)
    assert [u.skill_id for u in rows[b].unmet_prerequisites] == [a]
    assert [u.skill_id for u in rows[d].unmet_prerequisites] == [b]
    assert [u.skill_id for u in rows[f].unmet_prerequisites] == [e]
    assert rows[a].actions == ("assess", "find_resource")
    assert rows[b].actions == ("prerequisites", "assess", "find_resource")
    assert result.mandatory.unmet_prerequisite_count == 2
    assert result.mandatory.missing_resource_count == 3
    # Selected optional dependency f brings its optional prerequisite e.
    assert result.optional.skill_count == 3
    semesters = [s.semester for s in result.skills]
    assert semesters == sorted(semesters)


def test_readiness_curriculum_mapping_is_not_evidence(db):
    before = _evaluate(db, db[3])
    subject = _create(db, db[8][:2])
    assert _align(db, db[3], (subject,)).coverage.mandatory_mapped == 2
    after = _evaluate(db, db[3])
    assert after.mandatory == before.mandatory and after.skills == before.skills
    assert after.assessment == before.assessment
    assert after.mastery_fingerprint == before.mastery_fingerprint


def test_readiness_assisted_attempt_is_excluded(db):
    _attempt(db[:10], hints=1)
    row = next(s for s in _evaluate(db, db[3]).skills if s.assisted_count)
    assert row.outcome == "excluded_only" and row.probability is None
    assert row.independent_count == 0 and "assess" in row.actions
    coverage = _evaluate(db, db[3]).mandatory
    assert coverage.excluded_only_count == 1 and coverage.observed_count == 0


def test_readiness_activity_and_plans_are_not_evidence(db):
    skill = db[8][0]
    lesson = db[10][skill]
    enrollment = _setup(db)
    before = _enrolled(db, db[3], enrollment)
    with (
        Session(db[0]) as session,
        session.begin(),
        learning.synthetic_student_scope(
            session, db[2], content_version_ids=(lesson,)
        ) as scope,
    ):
        started = learning.start_learning_activity(scope, lesson, key="start")
        learning.complete_learning_activity(
            scope, lesson, expected_revision=started.revision, key="complete"
        )
    _confirm(db, _candidate(db, enrollment))
    after = _enrolled(db, db[3], enrollment)
    row = _by_skill(after)[skill]
    assert row.completed_resource_count == 1
    assert sum(s.pending_task_count for s in after.skills) > 0
    assert row.outcome == "unknown" and row.probability is None
    assert after.mandatory == before.mandatory
    assert after.mastery_fingerprint == before.mastery_fingerprint


def test_readiness_due_review_is_an_action_only(db, monkeypatch):
    evidence = _attempt(db[:10]).admission.evidence
    _call(
        db,
        revision_engine.initialize_revision_schedule,
        evidence.skill_id,
        evidence.id,
        command_id=uuid4(),
    )
    early = _by_skill(_evaluate(db, db[3]))[evidence.skill_id]
    assert not early.review_due and "review" not in early.actions
    later = _now(db) + timedelta(days=2)
    monkeypatch.setattr(readiness.planning, "clock", lambda session: later)
    result = _evaluate(db, db[3])
    due = _by_skill(result)[evidence.skill_id]
    assert result.evaluated_at == later
    assert due.review_due and due.actions[-1] == "review"
    assert (due.outcome, due.probability) == (early.outcome, early.probability)


# -------------------------------------------------------- exact context and history


def test_readiness_enrollment_pins_and_revision(db, world):
    c = db[8][2]
    enrollment = _enroll(db, optional=(c,))
    result = _enrolled(db, db[3], enrollment, optional=(c,))
    assert result.enrollment.id == enrollment.id
    assert (result.enrollment.revision, result.enrollment.status) == (1, "active")
    assert result.optional.skill_count == 1
    for changes, match in (
        ({"expected_revision": 2}, "enrollment_revision_changed"),
        ({"role_version_id": world[2].id}, "enrollment_pins_changed"),
        ({"graph_version_id": world[1].graph_id}, "enrollment_pins_changed"),
        ({"selected_optional_skill_ids": ()}, "enrollment_pins_changed"),
        ({"enrollment_id": uuid4()}, "enrollment_unavailable"),
        ({"model_id": uuid4()}, "model_not_found"),
    ):
        with pytest.raises(ReadinessError, match=match):
            _enrolled(db, db[3], enrollment, optional=(c,), **changes)


def test_readiness_rejects_changed_target_and_selection(db, world):
    captured = _capture(db[0], db[3].id)
    for role, optional, match in (
        (world[2], (), "target_changed"),
        (db[3], (db[8][2],), "selection_changed"),
    ):
        with pytest.raises(ReadinessError, match=match):
            _evaluate(db, role, optional, capture=captured)
    with (
        _scope(db) as (_, scope),
        pytest.raises(ReadinessError, match="capture_required"),
    ):
        readiness.evaluate_readiness(scope, _request(db, db[3]))
    bypass = ReadinessRequest.model_construct(role_version_id=db[3].id)
    with (
        _scope(db, captured) as (_, scope),
        pytest.raises(ReadinessError, match="request_invalid"),
    ):
        readiness.evaluate_readiness(scope, bypass)


def test_readiness_survives_career_switch(db, world):
    enrollment = _setup(db)
    _attempt(db[:10])
    before = _enrolled(db, db[3], enrollment)
    confirmed = _consume(db, _preview(db, enrollment, world[1]))
    old = _call(db, learning.get_enrollment, enrollment.id)
    new = _call(db, learning.get_enrollment, confirmed.enrollment_id)
    after = _enrolled(db, db[3], old)
    assert after.enrollment.status == "discontinued"
    # The earlier career's requirements and evidence give the identical diagnosis.
    assert after.mastery_fingerprint == before.mastery_fingerprint
    assert after.mandatory == before.mandatory
    current = _enrolled(db, world[1], new)
    assert current.mandatory.skill_count == 3
    assert current.mandatory.independent_evidence_count == 1
    assert current.mastery_fingerprint != before.mastery_fingerprint


def test_readiness_retired_role_only_through_enrollment(db):
    """A retired role is unavailable for discovery, but history stays readable."""
    skill = db[8][0]
    role = _new_role(db, (_requirement(skill),))
    captured = _capture(db[0], role.id)
    with _scope(db, captured) as (_, scope):
        enrollment = learning.enroll_student(scope, key=uuid4().hex)
    before = _enrolled(db, role, enrollment)
    with Session(db[0]) as session, session.begin():
        roles.retire_role_version(session, role.id, expected_revision=role.revision)
    with pytest.raises(ReadinessError, match="target_unavailable"):
        _evaluate(db, role, capture=captured)
    after = _enrolled(db, role, enrollment)
    assert after.mastery_fingerprint == before.mastery_fingerprint
    assert after.skills == before.skills


def test_readiness_models_are_never_mixed(db):
    evidence = _attempt(db[:10]).admission.evidence
    with Session(db[0]) as session, session.begin():
        other = mastery.register_model_version(
            session, "readiness-" + uuid4().hex, Parameters(guess=Decimal("0.3"))
        )
    result = _evaluate(db, db[3], model_id=other.id)
    row = _by_skill(result)[evidence.skill_id]
    assert result.model_id == other.id
    assert row.outcome == "pending_reconstruction" and row.probability is None
    assert row.actions == ("reconstruct",)
    assert result.mandatory.pending_reconstruction_count == 1
    assert result.mandatory.observed_count == 0
    assert _by_skill(_evaluate(db, db[3]))[evidence.skill_id].outcome == "below_target"


def test_readiness_is_live_and_new_evidence_changes_the_fingerprint(db):
    first = _evaluate(db, db[3])
    again = _evaluate(db, db[3])
    assert again.evaluated_at > first.evaluated_at
    assert again.mastery_fingerprint == first.mastery_fingerprint
    assert again.skills == first.skills
    _attempt(db[:10])
    changed = _evaluate(db, db[3])
    assert changed.mastery_fingerprint != first.mastery_fingerprint
    assert changed.mandatory.observed_count == 1


# --------------------------------------------- side effects, isolation, concurrency


def test_readiness_changes_no_student_state_or_report(db):
    enrollment = _setup(db)
    _attempt(db[:10])
    active = _confirm(db, _candidate(db, enrollment))
    now = _now(db)
    report = _call(
        db,
        revision_engine.generate_weekly_report,
        _week(db, now),
        now,
        command_id=uuid4(),
    )
    before = _student_state(db)
    _evaluate(db, db[3])
    _enrolled(db, db[3], enrollment)
    assert _student_state(db) == before
    assert _call(db, plans.get_active_plan) == active
    # Weekly report scores keep their separate, still unavailable meaning.
    assert _rows(
        db,
        "SELECT score,model_id FROM lockin.weekly_reports WHERE id=:r",
        r=report.id,
    ) == [(None, None)]


def test_readiness_student_isolation(db):
    enrollment = _enroll(db)
    _attempt(db[:10])
    other = _new_student(db)
    with pytest.raises(ReadinessError, match="enrollment_unavailable"):
        _enrolled(db, db[3], enrollment, user=other)
    assert _evaluate(db, db[3], user=other).mandatory.observed_count == 0
    assert _evaluate(db, db[3]).mandatory.observed_count == 1
    with _scope(db, _capture(db[0], db[3].id)) as (_, scope):
        pass
    with pytest.raises(LearningError, match="bound_student_scope_required"):
        readiness.evaluate_readiness(scope, _request(db, db[3]))


def test_readiness_serializes_with_mastery_and_enrollment_changes(db):
    enrollment = _enroll(db)
    result, evidence, paused = _race(
        _attempted(lambda: _enrolled(db, db[3], enrollment)),
        lambda: _attempt(db[:10]),
        lambda: _call(
            db,
            learning.pause_enrollment,
            enrollment.id,
            expected_revision=enrollment.revision,
            key=uuid4().hex,
        ),
    )
    assert not isinstance(evidence, str) and paused.status == "paused"
    if isinstance(result, str):
        assert result == "enrollment_revision_changed"
    else:
        # Coverage and the skill rows always describe the same estimates.
        assert result.enrollment.revision == enrollment.revision
        assert result.mandatory.observed_count == sum(
            s.probability is not None for s in result.skills
        )
        assert result.mandatory.observed_count in {0, 1}
    final = _enrolled(db, db[3], paused)
    assert final.enrollment.status == "paused"
    assert final.mandatory.observed_count == 1


def test_readiness_concurrent_career_switch(db, world):
    enrollment = _setup(db)
    preview = _preview(db, enrollment, world[1])
    result, confirmed = _race(
        _attempted(lambda: _enrolled(db, db[3], enrollment)),
        lambda: _consume(db, preview),
    )
    assert confirmed.enrollment_id != enrollment.id
    if isinstance(result, str):
        assert result == "enrollment_revision_changed"
    else:
        assert result.enrollment.status == "active"


def test_readiness_concurrent_role_retirement(db):
    role = _new_role(db, (_requirement(db[8][0]),))
    captured = _capture(db[0], role.id)

    def retire():
        with Session(db[0]) as session, session.begin():
            return roles.retire_role_version(
                session, role.id, expected_revision=role.revision
            )

    result, retired = _race(
        _attempted(lambda: _evaluate(db, role, capture=captured)), retire
    )
    assert retired.state == "retired"
    if isinstance(result, str):
        assert result == "target_unavailable"
    else:
        assert result.mandatory.skill_count == 1


# ------------------------------------------------------------------------ metrics


def test_readiness_three_of_ten_is_not_complete_readiness(db):
    """The approved critical case, from accepted evidence to the final result."""
    observed = _observed_skills(db, 3)
    unknown = _unobserved_skills(db, 7)
    role = _new_role(db, (_requirement(s) for s in [*observed, *unknown]))
    result = _evaluate(db, role)
    metrics = result.assessment
    assert metrics.assessed_attainment.status == "available"
    assert metrics.assessed_attainment.percent == 100
    assert metrics.evidence_coverage_percent == 30
    assert metrics.verified_target_coverage_percent == 30
    assert result.overall_readiness.value is None
    assert (metrics.mandatory_total_count, metrics.mandatory_assessed_count) == (10, 3)
    assert result.mandatory.unknown_count == 7
    assert result.mandatory.below_target_count == 0

    # One millionth more unknown weight falls below the exact threshold.
    heavier = _new_role(
        db,
        (
            *(_requirement(s) for s in [*observed, *unknown[:6]]),
            _requirement(unknown[6], weight="1.000001"),
        ),
    )
    below = _evaluate(db, heavier).assessment
    assert below.evidence_coverage_percent == 30  # Rounded for display only.
    assert below.assessed_attainment.percent is None
    assert below.assessed_attainment.reasons == ("insufficient_evidence_coverage",)

    # High optional mastery does not replace the third mandatory skill.
    optional = _new_role(
        db,
        (
            *(_requirement(s) for s in [*observed[:2], unknown[0]]),
            _requirement(observed[2], mandatory=False),
        ),
    )
    two = _evaluate(db, optional, (observed[2],))
    assert two.optional.meets_target_count == 1
    assert two.assessment.assessed_attainment.reasons == (
        "insufficient_assessed_skills",
    )


def test_readiness_duplicate_evidence_does_not_change_metrics(db):
    skill = _attempt(db[:10]).admission.evidence.skill_id
    first = _evaluate(db, db[3])
    # The same stable item answered again is not a second independent observation.
    _attempt(db[:10], mode="practice", hints=1)
    again = _evaluate(db, db[3])
    assert again.assessment == first.assessment
    row = _by_skill(again)[skill]
    assert row.independent_count == row.distinct_items == 1
    assert row.probability == _by_skill(first)[skill].probability
    # db[3] has two mandatory skills, so the policy is never relaxed for it.
    assert first.assessment.assessed_attainment.reasons == (
        "role_below_minimum_mandatory_skills",
    )
    assert first.assessment.evidence_coverage_percent == 50


# ------------------------------------------------------------------- measurements


def test_readiness_maximum_role_and_measurements(db):
    """256 observed skills and 512 eligible resources, all read from PostgreSQL."""
    skills = _observed_skills(db, 256)
    with Session(db[0]) as session, session.begin():
        publish_fresh_quizzes(session, db, skills)
    role = _new_role(
        db,
        (
            _requirement(s, "0.6" if i % 2 else "0.9", semester=i // 32 + 1)
            for i, s in enumerate(skills)
        ),
        "Maximum",
    )
    with Session(db[0]) as session, session.begin(), pytest.raises(roles.RoleError):
        _role(
            session,
            db[3].graph_id,
            "Too large",
            tuple(_requirement(s) for s in [*skills, db[8][0]]),
        )
    statements, held = [], {}

    def record(connection, cursor, statement, *args):
        statements.append(statement)

    def locked(connection, cursor, statement, *args):
        if "lockin.app_users" in statement and "FOR NO KEY UPDATE" in statement:
            held.setdefault("start", perf_counter())

    def committed(connection):
        held["commit"] = perf_counter()

    def enrolled(target):
        with _scope(db, _capture(db[0], target.id)) as (_, scope):
            return learning.enroll_student(scope, key=uuid4().hex)

    def measured(target, enrollment=None):
        captured = None if enrollment else _capture(db[0], target.id)
        request = _request(
            db,
            target,
            enrollment_id=enrollment.id if enrollment else None,
            expected_revision=enrollment.revision if enrollment else None,
        )
        timings, transactions, locks = [], [], []
        for _ in range(5):
            held.clear()
            begun = perf_counter()
            with _scope(db, captured) as (_, scope):
                statements.clear()
                start = perf_counter()
                result = readiness.evaluate_readiness(scope, request)
                timings.append((perf_counter() - start) * 1000)
                count = len(statements)
                evidence = sum("lockin.evidence_events" in s for s in statements)
            transactions.append((perf_counter() - begun) * 1000)
            # From the student row lock being granted until COMMIT is issued.
            locks.append((held["commit"] - held["start"]) * 1000)
        with _scope(db, captured) as (session, scope):
            ids = tuple(sorted(s.skill_id for s in result.skills))
            start = perf_counter()
            readiness._observations(session, db[2], ids, db[9].id)
            read = (perf_counter() - start) * 1000
            tracemalloc.start()
            try:
                readiness.evaluate_readiness(scope, request)
                peak = tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()
        rows = tuple(
            attainment.MandatorySkill(s.skill_id, s.weight, s.target, s.probability)
            for s in result.skills
            if s.mandatory
        )
        start = perf_counter()
        assert attainment.assess(rows) == result.assessment
        scoring = (perf_counter() - start) * 1000
        return result, {
            "skills": len(result.skills),
            "evaluation_ms": sorted(timings),
            "lock_held_ms": sorted(locks),
            "transaction_ms": sorted(transactions),
            "mastery_read_ms": read,
            "scoring_ms": scoring,
            "statements": count,
            "evidence_queries": evidence,
            "canonical_bytes": len(readiness.encode_readiness(result)),
            "peak_traced_bytes": peak,
        }

    def contention(target):
        """A second command of the same student starts while the lock is held."""
        captured, evaluating = _capture(db[0], target.id), Event()

        def first():
            with _scope(db, captured) as (_, scope):
                evaluating.set()
                return readiness.evaluate_readiness(scope, _request(db, target))

        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(first)
            assert evaluating.wait(30)
            start = perf_counter()
            try:
                with _scope(db):
                    outcome = "completed"
            except LearningError as error:
                outcome = str(error)
            waited = (perf_counter() - start) * 1000
            assert future.result(30).mandatory.skill_count == 256
        return {"outcome": outcome, "waited_ms": waited}

    listeners = (
        ("before_cursor_execute", record),
        ("after_cursor_execute", locked),
        ("commit", committed),
    )
    for name, listener in listeners:
        event.listen(db[0], name, listener)
    try:
        _, representative = measured(db[3])
        large, maximum = measured(role)
        pinned, enrollment = measured(role, enrolled(role))
        waits = [contention(role) for _ in range(3)]
    finally:
        for name, listener in listeners:
            event.remove(db[0], name, listener)
    coverage = large.mandatory
    assert coverage.skill_count == coverage.observed_count == 256
    assert coverage.meets_target_count == coverage.below_target_count == 128
    assert coverage.independent_evidence_count == 256
    assert large.assessment.evidence_coverage_percent == 100
    assert large.assessment.verified_target_coverage_percent == 50
    # (128 + 128 * 0.692682926829268293 / 0.9) / 256
    assert large.assessment.assessed_attainment.percent == Decimal("88.48")
    assert pinned.assessment == large.assessment
    for result in (large, pinned):
        assert sum(len(s.eligible_resource_ids) for s in result.skills) == 512
    # Mastery is read in batches of 100 skills, never one query per skill.
    assert maximum["statements"] - representative["statements"] < 64
    assert maximum["evidence_queries"] <= 3 * representative["evidence_queries"]
    # A waiter either proceeds or fails explicitly; it is never silently skipped.
    assert {w["outcome"] for w in waits} <= {"completed", "persistence_conflict"}
    report = {
        "representative": representative,
        "maximum": maximum,
        "maximum_enrollment": enrollment,
        "contention": waits,
    }
    print("FR-19 measured", json.dumps(report))
    Path("reports/task0057D-benchmarks.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
