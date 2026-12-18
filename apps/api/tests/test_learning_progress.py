"""FR-03/05/06/09: exact snapshots and unverified bounded learning activity."""

import json
from dataclasses import replace
from decimal import Decimal

import pytest
from pydantic import ValidationError

from lockin_api.application.workflows.student_learning import StudentCommand
from lockin_api.catalog.content import TaughtSkill
from lockin_api.catalog.roadmap import build_roadmap, input_fingerprint
from lockin_api.catalog.roadmap_contracts import RoadmapError
from lockin_api.catalog.roadmap_snapshot import (
    MAX_SNAPSHOT_BYTES,
    decode_snapshot,
    encode_snapshot,
    snapshot_fingerprint,
    snapshot_size,
)
from lockin_api.learning.progress_contracts import (
    ActivityState,
    LearningError,
    VideoState,
    decode_state,
    encode_state,
    normalize_intervals,
    update_video,
)
from lockin_api.operations.contracts import request_fingerprint

from .roadmap_fixtures import (
    benchmark_inputs,
    career_fixture,
    inputs,
    requirement,
    resource,
    uid,
)


@pytest.mark.parametrize(
    "title",
    [
        "Synthetic Software Engineer",
        "Synthetic Data Scientist",
        "Synthetic AI/ML Engineer",
    ],
)
def test_snapshot_semantic_round_trip(title: str) -> None:
    original = career_fixture(title)
    encoded = encode_snapshot(original)
    restored = decode_snapshot(json.loads(json.dumps(encoded)))
    assert build_roadmap(original) == build_roadmap(restored)
    assert encode_snapshot(restored) == encoded
    assert snapshot_fingerprint(encoded) == input_fingerprint(original)
    assert snapshot_size(encoded) < MAX_SNAPSHOT_BYTES


def test_snapshot_exact_decimal_uuid_and_canonical_order() -> None:
    original = replace(
        inputs(
            (
                replace(
                    requirement(1),
                    weight=Decimal("999999.999999"),
                    target=Decimal("0.000001"),
                ),
            )
        ),
        resources=(resource(2), resource(1)),
    )
    encoded = encode_snapshot(original)
    restored = decode_snapshot(encoded)
    assert restored.role.version.requirements[0].weight == Decimal("999999.999999")
    assert restored.role.version.requirements[0].target == Decimal("0.000001")
    assert restored.role.version.id == original.role.version.id
    assert isinstance(encoded["inputs"], str)
    assert "999999.999999" in encoded["inputs"]
    assert '"target":"0.000001"' in encoded["inputs"]
    assert (
        encode_snapshot(
            replace(original, resources=tuple(reversed(original.resources)))
        )
        == encoded
    )


@pytest.mark.parametrize(
    "change", ["extra", "whitespace", "decimal", "uuid", "algorithm"]
)
def test_snapshot_noncanonical_or_unavailable_algorithm_rejected(change: str) -> None:
    encoded = encode_snapshot(inputs())
    text = encoded["inputs"]
    assert isinstance(text, str)
    data = json.loads(text)
    if change == "extra":
        data["private_notes"] = "unapproved"
    elif change == "decimal":
        data["requirements"][0]["weight"] = "1.5"
    elif change == "uuid":
        data["role_id"] = "00000000-0000-0000-0000-00000000ABCD"
    elif change == "algorithm":
        data["algorithm_version"] = "unavailable-0"
    raw = (
        json.dumps(data, sort_keys=True, separators=(",", ":"))
        if change != "whitespace"
        else json.dumps(data, indent=2)
    )
    with pytest.raises(RoadmapError):
        decode_snapshot({"schema_version": 1, "inputs": raw})


@pytest.mark.parametrize(
    "snapshot",
    [
        {},
        {"schema_version": True, "inputs": "{}"},
        {"schema_version": 2, "inputs": "{}"},
        {"schema_version": 1, "inputs": {}},
        {"schema_version": 1, "inputs": "{}", "notes": "private"},
    ],
)
def test_snapshot_envelope_rejected(snapshot) -> None:
    with pytest.raises(RoadmapError):
        decode_snapshot(snapshot)


