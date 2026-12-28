"""FR-27: projects-owned persistence primitives for portfolio artifacts and share links."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, insert, select, text, tuple_, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, SessionTransactionOrigin

from lockin_api.projects.portfolio_contracts import (
    DEFAULT_PAGE_LIMIT,
    MAX_ACTIVE_SHARE_LINKS,
    MAX_SHARE_TTL_SECONDS,
    MIN_SHARE_TTL_SECONDS,
    ArtifactState,
    PortfolioArtifactRecord,
    PortfolioError,
    PublicationIntent,
    ShareLinkRecord,
    Visibility,
    require_limit,
    require_revision,
    require_text,
    require_uuid,
)
from lockin_api.projects.portfolio_models import PortfolioArtifact, ShareLink


@contextmanager
def command(session: Session) -> Iterator[None]:
    tx = session.get_transaction()
    if (
        tx is None
        or tx.origin is not SessionTransactionOrigin.BEGIN
        or not session.is_active
    ):
        raise PortfolioError("explicit_transaction_required")
    try:
        with session.begin_nested():
            yield
    except PortfolioError:
        raise
    except IntegrityError as exc:
        orig = str(getattr(exc, "orig", exc))
        if "uq_portfolio_artifacts_user_command" in orig:
            raise PortfolioError("command_id_conflict") from None
        if "uq_share_links_user_command" in orig:
            raise PortfolioError("command_id_conflict") from None
        if "uq_share_links_token_hash" in orig:
            raise PortfolioError("token_hash_conflict") from None
        if "active share link limit" in orig:
            raise PortfolioError("active_share_link_limit") from None
        if "share link ttl invalid" in orig:
            raise PortfolioError("share_link_ttl_invalid") from None
        if "public portfolio consent binding invalid" in orig:
            raise PortfolioError("consent_binding_invalid") from None
        if "artifact not share eligible" in orig:
            raise PortfolioError("artifact_not_share_eligible") from None
        if "evidence source owner mismatch" in orig:
            raise PortfolioError("source_owner_mismatch") from None
        if "project artifact owner or enrollment mismatch" in orig:
            raise PortfolioError("source_owner_mismatch") from None
        if "project enrollment owner mismatch" in orig:
            raise PortfolioError("source_owner_mismatch") from None
        if "portfolio provenance mismatch" in orig or "project pin mismatch" in orig:
            raise PortfolioError("provenance_mismatch") from None
        if "student ineligible" in orig:
            raise PortfolioError("student_ineligible") from None
        if "portfolio artifact transition invalid" in orig:
            raise PortfolioError("artifact_inactive") from None
        if "share link immutable" in orig:
            raise PortfolioError("share_link_already_revoked") from None
        raise PortfolioError("persistence_constraint_violation") from None
    except SQLAlchemyError:
        raise PortfolioError("persistence_conflict") from None


def _artifact_record(
    row: PortfolioArtifact, *, replayed: bool = False
) -> PortfolioArtifactRecord:
    return PortfolioArtifactRecord(
        id=row.id,
        user_id=row.user_id,
        title=row.title,
        description=row.description,
        evidence_id=row.evidence_id,
        project_artifact_id=row.project_artifact_id,
        project_enrollment_id=row.project_enrollment_id,
        pinned_content_version_id=row.pinned_content_version_id,
        pinned_content_fingerprint=row.pinned_content_fingerprint,
        provenance=row.provenance,  # type: ignore[arg-type]
        verification_basis=row.verification_basis,  # type: ignore[arg-type]
        visibility=row.visibility,  # type: ignore[arg-type]
        publication_intent=row.publication_intent,  # type: ignore[arg-type]
        state=row.state,  # type: ignore[arg-type]
        revision=row.revision,
        command_id=row.command_id,
        command_fingerprint=row.command_fingerprint,
        created_at=row.created_at,
        updated_at=row.updated_at,
        archived_at=row.archived_at,
        github_linked=row.github_snapshot is not None,
        replayed=replayed,
    )


def _share_record(row: ShareLink) -> ShareLinkRecord:
    return ShareLinkRecord(
        id=row.id,
        artifact_id=row.artifact_id,
        user_id=row.user_id,
        token_hash=row.token_hash,
        consent_event_id=row.consent_event_id,
        consent_revision=row.consent_revision,
        consent_policy_version=row.consent_policy_version,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
        created_at=row.created_at,
        command_id=row.command_id,
        command_fingerprint=row.command_fingerprint,
    )


def find_artifact_by_command(
    session: Session, user_id: UUID, command_id: UUID
) -> PortfolioArtifactRecord | None:
    row = session.scalar(
        select(PortfolioArtifact).where(
            PortfolioArtifact.user_id == user_id,
            PortfolioArtifact.command_id == command_id,
        )
    )
    return _artifact_record(row, replayed=True) if row is not None else None


def find_share_by_command(
    session: Session, user_id: UUID, command_id: UUID
) -> ShareLinkRecord | None:
    row = session.scalar(
        select(ShareLink).where(
            ShareLink.user_id == user_id,
            ShareLink.command_id == command_id,
        )
    )
    return _share_record(row) if row is not None else None


def load_artifact_row(
    session: Session, user_id: UUID, artifact_id: UUID, *, lock: bool = False
) -> PortfolioArtifact:
    require_uuid(user_id)
    require_uuid(artifact_id)
    if lock:
        session.execute(
            text(
                "SELECT id FROM lockin.portfolio_artifacts "
                "WHERE id = :id AND user_id = :uid FOR NO KEY UPDATE"
            ),
            {"id": artifact_id, "uid": user_id},
        )
    row = session.scalar(
        select(PortfolioArtifact)
        .where(
            PortfolioArtifact.id == artifact_id,
            PortfolioArtifact.user_id == user_id,
        )
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise PortfolioError("portfolio_artifact_not_found")
    return row


def load_artifact(
    session: Session, user_id: UUID, artifact_id: UUID, *, lock: bool = False
) -> PortfolioArtifactRecord:
    return _artifact_record(load_artifact_row(session, user_id, artifact_id, lock=lock))


def list_artifacts(
    session: Session,
    user_id: UUID,
    *,
    state: ArtifactState | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
    cursor: tuple[datetime, UUID] | None = None,
) -> tuple[tuple[PortfolioArtifactRecord, ...], tuple[datetime, UUID] | None]:
    require_uuid(user_id)
    bounded = require_limit(limit)
    stmt = select(PortfolioArtifact).where(PortfolioArtifact.user_id == user_id)
    if state is not None:
        if state not in {"active", "archived"}:
            raise PortfolioError("state_invalid")
        stmt = stmt.where(PortfolioArtifact.state == state)
    if cursor is not None:
        stmt = stmt.where(
            tuple_(PortfolioArtifact.created_at, PortfolioArtifact.id) > cursor
        )
    stmt = stmt.order_by(PortfolioArtifact.created_at, PortfolioArtifact.id).limit(
        bounded + 1
    )
    rows = list(session.scalars(stmt))
    has_more = len(rows) > bounded
    page = rows[:bounded]
    next_cursor = (page[-1].created_at, page[-1].id) if has_more and page else None
    return tuple(_artifact_record(r) for r in page), next_cursor


def all_user_artifacts(
    session: Session,
    user_id: UUID,
    *,
    include_archived: bool = False,
    include_github: bool = True,
) -> tuple[PortfolioArtifactRecord, ...]:
    stmt = select(PortfolioArtifact).where(PortfolioArtifact.user_id == user_id)
    if not include_github:
        stmt = stmt.where(PortfolioArtifact.github_snapshot.is_(None))
    if not include_archived:
        stmt = stmt.where(PortfolioArtifact.state == "active")
    stmt = stmt.order_by(PortfolioArtifact.created_at, PortfolioArtifact.id)
    return tuple(_artifact_record(r) for r in session.scalars(stmt).all())


def insert_artifact(
    session: Session,
    *,
    user_id: UUID,
    title: str,
    description: str,
    evidence_id: UUID | None,
    project_artifact_id: UUID | None,
    project_enrollment_id: UUID | None,
    pinned_content_version_id: UUID | None,
    pinned_content_fingerprint: str | None,
    provenance: str,
    verification_basis: str,
    visibility: Visibility,
    publication_intent: PublicationIntent,
    command_id: UUID,
    command_fingerprint: str,
    github_snapshot: dict[str, Any] | None = None,
) -> PortfolioArtifactRecord:
    clean_title = require_text(title, 200, "title_invalid")
    clean_desc = require_text(description, 2000, "description_invalid")
    if visibility not in {"private", "shared"}:
        raise PortfolioError("visibility_invalid")
    if publication_intent not in {"private", "share_requested"}:
        raise PortfolioError("publication_intent_invalid")
    with command(session):
        row = session.scalar(
            insert(PortfolioArtifact)
            .values(
                user_id=user_id,
                github_snapshot=github_snapshot,
                title=clean_title,
                description=clean_desc,
                evidence_id=evidence_id,
                project_artifact_id=project_artifact_id,
                project_enrollment_id=project_enrollment_id,
                pinned_content_version_id=pinned_content_version_id,
                pinned_content_fingerprint=pinned_content_fingerprint,
                provenance=provenance,
                verification_basis=verification_basis,
                visibility=visibility,
                publication_intent=publication_intent,
                state="active",
                revision=1,
                command_id=command_id,
                command_fingerprint=command_fingerprint,
            )
            .returning(PortfolioArtifact)
        )
        assert row is not None
        return _artifact_record(row)


def update_artifact(
    session: Session,
    *,
    user_id: UUID,
    artifact_id: UUID,
    expected_revision: int,
    title: str | None = None,
    description: str | None = None,
    visibility: Visibility | None = None,
    publication_intent: PublicationIntent | None = None,
) -> PortfolioArtifactRecord:
    rev = require_revision(expected_revision)
    with command(session):
        current = load_artifact_row(session, user_id, artifact_id, lock=True)
        if current.github_snapshot is not None and (
            visibility == "shared" or publication_intent == "share_requested"
        ):
            raise PortfolioError("artifact_not_share_eligible")
        if current.state != "active":
            raise PortfolioError("artifact_inactive")
        if current.revision != rev:
            raise PortfolioError("stale_revision")
        values: dict[str, Any] = {
            "revision": rev + 1,
            "updated_at": func.clock_timestamp(),
        }
        if title is not None:
            values["title"] = require_text(title, 200, "title_invalid")
        if description is not None:
            values["description"] = require_text(
                description, 2000, "description_invalid"
            )
        if visibility is not None:
            if visibility not in {"private", "shared"}:
                raise PortfolioError("visibility_invalid")
            values["visibility"] = visibility
        if publication_intent is not None:
            if publication_intent not in {"private", "share_requested"}:
                raise PortfolioError("publication_intent_invalid")
            values["publication_intent"] = publication_intent
        row = session.scalar(
            update(PortfolioArtifact)
            .where(
                PortfolioArtifact.id == artifact_id,
                PortfolioArtifact.user_id == user_id,
                PortfolioArtifact.revision == rev,
                PortfolioArtifact.state == "active",
            )
            .values(**values)
            .returning(PortfolioArtifact)
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise PortfolioError("stale_revision")
        return _artifact_record(row)


def archive_artifact(
    session: Session,
    *,
    user_id: UUID,
    artifact_id: UUID,
    expected_revision: int,
) -> PortfolioArtifactRecord:
    rev = require_revision(expected_revision)
    with command(session):
        current = load_artifact_row(session, user_id, artifact_id, lock=True)
        if current.state != "active":
            raise PortfolioError("artifact_inactive")
        if current.revision != rev:
            raise PortfolioError("stale_revision")
        row = session.scalar(
            update(PortfolioArtifact)
            .where(
                PortfolioArtifact.id == artifact_id,
                PortfolioArtifact.user_id == user_id,
                PortfolioArtifact.revision == rev,
                PortfolioArtifact.state == "active",
            )
            .values(
                state="archived",
                revision=rev + 1,
                updated_at=func.clock_timestamp(),
                archived_at=func.clock_timestamp(),
            )
            .returning(PortfolioArtifact)
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise PortfolioError("stale_revision")
        return _artifact_record(row)


def count_active_share_links(session: Session, artifact_id: UUID, now: datetime) -> int:
    return int(
        session.scalar(
            select(func.count())
            .select_from(ShareLink)
            .where(
                ShareLink.artifact_id == artifact_id,
                ShareLink.revoked_at.is_(None),
                ShareLink.expires_at > now,
            )
        )
        or 0
    )


def insert_share_link(
    session: Session,
    *,
    artifact_id: UUID,
    user_id: UUID,
    token_hash: str,
    consent_event_id: UUID,
    consent_revision: int,
    consent_policy_version: str,
    ttl_seconds: int,
    command_id: UUID,
    command_fingerprint: str,
) -> ShareLinkRecord:
    if (
        type(ttl_seconds) is not int
        or not MIN_SHARE_TTL_SECONDS <= ttl_seconds <= MAX_SHARE_TTL_SECONDS
    ):
        raise PortfolioError("share_link_ttl_invalid")
    with command(session):
        parent = load_artifact_row(session, user_id, artifact_id, lock=True)
        if (
            parent.state != "active"
            or parent.visibility != "shared"
            or parent.publication_intent != "share_requested"
        ):
            raise PortfolioError("artifact_not_share_eligible")
        now = session.scalar(select(func.clock_timestamp()))
        assert now is not None
        if (
            count_active_share_links(session, artifact_id, now)
            >= MAX_ACTIVE_SHARE_LINKS
        ):
            raise PortfolioError("active_share_link_limit")
        row = session.scalar(
            insert(ShareLink)
            .values(
                artifact_id=artifact_id,
                user_id=user_id,
                token_hash=token_hash,
                consent_event_id=consent_event_id,
                consent_revision=consent_revision,
                consent_policy_version=consent_policy_version,
                expires_at=func.statement_timestamp()
                + func.make_interval(0, 0, 0, 0, 0, 0, ttl_seconds),
                command_id=command_id,
                command_fingerprint=command_fingerprint,
            )
            .returning(ShareLink)
        )
        assert row is not None
        return _share_record(row)


def revoke_share_link(
    session: Session, *, user_id: UUID, share_id: UUID
) -> ShareLinkRecord:
    require_uuid(user_id)
    require_uuid(share_id)
    with command(session):
        row = session.scalar(
            select(ShareLink)
            .where(ShareLink.id == share_id, ShareLink.user_id == user_id)
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise PortfolioError("share_link_not_found")
        if row.revoked_at is not None:
            raise PortfolioError("share_link_already_revoked")
        updated = session.scalar(
            update(ShareLink)
            .where(
                ShareLink.id == share_id,
                ShareLink.user_id == user_id,
                ShareLink.revoked_at.is_(None),
            )
            .values(revoked_at=func.clock_timestamp())
            .returning(ShareLink)
            .execution_options(populate_existing=True)
        )
        if updated is None:
            raise PortfolioError("share_link_already_revoked")
        return _share_record(updated)


def load_share_link_by_hash(
    session: Session, token_hash: str
) -> ShareLinkRecord | None:
    row = session.scalar(select(ShareLink).where(ShareLink.token_hash == token_hash))
    return _share_record(row) if row is not None else None


def list_share_links(
    session: Session, user_id: UUID, artifact_id: UUID
) -> tuple[ShareLinkRecord, ...]:
    load_artifact_row(session, user_id, artifact_id)
    rows = session.scalars(
        select(ShareLink)
        .where(ShareLink.user_id == user_id, ShareLink.artifact_id == artifact_id)
        .order_by(ShareLink.created_at, ShareLink.id)
    ).all()
    return tuple(_share_record(r) for r in rows)
