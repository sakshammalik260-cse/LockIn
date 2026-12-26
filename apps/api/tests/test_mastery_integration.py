"""FR-09/13/19, NFR-01/03/06/08: real PostgreSQL authoritative mastery."""

from __future__ import annotations

import json
import platform
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict
from datetime import timedelta
from decimal import Decimal
from inspect import unwrap
from pathlib import Path
from threading import Barrier, Event
from time import perf_counter
from uuid import uuid4

import pytest
from alembic import command as alembic_command
from sqlalchemy import create_engine, event, insert, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from lockin_api.application.workflows import assessment_engine as ae
from lockin_api.application.workflows import evidence_mastery as workflow
from lockin_api.application.workflows import student_learning as learning
from lockin_api.application.workflows.content_governance import (
    retire_content,
    set_assessment_spec,
)
from lockin_api.catalog import content, graph
from lockin_api.catalog.content_payloads import validate_payload
from lockin_api.catalog.governance_contracts import AnswerSpec
from lockin_api.catalog.models import ContentItem, ContentSkill, ContentVersion
from lockin_api.db.base import Base
from lockin_api.db.provision import admin_connection, provision_database
from lockin_api.identity.service import transition_account
from lockin_api.intelligence import bkt, service
from lockin_api.intelligence.contracts import (
    MasteryError,
    Parameters,
    Provenance,
    SourceProof,
    fingerprint,
)
from lockin_api.intelligence.models import EvidenceEvent, ModelVersion
from lockin_api.learning import assessments
from lockin_api.learning.assessment_contracts import (
    AnswerInput,
    AssessmentError,
    GradingResultEnvelope,
    StoredQuestionOutcome,
    encode_grading_result,
    encode_submission,
)
from lockin_api.learning.models import Attempt, QuestionKey
from lockin_api.learning.scoring import (
    rule_from_answer_spec,
    score_assessment,
    validate_submission_against_spec,
)

from .assessment_fixtures import synthetic_domain_fixtures
from .content_fixtures import LICENSE, content_body
from .governance_fixtures import answer_spec
from .test_assessment_integration import _student
from .test_assessment_integration import assessment_db as assessment_db_fixture
from .test_content_integration import _draft
from .test_governance_integration import _publish, _quiz
from .test_student_learning_integration import _capture

pytestmark = pytest.mark.integration


@pytest.fixture
def mastery_db():
    fixture = unwrap(assessment_db_fixture)()
    world = next(fixture)
    with Session(world[0]) as s, s.begin():
        model = service.register_model_version(s, "synthetic-v1", Parameters())
    try:
        yield (*world, model)
    finally:
        fixture.close()


def _answer(correct=True):
    return {
        "main": {
            "answer_type": "short_answer",
            "value": "Synthetic answer" if correct else "Incorrect synthetic answer",
        }
    }


def _attempt(
    db,
    *,
    correct=True,
    hints=0,
    mode="independent",
    combined=True,
    quiz=None,
    model=None,
):
    engine, _, user, _, default, _, _, _, _, default_model = db
    quiz = quiz or default
    model = model or default_model
    key = uuid4().hex
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id,)
        ) as scope,
    ):
        att = ae.start_assessment(scope, quiz.id, mode=mode, key="start-" + key)
        if hints:
            att = ae.record_assessment_hint(
                scope, att.id, expected_revision=att.revision, key="hint-" + key
            )
        if combined:
            return workflow.submit_grade_and_record_evidence(
                scope,
                att.id,
                model.id,
                answers=_answer(correct),
                expected_attempt_revision=att.revision,
                key="grade-" + key,
            )
        return ae.submit_and_grade_assessment(
            scope,
            att.id,
            answers=_answer(correct),
            expected_revision=att.revision,
            key="grade-" + key,
        )


def _backfill(db, result, *, model=None, key=None, expected_revision=None):
    engine, _, user, _, _, _, _, _, _, default_model = db
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(result.version_id,)
        ) as scope,
    ):
        return workflow.record_assessment_evidence(
            scope,
            result.attempt_id,
            (model or default_model).id,
            key=key or uuid4().hex,
            expected_revision=expected_revision,
        )


def _another_quiz(db, *, multi=False):
    engine, _, _, role, _, _, author, reviewer, skills, _ = db
    with Session(engine) as s, s.begin():
        draft = _quiz(s, author, role.graph_id, skills[1])
        if multi:
            body = draft.body.model_dump(mode="json")
            body["objectives"][0]["skill_ids"].append(str(skills[2]))
            item = content.create_content_item(
                s, kind="quiz", slug="multi-" + uuid4().hex
            )
            draft = content.create_content_draft(
                s,
                item.id,
                author_id=author,
                title=draft.title,
                body=body,
                license=draft.license,
                source_url=draft.source_url,
                skills=(content.TaughtSkill(skills[1]), content.TaughtSkill(skills[2])),
            )
            draft = set_assessment_spec(
                s, draft.id, answer_spec(), expected_revision=draft.revision
            )
        return _publish(s, draft, reviewer)


def _values(proof: SourceProof):
    return {
        n: getattr(proof, n)
        for n in (
            "user_id",
            "skill_id",
            "attempt_id",
            "item_id",
            "content_version_id",
            "correct",
            "independent",
            "occurred_at",
        )
    } | {"source_id": proof.attempt_id, "provenance": proof.provenance.encode()}


