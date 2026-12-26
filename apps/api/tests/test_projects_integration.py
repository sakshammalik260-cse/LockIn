"""FR-18, NFR-01/03/04/06/08: isolated PostgreSQL project recommendation & workflow suite.

Synthetic roles, students, projects, deliverables and rubric reviews only.
"""

from __future__ import annotations

import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from decimal import Decimal
from inspect import unwrap
from threading import Barrier
from time import perf_counter
from uuid import UUID, uuid4

import pytest
from alembic import command as alembic_command
from sqlalchemy import create_engine, event, insert, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from lockin_api.application.workflows import career_readiness as readiness
from lockin_api.application.workflows import content_governance as gov
from lockin_api.application.workflows import projects as workflow
from lockin_api.application.workflows import student_learning as learning
from lockin_api.application.workflows.career_readiness import ReadinessRequest
from lockin_api.catalog import content as c
from lockin_api.catalog import graph, roles
from lockin_api.catalog.content_payloads import ContentError
from lockin_api.catalog.models import (
    ContentItem,
    ContentSkill,
    ContentVersion,
    GraphVersion,
)
from lockin_api.db.base import Base
from lockin_api.db.provision import admin_connection, provision_database
from lockin_api.learning.models import QuestionKey
from lockin_api.projects import recommender
from lockin_api.projects import service as store
from lockin_api.projects.contracts import (
    MAX_CANDIDATES,
    UNAVAILABLE_CAPABILITIES,
    DeliverableMetadata,
    ProjectError,
)
from lockin_api.projects.models import ProjectArtifact

from .test_assessment_integration import _student
from .test_career_switching_integration import _consume, _preview, _role
from .test_career_switching_integration import db as switch_db
from .test_career_switching_integration import world as switch_world
from .test_curriculum_integration import _rows
from .test_governance_integration import _publish, _reviewer
from .test_mastery_integration import _attempt
from .test_planning_integration import _enroll
from .test_student_learning_integration import _capture

pytestmark = pytest.mark.integration

LICENSE = "CC-BY-4.0"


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


def _rubric_spec(milestone_codes: tuple[str, ...]) -> dict[str, object]:
    return {
        "schema_version": 1,
        "kind": "rubric",
        "criteria": [
            {
                "target_id": code,
                "description": f"Synthetic criterion for {code}.",
                "weight": "1.000000",
            }
            for code in milestone_codes
        ],
        "explanation": "Synthetic rubric for unit/integration testing only.",
    }


def _publish_project(
    session: Session,
    *,
    author: UUID,
    reviewer: UUID,
    graph_id: UUID,
    taught_skills: tuple[UUID, ...],
    prereq_skills: tuple[UUID, ...] = (),
    milestones: tuple[str, ...] = ("m1", "m2"),
    minutes: int = 90,
    title: str | None = None,
    item_id: UUID | None = None,
    slug: str | None = None,
    duplicate_objective_skills: bool = False,
):
    if item_id is None:
        item = c.create_content_item(
            session, kind="project", slug=slug or f"proj-{uuid4().hex}"
        )
        item_id = item.id
    skill_strs = [str(s) for s in taught_skills]
    objectives = [
        {
            "code": "obj-main",
            "outcome": "Deliver synthetic project objective.",
            "skill_ids": skill_strs,
        }
    ]
    if duplicate_objective_skills and taught_skills:
        objectives.append(
            {
                "code": "obj-dup",
                "outcome": "Reinforce same canonical skill.",
                "skill_ids": [str(taught_skills[0])],
            }
        )
    body = {
        "schema_version": 1,
        "graph_id": str(graph_id),
        "estimated_minutes": minutes,
        "objectives": objectives,
        "prerequisite_skill_ids": [str(s) for s in prereq_skills],
        "milestones": [
            {
                "code": code,
                "outcome": f"Complete synthetic milestone {code}.",
                "deliverables": [f"Deliverable {code}"],
            }
            for code in milestones
        ],
        "expected_deliverables": [f"Deliverable {code}" for code in milestones],
        "rubric_refs": [],
    }
    taught = [c.TaughtSkill(s, Decimal("1.000000")) for s in taught_skills]
    existing_versions = list(
        session.scalars(
            select(ContentVersion.id).where(ContentVersion.item_id == item_id)
        )
    )
    current_id = (
        session.scalar(
            select(ContentVersion.id).where(
                ContentVersion.item_id == item_id, ContentVersion.state == "published"
            )
        )
        if existing_versions
        else None
    )
    draft = c.create_content_draft(
        session,
        item_id,
        author_id=author,
        title=title or f"Synthetic Project {uuid4().hex[:8]}",
        body=body,
        license=LICENSE,
        skills=taught,
        source_url=None,
    )
    draft = gov.set_assessment_spec(
        session, draft.id, _rubric_spec(milestones), expected_revision=draft.revision
    )
    published = _publish(session, draft, reviewer, current=current_id)
    fp = session.scalar(
        text("SELECT lockin.content_fingerprint(:id)"), {"id": published.id}
    )
    rubric_fp = session.scalar(
        text("SELECT lockin.rubric_fingerprint(:id)"), {"id": published.id}
    )
    return published, fp, rubric_fp


@contextmanager
def _scope(db, *, user=None, capture=None, version_ids: tuple[UUID, ...] = ()):
    with (
        Session(db[0]) as s,
        s.begin(),
        learning.synthetic_student_scope(
            s, user or db[2], capture=capture, content_version_ids=version_ids
        ) as scope,
    ):
        yield s, scope


def _make_approved_enrollment(
    db, project_version, *, user=None, career_enrollment=None, role_version_id=None
):
    student = user or db[2]
    reviewer = db[7]
    pub, content_fp, rubric_fp = project_version
    capture = None
    if role_version_id is not None and career_enrollment is None:
        capture = _capture(db[0], role_version_id)
    with _scope(db, user=student, capture=capture, version_ids=(pub.id,)) as (_, scope):
        enrolled = workflow.enroll_project(
            scope,
            version_id=pub.id,
            command_id=uuid4(),
            key=uuid4().hex,
            model_id=db[9].id if (role_version_id or career_enrollment) else None,
            role_version_id=role_version_id,
            career_enrollment_id=career_enrollment.id if career_enrollment else None,
        )
    with Session(db[0]) as s, s.begin():
        _, payload, _, _ = store.load_project_content_meta(s, pub.id)
        milestone_codes = [m.code for m in payload.milestones]
    artifacts = []
    for code in milestone_codes:
        with _scope(db, user=student) as (_, scope):
            art = workflow.submit_project_artifact(
                scope,
                enrollment_id=enrolled.id,
                milestone_key=code,
                deliverable=DeliverableMetadata(
                    deliverable_summary=f"Synthetic summary for {code}."
                ),
                command_id=uuid4(),
                key=uuid4().hex,
            )
        with Session(db[0]) as s, s.begin():
            rev = workflow.review_project_artifact(
                s,
                reviewer_id=reviewer,
                artifact_id=art.id,
                expected_revision=1,
                expected_rubric_fingerprint=rubric_fp,
                expected_content_fingerprint=content_fp,
                met=True,
                notes=f"Meets rubric criterion for {code}.",
                key=uuid4().hex,
            )
        artifacts.append(rev)
    return enrolled, artifacts


def _give_mastery(db, skill_id, *, correct: bool = True, count: int = 1, user=None):
    student = user or db[2]
    author, reviewer = db[6], db[7]
    # Publish fresh quizzes per call to satisfy independent distinct-item rule.
    from .test_governance_integration import _quiz

    target_db = (*db[:2], student, *db[3:10])
    for _ in range(count):
        with Session(db[0]) as s, s.begin():
            draft = _quiz(s, author, db[3].graph_id, skill_id)
            pub = _publish(s, draft, reviewer)
        _attempt(target_db, correct=correct, quiz=pub)


