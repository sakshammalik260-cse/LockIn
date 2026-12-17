"""FR-03/04/19/29: real PostgreSQL read-only roadmap acceptance."""

from contextlib import contextmanager
from dataclasses import asdict
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

from lockin_api.application.workflows import catalog_roadmap as workflow
from lockin_api.application.workflows.content_governance import (
    LicensePolicy,
    retire_content,
    set_assessment_spec,
)
from lockin_api.catalog import content as c
from lockin_api.catalog import graph, roles
from lockin_api.catalog.content_payloads import KINDS
from lockin_api.catalog.roadmap import build_roadmap
from lockin_api.catalog.roadmap_contracts import RoadmapError
from lockin_api.identity.service import transition_account

from .governance_fixtures import rubric_spec
from .test_content_integration import _catalog, _draft
from .test_governance_integration import _problem, _publish, _quiz, _reviewer
from .test_integration import Infrastructure

pytestmark = pytest.mark.integration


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


@contextmanager
def _reader(engine):
    readonly = engine.execution_options(
        isolation_level="REPEATABLE READ", postgresql_readonly=True
    )
    with Session(readonly) as session, session.begin():
        yield session


def _seed(s: Session, *, optional: bool = False):
    author, graph_id, skills = _catalog(s)
    reviewer = _reviewer(s)
    role = roles.create_role(
        s, slug="roadmap-" + uuid4().hex, title="Synthetic Software Engineer"
    )
    draft = roles.create_role_draft(s, role.id, graph_id)
    draft = roles.replace_role_requirements(
        s,
        draft.id,
        tuple(
            roles.Requirement(
                skill,
                Decimal(1),
                Decimal("0.8"),
                1 if i < 2 else 8,
                60,
                not (optional and i == 2),
            )
            for i, skill in enumerate(skills)
        ),
        expected_revision=1,
    )
    version = roles.publish_role_version(
        s, draft.id, expected_revision=draft.revision, expected_current_id=None
    )
    quiz = _publish(s, _quiz(s, author, graph_id, skills[1]), reviewer)
    return version, quiz, author, reviewer, skills


def _other_resource(s, kind, author, reviewer, graph_id, skill, quiz):
    if kind == "problem":
        draft = _problem(s, author, graph_id, skill)
    else:
        draft = _draft(s, kind, author, graph_id, skill)
    if kind in {"lesson", "interview"}:
        body = draft.body.model_dump(mode="json")
        body["practice_refs" if kind == "lesson" else "question_refs"] = [str(quiz.id)]
        draft = c.update_content_draft(
            s,
            draft.id,
            title=draft.title,
            body=body,
            license=draft.license,
            source_url=draft.source_url,
            expected_revision=draft.revision,
        )
    if kind in {"project", "interview"}:
        draft = set_assessment_spec(
            s,
            draft.id,
            rubric_spec(["trace"] if kind == "project" else [str(quiz.id)]),
            expected_revision=draft.revision,
        )
    return _publish(s, draft, reviewer)


