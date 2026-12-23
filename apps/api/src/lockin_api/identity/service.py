"""FR-01: trusted, synthetic persistence primitives, never request authorization.

Caller owns the outer transaction. Commands require a clean active Session and
own a SAVEPOINT: caught failures cannot leave partial provisioning pending.
No linking, provider verification, session revocation or deletion worker exists.
"""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import insert, text, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from lockin_api.identity.models import AppUser, AuthIdentity, Profile, UserRole

MAX_EPOCH = 9223372036854775807
TRANSITIONS: dict[str, frozenset[str]] = {
    "pending": frozenset({"active", "deletion_pending"}),
    "active": frozenset({"suspended", "deletion_pending"}),
    "suspended": frozenset({"active", "deletion_pending"}),
    "deletion_pending": frozenset(),
    "deleted": frozenset(),
}


class IdentityError(ValueError):
    """Stable code only: never include claims, SQL parameters or driver text."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def validate_mapping(issuer: str, subject: str) -> None:
    for value, chars, size in ((issuer, 512, 1024), (subject, 255, 512)):
        try:
            valid = (
                isinstance(value, str)
                and 1 <= len(value) <= chars
                and len(value.encode("utf-8")) <= size
                and bool(value.strip())
                and "\x00" not in value
            )
        except UnicodeEncodeError:
            valid = False
        if not valid:
            raise IdentityError("identity_invalid")


def validate_profile(
    display_name: str, timezone: str, locale: str, education_year: int | None
) -> None:
    if (
        not isinstance(display_name, str)
        or not display_name.strip()
        or len(display_name) > 100
        or "\x00" in display_name
    ):
        raise IdentityError("profile_invalid")
    if not isinstance(timezone, str) or not 1 <= len(timezone) <= 100:
        raise IdentityError("timezone_invalid")
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise IdentityError("timezone_invalid") from None
    if (
        not isinstance(locale, str)
        or not 2 <= len(locale) <= 35
        or not re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", locale)
    ):
        raise IdentityError("locale_invalid")
    if education_year is not None and (
        isinstance(education_year, bool)
        or not isinstance(education_year, int)
        or not 1 <= education_year <= 4
    ):
        raise IdentityError("education_year_invalid")


def validate_transition(current: str, target: str) -> None:
    if target not in TRANSITIONS.get(current, frozenset()):
        raise IdentityError("transition_invalid")


@contextmanager
def command(session: Session) -> Iterator[None]:
    if (
        not session.in_transaction()
        or not session.is_active
        or session.new
        or session.dirty
        or session.deleted
    ):
        raise IdentityError("clean_transaction_required")
    try:
        with session.begin_nested():
            previous = session.execute(
                text(
                    "SELECT current_setting('lock_timeout'),current_setting('statement_timeout')"
                )
            ).one()
            session.execute(text("SET LOCAL lock_timeout='1s'"))
            session.execute(text("SET LOCAL statement_timeout='3s'"))
            yield
            for name, value in zip(("lock_timeout", "statement_timeout"), previous):
                session.execute(
                    text("SELECT set_config(:name,:value,true)"),
                    {"name": name, "value": value},
                )
    except SQLAlchemyError:
        raise IdentityError("persistence_conflict") from None


def provision_synthetic_account(
    session: Session,
    *,
    issuer: str,
    subject: str,
    display_name: str,
    timezone: str = "Asia/Kolkata",
    locale: str = "en",
    education_year: int | None = None,
) -> UUID:
    """Create four rows atomically; duplicates reject instead of linking/merging.

    No caller-supplied user UUID, status, epoch, role, age-verification claim or
    preferences. This internal primitive is not an authentication interface.
    """
    validate_mapping(issuer, subject)
    validate_profile(display_name, timezone, locale, education_year)
    with command(session):
        user_id = session.execute(insert(AppUser).returning(AppUser.id)).scalar_one()
        session.execute(
            insert(Profile).values(
                user_id=user_id,
                display_name=display_name,
                timezone=timezone,
                locale=locale,
                education_year=education_year,
            )
        )
        session.execute(insert(UserRole).values(user_id=user_id, role="student"))
        # Insert mapping last: even a late uniqueness failure rolls back all rows.
        session.execute(
            insert(AuthIdentity).values(issuer=issuer, subject=subject, user_id=user_id)
        )
        return user_id


def change_security_state(
    session: Session, user_id: UUID, *, expected_epoch: int, target: str | None
) -> int:
    if (
        isinstance(expected_epoch, bool)
        or not isinstance(expected_epoch, int)
        or not 0 <= expected_epoch < MAX_EPOCH
    ):
        raise IdentityError("epoch_invalid")
    with command(session):
        row = session.execute(
            text(
                "SELECT status,auth_epoch FROM lockin.app_users WHERE id=:id FOR NO KEY UPDATE"
            ),
            {"id": user_id},
        ).one_or_none()
        if row is None:
            raise IdentityError("account_missing")
        if row.auth_epoch != expected_epoch:
            raise IdentityError("stale_epoch")
        if target is not None:
            validate_transition(row.status, target)
        elif row.status not in ("pending", "active", "suspended"):
            raise IdentityError("transition_invalid")
        next_epoch = expected_epoch + 1
        values: dict[str, object] = {"auth_epoch": next_epoch}
        if target is not None:
            values["status"] = target
        session.execute(update(AppUser).where(AppUser.id == user_id).values(**values))
        return next_epoch


def transition_account(
    session: Session, user_id: UUID, target: str, *, expected_epoch: int
) -> int:
    """No ordinary deletion completion/restoration or token enforcement."""
    return change_security_state(
        session, user_id, expected_epoch=expected_epoch, target=target
    )


def advance_auth_epoch(session: Session, user_id: UUID, *, expected_epoch: int) -> int:
    """Persist a security revision; does not revoke any provider/session token."""
    return change_security_state(
        session, user_id, expected_epoch=expected_epoch, target=None
    )


def advance_availability_revision(
    session: Session, user_id: UUID, *, expected_revision: int
) -> int:
    """Identity-owned CAS increment of ``profiles.availability_revision``.

    Planning calls this inside its own transaction (holding the student lock) when
    it replaces the availability set; planning never writes identity state directly.
    """
    if type(expected_revision) is not int or not 0 <= expected_revision < MAX_EPOCH:
        raise IdentityError("availability_revision_invalid")
    updated = session.execute(
        update(Profile)
        .where(
            Profile.user_id == user_id,
            Profile.availability_revision == expected_revision,
        )
        .values(availability_revision=Profile.availability_revision + 1)
        .returning(Profile.availability_revision)
    ).scalar_one_or_none()
    if updated is None:
        raise IdentityError("availability_revision_conflict")
    return updated