def test_projects_schema_guards_fks_rls_and_runtime_fence(db) -> None:
    engine, infra = db[0], db[1]
    assert len(Base.metadata.tables) == 48
    assert _rows(
        db,
        "SELECT count(*) FROM pg_tables WHERE schemaname='lockin'",
    ) == [(49,)]
    assert _rows(
        db,
        "SELECT version_num FROM lockin.alembic_version",
    ) == [("0019",)]
    # All foreign keys are ON DELETE NO ACTION ('a').
    fk_actions = _rows(
        db,
        "SELECT confdeltype::text FROM pg_constraint WHERE contype='f' "
        "AND conrelid IN ('lockin.project_enrollments'::regclass,'lockin.project_artifacts'::regclass)",
    )
    assert len(fk_actions) == 11 and {row[0] for row in fk_actions} == {"a"}
    # RLS enabled, force false, zero policies.
    rls = _rows(
        db,
        "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
        "WHERE relnamespace='lockin'::regnamespace "
        "AND relname IN ('project_enrollments','project_artifacts') ORDER BY relname",
    )
    assert rls == [
        ("project_artifacts", True, False),
        ("project_enrollments", True, False),
    ]
    assert _rows(
        db,
        "SELECT count(*) FROM pg_policies WHERE schemaname='lockin' "
        "AND tablename IN ('project_enrollments','project_artifacts')",
    ) == [(0,)]
    # Zero PUBLIC or lockin_app privileges on tables and functions.
    for table in ("project_enrollments", "project_artifacts"):
        grants = _rows(
            db,
            "SELECT count(*) FROM information_schema.role_table_grants "
            "WHERE table_schema='lockin' AND table_name=:t "
            "AND grantee IN ('PUBLIC','lockin_app')",
            t=table,
        )
        assert grants == [(0,)]
    for fn in (
        "lockin.rubric_fingerprint(uuid)",
        "lockin.guard_project_enrollment()",
        "lockin.guard_project_artifact()",
    ):
        assert _rows(
            db,
            "SELECT count(*) FROM pg_proc p "
            "CROSS JOIN LATERAL aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a "
            "WHERE p.oid = to_regprocedure(:f) "
            "AND a.grantee IN (0, 'lockin_app'::regrole::oid)",
            f=fn,
        ) == [(0,)]

    # Runtime role cannot read or write either table; reprovision is idempotent.
    migration_url = make_url(infra.migration.migration_database_url.get_secret_value())
    runtime_url = make_url(infra.settings.application_database_url.get_secret_value())
    runtime_engine = create_engine(runtime_url, hide_parameters=True)
    try:
        with runtime_engine.connect() as conn:
            for table in ("project_enrollments", "project_artifacts"):
                with pytest.raises(DBAPIError), conn.begin():
                    conn.execute(text(f"SELECT * FROM lockin.{table}"))
        assert migration_url.password is not None and runtime_url.password is not None
        with admin_connection(infra.admin_values, migration_url.database) as c_admin:
            provision_database(c_admin, migration_url.password, runtime_url.password)
            provision_database(c_admin, migration_url.password, runtime_url.password)
        with runtime_engine.connect() as conn, pytest.raises(DBAPIError), conn.begin():
            conn.execute(text("SELECT * FROM lockin.project_enrollments"))
    finally:
        runtime_engine.dispose()

    # Guard checks: direct DELETE/TRUNCATE and invalid deliverable CHECKs fail.
    with Session(engine) as s, s.begin():
        proj = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=db[3].graph_id,
            taught_skills=(db[8][0],),
        )
    enrolled, artifacts = _make_approved_enrollment(db, proj)
    with Session(engine) as s, s.begin():
        with pytest.raises(DBAPIError), s.begin_nested():
            s.execute(
                text("DELETE FROM lockin.project_artifacts WHERE id=:id"),
                {"id": artifacts[0].id},
            )
        with pytest.raises(DBAPIError), s.begin_nested():
            s.execute(
                text("DELETE FROM lockin.project_enrollments WHERE id=:id"),
                {"id": enrolled.id},
            )
        with pytest.raises(DBAPIError), s.begin_nested():
            s.execute(text("TRUNCATE lockin.project_artifacts"))
        with pytest.raises(DBAPIError), s.begin_nested():
            s.execute(
                text(
                    "UPDATE lockin.project_artifacts SET review_state='rejected', "
                    "revision=2 WHERE id=:id"
                ),
                {"id": artifacts[0].id},
            )
        with pytest.raises(IntegrityError), s.begin_nested():
            s.execute(
                insert(ProjectArtifact).values(
                    enrollment_id=enrolled.id,
                    user_id=db[2],
                    version_id=proj[0].id,
                    milestone_key="m1",
                    submission_ordinal=2,
                    content_fingerprint=proj[1],
                    command_id=uuid4(),
                    command_fingerprint="c" * 64,
                )
            )


def test_projects_synthetic_career_recommendations_and_gap_ranking(world, db) -> None:
    _, ai, data, full, _skills_extra = world
    swe = db[3]
    a, b, c_skill = db[8]
    with Session(db[0]) as s, s.begin():
        outside_skill = graph.create_skill(s, "proj-out-" + uuid4().hex, "Outside")
        other_num = (
            s.scalar(
                select(GraphVersion.version)
                .order_by(GraphVersion.version.desc())
                .limit(1)
            )
            or 0
        ) + 1
        other_graph = graph.create_draft(s, other_num)
        graph.mutate(s, other_graph, [(a, b)])
        graph.publish(s, other_graph)

        p_gap_dup = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=swe.graph_id,
            taught_skills=(a, b),
            minutes=120,
            duplicate_objective_skills=True,
        )
        p_single = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=swe.graph_id,
            taught_skills=(a,),
            minutes=30,
        )
        p_prereq = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=swe.graph_id,
            taught_skills=(b,),
            prereq_skills=(a,),
            minutes=45,
        )
        p_outside_prereq = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=swe.graph_id,
            taught_skills=(a,),
            prereq_skills=(outside_skill,),
            minutes=45,
        )
        p_outside_role = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=swe.graph_id,
            taught_skills=(outside_skill,),
            minutes=30,
        )
        p_bad_graph = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=other_graph,
            taught_skills=(a,),
            minutes=30,
        )
        p_optional = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=swe.graph_id,
            taught_skills=(c_skill,),
            minutes=30,
        )
        cand_ids = tuple(
            p[0].id
            for p in (
                p_gap_dup,
                p_single,
                p_prereq,
                p_outside_prereq,
                p_outside_role,
                p_bad_graph,
                p_optional,
            )
        )

    # Fresh student (unknown mastery): prerequisite-gated projects go to future_opportunities.
    cap_swe = _capture(db[0], swe.id, (c_skill,))
    with _scope(db, capture=cap_swe) as (_, scope):
        rec = workflow.recommend_projects(
            scope,
            role_version_id=swe.id,
            graph_version_id=swe.graph_id,
            model_id=db[9].id,
            selected_optional_skill_ids=(c_skill,),
            candidate_version_ids=cand_ids,
        )
    assert rec.algorithm_version == "project-recommend-lex-v1"
    assert [r.content_version_id for r in rec.recommended] == [
        p_gap_dup[0].id,
        p_single[0].id,
        p_optional[0].id,
    ]
    # Duplicate objective skill must NOT double-count mandatory weight/count.
    top = rec.recommended[0]
    assert top.ranking.mandatory_gap_count == 2
    assert len(top.ranking.mandatory_assessment_need_skill_ids) == 2
    assert top.ranking.mandatory_measured_deficit_skill_ids == ()
    assert top.difficulty is None and top.difficulty_status == "unavailable"

    future_map = {f.content_version_id: f for f in rec.future_opportunities}
    assert p_prereq[0].id in future_map
    assert future_map[p_prereq[0].id].classification == "prerequisites_need_assessment"
    assert p_outside_prereq[0].id in future_map
    assert (
        future_map[p_outside_prereq[0].id].prerequisite_checks[0].status
        == "prerequisite_threshold_unspecified"
    )
    excluded_map = {e.content_version_id: e for e in rec.excluded}
    assert (
        excluded_map[p_outside_role[0].id].classification == "outside_role_requirements"
    )
    assert excluded_map[p_bad_graph[0].id].blockers == ("graph_version_mismatch",)

    # Beginner with below-target prerequisite on skill a -> prerequisites_unmet.
    # Re-capture SWE catalog because _give_mastery published new quizzes on SWE graph.
    _give_mastery(db, a, correct=False, count=2)
    cap_swe = _capture(db[0], swe.id, (c_skill,))
    with _scope(db, capture=cap_swe) as (_, scope):
        rec_low = workflow.recommend_projects(
            scope,
            role_version_id=swe.id,
            graph_version_id=swe.graph_id,
            model_id=db[9].id,
            selected_optional_skill_ids=(c_skill,),
            candidate_version_ids=cand_ids,
        )
    future_low = {f.content_version_id: f for f in rec_low.future_opportunities}
    assert future_low[p_prereq[0].id].classification == "prerequisites_unmet"
    assert p_gap_dup[0].id == rec_low.recommended[0].content_version_id
    assert a in rec_low.recommended[0].ranking.mandatory_measured_deficit_skill_ids

    # Substantial observed mastery meeting target -> prerequisite project becomes eligible.
    _give_mastery(db, a, correct=True, count=6)
    cap_swe = _capture(db[0], swe.id, (c_skill,))
    with _scope(db, capture=cap_swe) as (_, scope):
        rec_high = workflow.recommend_projects(
            scope,
            role_version_id=swe.id,
            graph_version_id=swe.graph_id,
            model_id=db[9].id,
            selected_optional_skill_ids=(c_skill,),
            candidate_version_ids=cand_ids,
        )
    assert p_prereq[0].id in {r.content_version_id for r in rec_high.recommended}
    assert all(
        r.difficulty is None and r.ranking.mandatory_gap_weight >= 0
        for r in rec_high.recommended
    )

    # Data Science, Full-Stack and AI/ML roles all evaluate cleanly.
    for role in (data, full, ai):
        with _scope(db, capture=_capture(db[0], role.id)) as (_, scope):
            role_rec = workflow.recommend_projects(
                scope,
                role_version_id=role.id,
                graph_version_id=role.graph_id,
                model_id=db[9].id,
                candidate_version_ids=cand_ids,
            )
            assert role_rec.role_version_id == role.id

    # Missing eligible projects scenario.
    with _scope(db, capture=cap_swe) as (_, scope):
        none_rec = workflow.recommend_projects(
            scope,
            role_version_id=swe.id,
            graph_version_id=swe.graph_id,
            model_id=db[9].id,
            selected_optional_skill_ids=(c_skill,),
            candidate_version_ids=(p_outside_role[0].id, p_bad_graph[0].id),
        )
    assert none_rec.recommended == ()