def test_mastery_model_configuration_canonical_and_immutable(mastery_db) -> None:
    engine, _, _, _, _, _, _, _, _, model = mastery_db
    with Session(engine) as s, s.begin():
        same = service.register_model_version(
            s, "synthetic-v1", Parameters(initial_mastery=Decimal(".30000"))
        )
        assert same == model
        cfg = dict(reversed(list(model.parameters.config().items())))
        assert (
            s.scalar(
                text(
                    "SELECT encode(sha256(convert_to(lockin.mastery_canonical(CAST(:c AS jsonb)),'UTF8')),'hex')"
                ),
                {"c": json.dumps(cfg)},
            )
            == model.config_fingerprint
        )
        for bad in (
            cfg | {"lifecycle_state": "production"},
            cfg | {"implementation_version": "removed-v0"},
            cfg | {"parameters": dict(cfg["parameters"]) | {"slip": "0.10"}},
        ):
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(
                    insert(ModelVersion).values(
                        family="bkt",
                        version=uuid4().hex,
                        config=bad,
                        config_fingerprint=fingerprint(bad),
                    )
                )
        with pytest.raises(MasteryError, match="model_version_conflict"):
            service.register_model_version(
                s, "synthetic-v1", Parameters(guess=Decimal(".4"))
            )
        for stmt in (
            "UPDATE lockin.model_versions SET version='changed'",
            "DELETE FROM lockin.model_versions",
            "TRUNCATE lockin.model_versions CASCADE",
        ):
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(text(stmt))
        assert service.get_model_version(s, model.id) == model


def test_mastery_evidence_constraints_owner_and_exact_provenance(mastery_db) -> None:
    result = _attempt(mastery_db, combined=False, correct=False)
    engine, _, user, _, quiz, _, _, _, skills, model = mastery_db
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id,)
        ) as scope,
    ):
        proof = workflow._proof(scope, result.attempt_id)
        assert isinstance(proof, SourceProof) and proof.correct is False
        good = _values(proof)
        wrong_user = _student(s)
        changes = (
            {"source_id": uuid4()},
            {"question_id": "other"},
            {"source_type": "judge"},
            {"item_id": None},
            {"user_id": wrong_user},
            {"skill_id": skills[2]},
            {"content_version_id": uuid4()},
            {"correct": True},
            {"independent": False},
            {"occurred_at": proof.occurred_at - timedelta(seconds=1)},
            {"provenance": proof.provenance.encode() | {"raw_answer": "forbidden"}},
            {"provenance": proof.provenance.encode() | {"hints_used": 1}},
            {"provenance": {"schema_version": 1, "padding": "x" * 16385}},
        )
        for change in changes:
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(insert(EvidenceEvent).values(**(good | change)))
        admitted = workflow.record_assessment_evidence(
            scope, result.attempt_id, model.id, key="valid-wrong"
        )
        assert admitted.evidence is not None and not admitted.evidence.correct
        assert admitted.estimate is not None
        assert admitted.estimate.probability == bkt.replay((False,), model.parameters)
        assert admitted.evidence.recorded_at >= admitted.evidence.occurred_at
        assert admitted.evidence.provenance.earned_points == "0.000000"


def test_mastery_append_only_evidence_and_estimate_revision_guard(mastery_db) -> None:
    result = _attempt(mastery_db)
    engine, _, user, _, _, _, _, _, skills, model = mastery_db
    with Session(engine) as s, s.begin():
        for stmt in (
            "UPDATE lockin.evidence_events SET correct=false",
            "DELETE FROM lockin.evidence_events",
            "TRUNCATE lockin.evidence_events CASCADE",
            "UPDATE lockin.skill_estimates SET revision=revision+1,probability=0.5",
            "UPDATE lockin.skill_estimates SET revision=revision+1,evidence_count=99,evidence_fingerprint=repeat('0',64)",
            "DELETE FROM lockin.skill_estimates",
        ):
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(text(stmt))
        old = service.get_skill_estimate(s, user, skills[1], model.id)
        assert old == result.admission.estimate
        assert (
            service.update_skill_estimate(
                s, user, skills[1], model.id, expected_revision=old.revision
            )
            == old
        )
        with pytest.raises(MasteryError, match="stale_revision"):
            service.update_skill_estimate(
                s, user, skills[1], model.id, expected_revision=0
            )


def test_mastery_assisted_modes_and_lifetime_item_deduplication(mastery_db) -> None:
    assisted = _attempt(mastery_db, hints=1)
    assert (
        assisted.admission.evidence.correct
        and not assisted.admission.evidence.independent
    )
    assert assisted.admission.estimate.probability is None
    for mode in ("practice", "diagnostic", "revision"):
        excluded = _attempt(mastery_db, mode=mode, correct=False)
        assert excluded.admission.reason == "non_independent_mode"
        assert excluded.admission.estimate.evidence_count == 0
    incorrect = _attempt(mastery_db, correct=False)
    repeated = _attempt(mastery_db, correct=True)
    assert (
        incorrect.admission.evidence.independent
        and not incorrect.admission.evidence.correct
    )
    assert repeated.admission.reason == "independent_item_already_recorded"
    engine, _, user, _, _, _, _, _, skills, model = mastery_db
    with Session(engine) as s, s.begin():
        diagnostic = service.get_mastery_diagnostics(s, user, skills[1], model.id)
        assert diagnostic.summary.independent_count == 1
        assert (
            diagnostic.summary.assisted_count == 1
            and diagnostic.summary.other_excluded_count == 3
        )
        assert len(diagnostic.changes) == 1 and len(diagnostic.excluded) == 4
        assert diagnostic.changes[0].correct is False


