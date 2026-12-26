"""FR-04/FR-25: deterministic curriculum input bounds and alignment semantics."""

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError

from lockin_api.application.workflows.curriculum_alignment import (
    MAX_SELECTED,
    AlignmentError,
    AlignmentRequest,
    align,
    encode_alignment,
)
from lockin_api.campus.curriculum import (
    MAX_SUBJECT_SKILLS,
    SubjectInput,
    SubjectVersion,
    validated,
)
from lockin_api.campus.service import CampusError
from lockin_api.career.switching import Observation
from lockin_api.catalog.roadmap import build_roadmap
from lockin_api.intelligence.contracts import ModelRecord, Parameters, fingerprint

from .roadmap_fixtures import benchmark_inputs, inputs, requirement, uid

NOW = datetime(2026, 1, 1, tzinfo=UTC)
MODEL = ModelRecord(uid(900), "bkt", "synthetic-v1", Parameters(), "a" * 64, NOW)


def _subject(number, skills, *, lineage=None, version=1, title="Synthetic subject"):
    return SubjectVersion(
        uid(number), uid(lineage or number), None, title, 1, version, skills, NOW
    )


def _unknown(roadmap):
    return tuple(
        Observation(skill, "unknown", None, 0, fingerprint([]), 0, 0, 0, 0, None, None)
        for skill in sorted(s.requirement.skill_id for s in roadmap.skills)
    )


def _align(subjects, target, observations=None):
    roadmap = build_roadmap(target)
    return align(
        subjects,
        roadmap,
        observations or _unknown(roadmap),
        MODEL,
        frozenset(r.skill_id for r in target.role.version.requirements),
    )


def test_curriculum_input_exact_bounds_and_order():
    skills = tuple(uid(i) for i in range(MAX_SUBJECT_SKILLS + 1))
    accepted = SubjectInput(title="x" * 200, term=8, skill_ids=skills[:64][::-1])
    assert len(accepted.skill_ids) == 64
    assert accepted.skill_ids == tuple(sorted(accepted.skill_ids))
    assert SubjectInput(title="x", term=1, skill_ids=()).skill_ids == ()
    valid = {"title": "x", "term": 1, "skill_ids": ()}
    for change in (
        {"skill_ids": skills},
        {"skill_ids": (uid(1), uid(1))},
        {"skill_ids": (str(uid(1)),)},
        {"title": ""},
        {"title": " \t"},
        {"title": "a\x00b"},
        {"title": "x" * 201},
        {"term": 0},
        {"term": 9},
        {"term": True},
        {"term": None},
        {"credits": 4},
    ):
        with pytest.raises(ValidationError):
            SubjectInput(**{**valid, **change})
    bypass = SubjectInput.model_construct(title="x", term=9, skill_ids=())
    with pytest.raises(CampusError, match="subject_invalid"):
        validated(bypass)


def test_curriculum_selection_exact_bounds():
    ids = tuple(uid(i) for i in range(MAX_SELECTED + 1))
    base = {
        "role_version_id": uid(1),
        "graph_version_id": uid(2),
        "model_id": uid(3),
    }
    accepted = AlignmentRequest(subject_version_ids=ids[:128][::-1], **base)
    assert accepted.subject_version_ids == tuple(sorted(ids[:128]))
    for rejected in ((), ids, (uid(1), uid(1))):
        with pytest.raises(ValidationError):
            AlignmentRequest(subject_version_ids=rejected, **base)


def test_curriculum_mapping_and_mastery_are_independent():
    target = replace(
        inputs(
            (
                requirement(1),
                requirement(2),
                requirement(3),
                requirement(4),
                requirement(5, required=False),
                requirement(6, required=False),
            ),
            ((uid(1), uid(2)), (uid(3), uid(4))),
        ),
        selected_optional_skill_ids=(uid(5),),
    )
    rows = list(_unknown(build_roadmap(target)))
    target_value = requirement(1).target
    for index, probability in ((0, target_value), (1, Decimal("0.1")), (3, Decimal(1))):
        rows[index] = replace(
            rows[index],
            status="observed",
            probability=probability,
            independent_count=1,
        )
    subjects = (
        _subject(101, (uid(1), uid(2))),
        _subject(100, (uid(1), uid(5), uid(6), uid(99))),
    )
    result = _align(subjects, target, tuple(rows))
    a, b, c, d, e = result.skills
    assert a.subject_version_ids == (uid(100), uid(101)) and a.mapped
    assert a.outcome == "meets_target" and a.next_action == "none"
    assert b.mapped and b.outcome == "below_target" and b.next_action == "learn"
    assert not c.mapped and c.additional_prerequisite
    assert c.outcome == "unknown" and c.probability is None and c.gap is None
    assert c.next_action == "assess"
    assert not d.mapped and d.outcome == "meets_target"
    assert not d.prerequisite and not d.additional_prerequisite
    assert e.mapped and not e.mandatory and e.outcome == "unknown"
    assert a.prerequisite and not a.additional_prerequisite
    assert [
        (o.skill_id, o.unselected_optional) for o in result.outside_requirements
    ] == [
        (uid(6), True),
        (uid(99), False),
    ]
    coverage = result.coverage
    assert (coverage.mandatory_mapped, coverage.mandatory_total) == (2, 4)
    assert (coverage.optional_mapped, coverage.optional_total) == (1, 1)
    # Mapping changes neither the requirement set nor its declared effort.
    assert result.roadmap == build_roadmap(target)
    assert _align((_subject(1, ()),), target).roadmap == result.roadmap


def test_curriculum_alignment_is_deterministic_and_version_bound():
    target = inputs((requirement(1), requirement(2)))
    first = (_subject(10, (uid(1),)), _subject(11, (uid(2),)))
    result = _align(first, target)
    assert result == _align(first[::-1], target)
    assert encode_alignment(result) == encode_alignment(_align(first[::-1], target))
    revised = _align((_subject(12, (uid(1),), lineage=10, version=2), first[1]), target)
    assert revised.coverage == result.coverage
    assert revised.mapping_fingerprint != result.mapping_fingerprint
    assert revised.input_fingerprint != result.input_fingerprint
    with pytest.raises(AlignmentError, match="subject_version_conflict"):
        _align((first[0], _subject(12, (), lineage=10, version=2)), target)


def test_curriculum_maximum_pure_alignment_is_complete():
    target = benchmark_inputs()
    roadmap = build_roadmap(target)
    subjects = tuple(
        _subject(100000 + s, tuple(UUID(int=10**9 + s * 64 + i) for i in range(64)))
        for s in range(MAX_SELECTED)
    )
    result = _align(subjects, target, _unknown(roadmap))
    assert len(result.outside_requirements) == 8192
    assert sum(s.mapped_skill_count for s in result.subjects) == 8192
    assert not any(s.mapped for s in result.skills)
    assert encode_alignment(result)
