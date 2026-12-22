"""FR-09/29/NFR-01/06/09: real isolated PostgreSQL governance acceptance."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from decimal import Decimal
from inspect import unwrap
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from alembic import command as alembic_command
from sqlalchemy import create_engine, delete, insert, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from lockin_api.application.workflows.content_governance import (
    LicensePolicy,
    content_fingerprint,
    get_private_assessment,
    get_published_snapshot,
    list_content_reviews,
    publish_content,
    record_content_review,
    replace_assets,
    replace_judge_cases,
    restore_content_version,
    retire_content,
    set_assessment_spec,
    submit_content_for_review,
)
from lockin_api.catalog import content as c
from lockin_api.catalog import graph
from lockin_api.catalog.content_payloads import ContentError
from lockin_api.catalog.governance_contracts import AssetMetadata, CaseSpec
from lockin_api.db.base import Base
from lockin_api.db.provision import admin_connection, provision_database
from lockin_api.identity.models import UserRole
from lockin_api.identity.service import provision_synthetic_account, transition_account

from .content_fixtures import LICENSE, TITLE
from .governance_fixtures import answer_spec, rubric_spec
from .test_content_integration import _catalog, _draft
from .test_integration import Infrastructure
from .test_integration import infrastructure as infrastructure_fixture

pytestmark = pytest.mark.integration
TABLES = ("content_reviews", "assets", "question_keys", "judge_cases")
FUNCTIONS = (
    "content_fingerprint(uuid)",
    "guard_content_review()",
    "guard_governance_material()",
)


@pytest.fixture
def owner_engine(infrastructure: Infrastructure):
    engine = create_engine(
        infrastructure.migration.migration_database_url.get_secret_value(),
        hide_parameters=True,
    )
    try:
        yield engine
    finally:
        engine.dispose()


def _reviewer(s: Session, *, active: bool = True, role: str = "reviewer") -> UUID:
    identifier = provision_synthetic_account(
        s,
        issuer="synthetic:" + uuid4().hex,
        subject=uuid4().hex,
        display_name="Synthetic Reviewer",
    )
    if active:
        transition_account(s, identifier, "active", expected_epoch=0)
    if role != "student":
        s.execute(insert(UserRole).values(user_id=identifier, role=role))
    return identifier


def _quiz(s: Session, author, graph_id, skill):
    draft = _draft(s, "quiz", author, graph_id, skill)
    return set_assessment_spec(s, draft.id, answer_spec(), expected_revision=1)


def _approve(s: Session, draft, reviewer):
    submitted = submit_content_for_review(s, draft.id, expected_revision=draft.revision)
    record_content_review(
        s,
        draft.id,
        reviewer_id=reviewer,
        expected_revision=submitted.revision,
        expected_fingerprint=content_fingerprint(s, draft.id),
        decision="approve",
        notes="Synthetic private reviewer note",
    )
    return c.get_content_draft(s, draft.id)


def _publish(s: Session, draft, reviewer, current: UUID | None = None):
    approved = _approve(s, draft, reviewer)
    return publish_content(
        s, approved.id, expected_revision=approved.revision, expected_current_id=current
    )


def _asset(version_id: UUID, checksum: str = "a") -> AssetMetadata:
    return AssetMetadata(
        kind="image",
        object_key=f"content/{version_id}/image.png",
        mime_type="image/png",
        sha256=checksum * 64,
        license=LICENSE,
    )


def _problem(s: Session, author, graph_id, skill):
    draft = _draft(s, "problem", author, graph_id, skill)
    return replace_judge_cases(
        s,
        draft.id,
        [
            CaseSpec(
                ordinal=0,
                is_public=True,
                input="Public example input",
                expected_output="Public example output",
                weight=Decimal(1),
            ),
            CaseSpec(
                ordinal=1,
                is_public=False,
                input="Synthetic hidden input",
                expected_output="Synthetic hidden output",
                weight=Decimal(2),
            ),
        ],
        expected_revision=1,
    )


def test_governance_schema_constraints(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        reviewer = _reviewer(s)
        author, graph_id, skills = _catalog(s)
        draft = _quiz(s, author, graph_id, skills[1])
        assert len(Base.metadata.tables) == 36
        inspector = inspect(s.connection())
        assert set(TABLES) <= set(inspector.get_table_names(schema="lockin"))
        for table, columns in {
            "content_reviews": {
                "content_revision",
                "fingerprint",
                "reviewer_id",
                "notes",
            },
            "assets": {"object_key", "sha256", "source_url", "source_identifier"},
            "question_keys": {"version_id", "scoring_spec"},
            "judge_cases": {
                "ordinal",
                "is_public",
                "input",
                "expected_output",
                "weight",
            },
        }.items():
            assert columns <= {
                column["name"]
                for column in inspector.get_columns(table, schema="lockin")
            }
        for statement, params in [
            (
                "INSERT INTO lockin.assets(version_id,kind,object_key,mime_type,sha256,license) VALUES(:id,'image','synthetic','image/png','bad','CC-BY-4.0')",
                {"id": draft.id},
            ),
            (
                "INSERT INTO lockin.question_keys(version_id,scoring_spec) VALUES(:id,'[]')",
                {"id": uuid4()},
            ),
            (
                "INSERT INTO lockin.judge_cases(version_id,ordinal,is_public,input,expected_output) VALUES(:id,-1,false,'synthetic','expected')",
                {"id": draft.id},
            ),
            (
                "INSERT INTO lockin.content_reviews(version_id,reviewer_id,content_revision,fingerprint,decision,notes) VALUES(:id,:reviewer,1,:fp,'approve','Synthetic')",
                {"id": draft.id, "reviewer": reviewer, "fp": "0" * 64},
            ),
        ]:
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(text(statement), params)
        approved = _approve(s, draft, reviewer)
        for table in ("question_keys", "content_reviews"):
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(
                    text(f"DELETE FROM lockin.{table} WHERE version_id=:id"),
                    {"id": approved.id},
                )
        with pytest.raises(IntegrityError), s.begin_nested():
            s.execute(
                text(
                    "UPDATE lockin.content_versions SET state='published',revision=revision+1,body=body||jsonb_build_object('extra',true) WHERE id=:id"
                ),
                {"id": approved.id},
            )


def test_governance_reviewer_eligibility(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        valid = _reviewer(s)
        student = _reviewer(s, role="student")
        inactive = _reviewer(s, active=False)
        author, graph_id, skills = _catalog(s)
        draft = _quiz(s, author, graph_id, skills[1])
        submitted = submit_content_for_review(
            s, draft.id, expected_revision=draft.revision
        )
        fingerprint = content_fingerprint(s, draft.id)
        for identifier, code in [
            (author, "independent_reviewer_required"),
            (student, "reviewer_ineligible"),
            (inactive, "reviewer_ineligible"),
            (uuid4(), "reviewer_ineligible"),
        ]:
            with pytest.raises(ContentError, match=code):
                record_content_review(
                    s,
                    draft.id,
                    reviewer_id=identifier,
                    expected_revision=submitted.revision,
                    expected_fingerprint=fingerprint,
                    decision="approve",
                )
        record_content_review(
            s,
            draft.id,
            reviewer_id=valid,
            expected_revision=submitted.revision,
            expected_fingerprint=fingerprint,
            decision="approve",
        )
        with pytest.raises(IntegrityError), s.begin_nested():
            s.execute(
                delete(UserRole).where(
                    UserRole.user_id == valid, UserRole.role == "reviewer"
                )
            )
        transition_account(s, valid, "suspended", expected_epoch=1)
        approved = c.get_content_draft(s, draft.id)
        with pytest.raises(ContentError, match="reviewer_ineligible"):
            publish_content(
                s,
                draft.id,
                expected_revision=approved.revision,
                expected_current_id=None,
            )


def test_governance_review_lifecycle_and_history(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        reviewer = _reviewer(s, role="admin")
        author, graph_id, skills = _catalog(s)
        draft = _quiz(s, author, graph_id, skills[1])
        with pytest.raises(ContentError, match="activation_state_invalid"):
            publish_content(
                s, draft.id, expected_revision=draft.revision, expected_current_id=None
            )
        submitted = submit_content_for_review(
            s, draft.id, expected_revision=draft.revision
        )
        fingerprint = content_fingerprint(s, draft.id)
        with pytest.raises(ContentError, match="fingerprint_conflict"):
            record_content_review(
                s,
                draft.id,
                reviewer_id=reviewer,
                expected_revision=submitted.revision,
                expected_fingerprint="0" * 64,
                decision="approve",
            )
        record_content_review(
            s,
            draft.id,
            reviewer_id=reviewer,
            expected_revision=submitted.revision,
            expected_fingerprint=fingerprint,
            decision="reject",
            notes="Synthetic rejection",
        )
        rejected = c.get_content_draft(s, draft.id)
        assert rejected.state == "draft" and rejected.revision == submitted.revision + 1
        approved = _approve(s, rejected, reviewer)
        history = list_content_reviews(s, draft.id, limit=1)
        assert history.items[0].decision == "reject" and history.next_cursor is not None
        next_page = list_content_reviews(
            s, draft.id, after_revision=history.next_cursor
        )
        assert next_page.items[0].decision == "approve"
        assert next_page.items[0].fingerprint == fingerprint
        with pytest.raises(ContentError, match="draft_required"):
            submit_content_for_review(
                s, approved.id, expected_revision=approved.revision
            )


def test_governance_fingerprint_and_edit_invalidation(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        reviewer = _reviewer(s)
        author, graph_id, skills = _catalog(s)
        draft = _quiz(s, author, graph_id, skills[1])
        first = content_fingerprint(s, draft.id)
        assert first == content_fingerprint(s, draft.id)
        approved = _approve(s, draft, reviewer)
        assert (
            content_fingerprint(s, draft.id) == first
        )  # lifecycle counters are not material
        changed = c.update_content_draft(
            s,
            draft.id,
            expected_revision=approved.revision,
            title="Revised",
            body=approved.body.model_dump(mode="json"),
            license=LICENSE,
        )
        assert changed.state == "draft" and content_fingerprint(s, draft.id) != first
        assert len(list_content_reviews(s, draft.id).items) == 1
        with pytest.raises(ContentError, match="activation_state_invalid"):
            publish_content(
                s,
                draft.id,
                expected_revision=changed.revision,
                expected_current_id=None,
            )
        approved = _approve(s, changed, reviewer)
        previous = content_fingerprint(s, draft.id)
        changed = replace_assets(
            s, draft.id, [_asset(draft.id)], expected_revision=approved.revision
        )
        assert changed.state == "draft" and content_fingerprint(s, draft.id) != previous
        approved = _approve(s, changed, reviewer)
        previous = content_fingerprint(s, draft.id)
        spec = answer_spec()
        spec["correct_answers"] = ["Different synthetic answer"]
        changed = set_assessment_spec(
            s, draft.id, spec, expected_revision=approved.revision
        )
        assert changed.state == "draft" and content_fingerprint(s, draft.id) != previous
        approved = _approve(s, changed, reviewer)
        previous = content_fingerprint(s, draft.id)
        changed = c.replace_content_skills(
            s,
            draft.id,
            [c.TaughtSkill(skills[1], Decimal(2))],
            expected_revision=approved.revision,
        )
        assert changed.state == "draft" and content_fingerprint(s, draft.id) != previous


def test_governance_assets_and_assessments(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        reviewer = _reviewer(s)
        author, graph_id, skills = _catalog(s)
        draft = _draft(s, "quiz", author, graph_id, skills[1])
        with pytest.raises(ContentError, match="answer_spec_required"):
            submit_content_for_review(s, draft.id, expected_revision=1)
        draft = set_assessment_spec(s, draft.id, answer_spec(), expected_revision=1)
        with pytest.raises(ContentError, match="asset_owner_invalid"):
            replace_assets(
                s, draft.id, [_asset(uuid4())], expected_revision=draft.revision
            )
        draft = replace_assets(
            s, draft.id, [_asset(draft.id)], expected_revision=draft.revision
        )
        pub = _publish(s, draft, reviewer)
        project = _draft(s, "project", author, graph_id, skills[1])
        project = set_assessment_spec(
            s, project.id, rubric_spec(["trace"]), expected_revision=1
        )
        assert _publish(s, project, reviewer).state == "published"
        interview = _draft(s, "interview", author, graph_id, skills[1])
        body = interview.body.model_dump(mode="json")
        body["question_refs"] = [str(pub.id)]
        interview = c.update_content_draft(
            s,
            interview.id,
            expected_revision=1,
            title=TITLE,
            body=body,
            license=LICENSE,
        )
        interview = set_assessment_spec(
            s,
            interview.id,
            rubric_spec([str(pub.id)]),
            expected_revision=interview.revision,
        )
        assert _publish(s, interview, reviewer).state == "published"
        problem = _problem(s, author, graph_id, skills[1])
        approved = _approve(s, problem, reviewer)
        old = content_fingerprint(s, problem.id)
        cases = get_private_assessment(s, problem.id)[1]
        changed = replace_judge_cases(
            s,
            problem.id,
            [
                cases[0],
                CaseSpec(
                    ordinal=1,
                    is_public=False,
                    input="New hidden input",
                    expected_output="New hidden output",
                    weight=Decimal(1),
                ),
            ],
            expected_revision=approved.revision,
        )
        assert changed.state == "draft" and content_fingerprint(s, problem.id) != old


def test_governance_publication_and_rollback(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        reviewer = _reviewer(s)
        author, graph_id, skills = _catalog(s)
        first = _publish(s, _quiz(s, author, graph_id, skills[1]), reviewer)
        _, new_graph, _ = _catalog(s)
        replacement = c.clone_content_version(
            s, first.id, author_id=author, graph_id=new_graph
        )
        replacement = set_assessment_spec(
            s, replacement.id, answer_spec(), expected_revision=1
        )
        replacement = _approve(s, replacement, reviewer)
        with pytest.raises(ContentError, match="current_version_conflict"):
            publish_content(
                s,
                replacement.id,
                expected_revision=replacement.revision,
                expected_current_id=None,
            )
        second = publish_content(
            s,
            replacement.id,
            expected_revision=replacement.revision,
            expected_current_id=first.id,
        )
        retired = c.get_content_draft(s, first.id)
        assert retired.state == "retired" and second.state == "published"
        with pytest.raises(ContentError, match="draft_required"):
            set_assessment_spec(
                s, first.id, answer_spec(), expected_revision=retired.revision
            )
        restored = restore_content_version(
            s,
            first.id,
            expected_revision=retired.revision,
            expected_current_id=second.id,
        )
        assert (
            restored.state == "published"
            and c.get_content_draft(s, second.id).state == "retired"
        )
        assert len(list_content_reviews(s, first.id).items) == 1
        for statement in (
            "UPDATE lockin.question_keys SET scoring_spec='{}' WHERE version_id=:id",
            "DELETE FROM lockin.question_keys WHERE version_id=:id",
            "UPDATE lockin.content_skills SET weight=2 WHERE content_version_id=:id",
        ):
            with pytest.raises(IntegrityError), s.begin_nested():
                s.execute(text(statement), {"id": first.id})


def test_governance_graph_license_and_reference_gates(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        reviewer = _reviewer(s)
        author, graph_id, skills = _catalog(s)
        quiz = _quiz(s, author, graph_id, skills[1])
        lesson = _draft(s, "lesson", author, graph_id, skills[1])
        body = lesson.body.model_dump(mode="json")
        body["practice_refs"] = [str(quiz.id)]
        lesson = c.update_content_draft(
            s, lesson.id, expected_revision=1, title=TITLE, body=body, license=LICENSE
        )
        with pytest.raises(ContentError, match="reference_not_published"):
            submit_content_for_review(s, lesson.id, expected_revision=lesson.revision)
        quiz = _publish(s, quiz, reviewer)
        assert _publish(s, lesson, reviewer).state == "published"
        clone = c.clone_content_version(s, quiz.id, author_id=author)
        clone = set_assessment_spec(s, clone.id, answer_spec(), expected_revision=1)
        approved = _approve(s, clone, reviewer)
        with pytest.raises(ContentError, match="license_ineligible"):
            publish_content(
                s,
                approved.id,
                expected_revision=approved.revision,
                expected_current_id=quiz.id,
                policy=LicensePolicy(frozenset()),
            )
        graph.retire(s, graph_id)
        with pytest.raises(ContentError, match="graph_ineligible"):
            publish_content(
                s,
                approved.id,
                expected_revision=approved.revision,
                expected_current_id=quiz.id,
            )
        retired = retire_content(s, quiz.id, expected_revision=quiz.revision)
        with pytest.raises(ContentError, match="graph_ineligible"):
            restore_content_version(
                s, quiz.id, expected_revision=retired.revision, expected_current_id=None
            )


def test_governance_concurrent_review_and_publication(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        reviewer = _reviewer(s)
        author, graph_id, skills = _catalog(s)
        draft = _quiz(s, author, graph_id, skills[1])
        submitted = submit_content_for_review(
            s, draft.id, expected_revision=draft.revision
        )
        fp = content_fingerprint(s, draft.id)
    barrier = Barrier(2)

    def decide(_: int) -> str:
        with Session(owner_engine) as s, s.begin():
            barrier.wait(timeout=5)
            try:
                record_content_review(
                    s,
                    draft.id,
                    reviewer_id=reviewer,
                    expected_revision=submitted.revision,
                    expected_fingerprint=fp,
                    decision="approve",
                )
                return "ok"
            except ContentError as error:
                return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(decide, (0, 1))) == ["ok", "stale_revision"]
    with Session(owner_engine) as s, s.begin():
        first = c.get_content_draft(s, draft.id)
        first = publish_content(
            s, first.id, expected_revision=first.revision, expected_current_id=None
        )
        drafts = []
        for _ in range(2):
            replacement = c.clone_content_version(s, first.id, author_id=author)
            replacement = set_assessment_spec(
                s, replacement.id, answer_spec(), expected_revision=1
            )
            drafts.append(_approve(s, replacement, reviewer))
    barrier = Barrier(2)

    def publish_one(index: int) -> str:
        with Session(owner_engine) as s, s.begin():
            barrier.wait(timeout=5)
            try:
                publish_content(
                    s,
                    drafts[index].id,
                    expected_revision=drafts[index].revision,
                    expected_current_id=first.id,
                )
                return "ok"
            except ContentError as error:
                return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(publish_one, (0, 1))) == [
            "current_version_conflict",
            "ok",
        ]
    with Session(owner_engine) as s, s.begin():
        assert (
            s.scalar(
                text(
                    "SELECT count(*) FROM lockin.content_versions WHERE item_id=:id AND state='published'"
                ),
                {"id": first.item.id},
            )
            == 1
        )


def test_governance_learner_projection_exclusions(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        reviewer = _reviewer(s)
        author, graph_id, skills = _catalog(s)
        problem = _problem(s, author, graph_id, skills[1])
        problem = set_assessment_spec(
            s, problem.id, answer_spec(), expected_revision=problem.revision
        )
        problem = replace_assets(
            s, problem.id, [_asset(problem.id)], expected_revision=problem.revision
        )
        pub = _publish(s, problem, reviewer)
        snapshot = get_published_snapshot(s, pub.id)
        rendered = repr(asdict(snapshot))
        for private in (
            "Synthetic hidden input",
            "Synthetic hidden output",
            "Synthetic answer",
            "Synthetic private reviewer note",
            "object_key",
            "reviewer_id",
            "author_id",
            "scoring_spec",
        ):
            assert private not in rendered
        assert (
            len(snapshot.samples) == 1
            and snapshot.samples[0].input == "Public example input"
        )
        internal = get_private_assessment(s, pub.id)
        assert internal[0] is not None and len(internal[1]) == 2
        with pytest.raises(ContentError, match="draft_required"):
            replace_judge_cases(s, pub.id, internal[1], expected_revision=pub.revision)


def test_governance_transactions_and_timeouts(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        reviewer = _reviewer(s)
        author, graph_id, skills = _catalog(s)
        first = _publish(s, _quiz(s, author, graph_id, skills[1]), reviewer)
        replacement = c.clone_content_version(s, first.id, author_id=author)
        replacement = set_assessment_spec(
            s, replacement.id, answer_spec(), expected_revision=1
        )
        approved = _approve(s, replacement, reviewer)
    with Session(owner_engine) as s:
        with s.begin():
            publish_content(
                s,
                approved.id,
                expected_revision=approved.revision,
                expected_current_id=first.id,
            )
            s.rollback()
        with s.begin():
            assert c.get_content_draft(s, first.id).state == "published"
            assert c.get_content_draft(s, approved.id).state == "approved"
            with pytest.raises(ContentError, match="current_version_conflict"):
                publish_content(
                    s,
                    approved.id,
                    expected_revision=approved.revision,
                    expected_current_id=None,
                )
            assert s.scalar(text("SELECT 1")) == 1
    with Session(owner_engine) as holder, holder.begin():
        holder.execute(
            text("SELECT id FROM lockin.graph_versions WHERE id=:id FOR NO KEY UPDATE"),
            {"id": graph_id},
        )
        with Session(owner_engine) as waiter, waiter.begin():
            waiter.execute(text("SET LOCAL lock_timeout='20ms'"))
            with pytest.raises(ContentError, match="database_conflict"):
                publish_content(
                    waiter,
                    approved.id,
                    expected_revision=approved.revision,
                    expected_current_id=first.id,
                )
            assert waiter.scalar(text("SHOW lock_timeout")) == "20ms"
            assert waiter.scalar(text("SELECT 1")) == 1


def test_governance_runtime_denial_and_reprovision(
    infrastructure: Infrastructure,
) -> None:
    migration = make_url(
        infrastructure.migration.migration_database_url.get_secret_value()
    )
    runtime = make_url(
        infrastructure.settings.application_database_url.get_secret_value()
    )
    assert migration.password and runtime.password

    def verify() -> None:
        with infrastructure.migration_connection() as con:
            for table in TABLES:
                name = "lockin." + table
                assert con.execute(
                    "SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid=%s::regclass",
                    (name,),
                ).fetchone() == (True, False)
                assert con.execute(
                    "SELECT count(*) FROM pg_policies WHERE schemaname='lockin' AND tablename=%s",
                    (table,),
                ).fetchone() == (0,)
                assert con.execute(
                    "SELECT count(*) FROM pg_class c CROSS JOIN LATERAL aclexplode(coalesce(c.relacl,acldefault('r',c.relowner))) a WHERE c.oid=%s::regclass AND a.grantee=0",
                    (name,),
                ).fetchone() == (0,)
                for privilege in (
                    "SELECT",
                    "INSERT",
                    "UPDATE",
                    "DELETE",
                    "TRUNCATE",
                    "REFERENCES",
                    "TRIGGER",
                ):
                    assert con.execute(
                        "SELECT has_table_privilege('lockin_app',%s,%s)",
                        (name, privilege),
                    ).fetchone() == (False,)
                assert con.execute(
                    "SELECT count(*) FROM pg_attribute a CROSS JOIN LATERAL aclexplode(a.attacl) x WHERE a.attrelid=%s::regclass AND (x.grantee=0 OR x.grantee=(SELECT oid FROM pg_roles WHERE rolname='lockin_app'))",
                    (name,),
                ).fetchone() == (0,)
            for fn in FUNCTIONS:
                assert con.execute(
                    "SELECT has_function_privilege('lockin_app',%s,'EXECUTE')",
                    ("lockin." + fn,),
                ).fetchone() == (False,)
                assert con.execute(
                    "SELECT count(*) FROM pg_proc p CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a WHERE p.oid=%s::regprocedure AND a.grantee=0",
                    ("lockin." + fn,),
                ).fetchone() == (0,)

    verify()
    with infrastructure.migration_connection() as con:
        con.execute(
            "GRANT SELECT ON lockin.content_reviews,lockin.assets,lockin.question_keys,lockin.judge_cases TO lockin_app,PUBLIC"
        )
        con.execute(
            "GRANT UPDATE (scoring_spec) ON lockin.question_keys TO lockin_app,PUBLIC"
        )
        con.execute(
            "GRANT EXECUTE ON FUNCTION lockin.content_fingerprint(uuid) TO lockin_app,PUBLIC"
        )
    with admin_connection(infrastructure.admin_values, migration.database) as con:
        provision_database(con, migration.password, runtime.password)
        provision_database(con, migration.password, runtime.password)
    verify()
    engine = create_engine(runtime)
    try:
        for table in TABLES:
            with (
                engine.connect() as runtime_connection,
                pytest.raises(DBAPIError) as error,
            ):
                runtime_connection.execute(text("SELECT * FROM lockin." + table))
            assert getattr(error.value.orig, "sqlstate", None) == "42501"
    finally:
        engine.dispose()


def test_governance_migration_cycle(infrastructure: Infrastructure) -> None:
    # Existing reviewed rows must not silently become drafts on downgrade.
    with pytest.raises(DBAPIError):
        alembic_command.downgrade(infrastructure.alembic(), "0008")
    # Fresh database inside the same owned disposable server; never developer data.
    fixture = unwrap(infrastructure_fixture)()
    fresh = next(fixture)
    engine = create_engine(
        fresh.migration.migration_database_url.get_secret_value(), hide_parameters=True
    )
    try:
        with Session(engine) as s, s.begin():
            author, graph_id, skills = _catalog(s)
            _draft(s, "quiz", author, graph_id, skills[1])
        config = fresh.alembic()
        alembic_command.check(config)
        alembic_command.downgrade(config, "0008")
        with fresh.migration_connection() as con:
            assert con.execute(
                "SELECT version_num FROM lockin.alembic_version"
            ).fetchone() == ("0008",)
            assert con.execute(
                "SELECT count(*) FROM pg_tables WHERE schemaname='lockin'"
            ).fetchone() == (17,)
            assert con.execute(
                "SELECT state FROM lockin.graph_versions WHERE id=%s", (graph_id,)
            ).fetchone() == ("published",)
            assert con.execute(
                "SELECT extversion FROM pg_extension WHERE extname='vector'"
            ).fetchone() == ("0.8.7",)
        alembic_command.upgrade(config, "head")
        alembic_command.upgrade(config, "head")
        alembic_command.check(config)
        with fresh.migration_connection() as con:
            assert con.execute(
                "SELECT version_num FROM lockin.alembic_version"
            ).fetchone() == ("0014",)
            assert con.execute(
                "SELECT count(*) FROM pg_tables WHERE schemaname='lockin'"
            ).fetchone() == (37,)
    finally:
        engine.dispose()
        fixture.close()
