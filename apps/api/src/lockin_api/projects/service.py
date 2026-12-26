"""FR-18: owner-scoped persistence primitives for projects; no hidden commits."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import cast, func, insert, select, text, tuple_, update
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, SessionTransactionOrigin

from lockin_api.catalog.content_payloads import ProjectPayload, validate_payload
from lockin_api.catalog.models import (
    ContentItem,
    ContentSkill,
    ContentVersion,
    GraphVersion,
)
from lockin_api.projects.contracts import (
    DEFAULT_PAGE_LIMIT,
    MAX_CANDIDATES,
    MAX_SUBMISSIONS_PER_ENROLLMENT,
    MAX_SUBMISSIONS_PER_MILESTONE,
    DeliverableMetadata,
    EnrollmentState,
    ProjectArtifactRecord,
    ProjectCandidate,
    ProjectEnrollmentRecord,
    ProjectError,
    ReviewState,
    build_review_payload,
    require_fingerprint,
    require_limit,
    require_milestone_key,
    require_revision,
    require_uuid,
)
from lockin_api.projects.models import ProjectArtifact, ProjectEnrollment


@contextmanager
def command(session: Session) -> Iterator[None]:
    """Require an active caller-owned transaction and isolate failures in a savepoint."""
    tx = session.get_transaction()
    if (
        tx is None
        or tx.origin is not SessionTransactionOrigin.BEGIN
        or not session.is_active
    ):
        raise ProjectError("explicit_transaction_required")
    try:
        with session.begin_nested():
            yield
    except ProjectError:
        raise
    except IntegrityError as exc:
        orig = str(getattr(exc, "orig", exc))
        if "uq_project_enrollments_active_item" in orig:
            raise ProjectError("active_project_exists") from None
        if "uq_project_enrollments_user_command" in orig:
            raise ProjectError("command_id_conflict") from None
        if "uq_project_artifacts_user_command" in orig:
            raise ProjectError("command_id_conflict") from None
        if "uq_project_artifacts_enrollment_milestone_ordinal" in orig:
            raise ProjectError("submission_ordinal_conflict") from None
        if "milestone already approved" in orig:
            raise ProjectError("milestone_already_approved") from None
        if "milestone_submission_limit" in orig:
            raise ProjectError("milestone_submission_limit") from None
        if "enrollment_submission_limit" in orig:
            raise ProjectError("enrollment_submission_limit") from None
        if "project milestones incomplete" in orig:
            raise ProjectError("project_milestones_incomplete") from None
        if "project content ineligible" in orig:
            raise ProjectError("project_content_ineligible") from None
        if (
            "project enrollment unavailable" in orig
            or "project enrollment inactive" in orig
        ):
            raise ProjectError("project_enrollment_inactive") from None
        if "project artifact review already recorded" in orig:
            raise ProjectError("artifact_already_reviewed") from None
        if "reviewer ineligible" in orig or "independent reviewer required" in orig:
            raise ProjectError("reviewer_ineligible") from None
        if "rubric fingerprint mismatch" in orig:
            raise ProjectError("rubric_fingerprint_mismatch") from None
        if "student ineligible" in orig:
            raise ProjectError("student_ineligible") from None
        if "project milestone invalid" in orig:
            raise ProjectError("milestone_invalid") from None
        if "object key owner mismatch" in orig:
            raise ProjectError("object_key_owner_mismatch") from None
        if (
            "career enrollment context mismatch" in orig
            or "role graph context mismatch" in orig
        ):
            raise ProjectError("context_mismatch") from None
        raise ProjectError("persistence_constraint_violation") from None
    except SQLAlchemyError:
        raise ProjectError("persistence_conflict") from None


def _enrollment_record(
    row: ProjectEnrollment, *, replayed: bool = False
) -> ProjectEnrollmentRecord:
    return ProjectEnrollmentRecord(
        id=row.id,
        user_id=row.user_id,
        version_id=row.version_id,
        content_item_id=row.content_item_id,
        content_fingerprint=row.content_fingerprint,
        content_review_revision=row.content_review_revision,
        career_enrollment_id=row.career_enrollment_id,
        role_version_id=row.role_version_id,
        graph_version_id=row.graph_version_id,
        rubric_fingerprint=row.rubric_fingerprint,
        state=row.state,  # type: ignore[arg-type]
        revision=row.revision,
        command_id=row.command_id,
        command_fingerprint=row.command_fingerprint,
        created_at=row.created_at,
        updated_at=row.updated_at,
        completed_at=row.completed_at,
        cancelled_at=row.cancelled_at,
        replayed=replayed,
    )


def _artifact_record(
    row: ProjectArtifact, *, replayed: bool = False
) -> ProjectArtifactRecord:
    verification = (
        "unverified_metadata"
        if row.review_state == "pending"
        else (
            "synthetic_rubric_approved"
            if row.review_state == "approved"
            else "synthetic_rubric_rejected"
        )
    )
    return ProjectArtifactRecord(
        id=row.id,
        enrollment_id=row.enrollment_id,
        user_id=row.user_id,
        version_id=row.version_id,
        milestone_key=row.milestone_key,
        submission_ordinal=row.submission_ordinal,
        object_key=row.object_key,
        external_url=row.external_url,
        deliverable_summary=row.deliverable_summary,
        content_fingerprint=row.content_fingerprint,
        submitted_at=row.submitted_at,
        review_state=row.review_state,  # type: ignore[arg-type]
        revision=row.revision,
        review=dict(row.review) if row.review is not None else None,
        rubric_fingerprint=row.rubric_fingerprint,
        reviewer_id=row.reviewer_id,
        reviewed_at=row.reviewed_at,
        command_id=row.command_id,
        command_fingerprint=row.command_fingerprint,
        verification_status=verification,  # type: ignore[arg-type]
        replayed=replayed,
    )


def content_pin(
    session: Session, version_id: UUID
) -> tuple[UUID, str, int, UUID, str | None, ProjectPayload, str, str]:
    """Read immutable project version metadata and DB-owned fingerprints."""
    row = session.execute(
        select(
            ContentVersion.item_id,
            ContentItem.kind,
            ContentVersion.title,
            ContentVersion.body,
            ContentVersion.state,
            ContentVersion.review_revision,
            ContentVersion.review_fingerprint,
            GraphVersion.id,
            GraphVersion.state,
        )
        .join(ContentItem, ContentItem.id == ContentVersion.item_id)
        .join(
            GraphVersion,
            GraphVersion.id == cast(ContentVersion.body["graph_id"].astext, PG_UUID),
        )
        .where(ContentVersion.id == version_id)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if row is None:
        raise ProjectError("project_content_missing")
    (
        item_id,
        kind,
        _title,
        body,
        state,
        review_revision,
        review_fp,
        graph_id,
        graph_state,
    ) = row
    if kind != "project":
        raise ProjectError("project_content_required")
    payload = validate_payload("project", body)
    assert isinstance(payload, ProjectPayload)
    digests = session.execute(
        text(
            "SELECT lockin.content_fingerprint(:id), lockin.rubric_fingerprint(:id), "
            "coalesce(lockin.learning_content_eligible(:id), false)"
        ),
        {"id": version_id},
    ).one()
    content_fp, rubric_fp, eligible = digests
    if not eligible or review_revision is None or review_fp != content_fp:
        raise ProjectError("project_content_ineligible")
    return (
        item_id,
        content_fp,
        int(review_revision),
        graph_id,
        rubric_fp,
        payload,
        state,
        graph_state,
    )


def load_project_content_meta(
    session: Session, version_id: UUID
) -> tuple[str, ProjectPayload, str, str]:
    """Read title, payload, content state and graph state for historical display."""
    row = session.execute(
        select(
            ContentItem.kind,
            ContentVersion.title,
            ContentVersion.body,
            ContentVersion.state,
            GraphVersion.state,
        )
        .join(ContentItem, ContentItem.id == ContentVersion.item_id)
        .join(
            GraphVersion,
            GraphVersion.id == cast(ContentVersion.body["graph_id"].astext, PG_UUID),
        )
        .where(ContentVersion.id == version_id)
    ).one_or_none()
    if row is None or row[0] != "project":
        raise ProjectError("project_content_missing")
    payload = validate_payload("project", row[2])
    assert isinstance(payload, ProjectPayload)
    return row[1], payload, row[3], row[4]


def discover_project_candidates(
    session: Session, *, candidate_version_ids: tuple[UUID, ...] | None = None
) -> tuple[ProjectCandidate, ...]:
    """Batch-load governed project candidates, skill mappings and eligibility."""
    stmt = (
        select(
            ContentVersion.id,
            ContentVersion.item_id,
            ContentVersion.title,
            ContentVersion.body,
            ContentVersion.state,
            GraphVersion.id,
            GraphVersion.state,
        )
        .join(ContentItem, ContentItem.id == ContentVersion.item_id)
        .join(
            GraphVersion,
            GraphVersion.id == cast(ContentVersion.body["graph_id"].astext, PG_UUID),
        )
        .where(ContentItem.kind == "project")
        .order_by(ContentVersion.id)
        .limit(MAX_CANDIDATES + 1)
    )
    if candidate_version_ids is not None:
        if len(candidate_version_ids) > MAX_CANDIDATES:
            raise ProjectError("candidate_catalog_limit")
        if not candidate_version_ids:
            return ()
        stmt = stmt.where(ContentVersion.id.in_(candidate_version_ids))
    rows = session.execute(stmt).all()
    if len(rows) > MAX_CANDIDATES:
        raise ProjectError("candidate_catalog_limit")
    if not rows:
        return ()
    version_ids = [row[0] for row in rows]
    skill_rows = session.execute(
        select(ContentSkill.content_version_id, ContentSkill.skill_id)
        .where(ContentSkill.content_version_id.in_(version_ids))
        .order_by(ContentSkill.content_version_id, ContentSkill.skill_id)
    ).all()
    mapped_by_version: dict[UUID, list[UUID]] = {}
    for vid, sid in skill_rows:
        mapped_by_version.setdefault(vid, []).append(sid)

    eligibility_rows = session.execute(
        text(
            "SELECT v.id, coalesce(lockin.learning_content_eligible(v.id), false), "
            "lockin.rubric_fingerprint(v.id) "
            "FROM lockin.content_versions v WHERE v.id = ANY(:ids)"
        ),
        {"ids": version_ids},
    ).all()
    elig_map: dict[UUID, tuple[bool, str | None]] = {
        row[0]: (bool(row[1]), row[2]) for row in eligibility_rows
    }

    candidates: list[ProjectCandidate] = []
    for vid, item_id, title, body, c_state, graph_id, g_state in rows:
        payload = validate_payload("project", body)
        assert isinstance(payload, ProjectPayload)
        obj_skills = tuple(
            sorted({sid for obj in payload.objectives for sid in obj.skill_ids})
        )
        eligible, rubric_fp = elig_map.get(vid, (False, None))
        candidates.append(
            ProjectCandidate(
                content_version_id=vid,
                content_item_id=item_id,
                title=title,
                graph_version_id=graph_id,
                estimated_minutes=payload.estimated_minutes,
                objective_skill_ids=obj_skills,
                mapped_skill_ids=tuple(mapped_by_version.get(vid, ())),
                prerequisite_skill_ids=tuple(
                    sorted(set(payload.prerequisite_skill_ids))
                ),
                milestone_codes=tuple(m.code for m in payload.milestones),
                rubric_fingerprint=rubric_fp,
                currently_eligible=eligible,
                content_state=c_state,
                graph_state=g_state,
            )
        )
    return tuple(candidates)


def prior_item_ids(session: Session, user_id: UUID) -> frozenset[UUID]:
    return frozenset(
        session.scalars(
            select(ProjectEnrollment.content_item_id)
            .where(ProjectEnrollment.user_id == user_id)
            .distinct()
        )
    )


def find_enrollment_by_command(
    session: Session, user_id: UUID, command_id: UUID
) -> ProjectEnrollmentRecord | None:
    row = session.scalar(
        select(ProjectEnrollment).where(
            ProjectEnrollment.user_id == user_id,
            ProjectEnrollment.command_id == command_id,
        )
    )
    return _enrollment_record(row, replayed=True) if row is not None else None


def find_artifact_by_command(
    session: Session, user_id: UUID, command_id: UUID
) -> ProjectArtifactRecord | None:
    row = session.scalar(
        select(ProjectArtifact).where(
            ProjectArtifact.user_id == user_id,
            ProjectArtifact.command_id == command_id,
        )
    )
    return _artifact_record(row, replayed=True) if row is not None else None


def load_enrollment_row(
    session: Session, user_id: UUID, enrollment_id: UUID, *, lock: bool = False
) -> ProjectEnrollment:
    require_uuid(user_id)
    require_uuid(enrollment_id)
    stmt = (
        select(ProjectEnrollment)
        .where(
            ProjectEnrollment.id == enrollment_id,
            ProjectEnrollment.user_id == user_id,
        )
        .execution_options(populate_existing=True)
    )
    if lock:
        session.execute(
            text(
                "SELECT id FROM lockin.project_enrollments "
                "WHERE id = :id AND user_id = :uid FOR NO KEY UPDATE"
            ),
            {"id": enrollment_id, "uid": user_id},
        )
    row = session.scalar(stmt)
    if row is None:
        raise ProjectError("project_not_found")
    return row


def load_enrollment(
    session: Session, user_id: UUID, enrollment_id: UUID, *, lock: bool = False
) -> ProjectEnrollmentRecord:
    return _enrollment_record(
        load_enrollment_row(session, user_id, enrollment_id, lock=lock)
    )


def list_enrollments(
    session: Session,
    user_id: UUID,
    *,
    state: EnrollmentState | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
    cursor: tuple[datetime, UUID] | None = None,
) -> tuple[tuple[ProjectEnrollmentRecord, ...], tuple[datetime, UUID] | None]:
    require_uuid(user_id)
    bounded = require_limit(limit)
    stmt = select(ProjectEnrollment).where(ProjectEnrollment.user_id == user_id)
    if state is not None:
        if state not in {"active", "completed", "cancelled"}:
            raise ProjectError("state_invalid")
        stmt = stmt.where(ProjectEnrollment.state == state)
    if cursor is not None:
        stmt = stmt.where(
            tuple_(ProjectEnrollment.created_at, ProjectEnrollment.id) > cursor
        )
    stmt = stmt.order_by(ProjectEnrollment.created_at, ProjectEnrollment.id).limit(
        bounded + 1
    )
    rows = list(session.scalars(stmt))
    has_more = len(rows) > bounded
    page = rows[:bounded]
    next_cursor = (page[-1].created_at, page[-1].id) if has_more and page else None
    return tuple(_enrollment_record(r) for r in page), next_cursor


def insert_enrollment(
    session: Session,
    *,
    user_id: UUID,
    version_id: UUID,
    content_item_id: UUID,
    content_fingerprint: str,
    content_review_revision: int,
    career_enrollment_id: UUID | None,
    role_version_id: UUID | None,
    graph_version_id: UUID,
    rubric_fingerprint: str | None,
    command_id: UUID,
    command_fingerprint: str,
) -> ProjectEnrollmentRecord:
    require_fingerprint(content_fingerprint, "content_fingerprint_invalid")
    require_fingerprint(command_fingerprint, "command_fingerprint_invalid")
    if rubric_fingerprint is not None:
        require_fingerprint(rubric_fingerprint, "rubric_fingerprint_invalid")
    with command(session):
        row = session.scalar(
            insert(ProjectEnrollment)
            .values(
                user_id=user_id,
                version_id=version_id,
                content_item_id=content_item_id,
                content_fingerprint=content_fingerprint,
                content_review_revision=content_review_revision,
                career_enrollment_id=career_enrollment_id,
                role_version_id=role_version_id,
                graph_version_id=graph_version_id,
                rubric_fingerprint=rubric_fingerprint,
                state="active",
                revision=1,
                command_id=command_id,
                command_fingerprint=command_fingerprint,
            )
            .returning(ProjectEnrollment)
        )
        assert row is not None
        return _enrollment_record(row)


def transition_enrollment(
    session: Session,
    *,
    user_id: UUID,
    enrollment_id: UUID,
    target_state: EnrollmentState,
    expected_revision: int,
) -> ProjectEnrollmentRecord:
    if target_state not in {"completed", "cancelled"}:
        raise ProjectError("transition_invalid")
    rev = require_revision(expected_revision)
    with command(session):
        current = load_enrollment_row(session, user_id, enrollment_id, lock=True)
        if current.state != "active":
            raise ProjectError("project_enrollment_inactive")
        if current.revision != rev:
            raise ProjectError("stale_revision")
        values: dict[str, Any] = {
            "state": target_state,
            "revision": rev + 1,
            "updated_at": func.clock_timestamp(),
        }
        if target_state == "completed":
            values["completed_at"] = func.clock_timestamp()
        else:
            values["cancelled_at"] = func.clock_timestamp()
        row = session.scalar(
            update(ProjectEnrollment)
            .where(
                ProjectEnrollment.id == enrollment_id,
                ProjectEnrollment.user_id == user_id,
                ProjectEnrollment.revision == rev,
                ProjectEnrollment.state == "active",
            )
            .values(**values)
            .returning(ProjectEnrollment)
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise ProjectError("stale_revision")
        return _enrollment_record(row)


def insert_artifact(
    session: Session,
    *,
    enrollment: ProjectEnrollmentRecord,
    milestone_key: str,
    deliverable: DeliverableMetadata,
    command_id: UUID,
    command_fingerprint: str,
) -> ProjectArtifactRecord:
    require_milestone_key(milestone_key)
    require_fingerprint(command_fingerprint, "command_fingerprint_invalid")
    validated = deliverable.validated(enrollment.user_id, enrollment.id, milestone_key)
    with command(session):
        locked = load_enrollment_row(
            session, enrollment.user_id, enrollment.id, lock=True
        )
        if locked.state != "active":
            raise ProjectError("project_enrollment_inactive")
        # The enrollment lock serializes both counts, including across milestones.
        same_milestone = ProjectArtifact.milestone_key == milestone_key
        total, milestone_total, last_ordinal = session.execute(
            select(
                func.count(),
                func.count().filter(same_milestone),
                func.max(ProjectArtifact.submission_ordinal).filter(same_milestone),
            ).where(ProjectArtifact.enrollment_id == locked.id)
        ).one()
        if milestone_total >= MAX_SUBMISSIONS_PER_MILESTONE:
            raise ProjectError("milestone_submission_limit")
        if total >= MAX_SUBMISSIONS_PER_ENROLLMENT:
            raise ProjectError("enrollment_submission_limit")
        next_ord = (last_ordinal or 0) + 1
        row = session.scalar(
            insert(ProjectArtifact)
            .values(
                enrollment_id=locked.id,
                user_id=locked.user_id,
                version_id=locked.version_id,
                milestone_key=milestone_key,
                submission_ordinal=next_ord,
                object_key=validated.object_key,
                external_url=validated.external_url,
                deliverable_summary=validated.deliverable_summary,
                content_fingerprint=locked.content_fingerprint,
                review_state="pending",
                revision=1,
                command_id=command_id,
                command_fingerprint=command_fingerprint,
            )
            .returning(ProjectArtifact)
        )
        assert row is not None
        return _artifact_record(row)


def load_artifact_meta(session: Session, artifact_id: UUID) -> tuple[UUID, UUID, UUID]:
    """Unlocked discovery of (user_id, enrollment_id, version_id) for lock ordering."""
    require_uuid(artifact_id)
    row = session.execute(
        select(
            ProjectArtifact.user_id,
            ProjectArtifact.enrollment_id,
            ProjectArtifact.version_id,
        ).where(ProjectArtifact.id == artifact_id)
    ).one_or_none()
    if row is None:
        raise ProjectError("artifact_not_found")
    return row[0], row[1], row[2]


def list_artifacts(
    session: Session,
    user_id: UUID,
    enrollment_id: UUID,
    *,
    milestone_key: str | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
    cursor: tuple[datetime, UUID] | None = None,
) -> tuple[tuple[ProjectArtifactRecord, ...], tuple[datetime, UUID] | None]:
    require_uuid(user_id)
    require_uuid(enrollment_id)
    bounded = require_limit(limit)
    stmt = select(ProjectArtifact).where(
        ProjectArtifact.user_id == user_id,
        ProjectArtifact.enrollment_id == enrollment_id,
    )
    if milestone_key is not None:
        require_milestone_key(milestone_key)
        stmt = stmt.where(ProjectArtifact.milestone_key == milestone_key)
    if cursor is not None:
        stmt = stmt.where(
            tuple_(ProjectArtifact.submitted_at, ProjectArtifact.id) > cursor
        )
    stmt = stmt.order_by(ProjectArtifact.submitted_at, ProjectArtifact.id).limit(
        bounded + 1
    )
    rows = list(session.scalars(stmt))
    has_more = len(rows) > bounded
    page = rows[:bounded]
    next_cursor = (page[-1].submitted_at, page[-1].id) if has_more and page else None
    return tuple(_artifact_record(r) for r in page), next_cursor


def all_enrollment_artifacts(
    session: Session, user_id: UUID, enrollment_id: UUID
) -> tuple[ProjectArtifactRecord, ...]:
    """Load artifacts for one owned enrollment in canonical chronological order."""
    rows = session.scalars(
        select(ProjectArtifact)
        .where(
            ProjectArtifact.user_id == user_id,
            ProjectArtifact.enrollment_id == enrollment_id,
        )
        .order_by(ProjectArtifact.submitted_at, ProjectArtifact.id)
    ).all()
    return tuple(_artifact_record(r) for r in rows)


def record_artifact_review(
    session: Session,
    *,
    artifact_id: UUID,
    student_id: UUID,
    enrollment_id: UUID,
    reviewer_id: UUID,
    expected_revision: int,
    expected_rubric_fingerprint: str,
    expected_content_fingerprint: str,
    met: bool,
    notes: str,
) -> ProjectArtifactRecord:
    rev = require_revision(expected_revision)
    if rev != 1:
        raise ProjectError("stale_revision")
    require_fingerprint(expected_rubric_fingerprint, "rubric_fingerprint_invalid")
    require_fingerprint(expected_content_fingerprint, "content_fingerprint_invalid")
    if reviewer_id == student_id:
        raise ProjectError("reviewer_ineligible")
    with command(session):
        parent = load_enrollment_row(session, student_id, enrollment_id, lock=True)
        if parent.state != "active":
            raise ProjectError("project_enrollment_inactive")
        session.execute(
            text(
                "SELECT id FROM lockin.project_artifacts WHERE id = :id FOR NO KEY UPDATE"
            ),
            {"id": artifact_id},
        )
        row = session.scalar(
            select(ProjectArtifact)
            .where(ProjectArtifact.id == artifact_id)
            .execution_options(populate_existing=True)
        )
        if (
            row is None
            or row.user_id != student_id
            or row.enrollment_id != enrollment_id
        ):
            raise ProjectError("artifact_changed")
        if row.review_state != "pending" or row.revision != rev:
            raise ProjectError("artifact_already_reviewed")
        if row.content_fingerprint != expected_content_fingerprint:
            raise ProjectError("content_fingerprint_mismatch")
        current_rubric = session.scalar(
            text("SELECT lockin.rubric_fingerprint(:vid)"), {"vid": row.version_id}
        )
        if (
            current_rubric is None
            or current_rubric != expected_rubric_fingerprint
            or parent.rubric_fingerprint != expected_rubric_fingerprint
        ):
            raise ProjectError("rubric_fingerprint_mismatch")
        review_body = build_review_payload(
            artifact_id=row.id,
            reviewer_id=reviewer_id,
            milestone_key=row.milestone_key,
            rubric_fingerprint=expected_rubric_fingerprint,
            content_fingerprint=row.content_fingerprint,
            met=met,
            notes=notes,
        )
        target_state: ReviewState = "approved" if met else "rejected"
        updated = session.scalar(
            update(ProjectArtifact)
            .where(
                ProjectArtifact.id == artifact_id,
                ProjectArtifact.review_state == "pending",
                ProjectArtifact.revision == rev,
            )
            .values(
                review_state=target_state,
                revision=2,
                review=review_body,
                rubric_fingerprint=expected_rubric_fingerprint,
                reviewer_id=reviewer_id,
                reviewed_at=func.clock_timestamp(),
            )
            .returning(ProjectArtifact)
            .execution_options(populate_existing=True)
        )
        if updated is None:
            raise ProjectError("artifact_already_reviewed")
        return _artifact_record(updated)