def test_mastery_idempotent_source_and_retired_content_replay(mastery_db) -> None:
    graded = _attempt(mastery_db, combined=False)
    first = _backfill(mastery_db, graded, key="backfill-once")
    engine, _, user, _, quiz, _, _, _, _, model = mastery_db
    with Session(engine) as s, s.begin():
        before = s.scalar(text("SELECT count(*) FROM lockin.outbox"))
        retire_content(s, quiz.id, expected_revision=quiz.revision)
    for key in ("backfill-once", "backfill-other"):
        replay = _backfill(mastery_db, graded, key=key)
        assert (
            replay.replayed
            and replay.evidence == first.evidence
            and replay.estimate == first.estimate
        )
    with Session(engine) as s, s.begin():
        assert s.scalar(text("SELECT count(*) FROM lockin.outbox")) == before
        assert (
            service.reconstruct_skill_estimate(
                s, user, first.evidence.skill_id, model.id
            ).estimate.probability
            == first.estimate.probability
        )


def test_mastery_new_admission_rejects_retired_source(mastery_db) -> None:
    graded = _attempt(mastery_db, combined=False)
    engine, _, _, _, quiz, _, _, _, _, _ = mastery_db
    with Session(engine) as s, s.begin():
        retire_content(s, quiz.id, expected_revision=quiz.revision)
    rejected = _backfill(mastery_db, graded, key="retired-new")
    assert rejected.evidence is None and rejected.reason == "content_ineligible"
    assert (
        _backfill(mastery_db, graded, key="retired-new").reason
        == "previously_ineligible"
    )


def test_mastery_atomic_grade_and_impossible_observation_rollback(mastery_db) -> None:
    engine, _, user, _, quiz, _, _, _, _, _ = mastery_db
    with Session(engine) as s, s.begin():
        impossible = service.register_model_version(
            s, "impossible", Parameters(initial_mastery=Decimal(0), guess=Decimal(0))
        )
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id,)
        ) as scope,
    ):
        att = ae.start_assessment(
            scope, quiz.id, mode="independent", key="impossible-start"
        )
        events = s.scalar(text("SELECT count(*) FROM lockin.outbox"))
        with pytest.raises(MasteryError, match="impossible_observation"):
            workflow.submit_grade_and_record_evidence(
                scope,
                att.id,
                impossible.id,
                answers=_answer(),
                expected_attempt_revision=att.revision,
                key="impossible-grade",
            )
        assert ae.get_assessment_attempt(scope, att.id).status == "in_progress"
        assert s.scalar(text("SELECT count(*) FROM lockin.evidence_events")) == 0
        assert s.scalar(text("SELECT count(*) FROM lockin.skill_estimates")) == 0
        assert s.scalar(text("SELECT count(*) FROM lockin.outbox")) == events
        assert (
            s.scalar(
                text(
                    "SELECT count(*) FROM lockin.idempotency_keys WHERE operation='mastery.assessment'"
                )
            )
            == 0
        )


def test_mastery_outer_transaction_rollback_and_standalone_backfill(mastery_db) -> None:
    engine, _, user, _, quiz, _, _, _, _, model = mastery_db
    with Session(engine) as s:
        tx = s.begin()
        with learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id,)
        ) as scope:
            att = ae.start_assessment(
                scope, quiz.id, mode="independent", key="rollback-start"
            )
            workflow.submit_grade_and_record_evidence(
                scope,
                att.id,
                model.id,
                answers=_answer(),
                expected_attempt_revision=att.revision,
                key="rollback-grade",
            )
        tx.rollback()
    with Session(engine) as s, s.begin():
        assert s.scalar(text("SELECT count(*) FROM lockin.attempts")) == 0
        assert s.scalar(text("SELECT count(*) FROM lockin.evidence_events")) == 0
    grade = _attempt(mastery_db, combined=False)
    with Session(engine) as s, s.begin():
        assert s.scalar(text("SELECT count(*) FROM lockin.evidence_events")) == 0
    assert _backfill(mastery_db, grade).estimate.evidence_count == 1


def test_mastery_ambiguous_attribution_keeps_legitimate_grade(mastery_db) -> None:
    multi = _another_quiz(mastery_db, multi=True)
    result = _attempt(mastery_db, quiz=multi)
    assert result.assessment.status == "graded" and result.assessment.earned_points > 0
    assert (
        result.admission.reason == "ambiguous_skill_attribution"
        and result.admission.evidence is None
    )


def test_mastery_late_evidence_temporal_order_and_historical_models(mastery_db) -> None:
    another = _another_quiz(mastery_db)
    early = _attempt(mastery_db, combined=False)
    late = _attempt(mastery_db, combined=False, correct=False, quiz=another)
    later_first = _backfill(mastery_db, late)
    earlier_second = _backfill(mastery_db, early)
    assert (
        earlier_second.estimate.last_event_seq
        == later_first.evidence.event_seq
        < earlier_second.evidence.event_seq
    )
    engine, _, user, _, _, _, _, _, skills, model = mastery_db
    with Session(engine) as s, s.begin():
        estimate = service.get_skill_estimate(s, user, skills[1], model.id)
        full = service.reconstruct_skill_estimate(s, user, skills[1], model.id)
        assert (
            full.estimate.probability
            == estimate.probability
            == bkt.replay((True, False), model.parameters)
        )
        assert full.estimate.evidence_fingerprint == estimate.evidence_fingerprint
        assert service.update_skill_estimate(s, user, skills[1], model.id) == estimate
        observed = service.reconstruct_skill_estimate(
            s, user, skills[1], model.id, observation_cutoff=early.graded_at
        )
        recorded = service.reconstruct_skill_estimate(
            s,
            user,
            skills[1],
            model.id,
            recording_cutoff=later_first.evidence.recorded_at,
        )
        assert observed.view == "hindsight" and observed.estimate.evidence_count == 1
        assert (
            recorded.view == "recording_time_filtered"
            and recorded.estimate.last_evidence_id == later_first.evidence.id
        )
        assert service.get_skill_estimate(s, user, skills[1], model.id) == estimate
        other = service.register_model_version(
            s, "synthetic-v2", Parameters(initial_mastery=Decimal(".6"))
        )
        changed = service.update_skill_estimate(s, user, skills[1], other.id)
        assert changed.probability != estimate.probability
        assert service.get_skill_estimate(s, user, skills[1], model.id) == estimate


