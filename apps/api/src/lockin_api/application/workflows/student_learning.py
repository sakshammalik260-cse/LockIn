"""FR-02/03/05/06/09: synthetic, transaction-bound student learning composition.

Trusted owner-operated test ingress only. No request-supplied UUID/ActorContext is
authentication. Exact lock order and separate catalog capture are documented in
docs/architecture/student-learning.md. No public routes or runtime grants exist.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_validator
from sqlalchemy import select, text, tuple_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from lockin_api.application.workflows import catalog_roadmap as catalog
from lockin_api.application.workflows.content_governance import SYNTHETIC_LICENSE_POLICY
from lockin_api.authorization.context import synthetic_transaction_context
from lockin_api.authorization.service import (
    AccountStatus,
    ActorContext,
    AuthorizationError,
    Role,
    load_synthetic_actor,
    require_current_actor,
    require_transaction,
)
from lockin_api.career import service as career
from lockin_api.catalog.content_payloads import ContentError, Envelope, validate_payload
from lockin_api.catalog.models import (
    CareerRole,
    ContentItem,
    ContentVersion,
    GraphVersion,
    RoleVersion,
)
from lockin_api.catalog.roadmap import input_fingerprint
from lockin_api.catalog.roadmap_contracts import RoadmapError, RoadmapInputs
from lockin_api.catalog.roadmap_snapshot import encode_snapshot
from lockin_api.learning import progress
from lockin_api.learning.models import LessonProgress
from lockin_api.learning.progress_contracts import (
    MAX_REVISION,
    Interval,
    LearningError,
    ProgressRecord,
    normalize_intervals,
)
from lockin_api.operations import service as ops
from lockin_api.operations.contracts import (
    SYNTHETIC_OPERATIONS,
    OperationContract,
    OperationsError,
    StrictPayload,
    SyntheticEvent,
    identifier,
    integer,
)

_CAPABILITY = "lockin.synthetic.learning.scope"


class StudentCommand(StrictPayload):
    action: Literal[
        "enroll",
        "explore",
        "pause",
        "resume",
        "complete_enrollment",
        "discontinue",
        "start",
        "update",
        "video",
        "complete",
    ]
    expected_revision: Annotated[int, Field(strict=True, ge=0, le=MAX_REVISION)]
    capture_fingerprint: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None
    baseline_enrollment_id: UUID | None = None
    marker: Annotated[int, Field(strict=True, ge=0, le=1000000)] | None = None
    duration_ms: Annotated[int, Field(strict=True, ge=1, le=604800000)] | None = None
    position_ms: Annotated[int, Field(strict=True, ge=0, le=604800000)] | None = None
    intervals: Annotated[tuple[Interval, ...], Field(max_length=128)] = ()

    @model_validator(mode="after")
    def intent_valid(self):
        if self.action in {"enroll", "explore"}:
            if self.capture_fingerprint is None or self.expected_revision != 0:
                raise ValueError("capture_required")
        elif self.capture_fingerprint is not None:
            raise ValueError("unexpected_capture")
        if self.action != "explore" and self.baseline_enrollment_id is not None:
            raise ValueError("unexpected_baseline")
        if self.action == "video":
            if (
                self.duration_ms is None
                or self.position_ms is None
                or self.marker is not None
            ):
                raise ValueError("video_fields_required")
        elif (
            self.duration_ms is not None
            or self.position_ms is not None
            or self.intervals
        ):
            raise ValueError("unexpected_video_fields")
        if (self.action == "update") != (self.marker is not None):
            raise ValueError("marker_invalid")
        return self


LEARNING_OPERATIONS = SYNTHETIC_OPERATIONS + (
    OperationContract("student.enrollment", StudentCommand),
    OperationContract("student.activity", StudentCommand),
)


@dataclass(frozen=True, slots=True)
class CatalogPlan:
    versions: tuple[UUID, ...]
    users: tuple[UUID, ...]
    graphs: tuple[UUID, ...]
    items: tuple[UUID, ...]
    role_parent: UUID | None
    role_version: UUID | None


@dataclass(frozen=True, slots=True)
class StudentScope:
    _session: Session
    _root: object
    actor: ActorContext
    _plan: CatalogPlan
    _prepared: tuple[UUID, ...]
    _capture: RoadmapInputs | None


def _discover(
    session: Session,
    student_id: UUID,
    versions: tuple[UUID, ...],
    capture: RoadmapInputs | None,
) -> CatalogPlan:
    if len(versions) > 512:
        raise LearningError("catalog_limit")
    rows, closure = catalog._resource_rows(session, versions) if versions else ([], ())
    users = (
        set(
            session.scalars(
                text(
                    "SELECT r.reviewer_id FROM lockin.content_reviews r JOIN lockin.content_versions v ON v.id=r.version_id AND v.review_revision=r.content_revision WHERE v.id=ANY(:ids) AND r.decision='approve' AND r.reviewer_id IS NOT NULL"
                ),
                {"ids": list(closure)},
            )
        )
        if closure
        else set()
    )
    users.add(student_id)
    graphs = {UUID(r["body"]["graph_id"]) for r in rows}
    parent = None
    role_id = None
    if capture:
        role_id = capture.role.version.id
        pair = session.execute(
            select(RoleVersion.role_id, RoleVersion.graph_id).where(
                RoleVersion.id == role_id
            )
        ).one_or_none()
        if pair is None or pair.graph_id != capture.role.version.graph_id:
            raise LearningError("capture_stale")
        parent = pair.role_id
        graphs.add(pair.graph_id)
    return CatalogPlan(
        tuple(sorted(closure)),
        tuple(sorted(users)),
        tuple(sorted(graphs)),
        tuple(sorted({r["item_id"] for r in rows})),
        parent,
        role_id,
    )


@contextmanager
def synthetic_student_scope(
    session: Session,
    student_id: UUID,
    *,
    capture: RoadmapInputs | None = None,
    content_version_ids: tuple[UUID, ...] = (),
) -> Iterator[StudentScope]:
    """Trusted synthetic factory, one per root; never a production actor resolver."""
    require_transaction(session)
    identifier(student_id)
    if (
        session.in_nested_transaction()
        or _CAPABILITY in session.info
        or type(content_version_ids) is not tuple
        or len(content_version_ids) > 512
        or any(type(v) is not UUID for v in content_version_ids)
    ):
        raise LearningError("scope_invalid")
    if capture is not None:
        encode_snapshot(capture)  # Bounds/strict validation before SQL or locks.
        if (
            capture.mode != "current"
            or set(capture.allowed_licenses) != SYNTHETIC_LICENSE_POLICY.allowed
        ):
            raise LearningError("capture_policy_invalid")
    versions = tuple(
        sorted(
            set(content_version_ids)
            | ({r.version_id for r in capture.resources} if capture else set())
        )
    )
    root = session.get_transaction()
    connection = session.connection()
    physical = connection.get_transaction()
    previous = session.execute(
        text(
            "SELECT current_setting('lock_timeout'),current_setting('statement_timeout'),(SELECT setting::int FROM pg_settings WHERE name='lock_timeout'),(SELECT setting::int FROM pg_settings WHERE name='statement_timeout')"
        )
    ).one()
    if session.scalar(text("SHOW transaction_isolation")) != "read committed":
        raise LearningError("isolation_unsupported")
    for name, current, cap in (
        ("lock_timeout", previous[2], 1000),
        ("statement_timeout", previous[3], 3000),
    ):
        session.execute(
            text("SELECT set_config(:n,:v,true)"),
            {"n": name, "v": f"{min(current, cap) if current else cap}ms"},
        )
    try:
        plan = _discover(session, student_id, versions, capture)
        session.execute(
            text(
                "SELECT id FROM lockin.app_users WHERE id=ANY(:ids) ORDER BY id FOR NO KEY UPDATE"
            ),
            {"ids": list(plan.users)},
        ).all()
        actor = load_synthetic_actor(session, student_id)
        if actor.status is not AccountStatus.ACTIVE or Role.STUDENT not in actor.roles:
            raise LearningError("student_ineligible")
        with synthetic_transaction_context(session, actor), ops.command(session):
            session.execute(
                text(
                    "SELECT id FROM lockin.graph_versions WHERE id=ANY(:ids) ORDER BY id FOR NO KEY UPDATE"
                ),
                {"ids": list(plan.graphs)},
            ).all()
            if plan.role_parent:
                session.execute(
                    text(
                        "SELECT id FROM lockin.career_roles WHERE id=:id FOR NO KEY UPDATE"
                    ),
                    {"id": plan.role_parent},
                )
                session.execute(
                    text(
                        "SELECT id FROM lockin.role_versions WHERE id=:id FOR NO KEY UPDATE"
                    ),
                    {"id": plan.role_version},
                )
            session.execute(
                text(
                    "SELECT id FROM lockin.content_items WHERE id=ANY(:ids) ORDER BY id FOR NO KEY UPDATE"
                ),
                {"ids": list(plan.items)},
            ).all()
            session.execute(
                text(
                    "SELECT id FROM lockin.content_versions WHERE id=ANY(:ids) ORDER BY id FOR NO KEY UPDATE"
                ),
                {"ids": list(plan.versions)},
            ).all()
            if _discover(session, student_id, versions, capture) != plan:
                raise LearningError("catalog_changed")
            scope = StudentScope(session, root, actor, plan, versions, capture)
            session.info[_CAPABILITY] = scope
            try:
                yield scope
            finally:
                session.info.pop(_CAPABILITY, None)
    except (
        RoadmapError,
        ContentError,
        OperationsError,
        AuthorizationError,
        career.CareerError,
    ) as error:
        raise LearningError(str(error)) from None
    except SQLAlchemyError:
        raise LearningError("persistence_conflict") from None
    finally:
        # Never reconnect or issue cleanup SQL through an ended/replaced root.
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


def _require(scope: StudentScope) -> Session:
    if (
        type(scope) is not StudentScope
        or scope._session.info.get(_CAPABILITY) is not scope
        or scope._session.get_transaction() is not scope._root
    ):
        raise LearningError("bound_student_scope_required")
    try:
        require_current_actor(scope._session, scope.actor)
    except AuthorizationError:
        raise LearningError("student_ineligible") from None
    return scope._session


@contextmanager
def _mutation(session: Session) -> Iterator[None]:
    try:
        with ops.command(session):
            yield
    except (OperationsError, career.CareerError, RoadmapError, ContentError) as error:
        raise LearningError(str(error)) from None


def _fresh_capture(
    scope: StudentScope, *, unavailable_code: str = "capture_stale"
) -> RoadmapInputs:
    session = _require(scope)
    capture = scope._capture
    if capture is None:
        raise LearningError("capture_required")
    role = catalog._role(session, capture.role.version.id)
    if not role.version.selectable:
        raise LearningError(unavailable_code)
    ids = catalog._candidate_ids(session, role, "current", None)
    fresh = RoadmapInputs(
        role,
        catalog._resources(session, ids, role, "current", SYNTHETIC_LICENSE_POLICY),
        capture.selected_optional_skill_ids,
        algorithm_version=capture.algorithm_version,
        ranking_version=capture.ranking_version,
        allowed_licenses=capture.allowed_licenses,
    )
    if input_fingerprint(fresh) != input_fingerprint(capture):
        raise LearningError("capture_stale")
    encode_snapshot(fresh)
    return fresh


def _availability(session: Session, ids: tuple[UUID, ...]) -> dict[UUID, bool]:
    if len(ids) > 512:
        raise LearningError("catalog_limit")
    snapshots = catalog._resources(
        session, ids, None, "current", SYNTHETIC_LICENSE_POLICY
    )
    return {
        r.version_id: r.state == r.graph_state == "published"
        and r.provenance_valid
        and r.references_valid
        and r.material_fingerprint == r.review_fingerprint
        and r.license in SYNTHETIC_LICENSE_POLICY.allowed
        and all(v in SYNTHETIC_LICENSE_POLICY.allowed for v in r.asset_licenses)
        for r in snapshots
    }


def _eligible_body(scope: StudentScope, version_id: UUID) -> tuple[str, Envelope]:
    session = _require(scope)
    if version_id not in scope._prepared:
        raise LearningError("content_not_prepared")
    if not _availability(session, (version_id,)).get(version_id, False):
        raise LearningError("content_ineligible")
    row = session.execute(
        select(ContentItem.kind, ContentVersion.body)
        .join(ContentVersion, ContentVersion.item_id == ContentItem.id)
        .where(ContentVersion.id == version_id)
    ).one()
    return row.kind, validate_payload(row.kind, row.body)


def _begin(scope: StudentScope, key: str, request: StudentCommand, operation: str):
    return ops.begin_idempotent_operation(
        _require(scope),
        scope.actor.user_id,
        operation,
        key,
        request,
        user_id=scope.actor.user_id,
        catalogue=LEARNING_OPERATIONS,
    )


def enroll_student(scope: StudentScope, *, key: str) -> career.EnrollmentRecord:
    session = _require(scope)
    capture = scope._capture
    if capture is None:
        raise LearningError("capture_required")
    request = StudentCommand(
        schema_version=1,
        operation_id=capture.role.version.id,
        action="enroll",
        expected_revision=0,
        capture_fingerprint=input_fingerprint(capture),
    )
    with _mutation(session):
        operation = _begin(scope, key, request, "student.enrollment")
        if operation.replay:
            assert operation.result_ref
            return career._view(
                career._owned(session, scope.actor.user_id, operation.result_ref),
                replayed=True,
            )
        fresh = _fresh_capture(scope)
        record = _create_enrollment(scope, fresh)
        _enrollment_created(scope, record.id)
        ops.complete_idempotent_operation(session, operation, record.id)
        return record


def _create_enrollment(
    scope: StudentScope, fresh: RoadmapInputs
) -> career.EnrollmentRecord:
    """Shared insert after capture validation, inside the caller's operation."""
    return career._insert_enrollment(
        _require(scope), scope.actor.user_id, fresh, encode_snapshot(fresh)
    )


