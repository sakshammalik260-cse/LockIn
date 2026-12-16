"""FR-05/06/17/NFR-06/09: internal draft catalog, never a public content reader.

Lock order: author (creation only) -> graph -> item -> version. JSON graph IDs
are pinned per version; changing graph requires cloning. Every write validates
the candidate body and complete taught map before any persisted mutation.
"""

import re
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.orm import Session

from lockin_api.catalog import roles
from lockin_api.catalog.content_payloads import (
    KINDS,
    ContentError,
    Envelope,
    PaperPayload,
    VideoPayload,
    content_references,
    validate_payload,
    validate_url,
)
from lockin_api.catalog.graph import load_edges, topological
from lockin_api.catalog.models import ContentItem, ContentSkill, ContentVersion, Skill

MAX_REVISION = 9223372036854775807
MAX_VERSION = 2147483647


@dataclass(frozen=True, slots=True)
class TaughtSkill:
    skill_id: UUID
    weight: Decimal = Decimal(1)


@dataclass(frozen=True, slots=True)
class ContentItemRecord:
    id: UUID
    kind: str
    slug: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class ContentDraft:
    id: UUID
    item: ContentItemRecord
    version: int
    revision: int
    title: str
    body: Envelope
    license: str
    source_url: str | None
    author_id: UUID | None
    created_at: datetime
    skills: tuple[TaughtSkill, ...]
    state: str = "draft"


@dataclass(frozen=True, slots=True)
class ContentPage:
    items: tuple[ContentItemRecord, ...]
    next_cursor: str | None


@dataclass(frozen=True, slots=True)
class ContentHistory:
    items: tuple[ContentDraft, ...]
    next_cursor: str | None


@contextmanager
def command(session: Session) -> Iterator[None]:
    # Reuse the established catalog unit-of-work contract, not a second Session.
    try:
        with roles.command(session):
            yield
    except roles.RoleError as error:
        raise ContentError(error.code) from None


def _uuid(identifier: UUID) -> None:
    if type(identifier) is not UUID:
        raise ContentError("identifier_invalid")


def _integer(value: int, maximum: int, code: str) -> None:
    if type(value) is not int or not 1 <= value <= maximum:
        raise ContentError(code)


def validate_taught_skills(skills: Sequence[TaughtSkill]) -> tuple[TaughtSkill, ...]:
    if not 1 <= len(skills) <= 256:
        raise ContentError("taught_skill_limit")
    seen: set[UUID] = set()
    for skill in skills:
        if not isinstance(skill, TaughtSkill):
            raise ContentError("taught_skill_invalid")
        _uuid(skill.skill_id)
        if skill.skill_id in seen:
            raise ContentError("duplicate_taught_skill")
        seen.add(skill.skill_id)
        value = skill.weight
        if not isinstance(value, Decimal) or not value.is_finite():
            raise ContentError("weight_invalid")
        if not Decimal("0.000001") <= value <= Decimal("999999.999999"):
            raise ContentError("weight_range")
        exponent = value.as_tuple().exponent
        if not isinstance(exponent, int) or exponent < -6:
            raise ContentError("weight_precision")
    return tuple(sorted(skills, key=lambda skill: skill.skill_id))


def _metadata(title: str, license: str, source_url: str | None) -> None:
    for value, maximum in ((title, 200), (license, 200)):
        if (
            not isinstance(value, str)
            or not value.strip()
            or len(value) > maximum
            or "\x00" in value
        ):
            raise ContentError("metadata_invalid")
    try:
        validate_url(source_url)
    except ValueError:
        raise ContentError("source_url_invalid") from None


def _item(session: Session, item_id: UUID) -> ContentItemRecord:
    row = session.execute(
        select(
            ContentItem.id, ContentItem.kind, ContentItem.slug, ContentItem.created_at
        ).where(ContentItem.id == item_id)
    ).one_or_none()
    if row is None:
        raise ContentError("item_missing")
    return ContentItemRecord(*row)


