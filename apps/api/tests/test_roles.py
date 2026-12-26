"""FR-03/04/19/NFR-06: role input and structural invariants without a database."""

from dataclasses import FrozenInstanceError, replace
from decimal import Decimal
from itertools import pairwise
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy.orm import Session

from lockin_api.catalog.models import RoleVersion
from lockin_api.catalog.roles import (
    MAX_REVISION,
    Requirement,
    RoleError,
    RoleRecord,
    clone_role_version,
    create_role,
    create_role_draft,
    get_role_version,
    list_published_roles,
    load_role_snapshot,
    publish_role_version,
    replace_role_requirements,
    retire_role_version,
    validate_mapping,
    validate_requirements,
    validate_role_version,
)


def requirement(**changes: Any) -> Requirement:
    return replace(Requirement(uuid4(), Decimal(1), Decimal("0.8"), 1, 60), **changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"weight": Decimal("NaN")},
        {"weight": Decimal("Infinity")},
        {"target": Decimal("sNaN")},
        {"target": Decimal("-Infinity")},
        {"weight": 1.0},
        {"weight": True},
        {"target": "0.8"},
        {"weight": Decimal(0)},
        {"weight": Decimal(1000000)},
        {"target": Decimal("1.000001")},
        {"target": Decimal("-0.1")},
        {"weight": Decimal("0.0000001")},
        {"target": Decimal("0.8000000")},
        {"weight": Decimal("1.0000001")},
        {"semester": True},
        {"semester": 0},
        {"semester": 9},
        {"semester": 1.0},
        {"effort_minutes": False},
        {"effort_minutes": 0},
        {"effort_minutes": 2147483648},
        {"is_required": 1},
        {"skill_id": "not-uuid"},
    ],
)
def test_role_requirement_validation(changes: dict[str, Any]) -> None:
    with pytest.raises(RoleError):
        validate_requirements([requirement(**changes)])


def test_role_numeric_boundaries_and_immutable_records() -> None:
    for weight in ("0.000001", "999999.999999"):
        for target in ("0.000001", "1"):
            validate_requirements(
                [
                    requirement(
                        weight=Decimal(weight),
                        target=Decimal(target),
                        semester=8,
                        effort_minutes=2147483647,
                    )
                ]
            )
    row = RoleRecord(uuid4(), "sde", "Synthetic SDE", "")
    with pytest.raises(FrozenInstanceError):
        row.title = "changed"  # type: ignore[misc]


def test_role_duplicate_and_batch_limits() -> None:
    row = requirement()
    with pytest.raises(RoleError, match="duplicate_requirement"):
        validate_requirements([row, row])
    with pytest.raises(RoleError, match="requirement_limit"):
        validate_requirements([requirement() for _ in range(257)])
    assert len(validate_requirements([requirement() for _ in range(256)])) == 256


def test_role_revision_exhaustion_and_dirty_transaction() -> None:
    from lockin_api.catalog.roles import _check_revision

    with pytest.raises(RoleError, match="revision_exhausted"):
        _check_revision(RoleVersion(revision=MAX_REVISION), MAX_REVISION)
    with Session() as session, session.begin():
        session.add(RoleVersion())
        with pytest.raises(RoleError, match="clean_transaction_required"):
            create_role(session, slug="synthetic", title="Synthetic")
        session.rollback()


def test_role_transitive_mandatory_and_semester_validation() -> None:
    a, b, c = [UUID(int=i) for i in (3, 2, 1)]
    edges = [(a, b), (b, c)]
    leaf = requirement(skill_id=c)
    assert {i.code for i in validate_mapping([leaf], edges)} == {"prerequisite_missing"}
    rows = [requirement(skill_id=a, is_required=False), requirement(skill_id=b), leaf]
    assert {i.code for i in validate_mapping(rows, edges)} == {"mandatory_prerequisite"}
    rows[0] = replace(rows[0], is_required=True, semester=2)
    assert {i.code for i in validate_mapping(rows, edges)} == {"semester_order"}
    rows[0] = replace(rows[0], semester=1)
    assert validate_mapping(rows, edges) == ()
    assert validate_mapping([requirement()], []) == ()  # isolated skill
    assert {i.code for i in validate_mapping([], [])} == {
        "requirements_empty",
        "mandatory_missing",
    }
    assert {i.code for i in validate_mapping([requirement(is_required=False)], [])} == {
        "mandatory_missing"
    }


def test_role_closure_limit_and_bounded_diagnostics() -> None:
    ids = [UUID(int=i + 1) for i in range(257)]
    with pytest.raises(RoleError, match="closure_limit"):
        validate_mapping([requirement(skill_id=ids[-1])], list(pairwise(ids)))
    edges = [(UUID(int=i + 1), UUID(int=1000 + i)) for i in range(120)]
    issues = validate_mapping([requirement(skill_id=b) for _, b in edges], edges)
    assert len(issues) == 100
    assert issues == validate_mapping(
        [requirement(skill_id=b) for _, b in edges], list(reversed(edges))
    )


def test_role_requires_clean_explicit_transaction_without_connecting() -> None:
    uid = uuid4()
    with Session() as session:
        commands = [
            lambda: create_role(session, slug="sde", title="Synthetic"),
            lambda: create_role_draft(session, uid, uid),
            lambda: clone_role_version(session, uid, uid),
            lambda: replace_role_requirements(session, uid, [], expected_revision=1),
            lambda: validate_role_version(session, uid),
            lambda: publish_role_version(
                session, uid, expected_revision=1, expected_current_id=None
            ),
            lambda: retire_role_version(session, uid, expected_revision=1),
            lambda: get_role_version(session, uid),
            lambda: list_published_roles(session),
            lambda: load_role_snapshot(session, uid),
        ]
        for call in commands:
            with pytest.raises(RoleError, match="clean_transaction_required"):
                call()


@pytest.mark.parametrize("revision", [True, 0, -1, MAX_REVISION + 1, 1.0])
def test_role_revision_inputs(revision: Any) -> None:
    with Session() as session, pytest.raises(RoleError, match="revision_invalid"):
        retire_role_version(session, uuid4(), expected_revision=revision)


@pytest.mark.parametrize(
    "slug", ["", "Upper", "double--dash", "under_score", "a" * 101]
)
def test_role_slug_inputs(slug: str) -> None:
    with Session() as session, pytest.raises(RoleError, match="slug_invalid"):
        create_role(session, slug=slug, title="Synthetic")


@pytest.mark.parametrize(
    "field,value",
    [
        ("title", ""),
        ("title", "  "),
        ("title", "x" * 201),
        ("description", "x" * 10001),
        ("description", "\x00"),
    ],
)
def test_role_text_inputs(field: str, value: str) -> None:
    args = {"title": "Synthetic", "description": "", field: value}
    with Session() as session, pytest.raises(RoleError):
        create_role(session, slug="synthetic", **args)


@pytest.mark.parametrize("limit", [True, 0, -1, 101, 1.5])
def test_role_page_limits(limit: Any) -> None:
    with Session() as session, pytest.raises(RoleError, match="limit_invalid"):
        list_published_roles(session, limit=limit)


@pytest.mark.parametrize(
    "cursor", ["", "broken", pytest.param(uuid4().hex, id="uuid4.hex"), 1]
)
def test_role_page_cursors(cursor: Any) -> None:
    with Session() as session, pytest.raises(RoleError, match="cursor_invalid"):
        list_published_roles(session, cursor=cursor)