def _enrollment_created(scope: StudentScope, enrollment_id: UUID) -> None:
    ops.append_outbox_event(
        _require(scope),
        "learning.enrollment.created",
        SyntheticEvent(
            schema_version=1, operation_id=enrollment_id, outcome="succeeded"
        ),
        user_id=scope.actor.user_id,
        aggregate_id=enrollment_id,
    )


def _switch_enrollment(
    scope: StudentScope, enrollment_id: UUID, revision: int, target: RoadmapInputs
) -> career.EnrollmentRecord:
    """FR-26: the outer switch owns idempotency and emits events after all writes."""
    session = _require(scope)
    current = career._owned(session, scope.actor.user_id, enrollment_id, lock=True)
    if current.status != "active":
        raise LearningError("enrollment_inactive")
    career._transition(
        session, scope.actor.user_id, enrollment_id, "discontinue", revision
    )
    return _create_enrollment(scope, target)


def get_enrollment(scope: StudentScope, enrollment_id: UUID) -> career.EnrollmentRecord:
    return career._view(
        career._owned(_require(scope), scope.actor.user_id, enrollment_id)
    )


def _lifecycle(
    scope: StudentScope,
    enrollment_id: UUID,
    action: str,
    expected_revision: int,
    key: str,
) -> career.EnrollmentRecord:
    session = _require(scope)
    request = StudentCommand.model_validate(
        {
            "schema_version": 1,
            "operation_id": enrollment_id,
            "action": action,
            "expected_revision": expected_revision,
        }
    )
    with _mutation(session):
        operation = _begin(scope, key, request, "student.enrollment")
        if operation.replay:
            return career._view(
                career._owned(session, scope.actor.user_id, enrollment_id),
                replayed=True,
            )
        result = career._transition(
            session, scope.actor.user_id, enrollment_id, action, expected_revision
        )
        ops.complete_idempotent_operation(session, operation, result.id)
        return result


