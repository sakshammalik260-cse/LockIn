"""FR-18: synthetic caller-owned workflows for projects and rubric review.

Trusted internal orchestration only. No public endpoints, runtime grants, uploads,
URL fetching, code execution, LLM evaluation or mastery evidence emission.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from lockin_api.application.workflows import student_learning as learning
from lockin_api.application.workflows.career_switching import _observations
from lockin_api.authorization.service import (
    AccountStatus,
    Role,
    load_synthetic_actor,
    require_transaction,
)
from lockin_api.career import service as career
from lockin_api.catalog.content_payloads import ContentError
from lockin_api.catalog.models import RoleRequirement
from lockin_api.catalog.roadmap import build_roadmap
from lockin_api.catalog.roadmap_contracts import RoadmapError
from lockin_api.intelligence import service as mastery
from lockin_api.intelligence.contracts import MasteryError
from lockin_api.learning.progress_contracts import LearningError
from lockin_api.operations import service as ops
from lockin_api.operations.contracts import (
    OperationContract,
    OperationsError,
    StrictPayload,
    SyntheticEvent,
)
from lockin_api.projects import recommender
from lockin_api.projects import service as store
from lockin_api.projects.contracts import (
    DEFAULT_PAGE_LIMIT,
    DeliverableMetadata,
    EnrollmentState,
    ProjectArtifactRecord,
    ProjectDetail,
    ProjectEnrollmentRecord,
    ProjectError,
    RecommendationInputs,
    RecommendationResult,
    RoleSkillTarget,
    SkillObservation,
    canonical_fingerprint,
    derive_milestone_progress,
    require_fingerprint,
    require_milestone_key,
    require_revision,
    require_uuid,
    validate_plain_text,
)


class ProjectCommand(StrictPayload):
    action: Literal[
        "enroll", "submit_artifact", "complete", "cancel", "review_artifact"
    ]
    request_fingerprint: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


PROJECT_OPERATIONS = (
    OperationContract("project.enroll", ProjectCommand),
    OperationContract("project.artifact.submit", ProjectCommand),
    OperationContract("project.complete", ProjectCommand),
    OperationContract("project.cancel", ProjectCommand),
    OperationContract("project.artifact.review", ProjectCommand),
)


def _begin(
    session: Session,
    owner_id: UUID,
    operation: str,
    key: str,
    subject: UUID,
    action: Literal[
        "enroll", "submit_artifact", "complete", "cancel", "review_artifact"
    ],
    cmd_fp: str,
):
    return ops.begin_idempotent_operation(
        session,
        owner_id,
        operation,
        key,
        ProjectCommand(
            schema_version=1,
            operation_id=subject,
            action=action,
            request_fingerprint=cmd_fp,
        ),
        user_id=owner_id,
        catalogue=PROJECT_OPERATIONS,
    )


def _role_targets_and_observations(
    scope: learning.StudentScope,
    *,
    role_version_id: UUID,
    graph_version_id: UUID,
    model_id: UUID,
    selected_optional_skill_ids: tuple[UUID, ...],
    career_enrollment_id: UUID | None,
) -> tuple[tuple[RoleSkillTarget, ...], tuple[SkillObservation, ...], str]:
    session = learning._require(scope)
    user = scope.actor.user_id
    if career_enrollment_id is not None:
        row = career._owned(session, user, career_enrollment_id, snapshot=True)
        roadmap = build_roadmap(career._stored_inputs(row))
        if (
            row.role_version_id != role_version_id
            or row.graph_version_id != graph_version_id
            or roadmap.selected_optional_skill_ids
            != tuple(sorted(set(selected_optional_skill_ids)))
        ):
            raise ProjectError("context_mismatch")
    else:
        capture = scope._capture
        if capture is None:
            raise ProjectError("capture_required")
        if (
            capture.role.version.id != role_version_id
            or capture.role.version.graph_id != graph_version_id
            or tuple(sorted(capture.selected_optional_skill_ids))
            != tuple(sorted(set(selected_optional_skill_ids)))
        ):
            raise ProjectError("context_mismatch")
        roadmap = build_roadmap(
            learning._fresh_capture(scope, unavailable_code="target_unavailable")
        )
    # Both callers already hold mastery.command, including its timeout and user locks.
    model = mastery._model(session, model_id)
    skills = tuple(sorted(s.requirement.skill_id for s in roadmap.skills))
    raw_obs = _observations(session, user, skills, model.id)
    targets = tuple(
        RoleSkillTarget(
            skill_id=s.requirement.skill_id,
            is_required=s.requirement.is_required,
            weight=s.requirement.weight,
            target=s.requirement.target,
        )
        for s in roadmap.skills
    )
    observations = tuple(
        SkillObservation(
            skill_id=o.skill_id,
            status=o.status,  # type: ignore[arg-type]
            probability=o.probability if o.status == "observed" else None,
        )
        for o in raw_obs
    )
    return targets, observations, model.version


def recommend_projects(
    scope: learning.StudentScope,
    *,
    role_version_id: UUID,
    graph_version_id: UUID,
    model_id: UUID,
    selected_optional_skill_ids: tuple[UUID, ...] = (),
    career_enrollment_id: UUID | None = None,
    max_estimated_minutes: int | None = None,
    candidate_version_ids: tuple[UUID, ...] | None = None,
) -> RecommendationResult:
    """Read-only deterministic recommendations; never writes or auto-enrolls."""
    session = learning._require(scope)
    require_uuid(role_version_id)
    require_uuid(graph_version_id)
    require_uuid(model_id)
    if career_enrollment_id is not None:
        require_uuid(career_enrollment_id)
    try:
        with mastery.command(session, scope.actor.user_id):
            targets, observations, model_version = _role_targets_and_observations(
                scope,
                role_version_id=role_version_id,
                graph_version_id=graph_version_id,
                model_id=model_id,
                selected_optional_skill_ids=selected_optional_skill_ids,
                career_enrollment_id=career_enrollment_id,
            )
            candidates = store.discover_project_candidates(
                session, candidate_version_ids=candidate_version_ids
            )
            prior = store.prior_item_ids(session, scope.actor.user_id)
            return recommender.recommend(
                RecommendationInputs(
                    role_version_id=role_version_id,
                    graph_version_id=graph_version_id,
                    model_id=model_id,
                    model_version=model_version,
                    role_targets=targets,
                    observations=observations,
                    prior_enrolled_item_ids=prior,
                    candidates=candidates,
                    max_estimated_minutes=max_estimated_minutes,
                )
            )
    except ProjectError:
        raise
    except (
        MasteryError,
        LearningError,
        RoadmapError,
        ContentError,
        career.CareerError,
    ) as err:
        raise ProjectError(str(err)) from None


def enroll_project(
    scope: learning.StudentScope,
    *,
    version_id: UUID,
    command_id: UUID,
    key: str,
    model_id: UUID | None = None,
    role_version_id: UUID | None = None,
    career_enrollment_id: UUID | None = None,
    selected_optional_skill_ids: tuple[UUID, ...] = (),
) -> ProjectEnrollmentRecord:
    """Explicitly enroll student in one pinned governed project version."""
    session = learning._require(scope)
    user = scope.actor.user_id
    require_uuid(version_id)
    require_uuid(command_id)
    if version_id not in scope._prepared:
        raise ProjectError("content_not_prepared")
    if (
        role_version_id is not None or career_enrollment_id is not None
    ) and model_id is None:
        raise ProjectError("model_required")
    cmd_fp = canonical_fingerprint(
        {
            "action": "enroll",
            "command_id": str(command_id),
            "version_id": str(version_id),
            "model_id": str(model_id) if model_id else None,
            "role_version_id": str(role_version_id) if role_version_id else None,
            "career_enrollment_id": str(career_enrollment_id)
            if career_enrollment_id
            else None,
            "selected_optional_skill_ids": [
                str(s) for s in sorted(set(selected_optional_skill_ids))
            ],
        }
    )
    try:
        with store.command(session):
            operation = _begin(
                session, user, "project.enroll", key, command_id, "enroll", cmd_fp
            )
            if operation.replay:
                assert operation.result_ref is not None
                existing = store.load_enrollment(session, user, operation.result_ref)
                return ProjectEnrollmentRecord(
                    **{
                        **{
                            f: getattr(existing, f)
                            for f in existing.__dataclass_fields__
                        },
                        "replayed": True,
                    }
                )
            permanent = store.find_enrollment_by_command(session, user, command_id)
            if permanent is not None:
                if permanent.command_fingerprint != cmd_fp:
                    raise ProjectError("command_id_conflict")
                ops.complete_idempotent_operation(session, operation, permanent.id)
                return permanent

            (
                item_id,
                content_fp,
                review_rev,
                graph_id,
                rubric_fp,
                payload,
                _c_state,
                _g_state,
            ) = store.content_pin(session, version_id)

            pinned_role_id = role_version_id
            if career_enrollment_id is not None:
                ce = career._owned(session, user, career_enrollment_id, snapshot=True)
                if ce.status != "active":
                    raise ProjectError("career_enrollment_inactive")
                if pinned_role_id is None:
                    pinned_role_id = ce.role_version_id
                elif pinned_role_id != ce.role_version_id:
                    raise ProjectError("context_mismatch")
                if ce.graph_version_id != graph_id:
                    raise ProjectError("graph_version_mismatch")

            if pinned_role_id is not None:
                assert model_id is not None
                with mastery.command(session, user):
                    targets, observations, model_version = (
                        _role_targets_and_observations(
                            scope,
                            role_version_id=pinned_role_id,
                            graph_version_id=graph_id,
                            model_id=model_id,
                            selected_optional_skill_ids=selected_optional_skill_ids,
                            career_enrollment_id=career_enrollment_id,
                        )
                    )
                candidates = store.discover_project_candidates(
                    session, candidate_version_ids=(version_id,)
                )
                result = recommender.recommend(
                    RecommendationInputs(
                        role_version_id=pinned_role_id,
                        graph_version_id=graph_id,
                        model_id=model_id,
                        model_version=model_version,
                        role_targets=targets,
                        observations=observations,
                        prior_enrolled_item_ids=store.prior_item_ids(session, user),
                        candidates=candidates,
                    )
                )
                if not result.recommended:
                    all_evals = (*result.future_opportunities, *result.excluded)
                    reason = (
                        all_evals[0].blockers[0]
                        if all_evals and all_evals[0].blockers
                        else "project_ineligible"
                    )
                    raise ProjectError(reason)
            elif payload.prerequisite_skill_ids:
                raise ProjectError("prerequisite_threshold_unspecified")

            record = store.insert_enrollment(
                session,
                user_id=user,
                version_id=version_id,
                content_item_id=item_id,
                content_fingerprint=content_fp,
                content_review_revision=review_rev,
                career_enrollment_id=career_enrollment_id,
                role_version_id=pinned_role_id,
                graph_version_id=graph_id,
                rubric_fingerprint=rubric_fp,
                command_id=command_id,
                command_fingerprint=cmd_fp,
            )
            ops.append_outbox_event(
                session,
                "project.enrolled",
                SyntheticEvent(
                    schema_version=1, operation_id=record.id, outcome="succeeded"
                ),
                user_id=user,
                aggregate_id=record.id,
            )
            ops.complete_idempotent_operation(session, operation, record.id)
            return record
    except ProjectError:
        raise
    except (
        OperationsError,
        MasteryError,
        LearningError,
        RoadmapError,
        ContentError,
        career.CareerError,
    ) as err:
        raise ProjectError(str(err)) from None


def submit_project_artifact(
    scope: learning.StudentScope,
    *,
    enrollment_id: UUID,
    milestone_key: str,
    deliverable: DeliverableMetadata,
    command_id: UUID,
    key: str,
) -> ProjectArtifactRecord:
    """Append an immutable deliverable metadata artifact for one milestone."""
    session = learning._require(scope)
    user = scope.actor.user_id
    require_uuid(enrollment_id)
    require_uuid(command_id)
    require_milestone_key(milestone_key)
    validated = deliverable.validated(user, enrollment_id, milestone_key)
    cmd_fp = canonical_fingerprint(
        {
            "action": "submit_artifact",
            "command_id": str(command_id),
            "enrollment_id": str(enrollment_id),
            "milestone_key": milestone_key,
            "object_key": validated.object_key,
            "external_url": validated.external_url,
            "deliverable_summary": validated.deliverable_summary,
        }
    )
    try:
        with store.command(session):
            operation = _begin(
                session,
                user,
                "project.artifact.submit",
                key,
                command_id,
                "submit_artifact",
                cmd_fp,
            )
            if operation.replay:
                assert operation.result_ref is not None
                existing = store.all_enrollment_artifacts(session, user, enrollment_id)
                matched = next(
                    (a for a in existing if a.id == operation.result_ref), None
                )
                if matched is None:
                    raise ProjectError("artifact_not_found")
                return ProjectArtifactRecord(
                    **{
                        **{
                            f: getattr(matched, f) for f in matched.__dataclass_fields__
                        },
                        "replayed": True,
                    }
                )
            permanent = store.find_artifact_by_command(session, user, command_id)
            if permanent is not None:
                if permanent.command_fingerprint != cmd_fp:
                    raise ProjectError("command_id_conflict")
                ops.complete_idempotent_operation(session, operation, permanent.id)
                return permanent
            enrollment = store.load_enrollment(session, user, enrollment_id, lock=True)
            artifact = store.insert_artifact(
                session,
                enrollment=enrollment,
                milestone_key=milestone_key,
                deliverable=validated,
                command_id=command_id,
                command_fingerprint=cmd_fp,
            )
            ops.append_outbox_event(
                session,
                "project.artifact.submitted",
                SyntheticEvent(
                    schema_version=1, operation_id=artifact.id, outcome="succeeded"
                ),
                user_id=user,
                aggregate_id=artifact.id,
            )
            ops.complete_idempotent_operation(session, operation, artifact.id)
            return artifact
    except ProjectError:
        raise
    except OperationsError as err:
        raise ProjectError(str(err)) from None


def _transition_project(
    scope: learning.StudentScope,
    *,
    enrollment_id: UUID,
    expected_revision: int,
    target_state: Literal["completed", "cancelled"],
    key: str,
) -> ProjectEnrollmentRecord:
    session = learning._require(scope)
    user = scope.actor.user_id
    require_uuid(enrollment_id)
    rev = require_revision(expected_revision)
    action: Literal["complete", "cancel"] = (
        "complete" if target_state == "completed" else "cancel"
    )
    op_name = "project.complete" if target_state == "completed" else "project.cancel"
    cmd_fp = canonical_fingerprint(
        {
            "action": action,
            "enrollment_id": str(enrollment_id),
            "expected_revision": rev,
        }
    )
    try:
        with store.command(session):
            operation = _begin(
                session, user, op_name, key, enrollment_id, action, cmd_fp
            )
            if operation.replay:
                assert operation.result_ref is not None
                existing = store.load_enrollment(session, user, operation.result_ref)
                return ProjectEnrollmentRecord(
                    **{
                        **{
                            f: getattr(existing, f)
                            for f in existing.__dataclass_fields__
                        },
                        "replayed": True,
                    }
                )
            record = store.transition_enrollment(
                session,
                user_id=user,
                enrollment_id=enrollment_id,
                target_state=target_state,
                expected_revision=rev,
            )
            ops.append_outbox_event(
                session,
                "project.completed"
                if target_state == "completed"
                else "project.cancelled",
                SyntheticEvent(
                    schema_version=1,
                    operation_id=record.id,
                    outcome="succeeded" if target_state == "completed" else "cancelled",
                ),
                user_id=user,
                aggregate_id=record.id,
            )
            ops.complete_idempotent_operation(session, operation, record.id)
            return record
    except ProjectError:
        raise
    except OperationsError as err:
        raise ProjectError(str(err)) from None


def complete_project(
    scope: learning.StudentScope,
    *,
    enrollment_id: UUID,
    expected_revision: int,
    key: str,
) -> ProjectEnrollmentRecord:
    return _transition_project(
        scope,
        enrollment_id=enrollment_id,
        expected_revision=expected_revision,
        target_state="completed",
        key=key,
    )


def cancel_project(
    scope: learning.StudentScope,
    *,
    enrollment_id: UUID,
    expected_revision: int,
    key: str,
) -> ProjectEnrollmentRecord:
    return _transition_project(
        scope,
        enrollment_id=enrollment_id,
        expected_revision=expected_revision,
        target_state="cancelled",
        key=key,
    )


def list_projects(
    scope: learning.StudentScope,
    *,
    state: EnrollmentState | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
    cursor: tuple[datetime, UUID] | None = None,
) -> tuple[tuple[ProjectEnrollmentRecord, ...], tuple[datetime, UUID] | None]:
    session = learning._require(scope)
    return store.list_enrollments(
        session, scope.actor.user_id, state=state, limit=limit, cursor=cursor
    )


def list_project_artifacts(
    scope: learning.StudentScope,
    *,
    enrollment_id: UUID,
    milestone_key: str | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
    cursor: tuple[datetime, UUID] | None = None,
) -> tuple[tuple[ProjectArtifactRecord, ...], tuple[datetime, UUID] | None]:
    session = learning._require(scope)
    store.load_enrollment(session, scope.actor.user_id, enrollment_id)
    return store.list_artifacts(
        session,
        scope.actor.user_id,
        enrollment_id,
        milestone_key=milestone_key,
        limit=limit,
        cursor=cursor,
    )


def get_project(
    scope: learning.StudentScope,
    *,
    enrollment_id: UUID,
    current_role_version_id: UUID | None = None,
) -> ProjectDetail:
    session = learning._require(scope)
    user = scope.actor.user_id
    enrollment = store.load_enrollment(session, user, enrollment_id)
    title, payload, c_state, g_state = store.load_project_content_meta(
        session, enrollment.version_id
    )
    artifacts = store.all_enrollment_artifacts(session, user, enrollment.id)
    progress = derive_milestone_progress(
        tuple((m.code, m.outcome) for m in payload.milestones),
        artifacts,
    )
    matches: bool | None = None
    if current_role_version_id is not None:
        require_uuid(current_role_version_id)
        role_skills = set(
            session.scalars(
                select(RoleRequirement.skill_id).where(
                    RoleRequirement.role_version_id == current_role_version_id
                )
            )
        )
        proj_skills = {sid for obj in payload.objectives for sid in obj.skill_ids}
        matches = bool(role_skills & proj_skills)
    basis: Literal["active", "reviewed_milestones_approved", "cancelled_by_student"]
    if enrollment.state == "active":
        basis = "active"
    elif enrollment.state == "completed":
        basis = "reviewed_milestones_approved"
    else:
        basis = "cancelled_by_student"
    return ProjectDetail(
        enrollment=enrollment,
        title=title,
        estimated_minutes=payload.estimated_minutes,
        difficulty=None,
        progress=progress,
        completion_basis=basis,
        artifacts=artifacts,
        historical_content_state=c_state,
        historical_graph_state=g_state,
        matches_current_role=matches,
    )


@contextmanager
def _reviewer_timeouts(session: Session) -> Iterator[None]:
    require_transaction(session)
    if session.in_nested_transaction():
        raise ProjectError("nested_transaction_unsupported")
    root = session.get_transaction()
    connection = session.connection()
    physical = connection.get_transaction()
    if session.scalar(text("SHOW transaction_isolation")) != "read committed":
        raise ProjectError("isolation_unsupported")
    previous = session.execute(
        text(
            "SELECT current_setting('lock_timeout'),current_setting('statement_timeout'),"
            "(SELECT setting::int FROM pg_settings WHERE name='lock_timeout'),"
            "(SELECT setting::int FROM pg_settings WHERE name='statement_timeout')"
        )
    ).one()
    for name, current, cap in (
        ("lock_timeout", previous[2], 1000),
        ("statement_timeout", previous[3], 3000),
    ):
        session.execute(
            text("SELECT set_config(:n,:v,true)"),
            {"n": name, "v": f"{min(current, cap) if current else cap}ms"},
        )
    try:
        yield
    except SQLAlchemyError:
        raise ProjectError("persistence_conflict") from None
    finally:
        if (
            session.get_transaction() is root
            and root is not None
            and root.is_active
            and not connection.closed
            and not connection.invalidated
            and connection.get_transaction() is physical
        ):
            driver = connection.connection.driver_connection
            if driver is not None and driver.info.transaction_status.name == "INTRANS":
                for name, value in zip(
                    ("lock_timeout", "statement_timeout"), previous[:2], strict=True
                ):
                    session.execute(
                        text("SELECT set_config(:n,:v,true)"), {"n": name, "v": value}
                    )


def review_project_artifact(
    session: Session,
    *,
    reviewer_id: UUID,
    artifact_id: UUID,
    expected_revision: int,
    expected_rubric_fingerprint: str,
    expected_content_fingerprint: str,
    met: bool,
    notes: str,
    key: str,
) -> ProjectArtifactRecord:
    """Internal synthetic single-shot rubric review; never emits mastery evidence."""
    require_uuid(reviewer_id)
    require_uuid(artifact_id)
    rev = require_revision(expected_revision)
    require_fingerprint(expected_rubric_fingerprint, "rubric_fingerprint_invalid")
    require_fingerprint(expected_content_fingerprint, "content_fingerprint_invalid")
    if type(met) is not bool:
        raise ProjectError("review_decision_invalid")
    clean_notes = validate_plain_text(
        notes, maximum=2000, code="review_notes_invalid", required=True
    )
    assert clean_notes is not None
    cmd_fp = canonical_fingerprint(
        {
            "action": "review_artifact",
            "artifact_id": str(artifact_id),
            "expected_revision": rev,
            "expected_rubric_fingerprint": expected_rubric_fingerprint,
            "expected_content_fingerprint": expected_content_fingerprint,
            "met": met,
            "notes": clean_notes,
        }
    )
    with _reviewer_timeouts(session):
        student_id, enrollment_id, _version_id = store.load_artifact_meta(
            session, artifact_id
        )
        if reviewer_id == student_id:
            raise ProjectError("reviewer_ineligible")
        # Canonical lock order: app_users (sorted) -> idempotency_keys ->
        # project_enrollments -> project_artifacts.
        session.execute(
            text(
                "SELECT id FROM lockin.app_users WHERE id = ANY(:ids) "
                "ORDER BY id FOR NO KEY UPDATE"
            ),
            {"ids": sorted([reviewer_id, student_id])},
        ).all()
        actor = load_synthetic_actor(session, reviewer_id)
        if actor.status is not AccountStatus.ACTIVE or not (
            {Role.REVIEWER, Role.ADMIN} & set(actor.roles)
        ):
            raise ProjectError("reviewer_ineligible")
        try:
            with store.command(session):
                operation = _begin(
                    session,
                    reviewer_id,
                    "project.artifact.review",
                    key,
                    artifact_id,
                    "review_artifact",
                    cmd_fp,
                )
                if operation.replay:
                    assert operation.result_ref is not None
                    existing = store.all_enrollment_artifacts(
                        session, student_id, enrollment_id
                    )
                    matched = next(
                        (a for a in existing if a.id == operation.result_ref), None
                    )
                    if matched is None:
                        raise ProjectError("artifact_not_found")
                    return ProjectArtifactRecord(
                        **{
                            **{
                                f: getattr(matched, f)
                                for f in matched.__dataclass_fields__
                            },
                            "replayed": True,
                        }
                    )
                reviewed = store.record_artifact_review(
                    session,
                    artifact_id=artifact_id,
                    student_id=student_id,
                    enrollment_id=enrollment_id,
                    reviewer_id=reviewer_id,
                    expected_revision=rev,
                    expected_rubric_fingerprint=expected_rubric_fingerprint,
                    expected_content_fingerprint=expected_content_fingerprint,
                    met=met,
                    notes=clean_notes,
                )
                ops.append_outbox_event(
                    session,
                    "project.artifact.reviewed",
                    SyntheticEvent(
                        schema_version=1, operation_id=reviewed.id, outcome="succeeded"
                    ),
                    user_id=student_id,
                    aggregate_id=reviewed.id,
                )
                ops.complete_idempotent_operation(session, operation, reviewed.id)
                return reviewed
        except ProjectError:
            raise
        except OperationsError as err:
            raise ProjectError(str(err)) from None