def test_projects_selection_unordered_milestones_resubmission_and_review(db) -> None:
    with Session(db[0]) as s, s.begin():
        p1 = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=db[3].graph_id,
            taught_skills=(db[8][0],),
            milestones=("m1", "m2"),
        )
        p2 = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=db[3].graph_id,
            taught_skills=(db[8][1],),
            milestones=("only",),
        )
        inactive_rev = _reviewer(s, active=False)

    # Multiple active projects across distinct templates succeed.
    with _scope(db, version_ids=(p1[0].id, p2[0].id)) as (_, scope):
        e1 = workflow.enroll_project(
            scope, version_id=p1[0].id, command_id=uuid4(), key=uuid4().hex
        )
        e2 = workflow.enroll_project(
            scope, version_id=p2[0].id, command_id=uuid4(), key=uuid4().hex
        )
        assert e1.state == e2.state == "active"
        # Duplicate active on same template rejected.
        with pytest.raises(ProjectError, match="active_project_exists"):
            workflow.enroll_project(
                scope, version_id=p1[0].id, command_id=uuid4(), key=uuid4().hex
            )

    # Unordered submission: submit m2 before m1 with placeholder object_key + https URL.
    with _scope(db) as (_, scope):
        a_m2_v1 = workflow.submit_project_artifact(
            scope,
            enrollment_id=e1.id,
            milestone_key="m2",
            deliverable=DeliverableMetadata(
                object_key=f"projects/{db[2]}/{e1.id}/m2/readme.txt",
                external_url="https://example.test/synthetic-m2",
                deliverable_summary="First attempt on m2.",
            ),
            command_id=uuid4(),
            key=uuid4().hex,
        )
        assert a_m2_v1.submission_ordinal == 1
        assert a_m2_v1.verification_status == "unverified_metadata"

    # Self-review, student-role review and inactive reviewer rejected.
    for bad_reviewer in (db[2], inactive_rev):
        with (
            Session(db[0]) as s,
            s.begin(),
            pytest.raises(ProjectError, match="reviewer_ineligible"),
        ):
            workflow.review_project_artifact(
                s,
                reviewer_id=bad_reviewer,
                artifact_id=a_m2_v1.id,
                expected_revision=1,
                expected_rubric_fingerprint=p1[2],
                expected_content_fingerprint=p1[1],
                met=True,
                notes="Should fail.",
                key=uuid4().hex,
            )

    # Reviewer rejects m2 v1; cannot overwrite review afterward.
    with Session(db[0]) as s, s.begin():
        rej = workflow.review_project_artifact(
            s,
            reviewer_id=db[7],
            artifact_id=a_m2_v1.id,
            expected_revision=1,
            expected_rubric_fingerprint=p1[2],
            expected_content_fingerprint=p1[1],
            met=False,
            notes="Needs clearer trace table.",
            key=uuid4().hex,
        )
        assert rej.review_state == "rejected" and rej.revision == 2
        with pytest.raises(
            ProjectError, match="stale_revision|artifact_already_reviewed"
        ):
            workflow.review_project_artifact(
                s,
                reviewer_id=db[7],
                artifact_id=a_m2_v1.id,
                expected_revision=1,
                expected_rubric_fingerprint=p1[2],
                expected_content_fingerprint=p1[1],
                met=True,
                notes="Overwrite attempt.",
                key=uuid4().hex,
            )

    # Resubmit m2 -> ordinal 2; approve m2; cannot submit m2 ordinal 3 after approval.
    with _scope(db) as (_, scope):
        a_m2_v2 = workflow.submit_project_artifact(
            scope,
            enrollment_id=e1.id,
            milestone_key="m2",
            deliverable=DeliverableMetadata(
                deliverable_summary="Revised m2 deliverable."
            ),
            command_id=uuid4(),
            key=uuid4().hex,
        )
        assert a_m2_v2.submission_ordinal == 2
    with Session(db[0]) as s, s.begin():
        workflow.review_project_artifact(
            s,
            reviewer_id=db[7],
            artifact_id=a_m2_v2.id,
            expected_revision=1,
            expected_rubric_fingerprint=p1[2],
            expected_content_fingerprint=p1[1],
            met=True,
            notes="Approved revision.",
            key=uuid4().hex,
        )
    with _scope(db) as (_, scope):
        with pytest.raises(ProjectError, match="milestone_already_approved"):
            workflow.submit_project_artifact(
                scope,
                enrollment_id=e1.id,
                milestone_key="m2",
                deliverable=DeliverableMetadata(deliverable_summary="Post-approval."),
                command_id=uuid4(),
                key=uuid4().hex,
            )
        # Cannot complete before m1 is approved.
        with pytest.raises(ProjectError, match="project_milestones_incomplete"):
            workflow.complete_project(
                scope, enrollment_id=e1.id, expected_revision=1, key=uuid4().hex
            )

    # Submit and approve m1, then complete e1; terminal state is immutable.
    with _scope(db) as (_, scope):
        a_m1 = workflow.submit_project_artifact(
            scope,
            enrollment_id=e1.id,
            milestone_key="m1",
            deliverable=DeliverableMetadata(deliverable_summary="m1 done."),
            command_id=uuid4(),
            key=uuid4().hex,
        )
    with Session(db[0]) as s, s.begin():
        workflow.review_project_artifact(
            s,
            reviewer_id=db[7],
            artifact_id=a_m1.id,
            expected_revision=1,
            expected_rubric_fingerprint=p1[2],
            expected_content_fingerprint=p1[1],
            met=True,
            notes="Approved m1.",
            key=uuid4().hex,
        )
    with _scope(db) as (_, scope):
        done = workflow.complete_project(
            scope, enrollment_id=e1.id, expected_revision=1, key=uuid4().hex
        )
        assert done.state == "completed" and done.revision == 2
        with pytest.raises(ProjectError, match="project_enrollment_inactive"):
            workflow.cancel_project(
                scope, enrollment_id=e1.id, expected_revision=2, key=uuid4().hex
            )
        detail = workflow.get_project(scope, enrollment_id=e1.id)
        assert detail.completion_basis == "reviewed_milestones_approved"
        assert detail.progress.all_milestones_approved
        assert len(detail.artifacts) == 3

        # Cancel e2 cleanly.
        cancelled = workflow.cancel_project(
            scope, enrollment_id=e2.id, expected_revision=1, key=uuid4().hex
        )
        assert cancelled.state == "cancelled" and cancelled.cancelled_at is not None