def pause_enrollment(
    scope: StudentScope, enrollment_id: UUID, *, expected_revision: int, key: str
) -> career.EnrollmentRecord:
    return _lifecycle(scope, enrollment_id, "pause", expected_revision, key)


def resume_enrollment(
    scope: StudentScope, enrollment_id: UUID, *, expected_revision: int, key: str
) -> career.EnrollmentRecord:
    return _lifecycle(scope, enrollment_id, "resume", expected_revision, key)


def complete_enrollment(
    scope: StudentScope, enrollment_id: UUID, *, expected_revision: int, key: str
) -> career.EnrollmentRecord:
    return _lifecycle(
        scope, enrollment_id, "complete_enrollment", expected_revision, key
    )


def discontinue_enrollment(
    scope: StudentScope, enrollment_id: UUID, *, expected_revision: int, key: str
) -> career.EnrollmentRecord:
    return _lifecycle(scope, enrollment_id, "discontinue", expected_revision, key)


def explore_career(
    scope: StudentScope, *, key: str, baseline_enrollment_id: UUID | None = None
) -> career.ExplorationRecord:
    session = _require(scope)
    capture = scope._capture
    if capture is None:
        raise LearningError("capture_required")
    request = StudentCommand(
        schema_version=1,
        operation_id=capture.role.version.id,
        action="explore",
        expected_revision=0,
        capture_fingerprint=input_fingerprint(capture),
        baseline_enrollment_id=baseline_enrollment_id,
    )
    with _mutation(session):
        operation = _begin(scope, key, request, "student.enrollment")
        if operation.replay:
            assert operation.result_ref
            return career._exploration(
                session, scope.actor.user_id, operation.result_ref, replayed=True
            )
        fresh = _fresh_capture(scope)
        result = career._insert_exploration(
            session,
            scope.actor.user_id,
            fresh,
            encode_snapshot(fresh),
            baseline_enrollment_id,
        )
        ops.complete_idempotent_operation(session, operation, result.id)
        return result


