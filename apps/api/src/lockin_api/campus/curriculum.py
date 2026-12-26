"""FR-25/FR-04, NFR-01/03/06: immutable curriculum subject versions and mappings.

Synthetic internal persistence. The caller owns the transaction, supplies a verified
actor and commits. Lock order is app_users -> institutions -> memberships. The owner row
serializes the subject limit and the version sequence. A mapping is an explicit
association; it carries no depth, confidence or mastery meaning.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
)
from sqlalchemy import and_, exists, func, insert, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from lockin_api.campus.models import (
    CurriculumSubject,
    Institution,
    Membership,
    SubjectSkill,
)
from lockin_api.campus.service import (
    DEFAULT_PAGE_LIMIT,
    CampusError,
    _lock_institution,
    _validate_limit,
    _validate_uuid,
)
from lockin_api.catalog.models import Skill

MAX_SUBJECT_SKILLS = 64
MAX_SUBJECTS = 256
MAX_SUBJECT_VERSION = 2147483647


class SubjectInput(BaseModel):
    """The source SubjectInput contract with the approved C4/C5 bounds."""

    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")
    title: Annotated[str, Field(min_length=1, max_length=200)]
    term: Annotated[int, Field(ge=1, le=8)]
    skill_ids: Annotated[tuple[UUID, ...], Field(max_length=MAX_SUBJECT_SKILLS)]

    @field_validator("title")
    @classmethod
    def visible(cls, title: str) -> str:
        if not title.strip() or "\x00" in title:
            raise ValueError("title_invalid")
        return title

    @field_validator("skill_ids")
    @classmethod
    def canonical_order(cls, ids: tuple[UUID, ...]) -> tuple[UUID, ...]:
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate_skill")
        return tuple(sorted(ids))


@dataclass(frozen=True, slots=True)
class Owner:
    """Exactly one of a student or an institution."""

    user_id: UUID | None
    institution_id: UUID | None


@dataclass(frozen=True, slots=True)
class SubjectVersion:
    id: UUID
    lineage_id: UUID
    institution_id: UUID | None
    title: str
    term: int
    version: int
    skill_ids: tuple[UUID, ...]
    created_at: datetime


@dataclass(frozen=True, slots=True)
class SubjectPage:
    items: tuple[SubjectVersion, ...]
    next_cursor: UUID | None


def validated(subject: SubjectInput) -> SubjectInput:
    """Revalidate, so model_construct or mutation cannot bypass the bounds."""
    try:
        return SubjectInput.model_validate(
            subject.model_dump(mode="python", warnings=False)
        )
    except (AttributeError, ValidationError):
        raise CampusError("subject_invalid") from None


def authorize_coordinator(session: Session, user_id: UUID, institution_id: UUID):
    """The caller holds the active user's row lock. Global roles are never consulted."""
    _validate_uuid(institution_id, "institution_id_invalid")
    status = _lock_institution(session, institution_id)
    membership = session.scalar(
        select(Membership.id)
        .where(
            Membership.institution_id == institution_id,
            Membership.user_id == user_id,
            Membership.status == "active",
            Membership.membership_role == "coordinator",
        )
        .with_for_update(key_share=True)
    )
    if membership is None:
        raise CampusError("coordinator_required")
    if status != "active":
        raise CampusError("institution_unavailable")


def lineage_owner(session: Session, lineage_id: UUID) -> Owner:
    """Resolve the immutable owner. The caller must authorize before disclosing it."""
    _validate_uuid(lineage_id, "subject_id_invalid")
    row = session.execute(
        select(CurriculumSubject.user_id, CurriculumSubject.institution_id).where(
            CurriculumSubject.id == lineage_id, CurriculumSubject.version == 1
        )
    ).one_or_none()
    if row is None:
        raise CampusError("subject_unavailable")
    return Owner(row.user_id, row.institution_id)


def _owned_by(owner: Owner) -> ColumnElement[bool]:
    if owner.user_id is not None:
        return CurriculumSubject.user_id == owner.user_id
    return CurriculumSubject.institution_id == owner.institution_id


def _visible_to(user_id: UUID) -> ColumnElement[bool]:
    """Own subjects, or an institution's through an effective membership in it."""
    return or_(
        CurriculumSubject.user_id == user_id,
        exists().where(
            and_(
                Membership.institution_id == CurriculumSubject.institution_id,
                Membership.user_id == user_id,
                Membership.status == "active",
                Institution.id == Membership.institution_id,
                Institution.status == "active",
            )
        ),
    )


def _records(
    session: Session, rows: Iterable[CurriculumSubject]
) -> tuple[SubjectVersion, ...]:
    """One mapping query for the whole bounded set; incomplete sets fail closed."""
    subjects = tuple(rows)
    skills: dict[UUID, list[UUID]] = {row.id: [] for row in subjects}
    if skills:
        for subject_id, skill_id in session.execute(
            select(SubjectSkill.subject_id, SubjectSkill.skill_id)
            .where(SubjectSkill.subject_id.in_(skills))
            .order_by(SubjectSkill.subject_id, SubjectSkill.skill_id)
        ):
            skills[subject_id].append(skill_id)
    if any(len(skills[row.id]) != row.skill_count for row in subjects):
        raise CampusError("mapping_incomplete")
    return tuple(
        SubjectVersion(
            row.id,
            row.lineage_id,
            row.institution_id,
            row.title,
            row.term,
            row.version,
            tuple(skills[row.id]),
            row.created_at,
        )
        for row in subjects
    )


