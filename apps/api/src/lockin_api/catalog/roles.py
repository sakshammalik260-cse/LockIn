"""FR-03/04/19/NFR-01/06: internal synthetic role templates, no actor authority.

Caller owns the transaction. Graphs (sorted UUID) -> role -> versions (sorted UUID).
Expected-current publication makes the old graph known before acquiring role locks.
Historical reads expose immutable catalog data only, never student records.
"""

import re
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, SessionTransactionOrigin

from lockin_api.catalog.graph import Budget, Edge, GraphError, load_edges, topological
from lockin_api.catalog.models import (
    CareerRole,
    GraphVersion,
    RoleRequirement,
    RoleVersion,
    Skill,
)

MAX_REVISION = 9223372036854775807
MAX_VERSION = 2147483647
MAX_REQUIREMENTS = 256
MAX_ISSUES = 100


class RoleError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class Requirement:
    skill_id: UUID
    weight: Decimal
    target: Decimal
    semester: int
    effort_minutes: int
    is_required: bool = True


@dataclass(frozen=True, slots=True)
class RoleRecord:
    id: UUID
    slug: str
    title: str
    description: str


@dataclass(frozen=True, slots=True)
class RoleVersionRecord:
    id: UUID
    role: RoleRecord
    graph_id: UUID
    graph_state: str
    version: int
    state: str
    revision: int
    created_at: datetime
    published_at: datetime | None
    retired_at: datetime | None
    requirements: tuple[Requirement, ...]

    @property
    def selectable(self) -> bool:
        return self.state == self.graph_state == "published"

    @property
    def mandatory_skill_ids(self) -> tuple[UUID, ...]:
        return tuple(r.skill_id for r in self.requirements if r.is_required)


@dataclass(frozen=True, slots=True)
class RolePage:
    items: tuple[RoleVersionRecord, ...]
    next_cursor: str | None


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    code: str
    skill_ids: tuple[UUID, ...] = ()


@dataclass(frozen=True, slots=True)
class RoleSnapshot:
    version: RoleVersionRecord
    edges: tuple[Edge, ...]


def _uuid(value: UUID) -> None:
    if type(value) is not UUID:
        raise RoleError("identifier_invalid")


def _integer(value: int, maximum: int, code: str) -> None:
    if type(value) is not int or not 1 <= value <= maximum:
        raise RoleError(code)


def _decimal(value: Decimal, maximum: Decimal) -> None:
    # PostgreSQL NUMERIC(p,6) rounds on assignment. Reject that loss BEFORE SQL.
    if not isinstance(value, Decimal) or not value.is_finite():
        raise RoleError("decimal_invalid")
    if not Decimal("0.000001") <= value <= maximum:
        raise RoleError("decimal_range")
    exponent = value.as_tuple().exponent
    if not isinstance(exponent, int) or exponent < -6:
        raise RoleError("decimal_precision")


def validate_requirements(
    requirements: Sequence[Requirement],
) -> tuple[Requirement, ...]:
    if len(requirements) > MAX_REQUIREMENTS:
        raise RoleError("requirement_limit")
    seen: set[UUID] = set()
    for r in requirements:
        if not isinstance(r, Requirement):
            raise RoleError("requirement_invalid")
        _uuid(r.skill_id)
        if r.skill_id in seen:
            raise RoleError("duplicate_requirement")
        seen.add(r.skill_id)
        _decimal(r.weight, Decimal("999999.999999"))
        _decimal(r.target, Decimal(1))
        _integer(r.semester, 8, "semester_invalid")
        _integer(r.effort_minutes, MAX_VERSION, "effort_invalid")
        if type(r.is_required) is not bool:
            raise RoleError("required_flag_invalid")
    return tuple(sorted(requirements, key=lambda r: r.skill_id))


def validate_mapping(
    requirements: Sequence[Requirement], edges: Sequence[Edge]
) -> tuple[ValidationIssue, ...]:
    """Pure, bounded structural validation; never infers targets or effort."""
    from time import monotonic

    rows = validate_requirements(requirements)
    topological(edges, tuple(r.skill_id for r in rows))
    budget = Budget(monotonic())
    issues: set[tuple[str, UUID | None]] = set()
    if not rows:
        issues.add(("requirements_empty", None))
    if not any(r.is_required for r in rows):
        issues.add(("mandatory_missing", None))
    mapping = {r.skill_id: r for r in rows}
    reverse: dict[UUID, list[UUID]] = {}
    for prerequisite, target in edges:
        reverse.setdefault(target, []).append(prerequisite)
    closure = set(mapping)
    for row in rows:
        pending = list(reverse.get(row.skill_id, ()))
        visited: set[UUID] = set()
        while pending:
            budget.check()
            skill = pending.pop()
            if skill in visited:
                continue
            visited.add(skill)
            closure.add(skill)
            if len(closure) > MAX_REQUIREMENTS:
                raise RoleError("closure_limit")
            parent = mapping.get(skill)
            if parent is None:
                issues.add(("prerequisite_missing", skill))
            else:
                if row.is_required and not parent.is_required:
                    issues.add(("mandatory_prerequisite", skill))
                if parent.semester > row.semester:
                    issues.add(("semester_order", skill))
            pending.extend(reverse.get(skill, ()))
    ordered = sorted(issues, key=lambda pair: (pair[0], str(pair[1])))
    return tuple(
        ValidationIssue(code, (skill,) if skill else ())
        for code, skill in ordered[:MAX_ISSUES]
    )