def test_mastery_concurrent_duplicate_delivery(mastery_db) -> None:
    grade = _attempt(mastery_db, combined=False)
    barrier = Barrier(2)

    def worker():
        barrier.wait(timeout=10)
        return _backfill(mastery_db, grade, key="concurrent-duplicate")

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker) for _ in range(2)]
        results = [f.result(timeout=20) for f in futures]
    assert results[0].evidence == results[1].evidence
    assert sorted(r.replayed for r in results) == [False, True]
    assert results[0].estimate.evidence_count == 1


def test_mastery_concurrent_stable_item_first_committer_wins(mastery_db) -> None:
    early = _attempt(mastery_db, combined=False, correct=False)
    late = _attempt(mastery_db, combined=False, correct=True)
    engine, _, user, _, quiz, _, _, _, _, model = mastery_db
    locked, attempting = Event(), Event()

    def first():
        with (
            Session(engine) as s,
            s.begin(),
            learning.synthetic_student_scope(
                s, user, content_version_ids=(quiz.id,)
            ) as scope,
        ):
            locked.set()
            assert attempting.wait(10)
            return workflow.record_assessment_evidence(
                scope, late.attempt_id, model.id, key="first-admission"
            )

    def second():
        assert locked.wait(10)
        attempting.set()
        return _backfill(mastery_db, early, key="second-admission")

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.submit(first), pool.submit(second)
        winner, loser = a.result(timeout=20), b.result(timeout=20)
    assert winner.evidence.attempt_id == late.attempt_id and winner.evidence.correct
    assert loser.reason == "independent_item_already_recorded"
    assert early.graded_at < late.graded_at


@pytest.mark.parametrize(
    "status", ["pending", "suspended", "deletion_pending", "deleted", "missing"]
)
def test_mastery_account_eligibility(mastery_db, status) -> None:
    engine, _, _, _, _, _, _, _, skills, model = mastery_db
    with Session(engine) as s, s.begin():
        user = (
            uuid4() if status == "missing" else _student(s, active=status != "pending")
        )
        if status == "suspended":
            transition_account(s, user, "suspended", expected_epoch=1)
        elif status in {"deletion_pending", "deleted"}:
            transition_account(s, user, "deletion_pending", expected_epoch=1)
            if status == "deleted":
                s.execute(
                    text(
                        "UPDATE lockin.app_users SET status='deleted',auth_epoch=auth_epoch+1 WHERE id=:u"
                    ),
                    {"u": user},
                )
        with pytest.raises(MasteryError, match="student_ineligible"):
            service.get_skill_estimate(s, user, skills[1], model.id)


def test_mastery_owner_isolation_and_unsupported_sources(mastery_db) -> None:
    admitted = _attempt(mastery_db)
    engine, _, _, _, quiz, problem, _, _, skills, model = mastery_db
    with Session(engine) as s, s.begin():
        other = _student(s)
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, other, content_version_ids=(quiz.id, problem.id)
        ) as scope,
    ):
        with pytest.raises(AssessmentError, match="attempt_not_found"):
            workflow.record_assessment_evidence(
                scope, admitted.assessment.attempt_id, model.id, key="cross-owner"
            )
        assert service.get_skill_evidence(s, other, skills[1]).items == ()
        att = ae.start_assessment(scope, quiz.id, mode="independent", key="not-graded")
        with pytest.raises(AssessmentError, match="attempt_not_graded"):
            workflow.record_assessment_evidence(scope, att.id, model.id, key="ungraded")
        ae.cancel_assessment(
            scope, att.id, expected_revision=att.revision, key="cancel"
        )
        with pytest.raises(AssessmentError, match="attempt_not_graded"):
            workflow.record_assessment_evidence(
                scope, att.id, model.id, key="cancelled"
            )
        assert s.scalar(text("SELECT count(*) FROM lockin.evidence_events")) == 1


def test_mastery_safe_diagnostics_and_pagination(mastery_db) -> None:
    _attempt(mastery_db, mode="practice")
    _attempt(mastery_db)
    engine, _, user, _, _, _, _, _, skills, model = mastery_db
    with Session(engine) as s, s.begin():
        first = service.get_skill_evidence(s, user, skills[1], limit=1)
        second = service.get_skill_evidence(
            s, user, skills[1], cursor=first.next_cursor, limit=1
        )
        assert (
            len(first.items) == len(second.items) == 1
            and first.items[0].id != second.items[0].id
        )
        assert second.next_cursor is None
        page = service.list_student_skill_estimates(s, user, model.id, limit=1)
        assert len(page.items) == 1
        summaries = service.get_student_skill_summaries(
            s, user, tuple(skills), model.id
        )
        assert {m.status for m in summaries} == {"unknown", "observed"}
        unknown = next(m for m in summaries if m.status == "unknown")
        assert unknown.estimate.probability is None and unknown.model_prior == Decimal(
            ".3"
        )
        diagnostic = service.get_mastery_diagnostics(s, user, skills[1], model.id)
        rendered = repr(asdict(diagnostic))
        for forbidden in (
            "correct_answers",
            "accepted_alternatives",
            "reviewer_notes",
            "expected_output",
            "Synthetic answer",
        ):
            assert forbidden not in rendered
        with pytest.raises(MasteryError, match="limit_invalid"):
            service.get_skill_evidence(s, user, skills[1], limit=101)
        with pytest.raises(MasteryError, match="cursor_invalid"):
            service.get_skill_evidence(
                s, user, skills[1], cursor=(first.items[0].occurred_at, True)
            )


