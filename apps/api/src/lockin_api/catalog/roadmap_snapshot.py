"""FR-03: bounded, canonical semantic inputs; never current consumption authority."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError

from lockin_api.catalog.graph import Edge
from lockin_api.catalog.roadmap import canonical_input_bytes, validate_roadmap
from lockin_api.catalog.roadmap_contracts import (
    ResourceSnapshot,
    RoadmapError,
    RoadmapInputs,
)
from lockin_api.catalog.roles import (
    Requirement,
    RoleRecord,
    RoleSnapshot,
    RoleVersionRecord,
)

MAX_SNAPSHOT_BYTES = 32 * 1024 * 1024


class CanonicalInputs(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")
    schema_version: Literal[1]
    algorithm_version: str
    ranking_version: str
    mode: Literal["current", "historical"]
    role_id: UUID
    role_version_id: UUID
    role_version: int
    role_state: str
    graph_id: UUID
    graph_state: str
    requirements: tuple[Requirement, ...]
    edges: tuple[Edge, ...]
    selected_optional_skill_ids: tuple[UUID, ...]
    resources: tuple[ResourceSnapshot, ...]
    allowed_licenses: tuple[str, ...]


def snapshot_size(snapshot: dict[str, object]) -> int:
    # Spaced ASCII JSON is an upper bound for PostgreSQL JSONB text here; the
    # canonical input is already ASCII, and all envelope names are ASCII.
    try:
        return len(
            json.dumps(snapshot, ensure_ascii=True, allow_nan=False).encode("utf-8")
        )
    except (ValueError, TypeError):
        raise RoadmapError("snapshot_invalid") from None


def encode_snapshot(inputs: RoadmapInputs) -> dict[str, object]:
    issues = validate_roadmap(inputs)
    if issues:
        raise RoadmapError("template_invalid", issues)
    canonical = canonical_input_bytes(inputs)
    if len(canonical) > MAX_SNAPSHOT_BYTES:
        raise RoadmapError("snapshot_limit")
    snapshot: dict[str, object] = {
        "schema_version": 1,
        "inputs": canonical.decode("utf-8"),
    }
    if snapshot_size(snapshot) > MAX_SNAPSHOT_BYTES:
        raise RoadmapError("snapshot_limit")
    return snapshot


def snapshot_fingerprint(snapshot: dict[str, object]) -> str:
    decode_snapshot(snapshot)
    canonical = snapshot["inputs"]
    assert isinstance(canonical, str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def decode_snapshot(snapshot: dict[str, object]) -> RoadmapInputs:
    if snapshot_size(snapshot) > MAX_SNAPSHOT_BYTES:
        raise RoadmapError("snapshot_limit")
    if (
        set(snapshot) != {"schema_version", "inputs"}
        or type(snapshot["schema_version"]) is not int
        or snapshot["schema_version"] != 1
        or not isinstance(snapshot["inputs"], str)
    ):
        raise RoadmapError("snapshot_invalid")
    canonical = snapshot["inputs"]
    try:
        value = CanonicalInputs.model_validate_json(canonical)
    except ValidationError:
        raise RoadmapError("snapshot_invalid") from None
    stamp = datetime(1970, 1, 1, tzinfo=UTC)
    version = RoleVersionRecord(
        value.role_version_id,
        RoleRecord(value.role_id, "snapshot", "Snapshot", ""),
        value.graph_id,
        value.graph_state,
        value.role_version,
        value.role_state,
        1,
        stamp,
        stamp,
        stamp if value.role_state == "retired" else None,
        value.requirements,
    )
    inputs = RoadmapInputs(
        RoleSnapshot(version, value.edges),
        value.resources,
        value.selected_optional_skill_ids,
        value.mode,
        value.algorithm_version,
        value.ranking_version,
        value.allowed_licenses,
    )
    issues = validate_roadmap(inputs)
    if issues:
        raise RoadmapError("template_invalid", issues)
    if canonical_input_bytes(inputs).decode("utf-8") != canonical:
        raise RoadmapError("snapshot_not_canonical")
    return inputs