def _version(session: Session, version_id: UUID) -> ContentVersion:
    row = session.scalar(
        select(ContentVersion)
        .where(ContentVersion.id == version_id)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise ContentError("content_version_missing")
    return row


def _skills(session: Session, version_id: UUID) -> tuple[TaughtSkill, ...]:
    rows = session.execute(
        select(ContentSkill.skill_id, ContentSkill.weight)
        .where(ContentSkill.content_version_id == version_id)
        .order_by(ContentSkill.skill_id)
        .limit(257)
    ).all()
    return validate_taught_skills(tuple(TaughtSkill(*row) for row in rows))


def _record(session: Session, version: ContentVersion) -> ContentDraft:
    item = _item(session, version.item_id)
    return ContentDraft(
        version.id,
        item,
        version.version,
        version.revision,
        version.title,
        validate_payload(item.kind, version.body),
        version.license,
        version.source_url,
        version.author_id,
        version.created_at,
        _skills(session, version.id),
        version.state,
    )


def _lock_author(session: Session, author_id: UUID) -> None:
    _uuid(author_id)
    if (
        session.scalar(
            text("SELECT id FROM lockin.app_users WHERE id=:id FOR NO KEY UPDATE"),
            {"id": author_id},
        )
        is None
    ):
        raise ContentError("author_missing")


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
            raise ContentError("graph_missing")


def _lock_item(session: Session, item_id: UUID) -> None:
    if (
        session.scalar(
            text("SELECT id FROM lockin.content_items WHERE id=:id FOR NO KEY UPDATE"),
            {"id": item_id},
        )
        is None
    ):
        raise ContentError("item_missing")


def _locked_version(session: Session, version_id: UUID) -> ContentVersion:
    version = _version(session, version_id)
    kind = _item(session, version.item_id).kind
    payload = validate_payload(kind, version.body)
    _lock_graphs(session, [payload.graph_id])
    _lock_item(session, version.item_id)
    session.execute(
        text("SELECT id FROM lockin.content_versions WHERE id=:id FOR NO KEY UPDATE"),
        {"id": version_id},
    )
    return _version(session, version_id)


def _validate_references(
    session: Session,
    payload: Envelope,
    skills: Sequence[TaughtSkill],
    *,
    title: str,
    license: str,
    source_url: str | None,
) -> None:
    taught = {r.skill_id for r in skills}
    objectives = {
        identifier
        for objective in payload.objectives
        for identifier in objective.skill_ids
    }
    if not objectives <= taught:
        raise ContentError("objective_not_taught")
    all_skills = taught | set(payload.prerequisite_skill_ids)
    existing = set(session.scalars(select(Skill.id).where(Skill.id.in_(all_skills))))
    if existing != all_skills:
        raise ContentError("skill_missing")
    # Prerequisites describe gates, not invented edges or automatically taught tags.
    topological(load_edges(session, payload.graph_id), payload.prerequisite_skill_ids)
    references = content_references(payload)
    if references:
        rows = session.execute(
            select(ContentVersion.id, ContentItem.kind)
            .join(ContentItem, ContentItem.id == ContentVersion.item_id)
            .where(ContentVersion.id.in_({identifier for identifier, _ in references}))
        ).all()
        kinds = dict(rows)
        if any(
            kinds.get(identifier) not in allowed for identifier, allowed in references
        ):
            raise ContentError("content_reference_invalid")
    if (
        isinstance(payload, (PaperPayload, VideoPayload))
        and payload.source_url != source_url
    ):
        raise ContentError("source_metadata_conflict")
    if isinstance(payload, PaperPayload) and (
        payload.title != title or payload.license != license
    ):
        raise ContentError("paper_metadata_conflict")


def create_content_item(session: Session, *, kind: str, slug: str) -> ContentItemRecord:
    if not isinstance(kind, str) or kind not in KINDS:
        raise ContentError("kind_invalid")
    if (
        not isinstance(slug, str)
        or not 1 <= len(slug) <= 100
        or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug)
    ):
        raise ContentError("slug_invalid")
    with command(session):
        identifier = session.scalar(
            insert(ContentItem).values(kind=kind, slug=slug).returning(ContentItem.id)
        )
        assert identifier is not None
        return _item(session, identifier)


def _insert_skills(
    session: Session, version_id: UUID, skills: Sequence[TaughtSkill]
) -> None:
    session.execute(
        insert(ContentSkill),
        [
            {
                "content_version_id": version_id,
                "skill_id": skill.skill_id,
                "weight": skill.weight,
            }
            for skill in skills
        ],
    )


def _new_draft(
    session: Session,
    item_id: UUID,
    author_id: UUID,
    *,
    title: str,
    payload: Envelope,
    license: str,
    source_url: str | None,
    skills: Sequence[TaughtSkill],
) -> ContentDraft:
    maximum = (
        session.scalar(
            select(func.max(ContentVersion.version)).where(
                ContentVersion.item_id == item_id
            )
        )
        or 0
    )
    if maximum >= MAX_VERSION:
        raise ContentError("version_exhausted")
    row = session.scalars(
        insert(ContentVersion)
        .values(
            item_id=item_id,
            author_id=author_id,
            version=maximum + 1,
            title=title,
            body=payload.model_dump(mode="json"),
            license=license,
            source_url=source_url,
        )
        .returning(ContentVersion)
    ).one()
    _insert_skills(session, row.id, skills)
    return _record(session, row)