def test_mastery_read_only_roadmap_snapshot_projection(mastery_db) -> None:
    _attempt(mastery_db)
    engine, _, user, role, _, _, _, _, skills, model = mastery_db
    capture = _capture(engine, role.id, optional=(skills[2],))
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(s, user, capture=capture) as scope,
    ):
        enrollment = learning.enroll_student(scope, key="mastery-enrollment")
        before = s.scalar(
            text("SELECT roadmap_inputs::text FROM lockin.enrollments WHERE id=:id"),
            {"id": enrollment.id},
        )
        projection = workflow.get_roadmap_mastery_projection(
            scope, enrollment.id, model.id
        )
        assert len(projection.skills) == 3
        assert {r.is_required for r in projection.skills} == {True, False}
        assert (
            next(r for r in projection.skills if r.skill_id == skills[1]).mastery.status
            == "observed"
        )
        assert next(
            r for r in projection.skills if r.skill_id == skills[2]
        ).requires_further_assessment
        assert all(r.target == Decimal(".8") for r in projection.skills)
        assert (
            s.scalar(
                text(
                    "SELECT roadmap_inputs::text FROM lockin.enrollments WHERE id=:id"
                ),
                {"id": enrollment.id},
            )
            == before
        )
        assert not hasattr(projection, "readiness_score")


def test_mastery_runtime_permission_fence_and_reprovision(mastery_db) -> None:
    engine, infra, _, _, _, _, _, _, _, _ = mastery_db
    runtime = create_engine(
        infra.settings.application_database_url.get_secret_value(), hide_parameters=True
    )
    try:
        with runtime.connect() as connection:
            for name in ("model_versions", "evidence_events", "skill_estimates"):
                with pytest.raises(DBAPIError), connection.begin_nested():
                    connection.execute(text("SELECT * FROM lockin." + name))
        with Session(engine) as s, s.begin():
            assert len(Base.metadata.tables) == 43
            assert (
                s.scalar(
                    text(
                        "SELECT count(*) FROM pg_policies WHERE schemaname='lockin' AND tablename IN ('model_versions','evidence_events','skill_estimates')"
                    )
                )
                == 0
            )
            assert s.scalar(
                text(
                    "SELECT bool_and(relrowsecurity AND NOT relforcerowsecurity) FROM pg_class WHERE oid IN ('lockin.model_versions'::regclass,'lockin.evidence_events'::regclass,'lockin.skill_estimates'::regclass)"
                )
            )
            s.execute(
                text(
                    "GRANT SELECT (probability) ON lockin.skill_estimates TO lockin_app"
                )
            )
        migration_url = make_url(
            infra.migration.migration_database_url.get_secret_value()
        )
        runtime_url = make_url(
            infra.settings.application_database_url.get_secret_value()
        )
        with admin_connection(infra.admin_values, migration_url.database) as connection:
            assert (
                migration_url.password is not None and runtime_url.password is not None
            )
            provision_database(connection, migration_url.password, runtime_url.password)
        with Session(engine) as s, s.begin():
            assert not s.scalar(
                text(
                    "SELECT has_column_privilege('lockin_app','lockin.skill_estimates','probability','SELECT')"
                )
            )
            assert not s.scalar(
                text(
                    "SELECT has_function_privilege('lockin_app','lockin.mastery_canonical(jsonb)','EXECUTE')"
                )
            )
    finally:
        runtime.dispose()


def test_mastery_migration_cycle_preserves_sources(mastery_db) -> None:
    recorded = _attempt(mastery_db)
    engine, infra, _, _, quiz, _, _, _, _, _ = mastery_db
    alembic_command.downgrade(infra.alembic(), "0012")
    with engine.connect() as c:
        assert c.scalar(text("SELECT to_regclass('lockin.evidence_events')")) is None
        assert (
            c.scalar(
                text("SELECT id FROM lockin.attempts WHERE id=:id"),
                {"id": recorded.assessment.attempt_id},
            )
            == recorded.assessment.attempt_id
        )
        assert (
            c.scalar(
                text("SELECT id FROM lockin.content_versions WHERE id=:id"),
                {"id": quiz.id},
            )
            == quiz.id
        )
    alembic_command.upgrade(infra.alembic(), "head")
    alembic_command.check(infra.alembic())
    with engine.connect() as c:
        assert (
            c.scalar(text("SELECT version_num FROM lockin.alembic_version")) == "0017"
        )
        assert (
            c.scalar(text("SELECT extversion FROM pg_extension WHERE extname='vector'"))
            == "0.8.7"
        )


@contextmanager
def _measure(engine, results, name):
    count = 0

    def statement(*args, **kwargs):
        nonlocal count
        count += 1

    event.listen(engine, "before_cursor_execute", statement)
    started = perf_counter()
    try:
        yield
    finally:
        results[name] = {
            "milliseconds": round((perf_counter() - started) * 1000, 3),
            "client_statements": count,
            "samples": 1,
        }
        event.remove(engine, "before_cursor_execute", statement)


