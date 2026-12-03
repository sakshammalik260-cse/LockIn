"""FR-01/NFR-01/03/06: internal synthetic persistence under caller transactions.

UUID arguments are trusted synthetic owners, not authenticated actors. No endpoint,
runtime grant, provider or capability authorization is supplied by this module.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import insert, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, SessionTransactionOrigin

from lockin_api.consent.models import Consent
from lockin_api.consent.policy import (
    DISABLED_CATALOGUE,
    MAX_REVISION,
    ConsentError,
    PolicyCatalogue,
    validate_purpose,
    validate_version,
)


@dataclass(frozen=True)
class Receipt:
    id: UUID
    user_id: UUID
    purpose: str
    policy_version: str
    granted: bool
    revision: int
    recorded_at: datetime
    request_id: UUID
    expected_revision: int | None


@dataclass(frozen=True)
class EffectiveConsent:
    effective: bool
    latest: Receipt | None
    reason: str


def receipt(event: Consent) -> Receipt:
    return Receipt(
        **{name: getattr(event, name) for name in Receipt.__dataclass_fields__}
    )


def bounded_timeout(current_ms: int, limit_ms: int) -> str:
    return str(min(current_ms, limit_ms) if current_ms else limit_ms) + "ms"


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
        raise ConsentError("clean_transaction_required")
    try:
        with session.begin_nested():
            if session.scalar(text("SHOW transaction_isolation")) != "read committed":
                raise ConsentError("isolation_unsupported")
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
                    {"name": name, "value": bounded_timeout(current, limit)},
                )
            yield
            for name, value in zip(
                ("lock_timeout", "statement_timeout"), previous[:2], strict=True
            ):
                session.execute(
                    text("SELECT set_config(:name,:value,true)"),
                    {"name": name, "value": value},
                )
    except SQLAlchemyError:
        raise ConsentError("persistence_conflict") from None


def lock_owner(session: Session, user_id: UUID) -> None:
    if not isinstance(user_id, UUID):
        raise ConsentError("owner_invalid")
    status = session.scalar(
        text("SELECT status FROM lockin.app_users WHERE id=:u FOR NO KEY UPDATE"),
        {"u": user_id},
    )
    if status != "active":
        raise ConsentError("account_unavailable")


def latest_locked(session: Session, user_id: UUID, purpose: str) -> Receipt | None:
    event = session.scalar(
        select(Consent)
        .where(Consent.user_id == user_id, Consent.purpose == purpose)
        .order_by(Consent.revision.desc())
        .limit(1)
        .execution_options(populate_existing=True)
    )
    return receipt(event) if event is not None else None


def record(
    session: Session,
    user_id: UUID,
    *,
    purpose: str,
    policy_version: str,
    granted: bool,
    request_id: UUID,
    expected_revision: int | None,
    catalogue: PolicyCatalogue = DISABLED_CATALOGUE,
) -> Receipt:
    """Exact replay is historical; only evaluate_effective() reports effectiveness."""
    if not isinstance(request_id, UUID):
        raise ConsentError("request_id_invalid")
    if type(granted) is not bool:
        raise ConsentError("granted_invalid")
    # Structural bounds are not current-policy or stale-precondition checks.
    validate_purpose(purpose)
    validate_version(policy_version)
    if expected_revision is not None and (
        type(expected_revision) is not int or not 0 <= expected_revision <= MAX_REVISION
    ):
        raise ConsentError("expected_revision_invalid")
    with command(session):
        lock_owner(session, user_id)
        old = session.scalar(
            select(Consent)
            .where(Consent.user_id == user_id, Consent.request_id == request_id)
            .execution_options(populate_existing=True)
        )
        if old is not None:
            if (
                old.purpose,
                old.policy_version,
                old.granted,
                old.expected_revision,
            ) != (purpose, policy_version, granted, expected_revision):
                raise ConsentError("idempotency_conflict")
            return receipt(old)
        if not catalogue.known(purpose, policy_version):
            raise ConsentError("policy_unknown")
        if granted and catalogue.active_version(purpose) != policy_version:
            raise ConsentError("policy_inactive")
        latest = latest_locked(session, user_id, purpose)
        revision = latest.revision if latest else 0
        if granted and expected_revision != revision:
            raise ConsentError("stale_revision")
        if revision == MAX_REVISION:
            raise ConsentError("revision_overflow")
        event = session.scalars(
            insert(Consent)
            .values(
                user_id=user_id,
                purpose=purpose,
                policy_version=policy_version,
                granted=granted,
                request_id=request_id,
                expected_revision=expected_revision,
            )
            .returning(Consent)
        ).one()
        return receipt(event)


def grant(
    session: Session,
    user_id: UUID,
    *,
    purpose: str,
    policy_version: str,
    request_id: UUID,
    expected_revision: int,
    catalogue: PolicyCatalogue = DISABLED_CATALOGUE,
) -> Receipt:
    return record(
        session,
        user_id,
        purpose=purpose,
        policy_version=policy_version,
        granted=True,
        request_id=request_id,
        expected_revision=expected_revision,
        catalogue=catalogue,
    )


def withdraw(
    session: Session,
    user_id: UUID,
    *,
    purpose: str,
    policy_version: str,
    request_id: UUID,
    expected_revision: int | None = None,
    catalogue: PolicyCatalogue = DISABLED_CATALOGUE,
) -> Receipt:
    return record(
        session,
        user_id,
        purpose=purpose,
        policy_version=policy_version,
        granted=False,
        request_id=request_id,
        expected_revision=expected_revision,
        catalogue=catalogue,
    )


def latest_event(session: Session, user_id: UUID, purpose: str) -> Receipt | None:
    validate_purpose(purpose)
    with command(session):
        lock_owner(session, user_id)
        return latest_locked(session, user_id, purpose)


def evaluate_effective(
    session: Session,
    user_id: UUID,
    purpose: str,
    *,
    catalogue: PolicyCatalogue = DISABLED_CATALOGUE,
) -> EffectiveConsent:
    validate_purpose(purpose)
    try:
        latest = latest_event(session, user_id, purpose)
    except ConsentError as error:
        if error.code not in {"account_unavailable", "persistence_conflict"}:
            raise
        return EffectiveConsent(False, None, "authority_unavailable")
    active = catalogue.active_version(purpose)
    effective = bool(
        latest and latest.granted and active and latest.policy_version == active
    )
    return EffectiveConsent(
        effective, latest, "granted" if effective else "not_granted"
    )
