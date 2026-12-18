"""Coding-owned code run metadata boundary; sandbox execution deferred."""

from __future__ import annotations

from typing import NoReturn
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from lockin_api.coding.models import CodeRun
from lockin_api.learning.assessment_contracts import (
    MAX_ATTEMPT_REVISION,
    AssessmentError,
    CodeRunRecord,
    validate_source_metadata,
)


def _owned_run(
    session: Session, user_id: UUID, run_id: UUID, *, lock: bool = False
) -> CodeRun:
    query = (
        select(CodeRun)
        .where(CodeRun.id == run_id, CodeRun.user_id == user_id)
        .execution_options(populate_existing=True)
    )
    row = session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise AssessmentError("code_run_not_found")
    return row


def _create_run_request(
    session: Session,
    user_id: UUID,
    version_id: UUID,
    *,
    mode: str,
    language: str,
    source_key: str,
    source_sha256: str,
    source_bytes: int,
    content_fingerprint: str,
    attempt_id: UUID | None = None,
) -> CodeRun:
    validate_source_metadata(
        language=language,
        mode=mode,
        source_key=source_key,
        source_sha256=source_sha256,
        source_bytes=source_bytes,
    )
    if mode == "submit" and attempt_id is None:
        raise AssessmentError("submit_run_requires_attempt")
    if mode != "submit" and attempt_id is not None:
        raise AssessmentError("non_submit_run_forbids_attempt")
    try:
        run_id = session.scalar(
            insert(CodeRun)
            .values(
                user_id=user_id,
                version_id=version_id,
                attempt_id=attempt_id,
                mode=mode,
                language=language,
                source_key=source_key,
                source_sha256=source_sha256,
                source_bytes=source_bytes,
                content_fingerprint=content_fingerprint,
                state="queued",
                revision=1,
            )
            .returning(CodeRun.id)
        )
    except IntegrityError:
        raise AssessmentError("code_run_conflict") from None
    assert run_id is not None
    return _owned_run(session, user_id, run_id)


def _cancel_run(session: Session, row: CodeRun, *, expected_revision: int) -> CodeRun:
    if row.state not in {"queued", "running"}:
        raise AssessmentError("code_run_not_cancellable")
    if type(expected_revision) is not int or expected_revision != row.revision:
        raise AssessmentError("stale_revision")
    if row.revision >= MAX_ATTEMPT_REVISION:
        raise AssessmentError("revision_exhausted")
    updated_id = session.scalar(
        update(CodeRun)
        .where(
            CodeRun.id == row.id,
            CodeRun.user_id == row.user_id,
            CodeRun.revision == expected_revision,
            CodeRun.state.in_(("queued", "running")),
        )
        .values(
            state="cancelled",
            revision=expected_revision + 1,
            verdict="cancelled_by_student",
            completed_at=func.clock_timestamp(),
            updated_at=func.clock_timestamp(),
        )
        .returning(CodeRun.id)
    )
    if updated_id is None:
        raise AssessmentError("stale_revision")
    return _owned_run(session, row.user_id, row.id)


def _run_view(row: CodeRun, *, replayed: bool = False) -> CodeRunRecord:
    return CodeRunRecord(
        id=row.id,
        user_id=row.user_id,
        version_id=row.version_id,
        attempt_id=row.attempt_id,
        job_id=row.job_id,
        mode=row.mode,
        language=row.language,
        source_key=row.source_key,
        source_sha256=row.source_sha256,
        source_bytes=row.source_bytes,
        content_fingerprint=row.content_fingerprint,
        state=row.state,
        revision=row.revision,
        verdict=row.verdict,
        public_result=dict(row.public_result)
        if row.public_result is not None
        else None,
        execution_available=False,
        created_at=row.created_at,
        updated_at=row.updated_at,
        completed_at=row.completed_at,
        replayed=replayed,
    )


def assert_execution_unsupported() -> NoReturn:
    """Deferred DEC-007 sandbox boundary: never execute untrusted code locally."""
    raise AssessmentError("code_execution_unavailable")