def _bulk_variants(s, role, author, reviewer, skill):
    """Synthetic fixtures only, normal draft/review/approval guards stay enabled."""
    variants = []
    for offset in range(0, 1000, 50):
        items = []
        versions = []
        mappings = []
        keys = []
        for i in range(offset, offset + 50):
            item_id, version_id = uuid4(), uuid4()
            body = content_body("quiz", role.graph_id, skill)
            body["prompt"] = f"Synthetic arithmetic: compute {i} + 1."
            body["objectives"][0]["outcome"] = "Add one to an integer."
            body["examples"] = [
                {
                    "input_text": str(i),
                    "output_text": str(i + 1),
                    "explanation": "Add exactly one.",
                }
            ]
            validate_payload("quiz", body)
            spec = answer_spec()
            spec["correct_answers"] = [str(i + 1)]
            spec["accepted_alternatives"] = []
            spec["grading_mode"] = "exact"
            AnswerSpec.model_validate_json(json.dumps(spec))
            items.append(
                {"id": item_id, "kind": "quiz", "slug": "bounded-" + uuid4().hex}
            )
            versions.append(
                {
                    "id": version_id,
                    "item_id": item_id,
                    "version": 1,
                    "revision": 1,
                    "state": "draft",
                    "author_id": author,
                    "body": body,
                    "title": f"Synthetic integer addition {i}",
                    "license": LICENSE,
                }
            )
            mappings.append(
                {
                    "content_version_id": version_id,
                    "skill_id": skill,
                    "weight": Decimal(1),
                }
            )
            keys.append({"version_id": version_id, "scoring_spec": spec})
            variants.append((version_id, i + 1))
        s.execute(insert(ContentItem), items)
        s.execute(insert(ContentVersion), versions)
        s.execute(insert(ContentSkill), mappings)
        s.execute(insert(QuestionKey), keys)
        ids = [v["id"] for v in versions]
        s.execute(
            text(
                "UPDATE lockin.content_versions SET state='review',revision=revision+1,review_revision=revision+1,review_fingerprint=lockin.content_fingerprint(id) WHERE id=ANY(:ids)"
            ),
            {"ids": ids},
        )
        s.execute(
            text(
                "INSERT INTO lockin.content_reviews(version_id,reviewer_id,content_revision,fingerprint,decision,notes) SELECT id,:reviewer,review_revision,review_fingerprint,'approve','Synthetic bounded fixture' FROM lockin.content_versions WHERE id=ANY(:ids)"
            ),
            {"reviewer": reviewer, "ids": ids},
        )
        for state in ("approved", "published"):
            s.execute(
                text(
                    "UPDATE lockin.content_versions SET state=:state,revision=revision+1 WHERE id=ANY(:ids)"
                ),
                {"state": state, "ids": ids},
            )
    return variants


def _bulk_scored_history(s, user, skill, model, variants, *, mixed):
    """Compute with the real scorer and persisted keys; batch guarded lifecycle DML.

    No fabricated results, disabled triggers, mocks, bypass roles or model outputs.
    Fixture-only transport batching avoids timing thousands of operation envelopes.
    """
    for offset in range(0, len(variants), 50):
        chunk = variants[offset : offset + 50]
        rows = s.execute(
            select(ContentVersion, QuestionKey)
            .join(QuestionKey, QuestionKey.version_id == ContentVersion.id)
            .where(ContentVersion.id.in_([v for v, _ in chunk]))
        ).all()
        contexts = {v.id: (v, k) for v, k in rows}
        attempts = []
        grades = []
        for j, (vid, expected) in enumerate(chunk, start=offset):
            version, key = contexts[vid]
            spec = AnswerSpec.model_validate_json(json.dumps(key.scoring_spec))
            submission = ae._coerce_submission(
                {
                    "main": {
                        "answer_type": "numerical",
                        "value": str(expected if j % 2 == 0 else expected + 1),
                    }
                }
            )
            validate_submission_against_spec(spec, submission)
            summary = score_assessment(
                (rule_from_answer_spec(spec, submission.answers["main"]),), submission
            )
            envelope = GradingResultEnvelope(
                algorithm_version=summary.algorithm_version,
                question_outcomes=tuple(
                    StoredQuestionOutcome(
                        question_id=o.question_id,
                        answer_type=o.answer_type,
                        is_correct=o.is_correct,
                        unanswered=o.unanswered,
                        earned_points=str(o.earned_points),
                        max_points=str(o.max_points),
                    )
                    for o in summary.question_outcomes
                ),
                earned_points=str(summary.earned_points),
                max_points=str(summary.max_points),
                normalized_score=str(summary.normalized_score),
                unanswered_count=summary.unanswered_count,
                correct_count=summary.correct_count,
                question_count=summary.question_count,
                objective_codes=("explain",),
                skill_ids=(str(skill),),
                content_fingerprint=version.review_fingerprint,
                content_review_revision=version.review_revision,
            )
            aid = uuid4()
            independent = not mixed or j < 2
            attempts.append(
                {
                    "id": aid,
                    "user_id": user,
                    "version_id": vid,
                    "mode": "independent" if independent else "practice",
                    "independent": independent,
                    "content_fingerprint": version.review_fingerprint,
                    "content_review_revision": version.review_revision,
                    "answer": encode_submission(submission),
                }
            )
            grades.append(
                {
                    "id": str(aid),
                    "earned_points": str(summary.earned_points),
                    "max_points": str(summary.max_points),
                    "score": str(summary.normalized_score),
                    "grading_result": encode_grading_result(envelope),
                }
            )
        s.execute(insert(Attempt), attempts)
        ids = [a["id"] for a in attempts]
        s.execute(
            text(
                "UPDATE lockin.attempts SET status='submitted',revision=revision+1 WHERE id=ANY(:ids) AND user_id=:u"
            ),
            {"ids": ids, "u": user},
        )
        s.execute(
            text(
                "UPDATE lockin.attempts a SET status='graded',revision=a.revision+1,earned_points=g.earned_points,max_points=g.max_points,score=g.score,scoring_algorithm_version='deterministic-v1',grading_result=g.grading_result FROM jsonb_to_recordset(CAST(:grades AS jsonb)) g(id uuid,earned_points numeric,max_points numeric,score numeric,grading_result jsonb) WHERE a.id=g.id AND a.user_id=:u"
            ),
            {"grades": json.dumps(grades), "u": user},
        )
        persisted = s.scalars(
            select(Attempt)
            .where(Attempt.id.in_(ids))
            .execution_options(populate_existing=True)
        ).all()
        evidence = []
        for row in persisted:
            result = assessments._result_view(row, content_eligible=True)
            outcome = result.question_outcomes[0]
            version, _ = contexts[row.version_id]
            provenance = Provenance(
                result.content_fingerprint,
                result.content_review_revision,
                ("explain",),
                result.scoring_algorithm_version,
                f"{result.scoring_algorithm_version}:{result.content_fingerprint}",
                f"{outcome.earned_points:.6f}",
                f"{outcome.max_points:.6f}",
                result.mode,
                result.hints_used,
            )
            proof = SourceProof(
                user,
                skill,
                row.id,
                row.version_id,
                version.item_id,
                outcome.is_correct,
                result.independent,
                result.graded_at,
                provenance,
            )
            evidence.append(_values(proof))
        s.execute(insert(EvidenceEvent), evidence)
    service.update_skill_estimate(s, user, skill, model.id)


