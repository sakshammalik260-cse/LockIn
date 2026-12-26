"""FR-18: pure deterministic unit tests for project recommendation and contracts."""

from __future__ import annotations

import ast
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from lockin_api.operations import contracts as operations
from lockin_api.projects import contracts, recommender

ROOT = Path(__file__).resolve().parents[3]


def _uid(n: int) -> UUID:
    return UUID(int=n)


def _cand(
    version_id: int,
    *,
    item_id: int | None = None,
    graph_id: int = 900,
    minutes: int = 60,
    obj_skills: tuple[int, ...] = (1,),
    mapped_skills: tuple[int, ...] | None = None,
    prereqs: tuple[int, ...] = (),
    milestones: tuple[str, ...] = ("m1",),
    eligible: bool = True,
    content_state: str = "published",
    graph_state: str = "published",
) -> contracts.ProjectCandidate:
    mapped = obj_skills if mapped_skills is None else mapped_skills
    return contracts.ProjectCandidate(
        content_version_id=_uid(version_id),
        content_item_id=_uid(item_id if item_id is not None else version_id),
        title=f"Project {version_id}",
        graph_version_id=_uid(graph_id),
        estimated_minutes=minutes,
        objective_skill_ids=tuple(_uid(s) for s in obj_skills),
        mapped_skill_ids=tuple(_uid(s) for s in mapped),
        prerequisite_skill_ids=tuple(_uid(s) for s in prereqs),
        milestone_codes=milestones,
        rubric_fingerprint="a" * 64,
        currently_eligible=eligible,
        content_state=content_state,
        graph_state=graph_state,
    )


def _target(
    skill: int,
    *,
    required: bool = True,
    weight: str = "1",
    target: str = "0.70",
) -> contracts.RoleSkillTarget:
    return contracts.RoleSkillTarget(
        skill_id=_uid(skill),
        is_required=required,
        weight=Decimal(weight),
        target=Decimal(target),
    )


def _obs(
    skill: int,
    status: contracts.ObservationStatus,
    prob: str | None = None,
) -> contracts.SkillObservation:
    return contracts.SkillObservation(
        skill_id=_uid(skill),
        status=status,
        probability=Decimal(prob) if prob is not None else None,
    )


def _inputs(
    candidates: tuple[contracts.ProjectCandidate, ...],
    targets: tuple[contracts.RoleSkillTarget, ...],
    observations: tuple[contracts.SkillObservation, ...] = (),
    *,
    prior: frozenset[UUID] = frozenset(),
    max_minutes: int | None = None,
    graph_id: int = 900,
) -> contracts.RecommendationInputs:
    return contracts.RecommendationInputs(
        role_version_id=_uid(800),
        graph_version_id=_uid(graph_id),
        model_id=_uid(700),
        model_version="bkt-v1",
        role_targets=targets,
        observations=observations,
        prior_enrolled_item_ids=prior,
        candidates=candidates,
        max_estimated_minutes=max_minutes,
    )


def test_lexicographic_ranking_full_tie_break_chain() -> None:
    targets = (
        _target(1, required=True, weight="3.0"),
        _target(2, required=True, weight="1.5"),
        _target(3, required=True, weight="1.5"),
        _target(4, required=False, weight="2.0"),
        _target(5, required=False, weight="0.5"),
    )
    candidates = (
        # Ties on mandatory weight (3.0) with 20, wins on mandatory count (2 > 1).
        _cand(10, obj_skills=(2, 3), minutes=120),
        _cand(20, obj_skills=(1,), minutes=30),
        # Ties with 10 on mandatory weight (3.0) & count (2), beats on optional weight (2.0 > 0.5).
        _cand(30, obj_skills=(2, 3, 4), minutes=240),
        _cand(40, obj_skills=(2, 3, 5), minutes=60),
        # Ties with 30 on weights & count, loses on novelty (prior enrollment).
        _cand(50, item_id=500, obj_skills=(2, 3, 4), minutes=15),
        # Ties with 30 on weights, count, optional & novelty, wins on fewer minutes (180 < 240).
        _cand(60, obj_skills=(2, 3, 4), minutes=180),
        # Ties with 60 on everything except UUID (5 < 60).
        _cand(5, obj_skills=(2, 3, 4), minutes=180),
    )
    result = recommender.recommend(
        _inputs(candidates, targets, prior=frozenset({_uid(500)}))
    )
    assert result.algorithm_version == "project-recommend-lex-v1"
    assert [r.content_version_id for r in result.recommended] == [
        _uid(5),
        _uid(60),
        _uid(30),
        _uid(50),
        _uid(40),
        _uid(10),
        _uid(20),
    ]
    assert result.recommended[3].novelty_basis == "prior_project_enrollment"
    assert result.recommended[0].novelty_basis == "no_prior_project_enrollment"
    assert all(
        r.difficulty is None and r.difficulty_status == "unavailable"
        for r in result.recommended
    )