def create_content_draft(
    session: Session,
    item_id: UUID,
    *,
    author_id: UUID,
    title: str,
    body: Mapping[str, object],
    license: str,
    skills: Sequence[TaughtSkill],
    source_url: str | None = None,
) -> ContentDraft:
    _uuid(item_id)
    _uuid(author_id)
    _metadata(title, license, source_url)
    taught = validate_taught_skills(skills)
    with command(session):
        payload = validate_payload(_item(session, item_id).kind, body)
        _lock_author(session, author_id)
        _lock_graphs(session, [payload.graph_id])
        _lock_item(session, item_id)
        _validate_references(
            session,
            payload,
            taught,
            title=title,
            license=license,
            source_url=source_url,
        )
        return _new_draft(
            session,
            item_id,
            author_id,
            title=title,
            payload=payload,
            license=license,
            source_url=source_url,
            skills=taught,
        )


def clone_content_version(
    session: Session, source_id: UUID, *, author_id: UUID, graph_id: UUID | None = None
) -> ContentDraft:
    _uuid(source_id)
    _uuid(author_id)
    if graph_id is not None:
        _uuid(graph_id)
    with command(session):
        source = _version(session, source_id)
        kind = _item(session, source.item_id).kind
        original = validate_payload(kind, source.body)
        _lock_author(session, author_id)
        _lock_graphs(session, [original.graph_id, graph_id or original.graph_id])
        _lock_item(session, source.item_id)
        session.execute(
            text(
                "SELECT id FROM lockin.content_versions WHERE id=:id FOR NO KEY UPDATE"
            ),
            {"id": source_id},
        )
        source = _version(session, source_id)
        body = dict(source.body)
        body["graph_id"] = str(graph_id or original.graph_id)
        payload = validate_payload(kind, body)
        skills = _skills(session, source_id)
        _validate_references(
            session,
            payload,
            skills,
            title=source.title,
            license=source.license,
            source_url=source.source_url,
        )
        return _new_draft(
            session,
            source.item_id,
            author_id,
            title=source.title,
            payload=payload,
            license=source.license,
            source_url=source.source_url,
            skills=skills,
        )


def update_content_draft(
    session: Session,
    version_id: UUID,
    *,
    expected_revision: int,
    title: str,
    body: Mapping[str, object],
    license: str,
    source_url: str | None = None,
    skills: Sequence[TaughtSkill] | None = None,
) -> ContentDraft:
    """Optional full taught-map replacement is atomic with metadata/body replacement."""
    _uuid(version_id)
    _integer(expected_revision, MAX_REVISION, "revision_invalid")
    _metadata(title, license, source_url)
    supplied = validate_taught_skills(skills) if skills is not None else None
    with command(session):
        version = _locked_version(session, version_id)
        if version.revision != expected_revision:
            raise ContentError("stale_revision")
        if version.revision == MAX_REVISION:
            raise ContentError("revision_exhausted")
        if version.state not in {"draft", "review", "approved"}:
            raise ContentError("draft_required")
        payload = validate_payload(_item(session, version.item_id).kind, body)
        if str(payload.graph_id) != version.body["graph_id"]:
            raise ContentError("graph_pinned")
        taught = supplied if supplied is not None else _skills(session, version_id)
        _validate_references(
            session,
            payload,
            taught,
            title=title,
            license=license,
            source_url=source_url,
        )
        row = session.scalars(
            update(ContentVersion)
            .where(
                ContentVersion.id == version_id,
                ContentVersion.revision == expected_revision,
            )
            .values(
                title=title,
                body=payload.model_dump(mode="json"),
                license=license,
                source_url=source_url,
                revision=expected_revision + 1,
                state="draft",
                review_revision=None,
                review_fingerprint=None,
            )
            .returning(ContentVersion)
            .execution_options(populate_existing=True)
        ).one_or_none()
        if row is None:
            raise ContentError("stale_revision")
        if supplied is not None:
            session.execute(
                delete(ContentSkill).where(
                    ContentSkill.content_version_id == version_id
                )
            )
            _insert_skills(session, version_id, taught)
        return _record(session, row)


