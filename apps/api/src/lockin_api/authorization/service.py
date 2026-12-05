"""FR-01/29, NFR-01/03: bounded synthetic decisions, never authentication.

All callers are trusted internal test boundaries. Structural validation cannot
prove provenance. No request adapter, identity resolver or private grants exist.
"""

from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session, SessionTransactionOrigin

from lockin_api.consent.policy import (
    DISABLED_CATALOGUE,
    PURPOSES,
    ConsentError,
    PolicyCatalogue,
)
from lockin_api.consent.service import command, evaluate_effective
from lockin_api.identity.service import MAX_EPOCH


class AuthorizationError(ValueError):
    """Stable public-safe code, without identifiers or database diagnostics."""


class Role(StrEnum):
    STUDENT = "student"
    AUTHOR = "author"
    REVIEWER = "reviewer"
    ADMIN = "admin"
    CAMPUS = "campus"


class AccountStatus(StrEnum):
    PENDING = "pending"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    DELETION_PENDING = "deletion_pending"
    DELETED = "deleted"


class Capability(StrEnum):
    OWN_PROFILE_READ = "own_profile_read"
    OWN_CONSENT_HISTORY_READ = "own_consent_history_read"


def capabilities_for(roles: frozenset[Role]) -> frozenset[Capability]:
    # No administrative, institutional, authoring or processing authority approved.
    if Role.STUDENT in roles:
        return frozenset(
            {Capability.OWN_PROFILE_READ, Capability.OWN_CONSENT_HISTORY_READ}
        )
    return frozenset()


@dataclass(frozen=True, slots=True)
class ActorContext:
    """Validated structure ONLY. Immutability is not authenticated provenance."""

    user_id: UUID
    status: AccountStatus
    auth_epoch: int
    roles: frozenset[Role]
    capabilities: frozenset[Capability] = field(init=False)

    def __post_init__(self) -> None:
        if (
            type(self.user_id) is not UUID
            or self.user_id.int == 0
            or type(self.status) is not AccountStatus
            or type(self.auth_epoch) is not int
            or not 0 <= self.auth_epoch <= MAX_EPOCH
            or type(self.roles) is not frozenset
            or not self.roles
            or any(type(role) is not Role for role in self.roles)
        ):
            raise AuthorizationError("actor_invalid")
        object.__setattr__(self, "capabilities", capabilities_for(self.roles))


def require_transaction(session: Session) -> None:
    transaction = session.get_transaction()
    if (
        transaction is None
        or transaction.origin is not SessionTransactionOrigin.BEGIN
        or not session.is_active
        or session.new
        or session.dirty
        or session.deleted
    ):
        raise AuthorizationError("clean_explicit_transaction_required")


def load_synthetic_actor(session: Session, user_id: UUID) -> ActorContext:
    """Test-only persisted facts. A UUID argument is NOT proof of identity.

    Owner-operated synthetic sessions only. Ordinary runtime ACL denial is retained.
    READ COMMITTED plus a parent lock serializes lifecycle/epoch changes and
    consent writes until the caller ends this transaction. Never hold across I/O.
    """
    require_transaction(session)
    if type(user_id) is not UUID:
        raise AuthorizationError("actor_invalid")
    try:
        with command(session):
            return _read_actor(session, user_id)
    except ConsentError:
        raise AuthorizationError("authority_unavailable") from None


def _read_actor(session: Session, user_id: UUID) -> ActorContext:
    row = session.execute(
        text(
            "SELECT status,auth_epoch FROM lockin.app_users WHERE id=:id FOR NO KEY UPDATE"
        ),
        {"id": user_id},
    ).one_or_none()
    if row is None:
        raise AuthorizationError("authority_unavailable")
    roles = session.scalars(
        text("SELECT role FROM lockin.user_roles WHERE user_id=:id"), {"id": user_id}
    ).all()
    try:
        return ActorContext(
            user_id,
            AccountStatus(row.status),
            row.auth_epoch,
            frozenset(Role(role) for role in roles),
        )
    except ValueError:
        raise AuthorizationError("authority_unavailable") from None


def require_current_actor(session: Session, actor: ActorContext) -> None:
    if type(actor) is not ActorContext:
        raise AuthorizationError("actor_invalid")
    current = load_synthetic_actor(session, actor.user_id)
    if current.status is not AccountStatus.ACTIVE or current != actor:
        raise AuthorizationError("authority_unavailable")


def authorize_synthetic(
    session: Session,
    actor: ActorContext,
    *,
    resource: str,
    resource_id: UUID,
    operation: str,
    required_purposes: frozenset[str] = frozenset(),
    catalogue: PolicyCatalogue = DISABLED_CATALOGUE,
) -> bool:
    """Return a decision only; no data returned, mutation, grants or processing.

    Resource IDs select persisted rows; callers cannot supply an owner claim.
    Optional purpose constraints can only narrow a supported read decision. They
    never grant AI/other processing capabilities, which remain unsupported.
    Unavailable database authority raises, so callers must fail closed.
    """
    require_current_actor(session, actor)
    if (
        type(resource_id) is not UUID
        or type(required_purposes) is not frozenset
        or any(type(p) is not str for p in required_purposes)
    ):
        return False
    if resource == "profile" and operation == "read":
        capability = Capability.OWN_PROFILE_READ
        owner = session.scalar(
            text("SELECT user_id FROM lockin.profiles WHERE user_id=:id"),
            {"id": resource_id},
        )
    elif resource == "consent" and operation == "read_history":
        capability = Capability.OWN_CONSENT_HISTORY_READ
        owner = session.scalar(
            text("SELECT user_id FROM lockin.consents WHERE id=:id"),
            {"id": resource_id},
        )
    else:
        return False
    if capability not in actor.capabilities or owner != actor.user_id:
        return False
    for purpose in sorted(required_purposes):
        if (
            purpose not in PURPOSES
            or not evaluate_effective(
                session, actor.user_id, purpose, catalogue=catalogue
            ).effective
        ):
            return False
    return True
