"""FR-03/04/19/NFR-06: deterministic generic milestones, no mastery claims."""

from dataclasses import FrozenInstanceError, replace
from decimal import Decimal, localcontext

import pytest

from lockin_api.catalog.content import TaughtSkill
from lockin_api.catalog.content_payloads import KINDS
from lockin_api.catalog.roadmap import build_roadmap, validate_roadmap
from lockin_api.catalog.roadmap_contracts import RoadmapError

from .roadmap_fixtures import (
    benchmark_inputs,
    career_fixture,
    inputs,
    requirement,
    resource,
    uid,
)


@pytest.mark.parametrize(
    "edges",
    [
        (),
        ((1, 2),),
        ((1, 2), (2, 3)),
        ((1, 2), (1, 3), (2, 4), (3, 4)),
        ((1, 2), (3, 4)),
    ],
)
def test_graph_shapes_and_shared_prerequisites(edges) -> None:
    data = inputs(
        tuple(requirement(i) for i in range(1, 6)),
        tuple((uid(a), uid(b)) for a, b in edges),
    )
    roadmap = build_roadmap(data)
    ids = [s.requirement.skill_id for s in roadmap.skills]
    assert len(ids) == len(set(ids)) == 5
    for a, b in edges:
        assert ids.index(uid(a)) < ids.index(uid(b))
    assert roadmap.effort.total_minutes == 150
    assert roadmap.skills[-1].requirement.skill_id == uid(5)


@pytest.mark.parametrize("semester", range(1, 9))
def test_eight_semesters_and_empty_milestones(semester: int) -> None:
    roadmap = build_roadmap(inputs((requirement(1, semester),)))
    assert tuple(s.semester for s in roadmap.semesters) == tuple(range(1, 9))
    for milestone in roadmap.semesters:
        assert milestone.effort.skill_count == int(milestone.semester == semester)
        assert milestone.effort.total_minutes == (
            10 if milestone.semester == semester else 0
        )
        assert milestone.coverage.total_skill_count == len(milestone.skills)


@pytest.mark.parametrize(
    "title",
    [
        "Synthetic Software Engineer",
        "Synthetic Data Scientist",
        "Synthetic AI/ML Engineer",
    ],
)
def test_representative_synthetic_careers(title: str) -> None:
    fixture = career_fixture(title)
    roadmap = build_roadmap(fixture)
    offset = fixture.role.version.requirements[0].skill_id.int - 1
    assert [s.requirement.skill_id for s in roadmap.skills] == [
        uid(i + offset) for i in range(1, 9)
    ]
    assert roadmap.effort.mandatory_minutes == 210
    assert roadmap.effort.optional_minutes == 150
    assert roadmap.mandatory_weight_denominator == Decimal(9)


def test_default_optional_selection_and_prerequisite_closure() -> None:
    data = career_fixture("Synthetic Software Engineer")
    default = build_roadmap(replace(data, selected_optional_skill_ids=()))
    elective = build_roadmap(data)
    assert default.effort.skill_count == 6
    assert elective.effort.skill_count == 8
    assert sum(not s.requirement.is_required for s in elective.skills) == 2
    assert default.mandatory_weight_denominator == elective.mandatory_weight_denominator
    assert elective.selected_optional_skill_ids == (uid(8),)
    assert uid(9) not in [s.requirement.skill_id for s in elective.skills]


@pytest.mark.parametrize(
    "selected", [(uid(1),), (uid(100),), (uid(8), uid(8)), ("invalid",), [uid(8)]]
)
def test_invalid_optional_selections(selected) -> None:
    with pytest.raises(RoadmapError):
        build_roadmap(
            replace(
                career_fixture("Synthetic Engineer"),
                selected_optional_skill_ids=selected,
            )
        )


