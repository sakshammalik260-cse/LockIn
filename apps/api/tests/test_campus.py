"""FR-25/28/NFR-01: pure campus validation, state-machine, and contract tests."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from lockin_api.campus.service import (
    INSTITUTION_STATUSES,
    MEMBERSHIP_ROLES,
    MEMBERSHIP_STATUSES,
    CampusError,
    _decode_cursor,
    _encode_cursor,
    activate_membership,
    create_institution,
    create_pending_membership,
    list_institution_memberships,
    list_user_memberships,
    reinstate_institution,
    reinstate_membership,
    retire_institution,
    revoke_membership,
    suspend_institution,
    suspend_membership,
    update_institution,
    update_membership_assignment,
    validate_cohort,
    validate_institution_name,
    validate_institution_slug,
    validate_institution_transition,
    validate_membership_role,
    validate_membership_transition,
    validate_version,
)

LEGAL_INSTITUTION_TRANSITIONS = {
    ("active", "suspended"),
    ("active", "retired"),
    ("suspended", "active"),
    ("suspended", "retired"),
}

LEGAL_MEMBERSHIP_TRANSITIONS = {
    ("pending", "active"),
    ("pending", "revoked"),
    ("active", "suspended"),
    ("active", "revoked"),
    ("suspended", "active"),
    ("suspended", "revoked"),
}


@pytest.mark.parametrize("current", sorted(INSTITUTION_STATUSES))
@pytest.mark.parametrize("target", sorted(INSTITUTION_STATUSES))
def test_institution_transition_matrix(current: str, target: str) -> None:
    if (current, target) in LEGAL_INSTITUTION_TRANSITIONS:
        validate_institution_transition(current, target)
    else:
        with pytest.raises(CampusError, match="institution_transition_invalid"):
            validate_institution_transition(current, target)


@pytest.mark.parametrize("current", sorted(MEMBERSHIP_STATUSES))
@pytest.mark.parametrize("target", sorted(MEMBERSHIP_STATUSES))
def test_membership_transition_matrix(current: str, target: str) -> None:
    if (current, target) in LEGAL_MEMBERSHIP_TRANSITIONS:
        validate_membership_transition(current, target)
    else:
        with pytest.raises(CampusError, match="membership_transition_invalid"):
            validate_membership_transition(current, target)


@pytest.mark.parametrize(
    "name",
    ["", "   ", "\t\n", "x" * 201, "Bad\x00Name"],
)
def test_invalid_institution_names(name: str) -> None:
    with pytest.raises(CampusError, match="institution_name_invalid"):
        validate_institution_name(name)


@pytest.mark.parametrize(
    "slug",
    [
        "",
        " ",
        "Upper-Case",
        "under_score",
        "-leading",
        "trailing-",
        "double--hyphen",
        "has space",
        "a" * 101,
        "slug\n",
        "café",
    ],
)
def test_invalid_institution_slugs(slug: str) -> None:
    with pytest.raises(CampusError, match="institution_slug_invalid"):
        validate_institution_slug(slug)


@pytest.mark.parametrize(
    "cohort",
    [
        "",
        " ",
        ".leading-dot",
        "-leading-dash",
        "_leading-underscore",
        "has space",
        "a" * 65,
        "2026\n",
        "batch/1",
        "é",
    ],
)
def test_invalid_cohorts(cohort: str) -> None:
    with pytest.raises(CampusError, match="cohort_invalid"):
        validate_cohort(cohort)


@pytest.mark.parametrize(
    "role",
    ["", "admin", "institution_admin", "reviewer", "author", "campus", "STUDENT"],
)
def test_invalid_membership_roles(role: str) -> None:
    with pytest.raises(CampusError, match="membership_role_invalid"):
        validate_membership_role(role)


@pytest.mark.parametrize("version", [0, -1, True, False, 9223372036854775808])
def test_invalid_versions(version: int) -> None:
    with pytest.raises(CampusError, match="version_invalid"):
        validate_version(version)


def test_valid_boundary_inputs() -> None:
    validate_institution_name("A" * 200)
    validate_institution_slug("a" * 100)
    validate_institution_slug("mit-2026-cse")
    validate_cohort("A" * 64)
    validate_cohort("2026-BTech.CSE_A")
    for role in MEMBERSHIP_ROLES:
        validate_membership_role(role)
    validate_version(1)
    validate_version(9223372036854775807)


def test_cursor_roundtrip_and_rejection() -> None:
    ts = datetime(2026, 12, 9, 10, 30, 0, 123456, tzinfo=UTC)
    uid = uuid4()
    encoded = _encode_cursor(ts, uid)
    assert _decode_cursor(encoded) == (ts, uid)
    for bad in [
        "",
        "not-a-cursor",
        "2026-12-09T10:30:00|not-uuid",
        f"2026-12-09T10:30:00|{uid}",  # naive timestamp
        f"2026-12-09T10:30:00+00:00|{uid.hex}",  # noncanonical uuid text
        f"{encoded}|extra",
    ]:
        with pytest.raises(CampusError, match="cursor_invalid"):
            _decode_cursor(bad)


def test_campus_requires_clean_caller_transaction_without_connecting() -> None:
    uid = uuid4()
    with Session() as session:
        for fn in (
            lambda: create_institution(session, name="Test Univ", slug="test-univ"),
            lambda: update_institution(
                session, uid, name="Updated", expected_version=1
            ),
            lambda: suspend_institution(session, uid, expected_version=1),
            lambda: reinstate_institution(session, uid, expected_version=1),
            lambda: retire_institution(session, uid, expected_version=1),
            lambda: create_pending_membership(
                session, institution_id=uid, user_id=uid, cohort="2026-cse"
            ),
            lambda: activate_membership(session, uid, expected_version=1),
            lambda: suspend_membership(session, uid, expected_version=1),
            lambda: reinstate_membership(session, uid, expected_version=1),
            lambda: revoke_membership(session, uid, expected_version=1),
            lambda: update_membership_assignment(
                session, uid, expected_version=1, cohort="2027-cse"
            ),
            lambda: list_user_memberships(session, uid),
            lambda: list_institution_memberships(session, uid),
        ):
            with pytest.raises(CampusError, match="clean_transaction_required"):
                fn()


def test_campus_pagination_and_filter_validation_without_connecting() -> None:
    uid = uuid4()
    with Session() as session:
        for bad_limit in (0, -1, 101, True):
            with pytest.raises(CampusError, match="limit_invalid"):
                list_institution_memberships(session, uid, limit=bad_limit)
            with pytest.raises(CampusError, match="limit_invalid"):
                list_user_memberships(session, uid, limit=bad_limit)
        with pytest.raises(CampusError, match="update_empty"):
            update_membership_assignment(session, uid, expected_version=1)
        page = list_institution_memberships(
            session, uid, status="pending", effective_only=True
        )
        assert page.items == () and page.next_cursor is None
        user_page = list_user_memberships(
            session, uid, status="revoked", effective_only=True
        )
        assert user_page.items == () and user_page.next_cursor is None
