"""FR-02/03/05/06/09: real isolated student ownership/activity, never mastery."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from decimal import Decimal
from hashlib import sha256
from inspect import unwrap
from threading import Barrier
from typing import cast
from uuid import uuid4

import psycopg
import pytest
from alembic import command as alembic_command
from sqlalchemy import create_engine, event, insert, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from lockin_api.application.workflows import student_learning as learning
from lockin_api.application.workflows.catalog_roadmap import load_roadmap_inputs
from lockin_api.application.workflows.content_governance import (
    retire_content,
    set_assessment_spec,
)
from lockin_api.application.workflows.roadmap_progress import get_roadmap_progress
from lockin_api.authorization.context import install_synthetic_pool_hygiene
from lockin_api.authorization.service import load_synthetic_actor
from lockin_api.career.models import Enrollment
from lockin_api.catalog import content as c
from lockin_api.catalog import graph, roles
from lockin_api.catalog.content_payloads import KINDS
from lockin_api.catalog.roadmap import build_roadmap, input_fingerprint
from lockin_api.catalog.roadmap_snapshot import decode_snapshot, encode_snapshot
from lockin_api.db.base import Base
from lockin_api.db.provision import admin_connection, provision_database
from lockin_api.identity.service import provision_synthetic_account, transition_account
from lockin_api.learning.progress_contracts import LearningError, VideoState

from .governance_fixtures import answer_spec
from .test_governance_integration import _publish, _quiz
from .test_integration import infrastructure as infrastructure_fixture
from .test_roadmap_integration import _other_resource, _seed

pytestmark = pytest.mark.integration
TABLES = ("enrollments", "career_explorations", "lesson_progress")
FUNCTIONS = (
    "learning_content_eligible(uuid)",
    "valid_learning_state(jsonb,text,jsonb)",
    "guard_enrollment()",
    "guard_career_exploration()",
    "guard_lesson_progress()",
)


def _student(s: Session, active: bool = True):
    user = provision_synthetic_account(
        s,
        issuer="synthetic:" + uuid4().hex,
        subject=uuid4().hex,
        display_name="Synthetic Student",
    )
    if active:
        transition_account(s, user, "active", expected_epoch=0)
    return user


@pytest.fixture
def learning_db():
    fixture = unwrap(infrastructure_fixture)()
    infra = next(fixture)
    engine = create_engine(
        infra.migration.migration_database_url.get_secret_value(), hide_parameters=True
    )
    install_synthetic_pool_hygiene(engine)
    with Session(engine) as s, s.begin():
        user = _student(s)
        role, quiz, author, reviewer, skills = _seed(s, optional=True)
    try:
        yield engine, infra, user, role, quiz, author, reviewer, skills
    finally:
        engine.dispose()
        fixture.close()


def _capture(engine, role_id, optional=()):
    readonly = engine.execution_options(
        isolation_level="REPEATABLE READ", postgresql_readonly=True
    )
    with Session(readonly) as s, s.begin():
        return load_roadmap_inputs(s, role_id, selected_optional_skill_ids=optional)


def test_learning_schema_constraints_and_snapshot_immutability(learning_db) -> None:
    engine, _, user, role, _, _, _, _ = learning_db
    capture = _capture(engine, role.id)
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(s, user, capture=capture) as scope,
    ):
        result = learning.enroll_student(scope, key="enroll")
        assert len(Base.metadata.tables) == 43
        assert set(TABLES) <= set(
            inspect(s.connection()).get_table_names(schema="lockin")
        )
        for sql in (
            "UPDATE lockin.enrollments SET input_fingerprint=repeat('a',64),revision=revision+1 WHERE id=:id",
            "UPDATE lockin.enrollments SET roadmap_inputs='{}',revision=revision+1 WHERE id=:id",
            "UPDATE lockin.enrollments SET selected_optional_skill_ids='[]',revision=revision+1 WHERE id=:id",
            "DELETE FROM lockin.enrollments WHERE id=:id",
        ):
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(text(sql), {"id": result.id})
        assert learning.get_enrollment(scope, result.id).revision == 1
        assert s.scalar(
            text(
                "SELECT input_fingerprint=encode(sha256(convert_to(roadmap_inputs->>'inputs','UTF8')),'hex') FROM lockin.enrollments WHERE id=:id"
            ),
            {"id": result.id},
        )


def test_learning_enrollment_lifecycle_and_one_open_slot(learning_db) -> None:
    engine, _, user, role, _, _, _, _ = learning_db
    capture = _capture(engine, role.id)
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(s, user, capture=capture) as scope,
    ):
        initial = learning.enroll_student(scope, key="enroll")
        paused = learning.pause_enrollment(
            scope, initial.id, expected_revision=1, key="pause"
        )
        assert paused.status == "paused"
        with pytest.raises(LearningError, match="open_enrollment_exists"):
            learning.enroll_student(scope, key="second")
        resumed = learning.resume_enrollment(
            scope, initial.id, expected_revision=2, key="resume"
        )
        assert (
            resumed.input_fingerprint == initial.input_fingerprint
            and resumed.status == "active"
        )
        completed = learning.complete_enrollment(
            scope, initial.id, expected_revision=3, key="finish"
        )
        assert completed.status == "completed" and completed.completed_at
        with pytest.raises(LearningError, match="enrollment_transition_invalid"):
            learning.resume_enrollment(
                scope, initial.id, expected_revision=4, key="bad-resume"
            )
        second = learning.enroll_student(scope, key="new-history")
        assert second.id != initial.id
        ended = learning.discontinue_enrollment(
            scope, second.id, expected_revision=1, key="discontinue"
        )
        assert ended.status == "discontinued" and ended.discontinued_at


def test_learning_concurrent_enrollment_creation(learning_db) -> None:
    engine, _, user, role, _, _, _, _ = learning_db
    capture = _capture(engine, role.id)
    barrier = Barrier(2)

    def create(key):
        try:
            with Session(engine) as s, s.begin():
                barrier.wait(timeout=10)
                with learning.synthetic_student_scope(
                    s, user, capture=capture
                ) as scope:
                    return learning.enroll_student(scope, key=key).id
        except LearningError as error:
            return str(error)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(create, key) for key in ("first", "second")]
        results = [f.result(timeout=15) for f in futures]
    assert results.count("open_enrollment_exists") == 1
    with Session(engine) as s, s.begin():
        assert (
            s.scalar(
                text(
                    "SELECT count(*) FROM lockin.enrollments WHERE user_id=:u AND status IN ('active','paused')"
                ),
                {"u": user},
            )
            == 1
        )
        assert (
            s.scalar(
                text(
                    "SELECT count(*) FROM lockin.outbox WHERE event_type='learning.enrollment.created'"
                )
            )
            == 1
        )


@pytest.mark.parametrize(
    "account_state", ["pending", "suspended", "deletion_pending", "deleted"]
)
def test_learning_ineligible_accounts(learning_db, account_state: str) -> None:
    engine, _, _, _, quiz, _, _, _ = learning_db
    with Session(engine) as s, s.begin():
        other = _student(s, active=False)
        if account_state != "pending":
            transition_account(s, other, "active", expected_epoch=0)
            if account_state == "deleted":
                transition_account(s, other, "deletion_pending", expected_epoch=1)
                # Owner-only synthetic terminal fixture; no deletion workflow exists.
                s.execute(
                    text(
                        "UPDATE lockin.app_users SET status='deleted',auth_epoch=auth_epoch+1 WHERE id=:u"
                    ),
                    {"u": other},
                )
            else:
                transition_account(s, other, account_state, expected_epoch=1)
    with (
        Session(engine) as s,
        s.begin(),
        pytest.raises(LearningError),
        learning.synthetic_student_scope(s, other, content_version_ids=(quiz.id,)),
    ):
        pytest.fail("ineligible student must not receive a scope")


def test_learning_ownership_bound_capability_and_cleanup(learning_db) -> None:
    engine, _, user, role, quiz, _, _, _ = learning_db
    with Session(engine) as s, s.begin():
        other = _student(s)
        forged = load_synthetic_actor(s, user)
        with pytest.raises(LearningError, match="bound_student_scope_required"):
            learning.start_learning_activity(
                cast(learning.StudentScope, forged), quiz.id, key="forged"
            )
    capture = _capture(engine, role.id)
    with Session(engine) as s, s.begin():
        with learning.synthetic_student_scope(
            s, user, capture=capture, content_version_ids=(quiz.id,)
        ) as scope:
            enrolled = learning.enroll_student(scope, key="enroll")
            learning.start_learning_activity(scope, quiz.id, key="start")
            with pytest.raises(LearningError, match="bound_student_scope_required"):
                learning.get_enrollment(replace(scope), enrolled.id)
        assert s.scalar(text("SELECT current_setting('lockin.actor_id',true)")) == ""
        with pytest.raises(LearningError, match="bound_student_scope_required"):
            learning.get_enrollment(scope, enrolled.id)
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(s, other) as scope,
    ):
        with pytest.raises(ValueError, match="enrollment_unavailable"):
            learning.get_enrollment(scope, enrolled.id)
        assert learning.get_learning_history(scope).items == ()


def test_learning_capture_retirement_and_replacement_rejected(learning_db) -> None:
    engine, _, user, role, quiz, author, reviewer, _ = learning_db
    captured = _capture(engine, role.id)
    with Session(engine) as s, s.begin():
        replacement = c.clone_content_version(s, quiz.id, author_id=author)
        replacement = set_assessment_spec(
            s, replacement.id, answer_spec(), expected_revision=1
        )
        _publish(s, replacement, reviewer, current=quiz.id)
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(s, user, capture=captured) as scope,
    ):
        with pytest.raises(LearningError, match="capture_stale"):
            learning.enroll_student(scope, key="stale")
        assert s.scalar(text("SELECT count(*) FROM lockin.enrollments")) == 0
        assert s.scalar(text("SELECT count(*) FROM lockin.idempotency_keys")) == 0
    fresh = _capture(engine, role.id)
    with Session(engine) as s, s.begin():
        graph.retire(s, role.graph_id)
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(s, user, capture=fresh) as scope,
        pytest.raises(LearningError, match="capture_stale"),
    ):
        learning.enroll_student(scope, key="retired-graph")


def test_learning_snapshot_replay_after_role_and_content_retirement(
    learning_db,
) -> None:
    engine, _, user, role, quiz, _, _, _ = learning_db
    original = _capture(engine, role.id)
    expected = build_roadmap(original)
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(s, user, capture=original) as scope,
    ):
        enrollment = learning.enroll_student(scope, key="enroll")
        learning.pause_enrollment(
            scope, enrollment.id, expected_revision=1, key="pause"
        )
    with Session(engine) as s, s.begin():
        retire_content(s, quiz.id, expected_revision=quiz.revision)
        roles.retire_role_version(s, role.id, expected_revision=role.revision)
        graph.retire(s, role.graph_id)
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(s, user, capture=original) as scope,
    ):
        stored = s.scalar(
            select(Enrollment.roadmap_inputs).where(Enrollment.id == enrollment.id)
        )
        assert stored is not None
        assert build_roadmap(decode_snapshot(stored)) == expected
        replay = learning.enroll_student(scope, key="enroll")
        assert (
            replay.replayed and replay.status == "paused" and replay.id == enrollment.id
        )
        resumed = learning.resume_enrollment(
            scope, enrollment.id, expected_revision=2, key="resume"
        )
        assert resumed.input_fingerprint == expected.input_fingerprint
        summary = get_roadmap_progress(scope, enrollment.id)
        assert summary.overall.currently_available_ids == ()
        with pytest.raises(LearningError, match="content_ineligible"):
            learning.start_learning_activity(scope, quiz.id, key="unavailable")


def test_learning_exploration_preserves_active_enrollment(learning_db) -> None:
    engine, _, user, role, _, _, _, skills = learning_db
    baseline = _capture(engine, role.id)
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(s, user, capture=baseline) as scope,
    ):
        enrollment = learning.enroll_student(scope, key="enroll")
    target = _capture(engine, role.id, (skills[2],))
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(s, user, capture=target) as scope,
    ):
        assert (
            learning.list_available_careers(scope).items[0].role_version_id == role.id
        )
        preview = learning.explore_career(
            scope, key="explore", baseline_enrollment_id=enrollment.id
        )
        assert preview.comparison.additional_skill_ids == (skills[2],)
        assert preview.roadmap == build_roadmap(target)
        assert len(preview.roadmap.semesters) == 8
        assert learning.get_exploration(scope, preview.id) == preview
        assert len(preview.comparison.shared_skill_ids) == 2
        assert learning.get_enrollment(scope, enrollment.id) == enrollment
        assert learning.explore_career(
            scope, key="explore", baseline_enrollment_id=enrollment.id
        ).replayed
        assert s.scalar(text("SELECT count(*) FROM lockin.career_explorations")) == 1
        with pytest.raises(IntegrityError), s.begin_nested():
            s.execute(
                text("DELETE FROM lockin.career_explorations WHERE id=:id"),
                {"id": preview.id},
            )
    with Session(engine) as s, s.begin():
        other = _student(s)
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(s, other) as scope,
        pytest.raises(ValueError, match="exploration_unavailable"),
    ):
        learning.get_exploration(scope, preview.id)


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_learning_standalone_all_content_kinds(learning_db, kind: str) -> None:
    engine, _, user, role, quiz, author, reviewer, skills = learning_db
    with Session(engine) as s, s.begin():
        resource = (
            quiz
            if kind == "quiz"
            else _other_resource(
                s, kind, author, reviewer, role.graph_id, skills[1], quiz
            )
        )
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(resource.id,)
        ) as scope,
    ):
        started = learning.start_learning_activity(scope, resource.id, key="start")
        assert started.status == "in_progress"
        if kind == "video":
            updated = learning.record_video_progress(
                scope,
                resource.id,
                duration_ms=120000,
                position_ms=120000,
                intervals=((0, 60000), (50000, 120000)),
                expected_revision=1,
                key="watch",
            )
            assert (
                isinstance(updated.state, VideoState)
                and updated.state.watched_ms == 120000
            )
        else:
            updated = learning.update_learning_progress(
                scope, resource.id, resume_marker=0, expected_revision=1, key="update"
            )
        complete = learning.complete_learning_activity(
            scope, resource.id, expected_revision=updated.revision, key="complete"
        )
        assert (
            complete.status == "completed"
            and complete.completed_at
            and complete.activity_count == 3
        )
        assert len(learning.get_learning_history(scope).items) == 1
        assert s.scalar(text("SELECT count(*) FROM lockin.enrollments")) == 0
        assert (
            s.scalar(
                text(
                    "SELECT count(*) FROM lockin.outbox WHERE event_type='learning.resource.completed'"
                )
            )
            == 1
        )
        assert not any(
            name in asdict(complete)
            for name in ("score", "mastery", "readiness", "answer")
        )


def test_learning_video_seeks_replay_and_monotone_completion(learning_db) -> None:
    engine, _, user, role, quiz, author, reviewer, skills = learning_db
    with Session(engine) as s, s.begin():
        video = _other_resource(
            s, "video", author, reviewer, role.graph_id, skills[1], quiz
        )
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(video.id,)
        ) as scope,
    ):
        learning.start_learning_activity(scope, video.id, key="start")
        end = learning.record_video_progress(
            scope,
            video.id,
            duration_ms=120000,
            position_ms=120000,
            intervals=(),
            expected_revision=1,
            key="seek",
        )
        assert isinstance(end.state, VideoState)
        assert end.state.watched_ms == 0
        with pytest.raises(LearningError, match="video_coverage_incomplete"):
            learning.complete_learning_activity(
                scope, video.id, expected_revision=2, key="too-early"
            )
        watched = learning.record_video_progress(
            scope,
            video.id,
            duration_ms=120000,
            position_ms=0,
            intervals=((60000, 120000), (0, 70000)),
            expected_revision=2,
            key="watch",
        )
        replay = learning.record_video_progress(
            scope,
            video.id,
            duration_ms=120000,
            position_ms=0,
            intervals=((0, 120000),),
            expected_revision=2,
            key="watch",
        )
        assert replay.replayed and replay.activity_count == watched.activity_count == 3
        completed = learning.complete_learning_activity(
            scope, video.id, expected_revision=3, key="finish"
        )
        rewind = learning.record_video_progress(
            scope,
            video.id,
            duration_ms=120000,
            position_ms=0,
            intervals=((0, 1000),),
            expected_revision=4,
            key="rewatch",
        )
        assert (
            rewind.status == "completed"
            and rewind.completed_at == completed.completed_at
        )
        assert isinstance(rewind.state, VideoState)
        assert (
            rewind.state.watched_ms == 120000 and rewind.state.playback_position_ms == 0
        )
        old_response = learning.complete_learning_activity(
            scope, video.id, expected_revision=3, key="finish"
        )
        assert (
            old_response.replayed
            and old_response.revision == 5
            and old_response.activity_count == 5
        )
        with pytest.raises(LearningError, match="idempotency_conflict"):
            learning.record_video_progress(
                scope,
                video.id,
                duration_ms=120000,
                position_ms=1,
                intervals=((0, 120000),),
                expected_revision=2,
                key="watch",
            )
        assert (
            s.scalar(
                text(
                    "SELECT count(*) FROM lockin.outbox WHERE event_type='learning.resource.completed'"
                )
            )
            == 1
        )


def test_learning_stale_and_concurrent_progress_updates(learning_db) -> None:
    engine, _, user, _, quiz, _, _, _ = learning_db
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id,)
        ) as scope,
    ):
        learning.start_learning_activity(scope, quiz.id, key="start")
    barrier = Barrier(2)

    def update(key):
        try:
            with Session(engine) as s, s.begin():
                barrier.wait(timeout=10)
                with learning.synthetic_student_scope(
                    s, user, content_version_ids=(quiz.id,)
                ) as scope:
                    return learning.update_learning_progress(
                        scope, quiz.id, resume_marker=1, expected_revision=1, key=key
                    ).revision
        except LearningError as error:
            return str(error)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(update, key) for key in ("one", "two")]
        values = [f.result(timeout=15) for f in futures]
    assert sorted(map(str, values)) == ["2", "stale_revision"]
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id,)
        ) as scope,
    ):
        row = learning.get_learning_history(scope).items[0]
        assert row.activity_count == 2 and row.revision == 2
        with pytest.raises(LearningError, match="stale_revision"):
            learning.update_learning_progress(
                scope, quiz.id, resume_marker=0, expected_revision=1, key="late"
            )


def test_learning_retirement_replacement_history_and_resume(learning_db) -> None:
    engine, _, user, _role, quiz, author, reviewer, _skills = learning_db
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id,)
        ) as scope,
    ):
        learning.start_learning_activity(scope, quiz.id, key="start")
        assert learning.get_resume_candidates(scope).items[0].version_id == quiz.id
    with Session(engine) as s, s.begin():
        replacement = c.clone_content_version(s, quiz.id, author_id=author)
        replacement = set_assessment_spec(
            s, replacement.id, answer_spec(), expected_revision=1
        )
        fresh = _publish(s, replacement, reviewer, current=quiz.id)
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id, fresh.id)
        ) as scope,
    ):
        history = learning.get_learning_history(scope).items
        assert (
            len(history) == 1
            and history[0].version_id == quiz.id
            and not history[0].currently_eligible
        )
        assert learning.get_resume_candidates(scope).items == ()
        replay = learning.start_learning_activity(scope, quiz.id, key="start")
        assert (
            replay.replayed
            and not replay.currently_eligible
            and replay.activity_count == 1
        )
        with pytest.raises(LearningError, match="content_ineligible"):
            learning.complete_learning_activity(
                scope, quiz.id, expected_revision=1, key="retired"
            )
        new = learning.start_learning_activity(scope, fresh.id, key="new")
        assert (
            new.status == "in_progress"
            and new.revision == 1
            and new.completed_at is None
        )


def test_learning_roadmap_shared_resource_and_optional_activity(learning_db) -> None:
    engine, _, user, role, quiz, author, reviewer, skills = learning_db
    with Session(engine) as s, s.begin():
        draft = _quiz(s, author, role.graph_id, skills[1])
        draft = c.replace_content_skills(
            s,
            draft.id,
            [c.TaughtSkill(v, Decimal(1)) for v in skills],
            expected_revision=draft.revision,
        )
        shared = _publish(s, draft, reviewer)
    captured = _capture(engine, role.id, (skills[2],))
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(s, user, capture=captured) as scope,
    ):
        enrolled = learning.enroll_student(scope, key="enroll")
        before = get_roadmap_progress(scope, enrolled.id)
        assert len(before.semesters) == 8 and before.overall.total_resource_count == 2
        assert not before.overall.all_pinned_resources_completed
        for version in (quiz.id, shared.id):
            learning.start_learning_activity(scope, version, key="start-" + version.hex)
            learning.complete_learning_activity(
                scope, version, expected_revision=1, key="done-" + version.hex
            )
        after = get_roadmap_progress(scope, enrolled.id)
        assert after.overall.all_pinned_resources_completed
        assert (
            after.overall.activity_count == 4
            and len(after.overall.completed_resource_ids) == 2
        )
        assert after.semesters[0].resources.total_resource_count == 2
        assert after.semesters[7].resources.total_resource_count == 1
        assert after.shared_mandatory_optional_count == 1
        assert after.declared_effort.total_minutes == 180
        assert after.missing_resource_skill_ids == ()


def test_learning_empty_and_missing_resource_paths_not_complete(learning_db) -> None:
    engine, _, user, role, quiz, _, _, skills = learning_db
    with Session(engine) as s, s.begin():
        retire_content(s, quiz.id, expected_revision=quiz.revision)
    captured = _capture(engine, role.id, (skills[2],))
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(s, user, capture=captured) as scope,
    ):
        enrolled = learning.enroll_student(scope, key="enroll")
        result = get_roadmap_progress(scope, enrolled.id)
        assert result.overall.total_resource_count == 0
        assert not result.overall.all_pinned_resources_completed
        assert len(result.missing_resource_skill_ids) == 3
        assert all(
            not m.resources.all_pinned_resources_completed for m in result.semesters
        )


@pytest.mark.parametrize(
    "journey",
    [
        "Python programming",
        "Data structures and algorithms",
        "Full-stack web development",
    ],
)
def test_learning_synthetic_journeys(learning_db, journey: str) -> None:
    engine, _, user, role, quiz, author, reviewer, skills = learning_db
    with Session(engine) as s, s.begin():
        lesson = _other_resource(
            s, "lesson", author, reviewer, role.graph_id, skills[1], quiz
        )
        video = _other_resource(
            s, "video", author, reviewer, role.graph_id, skills[1], quiz
        )
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(lesson.id, video.id)
        ) as scope,
    ):
        learning.start_learning_activity(scope, lesson.id, key="lesson")
        learning.update_learning_progress(
            scope, lesson.id, resume_marker=1, expected_revision=1, key="example"
        )
        learning.complete_learning_activity(
            scope, lesson.id, expected_revision=2, key="lesson-done"
        )
        learning.start_learning_activity(scope, video.id, key="video")
        learning.record_video_progress(
            scope,
            video.id,
            duration_ms=120000,
            position_ms=60000,
            intervals=((0, 60000),),
            expected_revision=1,
            key="watch",
        )
        resume = learning.get_resume_candidates(scope).items
        assert len(resume) == 1 and resume[0].version_id == video.id
        assert len(learning.get_learning_history(scope).items) == 2


def test_learning_atomic_rollback_idempotency_and_events(learning_db) -> None:
    engine, _, user, role, quiz, _, _, _ = learning_db
    capture = _capture(engine, role.id)
    with Session(engine) as s:
        with (
            pytest.raises(RuntimeError, match="synthetic interruption"),
            s.begin(),
            learning.synthetic_student_scope(s, user, capture=capture) as scope,
        ):
            learning.enroll_student(scope, key="enroll")
            learning.complete_learning_activity(
                scope, quiz.id, expected_revision=0, key="complete"
            )
            raise RuntimeError("synthetic interruption")
        with s.begin():
            for table in (*TABLES, "idempotency_keys", "outbox"):
                assert s.scalar(text(f"SELECT count(*) FROM lockin.{table}")) == 0


def test_learning_private_projection_and_bounded_history_queries(learning_db) -> None:
    engine, _, user, role, quiz, author, reviewer, skills = learning_db
    with Session(engine) as s, s.begin():
        problem = _other_resource(
            s, "problem", author, reviewer, role.graph_id, skills[1], quiz
        )
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id, problem.id)
        ) as scope,
    ):
        learning.start_learning_activity(scope, quiz.id, key="quiz")
        learning.start_learning_activity(scope, problem.id, key="problem")
        statements = []

        def record(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement)

        event.listen(s.connection(), "before_cursor_execute", record)
        page = learning.get_learning_history(scope, limit=1)
        first_count = len(statements)
        second = learning.get_learning_history(scope, cursor=page.next_cursor, limit=1)
        assert page.next_cursor and len(second.items) == 1
        assert first_count == 15
        assert len(statements) == 2 * first_count
        statements.clear()
        batch = learning.get_learning_history(scope, limit=100)
        assert len(batch.items) == 2
        assert len(statements) == first_count
        print(
            f"history client statements per page={first_count}; same for one or two resources"
        )
        rendered = repr(asdict(page)) + repr(asdict(second))
        for forbidden in (
            "Synthetic answer",
            "Synthetic hidden",
            "reviewer_id",
            "scoring_spec",
            "correct_answers",
            "expected_output",
            "private reviewer note",
        ):
            assert forbidden not in rendered
        with pytest.raises(ValueError, match="limit_invalid"):
            learning.get_learning_history(scope, limit=101)


def test_learning_runtime_permission_fence_and_reprovision(learning_db) -> None:
    engine, infra, _, _, _, _, _, _ = learning_db
    migration = make_url(infra.migration.migration_database_url.get_secret_value())
    runtime = make_url(infra.settings.application_database_url.get_secret_value())
    assert migration.password and runtime.password
    with engine.begin() as c0:
        for table in TABLES:
            c0.execute(
                text("GRANT SELECT ON lockin." + table + " TO lockin_app,PUBLIC")
            )
        c0.execute(
            text(
                "GRANT SELECT (roadmap_inputs) ON lockin.enrollments TO lockin_app,PUBLIC"
            )
        )
    with admin_connection(infra.admin_values, migration.database) as connection:
        provision_database(connection, migration.password, runtime.password)
        provision_database(connection, migration.password, runtime.password)
    with engine.begin() as c0:
        for table in TABLES:
            assert c0.execute(
                text(
                    "SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid=CAST(:n AS regclass)"
                ),
                {"n": "lockin." + table},
            ).one() == (True, False)
            assert (
                c0.scalar(
                    text(
                        "SELECT count(*) FROM information_schema.column_privileges WHERE table_schema='lockin' AND table_name=:n AND grantee IN ('lockin_app','PUBLIC')"
                    ),
                    {"n": table},
                )
                == 0
            )
        for function in FUNCTIONS:
            assert (
                c0.scalar(
                    text("SELECT has_function_privilege('lockin_app',:fn,'EXECUTE')"),
                    {"fn": "lockin." + function},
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
        for table in TABLES:
            with app.connect() as connection, pytest.raises(DBAPIError) as failure:
                connection.execute(text("SELECT * FROM lockin." + table))
            assert getattr(failure.value.orig, "sqlstate", None) == "42501"
    finally:
        app.dispose()


def test_learning_migration_cycle_preserves_catalog_and_operations(learning_db) -> None:
    engine, infra, _, role, quiz, _, _, _ = learning_db
    alembic_command.check(infra.alembic())
    alembic_command.downgrade(infra.alembic(), "0010")
    with engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT version_num FROM lockin.alembic_version"))
            == "0010"
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM pg_tables WHERE schemaname='lockin'")
            )
            == 26
        )
        assert (
            connection.scalar(
                text("SELECT id FROM lockin.role_versions WHERE id=:id"),
                {"id": role.id},
            )
            == role.id
        )
        assert (
            connection.scalar(
                text("SELECT id FROM lockin.content_versions WHERE id=:id"),
                {"id": quiz.id},
            )
            == quiz.id
        )
        assert (
            connection.scalar(
                text("SELECT extversion FROM pg_extension WHERE extname='vector'")
            )
            == "0.8.7"
        )
    alembic_command.upgrade(infra.alembic(), "head")
    alembic_command.upgrade(infra.alembic(), "head")
    alembic_command.check(infra.alembic())
    with engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT version_num FROM lockin.alembic_version"))
            == "0017"
        )
        assert (
            connection.scalar(
                text("SELECT count(*) FROM pg_tables WHERE schemaname='lockin'")
            )
            == 44
        )


def test_learning_snapshot_database_quota_and_storage(learning_db) -> None:
    engine, _, user, role, _, _, _, _ = learning_db
    capture = _capture(engine, role.id)
    snapshot = encode_snapshot(capture)
    canonical = snapshot["inputs"]
    assert isinstance(canonical, str)
    payload = json.loads(canonical)
    payload["padding"] = "x" * (32 * 1024 * 1024)
    oversized = json.dumps(payload, separators=(",", ":"), sort_keys=True)
    with Session(engine) as s, s.begin():
        with pytest.raises(IntegrityError) as failed, s.begin_nested():
            s.execute(
                insert(Enrollment).values(
                    user_id=user,
                    role_version_id=role.id,
                    graph_version_id=role.graph_id,
                    selected_optional_skill_ids=[],
                    algorithm_version=capture.algorithm_version,
                    ranking_version=capture.ranking_version,
                    input_fingerprint=sha256(oversized.encode()).hexdigest(),
                    roadmap_inputs={"schema_version": 1, "inputs": oversized},
                )
            )
        assert isinstance(failed.value.orig, psycopg.Error)
        assert failed.value.orig.diag.constraint_name == "ck_enrollments_snapshot_bound"
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(s, user, capture=capture) as scope,
    ):
        enrolled = learning.enroll_student(scope, key="bounded")
        sizes = s.execute(
            text(
                "SELECT octet_length(roadmap_inputs::text),pg_column_size(roadmap_inputs) FROM lockin.enrollments WHERE id=:id"
            ),
            {"id": enrolled.id},
        ).one()
        print(
            f"synthetic catalog snapshot: JSONB text bytes={sizes[0]} stored datum bytes={sizes[1]}"
        )
        assert 0 < sizes[1] <= sizes[0] < 33554432
        assert enrolled.input_fingerprint == input_fingerprint(capture)


@pytest.mark.parametrize("eligibility", ["draft", "retired", "reviewer_suspended"])
def test_learning_current_eligibility_rejected(learning_db, eligibility: str) -> None:
    from .test_content_integration import _draft

    engine, _, user, role, quiz, author, reviewer, skills = learning_db
    with Session(engine) as s, s.begin():
        if eligibility == "draft":
            target = _draft(s, "lesson", author, role.graph_id, skills[1]).id
        else:
            target = quiz.id
            if eligibility == "retired":
                retire_content(s, quiz.id, expected_revision=quiz.revision)
            else:
                transition_account(s, reviewer, "suspended", expected_epoch=1)
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(target,)
        ) as scope,
    ):
        with pytest.raises(LearningError, match="content_ineligible"):
            learning.start_learning_activity(scope, target, key="unavailable")
        assert s.scalar(text("SELECT count(*) FROM lockin.lesson_progress")) == 0
        assert s.scalar(text("SELECT count(*) FROM lockin.idempotency_keys")) == 0


def test_learning_database_state_and_completion_guards(learning_db) -> None:
    engine, _, user, role, quiz, author, reviewer, skills = learning_db
    with Session(engine) as s, s.begin():
        video = _other_resource(
            s, "video", author, reviewer, role.graph_id, skills[1], quiz
        )
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(video.id,)
        ) as scope,
    ):
        learning.start_learning_activity(scope, video.id, key="start")
        for change in (
            "progress_state=jsonb_set(progress_state,'{playback_position_ms}','120001')",
            "progress_state=jsonb_set(progress_state,'{duration_ms}','1')",
            "progress_state=jsonb_set(progress_state,'{private_notes}','true')",
            "progress_state=jsonb_set(progress_state,'{watched_intervals}','[[0,1],[1,2]]')",
            "progress_state=jsonb_set(progress_state,'{extra}',to_jsonb(repeat('x',65536)))",
            "status='completed'",
        ):
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(
                    text(
                        "UPDATE lockin.lesson_progress SET revision=revision+1,activity_count=activity_count+1,"
                        + change
                        + " WHERE user_id=:u AND version_id=:v"
                    ),
                    {"u": user, "v": video.id},
                )
        watched = learning.record_video_progress(
            scope,
            video.id,
            duration_ms=120000,
            position_ms=60000,
            intervals=((0, 60000),),
            expected_revision=1,
            key="watch",
        )
        assert watched.revision == 2
        with pytest.raises(IntegrityError), s.begin_nested():
            s.execute(
                text(
                    "UPDATE lockin.lesson_progress SET revision=3,activity_count=3,progress_state=jsonb_set(progress_state,'{watched_intervals}','[]') WHERE user_id=:u AND version_id=:v"
                ),
                {"u": user, "v": video.id},
            )
        with pytest.raises(LearningError, match="video_duration_or_position_invalid"):
            learning.record_video_progress(
                scope,
                video.id,
                duration_ms=1000,
                position_ms=0,
                intervals=(),
                expected_revision=2,
                key="wrong-duration",
            )
