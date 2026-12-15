"""FR-25/28/NFR-01/03/06: synthetic institution and membership services.

Caller owns the outer transaction. Commands require a clean active Session with
READ COMMITTED isolation and own a SAVEPOINT. Canonical lock order is
app_users -> institutions -> memberships. No endpoint, runtime grant, RLS policy,
or curriculum table access is supplied here.
"""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import and_, insert, or_, select, text, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, SessionTransactionOrigin
from sqlalchemy.sql.elements import ColumnElement

from lockin_api.campus.models import Institution, Membership
from lockin_api.identity.models import AppUser

MAX_VERSION = 9223372036854775807
DEFAULT_PAGE_LIMIT = 20
MAX_PAGE_LIMIT = 100

SLUG_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
COHORT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")

INSTITUTION_STATUSES = frozenset({"active", "suspended", "retired"})
INSTITUTION_TRANSITIONS: dict[str, frozenset[str]] = {
    "active": frozenset({"suspended", "retired"}),
    "suspended": frozenset({"active", "retired"}),
    "retired": frozenset(),
}

MEMBERSHIP_STATUSES = frozenset({"pending", "active", "suspended", "revoked"})
MEMBERSHIP_TRANSITIONS: dict[str, frozenset[str]] = {
    "pending": frozenset({"active", "revoked"}),
    "active": frozenset({"suspended", "revoked"}),
    "suspended": frozenset({"active", "revoked"}),
    "revoked": frozenset(),
}
MEMBERSHIP_ROLES = frozenset({"student", "coordinator"})