def test_projects_history_preserved_on_retirement_and_replacement(db) -> None:
    with Session(db[0]) as s, s.begin():
        v1 = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=db[3].graph_id,
            taught_skills=(db[8][0],),
            milestones=("m1",),
        )
    with _scope(db, version_ids=(v1[0].id,)) as (_, scope):
        e_v1 = workflow.enroll_project(
            scope, version_id=v1[0].id, command_id=uuid4(), key=uuid4().hex
        )
        art = workflow.submit_project_artifact(
            scope,
            enrollment_id=e_v1.id,
            milestone_key="m1",
            deliverable=DeliverableMetadata(deliverable_summary="Historical v1 work."),
            command_id=uuid4(),
            key=uuid4().hex,
        )
    # Publish v2 (replaces and retires v1).
    with Session(db[0]) as s, s.begin():
        v2 = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=db[3].graph_id,
            taught_skills=(db[8][0],),
            milestones=("m1", "m2"),
            item_id=v1[0].item.id,
        )
    # New enrollment on retired v1 rejected; active v1 enrollment can still finish.
    with _scope(db, version_ids=(v1[0].id, v2[0].id)) as (_, scope):
        with pytest.raises(ProjectError, match="project_content_ineligible"):
            workflow.enroll_project(
                scope, version_id=v1[0].id, command_id=uuid4(), key=uuid4().hex
            )
        # Active v1 blocks enrolling in v2 of same template!
        with pytest.raises(ProjectError, match="active_project_exists"):
            workflow.enroll_project(
                scope, version_id=v2[0].id, command_id=uuid4(), key=uuid4().hex
            )
        detail_before = workflow.get_project(scope, enrollment_id=e_v1.id)
        assert detail_before.historical_content_state == "retired"
        assert detail_before.enrollment.version_id == v1[0].id

    with Session(db[0]) as s, s.begin():
        workflow.review_project_artifact(
            s,
            reviewer_id=db[7],
            artifact_id=art.id,
            expected_revision=1,
            expected_rubric_fingerprint=v1[2],
            expected_content_fingerprint=v1[1],
            met=True,
            notes="Approve pinned v1 rubric.",
            key=uuid4().hex,
        )
    with _scope(db, capture=_capture(db[0], db[3].id), version_ids=(v2[0].id,)) as (
        _,
        scope,
    ):
        done = workflow.complete_project(
            scope, enrollment_id=e_v1.id, expected_revision=1, key=uuid4().hex
        )
        assert done.state == "completed"
        rec = workflow.recommend_projects(
            scope,
            role_version_id=db[3].id,
            graph_version_id=db[3].graph_id,
            model_id=db[9].id,
            candidate_version_ids=(v1[0].id, v2[0].id),
        )
        v2_eval = next(r for r in rec.recommended if r.content_version_id == v2[0].id)
        assert v2_eval.ranking.novelty == 0
        assert v2_eval.novelty_basis == "prior_project_enrollment"


def test_projects_career_switching_and_readiness_mastery_boundaries(world, db) -> None:
    _, ai, _, _, _ = world
    swe = db[3]
    career_enr = _enroll(db)
    with Session(db[0]) as s, s.begin():
        proj = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=swe.graph_id,
            taught_skills=(db[8][0],),
            milestones=("m1",),
        )
    # Readiness before project completion.
    cap_swe = _capture(db[0], swe.id)
    with _scope(db, capture=cap_swe) as (_, scope):
        before_ready = readiness.evaluate_readiness(
            scope,
            ReadinessRequest(
                role_version_id=swe.id,
                graph_version_id=swe.graph_id,
                selected_optional_skill_ids=(),
                model_id=db[9].id,
            ),
        )
    before_counts = _rows(
        db,
        "SELECT "
        "(SELECT count(*) FROM lockin.evidence_events WHERE user_id=:u),"
        "(SELECT count(*) FROM lockin.skill_estimates WHERE user_id=:u),"
        "(SELECT count(*) FROM lockin.lesson_progress WHERE user_id=:u),"
        "(SELECT count(*) FROM lockin.outbox WHERE user_id=:u AND event_type NOT LIKE 'project.%')",
        u=db[2],
    )

    enrolled, _ = _make_approved_enrollment(
        db, proj, career_enrollment=career_enr, role_version_id=swe.id
    )
    with _scope(db) as (_, scope):
        workflow.complete_project(
            scope, enrollment_id=enrolled.id, expected_revision=1, key=uuid4().hex
        )

    # Zero mastery evidence, estimates, lesson_progress, or unapproved outbox events.
    after_counts = _rows(
        db,
        "SELECT "
        "(SELECT count(*) FROM lockin.evidence_events WHERE user_id=:u),"
        "(SELECT count(*) FROM lockin.skill_estimates WHERE user_id=:u),"
        "(SELECT count(*) FROM lockin.lesson_progress WHERE user_id=:u),"
        "(SELECT count(*) FROM lockin.outbox WHERE user_id=:u AND event_type NOT LIKE 'project.%')",
        u=db[2],
    )
    assert after_counts == before_counts

    with _scope(db, capture=cap_swe) as (_, scope):
        after_ready = readiness.evaluate_readiness(
            scope,
            ReadinessRequest(
                role_version_id=swe.id,
                graph_version_id=swe.graph_id,
                selected_optional_skill_ids=(),
                model_id=db[9].id,
            ),
        )
    assert after_ready.overall_readiness.status == "unavailable"
    assert after_ready.assessment == before_ready.assessment
    assert "projects" in after_ready.unavailable_sources

    # Switch career with an active second project -> project stays active with old pin.
    with Session(db[0]) as s, s.begin():
        proj2 = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=swe.graph_id,
            taught_skills=(db[8][1],),
            milestones=("m1",),
        )
    with _scope(db, capture=cap_swe, version_ids=(proj2[0].id,)) as (_, scope):
        active_p = workflow.enroll_project(
            scope,
            version_id=proj2[0].id,
            command_id=uuid4(),
            key=uuid4().hex,
            model_id=db[9].id,
            career_enrollment_id=career_enr.id,
        )
    preview = _preview(db, career_enr, ai)
    _consume(db, preview)
    with _scope(db) as (_, scope):
        detail = workflow.get_project(
            scope, enrollment_id=active_p.id, current_role_version_id=ai.id
        )
        assert detail.enrollment.state == "active"
        assert detail.enrollment.role_version_id == swe.id
        assert detail.matches_current_role is True


