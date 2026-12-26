"""FR-05/06/17/NFR-06/09: strict draft payload and boundary acceptance."""

from copy import deepcopy
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from lockin_api.catalog.content import (
    TaughtSkill,
    clone_content_version,
    create_content_draft,
    create_content_item,
    get_content_draft,
    list_content_items,
    list_content_versions,
    replace_content_skills,
    update_content_draft,
    validate_content_draft,
    validate_taught_skills,
)
from lockin_api.catalog.content_payloads import (
    KINDS,
    MAX_BODY_BYTES,
    ContentError,
    serialize_body,
    validate_payload,
    validate_url,
)

from .content_fixtures import LICENSE, TITLE, content_body


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_content_kind_payload_and_deep_immutability(kind: str) -> None:
    graph_id, skill_id = uuid4(), uuid4()
    body = content_body(kind, graph_id, skill_id)
    result = validate_payload(kind, body)
    assert result.graph_id == graph_id and result.objectives[0].skill_ids == (skill_id,)
    body["objectives"][0]["outcome"] = "Mutated outside"
    assert result.objectives[0].outcome != "Mutated outside"
    for target, field, value in (
        (result, "estimated_minutes", 99),
        (result.objectives[0], "outcome", "Mutated inside"),
    ):
        with pytest.raises(ValidationError):
            setattr(target, field, value)


@pytest.mark.parametrize("kind", sorted(KINDS))
@pytest.mark.parametrize("field", ["answer_key", "hidden_cases"])
def test_content_unknown_private_fields_rejected(kind: str, field: str) -> None:
    body = content_body(kind, uuid4(), uuid4())
    body[field] = {"private": "synthetic"}
    with pytest.raises(ContentError, match="payload_invalid"):
        validate_payload(kind, body)


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema_version", True),
        ("schema_version", 2),
        ("schema_version", "1"),
        ("estimated_minutes", True),
        ("estimated_minutes", 0),
        ("estimated_minutes", 10081),
        ("objectives", []),
        ("graph_id", "invalid"),
        ("prerequisite_skill_ids", ["invalid"]),
    ],
)
def test_content_envelope_rejections(field: str, value: Any) -> None:
    body = content_body("lesson", uuid4(), uuid4())
    body[field] = value
    with pytest.raises(ContentError):
        validate_payload("lesson", body)


def test_content_objective_bounds_and_duplicates() -> None:
    body = content_body("lesson", uuid4(), uuid4())
    for change in [
        [{"code": "Upper", "outcome": "Explain", "skill_ids": [str(uuid4())]}],
        [{"code": "valid", "outcome": "  ", "skill_ids": [str(uuid4())]}],
        [{"code": "valid", "outcome": "Explain", "skill_ids": []}],
        [body["objectives"][0], body["objectives"][0]],
        [
            {
                **body["objectives"][0],
                "skill_ids": [body["objectives"][0]["skill_ids"][0]] * 2,
            }
        ],
        [{**body["objectives"][0], "code": "o" + str(i)} for i in range(33)],
    ]:
        candidate = deepcopy(body)
        candidate["objectives"] = change
        with pytest.raises(ContentError):
            validate_payload("lesson", candidate)
    body["prerequisite_skill_ids"] = [str(uuid4())] * 2
    with pytest.raises(ContentError):
        validate_payload("lesson", body)


@pytest.mark.parametrize(
    "kind,field,value",
    [
        ("lesson", "worked_examples", []),
        ("lesson", "explanation", " "),
        ("video", "language", "invalid language"),
        ("video", "duration_seconds", True),
        ("video", "captions_available", "yes"),
        ("paper", "publication_year", True),
        ("paper", "authors", [" "]),
        ("paper", "sections", []),
        ("paper", "doi", "not-a-doi"),
        ("paper", "difficulty", "expert"),
        ("quiz", "examples", []),
        ("problem", "prompt", ""),
        ("visualizer", "configuration", {"operation": "run", "code": "synthetic"}),
        ("visualizer", "configuration", {"operation": "iterate", "values": [True]}),
        ("visualizer", "configuration", {"operation": "linear_search", "values": [1]}),
        ("project", "milestones", []),
        ("project", "expected_deliverables", []),
        ("interview", "difficulty", "unknown"),
    ],
)
def test_content_kind_specific_rejections(kind: str, field: str, value: Any) -> None:
    body = content_body(kind, uuid4(), uuid4())
    body[field] = value
    with pytest.raises(ContentError):
        validate_payload(kind, body)