def replace_content_skills(
    session: Session,
    version_id: UUID,
    skills: Sequence[TaughtSkill],
    *,
    expected_revision: int,
) -> ContentDraft:
    _uuid(version_id)
    _integer(expected_revision, MAX_REVISION, "revision_invalid")
    taught = validate_taught_skills(skills)
    with command(session):
        version = _locked_version(session, version_id)
        if version.revision != expected_revision:
            raise ContentError("stale_revision")
        if version.revision == MAX_REVISION:
            raise ContentError("revision_exhausted")
        if version.state not in {"draft", "review", "approved"}:
            raise ContentError("draft_required")
        payload = validate_payload(_item(session, version.item_id).kind, version.body)
        _validate_references(
            session,
            payload,
            taught,
            title=version.title,
            license=version.license,
            source_url=version.source_url,
        )
        row = session.scalars(
            update(ContentVersion)
            .where(
                ContentVersion.id == version_id,
                ContentVersion.revision == expected_revision,
            )
            .values(
                revision=expected_revision + 1,
                state="draft",
                review_revision=None,
                review_fingerprint=None,
            )
            .returning(ContentVersion)
            .execution_options(populate_existing=True)
        ).one_or_none()
        if row is None:
            raise ContentError("stale_revision")
        session.execute(
            delete(ContentSkill).where(ContentSkill.content_version_id == version_id)
        )
        _insert_skills(session, version_id, taught)
        return _record(session, row)


def validate_content_draft(session: Session, version_id: UUID) -> ContentDraft:
    _uuid(version_id)
    with command(session):
        version = _locked_version(session, version_id)
        record = _record(session, version)
        _validate_references(
            session,
            record.body,
            record.skills,
            title=record.title,
            license=record.license,
            source_url=record.source_url,
        )
        return record


def get_content_draft(session: Session, version_id: UUID) -> ContentDraft:
    _uuid(version_id)
    with command(session):
        return _record(session, _locked_version(session, version_id))


def _cursor(cursor: str | None) -> UUID | None:
    if cursor is None:
        return None
    try:
        identifier = UUID(cursor)
    except (ValueError, TypeError, AttributeError):
        raise ContentError("cursor_invalid") from None
    if str(identifier) != cursor:
        raise ContentError("cursor_invalid")
    return identifier


def list_content_items(
    session: Session,
    *,
    kind: str | None = None,
    skill_id: UUID | None = None,
    cursor: str | None = None,
    limit: int = 20,
) -> ContentPage:
    _integer(limit, 100, "limit_invalid")
    after = _cursor(cursor)
    if kind is not None and (not isinstance(kind, str) or kind not in KINDS):
        raise ContentError("kind_invalid")
    if skill_id is not None:
        _uuid(skill_id)
    with command(session):
        query = select(ContentItem)
        if kind is not None:
            query = query.where(ContentItem.kind == kind)
        if after is not None:
            query = query.where(ContentItem.id > after)
        if skill_id is not None:
            query = query.where(
                select(ContentSkill.skill_id)
                .join(
                    ContentVersion, ContentVersion.id == ContentSkill.content_version_id
                )
                .where(
                    ContentVersion.item_id == ContentItem.id,
                    ContentSkill.skill_id == skill_id,
                )
                .exists()
            )
        rows = list(session.scalars(query.order_by(ContentItem.id).limit(limit + 1)))
        items = tuple(
            ContentItemRecord(r.id, r.kind, r.slug, r.created_at) for r in rows[:limit]
        )
        return ContentPage(items, str(items[-1].id) if len(rows) > limit else None)


def list_content_versions(
    session: Session, item_id: UUID, *, cursor: str | None = None, limit: int = 20
) -> ContentHistory:
    _uuid(item_id)
    _integer(limit, 100, "limit_invalid")
    # Per-item semantic version is immutable, positive and strictly allocated.
    after = 0
    if cursor is not None:
        if not isinstance(cursor, str) or not re.fullmatch(r"[1-9][0-9]{0,9}", cursor):
            raise ContentError("cursor_invalid")
        after = int(cursor)
        _integer(after, MAX_VERSION, "cursor_invalid")
    with command(session):
        _lock_item(session, item_id)
        rows = list(
            session.scalars(
                select(ContentVersion)
                .where(
                    ContentVersion.item_id == item_id, ContentVersion.version > after
                )
                .order_by(ContentVersion.version)
                .limit(limit + 1)
                .execution_options(populate_existing=True)
            )
        )
        return ContentHistory(
            tuple(_record(session, r) for r in rows[:limit]),
            str(rows[limit - 1].version) if len(rows) > limit else None,
        )