def test_duplicate_canonical_skills_are_deduplicated_and_intersected() -> None:
    targets = (_target(1, weight="2.5"),)
    # Skill 1 repeated three times in objectives; skill 99 not in content_skills.
    cand = _cand(10, obj_skills=(1, 1, 1, 99), mapped_skills=(1,))
    result = recommender.recommend(_inputs((cand,), targets))
    assert len(result.recommended) == 1
    row = result.recommended[0]
    assert row.target_skill_ids == (_uid(1),)
    assert row.ranking.mandatory_gap_weight == Decimal("2.5")
    assert row.ranking.mandatory_gap_count == 1
    assert row.ranking.mandatory_assessment_need_skill_ids == (_uid(1),)
    assert row.ranking.mandatory_measured_deficit_skill_ids == ()


def test_unknown_vs_below_target_vs_pending_reconstruction() -> None:
    targets = (
        _target(1, weight="1.0", target="0.80"),
        _target(2, weight="1.0", target="0.80"),
        _target(3, weight="1.0", target="0.80"),
        _target(4, weight="1.0", target="0.80"),
        _target(5, weight="1.0", target="0.80"),
    )
    observations = (
        _obs(1, "observed", "0.799999999999999999"),
        _obs(2, "unknown"),
        _obs(3, "excluded_only"),
        _obs(4, "pending_reconstruction"),
        _obs(5, "observed", "0.800000000000000000"),
    )
    cand = _cand(10, obj_skills=(1, 2, 3, 4, 5))
    result = recommender.recommend(_inputs((cand,), targets, observations))
    r = result.recommended[0].ranking
    assert r.mandatory_measured_deficit_skill_ids == (_uid(1),)
    assert r.mandatory_assessment_need_skill_ids == (_uid(2), _uid(3))
    assert r.mandatory_pending_reconstruction_skill_ids == (_uid(4),)
    assert r.already_met_role_skill_ids == (_uid(5),)
    assert r.mandatory_gap_count == 4
    assert r.mandatory_gap_weight == Decimal("4.0")


def test_prerequisites_exact_boundaries_unknown_and_outside_role() -> None:
    targets = (
        _target(1, weight="1.0", target="0.70"),
        _target(2, weight="1.0", target="0.75"),
        _target(3, weight="1.0", target="0.60"),
        _target(4, weight="1.0", target="0.50"),
    )
    observations = (
        _obs(1, "observed", "0.70"),
        _obs(2, "observed", "0.749999999999999999"),
        _obs(3, "unknown"),
    )
    c_exact = _cand(10, obj_skills=(4,), prereqs=(1,))
    c_below = _cand(20, obj_skills=(4,), prereqs=(2,))
    c_unknown = _cand(30, obj_skills=(4,), prereqs=(3,))
    c_outside_prereq = _cand(40, obj_skills=(4,), prereqs=(999,))
    c_outside_role = _cand(50, obj_skills=(777,), prereqs=())
    c_bad_graph = _cand(60, obj_skills=(4,), graph_id=901)
    c_retired = _cand(70, obj_skills=(4,), eligible=False, content_state="retired")
    c_too_long = _cand(80, obj_skills=(4,), minutes=120)

    result = recommender.recommend(
        _inputs(
            (
                c_exact,
                c_below,
                c_unknown,
                c_outside_prereq,
                c_outside_role,
                c_bad_graph,
                c_retired,
                c_too_long,
            ),
            targets,
            observations,
            max_minutes=90,
        )
    )
    assert [r.content_version_id for r in result.recommended] == [_uid(10)]
    future = {f.content_version_id: f for f in result.future_opportunities}
    assert set(future) == {_uid(20), _uid(30), _uid(40)}
    assert future[_uid(20)].classification == "prerequisites_unmet"
    assert future[_uid(30)].classification == "prerequisites_need_assessment"
    assert future[_uid(40)].classification == "prerequisites_need_assessment"
    assert (
        future[_uid(40)].prerequisite_checks[0].status
        == "prerequisite_threshold_unspecified"
    )

    excluded = {e.content_version_id: e for e in result.excluded}
    assert excluded[_uid(50)].classification == "outside_role_requirements"
    assert excluded[_uid(60)].blockers == ("graph_version_mismatch",)
    assert excluded[_uid(70)].blockers == ("content_unavailable",)
    assert excluded[_uid(80)].classification == "exceeds_time_budget"


