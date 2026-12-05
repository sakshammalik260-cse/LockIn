"""FR-01/29, NFR-01/03: structural validation does not authenticate an actor."""

from dataclasses import FrozenInstanceError, replace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import SingletonThreadPool, StaticPool

from lockin_api.authorization.context import (
    install_synthetic_pool_hygiene,
    synthetic_transaction_context,
)
from lockin_api.authorization.service import (
    AccountStatus,
    ActorContext,
    AuthorizationError,
    Capability,
    Role,
    capabilities_for,
    require_transaction,
)


def actor(**changes):
    return ActorContext(
        **{
            "user_id": uuid4(),
            "status": AccountStatus.ACTIVE,
            "auth_epoch": 1,
            "roles": frozenset({Role.STUDENT}),
            **changes,
        }
    )


def test_actor_structure_and_immutability() -> None:
    value = actor()
    assert value.capabilities == frozenset(Capability)
    with pytest.raises(FrozenInstanceError):
        value.auth_epoch = 2
    with pytest.raises(TypeError):
        actor(capabilities=frozenset({"admin"}))
    assert set(value.__slots__) == {
        "user_id",
        "status",
        "auth_epoch",
        "roles",
        "capabilities",
    }
    assert (
        replace(value, status=AccountStatus.SUSPENDED).status is AccountStatus.SUSPENDED
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"user_id": None},
        {"user_id": "00000000-0000-0000-0000-000000000001"},
        {"user_id": UUID(int=0)},
        {"status": "active"},
        {"status": None},
        {"status": "unsupported"},
        {"auth_epoch": -1},
        {"auth_epoch": True},
        {"auth_epoch": 2**63},
        {"auth_epoch": None},
        {"roles": frozenset()},
        {"roles": {Role.STUDENT}},
        {"roles": frozenset({"student"})},
        {"roles": frozenset({"superadmin"})},
        {"roles": None},
    ],
)
def test_actor_rejects_malformed(changes) -> None:
    with pytest.raises(AuthorizationError, match="actor_invalid"):
        actor(**changes)


@pytest.mark.parametrize("role", list(Role))
def test_role_is_not_universal_authority(role: Role) -> None:
    expected = frozenset(Capability) if role is Role.STUDENT else frozenset()
    assert capabilities_for(frozenset({role})) == expected


def test_explicit_transaction_required() -> None:
    # No database queries: Session validation rejects absent and implicit units.
    engine = create_engine("postgresql+psycopg://unused:unused@127.0.0.1/unused")
    try:
        with Session(engine) as session:
            with pytest.raises(AuthorizationError):
                require_transaction(session)
            session.begin()
            require_transaction(session)
            session.rollback()
    finally:
        engine.dispose()


@pytest.mark.parametrize("pool", [StaticPool, SingletonThreadPool])
def test_context_rejects_shared_driver_pools(pool) -> None:
    """NFR-01: unsupported pools reject before opening a socket or setting GUCs."""
    engine = create_engine(
        "postgresql+psycopg://unused:unused@127.0.0.1/unused", poolclass=pool
    )
    try:
        with pytest.raises(AuthorizationError, match="context_engine_unsupported"):
            install_synthetic_pool_hygiene(engine)
    finally:
        engine.dispose()


@pytest.mark.parametrize("mode", ["unbound", "twophase"])
def test_context_rejects_unsupported_sessions_without_sql(mode) -> None:
    engine = create_engine("postgresql+psycopg://unused:unused@127.0.0.1/unused")
    try:
        with (
            Session(
                bind=engine if mode == "twophase" else None, twophase=mode == "twophase"
            ) as s,
            s.begin(),
            pytest.raises(AuthorizationError, match="context_session_unsupported"),
            synthetic_transaction_context(s, None),
        ):
            pytest.fail("unsupported Session entered context")
    finally:
        engine.dispose()
