"""FR-26: owner-scoped storage. The application owns the transaction and locks."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from lockin_api.career.models import SwitchPreview
from lockin_api.career.switching import (
    Analysis,
    Preview,
    SwitchError,
    SwitchInputs,
    decode,
    encode,
)


def store(session: Session, inputs: SwitchInputs, analysis: Analysis) -> Preview:
    digest, result = encode(inputs, analysis)
    row = session.execute(
        insert(SwitchPreview)
        .values(
            user_id=inputs.user_id,
            role_version_id=inputs.request.target_role_version_id,
            input_hash=digest,
            result=result,
        )
        .returning(SwitchPreview.id, SwitchPreview.expires_at)
    ).one()
    return Preview(row.id, inputs, digest, analysis, row.expires_at, None)


def owned(
    session: Session, user: UUID, preview_id: UUID, *, lock: bool = False
) -> Preview:
    query = (
        select(SwitchPreview)
        .where(SwitchPreview.user_id == user, SwitchPreview.id == preview_id)
        .execution_options(populate_existing=True)
    )
    row = session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise SwitchError("preview_unavailable")
    inputs, analysis = decode(row.result, row.input_hash)
    if (
        inputs.user_id != user
        or inputs.request.target_role_version_id != row.role_version_id
    ):
        raise SwitchError("preview_invalid")
    return Preview(
        row.id, inputs, row.input_hash, analysis, row.expires_at, row.confirmed_at
    )


def consume(session: Session, user: UUID, preview_id: UUID) -> datetime:
    """The guard samples database time at the final write, after all handoff work."""
    try:
        stamp = session.scalar(
            update(SwitchPreview)
            .where(
                SwitchPreview.id == preview_id,
                SwitchPreview.user_id == user,
                SwitchPreview.confirmed_at.is_(None),
            )
            .values(confirmed_at=func.clock_timestamp())
            .returning(SwitchPreview.confirmed_at)
        )
    except IntegrityError as error:
        if (
            getattr(getattr(error.orig, "diag", None), "message_primary", None)
            == "switch preview expired"
        ):
            raise SwitchError("preview_expired") from None
        raise
    if stamp is None:
        raise SwitchError("preview_consumed")
    return stamp