def test_projects_idempotency_permanent_command_rollback_and_isolation(db) -> None:
    with Session(db[0]) as s, s.begin():
        other_student = _student(s)
        p1 = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=db[3].graph_id,
            taught_skills=(db[8][0],),
            milestones=("m1",),
        )
        p2 = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=db[3].graph_id,
            taught_skills=(db[8][1],),
            milestones=("m1",),
        )
    cmd_id = uuid4()
    op_key = uuid4().hex
    with _scope(db, version_ids=(p1[0].id, p2[0].id)) as (_, scope):
        first = workflow.enroll_project(
            scope, version_id=p1[0].id, command_id=cmd_id, key=op_key
        )
        replay = workflow.enroll_project(
            scope, version_id=p1[0].id, command_id=cmd_id, key=op_key
        )
        assert replay.id == first.id and replay.replayed is True
        with pytest.raises(ProjectError, match="idempotency_conflict"):
            workflow.enroll_project(
                scope, version_id=p2[0].id, command_id=cmd_id, key=op_key
            )
    # Permanent command_id replay and conflict with a brand-new operational key
    # (independent of the 24h idempotency_keys window enforced by guard_idempotency).
    with _scope(db, version_ids=(p1[0].id, p2[0].id)) as (_, scope):
        perm_replay = workflow.enroll_project(
            scope, version_id=p1[0].id, command_id=cmd_id, key=uuid4().hex
        )
        assert perm_replay.id == first.id and perm_replay.replayed is True
        with pytest.raises(ProjectError, match="command_id_conflict"):
            workflow.enroll_project(
                scope, version_id=p2[0].id, command_id=cmd_id, key=uuid4().hex
            )

    # Caller rollback removes enrollment + idempotency key atomically.
    rb_cmd = uuid4()
    with Session(db[0]) as s, s.begin() as tx:
        with learning.synthetic_student_scope(
            s, db[2], content_version_ids=(p2[0].id,)
        ) as scope:
            workflow.enroll_project(
                scope, version_id=p2[0].id, command_id=rb_cmd, key="rb-key"
            )
        tx.rollback()
    assert _rows(
        db,
        "SELECT count(*) FROM lockin.project_enrollments WHERE command_id=:c",
        c=rb_cmd,
    ) == [(0,)]

    # Cross-student ownership isolation.
    with _scope(db, user=other_student) as (_, scope):
        with pytest.raises(ProjectError, match="project_not_found"):
            workflow.get_project(scope, enrollment_id=first.id)
        with pytest.raises(ProjectError, match="project_not_found"):
            workflow.cancel_project(
                scope, enrollment_id=first.id, expected_revision=1, key=uuid4().hex
            )
        with pytest.raises(ProjectError, match="project_not_found"):
            workflow.submit_project_artifact(
                scope,
                enrollment_id=first.id,
                milestone_key="m1",
                deliverable=DeliverableMetadata(deliverable_summary="Spoof."),
                command_id=uuid4(),
                key=uuid4().hex,
            )

    # Pagination & filtering.
    with _scope(db, version_ids=(p2[0].id,)) as (_, scope):
        second = workflow.enroll_project(
            scope, version_id=p2[0].id, command_id=uuid4(), key=uuid4().hex
        )
        page1, cursor = workflow.list_projects(scope, state="active", limit=1)
        assert len(page1) == 1 and cursor is not None
        page2, cursor2 = workflow.list_projects(
            scope, state="active", limit=1, cursor=cursor
        )
        assert len(page2) == 1 and cursor2 is None
        assert {page1[0].id, page2[0].id} == {first.id, second.id}


def _run_pair(fn_a, fn_b):
    barrier = Barrier(2)

    def wrap(fn):
        barrier.wait(timeout=10)
        try:
            return ("ok", fn())
        except ProjectError as err:
            return ("err", err.code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(wrap, fn_a)
        f2 = pool.submit(wrap, fn_b)
        return f1.result(timeout=30), f2.result(timeout=30)


def test_projects_concurrency_matrix(world, db) -> None:
    _, ai, _, _, _ = world
    with Session(db[0]) as s, s.begin():
        # Publish v1, then enroll concurrency tests on distinct items.
        item = c.create_content_item(s, kind="project", slug=f"race-{uuid4().hex}")
        p_dup = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=db[3].graph_id,
            taught_skills=(db[8][0],),
            milestones=("m1",),
            item_id=item.id,
        )
        p_sub = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=db[3].graph_id,
            taught_skills=(db[8][0],),
            milestones=("m1",),
        )
        p_can_sub = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=db[3].graph_id,
            taught_skills=(db[8][1],),
            milestones=("m1",),
        )
        p_can_rev = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=db[3].graph_id,
            taught_skills=(db[8][1],),
            milestones=("m1",),
        )
        p_comp = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=db[3].graph_id,
            taught_skills=(db[8][0],),
            milestones=("m1",),
        )
        p_ret = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=db[3].graph_id,
            taught_skills=(db[8][0],),
            milestones=("m1",),
        )
        rev2 = _reviewer(s, active=True, role="reviewer")

    # 1. Duplicate active enrollment race.
    def _enroll_dup():
        with _scope(db, version_ids=(p_dup[0].id,)) as (_, scope):
            return workflow.enroll_project(
                scope, version_id=p_dup[0].id, command_id=uuid4(), key=uuid4().hex
            )

    r1, r2 = _run_pair(_enroll_dup, _enroll_dup)
    assert sorted(r[0] for r in (r1, r2)) == ["err", "ok"]
    assert next(r[1] for r in (r1, r2) if r[0] == "err") == "active_project_exists"

    # 2. Simultaneous submissions on same milestone -> ordinals 1 and 2 cleanly.
    with _scope(db, version_ids=(p_sub[0].id,)) as (_, scope):
        e_sub = workflow.enroll_project(
            scope, version_id=p_sub[0].id, command_id=uuid4(), key=uuid4().hex
        )

    def _submit_sub():
        with _scope(db) as (_, scope):
            return workflow.submit_project_artifact(
                scope,
                enrollment_id=e_sub.id,
                milestone_key="m1",
                deliverable=DeliverableMetadata(deliverable_summary="Concurrent sub."),
                command_id=uuid4(),
                key=uuid4().hex,
            )

    s1, s2 = _run_pair(_submit_sub, _submit_sub)
    assert s1[0] == s2[0] == "ok"
    assert sorted((s1[1].submission_ordinal, s2[1].submission_ordinal)) == [1, 2]

    # 3. Competing reviews of the same artifact.
    art_id = s1[1].id

    def _rev_by(rid):
        def _do():
            with Session(db[0]) as s, s.begin():
                return workflow.review_project_artifact(
                    s,
                    reviewer_id=rid,
                    artifact_id=art_id,
                    expected_revision=1,
                    expected_rubric_fingerprint=p_sub[2],
                    expected_content_fingerprint=p_sub[1],
                    met=True,
                    notes="Competing review.",
                    key=uuid4().hex,
                )

        return _do

    rv1, rv2 = _run_pair(_rev_by(db[7]), _rev_by(rev2))
    assert sorted(r[0] for r in (rv1, rv2)) == ["err", "ok"]
    assert (
        next(r[1] for r in (rv1, rv2) if r[0] == "err") == "artifact_already_reviewed"
    )

    # 4. Concurrent completion calls.
    e_comp, _ = _make_approved_enrollment(db, p_comp)

    def _complete_race():
        with _scope(db) as (_, scope):
            return workflow.complete_project(
                scope, enrollment_id=e_comp.id, expected_revision=1, key=uuid4().hex
            )

    c1, c2 = _run_pair(_complete_race, _complete_race)
    assert sorted(r[0] for r in (c1, c2)) == ["err", "ok"]

    # 5. Cancellation vs submission.
    with _scope(db, version_ids=(p_can_sub[0].id,)) as (_, scope):
        e_cs = workflow.enroll_project(
            scope, version_id=p_can_sub[0].id, command_id=uuid4(), key=uuid4().hex
        )

    def _cancel_cs():
        with _scope(db) as (_, scope):
            return workflow.cancel_project(
                scope, enrollment_id=e_cs.id, expected_revision=1, key=uuid4().hex
            )

    def _submit_cs():
        with _scope(db) as (_, scope):
            return workflow.submit_project_artifact(
                scope,
                enrollment_id=e_cs.id,
                milestone_key="m1",
                deliverable=DeliverableMetadata(deliverable_summary="Race vs cancel."),
                command_id=uuid4(),
                key=uuid4().hex,
            )

    cs1, cs2 = _run_pair(_cancel_cs, _submit_cs)
    assert cs1[0] == "ok"
    assert cs2[0] in {"ok", "err"}

    # 6. Cancellation vs review.
    with _scope(db, version_ids=(p_can_rev[0].id,)) as (_, scope):
        e_cr = workflow.enroll_project(
            scope, version_id=p_can_rev[0].id, command_id=uuid4(), key=uuid4().hex
        )
        a_cr = workflow.submit_project_artifact(
            scope,
            enrollment_id=e_cr.id,
            milestone_key="m1",
            deliverable=DeliverableMetadata(deliverable_summary="Race cancel vs rev."),
            command_id=uuid4(),
            key=uuid4().hex,
        )

    def _cancel_cr():
        with _scope(db) as (_, scope):
            return workflow.cancel_project(
                scope, enrollment_id=e_cr.id, expected_revision=1, key=uuid4().hex
            )

    def _review_cr():
        with Session(db[0]) as s, s.begin():
            return workflow.review_project_artifact(
                s,
                reviewer_id=db[7],
                artifact_id=a_cr.id,
                expected_revision=1,
                expected_rubric_fingerprint=p_can_rev[2],
                expected_content_fingerprint=p_can_rev[1],
                met=True,
                notes="Race review vs cancel.",
                key=uuid4().hex,
            )

    cr1, cr2 = _run_pair(_cancel_cr, _review_cr)
    assert cr1[0] == "ok"
    assert cr2[0] in {"ok", "err"}

    # 7. Retire content vs enroll project.
    def _retire():
        with Session(db[0]) as s, s.begin():
            return gov.retire_content(
                s, p_ret[0].id, expected_revision=p_ret[0].revision
            )

    def _enroll_ret():
        with _scope(db, version_ids=(p_ret[0].id,)) as (_, scope):
            return workflow.enroll_project(
                scope, version_id=p_ret[0].id, command_id=uuid4(), key=uuid4().hex
            )

    barrier = Barrier(2)

    def _w(fn):
        barrier.wait(timeout=10)
        try:
            return ("ok", fn())
        except (ProjectError, ContentError) as err:
            return ("err", str(err))

    with ThreadPoolExecutor(max_workers=2) as pool:
        rt_f = pool.submit(_w, _retire)
        en_f = pool.submit(_w, _enroll_ret)
        rt_res, en_res = rt_f.result(timeout=30), en_f.result(timeout=30)
    assert rt_res[0] == "ok"
    assert en_res[0] in {"ok", "err"}

    # 8. Career switch vs project enrollment submission on a fresh active enrollment.
    with Session(db[0]) as s, s.begin():
        p_sw = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=db[3].graph_id,
            taught_skills=(db[8][0],),
            milestones=("m1",),
        )
    with _scope(db, version_ids=(p_sw[0].id,)) as (_, scope):
        e_sw = workflow.enroll_project(
            scope, version_id=p_sw[0].id, command_id=uuid4(), key=uuid4().hex
        )

    def _submit_sw():
        with _scope(db) as (_, scope):
            return workflow.submit_project_artifact(
                scope,
                enrollment_id=e_sw.id,
                milestone_key="m1",
                deliverable=DeliverableMetadata(
                    deliverable_summary="Concurrent switch."
                ),
                command_id=uuid4(),
                key=uuid4().hex,
            )

    career_enr = _enroll(db)
    preview = _preview(db, career_enr, ai)
    with ThreadPoolExecutor(max_workers=2) as pool:
        sw_f = pool.submit(lambda: _consume(db, preview))
        pr_f = pool.submit(_submit_sw)
        sw_res = sw_f.result(timeout=30)
        pr_res = pr_f.result(timeout=30)
    assert sw_res.enrollment_id != career_enr.id
    assert pr_res.enrollment_id == e_sw.id