def insert_version(
    session: Session,
    owner: Owner,
    subject: SubjectInput,
    *,
    lineage_id: UUID | None = None,
    expected_version: int = 0,
) -> SubjectVersion:
    """Append one complete version. The caller holds the owner row lock and savepoint."""
    if lineage_id is None:
        count = session.scalar(
            select(func.count()).where(_owned_by(owner), CurriculumSubject.version == 1)
        )
        if (count or 0) >= MAX_SUBJECTS:
            raise CampusError("subject_limit")
    else:
        if (
            type(expected_version) is not int
            or not 1 <= expected_version <= MAX_SUBJECT_VERSION
        ):
            raise CampusError("version_invalid")
        current = session.scalar(
            select(func.max(CurriculumSubject.version)).where(
                CurriculumSubject.lineage_id == lineage_id, _owned_by(owner)
            )
        )
        if current is None:
            raise CampusError("subject_unavailable")
        if current != expected_version:
            raise CampusError("stale_version")
        if current == MAX_SUBJECT_VERSION:
            raise CampusError("version_exhausted")
    if subject.skill_ids:
        known = session.scalar(
            select(func.count()).where(Skill.id.in_(subject.skill_ids))
        )
        if known != len(subject.skill_ids):
            raise CampusError("skill_missing")
    row = session.scalars(
        insert(CurriculumSubject)
        .values(
            lineage_id=lineage_id,  # NULL is resolved to the new id by the guard.
            user_id=owner.user_id,
            institution_id=owner.institution_id,
            title=subject.title,
            term=subject.term,
            version=expected_version + 1,
            skill_count=len(subject.skill_ids),
        )
        .returning(CurriculumSubject)
        .execution_options(populate_existing=True)
    ).one()
    if subject.skill_ids:
        session.execute(
            insert(SubjectSkill).values(
                [{"subject_id": row.id, "skill_id": s} for s in subject.skill_ids]
            )
        )
    return _records(session, (row,))[0]


def read_versions(
    session: Session, user_id: UUID, version_ids: tuple[UUID, ...]
) -> tuple[SubjectVersion, ...]:
    """Exact visible versions ordered by id. Unknown and foreign IDs look the same."""
    rows = session.scalars(
        select(CurriculumSubject)
        .where(CurriculumSubject.id.in_(version_ids), _visible_to(user_id))
        .order_by(CurriculumSubject.id)
        .execution_options(populate_existing=True)
    ).all()
    if len(rows) != len(set(version_ids)):
        raise CampusError("subject_unavailable")
    return _records(session, rows)


def current_versions(
    session: Session,
    user_id: UUID,
    *,
    institution_id: UUID | None = None,
    cursor: UUID | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
) -> SubjectPage:
    """The latest version of each subject, ordered by stable subject identity."""
    _validate_limit(limit)
    if institution_id is None:
        owned = CurriculumSubject.user_id == user_id
    else:
        _validate_uuid(institution_id, "institution_id_invalid")
        owned = and_(
            CurriculumSubject.institution_id == institution_id, _visible_to(user_id)
        )
    query = select(CurriculumSubject).where(owned)
    if cursor is not None:
        _validate_uuid(cursor, "cursor_invalid")
        query = query.where(CurriculumSubject.lineage_id > cursor)
    rows = session.scalars(
        query.ext(distinct_on(CurriculumSubject.lineage_id))
        .order_by(CurriculumSubject.lineage_id, CurriculumSubject.version.desc())
        .limit(limit + 1)
        .execution_options(populate_existing=True)
    ).all()
    items = _records(session, rows[:limit])
    return SubjectPage(items, items[-1].lineage_id if len(rows) > limit else None)


def version_history(
    session: Session,
    user_id: UUID,
    lineage_id: UUID,
    *,
    after_version: int = 0,
    limit: int = DEFAULT_PAGE_LIMIT,
) -> tuple[SubjectVersion, ...]:
    """Ascending versions of one subject; continue from the last returned version."""
    _validate_uuid(lineage_id, "subject_id_invalid")
    _validate_limit(limit)
    if type(after_version) is not int or not 0 <= after_version <= MAX_SUBJECT_VERSION:
        raise CampusError("cursor_invalid")
    rows = session.scalars(
        select(CurriculumSubject)
        .where(
            CurriculumSubject.lineage_id == lineage_id,
            CurriculumSubject.version > after_version,
            _visible_to(user_id),
        )
        .order_by(CurriculumSubject.version)
        .limit(limit)
        .execution_options(populate_existing=True)
    ).all()
    if not rows and after_version == 0:
        raise CampusError("subject_unavailable")
    return _records(session, rows)
