"""FR-09/29/NFR-09: typed private specifications, bounds and public exclusions."""

from dataclasses import fields
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from lockin_api.application.workflows.content_governance import (
    PublicAsset,
    PublicSample,
    PublishedSnapshot,
    content_fingerprint,
    get_private_assessment,
    get_published_snapshot,
    list_content_reviews,
    publish_content,
    record_content_review,
    replace_assets,
    replace_judge_cases,
    restore_content_version,
    retire_content,
    set_assessment_spec,
    submit_content_for_review,
)
from lockin_api.catalog.content_payloads import ContentError
from lockin_api.catalog.governance_contracts import (
    AnswerSpec,
    AssetMetadata,
    CaseSpec,
    RubricSpec,
    validate_asset_owner,
    validate_cases,
    validate_scoring_spec,
)

from .governance_fixtures import answer_spec, rubric_spec


def test_governance_typed_specs_and_immutable_records() -> None:
    spec = validate_scoring_spec(answer_spec())
    assert isinstance(spec, AnswerSpec) and spec.question_id == "main"
    rubric = validate_scoring_spec(rubric_spec(["milestone"]))
    assert isinstance(rubric, RubricSpec)
    for target, name, value in [
        (spec, "explanation", "Changed"),
        (rubric.criteria[0], "description", "Changed"),
    ]:
        with pytest.raises(ValidationError):
            setattr(target, name, value)


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema_version", True),
        ("schema_version", 2),
        ("question_id", "missing"),
        ("correct_answers", []),
        ("correct_answers", [" "]),
        ("accepted_alternatives", ["Synthetic answer"]),
        ("weight", "NaN"),
        ("weight", "Infinity"),
        ("weight", "0"),
        ("weight", "1000000"),
        ("weight", "1.0000001"),
        ("weight", "1.0000000"),
        ("grading_mode", "execute"),
        ("explanation", ""),
        ("hidden_code", "synthetic"),
    ],
)
def test_governance_invalid_answer_specs(field: str, value: Any) -> None:
    body = answer_spec()
    body[field] = value
    with pytest.raises(ContentError):
        validate_scoring_spec(body)


def test_governance_rubric_and_spec_size_limits() -> None:
    with pytest.raises(ContentError, match="duplicate_rubric_target"):
        validate_scoring_spec(rubric_spec(["same", "same"]))
    body = answer_spec()
    body["explanation"] = "x" * 50000
    body["accepted_alternatives"] = ["a" * 200 + str(i) for i in range(16)]
    with pytest.raises(ContentError):
        validate_scoring_spec(body)
    for weight in ("0.000001", "999999.999999"):
        body = answer_spec()
        body["weight"] = weight
        assert isinstance(validate_scoring_spec(body), AnswerSpec)


@pytest.mark.parametrize(
    "suffix",
    [
        "../private",
        "dir/../private",
        "/private",
        "bad name",
        "file?token=x",
        "dir//file",
    ],
)
def test_governance_asset_ownership(suffix: str) -> None:
    uid = uuid4()
    asset = AssetMetadata(
        kind="image",
        object_key=f"content/{uid}/{suffix}",
        mime_type="image/png",
        sha256="0" * 64,
        license="CC-BY-4.0",
    )
    with pytest.raises(ContentError, match="asset_owner_invalid"):
        validate_asset_owner(asset, uid)


def test_governance_asset_kind_source_and_hash_validation() -> None:
    uid = uuid4()
    asset = AssetMetadata(
        kind="diagram",
        object_key=f"content/{uid}/diagram.svg",
        mime_type="image/svg+xml",
        sha256="a" * 64,
        license="CC-BY-4.0",
    )
    validate_asset_owner(asset, uid)
    with pytest.raises(ContentError):
        validate_asset_owner(asset, uuid4())
    with pytest.raises(ContentError, match="asset_mime_invalid"):
        validate_asset_owner(
            asset.model_copy(update={"mime_type": "application/octet-stream"}), uid
        )
    with pytest.raises(ValidationError):
        AssetMetadata(
            kind="image",
            object_key="synthetic",
            mime_type="image/png",
            sha256="bad",
            license="CC-BY-4.0",
        )
    video = AssetMetadata(
        kind="video_reference",
        object_key=f"content/{uid}/video",
        mime_type="text/uri-list",
        sha256="0" * 64,
        license="CC-BY-4.0",
    )
    with pytest.raises(ContentError, match="asset_source_required"):
        validate_asset_owner(video, uid)


def test_governance_case_order_duplicates_and_empty_values() -> None:
    a = CaseSpec(
        ordinal=0, is_public=True, input="", expected_output="", weight=Decimal(1)
    )
    b = CaseSpec(
        ordinal=1,
        is_public=False,
        input="hidden synthetic",
        expected_output="expected",
        weight=Decimal(1),
    )
    assert validate_cases((b, a)) == (a, b)
    with pytest.raises(ContentError, match="case_order_invalid"):
        validate_cases((b,))
    with pytest.raises(ContentError, match="duplicate_case_input"):
        validate_cases((a, b.model_copy(update={"input": ""})))
    with pytest.raises(ContentError, match="case_limit"):
        validate_cases(())


@pytest.mark.parametrize(
    "field,value",
    [
        ("ordinal", True),
        ("ordinal", -1),
        ("ordinal", 64),
        ("is_public", "true"),
        ("input", "x" * 32769),
        ("input", "é" * 20000),
        ("expected_output", "\x00"),
        ("weight", Decimal("NaN")),
        ("weight", Decimal("1.0000001")),
    ],
)
def test_governance_case_bounds(field: str, value: Any) -> None:
    values = {
        "ordinal": 0,
        "is_public": True,
        "input": "synthetic",
        "expected_output": "expected",
        "weight": Decimal(1),
        field: value,
    }
    with pytest.raises(ValidationError):
        CaseSpec(**values)


def test_governance_public_projection_has_no_private_fields() -> None:
    forbidden = {
        "author_id",
        "reviewer_id",
        "notes",
        "fingerprint",
        "correct_answers",
        "scoring_spec",
        "object_key",
        "weight",
        "is_public",
    }
    for projection in (PublishedSnapshot, PublicAsset, PublicSample):
        assert not forbidden & {field.name for field in fields(projection)}


def test_governance_explicit_transaction_precondition() -> None:
    uid = uuid4()
    with Session() as s:
        calls = [
            lambda: submit_content_for_review(s, uid, expected_revision=1),
            lambda: content_fingerprint(s, uid),
            lambda: record_content_review(
                s,
                uid,
                reviewer_id=uid,
                expected_revision=1,
                expected_fingerprint="0" * 64,
                decision="approve",
            ),
            lambda: publish_content(
                s, uid, expected_revision=1, expected_current_id=None
            ),
            lambda: restore_content_version(
                s, uid, expected_revision=1, expected_current_id=None
            ),
            lambda: retire_content(s, uid, expected_revision=1),
            lambda: replace_assets(s, uid, [], expected_revision=1),
            lambda: set_assessment_spec(s, uid, answer_spec(), expected_revision=1),
            lambda: replace_judge_cases(s, uid, [], expected_revision=1),
            lambda: get_private_assessment(s, uid),
            lambda: get_published_snapshot(s, uid),
            lambda: list_content_reviews(s, uid),
        ]
        for call in calls:
            with pytest.raises(ContentError, match="clean_transaction_required"):
                call()