def test_no_eligible_projects_and_invalid_inputs() -> None:
    targets = (_target(1),)
    result = recommender.recommend(_inputs((_cand(10, prereqs=(99,)),), targets))
    assert result.recommended == ()
    assert len(result.future_opportunities) == 1
    assert "project_mastery_evidence" in result.unavailable_capabilities

    with pytest.raises(contracts.ProjectError, match="role_weight_invalid"):
        recommender.recommend(_inputs((), (_target(1, weight="0"),)))
    with pytest.raises(contracts.ProjectError, match="role_weight_invalid"):
        recommender.recommend(_inputs((), (_target(1, weight="NaN"),)))
    with pytest.raises(contracts.ProjectError, match="observation_invalid"):
        recommender.recommend(_inputs((), targets, (_obs(1, "observed", None),)))
    with pytest.raises(contracts.ProjectError, match="candidate_catalog_limit"):
        recommender.recommend(_inputs(tuple(_cand(i) for i in range(1, 514)), targets))


def test_deliverable_validation_and_review_payload_bounds() -> None:
    user = uuid4()
    enrollment = uuid4()
    valid_key = f"projects/{user}/{enrollment}/m1/notes.txt"
    meta = contracts.DeliverableMetadata(
        object_key=valid_key,
        external_url="https://example.test/repo",
        deliverable_summary="Synthetic deliverable summary.",
    ).validated(user, enrollment, "m1")
    assert meta.object_key == valid_key

    with pytest.raises(contracts.ProjectError, match="deliverable_metadata_required"):
        contracts.DeliverableMetadata().validated(user, enrollment, "m1")
    with pytest.raises(contracts.ProjectError, match="object_key_owner_mismatch"):
        contracts.DeliverableMetadata(
            object_key=f"projects/{uuid4()}/{enrollment}/m1/a.txt"
        ).validated(user, enrollment, "m1")
    with pytest.raises(contracts.ProjectError, match="object_key_invalid"):
        contracts.DeliverableMetadata(
            object_key=f"projects/{user}/{enrollment}/m1/../a.txt"
        ).validated(user, enrollment, "m1")
    for bad_url in (
        "http://example.test/a",
        "https://user:pass@example.test/a",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "https://example.test/a b",
    ):
        with pytest.raises(contracts.ProjectError, match="external_url_invalid"):
            contracts.DeliverableMetadata(external_url=bad_url).validated(
                user, enrollment, "m1"
            )
    with pytest.raises(contracts.ProjectError, match="deliverable_summary_invalid"):
        contracts.DeliverableMetadata(deliverable_summary="   ").validated(
            user, enrollment, "m1"
        )
    with pytest.raises(contracts.ProjectError, match="deliverable_summary_invalid"):
        contracts.DeliverableMetadata(deliverable_summary="x" * 2001).validated(
            user, enrollment, "m1"
        )

    review = contracts.build_review_payload(
        artifact_id=uuid4(),
        reviewer_id=uuid4(),
        milestone_key="m1",
        rubric_fingerprint="a" * 64,
        content_fingerprint="b" * 64,
        met=True,
        notes="Meets synthetic rubric criterion.",
    )
    assert review["kind"] == "synthetic_rubric_review"
    assert "score" not in review

    with pytest.raises(contracts.ProjectError, match="review_decision_invalid"):
        contracts.build_review_payload(
            artifact_id=uuid4(),
            reviewer_id=uuid4(),
            milestone_key="m1",
            rubric_fingerprint="a" * 64,
            content_fingerprint="b" * 64,
            met=1,  # type: ignore[arg-type]
            notes="Bad bool.",
        )


