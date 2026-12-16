"""Catalog write owner for synthetic governance workflows; no private-domain imports.

Caller holds canonical parent locks and a catalog command savepoint. SQL guards
remain the final lifecycle fence. These owner ports never open or commit Sessions.
"""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import delete, insert, update
from sqlalchemy.orm import Session

from lockin_api.catalog.content_payloads import ContentError
from lockin_api.catalog.governance_contracts import AssetMetadata
from lockin_api.catalog.models import Asset, ContentReview, ContentVersion


def change_state(
    session: Session, version_id: UUID, revision: int, state: str, **extra
) -> UUID:
    if revision >= 9223372036854775807:
        raise ContentError("revision_exhausted")
    identifier = session.scalar(
        update(ContentVersion)
        .where(ContentVersion.id == version_id, ContentVersion.revision == revision)
        .values(state=state, revision=revision + 1, **extra)
        .returning(ContentVersion.id)
        .execution_options(synchronize_session=False)
    )
    if identifier is None:
        raise ContentError("stale_revision")
    return identifier


def replace_asset_rows(
    session: Session, version_id: UUID, assets: Sequence[AssetMetadata]
) -> None:
    session.execute(delete(Asset).where(Asset.version_id == version_id))
    if assets:
        session.execute(
            insert(Asset),
            [
                {"version_id": version_id, **asset.model_dump(mode="python")}
                for asset in assets
            ],
        )


def append_review(
    session: Session,
    *,
    version_id: UUID,
    reviewer_id: UUID,
    content_revision: int,
    fingerprint: str,
    decision: str,
    notes: str,
) -> UUID:
    identifier = session.scalar(
        insert(ContentReview)
        .values(
            version_id=version_id,
            reviewer_id=reviewer_id,
            content_revision=content_revision,
            fingerprint=fingerprint,
            decision=decision,
            notes=notes,
        )
        .returning(ContentReview.id)
    )
    assert identifier is not None
    return identifier