@contextmanager
def command(session: Session) -> Iterator[None]:
    transaction = session.get_transaction()
    if (
        transaction is None
        or transaction.origin is not SessionTransactionOrigin.BEGIN
        or not session.is_active
        or session.new
        or session.dirty
        or session.deleted
    ):
        raise RoleError("clean_transaction_required")
    try:
        with session.begin_nested():
            if session.scalar(text("SHOW transaction_isolation")) != "read committed":
                raise RoleError("isolation_unsupported")
            previous = session.execute(
                text(
                    "SELECT current_setting('lock_timeout'),current_setting('statement_timeout'),"
                    "(SELECT setting::int FROM pg_settings WHERE name='lock_timeout'),"
                    "(SELECT setting::int FROM pg_settings WHERE name='statement_timeout')"
                )
            ).one()
            for name, current, limit in (
                ("lock_timeout", previous[2], 1000),
                ("statement_timeout", previous[3], 3000),
            ):
                value = min(current, limit) if current else limit
                session.execute(
                    text("SELECT set_config(:n,:v,true)"),
                    {"n": name, "v": f"{value}ms"},
                )
            yield
            for name, value in zip(
                ("lock_timeout", "statement_timeout"), previous[:2], strict=True
            ):
                session.execute(
                    text("SELECT set_config(:n,:v,true)"), {"n": name, "v": value}
                )
    except IntegrityError:
        raise RoleError("integrity_conflict") from None
    except SQLAlchemyError:
        raise RoleError("database_conflict") from None
    except GraphError as error:
        raise RoleError(error.code) from None


def _role(session: Session, role_id: UUID) -> RoleRecord:
    row = session.execute(
        select(
            CareerRole.id, CareerRole.slug, CareerRole.title, CareerRole.description
        ).where(CareerRole.id == role_id)
    ).one_or_none()
    if row is None:
        raise RoleError("role_missing")
    return RoleRecord(*row)