def test_projects_max_catalog_and_performance_measurements(db) -> None:
    # Build a dedicated fresh graph/role world sized to MAX_CANDIDATES (512) projects
    # and measure retrieval, eligibility, ranking, query count, lifecycle and lock times.
    engine = db[0]
    with Session(engine) as s, s.begin():
        num = (
            s.scalar(
                select(GraphVersion.version)
                .order_by(GraphVersion.version.desc())
                .limit(1)
            )
            or 0
        ) + 1
        g_id = graph.create_draft(s, num)
        skills = [
            graph.create_skill(s, f"perf-s-{i}-{uuid4().hex[:6]}", f"Skill {i}")
            for i in range(256)
        ]
        graph.mutate(s, g_id, [(skills[0], skills[1])])
        graph.publish(s, g_id)
        reqs = tuple(
            roles.Requirement(sk, Decimal("1.0"), Decimal("0.7"), (i % 8) + 1, 60, True)
            for i, sk in enumerate(skills)
        )
        max_role = _role(s, g_id, "Max 256-Skill Role", reqs)
        # Seed 1 full governed project with 256 skills + 511 additional project rows via
        # cloning its approved review metadata so all 512 pass learning_content_eligible.
        template_pub, template_fp, template_rubric = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=g_id,
            taught_skills=tuple(skills),
            milestones=("m1",),
            minutes=60,
        )
        cand_ids = [template_pub.id]
        bulk_items: list[dict[str, object]] = []
        bulk_versions: list[dict[str, object]] = []
        bulk_skills: list[dict[str, object]] = []
        bulk_keys: list[dict[str, object]] = []
        rubric_json = _rubric_spec(("m1",))
        for idx in range(MAX_CANDIDATES - 1):
            iid = uuid4()
            vid = uuid4()
            sk = skills[idx % 256]
            bulk_items.append(
                {
                    "id": iid,
                    "kind": "project",
                    "slug": f"perf-p-{idx}-{uuid4().hex[:8]}",
                }
            )
            bulk_versions.append(
                {
                    "id": vid,
                    "item_id": iid,
                    "author_id": db[6],
                    "version": 1,
                    "revision": 1,
                    "title": f"Synthetic Perf Project {idx}",
                    "body": {
                        "schema_version": 1,
                        "graph_id": str(g_id),
                        "estimated_minutes": 30 + (idx % 60),
                        "objectives": [
                            {
                                "code": "obj-main",
                                "outcome": "Deliver synthetic project objective.",
                                "skill_ids": [str(sk)],
                            }
                        ],
                        "prerequisite_skill_ids": [],
                        "milestones": [
                            {
                                "code": "m1",
                                "outcome": "Complete synthetic milestone m1.",
                                "deliverables": ["Deliverable m1"],
                            }
                        ],
                        "expected_deliverables": ["Deliverable m1"],
                        "rubric_refs": [],
                    },
                    "license": LICENSE,
                    "source_url": None,
                    "state": "draft",
                }
            )
            bulk_skills.append(
                {
                    "content_version_id": vid,
                    "skill_id": sk,
                    "weight": Decimal("1.000000"),
                }
            )
            bulk_keys.append({"version_id": vid, "scoring_spec": rubric_json})
            cand_ids.append(vid)
        bulk_vids = cand_ids[1:]

        s.execute(insert(ContentItem), bulk_items)
        s.execute(insert(ContentVersion), bulk_versions)
        s.execute(insert(ContentSkill), bulk_skills)
        s.execute(insert(QuestionKey), bulk_keys)
        s.execute(
            text(
                "UPDATE lockin.content_versions "
                "SET state='review', revision=2, review_revision=2, "
                "review_fingerprint=lockin.content_fingerprint(id) "
                "WHERE id = ANY(:ids)"
            ),
            {"ids": bulk_vids},
        )
        s.execute(
            text(
                "INSERT INTO lockin.content_reviews "
                "(version_id, reviewer_id, content_revision, fingerprint, decision, notes) "
                "SELECT id, :rev, 2, review_fingerprint, 'approve', 'Synthetic bulk perf seed.' "
                "FROM lockin.content_versions WHERE id = ANY(:ids)"
            ),
            {"rev": db[7], "ids": bulk_vids},
        )
        s.execute(
            text(
                "UPDATE lockin.content_versions SET state='approved', revision=3 "
                "WHERE id = ANY(:ids)"
            ),
            {"ids": bulk_vids},
        )
        s.execute(
            text(
                "UPDATE lockin.content_versions SET state='published', revision=4 "
                "WHERE id = ANY(:ids)"
            ),
            {"ids": bulk_vids},
        )

    queries: Counter[str] = Counter()

    def _count_query(_conn, _cursor, statement, *_args):
        # Record only statement categories, never SQL text or values.
        command = statement.split()[0].upper()
        if command == "SELECT":
            if "set_config(" in statement:
                command = "timeout_set_restore"
            elif "current_setting(" in statement:
                command = "timeout_read"
            elif (
                "lockin.app_users" in statement
                and "lockin.content_versions" not in statement
            ):
                command = "student_lock_or_check"
            elif "lockin.model_versions" in statement:
                command = "model"
            elif (
                "lockin.skill_estimates" in statement
                or "lockin.evidence_events" in statement
            ):
                command = "mastery_data"
            elif "lockin.project_enrollments" in statement:
                command = "history"
            elif "learning_content_eligible(" in statement:
                command = "project_eligibility"
            else:
                command = "catalog_or_other"
        queries[command] += 1

    event.listen(engine, "before_cursor_execute", _count_query)
    try:
        cap = _capture(engine, max_role.id)
        with _scope(db, capture=cap) as (_, scope):
            queries.clear()
            single = workflow.recommend_projects(
                scope,
                role_version_id=max_role.id,
                graph_version_id=g_id,
                model_id=db[9].id,
                candidate_version_ids=(template_pub.id,),
            )
            single_queries = queries.total()
            queries.clear()
            t0 = perf_counter()
            rec = workflow.recommend_projects(
                scope,
                role_version_id=max_role.id,
                graph_version_id=g_id,
                model_id=db[9].id,
                candidate_version_ids=tuple(cand_ids),
            )
            rec_ms = round((perf_counter() - t0) * 1000, 2)
            rec_queries = queries.total()
            query_groups = dict(queries)
            assert rec.recommended[0] == single.recommended[0]
        assert len(rec.recommended) == MAX_CANDIDATES
        assert rec.recommended[0].content_version_id == template_pub.id
        assert len(rec.recommended[0].target_skill_ids) == 256

        # Lifecycle latencies + lock duration.
        with _scope(db, version_ids=(template_pub.id,)) as (_s_enr, scope):
            t1 = perf_counter()
            enr = workflow.enroll_project(
                scope, version_id=template_pub.id, command_id=uuid4(), key=uuid4().hex
            )
            enr_ms = round((perf_counter() - t1) * 1000, 2)
        with _scope(db) as (_, scope):
            t2 = perf_counter()
            art = workflow.submit_project_artifact(
                scope,
                enrollment_id=enr.id,
                milestone_key="m1",
                deliverable=DeliverableMetadata(
                    deliverable_summary="Max catalog test."
                ),
                command_id=uuid4(),
                key=uuid4().hex,
            )
            sub_ms = round((perf_counter() - t2) * 1000, 2)
        with Session(engine) as s, s.begin():
            t3 = perf_counter()
            workflow.review_project_artifact(
                s,
                reviewer_id=db[7],
                artifact_id=art.id,
                expected_revision=1,
                expected_rubric_fingerprint=template_rubric,
                expected_content_fingerprint=template_fp,
                met=True,
                notes="Approved perf check.",
                key=uuid4().hex,
            )
            rev_ms = round((perf_counter() - t3) * 1000, 2)
        with _scope(db) as (_, scope):
            t4 = perf_counter()
            workflow.complete_project(
                scope, enrollment_id=enr.id, expected_revision=1, key=uuid4().hex
            )
            comp_ms = round((perf_counter() - t4) * 1000, 2)
    finally:
        event.remove(engine, "before_cursor_execute", _count_query)

    measurement = {
        "candidates": MAX_CANDIDATES,
        "role_skills": 256,
        "max_project_skills": 256,
        "recommend_ms": rec_ms,
        "recommend_queries": rec_queries,
        "single_candidate_queries": single_queries,
        "query_groups": query_groups,
        "enroll_ms": enr_ms,
        "submit_ms": sub_ms,
        "review_ms": rev_ms,
        "complete_ms": comp_ms,
    }
    print("projects measured:", json.dumps(measurement, sort_keys=True))
    assert rec_queries == single_queries
    assert rec_queries < 150


