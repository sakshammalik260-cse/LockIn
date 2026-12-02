"""FR-01/NFR-01: pure persistence validation, not authentication tests."""

import pytest
from sqlalchemy.orm import Session

from lockin_api.identity.service import (
    IdentityError,
    provision_synthetic_account,
    validate_mapping,
    validate_profile,
    validate_transition,
)

STATES = ("pending", "active", "suspended", "deletion_pending", "deleted")
LEGAL = {
    ("pending", "active"),
    ("pending", "deletion_pending"),
    ("active", "suspended"),
    ("active", "deletion_pending"),
    ("suspended", "active"),
    ("suspended", "deletion_pending"),
}


@pytest.mark.parametrize("current", STATES)
@pytest.mark.parametrize("target", STATES)
def test_identity_transition_matrix(current: str, target: str) -> None:
    if (current, target) in LEGAL:
        validate_transition(current, target)
    else:
        with pytest.raises(IdentityError, match="transition_invalid"):
            validate_transition(current, target)


@pytest.mark.parametrize(
    "issuer,subject",
    [
        ("", "x"),
        (" ", "x"),
        ("x", ""),
        ("x", " "),
        ("x" * 513, "s"),
        ("i", "s" * 256),
        ("i", "?" * 257),
        ("i", "\x00"),
        ("i", "\ud800"),
    ],
)
def test_identity_mapping_bounds(issuer: str, subject: str) -> None:
    with pytest.raises(IdentityError, match="identity_invalid"):
        validate_mapping(issuer, subject)


def test_identity_valid_boundaries_and_exact_identifiers() -> None:
    validate_mapping("i" * 512, "s" * 255)
    validate_mapping("Synthetic:ISSUER", "Subject")
    validate_profile("x" * 100, "Asia/Kolkata", "en-IN", 4)


@pytest.mark.parametrize(
    "name,zone,locale,year",
    [
        ("", "UTC", "en", 1),
        (" " * 3, "UTC", "en", 1),
        ("x" * 101, "UTC", "en", 1),
        ("x", "No/SuchZone", "en", 1),
        ("x", "/etc/passwd", "en", 1),
        ("x", "UTC", "?", 1),
        ("x", "UTC", "en", 0),
        ("x", "UTC", "en", 5),
        ("x", "UTC", "en", True),
    ],
)
def test_identity_profile_validation(name, zone, locale, year) -> None:
    with pytest.raises(IdentityError):
        validate_profile(name, zone, locale, year)


def test_identity_requires_caller_transaction() -> None:
    with (
        Session() as session,
        pytest.raises(IdentityError, match="clean_transaction_required"),
    ):
        provision_synthetic_account(
            session, issuer="synthetic:test", subject="test", display_name="Synthetic"
        )