def get_exploration(
    scope: StudentScope, exploration_id: UUID
) -> career.ExplorationRecord:
    """Read an owned immutable historical preview without current media authority."""
    identifier(exploration_id)
    return career._exploration(_require(scope), scope.actor.user_id, exploration_id)


def _activity(scope: StudentScope, request: StudentCommand, key: str) -> ProgressRecord:
    session = _require(scope)
    version_id = request.operation_id
    if version_id not in scope._prepared:
        raise LearningError("content_not_prepared")
    with _mutation(session):
        operation = _begin(scope, key, request, "student.activity")
        if operation.replay:
            row = progress._owned(session, scope.actor.user_id, version_id)
            if row is None:
                raise LearningError("progress_unavailable")
            return progress._view(
                row,
                eligible=_availability(session, (version_id,)).get(version_id, False),
                replayed=True,
            )
        kind, body = _eligible_body(scope, version_id)
        result, first_completion = progress._apply(
            session,
            scope.actor.user_id,
            version_id,
            kind,
            body,
            request.action,
            request.expected_revision,
            marker=request.marker,
            duration_ms=request.duration_ms,
            position_ms=request.position_ms,
            intervals=request.intervals,
        )
        if first_completion:
            ops.append_outbox_event(
                session,
                "learning.resource.completed",
                SyntheticEvent(
                    schema_version=1, operation_id=version_id, outcome="succeeded"
                ),
                user_id=scope.actor.user_id,
                aggregate_id=version_id,
            )
        ops.complete_idempotent_operation(session, operation, version_id)
        return result