def test_content_nested_unknown_fields_and_duplicate_references() -> None:
    body = content_body("lesson", uuid4(), uuid4())
    body["worked_examples"][0]["solution_key"] = "synthetic"
    with pytest.raises(ContentError):
        validate_payload("lesson", body)
    body = content_body("interview", uuid4(), uuid4())
    body["question_refs"] = [str(uuid4())] * 2
    with pytest.raises(ContentError, match="duplicate_reference"):
        validate_payload("interview", body)


def test_content_serialized_size_depth_and_object_limits() -> None:
    overhead = len(serialize_body({"text": ""}))
    assert (
        len(serialize_body({"text": "a" * (MAX_BODY_BYTES - overhead)}))
        == MAX_BODY_BYTES
    )
    with pytest.raises(ContentError, match="body_size"):
        serialize_body({"text": "a" * (MAX_BODY_BYTES - overhead + 1)})
    body = content_body("lesson", uuid4(), uuid4())
    body["objectives"] = [
        {**body["objectives"][0], "code": "objective_" + str(i)} for i in range(32)
    ]
    assert len(validate_payload("lesson", body).objectives) == 32
    body["prerequisite_skill_ids"] = [str(uuid4()) for _ in range(256)]
    assert len(validate_payload("lesson", body).prerequisite_skill_ids) == 256
    body["prerequisite_skill_ids"].append(str(uuid4()))
    with pytest.raises(ContentError):
        validate_payload("lesson", body)
    nested: dict[str, Any] = {}
    nested["child"] = nested
    with pytest.raises(ContentError, match="body_depth"):
        serialize_body(nested)
    with pytest.raises(ContentError, match="body_complexity"):
        serialize_body({"array": [0] * 10001})
    with pytest.raises(ContentError, match="body_object_required"):
        validate_payload("lesson", [])  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "weight",
    [
        True,
        1.0,
        Decimal("NaN"),
        Decimal("sNaN"),
        Decimal("Infinity"),
        Decimal(0),
        Decimal(1000000),
        Decimal("1.0000001"),
        Decimal("1.0000000"),
    ],
)
def test_content_mapping_weight_rejections(weight: Any) -> None:
    with pytest.raises(ContentError):
        validate_taught_skills([TaughtSkill(uuid4(), weight)])


def test_content_mapping_boundaries() -> None:
    for value in ("0.000001", "999999.999999"):
        assert validate_taught_skills([TaughtSkill(uuid4(), Decimal(value))])
    row = TaughtSkill(uuid4())
    with pytest.raises(ContentError, match="duplicate_taught_skill"):
        validate_taught_skills([row, row])
    for skills in ([], [TaughtSkill(uuid4()) for _ in range(257)]):
        with pytest.raises(ContentError, match="taught_skill_limit"):
            validate_taught_skills(skills)


@pytest.mark.parametrize(
    "url",
    [
        "http://example.test",
        "javascript:synthetic",
        "https://",
        "https://user:synthetic@example.test",
        "https://example.test/space here",
        "https://[bad",
        "https://example.test:99999",
    ],
)
def test_content_url_validation(url: str) -> None:
    with pytest.raises(ValueError):
        validate_url(url)


def test_content_clean_transaction_required() -> None:
    uid = uuid4()
    body = content_body("lesson", uid, uid)
    with Session() as session:
        calls = [
            lambda: create_content_item(session, kind="lesson", slug="synthetic"),
            lambda: create_content_draft(
                session,
                uid,
                author_id=uid,
                title=TITLE,
                body=body,
                license=LICENSE,
                skills=[TaughtSkill(uid)],
            ),
            lambda: clone_content_version(session, uid, author_id=uid),
            lambda: update_content_draft(
                session,
                uid,
                expected_revision=1,
                title=TITLE,
                body=body,
                license=LICENSE,
            ),
            lambda: replace_content_skills(
                session, uid, [TaughtSkill(uid)], expected_revision=1
            ),
            lambda: get_content_draft(session, uid),
            lambda: validate_content_draft(session, uid),
            lambda: list_content_items(session),
            lambda: list_content_versions(session, uid),
        ]
        for call in calls:
            with pytest.raises(ContentError, match="clean_transaction_required"):
                call()


@pytest.mark.parametrize("limit", [True, 0, -1, 101, 1.0])
def test_content_page_limits(limit: Any) -> None:
    with Session() as session, pytest.raises(ContentError, match="limit_invalid"):
        list_content_items(session, limit=limit)


@pytest.mark.parametrize(
    "cursor", ["", "broken", pytest.param(uuid4().hex, id="uuid4.hex"), 1]
)
def test_content_page_cursors(cursor: Any) -> None:
    with Session() as session, pytest.raises(ContentError, match="cursor_invalid"):
        list_content_items(session, cursor=cursor)
