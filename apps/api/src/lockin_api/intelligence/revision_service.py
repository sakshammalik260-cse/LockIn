"""FR-14/15: bounded revision owner ports, caller transactions, no operations imports."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import func, insert, select, text, tuple_, update
from sqlalchemy.orm import Session

from lockin_api.catalog.models import Skill
from lockin_api.intelligence import service as mastery
from lockin_api.intelligence.contracts import MasteryError, canonical, fingerprint
from lockin_api.intelligence.models import EvidenceEvent
from lockin_api.intelligence.revision_contracts import (
    ALGORITHM,
    CONFIG,
    CONFIG_FINGERPRINT,
    FILTERS,
    MAX_HISTORY,
    REPORT_ALGORITHM,
    REPORT_CONFIG,
    HistoryPage,
    QueueCursor,
    QueueItem,
    QueuePage,
    Report,
    RevisionError,
    Schedule,
    Transition,
    TransitionResult,
    calculate_next_review,
    identifier,
    initialize,
    instant,
    integer,
    stamp,
    week_window,
    zone,
)
from lockin_api.intelligence.revision_models import (
    RevisionHistory,
    RevisionState,
    WeeklyReport,
)


@contextmanager
def command(session: Session, user: UUID) -> Iterator[None]:
    identifier(user)
    try:
        with mastery.command(session, user):
            yield
    except MasteryError as exc:
        context = exc.__context__
        original = getattr(context, "orig", None)
        primary = getattr(getattr(original, "diag", None), "message_primary", None)
        messages = {
            "revision predecessor invalid": "history_predecessor_invalid",
            "revision result invalid": "history_result_invalid",
            "revision command fingerprint invalid": "command_fingerprint_invalid",
            "reschedule due invalid": "due_not_future",
            "revision CAS invalid": "stale_revision",
            "revision evidence ineligible": "evidence_ineligible",
            "weekly report source snapshot invalid": "report_sources_invalid",
            "weekly report configuration/window invalid": "report_window_invalid",
        }
        if primary in messages:
            raise RevisionError(messages[primary]) from None
        raise RevisionError(exc.code) from None


def clock(session: Session) -> datetime:
    value = session.scalar(select(func.clock_timestamp()))
    assert value is not None
    return instant(value)


def _schedule(row: RevisionState) -> Schedule:
    return Schedule(**{n: getattr(row, n) for n in Schedule.__dataclass_fields__})


def _owned(session: Session, user: UUID, skill: UUID) -> Schedule | None:
    identifier(skill)
    row = session.get(RevisionState, (user, skill), populate_existing=True)
    return _schedule(row) if row else None


def _transition(row: RevisionHistory) -> Transition:
    return Transition(
        row.id,
        row.user_id,
        row.skill_id,
        row.command_id,
        row.kind,
        row.effective_at,
        row.recorded_at,
        row.evidence_event_id,
        row.correct,
        Schedule.decode(row.previous_state) if row.previous_state else None,
        Schedule.decode(row.resulting_state),
    )


def schedule_request(
    user: UUID,
    skill: UUID,
    command_id: UUID,
    action: str,
    expected_revision: int,
    evidence_id: UUID | None,
    new_due_at: datetime | None,
) -> dict:
    for v in (user, skill, command_id):
        identifier(v)
    integer(expected_revision)
    if evidence_id is not None:
        identifier(evidence_id)
    if action not in {"initialize", "review", "reschedule"} or (
        action == "reschedule"
    ) != (evidence_id is None):
        raise RevisionError("command_invalid")
    if (action == "reschedule") != (new_due_at is not None):
        raise RevisionError("command_invalid")
    return {
        "namespace": "revision.schedule.v1",
        "user_id": str(user),
        "skill_id": str(skill),
        "command_id": str(command_id),
        "action": action,
        "expected_revision": expected_revision,
        "evidence_id": str(evidence_id) if evidence_id else None,
        "new_due_at": stamp(new_due_at) if new_due_at else None,
        "configuration_fingerprint": CONFIG_FINGERPRINT,
    }


def existing_transition(
    session: Session, user: UUID, request: dict
) -> TransitionResult | None:
    row = session.scalar(
        select(RevisionHistory).where(
            RevisionHistory.user_id == user,
            RevisionHistory.command_id == UUID(request["command_id"]),
        )
    )
    if row is None:
        return None
    if row.command_fingerprint != fingerprint(request):
        raise RevisionError("idempotency_conflict")
    return TransitionResult(
        _transition(row), _owned(session, user, row.skill_id), replayed=True
    )


def _latest(session: Session, user: UUID, skill: UUID) -> RevisionHistory | None:
    return session.scalar(
        select(RevisionHistory)
        .where(RevisionHistory.user_id == user, RevisionHistory.skill_id == skill)
        .order_by(RevisionHistory.revision.desc())
        .limit(1)
    )


def _config_values() -> dict:
    return {
        "algorithm_version": ALGORITHM,
        "configuration_schema_version": 1,
        "configuration": CONFIG.encode(),
        "configuration_fingerprint": CONFIG_FINGERPRINT,
    }


def _persist(
    session: Session,
    user: UUID,
    skill: UUID,
    request: dict,
    previous: Schedule | None,
    result: Schedule,
    effective: datetime,
    correct: bool | None,
) -> TransitionResult:
    values = {
        n: getattr(result, n) for n in Schedule.__dataclass_fields__
    } | _config_values()
    if previous is None:
        session.execute(
            insert(RevisionState).values(user_id=user, skill_id=skill, **values)
        )
    else:
        changed = session.scalar(
            update(RevisionState)
            .where(
                RevisionState.user_id == user,
                RevisionState.skill_id == skill,
                RevisionState.revision == previous.revision,
            )
            .values(**values)
            .returning(RevisionState.user_id)
        )
        if changed is None:
            raise RevisionError("stale_revision")
    row = session.scalars(
        insert(RevisionHistory)
        .values(
            user_id=user,
            skill_id=skill,
            revision=result.revision,
            command_id=UUID(request["command_id"]),
            command_fingerprint=fingerprint(request),
            kind=request["action"],
            evidence_event_id=UUID(request["evidence_id"])
            if request["evidence_id"]
            else None,
            correct=correct,
            effective_at=effective,
            previous_state=previous.encode() if previous else None,
            resulting_state=result.encode(),
            **_config_values(),
        )
        .returning(RevisionHistory)
    ).one()
    return TransitionResult(_transition(row), result)


def apply_transition(session: Session, user: UUID, request: dict) -> TransitionResult:
    """Internal owner port. Application owns account scope, operations and outer savepoint."""
    with command(session, user):
        replay = existing_transition(session, user, request)
        if replay:
            return replay
        skill = UUID(request["skill_id"])
        previous = _owned(session, user, skill)
        expected = request["expected_revision"]
        if (previous.revision if previous else 0) != expected:
            raise RevisionError("stale_revision")
        if expected >= MAX_HISTORY:
            raise RevisionError("history_limit")
        now = clock(session)
        action = request["action"]
        latest = _latest(session, user, skill)
        if action == "reschedule":
            if previous is None:
                raise RevisionError("unscheduled")
            due = instant(datetime.fromisoformat(request["new_due_at"]))
            if due <= now:
                raise RevisionError("due_not_future")
            if due == previous.due_at:
                raise RevisionError("unchanged_due_at")
            result = replace(previous, due_at=due, revision=previous.revision + 1)
            return _persist(session, user, skill, request, previous, result, now, None)
        event_id = UUID(request["evidence_id"])
        row = session.scalar(
            select(EvidenceEvent).where(
                EvidenceEvent.id == event_id, EvidenceEvent.user_id == user
            )
        )
        if row is None:
            return TransitionResult(None, previous, "evidence_unavailable")
        ev = mastery._evidence(row)
        if ev.skill_id != skill:
            raise RevisionError("source_skill_mismatch")
        if (
            not ev.independent
            or ev.provenance.assessment_mode != "independent"
            or ev.provenance.hints_used != 0
            or ev.question_id != "main"
        ):
            return TransitionResult(
                None, previous, ev.exclusion_reason or "unsupported_source"
            )
        if instant(ev.occurred_at) > now:
            raise RevisionError("future_observation")
        if session.scalar(
            select(RevisionHistory.id)
            .where(RevisionHistory.evidence_event_id == ev.id)
            .limit(1)
        ):
            raise RevisionError("evidence_consumed")
        if action == "initialize":
            if previous is not None:
                raise RevisionError("already_initialized")
            result = initialize(ev.id, ev.occurred_at)
            return _persist(
                session, user, skill, request, None, result, ev.occurred_at, None
            )
        if previous is None or latest is None:
            raise RevisionError("unscheduled")
        try:
            result = calculate_next_review(
                previous,
                ev.correct,
                ev.occurred_at,
                ev.id,
                latest_effective_at=latest.effective_at,
            )
        except RevisionError as exc:
            if exc.code == "early_review":
                return TransitionResult(None, previous, exc.code)
            raise
        return _persist(
            session, user, skill, request, previous, result, ev.occurred_at, ev.correct
        )


def get_revision_schedule(session: Session, user: UUID, skill: UUID) -> Schedule | None:
    with command(session, user):
        return _owned(session, user, skill)


def list_review_history(
    session: Session,
    user: UUID,
    skill: UUID,
    *,
    after_revision: int = 0,
    limit: int = 20,
) -> HistoryPage:
    integer(after_revision)
    integer(limit, 1, 100)
    identifier(skill)
    with command(session, user):
        rows = list(
            session.scalars(
                select(RevisionHistory)
                .where(
                    RevisionHistory.user_id == user,
                    RevisionHistory.skill_id == skill,
                    RevisionHistory.revision > after_revision,
                )
                .order_by(RevisionHistory.revision)
                .limit(limit + 1)
            )
        )
        return HistoryPage(
            tuple(_transition(r) for r in rows[:limit]),
            rows[limit - 1].revision if len(rows) > limit else None,
        )


def reconstruct_revision(
    session: Session, user: UUID, skill: UUID, *, as_of: datetime
) -> Schedule | None:
    identifier(skill)
    cutoff = instant(as_of)
    with command(session, user):
        if cutoff > clock(session):
            raise RevisionError("future_as_of")
        rows = list(
            session.scalars(
                select(RevisionHistory)
                .where(
                    RevisionHistory.user_id == user,
                    RevisionHistory.skill_id == skill,
                    RevisionHistory.effective_at <= cutoff,
                )
                .order_by(RevisionHistory.revision)
                .limit(MAX_HISTORY + 1)
            )
        )
        if len(rows) > MAX_HISTORY:
            raise RevisionError("history_limit")
        previous = None
        previous_effective = cutoff
        for row in rows:
            if (
                row.configuration != CONFIG.encode()
                or row.configuration_fingerprint != CONFIG_FINGERPRINT
            ):
                raise RevisionError("configuration_unsupported")
            item = _transition(row)
            if item.previous != previous:
                raise RevisionError("history_inconsistent")
            if item.kind == "initialize":
                assert item.evidence_event_id is not None
                calculated = initialize(item.evidence_event_id, item.effective_at)
            elif item.kind == "review":
                assert (
                    previous is not None
                    and item.evidence_event_id is not None
                    and item.correct is not None
                )
                calculated = calculate_next_review(
                    previous,
                    item.correct,
                    item.effective_at,
                    item.evidence_event_id,
                    latest_effective_at=previous_effective,
                )
            else:
                assert previous is not None
                calculated = replace(
                    previous, due_at=item.result.due_at, revision=previous.revision + 1
                )
            if calculated != item.result:
                raise RevisionError("history_inconsistent")
            previous, previous_effective = item.result, item.effective_at
        return previous


def profile_timezone(session: Session, user: UUID) -> str:
    value = session.scalar(
        text("SELECT timezone FROM lockin.profiles WHERE user_id=:u"), {"u": user}
    )
    zone(value)
    return value


def list_revision_queue(
    session: Session,
    user: UUID,
    *,
    as_of: datetime,
    filter: str = "scheduled",
    limit: int = 20,
    cursor: QueueCursor | None = None,
    model_id: UUID | None = None,
) -> QueuePage:
    instant(as_of)
    integer(limit, 1, 100)
    if model_id is not None:
        identifier(model_id)
    if type(filter) is not str or filter not in FILTERS:
        raise RevisionError("filter_invalid")
    with command(session, user):
        timezone = profile_timezone(session, user)
        z = zone(timezone)
        if cursor is not None:
            if type(cursor) is not QueueCursor:
                raise RevisionError("cursor_invalid")
            identifier(cursor.skill_id)
            if (cursor.user_id, cursor.filter, cursor.as_of, cursor.timezone) != (
                user,
                filter,
                as_of,
                timezone,
            ):
                raise RevisionError("cursor_invalid")
            if cursor.due_at is not None:
                instant(cursor.due_at)
        query = select(Skill.id, RevisionState).outerjoin(
            RevisionState,
            (RevisionState.skill_id == Skill.id) & (RevisionState.user_id == user),
        )
        missing = filter in {"unscheduled", "further_assessment_required"}
        if missing:
            query = query.where(RevisionState.user_id.is_(None)).order_by(Skill.id)
            if filter == "further_assessment_required":
                query = query.where(
                    ~select(EvidenceEvent.id)
                    .where(
                        EvidenceEvent.user_id == user,
                        EvidenceEvent.skill_id == Skill.id,
                        EvidenceEvent.independent,
                    )
                    .exists()
                )
        else:
            query = query.where(RevisionState.user_id == user).order_by(
                RevisionState.due_at, Skill.id
            )
            if filter == "overdue":
                query = query.where(RevisionState.due_at < as_of)
            elif filter == "due_now":
                query = query.where(RevisionState.due_at == as_of)
            elif filter == "upcoming":
                query = query.where(RevisionState.due_at > as_of)
            elif filter == "due_today":
                query = query.where(
                    func.date(func.timezone(timezone, RevisionState.due_at))
                    == as_of.astimezone(z).date()
                )
        if cursor is not None:
            if missing != (cursor.due_at is None):
                raise RevisionError("cursor_invalid")
            query = (
                query.where(Skill.id > cursor.skill_id)
                if missing
                else query.where(
                    tuple_(RevisionState.due_at, Skill.id)
                    > (cursor.due_at, cursor.skill_id)
                )
            )
        rows = list(session.execute(query.limit(limit + 1)))
        selected = rows[:limit]
        eligible = (
            set(
                session.scalars(
                    select(EvidenceEvent.skill_id)
                    .where(
                        EvidenceEvent.user_id == user,
                        EvidenceEvent.independent,
                        EvidenceEvent.skill_id.in_([r[0] for r in selected]),
                    )
                    .distinct()
                )
            )
            if missing and selected
            else set()
        )
        if model_id is not None and not selected:
            mastery.get_model_version(session, model_id)
        summaries = (
            mastery.get_student_skill_summaries(
                session, user, tuple(r[0] for r in selected), model_id
            )
            if selected and model_id
            else ()
        )
        items = []
        for i, (skill, row) in enumerate(selected):
            schedule = _schedule(row) if row else None
            if schedule is None:
                reason = (
                    "eligible_evidence_schedule_not_initialized"
                    if skill in eligible
                    else "further_assessment_required"
                )
            else:
                reason = (
                    "overdue"
                    if schedule.due_at < as_of
                    else "due_now"
                    if schedule.due_at == as_of
                    else "upcoming"
                )
            items.append(
                QueueItem(
                    skill,
                    schedule,
                    schedule.due_at.astimezone(z).date() if schedule else None,
                    max(0.0, (as_of - schedule.due_at).total_seconds())
                    if schedule
                    else None,
                    reason,
                    summaries[i] if summaries else None,
                )
            )
        next_cursor = (
            QueueCursor(
                user,
                filter,
                as_of,
                timezone,
                items[-1].schedule.due_at if items[-1].schedule else None,
                items[-1].skill_id,
            )
            if len(rows) > limit
            else None
        )
        return QueuePage(tuple(items), next_cursor, len(rows) <= limit)


def report_request(
    user: UUID, command_id: UUID, week_start: date, as_of: datetime
) -> dict:
    identifier(user)
    identifier(command_id)
    if type(week_start) is not date or week_start.weekday() != 0:
        raise RevisionError("week_invalid")
    return {
        "namespace": "revision.report.v1",
        "user_id": str(user),
        "command_id": str(command_id),
        "week_start": week_start.isoformat(),
        "as_of": stamp(as_of),
    }


def _report(row: WeeklyReport) -> Report:
    return Report(
        row.id,
        row.user_id,
        row.week_start,
        row.timezone,
        row.window_start,
        row.window_end,
        row.as_of,
        row.revision,
        row.command_id,
        canonical(row.breakdown),
        row.breakdown["source_fingerprint"],
        row.created_at,
    )


def existing_report(session: Session, user: UUID, request: dict) -> Report | None:
    row = session.scalar(
        select(WeeklyReport).where(
            WeeklyReport.user_id == user,
            WeeklyReport.command_id == UUID(request["command_id"]),
        )
    )
    if row is not None and row.command_fingerprint != fingerprint(request):
        raise RevisionError("idempotency_conflict")
    return _report(row) if row else None


def report_sources(
    session: Session, user: UUID, week_start: date, as_of: datetime
) -> tuple[str, datetime, datetime, dict]:
    if instant(as_of) > clock(session):
        raise RevisionError("future_as_of")
    timezone = profile_timezone(session, user)
    start, end = week_window(week_start, timezone)
    sources = session.scalar(
        text("SELECT lockin.revision_report_sources(:u,:a,:s,:e)"),
        {"u": user, "a": as_of, "s": start, "e": end},
    )
    if len(sources["history"]) > MAX_HISTORY or len(sources["schedules"]) > MAX_HISTORY:
        raise RevisionError("report_limit")
    return timezone, start, end, sources


REPORT_BREAKDOWN_LIMIT = 1048576


def breakdown_bytes(breakdown: dict) -> int:
    """UTF-8 length of PostgreSQL's jsonb text rendering, the stored CHECK measure.

    jsonb renders ``", "`` and ``": "`` separators and raw UTF-8; key order does not
    change the length. Measuring compact canonical JSON instead would admit
    breakdowns that the database CHECK then rejects as an untyped conflict.
    """
    return len(
        json.dumps(breakdown, separators=(", ", ": "), ensure_ascii=False).encode()
    )


def check_breakdown_size(breakdown: dict) -> None:
    if breakdown_bytes(breakdown) > REPORT_BREAKDOWN_LIMIT:
        raise RevisionError("report_size_limit")


def report_counts(inputs: dict) -> dict:
    history, schedules = inputs["history"], inputs["schedules"]
    as_of = datetime.fromisoformat(inputs["as_of"])
    reviews = [h for h in history if h["kind"] == "review"]
    return {
        "completed_reviews": len(reviews),
        "successful_reviews": sum(h["correct"] is True for h in reviews),
        "unsuccessful_reviews": sum(h["correct"] is False for h in reviews),
        "initializations": sum(h["kind"] == "initialize" for h in history),
        "manual_reschedules": sum(h["kind"] == "reschedule" for h in history),
        "scheduled": len(schedules),
        "overdue": sum(
            datetime.fromisoformat(s["state"]["due_at"]) < as_of for s in schedules
        ),
        "due_now": sum(
            datetime.fromisoformat(s["state"]["due_at"]) == as_of for s in schedules
        ),
        "upcoming": sum(
            datetime.fromisoformat(s["state"]["due_at"]) > as_of for s in schedules
        ),
        "missing_resources": len(inputs["missing_resource_skills"]),
    }


def capture_report(
    session: Session,
    user: UUID,
    request: dict,
    *,
    missing_skills: tuple[UUID, ...],
    sources: tuple[str, datetime, datetime, dict],
) -> Report:
    timezone, start, end, raw = sources
    inputs = raw | {
        "timezone": timezone,
        "window_start": stamp(start),
        "window_end": stamp(end),
        "as_of": request["as_of"],
        "algorithm": REPORT_ALGORITHM,
        "configuration_fingerprint": fingerprint(REPORT_CONFIG),
        "missing_resource_skills": [str(s) for s in sorted(set(missing_skills))],
    }
    source_fp = fingerprint(inputs)
    week = date.fromisoformat(request["week_start"])
    if session.scalar(
        select(WeeklyReport.id)
        .where(
            WeeklyReport.user_id == user,
            WeeklyReport.week_start == week,
            WeeklyReport.breakdown["source_fingerprint"].astext == source_fp,
        )
        .limit(1)
    ):
        raise RevisionError("unchanged_report")
    breakdown = {
        "schema_version": 1,
        "inputs": inputs,
        "source_fingerprint": source_fp,
        "counts": report_counts(inputs),
        "excluded_activity": "outside-captured-revision-scope",
    }
    check_breakdown_size(breakdown)
    previous = (
        session.scalar(
            select(func.max(WeeklyReport.revision)).where(
                WeeklyReport.user_id == user, WeeklyReport.week_start == week
            )
        )
        or 0
    )
    row = session.scalars(
        insert(WeeklyReport)
        .values(
            user_id=user,
            week_start=week,
            model_id=None,
            score=None,
            revision=previous + 1,
            breakdown=breakdown,
            timezone=timezone,
            window_start=start,
            window_end=end,
            as_of=datetime.fromisoformat(request["as_of"]),
            report_algorithm_version=REPORT_ALGORITHM,
            configuration=REPORT_CONFIG,
            configuration_fingerprint=fingerprint(REPORT_CONFIG),
            command_id=UUID(request["command_id"]),
            command_fingerprint=fingerprint(request),
        )
        .returning(WeeklyReport)
    ).one()
    return _report(row)


def get_weekly_report(session: Session, user: UUID, report_id: UUID) -> Report:
    identifier(report_id)
    with command(session, user):
        row = session.scalar(
            select(WeeklyReport).where(
                WeeklyReport.id == report_id, WeeklyReport.user_id == user
            )
        )
        if row is None:
            raise RevisionError("report_unavailable")
        return _report(row)


def list_weekly_reports(
    session: Session,
    user: UUID,
    *,
    after: tuple[date, int] | None = None,
    limit: int = 20,
) -> tuple[Report, ...]:
    integer(limit, 1, 100)
    with command(session, user):
        query = select(WeeklyReport).where(WeeklyReport.user_id == user)
        if after is not None:
            if (
                type(after) is not tuple
                or len(after) != 2
                or type(after[0]) is not date
            ):
                raise RevisionError("cursor_invalid")
            integer(after[1], 1)
            query = query.where(
                tuple_(WeeklyReport.week_start, WeeklyReport.revision) > after
            )
        return tuple(
            _report(r)
            for r in session.scalars(
                query.order_by(WeeklyReport.week_start, WeeklyReport.revision).limit(
                    limit
                )
            )
        )
