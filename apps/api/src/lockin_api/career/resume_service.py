"""FR-23: career-owned persistence primitives for versioned resume drafts."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import func, insert, select, text, tuple_, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, SessionTransactionOrigin

from lockin_api.career.resume_contracts import (
    ALGORITHM_VERSION,
    DEFAULT_PAGE_LIMIT,
    TEMPLATE_ID,
    ResumeDraftRecord,
    ResumeError,
    ResumeState,
    require_limit,
    require_revision,
    require_title,
    require_uuid,
    validate_and_fingerprint_body,
)
from lockin_api.career.resume_models import ResumeDraft


@contextmanager
def command(session: Session) -> Iterator[None]:
    tx = session.get_transaction()
    if (
        tx is None
        or tx.origin is not SessionTransactionOrigin.BEGIN
        or not session.is_active
    ):
        raise ResumeError("explicit_transaction_required")
    try:
        with session.begin_nested():
            yield
    except ResumeError:
        raise
    except IntegrityError as exc:
        orig = str(getattr(exc, "orig", exc))
        if "uq_resume_drafts_user_command" in orig:
            raise ResumeError("command_id_conflict") from None
        if (
            "uq_resume_drafts_lineage_version" in orig
            or "resume version invalid" in orig
        ):
            raise ResumeError("resume_version_conflict") from None
        if "resume lineage invalid" in orig:
            raise ResumeError("resume_lineage_invalid") from None
        if (
            "resume body or fingerprint invalid" in orig
            or "ck_resume_drafts_body_bounded" in orig
        ):
            raise ResumeError("resume_body_limit") from None
        if "resume transition invalid" in orig:
            raise ResumeError("resume_finalized") from None
        if "resume finalize requires unchanged body" in orig:
            raise ResumeError("resume_finalize_body_changed") from None
        if "resume role graph mismatch" in orig:
            raise ResumeError("context_mismatch") from None
        if "student ineligible" in orig:
            raise ResumeError("student_ineligible") from None
        raise ResumeError("persistence_constraint_violation") from None
    except SQLAlchemyError:
        raise ResumeError("persistence_conflict") from None


def _record(row: ResumeDraft, *, replayed: bool = False) -> ResumeDraftRecord:
    return ResumeDraftRecord(
        id=row.id,
        user_id=row.user_id,
        lineage_id=row.lineage_id,
        version=row.version,
        state=row.state,  # type: ignore[arg-type]
        title=row.title,
        role_version_id=row.role_version_id,
        graph_version_id=row.graph_version_id,
        model_id=row.model_id,
        template_id=row.template_id,
        algorithm_version=row.algorithm_version,
        body=dict(row.body),
        body_fingerprint=row.body_fingerprint,
        revision=row.revision,
        command_id=row.command_id,
        command_fingerprint=row.command_fingerprint,
        created_at=row.created_at,
        updated_at=row.updated_at,
        finalized_at=row.finalized_at,
        replayed=replayed,
    )


def find_by_command(
    session: Session, user_id: UUID, command_id: UUID
) -> ResumeDraftRecord | None:
    row = session.scalar(
        select(ResumeDraft).where(
            ResumeDraft.user_id == user_id, ResumeDraft.command_id == command_id
        )
    )
    return _record(row, replayed=True) if row is not None else None


def load_resume_row(
    session: Session, user_id: UUID, resume_id: UUID, *, lock: bool = False
) -> ResumeDraft:
    require_uuid(user_id)
    require_uuid(resume_id)
    if lock:
        session.execute(
            text(
                "SELECT id FROM lockin.resume_drafts "
                "WHERE id = :id AND user_id = :uid FOR NO KEY UPDATE"
            ),
            {"id": resume_id, "uid": user_id},
        )
    row = session.scalar(
        select(ResumeDraft)
        .where(ResumeDraft.id == resume_id, ResumeDraft.user_id == user_id)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise ResumeError("resume_not_found")
    return row


def load_resume(
    session: Session, user_id: UUID, resume_id: UUID, *, lock: bool = False
) -> ResumeDraftRecord:
    return _record(load_resume_row(session, user_id, resume_id, lock=lock))


def list_resumes(
    session: Session,
    user_id: UUID,
    *,
    lineage_id: UUID | None = None,
    state: ResumeState | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
    cursor: tuple[datetime, UUID] | None = None,
) -> tuple[tuple[ResumeDraftRecord, ...], tuple[datetime, UUID] | None]:
    require_uuid(user_id)
    bounded = require_limit(limit)
    stmt = select(ResumeDraft).where(ResumeDraft.user_id == user_id)
    if lineage_id is not None:
        require_uuid(lineage_id)
        stmt = stmt.where(ResumeDraft.lineage_id == lineage_id)
    if state is not None:
        if state not in {"draft", "finalized"}:
            raise ResumeError("state_invalid")
        stmt = stmt.where(ResumeDraft.state == state)
    if cursor is not None:
        stmt = stmt.where(tuple_(ResumeDraft.updated_at, ResumeDraft.id) > cursor)
    stmt = stmt.order_by(ResumeDraft.updated_at, ResumeDraft.id).limit(bounded + 1)
    rows = list(session.scalars(stmt))
    has_more = len(rows) > bounded
    page = rows[:bounded]
    next_cursor = (page[-1].updated_at, page[-1].id) if has_more and page else None
    return tuple(_record(r) for r in page), next_cursor


def insert_resume(
    session: Session,
    *,
    user_id: UUID,
    lineage_id: UUID | None,
    title: str,
    role_version_id: UUID | None,
    graph_version_id: UUID | None,
    model_id: UUID | None,
    body: dict[str, object],
    command_id: UUID,
    command_fingerprint: str,
) -> ResumeDraftRecord:
    clean_title = require_title(title)
    dumped, body_fp, _ = validate_and_fingerprint_body(body)
    with command(session):
        session.execute(
            text("SELECT id FROM lockin.app_users WHERE id = :id FOR NO KEY UPDATE"),
            {"id": user_id},
        )
        if lineage_id is None:
            new_id = uuid4()
            actual_lineage = new_id
            next_version = 1
        else:
            require_uuid(lineage_id)
            root = session.scalar(
                select(ResumeDraft).where(
                    ResumeDraft.id == lineage_id,
                    ResumeDraft.user_id == user_id,
                    ResumeDraft.version == 1,
                )
            )
            if root is None:
                raise ResumeError("resume_lineage_invalid")
            new_id = uuid4()
            actual_lineage = lineage_id
            next_version = (
                int(
                    session.scalar(
                        select(func.max(ResumeDraft.version)).where(
                            ResumeDraft.lineage_id == lineage_id
                        )
                    )
                    or 0
                )
                + 1
            )
        row = session.scalar(
            insert(ResumeDraft)
            .values(
                id=new_id,
                user_id=user_id,
                lineage_id=actual_lineage,
                version=next_version,
                state="draft",
                title=clean_title,
                role_version_id=role_version_id,
                graph_version_id=graph_version_id,
                model_id=model_id,
                template_id=TEMPLATE_ID,
                algorithm_version=ALGORITHM_VERSION,
                body=dumped,
                body_fingerprint=body_fp,
                revision=1,
                command_id=command_id,
                command_fingerprint=command_fingerprint,
            )
            .returning(ResumeDraft)
        )
        assert row is not None
        return _record(row)


def update_draft(
    session: Session,
    *,
    user_id: UUID,
    resume_id: UUID,
    expected_revision: int,
    title: str,
    body: dict[str, object],
) -> ResumeDraftRecord:
    rev = require_revision(expected_revision)
    clean_title = require_title(title)
    dumped, body_fp, _ = validate_and_fingerprint_body(body)
    with command(session):
        current = load_resume_row(session, user_id, resume_id, lock=True)
        if current.state != "draft":
            raise ResumeError("resume_finalized")
        if current.revision != rev:
            raise ResumeError("stale_revision")
        row = session.scalar(
            update(ResumeDraft)
            .where(
                ResumeDraft.id == resume_id,
                ResumeDraft.user_id == user_id,
                ResumeDraft.revision == rev,
                ResumeDraft.state == "draft",
            )
            .values(
                title=clean_title,
                body=dumped,
                body_fingerprint=body_fp,
                revision=rev + 1,
                updated_at=func.clock_timestamp(),
            )
            .returning(ResumeDraft)
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise ResumeError("stale_revision")
        return _record(row)


def finalize_resume(
    session: Session,
    *,
    user_id: UUID,
    resume_id: UUID,
    expected_revision: int,
) -> ResumeDraftRecord:
    rev = require_revision(expected_revision)
    with command(session):
        current = load_resume_row(session, user_id, resume_id, lock=True)
        if current.state != "draft":
            raise ResumeError("resume_finalized")
        if current.revision != rev:
            raise ResumeError("stale_revision")
        validate_and_fingerprint_body(current.body)
        row = session.scalar(
            update(ResumeDraft)
            .where(
                ResumeDraft.id == resume_id,
                ResumeDraft.user_id == user_id,
                ResumeDraft.revision == rev,
                ResumeDraft.state == "draft",
            )
            .values(
                state="finalized",
                revision=rev + 1,
                updated_at=func.clock_timestamp(),
                finalized_at=func.clock_timestamp(),
            )
            .returning(ResumeDraft)
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise ResumeError("stale_revision")
        return _record(row)