@pytest.mark.parametrize(
    "edges,rows,code",
    [
        (((1, 1),), (requirement(1),), "self_edge"),
        (((1, 2), (2, 1)), (requirement(1), requirement(2)), "cycle"),
        (((1, 2), (1, 2)), (requirement(1), requirement(2)), "duplicate_edge"),
        (((1, 2),), (requirement(2),), "prerequisite_missing"),
        (
            ((1, 2),),
            (requirement(1, required=False), requirement(2)),
            "mandatory_prerequisite",
        ),
        (((1, 2),), (requirement(1, 2), requirement(2)), "semester_order"),
        ((), (), "requirements_empty"),
        ((), (requirement(1, required=False),), "mandatory_missing"),
    ],
)
def test_invalid_templates_are_rejected(edges, rows, code: str) -> None:
    with pytest.raises(RoadmapError) as caught:
        build_roadmap(inputs(rows, tuple((uid(a), uid(b)) for a, b in edges)))
    assert code in {caught.value.code, *(i.code for i in caught.value.issues)}


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_all_eight_resource_kinds(kind: str) -> None:
    roadmap = build_roadmap(replace(inputs(), resources=(resource(kind=kind),)))
    match = roadmap.skills[0].resources[0]
    assert match.kind == kind
    assert match.version_id == uid(20001)
    assert match.currently_eligible
    assert roadmap.coverage.covered_skill_count == 1
    assert roadmap.effort.total_minutes == 10  # Never resource duration (30).


@pytest.mark.parametrize(
    "changes",
    [
        {"state": "draft"},
        {"state": "review"},
        {"state": "approved"},
        {"state": "retired"},
        {"graph_id": uid(99)},
        {"license": "LicenseRef-Unapproved"},
        {"asset_licenses": ("LicenseRef-Unapproved",)},
        {"provenance_valid": False},
        {"references_valid": False},
        {"review_fingerprint": "b" * 64},
        {"skills": (TaughtSkill(uid(2)),)},
    ],
)
def test_ineligible_resources_excluded_before_ranking(changes) -> None:
    roadmap = build_roadmap(
        replace(inputs(), resources=(replace(resource(), **changes),))
    )
    assert roadmap.skills[0].resources == ()
    assert roadmap.coverage.skills_without_resources == (uid(1),)
    assert roadmap.diagnostics[0].code == "resources_missing"


def test_mapping_weight_gate_count_and_uuid_ranking() -> None:
    candidates = (
        resource(4),
        resource(3),
        replace(
            resource(2),
            skills=(TaughtSkill(uid(1), Decimal(2)),),
            prerequisite_skill_ids=(uid(2),),
        ),
        replace(resource(1), skills=(TaughtSkill(uid(1), Decimal(2)),)),
    )
    roadmap = build_roadmap(replace(inputs(), resources=candidates))
    assert [r.version_id for r in roadmap.skills[0].resources] == [
        uid(20000 + i) for i in (1, 2, 3, 4)
    ]
    assert roadmap.skills[0].resources[1].prerequisite_skill_ids == (uid(2),)


def test_semantic_determinism_and_decimal_canonicalization() -> None:
    original = replace(
        career_fixture("Synthetic Engineer"), resources=(resource(2), resource(1))
    )
    v = original.role.version
    shuffled = replace(
        original,
        role=replace(
            original.role,
            edges=tuple(reversed(original.role.edges)),
            version=replace(
                v,
                requirements=tuple(
                    replace(r, weight=Decimal("1.500000"), target=Decimal("0.800000"))
                    for r in reversed(v.requirements)
                ),
            ),
        ),
        resources=tuple(reversed(original.resources)),
    )
    assert build_roadmap(original) == build_roadmap(shuffled)
    changed = replace(original, resources=(replace(resource(), estimated_minutes=31),))
    assert (
        build_roadmap(original).input_fingerprint
        != build_roadmap(changed).input_fingerprint
    )
    assert len(build_roadmap(original).input_fingerprint) == 64


@pytest.mark.parametrize(
    "field,value",
    [("algorithm_version", "future"), ("ranking_version", "future"), ("mode", "guess")],
)
def test_unknown_versions_and_modes(field, value) -> None:
    with pytest.raises(RoadmapError):
        build_roadmap(replace(inputs(), **{field: value}))


def test_historical_snapshots_never_imply_current_consumption() -> None:
    data = inputs()
    historical = replace(
        data,
        mode="historical",
        role=replace(
            data.role,
            version=replace(data.role.version, state="retired", graph_state="retired"),
        ),
        resources=(replace(resource(), state="retired", graph_state="retired"),),
    )
    roadmap = build_roadmap(historical)
    assert not roadmap.currently_selectable
    assert not roadmap.skills[0].resources[0].currently_eligible
    assert roadmap.mode == "historical"
    with pytest.raises(RoadmapError, match="role_unavailable"):
        build_roadmap(replace(historical, mode="current"))