def _version(session: Session, version_id: UUID) -> RoleVersion:
    row = session.scalar(
        select(RoleVersion)
        .where(RoleVersion.id == version_id)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise RoleError("version_missing")
    return row


def _requirements(session: Session, version_id: UUID) -> tuple[Requirement, ...]:
    rows = session.execute(
        select(
            RoleRequirement.skill_id,
            RoleRequirement.weight,
            RoleRequirement.target,
            RoleRequirement.semester,
            RoleRequirement.effort_minutes,
            RoleRequirement.is_required,
        )
        .where(RoleRequirement.role_version_id == version_id)
        .order_by(RoleRequirement.skill_id)
        .limit(MAX_REQUIREMENTS + 1)
    ).all()
    if len(rows) > MAX_REQUIREMENTS:
        raise RoleError("requirement_limit")
    return tuple(Requirement(*row) for row in rows)


def _record(session: Session, version: RoleVersion) -> RoleVersionRecord:
    graph_state = session.scalar(
        select(GraphVersion.state).where(GraphVersion.id == version.graph_id)
    )
    if graph_state is None:
        raise RoleError("graph_missing")
    requirements = _requirements(session, version.id)
    order = topological(
        load_edges(session, version.graph_id), tuple(r.skill_id for r in requirements)
    )
    rank = {skill: position for position, skill in enumerate(order)}
    requirements = tuple(
        sorted(requirements, key=lambda r: (r.semester, rank[r.skill_id]))
    )
    return RoleVersionRecord(
        version.id,
        _role(session, version.role_id),
        version.graph_id,
        graph_state,
        version.version,
        version.state,
        version.revision,
        version.created_at,
        version.published_at,
        version.retired_at,
        requirements,
    )


def _lock_graphs(session: Session, graph_ids: Sequence[UUID]) -> None:
    for graph_id in sorted(set(graph_ids)):
        if (
            session.scalar(
                text(
                    "SELECT id FROM lockin.graph_versions WHERE id=:id FOR NO KEY UPDATE"
                ),
                {"id": graph_id},
            )
            is None
        ):
            raise RoleError("graph_missing")


def _lock_role(session: Session, role_id: UUID) -> None:
    if (
        session.scalar(
            text("SELECT id FROM lockin.career_roles WHERE id=:id FOR NO KEY UPDATE"),
            {"id": role_id},
        )
        is None
    ):
        raise RoleError("role_missing")


def _locked_version(
    session: Session, version_id: UUID, other_id: UUID | None = None
) -> RoleVersion:
    ids = sorted({version_id, *([other_id] if other_id else [])})
    # Identity pairs are immutable; resolve before taking ANY parent locks.
    pairs = session.execute(
        select(RoleVersion.id, RoleVersion.role_id, RoleVersion.graph_id).where(
            RoleVersion.id.in_(ids)
        )
    ).all()
    if len(pairs) != len(ids):
        raise RoleError("version_missing")
    if len({row.role_id for row in pairs}) != 1:
        raise RoleError("current_version_conflict")
    _lock_graphs(session, [row.graph_id for row in pairs])
    _lock_role(session, pairs[0].role_id)
    for identifier in ids:
        session.execute(
            text("SELECT id FROM lockin.role_versions WHERE id=:id FOR NO KEY UPDATE"),
            {"id": identifier},
        )
    return _version(session, version_id)


def _check_revision(version: RoleVersion, expected: int) -> None:
    if version.revision != expected:
        raise RoleError("stale_revision")
    if version.revision == MAX_REVISION:
        raise RoleError("revision_exhausted")


def _advance(session: Session, version: RoleVersion, state: str) -> RoleVersion:
    row = session.scalars(
        update(RoleVersion)
        .where(RoleVersion.id == version.id, RoleVersion.revision == version.revision)
        .values(state=state, revision=version.revision + 1)
        .returning(RoleVersion)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if row is None:
        raise RoleError("stale_revision")
    return row


def create_role(
    session: Session, *, slug: str, title: str, description: str = ""
) -> RoleRecord:
    if (
        not isinstance(slug, str)
        or not 1 <= len(slug) <= 100
        or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug)
    ):
        raise RoleError("slug_invalid")
    if (
        not isinstance(title, str)
        or not title.strip()
        or len(title) > 200
        or "\x00" in title
    ):
        raise RoleError("title_invalid")
    if (
        not isinstance(description, str)
        or len(description) > 10000
        or "\x00" in description
    ):
        raise RoleError("description_invalid")
    with command(session):
        identifier = session.scalar(
            insert(CareerRole)
            .values(slug=slug, title=title, description=description)
            .returning(CareerRole.id)
        )
        assert identifier is not None
        return _role(session, identifier)


def _new_draft(session: Session, role_id: UUID, graph_id: UUID) -> RoleVersion:
    maximum = (
        session.scalar(
            select(func.max(RoleVersion.version)).where(RoleVersion.role_id == role_id)
        )
        or 0
    )
    if maximum >= MAX_VERSION:
        raise RoleError("version_exhausted")
    return session.scalars(
        insert(RoleVersion)
        .values(role_id=role_id, graph_id=graph_id, version=maximum + 1)
        .returning(RoleVersion)
    ).one()


def create_role_draft(
    session: Session, role_id: UUID, graph_id: UUID
) -> RoleVersionRecord:
    _uuid(role_id)
    _uuid(graph_id)
    with command(session):
        _lock_graphs(session, [graph_id])
        _lock_role(session, role_id)
        return _record(session, _new_draft(session, role_id, graph_id))


def _insert_requirements(
    session: Session, version_id: UUID, rows: Sequence[Requirement]
) -> None:
    if rows:
        session.execute(
            insert(RoleRequirement),
            [
                {
                    "role_version_id": version_id,
                    "skill_id": r.skill_id,
                    "weight": r.weight,
                    "target": r.target,
                    "semester": r.semester,
                    "effort_minutes": r.effort_minutes,
                    "is_required": r.is_required,
                }
                for r in rows
            ],
        )


def clone_role_version(
    session: Session, source_id: UUID, graph_id: UUID
) -> RoleVersionRecord:
    _uuid(source_id)
    _uuid(graph_id)
    with command(session):
        source = _version(session, source_id)
        # Both graphs are locked before role/version; no graph lock after allocation.
        _lock_graphs(session, [source.graph_id, graph_id])
        _lock_role(session, source.role_id)
        session.execute(
            text("SELECT id FROM lockin.role_versions WHERE id=:id FOR NO KEY UPDATE"),
            {"id": source_id},
        )
        source = _version(session, source_id)
        rows = _requirements(session, source_id)
        draft = _new_draft(session, source.role_id, graph_id)
        _insert_requirements(session, draft.id, rows)
        return _record(session, draft)


def replace_role_requirements(
    session: Session,
    version_id: UUID,
    requirements: Sequence[Requirement],
    *,
    expected_revision: int,
) -> RoleVersionRecord:
    _uuid(version_id)
    _integer(expected_revision, MAX_REVISION, "revision_invalid")
    rows = validate_requirements(requirements)
    with command(session):
        version = _locked_version(session, version_id)
        _check_revision(version, expected_revision)
        if version.state != "draft":
            raise RoleError("draft_required")
        existing = set(
            session.scalars(
                select(Skill.id).where(Skill.id.in_([r.skill_id for r in rows]))
            )
        )
        if existing != {r.skill_id for r in rows}:
            raise RoleError("skill_missing")
        session.execute(
            delete(RoleRequirement).where(RoleRequirement.role_version_id == version_id)
        )
        _insert_requirements(session, version_id, rows)
        return _record(session, _advance(session, version, "draft"))


def _issues(session: Session, version: RoleVersion) -> tuple[ValidationIssue, ...]:
    issues = list(
        validate_mapping(
            _requirements(session, version.id), load_edges(session, version.graph_id)
        )
    )
    state = session.scalar(
        select(GraphVersion.state).where(GraphVersion.id == version.graph_id)
    )
    if state != "published":
        issues.insert(0, ValidationIssue("graph_unavailable"))
    return tuple(issues[:MAX_ISSUES])


def validate_role_version(
    session: Session, version_id: UUID
) -> tuple[ValidationIssue, ...]:
    _uuid(version_id)
    with command(session):
        return _issues(session, _locked_version(session, version_id))


def publish_role_version(
    session: Session,
    version_id: UUID,
    *,
    expected_revision: int,
    expected_current_id: UUID | None,
) -> RoleVersionRecord:
    _uuid(version_id)
    _integer(expected_revision, MAX_REVISION, "revision_invalid")
    if expected_current_id is not None:
        _uuid(expected_current_id)
    with command(session):
        version = _locked_version(session, version_id, expected_current_id)
        _check_revision(version, expected_revision)
        if version.state != "draft":
            raise RoleError("draft_required")
        current = session.scalar(
            select(RoleVersion.id).where(
                RoleVersion.role_id == version.role_id, RoleVersion.state == "published"
            )
        )
        if current != expected_current_id:
            raise RoleError("current_version_conflict")
        issues = _issues(session, version)
        if issues:
            raise RoleError(issues[0].code)
        if current is not None:
            old = _version(session, current)
            _check_revision(old, old.revision)
            _advance(session, old, "retired")
        return _record(session, _advance(session, version, "published"))


def retire_role_version(
    session: Session, version_id: UUID, *, expected_revision: int
) -> RoleVersionRecord:
    _uuid(version_id)
    _integer(expected_revision, MAX_REVISION, "revision_invalid")
    with command(session):
        version = _locked_version(session, version_id)
        _check_revision(version, expected_revision)
        if version.state != "published":
            raise RoleError("published_required")
        return _record(session, _advance(session, version, "retired"))


def get_role_version(
    session: Session, version_id: UUID, *, include_history: bool = False
) -> RoleVersionRecord | None:
    _uuid(version_id)
    if type(include_history) is not bool:
        raise RoleError("history_flag_invalid")
    with command(session):
        record = _record(session, _locked_version(session, version_id))
        return record if include_history or record.selectable else None


def list_published_roles(
    session: Session, *, cursor: str | None = None, limit: int = 20
) -> RolePage:
    _integer(limit, 100, "limit_invalid")
    after: UUID | None = None
    if cursor is not None:
        try:
            after = UUID(cursor)
        except (ValueError, TypeError, AttributeError):
            raise RoleError("cursor_invalid") from None
        if str(after) != cursor:
            raise RoleError("cursor_invalid")
    with command(session):
        query = (
            select(RoleVersion)
            .join(GraphVersion, GraphVersion.id == RoleVersion.graph_id)
            .where(RoleVersion.state == "published", GraphVersion.state == "published")
        )
        if after is not None:
            query = query.where(RoleVersion.role_id > after)
        versions = list(
            session.scalars(
                query.order_by(RoleVersion.role_id)
                .limit(limit + 1)
                .execution_options(populate_existing=True)
            )
        )
        records = tuple(_record(session, v) for v in versions[:limit])
        return RolePage(
            records, str(records[-1].role.id) if len(versions) > limit else None
        )


def load_role_snapshot(
    session: Session, version_id: UUID, *, include_history: bool = False
) -> RoleSnapshot:
    _uuid(version_id)
    if type(include_history) is not bool:
        raise RoleError("history_flag_invalid")
    with command(session):
        version = _locked_version(session, version_id)
        record = _record(session, version)
        if not record.selectable and (not include_history or version.state == "draft"):
            raise RoleError("role_unavailable")
        edges = tuple(load_edges(session, version.graph_id))
        topological(edges, tuple(r.skill_id for r in record.requirements))
        return RoleSnapshot(record, edges)
