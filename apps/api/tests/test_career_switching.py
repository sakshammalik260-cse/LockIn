"""FR-26: deterministic identity, gaps, effort and expiry boundaries."""

from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal, localcontext
from time import perf_counter

import pytest

from lockin_api.career.switching import (
    ALGORITHM,
    LIFETIME,
    Observation,
    SwitchError,
    SwitchInputs,
    SwitchRequest,
    compare,
    decode,
    encode,
    require_unexpired,
)
from lockin_api.catalog.roadmap import build_roadmap
from lockin_api.catalog.roadmap_snapshot import MAX_SNAPSHOT_BYTES, snapshot_size
from lockin_api.intelligence.contracts import fingerprint

from .roadmap_fixtures import benchmark_inputs, inputs, requirement, resource, uid


def _observations(skills):
    return tuple(
        Observation(skill, "unknown", None, 0, fingerprint([]), 0, 0, 0, 0, None, None)
        for skill in sorted(skills)
    )


def _manifest(before, after, observations):
    request = SwitchRequest(
        enrollment_id=uid(1),
        expected_revision=1,
        current_role_version_id=before.role_version_id,
        current_graph_version_id=before.graph_version_id,
        target_role_version_id=after.role_version_id,
        target_graph_version_id=after.graph_version_id,
        selected_optional_skill_ids=after.selected_optional_skill_ids,
        model_id=uid(2),
    )
    return SwitchInputs(
        uid(3),
        request,
        "active",
        before.selected_optional_skill_ids,
        before.input_fingerprint,
        after.input_fingerprint,
        fingerprint({}),
        "synthetic-v1",
        "bkt-decimal-v1",
        "revision-doubling-v1",
        ALGORITHM,
        None,
        observations,
    )


def test_immutable_comparison_and_exact_decimal_gap():
    before = build_roadmap(
        replace(
            inputs((requirement(1), requirement(2), requirement(3, required=False))),
            selected_optional_skill_ids=(uid(3),),
        )
    )
    after = build_roadmap(
        replace(
            inputs(
                (
                    replace(requirement(1), target=Decimal("0.9")),
                    requirement(3, required=False),
                    requirement(4),
                    requirement(5, required=False),
                    requirement(6, required=False),
                ),
                ((uid(4), uid(1)), (uid(5), uid(6))),
            ),
            selected_optional_skill_ids=(uid(6), uid(3)),
        )
    )
    obs = list(_observations(uid(i) for i in range(1, 7)))
    obs[0] = replace(
        obs[0],
        status="observed",
        probability=Decimal("0.899999999999999999"),
        independent_count=1,
    )
    obs[2] = replace(
        obs[2], status="observed", probability=Decimal("0.8"), independent_count=1
    )
    obs[3] = replace(obs[3], status="excluded_only", assisted_count=1)
    obs[4] = replace(obs[4], status="pending_reconstruction", independent_count=1)
    with localcontext() as ctx:
        ctx.prec = 2
        result = compare(before, after, tuple(obs))
    a, b, c, d, e, f = result.skills
    assert a.target_changed and a.gap == Decimal("0.000000000000000001")
    assert b.change == "removed" and b.gap is None
    assert c.change == "shared" and not c.mandatory and c.gap == 0
    assert d.additional_prerequisite and d.outcome == "excluded_only" and d.gap is None
    assert (
        e.additional_prerequisite
        and e.outcome == "pending_reconstruction"
        and e.gap is None
    )
    assert f.change == "added" and f.outcome == "unknown" and f.gap is None
    assert [r.next_action for r in result.skills] == [
        "learn",
        "none",
        "none",
        "assess",
        "reconstruct",
        "assess",
    ]
    effort = result.effort_minutes
    assert (effort.total, effort.shared, effort.added, effort.optional) == (
        190,
        40,
        150,
        140,
    )
    assert (
        effort.additional_prerequisites,
        effort.unknown,
        effort.below_target,
        effort.pending_reconstruction,
    ) == (90, 100, 10, 50)
    with pytest.raises(FrozenInstanceError):
        result.effort_minutes.total = 0
    manifest = _manifest(before, after, tuple(obs))
    digest, payload = encode(manifest, result)
    assert decode(payload, digest) == (manifest, result)
    with pytest.raises(SwitchError, match="preview_invalid"):
        decode(payload, "0" * 64)
    with pytest.raises(SwitchError, match="preview_invalid"):
        decode({**payload, "extra": 1}, digest)
    with pytest.raises(SwitchError, match="observation_set_invalid"):
        compare(before, after, tuple(obs[::-1]))


@pytest.mark.parametrize("delta", [-1, 0, 1], ids=["before", "boundary", "after"])
def test_expiry_boundary(delta):
    expiry = datetime(2026, 1, 1, tzinfo=UTC) + LIFETIME
    now = expiry + timedelta(microseconds=delta)
    if delta < 0:
        require_unexpired(now, expiry)
    else:
        with pytest.raises(SwitchError, match="preview_expired"):
            require_unexpired(now, expiry)


def test_maximum_role_and_resource_counts(capsys):
    target = benchmark_inputs()
    baseline = inputs(tuple(requirement(i) for i in range(257, 513)))
    before = build_roadmap(baseline)
    start = perf_counter()
    after = build_roadmap(target)
    roadmap_ms = (perf_counter() - start) * 1000
    obs = _observations(uid(i) for i in range(1, 513))
    start = perf_counter()
    result = compare(before, after, obs)
    comparison_ms = (perf_counter() - start) * 1000
    manifest = _manifest(before, after, obs)
    digest, payload = encode(manifest, result)
    assert decode(payload, digest) == (manifest, result)
    assert len(result.skills) == 512 and len(after.skills) == 256
    assert after.coverage.resource_version_count == 512
    assert snapshot_size(payload) <= MAX_SNAPSHOT_BYTES
    with capsys.disabled():
        print(
            "FR-26 max counts",
            {
                "bytes": snapshot_size(payload),
                "roadmap_ms": roadmap_ms,
                "comparison_ms": comparison_ms,
            },
        )


def test_dense_resource_projection_rejects_overflow():
    target = benchmark_inputs()
    mappings = tuple(resource(i, i).skills[0] for i in range(1, 257))
    target = replace(
        target,
        resources=tuple(replace(resource(i), skills=mappings) for i in range(1, 513)),
    )
    after = build_roadmap(target)
    before = build_roadmap(inputs())
    obs = _observations(uid(i) for i in range(1, 257))
    analysis = compare(before, after, obs)
    with pytest.raises(SwitchError, match="preview_limit"):
        encode(_manifest(before, after, obs), analysis)