def test_graph_snapshot_state_conflict() -> None:
    with pytest.raises(RoadmapError, match="graph_snapshot_conflict"):
        build_roadmap(
            replace(inputs(), resources=(replace(resource(), graph_state="retired"),))
        )


@pytest.mark.parametrize(
    "changes",
    [
        {"resources": tuple(resource(i) for i in range(513))},
        {"resources": (resource(), resource())},
        {"resources": (replace(resource(), estimated_minutes=True),)},
        {"resources": (replace(resource(), material_fingerprint="bad"),)},
        {"resources": (replace(resource(), asset_licenses=("CC0-1.0",) * 65),)},
        {"resources": [resource()]},
        {"allowed_licenses": ()},
    ],
)
def test_resource_snapshot_bounds(changes) -> None:
    with pytest.raises(RoadmapError):
        build_roadmap(replace(inputs(), **changes))


def test_requirement_limit_and_exact_integer_aggregation() -> None:
    rows = tuple(
        replace(requirement(i), effort_minutes=2147483647) for i in range(1, 257)
    )
    roadmap = build_roadmap(inputs(rows))
    assert roadmap.effort.total_minutes == 256 * 2147483647
    with pytest.raises(RoadmapError, match="requirement_limit"):
        build_roadmap(inputs(rows + (requirement(257),)))


def test_nested_result_and_inputs_are_immutable() -> None:
    data = replace(inputs(), resources=(resource(),))
    roadmap = build_roadmap(data)
    for obj, field in (
        (data, "mode"),
        (data.resources[0], "state"),
        (roadmap, "mode"),
        (roadmap.skills[0].requirement, "target"),
        (roadmap.semesters[0], "semester"),
    ):
        with pytest.raises(FrozenInstanceError):
            setattr(obj, field, None)


def test_exact_limit_synthetic_benchmark_shape() -> None:
    data = benchmark_inputs()
    assert len(data.role.edges) == 25000
    assert len({v for e in data.role.edges for v in e}) == 5000
    assert len(data.role.version.requirements) == 256
    assert len(data.resources) == 512
    assert not validate_roadmap(data)
    roadmap = build_roadmap(data)
    assert roadmap.effort.skill_count == roadmap.coverage.covered_skill_count == 256
    assert roadmap.coverage.resource_version_count == 512


@pytest.mark.parametrize(
    "field,value",
    [
        ("weight", Decimal("NaN")),
        ("weight", Decimal("0.0000001")),
        ("target", Decimal("1.1")),
        ("semester", True),
        ("semester", 9),
        ("effort_minutes", 0),
        ("effort_minutes", True),
        ("is_required", 1),
    ],
)
def test_malformed_requirement_snapshots(field, value) -> None:
    with pytest.raises(RoadmapError):
        build_roadmap(inputs((replace(requirement(1), **{field: value}),)))


def test_unselected_incomplete_optional_branch_still_rejected() -> None:
    with pytest.raises(RoadmapError) as caught:
        build_roadmap(
            inputs(
                (requirement(1), requirement(3, required=False)), ((uid(2), uid(3)),)
            )
        )
    assert caught.value.issues[0].code == "prerequisite_missing"


@pytest.mark.parametrize("version", [0, True, 2147483648])
def test_role_semantic_version_is_bounded(version) -> None:
    data = inputs()
    with pytest.raises(RoadmapError, match="role_version_invalid"):
        build_roadmap(
            replace(
                data,
                role=replace(
                    data.role, version=replace(data.role.version, version=version)
                ),
            )
        )


def test_decimal_caller_context_cannot_change_ranking_or_denominator() -> None:
    rows = (
        replace(requirement(1), weight=Decimal("999999.999999")),
        replace(requirement(2), weight=Decimal("0.000002")),
    )
    data = replace(
        inputs(rows),
        resources=(
            replace(resource(1), skills=(TaughtSkill(uid(1), Decimal("1.123456")),)),
            replace(resource(2), skills=(TaughtSkill(uid(1), Decimal("1.123457")),)),
        ),
    )
    expected = build_roadmap(data)
    with localcontext() as context:
        context.prec = 2
        assert build_roadmap(data) == expected
    assert expected.mandatory_weight_denominator == Decimal("1000000.000001")
    assert expected.skills[0].resources[0].version_id == uid(20002)