def test_projects_unavailable_capabilities_and_projection(db) -> None:
    with Session(db[0]) as s, s.begin():
        proj = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=db[3].graph_id,
            taught_skills=(db[8][0],),
        )
    cap = _capture(db[0], db[3].id)
    with _scope(db, capture=cap) as (_, scope):
        rec = workflow.recommend_projects(
            scope,
            role_version_id=db[3].id,
            graph_version_id=db[3].graph_id,
            model_id=db[9].id,
            candidate_version_ids=(proj[0].id,),
        )
    assert rec.unavailable_capabilities == UNAVAILABLE_CAPABILITIES
    projection = recommender.project_effort_projection(rec.recommended[0])
    assert projection.auto_scheduled is False
    assert projection.difficulty is None
    assert projection.estimated_minutes == 90


def test_projects_migration_downgrade_and_reupgrade(db) -> None:
    _engine, infra = db[0], db[1]
    career_enr = _enroll(db)
    cfg = infra.alembic()
    alembic_command.downgrade(cfg, "0017")
    assert _rows(
        db,
        "SELECT (SELECT version_num FROM lockin.alembic_version), "
        "(SELECT count(*) FROM pg_tables WHERE schemaname='lockin'), "
        "(SELECT count(*) FROM pg_extension WHERE extname='vector')",
    ) == [("0017", 44, 1)]
    alembic_command.upgrade(cfg, "head")
    alembic_command.check(cfg)
    assert _rows(
        db,
        "SELECT (SELECT version_num FROM lockin.alembic_version), "
        "(SELECT count(*) FROM pg_tables WHERE schemaname='lockin'), "
        "(SELECT count(*) FROM lockin.enrollments WHERE id=:id)",
        id=career_enr.id,
    ) == [("0019", 49, 1)]


# FR-18 / NFR-01,03,06: J9 resource limits and atomic Operations events.
def _j9_project(db, milestones=("m1",)):
    with Session(db[0]) as session, session.begin():
        return _publish_project(
            session,
            author=db[6],
            reviewer=db[7],
            graph_id=db[3].graph_id,
            taught_skills=(db[8][0],),
            milestones=milestones,
        )


def _j9_enroll(db, project, *, user=None):
    with _scope(db, user=user, version_ids=(project[0].id,)) as (_, scope):
        return workflow.enroll_project(
            scope, version_id=project[0].id, command_id=uuid4(), key=uuid4().hex
        )


def _j9_submit(scope, enrollment, milestone="m1", *, command_id=None, key=None):
    return workflow.submit_project_artifact(
        scope,
        enrollment_id=enrollment.id,
        milestone_key=milestone,
        deliverable=DeliverableMetadata(
            deliverable_summary="Private synthetic summary",
            external_url="https://example.test/private",
            object_key=f"projects/{enrollment.user_id}/{enrollment.id}/{milestone}/private.txt",
        ),
        command_id=command_id or uuid4(),
        key=key or uuid4().hex,
    )


def _j9_review(session, db, enrollment, artifact, key, *, met):
    return workflow.review_project_artifact(
        session,
        reviewer_id=db[7],
        artifact_id=artifact.id,
        expected_revision=1,
        expected_rubric_fingerprint=enrollment.rubric_fingerprint,
        expected_content_fingerprint=artifact.content_fingerprint,
        met=met,
        notes="Private synthetic notes",
        key=key,
    )


def _j9_events(db, user):
    return _rows(
        db,
        "SELECT event_type, aggregate_id, payload FROM lockin.outbox "
        "WHERE user_id=:u AND event_type LIKE 'project.%' ORDER BY event_type",
        u=user,
    )


def _j9_direct_insert(session, enrollment, milestone, ordinal, error):
    with pytest.raises(IntegrityError, match=error), session.begin_nested():
        session.execute(
            insert(ProjectArtifact).values(
                enrollment_id=enrollment.id,
                user_id=enrollment.user_id,
                version_id=enrollment.version_id,
                milestone_key=milestone,
                submission_ordinal=ordinal,
                content_fingerprint=enrollment.content_fingerprint,
                deliverable_summary="Synthetic direct insert",
                command_id=uuid4(),
                command_fingerprint="c" * 64,
            )
        )


