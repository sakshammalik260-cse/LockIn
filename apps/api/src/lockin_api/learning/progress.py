"""FR-05/06/09: private progress primitives, with no enrollment dependency."""

from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.orm import Session

from lockin_api.catalog.content_payloads import (
    AssessmentPayload,
    Envelope,
    InterviewPayload,
    LessonPayload,
    PaperPayload,
    ProjectPayload,
    VideoPayload,
    VisualizerPayload,
)
from lockin_api.learning.models import LessonProgress
from lockin_api.learning.progress_contracts import (
    MAX_REVISION,
    ActivityState,
    Interval,
    LearningError,
    ProgressRecord,
    VideoState,
    decode_state,
    encode_state,
    update_video,
)


def resume_limit(body: Envelope) -> int:
    if isinstance(body, LessonPayload):
        return len(body.worked_examples)
    if isinstance(body, AssessmentPayload):
        return len(body.examples)
    if isinstance(body, VisualizerPayload):
        return len(body.configuration.values)
    if isinstance(body, PaperPayload):
        return len(body.sections)
    if isinstance(body, ProjectPayload):
        return len(body.milestones)
    if isinstance(body, InterviewPayload):
        return len(body.question_refs)
    return 0


def _owned(
    session: Session, user_id: UUID, version_id: UUID, *, lock: bool = False
) -> LessonProgress | None:
    query = (
        select(LessonProgress)
        .where(
            LessonProgress.user_id == user_id, LessonProgress.version_id == version_id
        )
        .execution_options(populate_existing=True)
    )
    return session.scalar(query.with_for_update() if lock else query)


def _view(
    row: LessonProgress, *, eligible: bool, replayed: bool = False
) -> ProgressRecord:
    state = decode_state(row.progress_state)
    return ProgressRecord(
        row.version_id,
        state.kind,
        "completed" if row.status == "completed" else "in_progress",
        row.revision,
        state,
        row.first_activity_at,
        row.updated_at,
        row.completed_at,
        row.activity_count,
        eligible,
        replayed,
    )


def _apply(
    session: Session,
    user_id: UUID,
    version_id: UUID,
    kind: str,
    body: Envelope,
    action: str,
    expected_revision: int,
    *,
    marker: int | None = None,
    duration_ms: int | None = None,
    position_ms: int | None = None,
    intervals: tuple[Interval, ...] = (),
) -> tuple[ProgressRecord, bool]:
    row = _owned(session, user_id, version_id, lock=True)
    actual = row.revision if row else 0
    if type(expected_revision) is not int or expected_revision != actual:
        raise LearningError("stale_revision")
    if actual >= MAX_REVISION or (row and row.activity_count >= MAX_REVISION):
        raise LearningError("revision_exhausted")
    state = (
        decode_state(row.progress_state)
        if row
        else (
            VideoState(
                schema_version=1, kind="video", duration_ms=body.duration_seconds * 1000
            )
            if isinstance(body, VideoPayload)
            else ActivityState.model_validate({"schema_version": 1, "kind": kind})
        )
    )
    if action == "video":
        if (
            not isinstance(state, VideoState)
            or duration_ms is None
            or position_ms is None
        ):
            raise LearningError("video_required")
        state = update_video(
            state, duration_ms=duration_ms, position_ms=position_ms, intervals=intervals
        )
    elif action == "update":
        if (
            not isinstance(state, ActivityState)
            or type(marker) is not int
            or not 0 <= marker <= resume_limit(body)
        ):
            raise LearningError("resume_marker_invalid")
        state = ActivityState(schema_version=1, kind=state.kind, resume_marker=marker)
    elif action not in {"start", "complete"}:
        raise LearningError("activity_action_invalid")
    if (
        action == "complete"
        and isinstance(state, VideoState)
        and state.watched_ms != state.duration_ms
    ):
        raise LearningError("video_coverage_incomplete")
    first_completion = action == "complete" and (
        row is None or row.status != "completed"
    )
    status = (
        "completed"
        if action == "complete" or (row and row.status == "completed")
        else "started"
    )
    encoded = encode_state(state)
    if row is None:
        session.execute(
            insert(LessonProgress).values(
                user_id=user_id,
                version_id=version_id,
                status=status,
                progress_state=encoded,
                completed_at=func.clock_timestamp() if status == "completed" else None,
            )
        )
    else:
        session.execute(
            update(LessonProgress)
            .where(
                LessonProgress.user_id == user_id,
                LessonProgress.version_id == version_id,
                LessonProgress.revision == actual,
            )
            .values(
                status=status,
                revision=actual + 1,
                progress_state=encoded,
                activity_count=row.activity_count + 1,
                completed_at=(row.completed_at or func.clock_timestamp())
                if status == "completed"
                else None,
                updated_at=func.clock_timestamp(),
            )
        )
    saved = _owned(session, user_id, version_id)
    assert saved is not None
    return _view(saved, eligible=True), first_completion