def test_roadmap_published_catalog_and_all_kinds(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        role, quiz, author, reviewer, skills = _seed(s)
        versions = {quiz.id}
        for kind in sorted(KINDS - {"quiz"}):
            versions.add(
                _other_resource(
                    s, kind, author, reviewer, role.graph_id, skills[1], quiz
                ).id
            )
    with _reader(owner_engine) as s:
        roadmap = workflow.generate_catalog_roadmap(s, role.id)
        match = next(
            skill for skill in roadmap.skills if skill.requirement.skill_id == skills[1]
        )
        assert {r.kind for r in match.resources} == KINDS
        assert {r.version_id for r in match.resources} == versions
        assert len(roadmap.semesters) == 8
        assert roadmap.effort.total_minutes == 180
        assert roadmap.coverage.covered_skill_count == 1
        assert roadmap.semesters[7].skills[0].requirement.skill_id == skills[2]


def test_roadmap_optional_and_exact_effort(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        role, _, _, _, skills = _seed(s, optional=True)
    with _reader(owner_engine) as s:
        default = workflow.generate_catalog_roadmap(s, role.id)
        selected = workflow.generate_catalog_roadmap(
            s, role.id, selected_optional_skill_ids=(skills[2],)
        )
        assert (
            default.effort.mandatory_minutes == selected.effort.mandatory_minutes == 120
        )
        assert default.effort.optional_minutes == 0
        assert selected.effort.optional_minutes == 60
        assert (
            default.mandatory_weight_denominator
            == selected.mandatory_weight_denominator
            == 2
        )
        with pytest.raises(RoadmapError, match="optional_selection_invalid"):
            workflow.generate_catalog_roadmap(
                s, role.id, selected_optional_skill_ids=(skills[0],)
            )


def test_roadmap_draft_retired_and_license_exclusion(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        role, quiz, author, reviewer, skills = _seed(s)
        _draft(s, "paper", author, role.graph_id, skills[1])
        retired = _other_resource(
            s, "video", author, reviewer, role.graph_id, skills[1], quiz
        )
        retire_content(s, retired.id, expected_revision=retired.revision)
    with _reader(owner_engine) as s:
        result = workflow.generate_catalog_roadmap(s, role.id)
        assert {r.version_id for skill in result.skills for r in skill.resources} == {
            quiz.id
        }
        blocked = workflow.generate_catalog_roadmap(
            s, role.id, policy=LicensePolicy(frozenset({"CC0-1.0"}))
        )
        assert blocked.coverage.covered_skill_count == 0


def test_roadmap_historical_versions_and_exact_pins(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        role, quiz, _, _, _ = _seed(s)
        retire_content(s, quiz.id, expected_revision=quiz.revision)
        roles.retire_role_version(s, role.id, expected_revision=role.revision)
        graph.retire(s, role.graph_id)
    with _reader(owner_engine) as s:
        with pytest.raises(RoadmapError, match="role_unavailable"):
            workflow.generate_catalog_roadmap(s, role.id)
        with pytest.raises(RoadmapError, match="historical_resource_pins_required"):
            workflow.generate_catalog_roadmap(s, role.id, mode="historical")
        historical = workflow.generate_catalog_roadmap(
            s, role.id, mode="historical", resource_version_ids=(quiz.id,)
        )
        assert not historical.currently_selectable
        assert not next(
            r for skill in historical.skills for r in skill.resources
        ).currently_eligible
        assert historical.role_version_id == role.id
        assert historical.graph_version_id == role.graph_id
        assert (
            workflow.generate_catalog_roadmap(
                s, role.id, mode="historical", resource_version_ids=()
            ).coverage.covered_skill_count
            == 0
        )
        with pytest.raises(RoadmapError, match="resource_version_missing"):
            workflow.generate_catalog_roadmap(
                s, role.id, mode="historical", resource_version_ids=(uuid4(),)
            )
        assert (
            s.scalar(
                text("SELECT state FROM lockin.content_versions WHERE id=:id"),
                {"id": quiz.id},
            )
            == "retired"
        )


def test_roadmap_graph_compatibility_and_retirement(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        role, _, author, reviewer, skills = _seed(s)
        # A second published graph using the same stable skills is NOT compatible
        # merely because its current edges happen to match.
        other_graph = graph.create_draft(s, 2000000000 + int(uuid4().hex[:5], 16))
        graph.mutate(s, other_graph, [(skills[0], skills[1])])
        graph.publish(s, other_graph)
        other = _publish(s, _quiz(s, author, other_graph, skills[1]), reviewer)
    with _reader(owner_engine) as s:
        result = workflow.generate_catalog_roadmap(s, role.id)
        assert other.id not in {
            r.version_id for skill in result.skills for r in skill.resources
        }
    with Session(owner_engine) as s, s.begin():
        graph.retire(s, role.graph_id)
    with (
        _reader(owner_engine) as s,
        pytest.raises(RoadmapError, match="role_unavailable"),
    ):
        workflow.generate_catalog_roadmap(s, role.id)


def test_roadmap_provenance_and_reference_gates(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        role, quiz, author, reviewer, skills = _seed(s)
        # The lesson's own reviewer remains valid; its linked quiz loses review
        # eligibility, so transitive checking alone must exclude the lesson.
        independent = _reviewer(s)
        lesson = _other_resource(
            s, "lesson", author, independent, role.graph_id, skills[1], quiz
        )
        transition_account(s, reviewer, "suspended", expected_epoch=1)
    with _reader(owner_engine) as s:
        result = workflow.generate_catalog_roadmap(s, role.id)
        assert result.coverage.covered_skill_count == 0
        loaded = workflow.load_roadmap_inputs(s, role.id)
        assert {r.version_id for r in loaded.resources} == {lesson.id, quiz.id}
        lesson_snapshot = next(r for r in loaded.resources if r.version_id == lesson.id)
        quiz_snapshot = next(r for r in loaded.resources if r.version_id == quiz.id)
        assert lesson_snapshot.provenance_valid and not lesson_snapshot.references_valid
        assert not quiz_snapshot.provenance_valid


def test_roadmap_private_projection_exclusions(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        role, quiz, author, reviewer, skills = _seed(s)
        _other_resource(s, "problem", author, reviewer, role.graph_id, skills[1], quiz)
    with _reader(owner_engine) as s:
        loaded = workflow.load_roadmap_inputs(s, role.id)
        rendered = repr(asdict(build_roadmap(loaded))) + repr(
            asdict(loaded.resources[0])
        )
        for private in (
            "Synthetic answer",
            "Synthetic hidden",
            "Synthetic private reviewer note",
            "correct_answers",
            "scoring_spec",
            "reviewer_id",
            "author_id",
            "object_key",
            "expected_output",
        ):
            assert private not in rendered


def test_roadmap_bounded_queries_and_overflow(owner_engine, monkeypatch) -> None:
    with Session(owner_engine) as s, s.begin():
        role, quiz, author, reviewer, skills = _seed(s)
        _other_resource(s, "video", author, reviewer, role.graph_id, skills[1], quiz)
    statements: list[str] = []

    def record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    with _reader(owner_engine) as s:
        event.listen(s.connection(), "before_cursor_execute", record)
        workflow.generate_catalog_roadmap(s, role.id)
        first = len(statements)
        assert first == 14
        print(f"nonempty current catalog projection client statements={first}")
        assert not any(
            "FOR UPDATE" in query or "FOR NO KEY UPDATE" in query
            for query in statements
        )
        monkeypatch.setattr(workflow, "MAX_RESOURCES", 1)
        with pytest.raises(RoadmapError, match="resource_catalog_limit"):
            workflow.generate_catalog_roadmap(s, role.id)
        assert s.scalar(text("SELECT 1")) == 1


def test_roadmap_readonly_transaction_and_snapshot(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        role, quiz, _, _, _ = _seed(s)
    with Session(owner_engine) as s:
        with pytest.raises(RoadmapError, match="clean_transaction_required"):
            workflow.load_roadmap_inputs(s, role.id)
        with (
            s.begin(),
            pytest.raises(RoadmapError, match="readonly_repeatable_read_required"),
        ):
            workflow.load_roadmap_inputs(s, role.id)
    with _reader(owner_engine) as s:
        first = workflow.generate_catalog_roadmap(s, role.id)
        assert s.scalar(text("SHOW transaction_read_only")) == "on"
        assert s.scalar(text("SHOW statement_timeout")) == "0"
        with Session(owner_engine) as writer, writer.begin():
            retire_content(writer, quiz.id, expected_revision=quiz.revision)
        assert first == workflow.generate_catalog_roadmap(s, role.id)
    with _reader(owner_engine) as s:
        assert (
            workflow.generate_catalog_roadmap(s, role.id).coverage.covered_skill_count
            == 0
        )


def test_roadmap_deterministic_read_and_no_writes(owner_engine) -> None:
    with Session(owner_engine) as s, s.begin():
        role, _, _, _, _ = _seed(s)
    with _reader(owner_engine) as s:
        before = s.scalar(text("SELECT txid_current_if_assigned()"))
        first = workflow.generate_catalog_roadmap(s, role.id)
        assert not s.new and not s.dirty and not s.deleted
        assert s.scalar(text("SELECT txid_current_if_assigned()")) == before
    with _reader(owner_engine) as s:
        assert workflow.generate_catalog_roadmap(s, role.id) == first