def test_unordered_milestone_progress_derivation() -> None:
    now = datetime.now(UTC)

    def _art(
        key: str, ordinal: int, state: contracts.ReviewState
    ) -> contracts.ProjectArtifactRecord:
        return contracts.ProjectArtifactRecord(
            id=uuid4(),
            enrollment_id=_uid(1),
            user_id=_uid(2),
            version_id=_uid(3),
            milestone_key=key,
            submission_ordinal=ordinal,
            object_key=None,
            external_url=None,
            deliverable_summary="Synthetic",
            content_fingerprint="a" * 64,
            submitted_at=now,
            review_state=state,
            revision=1 if state == "pending" else 2,
            review=None,
            rubric_fingerprint=None,
            reviewer_id=None,
            reviewed_at=None,
            command_id=uuid4(),
            command_fingerprint="b" * 64,
            verification_status="unverified_metadata",
        )

    m2_rejected = _art("m2", 1, "rejected")
    m2_approved = _art("m2", 2, "approved")
    m3_pending = _art("m3", 1, "pending")
    summary = contracts.derive_milestone_progress(
        (("m1", "First"), ("m2", "Second"), ("m3", "Third")),
        (m2_rejected, m2_approved, m3_pending),
    )
    assert summary.total_milestones == 3
    assert summary.not_submitted_count == 1
    assert summary.approved_count == 1
    assert summary.pending_review_count == 1
    assert summary.rejected_revision_required_count == 0
    assert not summary.all_milestones_approved
    assert summary.milestones[1].approved_artifact_id == m2_approved.id
    assert summary.milestones[1].submission_count == 2


def test_pure_project_modules_have_no_orm_or_io_imports() -> None:
    for name in ("contracts.py", "recommender.py"):
        path = ROOT / "apps/api/src/lockin_api/projects" / name
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(
                    (
                        "sqlalchemy",
                        "httpx",
                        "urllib.request",
                        "subprocess",
                        "lockin_api.db",
                    )
                ), f"{name} imports {node.module}"
                if node.module.startswith("lockin_api."):
                    assert node.module == "lockin_api.projects.contracts", node.module


def test_project_j9_event_registry_and_private_payload_rejection() -> None:
    # FR-18 / NFR-01,03: only typed lifecycle metadata can cross the outbox boundary.
    expected = {
        "project.enrolled",
        "project.completed",
        "project.cancelled",
        "project.artifact.submitted",
        "project.artifact.reviewed",
    }
    assert {k for k in operations.EVENT_TYPES if k[0].startswith("project.")} == {
        (name, 1) for name in expected
    }
    body = operations.SyntheticEvent(
        schema_version=1, operation_id=uuid4(), outcome="succeeded"
    )
    for name in expected:
        encoded = operations.payload(name, body, event=True)
        assert set(encoded) == {"schema_version", "operation_id", "outcome"}
        assert operations.decode_payload(name, encoded, event=True) == body
        for field in (
            "deliverable_summary",
            "external_url",
            "object_key",
            "review",
            "notes",
            "credentials",
            "submission",
        ):
            with pytest.raises(operations.OperationsError, match="payload_invalid"):
                operations.decode_payload(
                    name, {**encoded, field: "private"}, event=True
                )
        with pytest.raises(operations.OperationsError, match="unregistered_contract"):
            operations.decode_payload(
                name, {**encoded, "schema_version": 2}, event=True
            )
        with pytest.raises(operations.OperationsError, match="payload_invalid"):
            operations.decode_payload(
                name, {**encoded, "operation_id": "invalid"}, event=True
            )
        with pytest.raises(operations.OperationsError, match="payload_invalid"):
            operations.decode_payload(
                name, {**encoded, "outcome": "approved"}, event=True
            )
    with pytest.raises(operations.OperationsError, match="unregistered_contract"):
        operations.payload("project.created", body, event=True)