def test_snapshot_hard_limit_and_maximum_engine_counts() -> None:
    assert MAX_SNAPSHOT_BYTES == 33554432
    maximum = benchmark_inputs()
    encoded = encode_snapshot(maximum)
    assert snapshot_size(encoded) <= MAX_SNAPSHOT_BYTES
    assert input_fingerprint(decode_snapshot(encoded)) == input_fingerprint(maximum)
    with pytest.raises(RoadmapError, match="snapshot_limit"):
        decode_snapshot({"schema_version": 1, "inputs": "x" * MAX_SNAPSHOT_BYTES})
    # Valid character/count bounds can still exceed the byte ceiling after ASCII escaping.
    license_id = chr(0x754C) * 200
    oversized = replace(
        maximum,
        allowed_licenses=(license_id,),
        resources=tuple(
            replace(r, license=license_id, asset_licenses=(license_id,) * 64)
            for r in maximum.resources
        ),
    )
    with pytest.raises(RoadmapError, match="snapshot_limit"):
        encode_snapshot(oversized)


@pytest.mark.parametrize(
    "segments,expected",
    [
        ((), ()),
        (((0, 10),), ((0, 10),)),
        (((10, 20), (0, 10)), ((0, 20),)),
        (((0, 10), (3, 7), (7, 15), (0, 10)), ((0, 15),)),
        (((0, 5), (7, 10)), ((0, 5), (7, 10))),
    ],
)
def test_half_open_interval_union(segments, expected) -> None:
    assert normalize_intervals(segments, 100) == expected


@pytest.mark.parametrize(
    "segments",
    [
        [(0, 1)],
        ((0, 0),),
        ((2, 1),),
        ((-1, 3),),
        ((0, 101),),
        ((True, 3),),
        ((0, 1.5),),
        ((0,),),
        ((0, 1, 2),),
    ],
)
def test_malformed_intervals_rejected(segments) -> None:
    with pytest.raises(LearningError):
        normalize_intervals(segments, 100)


@pytest.mark.parametrize("duration", [0, -1, 604800001, True, 1.5])
def test_invalid_video_duration(duration) -> None:
    with pytest.raises(LearningError):
        normalize_intervals((), duration)


def test_seeking_is_independent_of_coverage_and_repeated_playback() -> None:
    initial = VideoState(schema_version=1, kind="video", duration_ms=1000)
    end = update_video(initial, duration_ms=1000, position_ms=1000, intervals=())
    assert end.watched_ms == 0 and end.playback_position_ms == 1000
    first = update_video(end, duration_ms=1000, position_ms=100, intervals=((0, 500),))
    repeated = update_video(
        first, duration_ms=1000, position_ms=0, intervals=((0, 500), (250, 500))
    )
    assert repeated.watched_ms == 500 and repeated.playback_position_ms == 0
    complete = update_video(
        repeated, duration_ms=1000, position_ms=999, intervals=((500, 1000),)
    )
    assert complete.watched_ms == 1000 and complete.watched_intervals == ((0, 1000),)
    assert initial.watched_ms == 0


@pytest.mark.parametrize(
    "duration,position", [(999, 0), (1000, -1), (1000, 1001), (True, 0), (1000, True)]
)
def test_video_position_or_duration_mismatch(duration, position) -> None:
    with pytest.raises(LearningError):
        update_video(
            VideoState(schema_version=1, kind="video", duration_ms=1000),
            duration_ms=duration,
            position_ms=position,
            intervals=(),
        )


def test_interval_fragmentation_limits_do_not_drop_coverage() -> None:
    fragments = tuple((i * 2, i * 2 + 1) for i in range(1024))
    state = VideoState(
        schema_version=1, kind="video", duration_ms=5000, watched_intervals=fragments
    )
    with pytest.raises(LearningError, match="interval_fragmentation"):
        update_video(state, duration_ms=5000, position_ms=0, intervals=((3000, 3001),))
    assert state.watched_intervals == fragments
    with pytest.raises(LearningError, match="interval_bounds"):
        update_video(state, duration_ms=5000, position_ms=0, intervals=((0, 1),) * 129)
    merged = update_video(
        state, duration_ms=5000, position_ms=0, intervals=((0, 2048),)
    )
    assert merged.watched_intervals == ((0, 2048),)


@pytest.mark.parametrize(
    "kind", ["lesson", "visualizer", "quiz", "problem", "paper", "project", "interview"]
)
def test_language_independent_kind_state_roundtrip(kind: str) -> None:
    state = ActivityState.model_validate(
        {"schema_version": 1, "kind": kind, "resume_marker": 1}
    )
    assert decode_state(encode_state(state)) == state


@pytest.mark.parametrize(
    "language",
    [
        "Python",
        "C",
        "C++",
        "Java",
        "JavaScript",
        "TypeScript",
        "DSA",
        "DevOps",
        "AI/ML",
        "research",
    ],
)
def test_progress_contract_does_not_encode_subject_or_language(language: str) -> None:
    state = ActivityState(schema_version=1, kind="lesson", resume_marker=0)
    assert set(encode_state(state)) == {"schema_version", "kind", "resume_marker"}