def test_mastery_exact_resource_bound_and_measured_workloads(mastery_db) -> None:
    engine, _, user, role, _, _, author, reviewer, skills, model = mastery_db
    metrics = {
        "environment": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "python": platform.python_version(),
            "note": "Local Windows/loopback PostgreSQL, single samples; fixture setup batched with real scorer and all guards enabled.",
        }
    }
    with _measure(engine, metrics, "representative_atomic_grade_admit_update"):
        _attempt(mastery_db)
    graded = _attempt(mastery_db, quiz=_another_quiz(mastery_db), combined=False)
    with _measure(engine, metrics, "incremental_backfill"):
        _backfill(mastery_db, graded)
    multi = _another_quiz(mastery_db, multi=True)
    with _measure(engine, metrics, "ambiguous_multi_skill_grade_rejection"):
        assert (
            _attempt(mastery_db, quiz=multi).admission.reason
            == "ambiguous_skill_attribution"
        )
    with Session(engine) as s, s.begin(), service.command(s):
        maximum_skill = graph.create_skill(
            s, "bounded-arithmetic-" + uuid4().hex, "Synthetic integer addition"
        )
        independent_user, mixed_user = _student(s), _student(s)
        variants = _bulk_variants(s, role, author, reviewer, maximum_skill)
    for subject, mixed in ((independent_user, False), (mixed_user, True)):
        with Session(engine) as s, s.begin(), service.command(s, subject):
            _bulk_scored_history(
                s, subject, maximum_skill, model, variants[:999], mixed=mixed
            )
        last_id, last_value = variants[-1]
        with (
            Session(engine) as s,
            s.begin(),
            learning.synthetic_student_scope(
                s, subject, content_version_ids=(last_id,)
            ) as scope,
        ):
            att = ae.start_assessment(
                scope,
                last_id,
                mode="practice" if mixed else "independent",
                key="maximum-final-start",
            )
            answers: dict[str, AnswerInput | dict[str, object]] = {
                "main": {"answer_type": "numerical", "value": str(last_value + 1)}
            }
            if mixed:
                final_grade = ae.submit_and_grade_assessment(
                    scope,
                    att.id,
                    answers=answers,
                    expected_revision=att.revision,
                    key="maximum-final-grade",
                )
            else:
                with _measure(
                    engine, metrics, "atomic_incremental_update_at_1000_independent"
                ):
                    workflow.submit_grade_and_record_evidence(
                        scope,
                        att.id,
                        model.id,
                        answers=answers,
                        expected_attempt_revision=att.revision,
                        key="maximum-final-grade",
                    )
        if mixed:
            mixed_world = (*mastery_db[:2], mixed_user, *mastery_db[3:])
            with _measure(engine, metrics, "admission_at_1000_retained_events"):
                _backfill(mixed_world, final_grade)
        with Session(engine) as s, s.begin():
            with _measure(
                engine,
                metrics,
                "full_replay_1000_retained_two_eligible"
                if mixed
                else "full_replay_1000_independent",
            ):
                replay = service.reconstruct_skill_estimate(
                    s, subject, maximum_skill, model.id
                )
            stored = service.get_skill_estimate(s, subject, maximum_skill, model.id)
            assert (
                replay.estimate.evidence_count
                == stored.evidence_count
                == (2 if mixed else 1000)
            )
            observed = tuple(
                s.scalars(
                    select(EvidenceEvent.correct)
                    .where(
                        EvidenceEvent.user_id == subject,
                        EvidenceEvent.skill_id == maximum_skill,
                        EvidenceEvent.independent,
                    )
                    .order_by(EvidenceEvent.occurred_at, EvidenceEvent.event_seq)
                    .limit(1001)
                )
            )
            assert (
                replay.estimate.probability
                == stored.probability
                == bkt.replay(observed, model.parameters)
            )
            assert replay.estimate.evidence_fingerprint == stored.evidence_fingerprint
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, mixed_user, content_version_ids=(variants[0][0],)
        ) as scope,
    ):
        att = ae.start_assessment(
            scope, variants[0][0], mode="practice", key="overflow-start"
        )
        with pytest.raises(MasteryError, match="replay_limit"):
            workflow.submit_grade_and_record_evidence(
                scope,
                att.id,
                model.id,
                answers={"main": {"answer_type": "numerical", "value": "1"}},
                expected_attempt_revision=att.revision,
                key="overflow-grade",
            )
        assert ae.get_assessment_attempt(scope, att.id).status == "in_progress"
        assert (
            s.scalar(
                text("SELECT count(*) FROM lockin.evidence_events WHERE user_id=:u"),
                {"u": mixed_user},
            )
            == 1000
        )
    with Session(engine) as s, s.begin():
        batch = tuple(skills) + tuple(
            graph.create_skill(
                s, "mastery-batch-" + uuid4().hex, "Synthetic batch skill"
            )
            for _ in range(97)
        )
        for size in (1, 100):
            with _measure(engine, metrics, f"student_batch_{size}_skills"):
                assert (
                    len(
                        service.get_student_skill_summaries(
                            s, user, batch[:size], model.id
                        )
                    )
                    == size
                )
        assert (
            metrics["student_batch_1_skills"]["client_statements"]
            == metrics["student_batch_100_skills"]["client_statements"]
        )
        with pytest.raises(MasteryError, match="limit_invalid"):
            service.get_student_skill_summaries(s, user, (*batch, uuid4()), model.id)
    with _measure(engine, metrics, "pure_bkt_1000_independent_observations"):
        bkt.replay((True, False) * 500, model.parameters)
    Path("reports").mkdir(exist_ok=True)
    Path("reports/mastery-benchmarks.json").write_text(
        json.dumps(metrics, indent=2) + "\n", encoding="utf-8"
    )