def test_projects_j9_milestone_limit(db) -> None:
    project = _j9_project(db, ("m1", "m2"))
    enrollment = _j9_enroll(db, project)
    with _scope(db) as (_, scope):
        first = _j9_submit(scope, enrollment)
    with Session(db[0]) as session, session.begin():
        assert (
            _j9_review(
                session, db, enrollment, first, uuid4().hex, met=False
            ).review_state
            == "rejected"
        )
        other = _student(session)
    with _scope(db) as (session, scope):
        for n in range(2, 10):
            assert _j9_submit(scope, enrollment).submission_ordinal == n
        command_id, key = uuid4(), uuid4().hex
        tenth = _j9_submit(scope, enrollment, command_id=command_id, key=key)
        assert tenth.submission_ordinal == 10
        for replay_key in (key, uuid4().hex):
            replay = _j9_submit(
                scope, enrollment, command_id=command_id, key=replay_key
            )
            assert replay.replayed and replay.id == tenth.id
        with pytest.raises(ProjectError, match="milestone_submission_limit"):
            _j9_submit(scope, enrollment)
        _j9_direct_insert(session, enrollment, "m1", 11, "milestone_submission_limit")
        assert _j9_submit(scope, enrollment, "m2").submission_ordinal == 1
        detail = workflow.get_project(scope, enrollment_id=enrollment.id)
        assert len(detail.artifacts) == 11
        assert sum(a.review_state == "rejected" for a in detail.artifacts) == 1

    other_enrollment = _j9_enroll(db, project, user=other)
    with _scope(db, user=other) as (_, scope):
        assert _j9_submit(scope, other_enrollment).submission_ordinal == 1
    with _scope(db) as (_, scope):
        workflow.cancel_project(
            scope, enrollment_id=enrollment.id, expected_revision=1, key=uuid4().hex
        )
    next_enrollment = _j9_enroll(db, project)
    with _scope(db) as (_, scope):
        assert _j9_submit(scope, next_enrollment).submission_ordinal == 1
        assert (
            len(workflow.get_project(scope, enrollment_id=enrollment.id).artifacts)
            == 11
        )


def test_projects_j9_enrollment_limit(db) -> None:
    enrollment = _j9_enroll(db, _j9_project(db, tuple(f"m{i}" for i in range(1, 12))))
    with _scope(db) as (_, scope):
        for i in range(99):
            assert (
                _j9_submit(scope, enrollment, f"m{i // 10 + 1}").submission_ordinal
                == i % 10 + 1
            )
        assert (
            len(workflow.get_project(scope, enrollment_id=enrollment.id).artifacts)
            == 99
        )
    key, command_id = uuid4().hex, uuid4()
    with Session(db[0]) as session, session.begin() as tx:
        with learning.synthetic_student_scope(session, db[2]) as scope:
            rolled_back = _j9_submit(
                scope, enrollment, "m10", key=key, command_id=command_id
            )
            with pytest.raises(ProjectError, match="enrollment_submission_limit"):
                _j9_submit(scope, enrollment, "m11")
        tx.rollback()
    assert len(_j9_events(db, db[2])) == 100
    with _scope(db) as (session, scope):
        last = _j9_submit(scope, enrollment, "m10", key=key, command_id=command_id)
        assert last.id != rolled_back.id and last.submission_ordinal == 10
        assert _j9_submit(
            scope, enrollment, "m10", key=key, command_id=command_id
        ).replayed
        rejected_key = uuid4().hex
        with pytest.raises(ProjectError, match="enrollment_submission_limit"):
            _j9_submit(scope, enrollment, "m11", key=rejected_key)
        assert not session.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM lockin.idempotency_keys WHERE key=:key)"
            ),
            {"key": rejected_key},
        )
        _j9_direct_insert(session, enrollment, "m11", 1, "enrollment_submission_limit")
        page, cursor = workflow.list_project_artifacts(
            scope, enrollment_id=enrollment.id, limit=99
        )
        tail, end = workflow.list_project_artifacts(
            scope, enrollment_id=enrollment.id, cursor=cursor
        )
        assert len(page) == 99 and len(tail) == 1 and end is None
        assert len({a.id for a in (*page, *tail)}) == 100
    assert len(_j9_events(db, db[2])) == 101


def test_projects_j9_final_slot_races(db) -> None:
    project = _j9_project(db, tuple(f"m{i}" for i in range(1, 13)))
    enrollment = _j9_enroll(db, project)

    def submit(milestone):
        with _scope(db) as (_, scope):
            return _j9_submit(scope, enrollment, milestone).id

    with _scope(db) as (_, scope):
        for _ in range(9):
            _j9_submit(scope, enrollment)
    results = _run_pair(lambda: submit("m1"), lambda: submit("m1"))
    assert sorted(status for status, _ in results) == ["err", "ok"]
    assert ("err", "milestone_submission_limit") in results
    with _scope(db) as (_, scope):
        for i in range(89):
            _j9_submit(scope, enrollment, f"m{i // 10 + 2}")
    results = _run_pair(lambda: submit("m11"), lambda: submit("m12"))
    assert sorted(status for status, _ in results) == ["err", "ok"]
    assert ("err", "enrollment_submission_limit") in results
    with _scope(db) as (_, scope):
        artifacts = workflow.get_project(scope, enrollment_id=enrollment.id).artifacts
        assert len(artifacts) == 100
        assert sum(a.milestone_key == "m1" for a in artifacts) == 10
    assert len(_j9_events(db, db[2])) == 101


def test_projects_j9_lifecycle_outbox(db) -> None:
    project = _j9_project(db)
    enrollment = _j9_enroll(db, project)
    with _scope(db, version_ids=(project[0].id,)) as (_, scope):
        assert workflow.enroll_project(
            scope,
            version_id=project[0].id,
            command_id=enrollment.command_id,
            key=uuid4().hex,
        ).replayed
        artifact = _j9_submit(scope, enrollment)
        assert _j9_submit(scope, enrollment, command_id=artifact.command_id).replayed
        with pytest.raises(ProjectError, match="project_milestones_incomplete"):
            workflow.complete_project(
                scope, enrollment_id=enrollment.id, expected_revision=1, key=uuid4().hex
            )
    review_key = uuid4().hex
    with Session(db[0]) as session, session.begin() as tx:
        _j9_review(session, db, enrollment, artifact, review_key, met=True)
        tx.rollback()
    assert len(_j9_events(db, db[2])) == 2
    with Session(db[0]) as session, session.begin():
        assert (
            _j9_review(
                session, db, enrollment, artifact, review_key, met=True
            ).review_state
            == "approved"
        )
        assert _j9_review(
            session, db, enrollment, artifact, review_key, met=True
        ).replayed
    key = uuid4().hex
    with _scope(db) as (_, scope):
        for replayed in (False, True):
            assert (
                workflow.complete_project(
                    scope, enrollment_id=enrollment.id, expected_revision=1, key=key
                ).replayed
                is replayed
            )
    cancelled = _j9_enroll(db, project)
    key = uuid4().hex
    with _scope(db) as (_, scope):
        for replayed in (False, True):
            assert (
                workflow.cancel_project(
                    scope, enrollment_id=cancelled.id, expected_revision=1, key=key
                ).replayed
                is replayed
            )
    expected = {
        ("project.enrolled", enrollment.id),
        ("project.enrolled", cancelled.id),
        ("project.completed", enrollment.id),
        ("project.cancelled", cancelled.id),
        ("project.artifact.submitted", artifact.id),
        ("project.artifact.reviewed", artifact.id),
    }
    events = _j9_events(db, db[2])
    assert len(events) == len(expected)
    assert {(kind, entity_id) for kind, entity_id, _ in events} == expected
    for kind, entity_id, payload in events:
        assert payload == {
            "schema_version": 1,
            "operation_id": str(entity_id),
            "outcome": "cancelled" if kind == "project.cancelled" else "succeeded",
        }