class CampusError(ValueError):
    """Stable public-safe code; never expose SQL parameters or driver text."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class InstitutionRecord:
    id: UUID
    name: str
    slug: str
    status: str
    version: int
    created_at: datetime
    updated_at: datetime
    retired_at: datetime | None


@dataclass(frozen=True, slots=True)
class MembershipRecord:
    id: UUID
    institution_id: UUID
    user_id: UUID
    cohort: str
    membership_role: str
    status: str
    version: int
    created_at: datetime
    updated_at: datetime
    activated_at: datetime | None
    revoked_at: datetime | None


@dataclass(frozen=True, slots=True)
class EffectiveMembership:
    effective: bool
    membership: MembershipRecord | None
    institution_status: str | None
    user_status: str | None
    reason: str


@dataclass(frozen=True, slots=True)
class MembershipPage:
    items: tuple[MembershipRecord, ...]
    next_cursor: str | None


def _institution_record(row: Institution) -> InstitutionRecord:
    return InstitutionRecord(
        id=row.id,
        name=row.name,
        slug=row.slug,
        status=row.status,
        version=row.version,
        created_at=row.created_at,
        updated_at=row.updated_at,
        retired_at=row.retired_at,
    )


def _membership_record(row: Membership) -> MembershipRecord:
    return MembershipRecord(
        id=row.id,
        institution_id=row.institution_id,
        user_id=row.user_id,
        cohort=row.cohort,
        membership_role=row.membership_role,
        status=row.status,
        version=row.version,
        created_at=row.created_at,
        updated_at=row.updated_at,
        activated_at=row.activated_at,
        revoked_at=row.revoked_at,
    )


def validate_institution_name(name: str) -> None:
    if (
        not isinstance(name, str)
        or not name.strip()
        or len(name) > 200
        or "\x00" in name
    ):
        raise CampusError("institution_name_invalid")


def validate_institution_slug(slug: str) -> None:
    if (
        not isinstance(slug, str)
        or not 1 <= len(slug) <= 100
        or not SLUG_RE.fullmatch(slug)
    ):
        raise CampusError("institution_slug_invalid")


def validate_institution_status(status: str) -> None:
    if not isinstance(status, str) or status not in INSTITUTION_STATUSES:
        raise CampusError("institution_status_invalid")


def validate_institution_transition(current: str, target: str) -> None:
    validate_institution_status(target)
    if target not in INSTITUTION_TRANSITIONS.get(current, frozenset()):
        raise CampusError("institution_transition_invalid")


def validate_cohort(cohort: str) -> None:
    if (
        not isinstance(cohort, str)
        or not 1 <= len(cohort) <= 64
        or not COHORT_RE.fullmatch(cohort)
    ):
        raise CampusError("cohort_invalid")


def validate_membership_role(role: str) -> None:
    if not isinstance(role, str) or role not in MEMBERSHIP_ROLES:
        raise CampusError("membership_role_invalid")


def validate_membership_status(status: str) -> None:
    if not isinstance(status, str) or status not in MEMBERSHIP_STATUSES:
        raise CampusError("membership_status_invalid")


def validate_membership_transition(current: str, target: str) -> None:
    validate_membership_status(target)
    if target not in MEMBERSHIP_TRANSITIONS.get(current, frozenset()):
        raise CampusError("membership_transition_invalid")


def validate_version(expected_version: int) -> None:
    if type(expected_version) is not int or not 1 <= expected_version <= MAX_VERSION:
        raise CampusError("version_invalid")


def _validate_uuid(value: UUID, code: str) -> None:
    if type(value) is not UUID:
        raise CampusError(code)


def _validate_limit(limit: int) -> None:
    if type(limit) is not int or not 1 <= limit <= MAX_PAGE_LIMIT:
        raise CampusError("limit_invalid")


def _encode_cursor(created_at: datetime, row_id: UUID) -> str:
    return f"{created_at.astimezone(UTC).isoformat()}|{row_id}"


def _decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    if not isinstance(cursor, str) or cursor.count("|") != 1:
        raise CampusError("cursor_invalid")
    ts_part, id_part = cursor.split("|", 1)
    try:
        timestamp = datetime.fromisoformat(ts_part)
        row_id = UUID(id_part)
    except ValueError:
        raise CampusError("cursor_invalid") from None
    if timestamp.tzinfo is None or str(row_id) != id_part:
        raise CampusError("cursor_invalid")
    return timestamp, row_id


def _bounded_timeout(current_ms: int, limit_ms: int) -> str:
    return str(min(current_ms, limit_ms) if current_ms else limit_ms) + "ms"


def _map_integrity_error(error: IntegrityError) -> CampusError:
    orig = error.orig
    sqlstate = getattr(orig, "sqlstate", None)
    constraint = getattr(getattr(orig, "diag", None), "constraint_name", None)
    if sqlstate == "23505":
        if constraint == "uq_institutions_slug":
            return CampusError("institution_conflict")
        if constraint == "uq_memberships_nonterminal_pair":
            return CampusError("membership_conflict")
        return CampusError("persistence_conflict")
    if sqlstate == "23503":
        return CampusError("reference_missing")
    return CampusError("persistence_conflict")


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
        raise CampusError("clean_transaction_required")
    try:
        with session.begin_nested():
            if session.scalar(text("SHOW transaction_isolation")) != "read committed":
                raise CampusError("isolation_unsupported")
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
                session.execute(
                    text("SELECT set_config(:name,:value,true)"),
                    {"name": name, "value": _bounded_timeout(current, limit)},
                )
            yield
            for name, value in zip(
                ("lock_timeout", "statement_timeout"), previous[:2], strict=True
            ):
                session.execute(
                    text("SELECT set_config(:name,:value,true)"),
                    {"name": name, "value": value},
                )
    except IntegrityError as error:
        raise _map_integrity_error(error) from None
    except SQLAlchemyError:
        raise CampusError("persistence_conflict") from None


def _lock_user(session: Session, user_id: UUID) -> str | None:
    return session.scalar(
        text("SELECT status FROM lockin.app_users WHERE id=:id FOR NO KEY UPDATE"),
        {"id": user_id},
    )


def _lock_institution(session: Session, institution_id: UUID) -> str | None:
    return session.scalar(
        text("SELECT status FROM lockin.institutions WHERE id=:id FOR NO KEY UPDATE"),
        {"id": institution_id},
    )


def _resolve_and_lock_membership(
    session: Session, membership_id: UUID
) -> tuple[str | None, str | None, Membership | None]:
    pair = session.execute(
        text("SELECT user_id, institution_id FROM lockin.memberships WHERE id=:id"),
        {"id": membership_id},
    ).one_or_none()
    if pair is None:
        return None, None, None
    # Canonical global lock order: app_users -> institutions -> memberships.
    user_status = _lock_user(session, pair.user_id)
    institution_status = _lock_institution(session, pair.institution_id)
    membership = session.scalar(
        select(Membership)
        .where(Membership.id == membership_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    return user_status, institution_status, membership


# ---------------------------------------------------------------------------
# Institution management
# ---------------------------------------------------------------------------


def create_institution(session: Session, *, name: str, slug: str) -> InstitutionRecord:
    validate_institution_name(name)
    validate_institution_slug(slug)
    with command(session):
        row = session.scalars(
            insert(Institution)
            .values(name=name, slug=slug)
            .returning(Institution)
            .execution_options(populate_existing=True)
        ).one()
        return _institution_record(row)


def get_institution(session: Session, institution_id: UUID) -> InstitutionRecord | None:
    _validate_uuid(institution_id, "institution_id_invalid")
    with command(session):
        row = session.scalar(
            select(Institution)
            .where(Institution.id == institution_id)
            .execution_options(populate_existing=True)
        )
        return _institution_record(row) if row is not None else None


def get_institution_by_slug(session: Session, slug: str) -> InstitutionRecord | None:
    validate_institution_slug(slug)
    with command(session):
        row = session.scalar(
            select(Institution)
            .where(Institution.slug == slug)
            .execution_options(populate_existing=True)
        )
        return _institution_record(row) if row is not None else None


def update_institution(
    session: Session,
    institution_id: UUID,
    *,
    name: str,
    expected_version: int,
) -> InstitutionRecord:
    _validate_uuid(institution_id, "institution_id_invalid")
    validate_institution_name(name)
    validate_version(expected_version)
    with command(session):
        current = session.scalar(
            select(Institution)
            .where(Institution.id == institution_id)
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )
        if current is None:
            raise CampusError("institution_missing")
        if current.status == "retired":
            raise CampusError("institution_retired")
        if current.version != expected_version:
            raise CampusError("stale_version")
        if current.version == MAX_VERSION:
            raise CampusError("version_exhausted")
        row = session.scalars(
            update(Institution)
            .where(Institution.id == institution_id)
            .values(name=name, version=expected_version + 1)
            .returning(Institution)
            .execution_options(populate_existing=True)
        ).one()
        return _institution_record(row)


def transition_institution(
    session: Session,
    institution_id: UUID,
    target_status: str,
    *,
    expected_version: int,
) -> InstitutionRecord:
    _validate_uuid(institution_id, "institution_id_invalid")
    validate_institution_status(target_status)
    validate_version(expected_version)
    with command(session):
        current = session.scalar(
            select(Institution)
            .where(Institution.id == institution_id)
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )
        if current is None:
            raise CampusError("institution_missing")
        if current.version != expected_version:
            raise CampusError("stale_version")
        validate_institution_transition(current.status, target_status)
        if current.version == MAX_VERSION:
            raise CampusError("version_exhausted")
        row = session.scalars(
            update(Institution)
            .where(Institution.id == institution_id)
            .values(status=target_status, version=expected_version + 1)
            .returning(Institution)
            .execution_options(populate_existing=True)
        ).one()
        return _institution_record(row)


def suspend_institution(
    session: Session, institution_id: UUID, *, expected_version: int
) -> InstitutionRecord:
    return transition_institution(
        session, institution_id, "suspended", expected_version=expected_version
    )


def reinstate_institution(
    session: Session, institution_id: UUID, *, expected_version: int
) -> InstitutionRecord:
    return transition_institution(
        session, institution_id, "active", expected_version=expected_version
    )


def retire_institution(
    session: Session, institution_id: UUID, *, expected_version: int
) -> InstitutionRecord:
    return transition_institution(
        session, institution_id, "retired", expected_version=expected_version
    )


# ---------------------------------------------------------------------------
# Membership management
# ---------------------------------------------------------------------------


def create_pending_membership(
    session: Session,
    *,
    institution_id: UUID,
    user_id: UUID,
    cohort: str,
    membership_role: str = "student",
) -> MembershipRecord:
    _validate_uuid(institution_id, "institution_id_invalid")
    _validate_uuid(user_id, "user_id_invalid")
    validate_cohort(cohort)
    validate_membership_role(membership_role)
    with command(session):
        user_status = _lock_user(session, user_id)
        if user_status is None:
            raise CampusError("user_missing")
        if user_status != "active":
            raise CampusError("user_unavailable")
        institution_status = _lock_institution(session, institution_id)
        if institution_status is None:
            raise CampusError("institution_missing")
        if institution_status != "active":
            raise CampusError("institution_unavailable")
        row = session.scalars(
            insert(Membership)
            .values(
                institution_id=institution_id,
                user_id=user_id,
                cohort=cohort,
                membership_role=membership_role,
            )
            .returning(Membership)
            .execution_options(populate_existing=True)
        ).one()
        return _membership_record(row)


def transition_membership(
    session: Session,
    membership_id: UUID,
    target_status: str,
    *,
    expected_version: int,
) -> MembershipRecord:
    _validate_uuid(membership_id, "membership_id_invalid")
    validate_membership_status(target_status)
    validate_version(expected_version)
    with command(session):
        user_status, institution_status, current = _resolve_and_lock_membership(
            session, membership_id
        )
        if current is None:
            raise CampusError("membership_missing")
        if current.version != expected_version:
            raise CampusError("stale_version")
        validate_membership_transition(current.status, target_status)
        if target_status == "active":
            if user_status != "active":
                raise CampusError("user_unavailable")
            if institution_status != "active":
                raise CampusError("institution_unavailable")
        if current.version == MAX_VERSION:
            raise CampusError("version_exhausted")
        row = session.scalars(
            update(Membership)
            .where(Membership.id == membership_id)
            .values(status=target_status, version=expected_version + 1)
            .returning(Membership)
            .execution_options(populate_existing=True)
        ).one()
        return _membership_record(row)


def activate_membership(
    session: Session, membership_id: UUID, *, expected_version: int
) -> MembershipRecord:
    _validate_uuid(membership_id, "membership_id_invalid")
    validate_version(expected_version)
    with command(session):
        user_status, institution_status, current = _resolve_and_lock_membership(
            session, membership_id
        )
        if current is None:
            raise CampusError("membership_missing")
        if current.version != expected_version:
            raise CampusError("stale_version")
        if current.status != "pending":
            raise CampusError("membership_transition_invalid")
        if user_status != "active":
            raise CampusError("user_unavailable")
        if institution_status != "active":
            raise CampusError("institution_unavailable")
        if current.version == MAX_VERSION:
            raise CampusError("version_exhausted")
        row = session.scalars(
            update(Membership)
            .where(Membership.id == membership_id)
            .values(status="active", version=expected_version + 1)
            .returning(Membership)
            .execution_options(populate_existing=True)
        ).one()
        return _membership_record(row)


def suspend_membership(
    session: Session, membership_id: UUID, *, expected_version: int
) -> MembershipRecord:
    return transition_membership(
        session, membership_id, "suspended", expected_version=expected_version
    )


def reinstate_membership(
    session: Session, membership_id: UUID, *, expected_version: int
) -> MembershipRecord:
    _validate_uuid(membership_id, "membership_id_invalid")
    validate_version(expected_version)
    with command(session):
        user_status, institution_status, current = _resolve_and_lock_membership(
            session, membership_id
        )
        if current is None:
            raise CampusError("membership_missing")
        if current.version != expected_version:
            raise CampusError("stale_version")
        if current.status != "suspended":
            raise CampusError("membership_transition_invalid")
        if user_status != "active":
            raise CampusError("user_unavailable")
        if institution_status != "active":
            raise CampusError("institution_unavailable")
        if current.version == MAX_VERSION:
            raise CampusError("version_exhausted")
        row = session.scalars(
            update(Membership)
            .where(Membership.id == membership_id)
            .values(status="active", version=expected_version + 1)
            .returning(Membership)
            .execution_options(populate_existing=True)
        ).one()
        return _membership_record(row)


def revoke_membership(
    session: Session, membership_id: UUID, *, expected_version: int
) -> MembershipRecord:
    return transition_membership(
        session, membership_id, "revoked", expected_version=expected_version
    )


def update_membership_assignment(
    session: Session,
    membership_id: UUID,
    *,
    expected_version: int,
    cohort: str | None = None,
    membership_role: str | None = None,
) -> MembershipRecord:
    _validate_uuid(membership_id, "membership_id_invalid")
    validate_version(expected_version)
    if cohort is None and membership_role is None:
        raise CampusError("update_empty")
    if cohort is not None:
        validate_cohort(cohort)
    if membership_role is not None:
        validate_membership_role(membership_role)
    with command(session):
        user_status, institution_status, current = _resolve_and_lock_membership(
            session, membership_id
        )
        if current is None:
            raise CampusError("membership_missing")
        if current.status == "revoked":
            raise CampusError("membership_revoked")
        if current.version != expected_version:
            raise CampusError("stale_version")
        if user_status != "active":
            raise CampusError("user_unavailable")
        if institution_status != "active":
            raise CampusError("institution_unavailable")
        if current.version == MAX_VERSION:
            raise CampusError("version_exhausted")
        values: dict[str, object] = {"version": expected_version + 1}
        if cohort is not None:
            values["cohort"] = cohort
        if membership_role is not None:
            values["membership_role"] = membership_role
        row = session.scalars(
            update(Membership)
            .where(Membership.id == membership_id)
            .values(**values)
            .returning(Membership)
            .execution_options(populate_existing=True)
        ).one()
        return _membership_record(row)


def get_membership(session: Session, membership_id: UUID) -> MembershipRecord | None:
    _validate_uuid(membership_id, "membership_id_invalid")
    with command(session):
        row = session.scalar(
            select(Membership)
            .where(Membership.id == membership_id)
            .execution_options(populate_existing=True)
        )
        return _membership_record(row) if row is not None else None


def evaluate_effective_membership(
    session: Session, membership_id: UUID
) -> EffectiveMembership:
    """Evaluate active affiliation without cascading mutations to stored rows."""
    _validate_uuid(membership_id, "membership_id_invalid")
    with command(session):
        user_status, institution_status, current = _resolve_and_lock_membership(
            session, membership_id
        )
        if current is None:
            return EffectiveMembership(
                effective=False,
                membership=None,
                institution_status=None,
                user_status=None,
                reason="membership_missing",
            )
        record = _membership_record(current)
        if user_status != "active":
            return EffectiveMembership(
                effective=False,
                membership=record,
                institution_status=institution_status,
                user_status=user_status,
                reason="user_unavailable",
            )
        if institution_status != "active":
            return EffectiveMembership(
                effective=False,
                membership=record,
                institution_status=institution_status,
                user_status=user_status,
                reason="institution_unavailable",
            )
        if current.status != "active":
            return EffectiveMembership(
                effective=False,
                membership=record,
                institution_status=institution_status,
                user_status=user_status,
                reason="membership_inactive",
            )
        return EffectiveMembership(
            effective=True,
            membership=record,
            institution_status=institution_status,
            user_status=user_status,
            reason="active",
        )


def _paginated_memberships(
    session: Session,
    predicates: list[ColumnElement[bool]],
    *,
    effective_only: bool,
    cursor: str | None,
    limit: int,
) -> MembershipPage:
    _validate_limit(limit)
    cursor_pair = _decode_cursor(cursor) if cursor is not None else None
    statement = select(Membership)
    if effective_only:
        statement = statement.join(
            Institution, Institution.id == Membership.institution_id
        ).join(AppUser, AppUser.id == Membership.user_id)
        predicates.extend(
            [
                Institution.status == "active",
                AppUser.status == "active",
                Membership.status == "active",
            ]
        )
    if cursor_pair is not None:
        cursor_ts, cursor_id = cursor_pair
        predicates.append(
            or_(
                Membership.created_at > cursor_ts,
                and_(
                    Membership.created_at == cursor_ts,
                    Membership.id > cursor_id,
                ),
            )
        )
    if predicates:
        statement = statement.where(*predicates)
    rows = list(
        session.scalars(
            statement.order_by(Membership.created_at.asc(), Membership.id.asc())
            .limit(limit + 1)
            .execution_options(populate_existing=True)
        ).all()
    )
    has_more = len(rows) > limit
    items = tuple(_membership_record(row) for row in rows[:limit])
    next_cursor = (
        _encode_cursor(items[-1].created_at, items[-1].id) if has_more else None
    )
    return MembershipPage(items=items, next_cursor=next_cursor)


def list_user_memberships(
    session: Session,
    user_id: UUID,
    *,
    status: str | None = None,
    effective_only: bool = False,
    cursor: str | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
) -> MembershipPage:
    _validate_uuid(user_id, "user_id_invalid")
    if status is not None:
        validate_membership_status(status)
    _validate_limit(limit)
    if cursor is not None:
        _decode_cursor(cursor)
    if effective_only and status is not None and status != "active":
        return MembershipPage(items=(), next_cursor=None)
    with command(session):
        predicates: list[ColumnElement[bool]] = [Membership.user_id == user_id]
        if status is not None:
            predicates.append(Membership.status == status)
        return _paginated_memberships(
            session,
            predicates,
            effective_only=effective_only,
            cursor=cursor,
            limit=limit,
        )


def list_institution_memberships(
    session: Session,
    institution_id: UUID,
    *,
    cohort: str | None = None,
    membership_role: str | None = None,
    status: str | None = None,
    effective_only: bool = False,
    cursor: str | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
) -> MembershipPage:
    _validate_uuid(institution_id, "institution_id_invalid")
    if cohort is not None:
        validate_cohort(cohort)
    if membership_role is not None:
        validate_membership_role(membership_role)
    if status is not None:
        validate_membership_status(status)
    _validate_limit(limit)
    if cursor is not None:
        _decode_cursor(cursor)
    if effective_only and status is not None and status != "active":
        return MembershipPage(items=(), next_cursor=None)
    with command(session):
        predicates: list[ColumnElement[bool]] = [
            Membership.institution_id == institution_id
        ]
        if cohort is not None:
            predicates.append(Membership.cohort == cohort)
        if membership_role is not None:
            predicates.append(Membership.membership_role == membership_role)
        if status is not None:
            predicates.append(Membership.status == status)
        return _paginated_memberships(
            session,
            predicates,
            effective_only=effective_only,
            cursor=cursor,
            limit=limit,
        )