def test_mastery_concurrent_atomic_grading_retries(mastery_db) -> None:
    engine, _, user, _, quiz, _, _, _, _, model = mastery_db
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=(quiz.id,)
        ) as scope,
    ):
        attempt = ae.start_assessment(
            scope, quiz.id, mode="independent", key="parallel-grade-start"
        )
    barrier = Barrier(2)

    def worker():
        barrier.wait(timeout=10)
        with (
            Session(engine) as s,
            s.begin(),
            learning.synthetic_student_scope(
                s, user, content_version_ids=(quiz.id,)
            ) as scope,
        ):
            return workflow.submit_grade_and_record_evidence(
                scope,
                attempt.id,
                model.id,
                answers=_answer(),
                expected_attempt_revision=attempt.revision,
                key="parallel-grade",
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker) for _ in range(2)]
        results = [f.result(timeout=20) for f in futures]
    assert results[0].admission.evidence == results[1].admission.evidence
    assert sorted(r.assessment.replayed for r in results) == [False, True]
    with Session(engine) as s, s.begin():
        assert s.scalar(text("SELECT count(*) FROM lockin.evidence_events")) == 1
        assert (
            s.scalar(
                text(
                    "SELECT count(*) FROM lockin.outbox WHERE event_type='mastery.evidence.recorded'"
                )
            )
            == 1
        )
        assert (
            s.scalar(
                text(
                    "SELECT count(*) FROM lockin.outbox WHERE event_type='mastery.estimate.updated'"
                )
            )
            == 1
        )


def test_mastery_stale_revision_and_other_model_pending_projection(mastery_db) -> None:
    first = _attempt(mastery_db)
    engine, _, user, _, _, _, _, _, skills, _model = mastery_db
    with Session(engine) as s, s.begin():
        other = service.register_model_version(
            s, "other-policy-compatible", Parameters(guess=Decimal(".3"))
        )
        old = service.update_skill_estimate(s, user, skills[1], other.id)
    second = _attempt(mastery_db, quiz=_another_quiz(mastery_db), combined=False)
    with pytest.raises(MasteryError, match="stale_revision"):
        _backfill(mastery_db, second, expected_revision=0, key="revision-key")
    accepted = _backfill(
        mastery_db,
        second,
        expected_revision=first.admission.estimate.revision,
        key="revision-corrected",
    )
    assert accepted.estimate.revision == 2
    replay_other = _backfill(mastery_db, second, model=other, key="other-model-replay")
    assert (
        replay_other.reason == "model_reconstruction_required"
        and replay_other.estimate is None
    )
    with Session(engine) as s, s.begin():
        pending = service.get_student_skill_summaries(s, user, (skills[1],), other.id)[
            0
        ]
        assert pending.status == "pending_reconstruction"
        with pytest.raises(MasteryError, match="estimate_stale"):
            service.get_skill_estimate(s, user, skills[1], other.id)
        refreshed = service.update_skill_estimate(
            s, user, skills[1], other.id, expected_revision=old.revision
        )
        assert refreshed.evidence_count == 2 and refreshed.revision == old.revision + 1
        assert service.update_skill_estimate(s, user, skills[1], other.id) == refreshed


def test_mastery_five_subject_persisted_synthetic_journeys(mastery_db) -> None:
    engine, _, user, role, _, _, author, reviewer, _, model = mastery_db
    journeys = []
    with Session(engine) as s, s.begin():
        for fx in synthetic_domain_fixtures():
            skill = graph.create_skill(
                s, "mastery-" + fx.slug_prefix + "-" + uuid4().hex, fx.domain_name
            )
            versions = []
            for _ in range(3):
                draft = _draft(s, "quiz", author, role.graph_id, skill)
                draft = set_assessment_spec(
                    s, draft.id, fx.scoring_spec, expected_revision=draft.revision
                )
                versions.append(_publish(s, draft, reviewer).id)
            journeys.append((fx, skill, versions))
    all_versions = tuple(v for _, _, versions in journeys for v in versions)
    with (
        Session(engine) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user, content_version_ids=all_versions
        ) as scope,
    ):
        for fx, skill, versions in journeys:
            for vid, correct in zip(versions, (False, True, True), strict=True):
                attempt = ae.start_assessment(
                    scope, vid, mode="independent", key="subject-start-" + vid.hex
                )
                outcome = workflow.submit_grade_and_record_evidence(
                    scope,
                    attempt.id,
                    model.id,
                    answers={"main": fx.correct_answer if correct else fx.wrong_answer},
                    expected_attempt_revision=attempt.revision,
                    key="subject-grade-" + vid.hex,
                )
                assert outcome.admission.evidence is not None
                assert outcome.admission.evidence.correct is correct
            estimate = service.get_skill_estimate(s, user, skill, model.id)
            assert estimate.probability == bkt.replay(
                (False, True, True), model.parameters
            )
            assert estimate.evidence_count == estimate.distinct_items == 3
