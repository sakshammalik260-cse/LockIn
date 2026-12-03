"""FR-01/NFR-01/03/06: synthetic policy, contract and transaction boundaries."""

from dataclasses import FrozenInstanceError, replace
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from lockin_api.consent.policy import (
    DISABLED_CATALOGUE,
    PURPOSES,
    ConsentError,
    PolicyCatalogue,
    SyntheticPolicy,
    validate_purpose,
    validate_version,
)
from lockin_api.consent.service import bounded_timeout, grant

P = "ai_personalization"


@pytest.mark.parametrize("purpose", sorted(PURPOSES))
def test_consent_default_authority_disabled(purpose: str) -> None:
    assert DISABLED_CATALOGUE.active_version(purpose) is None
    assert not DISABLED_CATALOGUE.known(purpose, "synthetic.v1")


@pytest.mark.parametrize("version", ["", "a" * 65, "v 1", "Ã©", "v1\n", "v\x00"])
def test_consent_policy_version_bounds(version: str) -> None:
    with pytest.raises(ConsentError, match="policy_version_invalid"):
        validate_version(version)


def test_consent_catalogue_transition_retains_immutable_history() -> None:
    first = SyntheticPolicy(P, "synthetic.v1", "Synthetic notice one", True)
    second = SyntheticPolicy(P, "synthetic.v2", "Synthetic notice two", True)
    original = PolicyCatalogue((first,))
    current = original.successor((replace(first, active=False), second))
    assert original.active_version(P) == "synthetic.v1"
    assert current.active_version(P) == "synthetic.v2"
    assert current.known(P, "synthetic.v1")
    with pytest.raises(FrozenInstanceError):
        first.contents = "replacement"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        current.policies = ()  # type: ignore[misc]
    for entries in (
        (first, replace(second, active=False)),  # retired version reactivation
        (replace(first, active=False, contents="different"), second),
        (second,),  # losing archived notice
    ):
        with pytest.raises(ConsentError, match="policy_history_invalid"):
            current.successor(entries)


def test_consent_catalogue_rejects_ambiguity_and_invalid_entries() -> None:
    first = SyntheticPolicy(P, "synthetic.v1", "Synthetic one", True)
    for entries in ((first, first), (first, replace(first, version="synthetic.v2"))):
        with pytest.raises(ConsentError, match="catalogue_ambiguous"):
            PolicyCatalogue(entries)
    with pytest.raises(ConsentError, match="purpose_invalid"):
        validate_purpose("unknown")
    with pytest.raises(ConsentError, match="synthetic_policy_invalid"):
        SyntheticPolicy(P, "production.v1", "not approved", True)
    with pytest.raises(ConsentError, match="synthetic_policy_invalid"):
        SyntheticPolicy(P, "synthetic.v1", " ")
    with pytest.raises(ConsentError, match="catalogue_invalid"):
        PolicyCatalogue((object(),))  # type: ignore[arg-type]
    with pytest.raises(ConsentError, match="catalogue_invalid"):
        PolicyCatalogue([])  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "current,limit,result",
    [(0, 1000, "1000ms"), (5, 1000, "5ms"), (5000, 3000, "3000ms")],
)
def test_consent_timeouts_never_weaken_caller(
    current: int, limit: int, result: str
) -> None:
    assert bounded_timeout(current, limit) == result


def test_consent_requires_caller_transaction_without_connecting() -> None:
    with (
        Session() as session,
        pytest.raises(ConsentError, match="clean_transaction_required"),
    ):
        grant(
            session,
            uuid4(),
            purpose=P,
            policy_version="synthetic.v1",
            request_id=uuid4(),
            expected_revision=0,
        )


@pytest.mark.parametrize("revision", [-1, True, 9223372036854775808])
def test_consent_invalid_precondition_without_connecting(revision: int) -> None:
    with (
        Session() as session,
        pytest.raises(ConsentError, match="expected_revision_invalid"),
    ):
        grant(
            session,
            uuid4(),
            purpose=P,
            policy_version="synthetic.v1",
            request_id=uuid4(),
            expected_revision=revision,
        )