@pytest.mark.parametrize(
    "field", ["answer", "source_code", "notes", "mastery", "readiness", "ai_prompt"]
)
def test_private_or_inferred_fields_rejected(field: str) -> None:
    with pytest.raises(ValidationError):
        ActivityState.model_validate(
            {
                "schema_version": 1,
                "kind": "lesson",
                "resume_marker": 0,
                field: "private",
            }
        )


def test_state_size_and_invalid_stored_video() -> None:
    with pytest.raises(LearningError):
        decode_state(
            {
                "schema_version": 1,
                "kind": "lesson",
                "resume_marker": 0,
                "notes": "x" * 65536,
            }
        )
    for watched in ([[0, 10], [5, 20]], [[0, 10], [10, 20]]):
        with pytest.raises(LearningError):
            decode_state(
                {
                    "schema_version": 1,
                    "kind": "video",
                    "duration_ms": 100,
                    "playback_position_ms": 0,
                    "watched_intervals": watched,
                }
            )


def test_every_semantic_request_field_participates_in_idempotency() -> None:
    from lockin_api.application.workflows.student_learning import LEARNING_OPERATIONS

    command = StudentCommand(
        schema_version=1,
        operation_id=uid(1),
        action="video",
        expected_revision=1,
        duration_ms=1000,
        position_ms=100,
        intervals=((0, 100),),
    )
    original = request_fingerprint(
        command, operation="student.activity", catalogue=LEARNING_OPERATIONS
    )
    for field, value in (
        ("expected_revision", 2),
        ("position_ms", 101),
        ("intervals", ((0, 101),)),
        ("duration_ms", 1001),
        ("operation_id", uid(2)),
    ):
        changed = command.model_copy(update={field: value})
        assert (
            request_fingerprint(
                changed, operation="student.activity", catalogue=LEARNING_OPERATIONS
            )
            != original
        )


@pytest.mark.parametrize(
    "change",
    [
        {"action": "update"},
        {"action": "video"},
        {"action": "enroll"},
        {"action": "start", "marker": 1},
        {"action": "start", "expected_revision": True},
        {"action": "start", "position_ms": 0},
    ],
)
def test_command_shape_and_strict_revision(change) -> None:
    fields = {
        "schema_version": 1,
        "operation_id": uid(1),
        "action": "start",
        "expected_revision": 0,
    }
    fields.update(change)
    with pytest.raises(ValidationError):
        StudentCommand.model_validate(fields)


def maximum_snapshot_inputs():
    """Exact structural bounds, including maximal mapping/prerequisite/asset counts."""
    original = benchmark_inputs()
    skills = tuple(TaughtSkill(uid(i), Decimal("999999.999999")) for i in range(1, 257))
    licenses = tuple(
        "LicenseRef-Synthetic-" + str(i).zfill(3) + "x" * 176 for i in range(32)
    )
    rows = tuple(
        replace(
            r,
            weight=Decimal("999999.999999"),
            target=Decimal("0.999999"),
            effort_minutes=2147483647,
            is_required=i == 0,
        )
        for i, r in enumerate(original.role.version.requirements)
    )
    return replace(
        original,
        role=replace(
            original.role,
            version=replace(
                original.role.version, requirements=rows, version=2147483647
            ),
        ),
        selected_optional_skill_ids=tuple(r.skill_id for r in rows[1:]),
        allowed_licenses=licenses,
        resources=tuple(
            replace(
                r,
                version=2147483647,
                skills=skills,
                prerequisite_skill_ids=tuple(uid(i) for i in range(1, 257)),
                estimated_minutes=10080,
                license=licenses[0],
                asset_licenses=licenses * 2,
            )
            for r in original.resources
        ),
    )


def test_snapshot_maximum_structural_bounds_round_trip() -> None:
    original = maximum_snapshot_inputs()
    encoded = encode_snapshot(original)
    assert snapshot_size(encoded) <= MAX_SNAPSHOT_BYTES
    restored = decode_snapshot(encoded)
    assert input_fingerprint(restored) == input_fingerprint(original)
    assert len(restored.role.edges) == 25000
    assert len(restored.resources) == 512
    assert len(restored.resources[0].skills) == 256
    assert len(restored.resources[0].prerequisite_skill_ids) == 256
    assert len(restored.resources[0].asset_licenses) == 64
    assert len(restored.selected_optional_skill_ids) == 255
