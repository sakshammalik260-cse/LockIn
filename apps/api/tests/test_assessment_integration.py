"""FR-08/09/13/14: isolated PostgreSQL assessment engine and code-run boundary."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from inspect import unwrap
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from alembic import command as alembic_command
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from lockin_api.application.workflows import assessment_engine as ae
from lockin_api.application.workflows import student_learning as learning
from lockin_api.application.workflows.content_governance import (
    retire_content,
    set_assessment_spec,
)
from lockin_api.catalog import content as c
from lockin_api.db.provision import admin_connection, provision_database
from lockin_api.identity.service import provision_synthetic_account, transition_account
from lockin_api.learning.assessment_contracts import AssessmentError
from lockin_api.learning.progress_contracts import LearningError

from .assessment_fixtures import SyntheticDomainFixture, synthetic_domain_fixtures
from .test_content_integration import _draft
from .test_governance_integration import _problem, _publish
from .test_integration import infrastructure as infrastructure_fixture
from .test_roadmap_integration import _seed

pytestmark = pytest.mark.integration
ASSESSMENT_TABLES = ("attempts", "code_runs")
ASSESSMENT_FUNCTIONS = ("guard_attempt()", "guard_code_run()")


def _student(session: Session, active: bool = True):
    user = provision_synthetic_account(
        session,
        issuer="synthetic:" + uuid4().hex,
        subject=uuid4().hex,
        display_name="Synthetic Assessment Student",
    )
    if active:
        transition_account(session, user, "active", expected_epoch=0)
    return user


@pytest.fixture
def assessment_db():
    fixture = unwrap(infrastructure_fixture)()
    infra = next(fixture)
    engine = create_engine(
        infra.migration.migration_database_url.get_secret_value(), hide_parameters=True
    )
    from lockin_api.authorization.context import install_synthetic_pool_hygiene

    install_synthetic_pool_hygiene(engine)
    with Session(engine) as s, s.begin():
        user = _student(s)
        role, quiz, author, reviewer, skills = _seed(s, optional=True)
        problem_draft = _problem(s, author, role.graph_id, skills[1])
        problem = _publish(s, problem_draft, reviewer)
    try:
        yield engine, infra, user, role, quiz, problem, author, reviewer, skills
    finally:
        engine.dispose()
        fixture.close()


def test_assessment_schema_constraints_and_immutability(assessment_db) -> None:
    engine, _, user, _, quiz, problem, _, _, _ = assessment_db
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id,)
        ) as scope,
    ):
        att = ae.start_assessment(scope, quiz.id, mode="independent", key="start-imm")
        graded = ae.submit_and_grade_assessment(
            scope,
            att.id,
            answers={
                "main": {"answer_type": "short_answer", "value": "Synthetic answer"}
            },
            expected_revision=att.revision,
            key="sg-imm",
        )
        # Terminal graded attempt rejects all mutations and DELETE
        for sql_stmt in (
            "DELETE FROM lockin.attempts WHERE id=:id",
            "UPDATE lockin.attempts SET revision=revision+1, status='in_progress' WHERE id=:id",
            "UPDATE lockin.attempts SET revision=revision+1, score=0.5 WHERE id=:id",
        ):
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(text(sql_stmt), {"id": graded.attempt_id})
        # Ungraded attempt cannot link cross-version in code_runs (composite FK)
        other_user = _student(s)
        with pytest.raises(IntegrityError), s.begin_nested():
            s.execute(
                text(
                    "INSERT INTO lockin.code_runs (user_id,version_id,attempt_id,mode,language,source_key,source_sha256,source_bytes,content_fingerprint) "
                    "VALUES (:u,:v,:a,'submit','python','runs/x.py',:h,10,:fp)"
                ),
                {
                    "u": other_user,
                    "v": problem.id,
                    "a": graded.attempt_id,
                    "h": "a" * 64,
                    "fp": "b" * 64,
                },
            )


def test_assessment_ownership_and_ineligible_accounts(assessment_db) -> None:
    engine, _, user, _, quiz, _, _, _, _ = assessment_db
    with Session(engine) as s, s.begin():
        other = _student(s)
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id,)
        ) as scope,
    ):
        att = ae.start_assessment(scope, quiz.id, mode="practice", key="own-start")
        res = ae.submit_and_grade_assessment(
            scope,
            att.id,
            answers={
                "main": {"answer_type": "short_answer", "value": "Synthetic answer"}
            },
            expected_revision=att.revision,
            key="own-grade",
        )
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, other, content_version_ids=(quiz.id,)
        ) as other_scope,
    ):
        for fn in (
            lambda: ae.get_assessment_attempt(other_scope, res.attempt_id),
            lambda: ae.get_assessment_result(other_scope, res.attempt_id),
            lambda: ae.get_assessment_feedback(other_scope, res.attempt_id),
            lambda: ae.get_mastery_handoff(other_scope, res.attempt_id),
        ):
            with pytest.raises(AssessmentError, match="attempt_not_found"):
                fn()
        assert ae.list_assessment_history(other_scope).items == ()

    for status in ("pending", "suspended", "deletion_pending", "deleted"):
        with Session(engine) as s, s.begin():
            bad_user = _student(s, active=False)
            if status != "pending":
                transition_account(s, bad_user, "active", expected_epoch=0)
                if status == "deleted":
                    transition_account(
                        s, bad_user, "deletion_pending", expected_epoch=1
                    )
                    s.execute(
                        text(
                            "UPDATE lockin.app_users SET status='deleted',auth_epoch=auth_epoch+1 WHERE id=:u"
                        ),
                        {"u": bad_user},
                    )
                else:
                    transition_account(s, bad_user, status, expected_epoch=1)
        with (
            Session(engine) as s,
            s.begin(),
            pytest.raises(LearningError),
            learning.synthetic_student_scope(
                s, bad_user, content_version_ids=(quiz.id,)
            ),
        ):
            pytest.fail("ineligible student must not receive a scope")


def test_assessment_lifecycle_save_hint_cancel_and_retake(assessment_db) -> None:
    engine, _, user, _, quiz, _, _, _, _ = assessment_db
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id,)
        ) as scope,
    ):
        att1 = ae.start_assessment(scope, quiz.id, mode="independent", key="life-1")
        assert att1.status == "in_progress" and att1.independent is True
        # Duplicate in-progress attempt rejected even with new key
        with pytest.raises(AssessmentError, match="attempt_already_in_progress"):
            ae.start_assessment(scope, quiz.id, mode="practice", key="life-dup")
        saved = ae.save_assessment_answers(
            scope,
            att1.id,
            {"main": {"answer_type": "short_answer", "value": "Synthetic answer"}},
            expected_revision=att1.revision,
            key="life-save",
        )
        assert saved.revision == 2
        hinted = ae.record_assessment_hint(
            scope, att1.id, expected_revision=saved.revision, key="life-hint"
        )
        assert hinted.hints_used == 1 and hinted.independent is False
        cancelled = ae.cancel_assessment(
            scope, att1.id, expected_revision=hinted.revision, key="life-cancel"
        )
        assert cancelled.status == "cancelled" and cancelled.cancelled_at is not None

        # Retake succeeds cleanly after cancellation; split submit -> grade works
        att2 = ae.start_assessment(scope, quiz.id, mode="independent", key="life-2")
        assert att2.id != att1.id and att2.independent is True
        submitted = ae.submit_assessment(
            scope,
            att2.id,
            answers={
                "main": {
                    "answer_type": "short_answer",
                    "value": "Synthetic alternative",
                }
            },
            expected_revision=att2.revision,
            key="life-submit",
        )
        assert submitted.status == "submitted" and submitted.submitted_at is not None
        # Feedback refused before grading
        with pytest.raises(AssessmentError, match="attempt_not_graded"):
            ae.get_assessment_feedback(scope, att2.id)
        graded = ae.grade_assessment(
            scope, att2.id, expected_revision=submitted.revision, key="life-grade"
        )
        assert graded.status == "graded"
        assert graded.earned_points == Decimal("1.000000")
        assert graded.normalized_score == Decimal("1.000000")
        assert graded.independent is True
        with pytest.raises(AssessmentError, match="attempt_already_graded"):
            ae.grade_assessment(
                scope, att2.id, expected_revision=graded.revision, key="life-regrade"
            )
        history = ae.list_assessment_history(scope, version_id=quiz.id, limit=1)
        assert len(history.items) == 1 and history.next_cursor is not None
        history2 = ae.list_assessment_history(
            scope, version_id=quiz.id, cursor=history.next_cursor, limit=10
        )
        assert len(history2.items) == 1 and history2.items[0].id == att1.id


def test_assessment_atomic_submit_grade_rollback_and_progress(assessment_db) -> None:
    engine, _, user, _, quiz, _, _, _, _ = assessment_db
    with (
        pytest.raises(AssessmentError),
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id,)
        ) as scope,
    ):
        att = ae.start_assessment(scope, quiz.id, mode="practice", key="rb-1")
        ae.submit_and_grade_assessment(
            scope,
            att.id,
            answers={"missing": {"answer_type": "short_answer", "value": "bad"}},
            expected_revision=att.revision,
            key="rb-2",
        )
    with Session(engine) as s, s.begin():
        assert s.scalar(text("SELECT count(*) FROM lockin.attempts")) == 0
        assert s.scalar(text("SELECT count(*) FROM lockin.lesson_progress")) == 0
        assert s.scalar(text("SELECT count(*) FROM lockin.outbox")) == 0
        assert s.scalar(text("SELECT count(*) FROM lockin.idempotency_keys")) == 0

    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id,)
        ) as scope,
    ):
        lp_before = learning.start_learning_activity(scope, quiz.id, key="pre-lp")
        att = ae.start_assessment(scope, quiz.id, mode="independent", key="ok-1")
        graded = ae.submit_and_grade_assessment(
            scope,
            att.id,
            answers={
                "main": {"answer_type": "short_answer", "value": "Synthetic answer"}
            },
            expected_revision=att.revision,
            key="ok-2",
        )
        assert graded.earned_points == Decimal("1.000000")
        row = s.execute(
            text(
                "SELECT status,revision,activity_count,first_activity_at,completed_at "
                "FROM lockin.lesson_progress WHERE user_id=:u AND version_id=:v"
            ),
            {"u": user, "v": quiz.id},
        ).one()
        assert row.status == "completed"
        assert row.revision == lp_before.revision + 1
        assert row.activity_count == lp_before.activity_count + 1
        assert row.first_activity_at == lp_before.first_activity_at
        assert row.completed_at is not None
        outbox_kinds = set(
            s.scalars(
                text(
                    "SELECT event_type FROM lockin.outbox WHERE aggregate_id IN (:a,:v)"
                ),
                {"a": graded.attempt_id, "v": quiz.id},
            )
        )
        assert outbox_kinds == {
            "assessment.attempt.submitted",
            "assessment.attempt.graded",
            "learning.resource.completed",
        }


def test_assessment_idempotency_replay_conflict_and_stale_revision(
    assessment_db,
) -> None:
    engine, _, user, _, quiz, _, _, _, _ = assessment_db
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id,)
        ) as scope,
    ):
        att = ae.start_assessment(scope, quiz.id, mode="practice", key="idem-start")
        replay_start = ae.start_assessment(
            scope, quiz.id, mode="practice", key="idem-start"
        )
        assert replay_start.replayed and replay_start.id == att.id
        with pytest.raises(AssessmentError, match="idempotency_conflict"):
            ae.start_assessment(scope, quiz.id, mode="independent", key="idem-start")

        with pytest.raises(AssessmentError, match="stale_revision"):
            ae.save_assessment_answers(
                scope,
                att.id,
                {"main": {"answer_type": "short_answer", "value": "Synthetic answer"}},
                expected_revision=99,
                key="bad-rev",
            )
        graded = ae.submit_and_grade_assessment(
            scope,
            att.id,
            answers={
                "main": {"answer_type": "short_answer", "value": "Synthetic answer"}
            },
            expected_revision=att.revision,
            key="idem-sg",
        )
        replayed = ae.submit_and_grade_assessment(
            scope,
            att.id,
            answers={
                "main": {"answer_type": "short_answer", "value": "Synthetic answer"}
            },
            expected_revision=att.revision,
            key="idem-sg",
        )
        assert replayed.replayed and replayed.revision == graded.revision
        with pytest.raises(AssessmentError, match="idempotency_conflict"):
            ae.submit_and_grade_assessment(
                scope,
                att.id,
                answers={"main": {"answer_type": "short_answer", "value": "Wrong"}},
                expected_revision=att.revision,
                key="idem-sg",
            )
        assert (
            s.scalar(
                text(
                    "SELECT activity_count FROM lockin.lesson_progress WHERE user_id=:u AND version_id=:v"
                ),
                {"u": user, "v": quiz.id},
            )
            == 1
        )


def test_assessment_concurrent_start_and_grading_races(assessment_db) -> None:
    engine, _, user, _, quiz, _, _, _, _ = assessment_db
    barrier_start = Barrier(2)

    def _race_start(idx: int):
        with Session(engine) as s, s.begin():
            barrier_start.wait(timeout=10)
            with learning.synthetic_student_scope(
                s, user, content_version_ids=(quiz.id,)
            ) as scope:
                return ae.start_assessment(
                    scope, quiz.id, mode="independent", key=f"race-start-{idx}"
                )

    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [pool.submit(_race_start, i) for i in range(2)]
        outcomes = []
        for f in futs:
            try:
                outcomes.append(("ok", f.result()))
            except AssessmentError as err:
                outcomes.append(("err", err.code))
    assert sorted(tag for tag, _ in outcomes) == ["err", "ok"]
    created = next(val for tag, val in outcomes if tag == "ok")

    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id,)
        ) as scope,
    ):
        submitted = ae.submit_assessment(
            scope,
            created.id,
            answers={
                "main": {"answer_type": "short_answer", "value": "Synthetic answer"}
            },
            expected_revision=created.revision,
            key="race-submit",
        )

    barrier_grade = Barrier(2)

    def _race_grade(idx: int):
        with Session(engine) as s, s.begin():
            barrier_grade.wait(timeout=10)
            with learning.synthetic_student_scope(
                s, user, content_version_ids=(quiz.id,)
            ) as scope:
                return ae.grade_assessment(
                    scope,
                    submitted.id,
                    expected_revision=submitted.revision,
                    key=f"race-grade-{idx}",
                )

    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [pool.submit(_race_grade, i) for i in range(2)]
        grade_outcomes = []
        for f in futs:
            try:
                grade_outcomes.append(("ok", f.result()))
            except AssessmentError as err:
                grade_outcomes.append(("err", err.code))
    assert sorted(tag for tag, _ in grade_outcomes) == ["err", "ok"]


def test_assessment_synthetic_five_domains_and_feedback_mastery_handoff(
    assessment_db,
) -> None:
    engine, _, user, role, _, _, author, reviewer, skills = assessment_db
    domain_versions: list[tuple[SyntheticDomainFixture, UUID]] = []
    with Session(engine) as s, s.begin():
        for fx in synthetic_domain_fixtures():
            v = _draft(s, "quiz", author, role.graph_id, skills[1])
            v = set_assessment_spec(
                s, v.id, fx.scoring_spec, expected_revision=v.revision
            )
            v = _publish(s, v, reviewer)
            domain_versions.append((fx, v.id))

    version_ids = tuple(vid for _, vid in domain_versions)
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=version_ids
        ) as scope,
    ):
        for fx, vid in domain_versions:
            att = ae.start_assessment(
                scope, vid, mode="independent", key=f"dom-s-{vid}"
            )
            res = ae.submit_and_grade_assessment(
                scope,
                att.id,
                answers={"main": fx.correct_answer},
                expected_revision=att.revision,
                key=f"dom-g-{vid}",
            )
            assert res.normalized_score == Decimal("1.000000")
            fb = ae.get_assessment_feedback(scope, att.id)
            assert fb.correctness_summary == "correct"
            assert fb.approved_explanation == fx.explanation
            assert fb.answers_released is False
            handoff = ae.get_mastery_handoff(scope, att.id)
            assert handoff.student_id == user
            assert handoff.content_fingerprint == res.content_fingerprint
            assert handoff.skill_ids == (skills[1],)


def test_assessment_content_replacement_retirement_and_pin_preservation(
    assessment_db,
) -> None:
    engine, _, user, _, quiz, _, author, reviewer, _ = assessment_db
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id,)
        ) as scope,
    ):
        att_done = ae.start_assessment(
            scope, quiz.id, mode="independent", key="pin-done"
        )
        res_done = ae.submit_and_grade_assessment(
            scope,
            att_done.id,
            answers={
                "main": {"answer_type": "short_answer", "value": "Synthetic answer"}
            },
            expected_revision=att_done.revision,
            key="pin-done-g",
        )
    # Replace quiz with v2 (which retires v1!)
    with Session(engine) as s, s.begin():
        v2 = c.clone_content_version(s, quiz.id, author_id=author)
        v2 = set_assessment_spec(
            s,
            v2.id,
            {
                "schema_version": 1,
                "kind": "answers",
                "question_id": "main",
                "correct_answers": ["Updated answer"],
                "accepted_alternatives": [],
                "weight": "2.000000",
                "rubric_refs": [],
                "explanation": "Updated synthetic explanation.",
                "grading_mode": "exact",
            },
            expected_revision=1,
        )
        v2 = _publish(s, v2, reviewer, current=quiz.id)

    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id, v2.id)
        ) as scope,
    ):
        with pytest.raises(AssessmentError, match="content_ineligible"):
            ae.start_assessment(scope, quiz.id, mode="practice", key="pin-retired")
        hist_res = ae.get_assessment_result(scope, res_done.attempt_id)
        assert hist_res.content_eligible is False
        assert hist_res.earned_points == Decimal("1.000000")
        assert hist_res.content_fingerprint == res_done.content_fingerprint
        # Retiring v2 still preserves historical feedback & result on v1
        retire_content(s, v2.id, expected_revision=v2.revision)
        fb = ae.get_assessment_feedback(scope, res_done.attempt_id)
        assert fb.earned_points == Decimal("1.000000") and not fb.answers_released


def test_assessment_coding_foundation_and_unsupported_execution(assessment_db) -> None:
    engine, _, user, _, quiz, problem, _, _, _ = assessment_db
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id, problem.id)
        ) as scope,
    ):
        samples = ae.public_problem_samples(scope, problem.id)
        assert len(samples) == 1
        assert "hidden" not in repr(samples).lower()
        p_att = ae.start_assessment(scope, problem.id, mode="independent", key="prob-1")
        submit_run = ae.create_code_run(
            scope,
            version_id=problem.id,
            mode="submit",
            language="python",
            source_key=f"submissions/{user}/{p_att.id}/main.py",
            source_sha256="c" * 64,
            source_bytes=42,
            attempt_id=p_att.id,
            key="run-sub",
        )
        sample_run = ae.create_code_run(
            scope,
            version_id=problem.id,
            mode="sample",
            language="python",
            source_key=f"submissions/{user}/sample.py",
            source_sha256="d" * 64,
            source_bytes=20,
            key="run-samp",
        )
        assert submit_run.state == "queued" and submit_run.verdict is None
        assert submit_run.execution_available is False
        assert ae.get_code_run(scope, sample_run.id).mode == "sample"
        with pytest.raises(AssessmentError, match="code_execution_unavailable"):
            ae.evaluate_code_run(scope, submit_run.id)
        with pytest.raises(AssessmentError, match="content_not_problem"):
            ae.create_code_run(
                scope,
                version_id=quiz.id,
                mode="custom",
                language="python",
                source_key="x.py",
                source_sha256="e" * 64,
                source_bytes=12,
                key="run-quiz",
            )
        cancelled = ae.cancel_code_run(
            scope, sample_run.id, expected_revision=sample_run.revision, key="run-can"
        )
        assert (
            cancelled.state == "cancelled"
            and cancelled.verdict == "cancelled_by_student"
        )
        submitted_prob = ae.submit_assessment(
            scope, p_att.id, expected_revision=p_att.revision, key="prob-sub"
        )
        with pytest.raises(AssessmentError, match="code_execution_unavailable"):
            ae.grade_assessment(
                scope,
                submitted_prob.id,
                expected_revision=submitted_prob.revision,
                key="prob-grade",
            )


def test_assessment_runtime_permission_fence_and_reprovision(assessment_db) -> None:
    engine, infra, _, _, _, _, _, _, _ = assessment_db
    migration = make_url(infra.migration.migration_database_url.get_secret_value())
    runtime = make_url(infra.settings.application_database_url.get_secret_value())
    assert migration.password and runtime.password
    with engine.begin() as c0:
        for table in ASSESSMENT_TABLES:
            c0.execute(text(f"GRANT SELECT ON lockin.{table} TO lockin_app,PUBLIC"))
    with admin_connection(infra.admin_values, migration.database) as connection:
        provision_database(connection, migration.password, runtime.password)
        provision_database(connection, migration.password, runtime.password)
    with engine.begin() as c0:
        for table in ASSESSMENT_TABLES:
            assert c0.execute(
                text(
                    "SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid=CAST(:n AS regclass)"
                ),
                {"n": f"lockin.{table}"},
            ).one() == (True, False)
            assert (
                c0.scalar(
                    text(
                        "SELECT count(*) FROM information_schema.column_privileges "
                        "WHERE table_schema='lockin' AND table_name=:n AND grantee IN ('lockin_app','PUBLIC')"
                    ),
                    {"n": table},
                )
                == 0
            )
        for fn in ASSESSMENT_FUNCTIONS:
            assert (
                c0.scalar(
                    text("SELECT has_function_privilege('lockin_app',:fn,'EXECUTE')"),
                    {"fn": f"lockin.{fn}"},
                )
                is False
            )
        assert (
            c0.scalar(
                text("SELECT count(*) FROM pg_policies WHERE schemaname='lockin'")
            )
            == 0
        )
    app = create_engine(runtime, hide_parameters=True)
    try:
        for table in ASSESSMENT_TABLES:
            with app.connect() as conn, pytest.raises(DBAPIError) as err:
                conn.execute(text(f"SELECT * FROM lockin.{table}"))
            assert getattr(err.value.orig, "sqlstate", None) == "42501"
    finally:
        app.dispose()


def test_assessment_migration_cycle_preserves_learning_and_operations(
    assessment_db,
) -> None:
    engine, infra, _, role, quiz, _, _, _, _ = assessment_db
    alembic_command.check(infra.alembic())
    alembic_command.downgrade(infra.alembic(), "0011")
    with engine.connect() as conn:
        assert (
            conn.scalar(text("SELECT version_num FROM lockin.alembic_version"))
            == "0011"
        )
        assert (
            conn.scalar(
                text("SELECT count(*) FROM pg_tables WHERE schemaname='lockin'")
            )
            == 29
        )
        assert conn.scalar(text("SELECT to_regclass('lockin.attempts')")) is None
        assert conn.scalar(text("SELECT to_regclass('lockin.code_runs')")) is None
        assert (
            conn.scalar(
                text("SELECT id FROM lockin.content_versions WHERE id=:id"),
                {"id": quiz.id},
            )
            == quiz.id
        )
        assert (
            conn.scalar(
                text("SELECT id FROM lockin.role_versions WHERE id=:id"),
                {"id": role.id},
            )
            == role.id
        )
        assert (
            conn.scalar(
                text("SELECT extversion FROM pg_extension WHERE extname='vector'")
            )
            == "0.8.7"
        )
    alembic_command.upgrade(infra.alembic(), "head")
    alembic_command.upgrade(infra.alembic(), "head")
    alembic_command.check(infra.alembic())
    with engine.connect() as conn:
        assert (
            conn.scalar(text("SELECT version_num FROM lockin.alembic_version"))
            == "0018"
        )
        assert (
            conn.scalar(
                text("SELECT count(*) FROM pg_tables WHERE schemaname='lockin'")
            )
            == 46
        )
