"""FR-16 / FR-10: planning-owned persistence; callers hold the student lock.

The student ``app_users`` row (``FOR NO KEY UPDATE``) is the serialization point
shared with mastery and revision writers. Identity state (the availability
revision) changes only through the identity-owned interface.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session

from lockin_api.career.models import Enrollment
from lockin_api.identity import service as identity
from lockin_api.identity.models import Profile
from lockin_api.intelligence import service as mastery
from lockin_api.intelligence.contracts import MasteryError
from lockin_api.planning.contracts import (
    MAX_COMMITMENTS,
    Backlog,
    Commitment,
    PlannedTask,
    PlanningError,
    Window,
    identifier,
    instant,
    normalize_availability,
    validate_commitment,
)
from lockin_api.planning.models import Availability, PlanTask, PlanVersion
from lockin_api.planning.models import Commitment as CommitmentRow

# Database guard messages mapped to stable planning codes.
_MESSAGES = {
    "availability overlap": "availability_overlap",
    "availability set incomplete": "availability_revision_conflict",
    "plan ownership invalid": "enrollment_invalid",
    "plan backlog invalid": "backlog_invalid",
    "plan immutable": "plan_immutable",
    "plan transition invalid": "invalid_transition",
    "plan task immutable": "plan_immutable",
    "plan task transition invalid": "invalid_transition",
    "plan tasks incomplete": "candidate_invalid",
    "plan task invalid": "candidate_invalid",
    "plan task overlap": "candidate_invalid",
    "plan task blocked": "candidate_invalid",
    "plan prerequisite order invalid": "candidate_invalid",
    "plan version invalid": "candidate_invalid",
    "plan input hash invalid": "candidate_invalid",
}


@contextmanager
def command(session: Session, user: UUID) -> Iterator[None]:
    """Student lock, bounded timeouts and a savepoint (shared mastery primitive)."""
    identifier(user)
    try:
        with mastery.command(session, user):
            yield
    except MasteryError as exc:
        context = exc.__context__
        primary = getattr(
            getattr(getattr(context, "orig", None), "diag", None),
            "message_primary",
            None,
        )
        if primary in _MESSAGES:
            raise PlanningError(_MESSAGES[primary]) from None
        raise PlanningError(exc.code) from None


def clock(session: Session) -> datetime:
    value = session.scalar(select(func.clock_timestamp()))
    assert value is not None
    return instant(value)


def share_enrollment(session: Session, user: UUID, enrollment_id: UUID) -> None:
    """FOR SHARE on the owned enrollment for the rest of the transaction.

    Enrollment lifecycle writers lock the enrollment row (FOR UPDATE), not the
    student row, so a confirmation holds this share lock until COMMIT: a concurrent
    pause/resume either commits first (and is read) or waits until after activation.
    Lock order is student row, then enrollment; enrollment writers take no student
    lock, so no cycle is introduced.
    """
    found = session.scalar(
        select(Enrollment.id)
        .where(Enrollment.id == enrollment_id, Enrollment.user_id == user)
        .with_for_update(read=True)
    )
    if found is None:
        raise PlanningError("enrollment_invalid")


def profile(session: Session, user: UUID) -> tuple[str, int]:
    row = session.execute(
        select(Profile.timezone, Profile.availability_revision).where(
            Profile.user_id == user
        )
    ).one_or_none()
    if row is None:
        raise PlanningError("not_found")
    return row.timezone, row.availability_revision


# ----------------------------------------------------------------------- availability


def read_availability(session: Session, user: UUID) -> tuple[int, tuple[Window, ...]]:
    _, revision = profile(session, user)
    rows = session.execute(
        select(Availability.weekday, Availability.start_minute, Availability.end_minute)
        .where(Availability.user_id == user)
        .order_by(
            Availability.weekday, Availability.start_minute, Availability.end_minute
        )
    ).all()
    return revision, tuple(Window(r[0], r[1], r[2]) for r in rows)


def replace_availability(
    session: Session, user: UUID, entries: object, expected_revision: int
) -> tuple[int, tuple[Window, ...]]:
    """Atomic whole-set replacement under the student lock (caller's command).

    The identity-owned revision advances first (CAS), the old set is deleted and the
    normalized set inserted at the new revision. The service then re-reads and
    requires the stored set to equal the intended set exactly: matching row
    revisions alone cannot prove completeness. The deferred database guard
    independently rejects overlap and rows at a stale revision at COMMIT.
    """
    windows = normalize_availability(entries)
    try:
        revision = identity.advance_availability_revision(
            session, user, expected_revision=expected_revision
        )
    except identity.IdentityError as exc:
        raise PlanningError(exc.code) from None
    session.execute(delete(Availability).where(Availability.user_id == user))
    if windows:
        session.execute(
            insert(Availability),
            [
                {
                    "user_id": user,
                    "weekday": w.weekday,
                    "start_minute": w.start_minute,
                    "end_minute": w.end_minute,
                    "revision": revision,
                }
                for w in windows
            ],
        )
    stored_revision, stored = read_availability(session, user)
    if stored_revision != revision or stored != windows:
        raise PlanningError("availability_incomplete")
    return revision, windows


# ------------------------------------------------------------------------ commitments


def create_commitment(
    session: Session,
    user: UUID,
    *,
    kind: object,
    title: object,
    is_fixed: object,
    starts_at: object,
    ends_at: object,
) -> Commitment:
    k, t, fixed, start, end = validate_commitment(
        kind, title, is_fixed, starts_at, ends_at
    )
    row = session.execute(
        insert(CommitmentRow)
        .values(
            user_id=user, kind=k, title=t, is_fixed=fixed, starts_at=start, ends_at=end
        )
        .returning(CommitmentRow.id)
    ).one()
    return Commitment(row.id, k, fixed, start, end)


def delete_commitment(session: Session, user: UUID, commitment_id: UUID) -> None:
    identifier(commitment_id)
    deleted = session.execute(
        delete(CommitmentRow)
        .where(CommitmentRow.id == commitment_id, CommitmentRow.user_id == user)
        .returning(CommitmentRow.id)
    ).first()
    if deleted is None:
        raise PlanningError("not_found")


def commitments_by_id(
    session: Session, user: UUID, ids: tuple[UUID, ...]
) -> tuple[Commitment, ...]:
    rows = session.scalars(
        select(CommitmentRow).where(
            CommitmentRow.user_id == user, CommitmentRow.id.in_(ids)
        )
    )
    return tuple(
        Commitment(r.id, r.kind, r.is_fixed, instant(r.starts_at), instant(r.ends_at))
        for r in rows
    )


def breakdown_bytes(document: dict) -> int:
    """UTF-8 length of PostgreSQL's ``jsonb::text`` rendering (the stored CHECK)."""
    return len(
        json.dumps(document, separators=(", ", ": "), ensure_ascii=False).encode()
    )


def commitments_between(
    session: Session, user: UUID, start: datetime, end: datetime
) -> tuple[Commitment, ...]:
    """Commitments intersecting ``[start, end)``; deadlines at an instant in range."""
    rows = session.execute(
        select(CommitmentRow)
        .where(
            CommitmentRow.user_id == user,
            CommitmentRow.starts_at < end,
            (CommitmentRow.ends_at > start)
            | ((CommitmentRow.kind == "deadline") & (CommitmentRow.starts_at >= start)),
        )
        .order_by(CommitmentRow.starts_at, CommitmentRow.id)
        .limit(MAX_COMMITMENTS + 1)
    ).scalars()
    found = tuple(
        Commitment(r.id, r.kind, r.is_fixed, instant(r.starts_at), instant(r.ends_at))
        for r in rows
    )
    if len(found) > MAX_COMMITMENTS:
        raise PlanningError("commitment_limit")
    return found


# ------------------------------------------------------------------------------ plans


def owned_plan(
    session: Session, user: UUID, plan_id: UUID, *, lock: bool = False
) -> PlanVersion:
    identifier(plan_id)
    query = (
        select(PlanVersion)
        .where(PlanVersion.id == plan_id, PlanVersion.user_id == user)
        .execution_options(populate_existing=True)
    )
    row = session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise PlanningError("not_found")
    return row


def active_plan(
    session: Session, user: UUID, *, lock: bool = False
) -> PlanVersion | None:
    query = (
        select(PlanVersion)
        .where(PlanVersion.user_id == user, PlanVersion.state == "active")
        .execution_options(populate_existing=True)
    )
    return session.scalar(query.with_for_update() if lock else query)


def plan_by_command(
    session: Session, user: UUID, command_id: UUID
) -> PlanVersion | None:
    return session.scalar(
        select(PlanVersion).where(
            PlanVersion.user_id == user, PlanVersion.command_id == command_id
        )
    )


def plan_tasks(session: Session, plan_id: UUID) -> tuple[PlannedTask, ...]:
    rows = session.scalars(
        select(PlanTask).where(PlanTask.plan_id == plan_id).order_by(PlanTask.ordinal)
    )
    return tuple(
        PlannedTask(
            r.ordinal,
            r.skill_id,
            r.kind,
            instant(r.starts_at),
            instant(r.ends_at),
            r.version_id,
            r.priority,
            r.reason,
            r.provenance,
        )
        for r in rows
    )


def pending_tasks(
    session: Session, plan_id: UUID
) -> tuple[tuple[UUID, UUID, str], ...]:
    rows = session.execute(
        select(PlanTask.id, PlanTask.skill_id, PlanTask.kind)
        .where(PlanTask.plan_id == plan_id, PlanTask.state == "pending")
        .order_by(PlanTask.ordinal)
    ).all()
    return tuple((r.id, r.skill_id, r.kind) for r in rows)


def decode_backlog(row: PlanVersion) -> tuple[Backlog, ...]:
    entries = []
    for skill in row.unscheduled_skill_ids:
        value = row.backlog_reasons[str(skill)]
        entries.append(
            Backlog(
                skill,
                value["reason"],
                tuple(value["remaining"]),
                tuple(value["scheduled"]),
            )
        )
    return tuple(entries)


def next_version(session: Session, user: UUID) -> int:
    current = session.scalar(
        select(func.max(PlanVersion.version)).where(PlanVersion.user_id == user)
    )
    return (current or 0) + 1


def insert_plan(
    session: Session,
    user: UUID,
    *,
    values: dict[str, object],
    tasks: tuple[PlannedTask, ...],
    graph_id: UUID,
) -> UUID:
    plan_id = session.execute(
        insert(PlanVersion)
        .values(user_id=user, state="draft", task_count=len(tasks), **values)
        .returning(PlanVersion.id)
    ).scalar_one()
    if tasks:
        session.execute(
            insert(PlanTask),
            [
                {
                    "plan_id": plan_id,
                    "user_id": user,
                    "skill_id": t.skill_id,
                    "version_id": t.version_id,
                    "ordinal": t.ordinal,
                    "kind": t.kind,
                    "starts_at": t.starts_at,
                    "ends_at": t.ends_at,
                    "duration_minutes": t.duration_minutes,
                    "priority": t.priority,
                    "reason": t.reason,
                    "provenance": t.provenance | {"graph_id": str(graph_id)},
                }
                for t in tasks
            ],
        )
    return plan_id


def supersede_for_career_switch(
    session: Session,
    user: UUID,
    old_enrollment: UUID,
    new_enrollment: UUID,
    expected_plan: UUID,
) -> None:
    """FR-26: only a completed handoff between two owned enrollments can retire a plan."""
    plan = active_plan(session, user, lock=True)
    if plan is None or plan.id != expected_plan or plan.enrollment_id != old_enrollment:
        raise PlanningError("switch_plan_changed")
    states = dict(
        session.execute(
            select(Enrollment.id, Enrollment.status).where(
                Enrollment.user_id == user,
                Enrollment.id.in_((old_enrollment, new_enrollment)),
            )
        ).all()
    )
    if states != {old_enrollment: "discontinued", new_enrollment: "active"}:
        raise PlanningError("switch_enrollment_invalid")
    _supersede(session, plan)


def _supersede(session: Session, active: PlanVersion) -> None:
    session.execute(
        update(PlanVersion)
        .where(PlanVersion.id == active.id, PlanVersion.state == "active")
        .values(state="superseded", superseded_at=func.clock_timestamp())
    )


def activate(session: Session, draft: PlanVersion, active: PlanVersion | None) -> None:
    """Atomic supersession then activation; the unique active index is the backstop."""
    if active is not None:
        _supersede(session, active)
    session.execute(
        update(PlanVersion)
        .where(PlanVersion.id == draft.id, PlanVersion.state == "draft")
        .values(state="active", activated_at=func.clock_timestamp())
    )


def task_row(session: Session, user: UUID, task_id: UUID) -> PlanTask:
    identifier(task_id)
    row = session.scalar(
        select(PlanTask)
        .where(PlanTask.id == task_id, PlanTask.user_id == user)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise PlanningError("not_found")
    return row


def change_task_state(session: Session, task: PlanTask, target: str) -> None:
    session.execute(
        update(PlanTask)
        .where(PlanTask.id == task.id, PlanTask.state == "pending")
        .values(state=target, state_changed_at=func.clock_timestamp())
    )
