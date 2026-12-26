"""FR-23/FR-27, NFR-01/03/04/06/08: isolated PostgreSQL portfolio & resume suite.

Synthetic students, profiles, projects, evidence, consent notices and resumes only.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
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
from lockin_api.application.workflows import portfolio_resume as wf
from lockin_api.application.workflows import projects as project_wf
from lockin_api.application.workflows import student_learning as learning
from lockin_api.application.workflows.career_readiness import ReadinessRequest
from lockin_api.career import resume_contracts as rc
from lockin_api.consent import service as consent_svc
from lockin_api.consent.policy import PolicyCatalogue, SyntheticPolicy
from lockin_api.db.base import Base
from lockin_api.db.provision import admin_connection, provision_database
from lockin_api.identity.service import transition_account
from lockin_api.intelligence.models import EvidenceEvent
from lockin_api.operations import service as ops
from lockin_api.operations.contracts import OperationsError
from lockin_api.projects import portfolio_contracts as pc
from lockin_api.projects.portfolio_models import PortfolioArtifact

from .test_assessment_integration import _student
from .test_career_switching_integration import _consume, _preview
from .test_career_switching_integration import db as switch_db
from .test_career_switching_integration import world as switch_world
from .test_curriculum_integration import _rows
from .test_governance_integration import _publish, _quiz
from .test_mastery_integration import _attempt
from .test_planning_integration import _enroll
from .test_projects_integration import _make_approved_enrollment, _publish_project
from .test_student_learning_integration import _capture

pytestmark = pytest.mark.integration

ACTIVE_PORTFOLIO_POLICY = PolicyCatalogue(
    (
        SyntheticPolicy(
            purpose="public_portfolio",
            version="synthetic.portfolio.v1",
            contents="Synthetic public portfolio consent notice.",
            active=True,
        ),
    )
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


def _grant_portfolio(db, user=None, *, expected_revision=0):
    with Session(db[0]) as s, s.begin():
        return consent_svc.grant(
            s,
            user or db[2],
            purpose="public_portfolio",
            policy_version="synthetic.portfolio.v1",
            request_id=uuid4(),
            expected_revision=expected_revision,
            catalogue=ACTIVE_PORTFOLIO_POLICY,
        )


def _withdraw_portfolio(db, user=None):
    with Session(db[0]) as s, s.begin():
        return consent_svc.withdraw(
            s,
            user or db[2],
            purpose="public_portfolio",
            policy_version="synthetic.portfolio.v1",
            request_id=uuid4(),
            catalogue=ACTIVE_PORTFOLIO_POLICY,
        )


def _give_evidence(db, skill_id: UUID, *, correct: bool = True, user=None) -> UUID:
    student = user or db[2]
    with Session(db[0]) as s, s.begin():
        draft = _quiz(s, db[6], db[3].graph_id, skill_id)
        pub = _publish(s, draft, db[7])
    _attempt((*db[:2], student, *db[3:10]), correct=correct, quiz=pub)
    with Session(db[0]) as s, s.begin():
        ev_id = s.scalar(
            select(EvidenceEvent.id)
            .where(EvidenceEvent.user_id == student, EvidenceEvent.skill_id == skill_id)
            .order_by(EvidenceEvent.event_seq.desc())
            .limit(1)
        )
        assert ev_id is not None
        return ev_id


def test_portfolio_resume_schema_guards_fks_rls_and_runtime_fence(db) -> None:
    engine, infra = db[0], db[1]
    assert len(Base.metadata.tables) == 48
    assert _rows(db, "SELECT count(*) FROM pg_tables WHERE schemaname='lockin'") == [
        (49,)
    ]
    assert _rows(db, "SELECT version_num FROM lockin.alembic_version") == [("0019",)]
    # All FKs are ON DELETE NO ACTION ('a').
    fk_actions = _rows(
        db,
        "SELECT confdeltype::text FROM pg_constraint WHERE contype='f' "
        "AND conrelid IN ('lockin.portfolio_artifacts'::regclass,'lockin.share_links'::regclass,'lockin.resume_drafts'::regclass)",
    )
    assert len(fk_actions) == 14 and {r[0] for r in fk_actions} == {"a"}
    rls = _rows(
        db,
        "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
        "WHERE relnamespace='lockin'::regnamespace "
        "AND relname IN ('portfolio_artifacts','share_links','resume_drafts') ORDER BY relname",
    )
    assert rls == [
        ("portfolio_artifacts", True, False),
        ("resume_drafts", True, False),
        ("share_links", True, False),
    ]
    assert _rows(
        db,
        "SELECT count(*) FROM pg_policies WHERE schemaname='lockin' "
        "AND tablename IN ('portfolio_artifacts','share_links','resume_drafts')",
    ) == [(0,)]
    for table in ("portfolio_artifacts", "share_links", "resume_drafts"):
        assert _rows(
            db,
            "SELECT count(*) FROM information_schema.role_table_grants "
            "WHERE table_schema='lockin' AND table_name=:t "
            "AND grantee IN ('PUBLIC','lockin_app')",
            t=table,
        ) == [(0,)]
    for fn in (
        "lockin.guard_portfolio_artifact()",
        "lockin.guard_share_link()",
        "lockin.guard_resume_draft()",
    ):
        assert _rows(
            db,
            "SELECT count(*) FROM pg_proc p "
            "CROSS JOIN LATERAL aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a "
            "WHERE p.oid = to_regprocedure(:f) "
            "AND a.grantee IN (0, 'lockin_app'::regrole::oid)",
            f=fn,
        ) == [(0,)]

    migration_url = make_url(infra.migration.migration_database_url.get_secret_value())
    runtime_url = make_url(infra.settings.application_database_url.get_secret_value())
    runtime_engine = create_engine(runtime_url, hide_parameters=True)
    try:
        with runtime_engine.connect() as conn:
            for table in ("portfolio_artifacts", "share_links", "resume_drafts"):
                with pytest.raises(DBAPIError), conn.begin():
                    conn.execute(text(f"SELECT * FROM lockin.{table}"))
        assert migration_url.password is not None and runtime_url.password is not None
        with admin_connection(infra.admin_values, migration_url.database) as c_admin:
            provision_database(c_admin, migration_url.password, runtime_url.password)
            provision_database(c_admin, migration_url.password, runtime_url.password)
        with runtime_engine.connect() as conn, pytest.raises(DBAPIError), conn.begin():
            conn.execute(text("SELECT * FROM lockin.portfolio_artifacts"))
    finally:
        runtime_engine.dispose()

    # Forged provenance & DELETE/TRUNCATE rejected directly in DB guard.
    with (
        Session(engine) as s,
        s.begin(),
        pytest.raises(IntegrityError),
        s.begin_nested(),
    ):
        s.execute(
            insert(PortfolioArtifact).values(
                user_id=db[2],
                title="Forged",
                description="Trying to elevate self-reported.",
                provenance="assessed",
                verification_basis="accepted_quiz_evidence",
                command_id=uuid4(),
                command_fingerprint="a" * 64,
            )
        )
    with _scope(db) as (_, scope):
        art = wf.create_portfolio_artifact(
            scope,
            title="Standalone",
            description="Self-reported note.",
            command_id=uuid4(),
            key=uuid4().hex,
        )
    with Session(engine) as s, s.begin():
        with pytest.raises(DBAPIError), s.begin_nested():
            s.execute(
                text("DELETE FROM lockin.portfolio_artifacts WHERE id=:id"),
                {"id": art.id},
            )
        with pytest.raises(DBAPIError), s.begin_nested():
            s.execute(text("TRUNCATE lockin.portfolio_artifacts"))
        with pytest.raises(DBAPIError), s.begin_nested():
            s.execute(text("TRUNCATE lockin.share_links"))
        with pytest.raises(DBAPIError), s.begin_nested():
            s.execute(text("TRUNCATE lockin.resume_drafts"))


def test_portfolio_resume_provenance_sources_isolation_and_archival(db) -> None:
    with Session(db[0]) as s, s.begin():
        other_student = _student(s)
        proj = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=db[3].graph_id,
            taught_skills=(db[8][0],),
            milestones=("m1",),
        )
    ev_id = _give_evidence(db, db[8][0], correct=True)
    enrolled, reviewed_arts = _make_approved_enrollment(db, proj)
    with _scope(db, user=other_student) as (_, other_scope):
        with pytest.raises(pc.PortfolioError, match="source_owner_mismatch"):
            wf.create_portfolio_artifact(
                other_scope,
                title="Spoof evidence",
                description="Other student evidence.",
                evidence_id=ev_id,
                command_id=uuid4(),
                key=uuid4().hex,
            )
        with pytest.raises(pc.PortfolioError, match="source_owner_mismatch"):
            wf.create_portfolio_artifact(
                other_scope,
                title="Spoof project",
                description="Other student project.",
                project_artifact_id=reviewed_arts[0].id,
                command_id=uuid4(),
                key=uuid4().hex,
            )

    with _scope(db) as (_, scope):
        a_self = wf.create_portfolio_artifact(
            scope,
            title="Self-reported Hackathon",
            description="Built synthetic CLI.",
            command_id=uuid4(),
            key=uuid4().hex,
        )
        assert (a_self.provenance, a_self.verification_basis) == (
            "self_reported",
            "self_reported_only",
        )
        a_ev = wf.create_portfolio_artifact(
            scope,
            title="Quiz Evidence",
            description="Accepted quiz observation.",
            evidence_id=ev_id,
            command_id=uuid4(),
            key=uuid4().hex,
        )
        assert (a_ev.provenance, a_ev.verification_basis) == (
            "assessed",
            "accepted_quiz_evidence",
        )
        a_rev = wf.create_portfolio_artifact(
            scope,
            title="Reviewed Project",
            description="Approved synthetic rubric milestone.",
            project_artifact_id=reviewed_arts[0].id,
            command_id=uuid4(),
            key=uuid4().hex,
        )
        assert (a_rev.provenance, a_rev.verification_basis) == (
            "reviewed",
            "synthetic_rubric_approved",
        )
        a_enr = wf.create_portfolio_artifact(
            scope,
            title="Enrollment Showcase",
            description="Completed enrollment without single artifact pin.",
            project_enrollment_id=enrolled.id,
            command_id=uuid4(),
            key=uuid4().hex,
        )
        assert (a_enr.provenance, a_enr.verification_basis) == (
            "self_reported",
            "project_enrollment_unverified",
        )
        with pytest.raises(pc.PortfolioError, match="source_disjoint_violation"):
            wf.create_portfolio_artifact(
                scope,
                title="Mixed",
                description="Cannot combine evidence + project.",
                evidence_id=ev_id,
                project_enrollment_id=enrolled.id,
                command_id=uuid4(),
                key=uuid4().hex,
            )

        # Update editable fields while active; archive is terminal.
        updated = wf.update_portfolio_artifact(
            scope,
            artifact_id=a_self.id,
            expected_revision=1,
            title="Updated Hackathon",
            visibility="shared",
            publication_intent="share_requested",
            key=uuid4().hex,
        )
        assert updated.revision == 2 and updated.visibility == "shared"
        archived = wf.archive_portfolio_artifact(
            scope,
            artifact_id=a_self.id,
            expected_revision=2,
            key=uuid4().hex,
        )
        assert archived.state == "archived" and archived.archived_at is not None
        with pytest.raises(pc.PortfolioError, match="artifact_inactive"):
            wf.update_portfolio_artifact(
                scope,
                artifact_id=a_self.id,
                expected_revision=3,
                title="Reactivate attempt",
                key=uuid4().hex,
            )


def test_portfolio_resume_share_links_consent_ttl_and_replay(db) -> None:
    with _scope(db) as (_, scope):
        art = wf.create_portfolio_artifact(
            scope,
            title="Shareable Project",
            description="Synthetic metadata-only artifact.",
            visibility="shared",
            publication_intent="share_requested",
            command_id=uuid4(),
            key=uuid4().hex,
        )
        # Missing consent -> denied.
        with pytest.raises(
            pc.PortfolioError, match="public_portfolio_consent_required"
        ):
            wf.create_share_link(
                scope,
                artifact_id=art.id,
                ttl_seconds=3600,
                command_id=uuid4(),
                key=uuid4().hex,
                catalogue=ACTIVE_PORTFOLIO_POLICY,
            )
    # Grant synthetic consent.
    _grant_portfolio(db, expected_revision=0)

    # TTL boundaries (< 60s and > 30d rejected).
    with _scope(db) as (_, scope):
        for bad_ttl in (59, 30 * 24 * 60 * 60 + 1):
            with pytest.raises(pc.PortfolioError, match="share_link_ttl_invalid"):
                wf.create_share_link(
                    scope,
                    artifact_id=art.id,
                    ttl_seconds=bad_ttl,
                    command_id=uuid4(),
                    key=uuid4().hex,
                    catalogue=ACTIVE_PORTFOLIO_POLICY,
                )
        cmd1 = uuid4()
        key1 = uuid4().hex
        res1 = wf.create_share_link(
            scope,
            artifact_id=art.id,
            ttl_seconds=60,
            command_id=cmd1,
            key=key1,
            catalogue=ACTIVE_PORTFOLIO_POLICY,
        )
        assert (
            res1.raw_token is not None and not res1.replayed and res1.token_recoverable
        )
        # Raw token is never persisted in DB.
        assert _rows(
            db,
            "SELECT count(*) FROM lockin.share_links WHERE token_hash=:raw",
            raw=res1.raw_token,
        ) == [(0,)]
        # Exact replay returns NO raw token and consumes NO additional slot.
        replay = wf.create_share_link(
            scope,
            artifact_id=art.id,
            ttl_seconds=60,
            command_id=cmd1,
            key=key1,
            catalogue=ACTIVE_PORTFOLIO_POLICY,
        )
        assert replay.link.id == res1.link.id
        assert (
            replay.raw_token is None
            and replay.replayed
            and not replay.token_recoverable
        )

        # Fill remaining 4 active slots (including exact 30d upper bound); 6th fails.
        for idx in range(4):
            wf.create_share_link(
                scope,
                artifact_id=art.id,
                ttl_seconds=30 * 24 * 60 * 60 if idx == 0 else 3600,
                command_id=uuid4(),
                key=uuid4().hex,
                catalogue=ACTIVE_PORTFOLIO_POLICY,
            )
        with pytest.raises(pc.PortfolioError, match="active_share_link_limit"):
            wf.create_share_link(
                scope,
                artifact_id=art.id,
                ttl_seconds=3600,
                command_id=uuid4(),
                key=uuid4().hex,
                catalogue=ACTIVE_PORTFOLIO_POLICY,
            )
        # Revoking 1 link immediately frees a slot.
        wf.revoke_share_link(scope, share_id=res1.link.id, key=uuid4().hex)
        res_new = wf.create_share_link(
            scope,
            artifact_id=art.id,
            ttl_seconds=3600,
            command_id=uuid4(),
            key=uuid4().hex,
            catalogue=ACTIVE_PORTFOLIO_POLICY,
        )
        assert res_new.raw_token is not None

    # Effective eligibility check before withdrawal (actual public publication stays False).
    with Session(db[0]) as s, s.begin():
        elig = wf.evaluate_share_eligibility(
            s, raw_token=res_new.raw_token, catalogue=ACTIVE_PORTFOLIO_POLICY
        )
        assert elig.effective_publication_eligible is True
        assert elig.actual_public_publication is False
        assert elig.public_publication_status == "disabled_in_milestone"

    # Withdraw consent -> immediately ineligible.
    _withdraw_portfolio(db)
    with Session(db[0]) as s, s.begin():
        after_w = wf.evaluate_share_eligibility(
            s, raw_token=res_new.raw_token, catalogue=ACTIVE_PORTFOLIO_POLICY
        )
        assert after_w.effective_publication_eligible is False

    # Re-grant consent -> old link bound to earlier grant stays permanently ineligible!
    _grant_portfolio(db, expected_revision=2)
    with Session(db[0]) as s, s.begin():
        after_regrant = wf.evaluate_share_eligibility(
            s, raw_token=res_new.raw_token, catalogue=ACTIVE_PORTFOLIO_POLICY
        )
        assert after_regrant.effective_publication_eligible is False
        assert after_regrant.eligibility_reason == "consent_binding_superseded"

    # Account suspension and artifact archival invalidate effective eligibility.
    with _scope(db) as (_, scope):
        art2 = wf.create_portfolio_artifact(
            scope,
            title="Suspend Check",
            description="Testing account suspension.",
            visibility="shared",
            publication_intent="share_requested",
            command_id=uuid4(),
            key=uuid4().hex,
        )
        link2 = wf.create_share_link(
            scope,
            artifact_id=art2.id,
            ttl_seconds=3600,
            command_id=uuid4(),
            key=uuid4().hex,
            catalogue=ACTIVE_PORTFOLIO_POLICY,
        )
        assert link2.raw_token is not None
        wf.archive_portfolio_artifact(
            scope, artifact_id=art2.id, expected_revision=1, key=uuid4().hex
        )
    with Session(db[0]) as s, s.begin():
        arch_elig = wf.evaluate_share_eligibility(
            s, raw_token=link2.raw_token, catalogue=ACTIVE_PORTFOLIO_POLICY
        )
        assert arch_elig.effective_publication_eligible is False
        assert arch_elig.eligibility_reason == "artifact_archived"
    with Session(db[0]) as s, s.begin():
        transition_account(s, db[2], "suspended", expected_epoch=1)
    with Session(db[0]) as s, s.begin():
        susp = wf.evaluate_share_eligibility(
            s, raw_token=link2.raw_token, catalogue=ACTIVE_PORTFOLIO_POLICY
        )
        assert susp.effective_publication_eligible is False
        assert susp.eligibility_reason == "account_ineligible"


def test_portfolio_resume_journeys_versioning_retirement_and_boundaries(
    world, db
) -> None:
    _, ai, data, full, _extra = world
    swe = db[3]
    career_enr = _enroll(db)

    # First-year student with zero experience & zero evidence -> no fabricated facts.
    with _scope(db) as (_, scope):
        fy = wf.create_resume_draft(
            scope,
            title="First-Year Resume",
            command_id=uuid4(),
            key=uuid4().hex,
        )
        assert fy.body["experience"] == []
        assert fy.body["education"] == []
        assert fy.body["skills"] == []
        assert fy.body["projects"] == []
        assert "email" not in fy.body["header"]["contact_fields"]  # type: ignore[index]

    # Publish project, complete & retire it; build portfolio & evidence-backed SWE resume.
    with Session(db[0]) as s, s.begin():
        proj = _publish_project(
            s,
            author=db[6],
            reviewer=db[7],
            graph_id=swe.graph_id,
            taught_skills=(db[8][0],),
            milestones=("m1",),
        )
    enrolled, _ = _make_approved_enrollment(
        db, proj, career_enrollment=career_enr, role_version_id=swe.id
    )
    with _scope(db) as (_, scope):
        project_wf.complete_project(
            scope, enrollment_id=enrolled.id, expected_revision=1, key=uuid4().hex
        )
    with Session(db[0]) as s, s.begin():
        gov.retire_content(s, proj[0].id, expected_revision=proj[0].revision)
    _give_evidence(db, db[8][0], correct=True)

    # Readiness baseline before portfolio/resume creation.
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
    before_ev_count = _rows(
        db, "SELECT count(*) FROM lockin.evidence_events WHERE user_id=:u", u=db[2]
    )

    sections = rc.StudentResumeSections(
        contact_fields={"note": "synthetic-contact-₹"},
        achievements=(
            rc.AchievementEntry(
                title="Built Tool",
                description="Self-reported synthetic tool.",
                provenance="self_reported",
            ),
        ),
    )
    with _scope(db, capture=cap_swe) as (_, scope):
        # Portfolio artifact preserves retired project history.
        p_art = wf.create_portfolio_artifact(
            scope,
            title="Retired Project Showcase",
            description="Preserved after retirement.",
            project_enrollment_id=enrolled.id,
            command_id=uuid4(),
            key=uuid4().hex,
        )
        assert p_art.pinned_content_version_id == proj[0].id

        # Forged achievement provenance rejected.
        with pytest.raises(rc.ResumeError, match="forged_provenance_rejected"):
            wf.create_resume_draft(
                scope,
                title="Forged Resume",
                sections=rc.StudentResumeSections(
                    achievements=(
                        rc.AchievementEntry(
                            title="Fake",
                            description="Forged assessed badge.",
                            provenance="assessed",
                        ),
                    )
                ),
                command_id=uuid4(),
                key=uuid4().hex,
            )

        v1 = wf.create_resume_draft(
            scope,
            title="SWE Resume v1",
            sections=sections,
            career_enrollment_id=career_enr.id,
            model_id=db[9].id,
            command_id=uuid4(),
            key=uuid4().hex,
        )
        assert v1.version == 1 and v1.state == "draft"
        # Missing role skills with zero evidence/project/lesson must NOT be added.
        skill_ids_in_resume = {s["skill_id"] for s in v1.body["skills"]}  # type: ignore[attr-defined]
        assert str(db[8][0]) in skill_ids_in_resume
        assert str(db[8][1]) not in skill_ids_in_resume

        # Update draft (CAS) and finalize -> permanently immutable.
        v1_u = wf.update_resume_draft(
            scope,
            resume_id=v1.id,
            expected_revision=1,
            title="SWE Resume v1 Final",
            sections=sections,
            key=uuid4().hex,
        )
        v1_fin = wf.finalize_resume_draft(
            scope,
            resume_id=v1_u.id,
            expected_revision=2,
            key=uuid4().hex,
        )
        assert v1_fin.state == "finalized" and v1_fin.finalized_at is not None
        with pytest.raises(rc.ResumeError, match="resume_finalized"):
            wf.update_resume_draft(
                scope,
                resume_id=v1_fin.id,
                expected_revision=3,
                title="Mutate finalized",
                sections=sections,
                key=uuid4().hex,
            )

        # Structured JSON export marks PDF unavailable.
        exported = wf.export_resume_json(scope, resume_id=v1_fin.id)
        assert exported.actual_pdf_available is False
        assert exported.body_fingerprint == v1_fin.body_fingerprint

        # Readiness & evidence untouched by portfolio/resume creation.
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
    assert (
        _rows(
            db, "SELECT count(*) FROM lockin.evidence_events WHERE user_id=:u", u=db[2]
        )
        == before_ev_count
    )

    # Switch career SWE -> AI/ML; v1 finalized snapshot stays untouched, v2 targets AI/ML.
    preview = _preview(db, career_enr, ai)
    _consume(db, preview)
    with _scope(db, capture=_capture(db[0], ai.id)) as (_, scope):
        v2 = wf.create_resume_draft(
            scope,
            title="AI/ML Resume v2",
            lineage_id=v1_fin.lineage_id,
            role_version_id=ai.id,
            graph_version_id=ai.graph_id,
            model_id=db[9].id,
            command_id=uuid4(),
            key=uuid4().hex,
        )
        assert v2.lineage_id == v1_fin.lineage_id and v2.version == 2
        assert v2.role_version_id == ai.id
        v1_check = wf.get_resume(scope, resume_id=v1_fin.id)
        assert v1_check.role_version_id == swe.id
        assert v1_check.body_fingerprint == v1_fin.body_fingerprint
    _ = data, full


def test_portfolio_resume_unicode_canonical_128kib_and_rollback(db) -> None:
    # Verify exact Python <-> PostgreSQL UTF-8 canonical JSON fingerprint parity
    # with multibyte Unicode (Devanagari/CJK/emoji) and exact 131072 vs 131073 boundary.
    with _scope(db) as (_, scope):
        base = wf.create_resume_draft(
            scope, title="Unicode Base", command_id=uuid4(), key=uuid4().hex
        )
    award_base = rc.AwardEntry(title="₹日本語", issuer="Équipe", summary="x")
    probe = dict(base.body)
    probe["awards"] = [award_base.model_dump(mode="json")]
    _, _, probe_len = rc.validate_and_fingerprint_body(probe)
    delta = rc.MAX_RESUME_BYTES - (probe_len - 1)
    exact_summary = ("₹" * (delta // 3)) + ("a" * (delta % 3))
    sections_exact = rc.StudentResumeSections(
        awards=(rc.AwardEntry(title="₹日本語", issuer="Équipe", summary=exact_summary),)
    )
    with _scope(db) as (_, scope):
        updated = wf.update_resume_draft(
            scope,
            resume_id=base.id,
            expected_revision=1,
            title="Unicode Exact 128KiB",
            sections=sections_exact,
            key=uuid4().hex,
        )
        assert (
            len(rc.canonical_json(updated.body).encode("utf-8")) == rc.MAX_RESUME_BYTES
        )
        with pytest.raises(rc.ResumeError, match="resume_body_limit"):
            wf.update_resume_draft(
                scope,
                resume_id=updated.id,
                expected_revision=2,
                title="Unicode Over",
                sections=rc.StudentResumeSections(
                    awards=(
                        rc.AwardEntry(
                            title="₹日本語",
                            issuer="Équipe",
                            summary=exact_summary + "a",
                        ),
                    )
                ),
                key=uuid4().hex,
            )

    # Caller rollback removes artifact & resume atomically.
    rb_cmd = uuid4()
    with Session(db[0]) as s, s.begin() as tx:
        with learning.synthetic_student_scope(s, db[2]) as scope:
            wf.create_portfolio_artifact(
                scope,
                title="Rollback",
                description="Must vanish.",
                command_id=rb_cmd,
                key="rb-art-key",
            )
        tx.rollback()
    assert _rows(
        db,
        "SELECT count(*) FROM lockin.portfolio_artifacts WHERE command_id=:c",
        c=rb_cmd,
    ) == [(0,)]


def test_portfolio_resume_concurrency_matrix(db) -> None:
    _grant_portfolio(db, expected_revision=0)
    with _scope(db) as (_, scope):
        art = wf.create_portfolio_artifact(
            scope,
            title="Race Share",
            description="Testing active cap and archive races.",
            visibility="shared",
            publication_intent="share_requested",
            command_id=uuid4(),
            key=uuid4().hex,
        )
        root_res = wf.create_resume_draft(
            scope, title="Lineage Root", command_id=uuid4(), key=uuid4().hex
        )

    def _run_pair(fn_a, fn_b):
        barrier = Barrier(2)

        def _wrap(fn):
            barrier.wait(timeout=10)
            try:
                return ("ok", fn())
            except (pc.PortfolioError, rc.ResumeError) as err:
                return ("err", err.code)

        with ThreadPoolExecutor(max_workers=2) as pool:
            fa = pool.submit(_wrap, fn_a)
            fb = pool.submit(_wrap, fn_b)
            return fa.result(timeout=30), fb.result(timeout=30)

    # 1. Pre-fill 4 active share links; concurrent 5th & 6th -> exactly 1 ok, 1 limit error.
    with _scope(db) as (_, scope):
        for _ in range(4):
            wf.create_share_link(
                scope,
                artifact_id=art.id,
                ttl_seconds=3600,
                command_id=uuid4(),
                key=uuid4().hex,
                catalogue=ACTIVE_PORTFOLIO_POLICY,
            )

    def _mk_share():
        with _scope(db) as (_, scope):
            return wf.create_share_link(
                scope,
                artifact_id=art.id,
                ttl_seconds=3600,
                command_id=uuid4(),
                key=uuid4().hex,
                catalogue=ACTIVE_PORTFOLIO_POLICY,
            )

    r1, r2 = _run_pair(_mk_share, _mk_share)
    assert sorted(r[0] for r in (r1, r2)) == ["err", "ok"]
    assert next(r[1] for r in (r1, r2) if r[0] == "err") == "active_share_link_limit"

    # 2. Concurrent resume version allocation on same lineage -> versions 2 and 3, no duplicate.
    def _mk_ver():
        with _scope(db) as (_, scope):
            return wf.create_resume_draft(
                scope,
                title="Concurrent Version",
                lineage_id=root_res.lineage_id,
                command_id=uuid4(),
                key=uuid4().hex,
            )

    v1, v2 = _run_pair(_mk_ver, _mk_ver)
    assert v1[0] == v2[0] == "ok"
    assert sorted((v1[1].version, v2[1].version)) == [2, 3]

    # 3. Competing finalization of root draft -> exactly 1 succeeds.
    def _fin():
        with _scope(db) as (_, scope):
            return wf.finalize_resume_draft(
                scope, resume_id=root_res.id, expected_revision=1, key=uuid4().hex
            )

    f1, f2 = _run_pair(_fin, _fin)
    assert sorted(r[0] for r in (f1, f2)) == ["err", "ok"]

    # 4. Concurrent archive vs share-link creation.
    with _scope(db) as (_, scope):
        art_race = wf.create_portfolio_artifact(
            scope,
            title="Archive Race",
            description="Archive vs share.",
            visibility="shared",
            publication_intent="share_requested",
            command_id=uuid4(),
            key=uuid4().hex,
        )

    def _arch():
        with _scope(db) as (_, scope):
            return wf.archive_portfolio_artifact(
                scope, artifact_id=art_race.id, expected_revision=1, key=uuid4().hex
            )

    def _sh_race():
        with _scope(db) as (_, scope):
            return wf.create_share_link(
                scope,
                artifact_id=art_race.id,
                ttl_seconds=3600,
                command_id=uuid4(),
                key=uuid4().hex,
                catalogue=ACTIVE_PORTFOLIO_POLICY,
            )

    a1, s1 = _run_pair(_arch, _sh_race)
    assert a1[0] == "ok"
    assert s1[0] in {"ok", "err"}


def test_portfolio_resume_performance_measurements(db) -> None:
    engine = db[0]
    _grant_portfolio(db, expected_revision=0)
    queries = 0
    max_edu = rc.EducationEntry(institution="Uni", degree="BS", start_year=2022)
    max_exp = rc.ExperienceEntry(
        organization="Org", role_title="Intern", start_date="2024-01", summary="Work."
    )
    max_cert = rc.CertificationEntry(name="Cert", issuer="Issuer")
    max_award = rc.AwardEntry(title="Award", issuer="Issuer")
    max_ach = rc.AchievementEntry(
        title="Ach", description="Desc.", provenance="self_reported"
    )
    max_sections = rc.StudentResumeSections(
        contact_fields={f"c{i}": "₹" * 200 for i in range(16)},
        education=tuple(max_edu for _ in range(16)),
        experience=tuple(max_exp for _ in range(32)),
        certifications=tuple(max_cert for _ in range(32)),
        awards=tuple(max_award for _ in range(32)),
        achievements=tuple(max_ach for _ in range(64)),
    )

    def _count(*_args):
        nonlocal queries
        queries += 1

    event.listen(engine, "before_cursor_execute", _count)
    try:
        with _scope(db) as (_, scope):
            queries = 0
            t0 = perf_counter()
            art = wf.create_portfolio_artifact(
                scope,
                title="Perf Artifact",
                description="Perf measurement item.",
                visibility="shared",
                publication_intent="share_requested",
                command_id=uuid4(),
                key=uuid4().hex,
            )
            art_ms = round((perf_counter() - t0) * 1000, 2)
            art_q = queries

            queries = 0
            t1 = perf_counter()
            wf.list_portfolio_artifacts(scope, limit=20)
            list_ms = round((perf_counter() - t1) * 1000, 2)

            queries = 0
            t2 = perf_counter()
            share = wf.create_share_link(
                scope,
                artifact_id=art.id,
                ttl_seconds=3600,
                command_id=uuid4(),
                key=uuid4().hex,
                catalogue=ACTIVE_PORTFOLIO_POLICY,
            )
            share_ms = round((perf_counter() - t2) * 1000, 2)
            share_q = queries

            queries = 0
            t3 = perf_counter()
            res = wf.create_resume_draft(
                scope,
                title="Perf Resume",
                command_id=uuid4(),
                key=uuid4().hex,
            )
            gen_ms = round((perf_counter() - t3) * 1000, 2)
            gen_q = queries

            queries = 0
            t3b = perf_counter()
            res_max = wf.create_resume_draft(
                scope,
                title="Perf Max Sections Resume",
                sections=max_sections,
                command_id=uuid4(),
                key=uuid4().hex,
            )
            max_gen_ms = round((perf_counter() - t3b) * 1000, 2)
            max_gen_q = queries

            t3c = perf_counter()
            rc.validate_and_fingerprint_body(res_max.body)
            validate_max_ms = round((perf_counter() - t3c) * 1000, 2)

            queries = 0
            t4 = perf_counter()
            wf.finalize_resume_draft(
                scope, resume_id=res.id, expected_revision=1, key=uuid4().hex
            )
            fin_ms = round((perf_counter() - t4) * 1000, 2)
            fin_q = queries
        assert share.raw_token is not None
        with Session(engine) as s, s.begin():
            t5 = perf_counter()
            wf.evaluate_share_eligibility(
                s, raw_token=share.raw_token, catalogue=ACTIVE_PORTFOLIO_POLICY
            )
            elig_ms = round((perf_counter() - t5) * 1000, 2)
    finally:
        event.remove(engine, "before_cursor_execute", _count)

    print(
        "portfolio_resume measured:",
        json.dumps(
            {
                "artifact_create_ms": art_ms,
                "artifact_create_queries": art_q,
                "list_ms": list_ms,
                "share_create_ms": share_ms,
                "share_create_queries": share_q,
                "share_elig_ms": elig_ms,
                "resume_generate_ms": gen_ms,
                "resume_generate_queries": gen_q,
                "resume_max_sections_generate_ms": max_gen_ms,
                "resume_max_sections_generate_queries": max_gen_q,
                "resume_max_sections_bytes": len(
                    rc.canonical_json(res_max.body).encode("utf-8")
                ),
                "validate_max_sections_ms": validate_max_ms,
                "resume_finalize_ms": fin_ms,
                "resume_finalize_queries": fin_q,
            },
            sort_keys=True,
        ),
    )


def test_portfolio_resume_p10_section_limits_generation_and_export(db) -> None:
    engine = db[0]
    edu = rc.EducationEntry(institution="Uni", degree="BS", start_year=2022)
    exp = rc.ExperienceEntry(
        organization="Org", role_title="Intern", start_date="2024-01", summary="Work."
    )
    cert = rc.CertificationEntry(name="Cert", issuer="Issuer")
    award = rc.AwardEntry(title="Award", issuer="Issuer")
    ach = rc.AchievementEntry(
        title="Ach", description="Desc.", provenance="self_reported"
    )
    max_sections = rc.StudentResumeSections(
        contact_fields={f"c{i}": "₹" * 200 for i in range(16)},
        education=tuple(edu for _ in range(16)),
        experience=tuple(exp for _ in range(32)),
        certifications=tuple(cert for _ in range(32)),
        awards=tuple(award for _ in range(32)),
        achievements=tuple(ach for _ in range(64)),
    )
    # Create, update, finalize and export max-section snapshot (all under 128 KiB).
    with _scope(db) as (_, scope):
        draft = wf.create_resume_draft(
            scope,
            title="Max Sections",
            sections=max_sections,
            command_id=uuid4(),
            key=uuid4().hex,
        )
        assert len(draft.body["education"]) == 16  # type: ignore[arg-type]
        assert len(draft.body["achievements"]) == 64  # type: ignore[arg-type]
        updated = wf.update_resume_draft(
            scope,
            resume_id=draft.id,
            expected_revision=1,
            title="Max Sections Updated",
            sections=max_sections,
            key=uuid4().hex,
        )
        # Valid section counts with excessive byte size leave draft rev 2 intact.
        too_big = rc.StudentResumeSections(
            awards=(rc.AwardEntry(title="t", issuer="i", summary="₹" * 45000),)
        )
        with pytest.raises(rc.ResumeError, match="resume_body_limit"):
            wf.update_resume_draft(
                scope,
                resume_id=updated.id,
                expected_revision=2,
                title="Too Big",
                sections=too_big,
                key=uuid4().hex,
            )
        assert wf.get_resume(scope, resume_id=updated.id).revision == 2
        fin = wf.finalize_resume_draft(
            scope, resume_id=updated.id, expected_revision=2, key=uuid4().hex
        )
        exported = wf.export_resume_json(scope, resume_id=fin.id)
        assert exported.actual_pdf_available is False
        assert exported.body_fingerprint == fin.body_fingerprint

    # Legacy oversized draft row (education=17, valid byte ceiling) cannot finalize.
    legacy_body = dict(draft.body)
    legacy_body["education"] = [edu.model_dump(mode="json") for _ in range(17)]
    legacy_fp = rc.canonical_fingerprint(legacy_body)
    with Session(engine) as s, s.begin():
        legacy_id = uuid4()
        s.execute(
            text(
                "INSERT INTO lockin.resume_drafts "
                "(id, user_id, lineage_id, version, state, title, template_id, "
                "algorithm_version, body, body_fingerprint, revision, command_id, "
                "command_fingerprint) VALUES "
                "(:id, :u, :id, 1, 'draft', 'Legacy', 'structured-factual-v1', "
                "'resume-generate-factual-v1', CAST(:body AS jsonb), :fp, 1, :cmd, :cfp)"
            ),
            {
                "id": legacy_id,
                "u": db[2],
                "body": rc.canonical_json(legacy_body),
                "fp": legacy_fp,
                "cmd": uuid4(),
                "cfp": "c" * 64,
            },
        )
    with _scope(db) as (_, scope):
        with pytest.raises(rc.ResumeError, match="resume_section_limit"):
            wf.finalize_resume_draft(
                scope, resume_id=legacy_id, expected_revision=1, key=uuid4().hex
            )
        assert wf.get_resume(scope, resume_id=legacy_id).state == "draft"

    # 65 retained owned project_enrollments (no lifetime cap): auto-gather fails explicitly
    # with project_selection_required, explicit 65 fails with project_section_limit,
    # explicit 64 succeeds and preserves all 65 authoritative rows.
    with Session(engine) as s, s.begin():
        pubs = [
            _publish_project(
                s,
                author=db[6],
                reviewer=db[7],
                graph_id=db[3].graph_id,
                taught_skills=(db[8][0],),
                milestones=("m1",),
            )
            for _ in range(65)
        ]
    enr_ids: list[UUID] = []
    for pub, _, _ in pubs:
        with _scope(db, version_ids=(pub.id,)) as (_, scope):
            enr = project_wf.enroll_project(
                scope,
                version_id=pub.id,
                command_id=uuid4(),
                key=uuid4().hex,
            )
            enr_ids.append(enr.id)
    assert _rows(
        db, "SELECT count(*) FROM lockin.project_enrollments WHERE user_id=:u", u=db[2]
    ) == [(65,)]

    with _scope(db) as (_, scope):
        with pytest.raises(rc.ResumeError, match="project_selection_required"):
            wf.create_resume_draft(
                scope, title="Auto 65", command_id=uuid4(), key=uuid4().hex
            )
        with pytest.raises(rc.ResumeError, match="project_section_limit"):
            wf.create_resume_draft(
                scope,
                title="Explicit 65",
                project_enrollment_ids=tuple(enr_ids),
                command_id=uuid4(),
                key=uuid4().hex,
            )
        t0 = perf_counter()
        res_64 = wf.create_resume_draft(
            scope,
            title="Explicit 64",
            project_enrollment_ids=tuple(enr_ids[:64]),
            command_id=uuid4(),
            key=uuid4().hex,
        )
        ms_64 = round((perf_counter() - t0) * 1000, 2)
        assert len(res_64.body["projects"]) == 64  # type: ignore[arg-type]
    assert _rows(
        db, "SELECT count(*) FROM lockin.project_enrollments WHERE user_id=:u", u=db[2]
    ) == [(65,)]
    print(
        "portfolio_resume max_64_projects:",
        json.dumps({"resume_64_projects_ms": ms_64}),
    )


def test_portfolio_resume_p10_outbox_events_atomicity_and_replay(
    db, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = db[0]
    _grant_portfolio(db, expected_revision=0)
    secret_desc = "PRIVATE_DESC_SENTINEL_XYZ"
    secret_contact = "PRIVATE_CONTACT_9999"
    before_ev = _rows(db, "SELECT count(*) FROM lockin.evidence_events")
    before_est = _rows(db, "SELECT count(*) FROM lockin.skill_estimates")
    before_lp = _rows(db, "SELECT count(*) FROM lockin.lesson_progress")
    before_pv = _rows(db, "SELECT count(*) FROM lockin.plan_versions")

    # 1. Run all 8 lifecycle mutations and verify exact outbox rows & minimal payloads.
    with _scope(db) as (_, scope):
        cmd_art = uuid4()
        key_art = uuid4().hex
        art = wf.create_portfolio_artifact(
            scope,
            title="Event Artifact",
            description=secret_desc,
            visibility="shared",
            publication_intent="share_requested",
            command_id=cmd_art,
            key=key_art,
        )
        key_upd = uuid4().hex
        wf.update_portfolio_artifact(
            scope,
            artifact_id=art.id,
            expected_revision=1,
            title="Event Artifact Updated",
            key=key_upd,
        )
        cmd_sh = uuid4()
        key_sh = uuid4().hex
        share = wf.create_share_link(
            scope,
            artifact_id=art.id,
            ttl_seconds=3600,
            command_id=cmd_sh,
            key=key_sh,
            catalogue=ACTIVE_PORTFOLIO_POLICY,
        )
        assert share.raw_token is not None
        key_rev = uuid4().hex
        wf.revoke_share_link(scope, share_id=share.link.id, key=key_rev)
        key_arch = uuid4().hex
        wf.archive_portfolio_artifact(
            scope, artifact_id=art.id, expected_revision=2, key=key_arch
        )

        sections = rc.StudentResumeSections(contact_fields={"phone": secret_contact})
        cmd_res = uuid4()
        key_res = uuid4().hex
        res = wf.create_resume_draft(
            scope,
            title="Event Resume",
            sections=sections,
            command_id=cmd_res,
            key=key_res,
        )
        key_rupd = uuid4().hex
        wf.update_resume_draft(
            scope,
            resume_id=res.id,
            expected_revision=1,
            title="Event Resume Updated",
            sections=sections,
            key=key_rupd,
        )
        key_rfin = uuid4().hex
        wf.finalize_resume_draft(
            scope, resume_id=res.id, expected_revision=2, key=key_rfin
        )

    outbox_rows = _rows(
        db,
        "SELECT event_type, aggregate_id, user_id, payload "
        "FROM lockin.outbox WHERE user_id = :u "
        "AND (event_type LIKE 'portfolio.%' OR event_type LIKE 'resume.%') "
        "ORDER BY created_at, id",
        u=db[2],
    )
    assert len(outbox_rows) == 8
    by_type = {row[0]: row for row in outbox_rows}
    expected_map = {
        "portfolio.artifact.created": (art.id, "succeeded"),
        "portfolio.artifact.updated": (art.id, "succeeded"),
        "portfolio.artifact.archived": (art.id, "succeeded"),
        "portfolio.share.created": (share.link.id, "succeeded"),
        "portfolio.share.revoked": (share.link.id, "cancelled"),
        "resume.draft.created": (res.id, "succeeded"),
        "resume.draft.updated": (res.id, "succeeded"),
        "resume.draft.finalized": (res.id, "succeeded"),
    }
    assert set(by_type) == set(expected_map)
    for event_type, (agg_id, outcome) in expected_map.items():
        _, actual_agg, actual_user, payload = by_type[event_type]
        assert actual_agg == agg_id and actual_user == db[2]
        assert set(payload) == {"schema_version", "operation_id", "outcome"}
        assert payload["schema_version"] == 1 and payload["outcome"] == outcome
        serialized = json.dumps(payload)
        for leak in (
            share.raw_token,
            share.link.token_hash,
            secret_desc,
            secret_contact,
            "Event Resume",
            "Event Artifact",
        ):
            assert leak not in serialized

    # 2. Exact replays, stale revisions, validation failures and reads emit zero events.
    with _scope(db) as (_, scope):
        wf.create_portfolio_artifact(
            scope,
            title="Event Artifact",
            description=secret_desc,
            visibility="shared",
            publication_intent="share_requested",
            command_id=cmd_art,
            key=key_art,
        )
        wf.create_share_link(
            scope,
            artifact_id=art.id,
            ttl_seconds=3600,
            command_id=cmd_sh,
            key=key_sh,
            catalogue=ACTIVE_PORTFOLIO_POLICY,
        )
        wf.create_resume_draft(
            scope,
            title="Event Resume",
            sections=sections,
            command_id=cmd_res,
            key=key_res,
        )
        wf.update_portfolio_artifact(
            scope,
            artifact_id=art.id,
            expected_revision=1,
            title="Event Artifact Updated",
            key=key_upd,
        )
        wf.revoke_share_link(scope, share_id=share.link.id, key=key_rev)
        wf.archive_portfolio_artifact(
            scope, artifact_id=art.id, expected_revision=2, key=key_arch
        )
        wf.update_resume_draft(
            scope,
            resume_id=res.id,
            expected_revision=1,
            title="Event Resume Updated",
            sections=sections,
            key=key_rupd,
        )
        wf.finalize_resume_draft(
            scope, resume_id=res.id, expected_revision=2, key=key_rfin
        )
        with pytest.raises(pc.PortfolioError, match="artifact_inactive"):
            wf.update_portfolio_artifact(
                scope,
                artifact_id=art.id,
                expected_revision=1,
                title="Stale",
                key=uuid4().hex,
            )
        with pytest.raises(rc.ResumeError, match="resume_finalized"):
            wf.update_resume_draft(
                scope,
                resume_id=res.id,
                expected_revision=1,
                title="Stale",
                sections=sections,
                key=uuid4().hex,
            )
        with pytest.raises(rc.ResumeError, match="resume_body_limit"):
            wf.create_resume_draft(
                scope,
                title="Too Big",
                sections=rc.StudentResumeSections(
                    awards=(rc.AwardEntry(title="t", issuer="i", summary="₹" * 45000),)
                ),
                command_id=uuid4(),
                key=uuid4().hex,
            )
        wf.get_portfolio_artifact(scope, artifact_id=art.id)
        wf.list_portfolio_artifacts(scope, limit=20)
        wf.get_resume(scope, resume_id=res.id)
        wf.list_resumes(scope, limit=20)
        wf.export_resume_json(scope, resume_id=res.id)
    with Session(engine) as s, s.begin():
        wf.evaluate_share_eligibility(
            s, raw_token=share.raw_token, catalogue=ACTIVE_PORTFOLIO_POLICY
        )
    assert _rows(
        db,
        "SELECT count(*) FROM lockin.outbox WHERE user_id = :u "
        "AND (event_type LIKE 'portfolio.%' OR event_type LIKE 'resume.%')",
        u=db[2],
    ) == [(8,)]

    # 3. Caller outer rollback removes both domain row and outbox row.
    rb_cmd = uuid4()
    with Session(engine) as s, s.begin() as tx:
        with learning.synthetic_student_scope(s, db[2]) as scope:
            wf.create_portfolio_artifact(
                scope,
                title="Rollback Event",
                description="Must vanish with event.",
                command_id=rb_cmd,
                key=uuid4().hex,
            )
        tx.rollback()
    assert _rows(
        db,
        "SELECT count(*) FROM lockin.portfolio_artifacts WHERE command_id=:c",
        c=rb_cmd,
    ) == [(0,)]
    assert _rows(
        db,
        "SELECT count(*) FROM lockin.outbox WHERE user_id = :u "
        "AND (event_type LIKE 'portfolio.%' OR event_type LIKE 'resume.%')",
        u=db[2],
    ) == [(8,)]

    # 4. Fault-injected outbox insert failure rolls back domain mutation & idempotency row.
    def _boom(*_args, **_kwargs):
        raise OperationsError("payload_limit")

    fail_cmd = uuid4()
    fail_key = uuid4().hex
    with monkeypatch.context() as mp:
        mp.setattr(ops, "append_outbox_event", _boom)
        with _scope(db) as (_, scope), pytest.raises(pc.PortfolioError):
            wf.create_portfolio_artifact(
                scope,
                title="Outbox Fail",
                description="Must roll back.",
                command_id=fail_cmd,
                key=fail_key,
            )
    assert _rows(
        db,
        "SELECT count(*) FROM lockin.portfolio_artifacts WHERE command_id=:c",
        c=fail_cmd,
    ) == [(0,)]
    assert _rows(
        db,
        "SELECT count(*) FROM lockin.idempotency_keys WHERE key=:k",
        k=fail_key,
    ) == [(0,)]
    assert _rows(
        db,
        "SELECT count(*) FROM lockin.outbox WHERE user_id = :u "
        "AND (event_type LIKE 'portfolio.%' OR event_type LIKE 'resume.%')",
        u=db[2],
    ) == [(8,)]

    # 5. Concurrent updates -> exactly one succeeds and emits one event.
    with _scope(db) as (_, scope):
        race_art = wf.create_portfolio_artifact(
            scope,
            title="Concurrent Event",
            description="Race check.",
            command_id=uuid4(),
            key=uuid4().hex,
        )
    barrier = Barrier(2)

    def _race_upd():
        barrier.wait(timeout=10)
        try:
            with _scope(db) as (_, scope):
                return wf.update_portfolio_artifact(
                    scope,
                    artifact_id=race_art.id,
                    expected_revision=1,
                    title="Winner",
                    key=uuid4().hex,
                )
        except pc.PortfolioError as err:
            return err.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(_race_upd)
        fb = pool.submit(_race_upd)
        ra, rb = fa.result(timeout=30), fb.result(timeout=30)
    assert sum(isinstance(x, pc.PortfolioArtifactRecord) for x in (ra, rb)) == 1
    assert _rows(
        db,
        "SELECT count(*) FROM lockin.outbox "
        "WHERE event_type='portfolio.artifact.updated' AND aggregate_id=:a",
        a=race_art.id,
    ) == [(1,)]

    # 6. Zero unauthorized mutations across downstream domains.
    assert _rows(db, "SELECT count(*) FROM lockin.evidence_events") == before_ev
    assert _rows(db, "SELECT count(*) FROM lockin.skill_estimates") == before_est
    assert _rows(db, "SELECT count(*) FROM lockin.lesson_progress") == before_lp
    assert _rows(db, "SELECT count(*) FROM lockin.plan_versions") == before_pv


def test_portfolio_resume_migration_downgrade_and_reupgrade(db) -> None:
    _engine, infra = db[0], db[1]
    career_enr = _enroll(db)
    cfg = infra.alembic()
    alembic_command.downgrade(cfg, "0018")
    assert _rows(
        db,
        "SELECT (SELECT version_num FROM lockin.alembic_version), "
        "(SELECT count(*) FROM pg_tables WHERE schemaname='lockin'), "
        "(SELECT count(*) FROM pg_extension WHERE extname='vector')",
    ) == [("0018", 46, 1)]
    alembic_command.upgrade(cfg, "head")
    alembic_command.check(cfg)
    assert _rows(
        db,
        "SELECT (SELECT version_num FROM lockin.alembic_version), "
        "(SELECT count(*) FROM pg_tables WHERE schemaname='lockin'), "
        "(SELECT count(*) FROM lockin.enrollments WHERE id=:id)",
        id=career_enr.id,
    ) == [("0019", 49, 1)]