def start_learning_activity(
    scope: StudentScope, version_id: UUID, *, key: str, expected_revision: int = 0
) -> ProgressRecord:
    return _activity(
        scope,
        StudentCommand(
            schema_version=1,
            operation_id=version_id,
            action="start",
            expected_revision=expected_revision,
        ),
        key,
    )


def update_learning_progress(
    scope: StudentScope,
    version_id: UUID,
    *,
    resume_marker: int,
    expected_revision: int,
    key: str,
) -> ProgressRecord:
    return _activity(
        scope,
        StudentCommand(
            schema_version=1,
            operation_id=version_id,
            action="update",
            expected_revision=expected_revision,
            marker=resume_marker,
        ),
        key,
    )


def record_video_progress(
    scope: StudentScope,
    version_id: UUID,
    *,
    duration_ms: int,
    position_ms: int,
    intervals: tuple[Interval, ...],
    expected_revision: int,
    key: str,
) -> ProgressRecord:
    normalized = normalize_intervals(intervals, duration_ms)
    return _activity(
        scope,
        StudentCommand(
            schema_version=1,
            operation_id=version_id,
            action="video",
            expected_revision=expected_revision,
            duration_ms=duration_ms,
            position_ms=position_ms,
            intervals=normalized,
        ),
        key,
    )


def complete_learning_activity(
    scope: StudentScope, version_id: UUID, *, expected_revision: int, key: str
) -> ProgressRecord:
    return _activity(
        scope,
        StudentCommand(
            schema_version=1,
            operation_id=version_id,
            action="complete",
            expected_revision=expected_revision,
        ),
        key,
    )


@dataclass(frozen=True, slots=True)
class HistoryPage:
    items: tuple[ProgressRecord, ...]
    next_cursor: UUID | None


def get_learning_history(
    scope: StudentScope, *, cursor: UUID | None = None, limit: int = 20
) -> HistoryPage:
    session = _require(scope)
    integer(limit, 100, "limit_invalid")
    identifier(cursor, nullable=True)
    query = select(LessonProgress).where(LessonProgress.user_id == scope.actor.user_id)
    if cursor:
        query = query.where(LessonProgress.version_id > cursor)
    rows = session.scalars(
        query.order_by(LessonProgress.version_id)
        .limit(limit + 1)
        .execution_options(populate_existing=True)
    ).all()
    shown = rows[:limit]
    available = _availability(session, tuple(r.version_id for r in shown))
    return HistoryPage(
        tuple(
            progress._view(r, eligible=available.get(r.version_id, False))
            for r in shown
        ),
        shown[-1].version_id if len(rows) > limit else None,
    )


@dataclass(frozen=True, slots=True)
class ResumePage:
    items: tuple[ProgressRecord, ...]
    next_cursor: tuple[datetime, UUID] | None


def get_resume_candidates(
    scope: StudentScope, *, cursor: tuple[datetime, UUID] | None = None, limit: int = 20
) -> ResumePage:
    session = _require(scope)
    integer(limit, 100, "limit_invalid")
    query = select(LessonProgress).where(
        LessonProgress.user_id == scope.actor.user_id,
        LessonProgress.status == "started",
    )
    if cursor:
        if (
            type(cursor) is not tuple
            or len(cursor) != 2
            or not isinstance(cursor[0], datetime)
            or cursor[0].tzinfo is None
            or type(cursor[1]) is not UUID
        ):
            raise LearningError("cursor_invalid")
        query = query.where(
            tuple_(LessonProgress.updated_at, LessonProgress.version_id) < cursor
        )
    rows = session.scalars(
        query.order_by(
            LessonProgress.updated_at.desc(), LessonProgress.version_id.desc()
        )
        .limit(limit + 1)
        .execution_options(populate_existing=True)
    ).all()
    shown = rows[:limit]
    available = _availability(session, tuple(r.version_id for r in shown))
    return ResumePage(
        tuple(
            progress._view(r, eligible=True)
            for r in shown
            if available.get(r.version_id, False)
        ),
        (shown[-1].updated_at, shown[-1].version_id) if len(rows) > limit else None,
    )


@dataclass(frozen=True, slots=True)
class CareerChoice:
    role_id: UUID
    role_version_id: UUID
    graph_version_id: UUID
    version: int
    title: str


@dataclass(frozen=True, slots=True)
class CareerChoices:
    items: tuple[CareerChoice, ...]
    next_cursor: UUID | None


def list_available_careers(
    scope: StudentScope, *, cursor: UUID | None = None, limit: int = 20
) -> CareerChoices:
    """Bounded as-of-query discovery; enrollment still revalidates exact capture."""
    session = _require(scope)
    integer(limit, 100, "limit_invalid")
    identifier(cursor, nullable=True)
    query = (
        select(
            CareerRole.id,
            RoleVersion.id.label("version_id"),
            RoleVersion.graph_id,
            RoleVersion.version,
            CareerRole.title,
        )
        .join(RoleVersion, RoleVersion.role_id == CareerRole.id)
        .join(GraphVersion, GraphVersion.id == RoleVersion.graph_id)
        .where(RoleVersion.state == "published", GraphVersion.state == "published")
    )
    if cursor is not None:
        query = query.where(CareerRole.id > cursor)
    rows = session.execute(query.order_by(CareerRole.id).limit(limit + 1)).all()
    shown = rows[:limit]
    return CareerChoices(
        tuple(
            CareerChoice(r.id, r.version_id, r.graph_id, r.version, r.title)
            for r in shown
        ),
        shown[-1].id if len(rows) > limit else None,
    )
