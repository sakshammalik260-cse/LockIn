"""FR-29/NFR-01/03/06/08: bounded synthetic operations contracts."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from types import MappingProxyType
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

MAX_BATCH = 100
MAX_ATTEMPTS = 10
MAX_LEASE_SECONDS = 300
MAX_PAYLOAD_BYTES = 8192
IDEMPOTENCY_SECONDS = 86400
ERROR_CODES = frozenset({"transient", "permanent", "lease_expired"})


class OperationsError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class StrictPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    schema_version: Literal[1]
    operation_id: UUID


class SyntheticJob(StrictPayload):
    pass


class SyntheticEvent(StrictPayload):
    outcome: Literal["succeeded", "failed", "cancelled"]


class SyntheticRequest(StrictPayload):
    quantity: Annotated[int, Field(strict=True, ge=0, le=1000000)]


class AuditMetadata(SyntheticEvent):
    count: Annotated[int, Field(strict=True, ge=0, le=1000000)]


JOB_TYPES = MappingProxyType(
    {("synthetic.noop", 1): SyntheticJob, ("github.sync", 1): SyntheticJob}
)
GITHUB_EVENTS = MappingProxyType(
    {
        "github.connection.created": "succeeded",
        "github.connection.reauthorized": "succeeded",
        "github.selection.changed": "succeeded",
        "github.connection.disconnected": "cancelled",
        "github.sync.completed": "succeeded",
        "github.sync.failed": "failed",
        "github.sync.cancelled": "cancelled",
    }
)
EVENT_TYPES = MappingProxyType(
    {
        ("synthetic.recorded", 1): SyntheticEvent,
        **{(name, 1): SyntheticEvent for name in GITHUB_EVENTS},
        ("learning.enrollment.created", 1): SyntheticEvent,
        ("career.switch.confirmed", 1): SyntheticEvent,
        ("learning.resource.completed", 1): SyntheticEvent,
        ("assessment.attempt.submitted", 1): SyntheticEvent,
        ("assessment.attempt.graded", 1): SyntheticEvent,
        ("mastery.evidence.recorded", 1): SyntheticEvent,
        ("mastery.estimate.updated", 1): SyntheticEvent,
        ("revision.transition.recorded", 1): SyntheticEvent,
        ("revision.report.created", 1): SyntheticEvent,
        ("planning.availability.replaced", 1): SyntheticEvent,
        ("planning.commitment.changed", 1): SyntheticEvent,
        ("planning.plan.drafted", 1): SyntheticEvent,
        ("planning.plan.activated", 1): SyntheticEvent,
        ("planning.task.status_changed", 1): SyntheticEvent,
        ("project.enrolled", 1): SyntheticEvent,
        ("project.completed", 1): SyntheticEvent,
        ("project.cancelled", 1): SyntheticEvent,
        ("project.artifact.submitted", 1): SyntheticEvent,
        ("project.artifact.reviewed", 1): SyntheticEvent,
        ("portfolio.artifact.created", 1): SyntheticEvent,
        ("portfolio.artifact.updated", 1): SyntheticEvent,
        ("portfolio.artifact.archived", 1): SyntheticEvent,
        ("portfolio.share.created", 1): SyntheticEvent,
        ("portfolio.share.revoked", 1): SyntheticEvent,
        ("resume.draft.created", 1): SyntheticEvent,
        ("resume.draft.updated", 1): SyntheticEvent,
        ("resume.draft.finalized", 1): SyntheticEvent,
    }
)
USAGE_UNITS = MappingProxyType(
    {
        "ai_request": "request",
        "input_tokens": "token",
        "output_tokens": "token",
        "embedding": "operation",
        "code_execution": "run",
        "background_processing": "millisecond",
    }
)


def integer(value: int, maximum: int, code: str) -> None:
    if type(value) is not int or not 1 <= value <= maximum:
        raise OperationsError(code)


def identifier(value: UUID | None, *, nullable: bool = False) -> None:
    if value is None and nullable:
        return
    if type(value) is not UUID:
        raise OperationsError("identifier_invalid")


def canonical_name(value: str, maximum: int = 100) -> None:
    if (
        type(value) is not str
        or not 1 <= len(value) <= maximum
        or not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", value)
    ):
        raise OperationsError("scope_or_key_invalid")


def payload(
    kind: str, body: StrictPayload, *, event: bool = False
) -> dict[str, object]:
    registry = EVENT_TYPES if event else JOB_TYPES
    if (
        type(body) not in registry.values()
        or registry.get((kind, body.schema_version)) is not type(body)
        or type(body.schema_version) is not int
    ):
        raise OperationsError("unregistered_contract")
    result = validated_model(body).model_dump(mode="json")
    if kind in GITHUB_EVENTS and result.get("outcome") != GITHUB_EVENTS[kind]:
        raise OperationsError("event_outcome_invalid")
    if (
        len(json.dumps(result, sort_keys=True, separators=(",", ":")).encode())
        > MAX_PAYLOAD_BYTES
    ):
        raise OperationsError("payload_limit")
    return result


def decode_payload(
    kind: str, body: dict[str, object], *, event: bool = False
) -> StrictPayload:
    registry = EVENT_TYPES if event else JOB_TYPES
    version = body.get("schema_version")
    if type(version) is not int:
        raise OperationsError("unregistered_contract")
    model = registry.get((kind, version))
    if model is None:
        raise OperationsError("unregistered_contract")
    try:
        return model.model_validate_json(json.dumps(body))
    except ValidationError:
        raise OperationsError("payload_invalid") from None


@dataclass(frozen=True, slots=True)
class OperationContract:
    name: str
    request_model: type[StrictPayload]


SYNTHETIC_OPERATIONS = (OperationContract("synthetic.command", SyntheticRequest),)


def request_fingerprint(
    request: StrictPayload,
    *,
    operation: str = "synthetic.command",
    catalogue: tuple[OperationContract, ...] = SYNTHETIC_OPERATIONS,
) -> str:
    if (
        type(catalogue) is not tuple
        or not 1 <= len(catalogue) <= 32
        or len({c.name for c in catalogue}) != len(catalogue)
    ):
        raise OperationsError("operation_catalogue_invalid")
    contract = next((c for c in catalogue if c.name == operation), None)
    if contract is None:
        raise OperationsError("operation_scope_invalid")
    if (
        type(request) is not contract.request_model
        or type(request.schema_version) is not int
    ):
        raise OperationsError("request_invalid")
    encoded = json.dumps(
        validated_model(request).model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def validated_model(body: StrictPayload) -> StrictPayload:
    """Revalidate even programmatically copied/constructed internal DTOs."""
    try:
        return type(body).model_validate(body.model_dump(mode="python", warnings=False))
    except (ValueError, TypeError):
        raise OperationsError("payload_invalid") from None


def exact_number(value: Decimal, maximum: Decimal) -> Decimal:
    if (
        not isinstance(value, Decimal)
        or not value.is_finite()
        or not Decimal(0) <= value <= maximum
    ):
        raise OperationsError("quantity_or_cost_invalid")
    exponent = value.as_tuple().exponent
    if not isinstance(exponent, int) or exponent < -6:
        raise OperationsError("numeric_precision")
    return value


def retry_seconds(attempt: int) -> int:
    integer(attempt, MAX_ATTEMPTS, "attempt_invalid")
    return min(300, 5 * 2 ** (attempt - 1))


@dataclass(frozen=True, slots=True)
class WorkRecord:
    id: UUID
    kind: str
    payload: StrictPayload
    state: str
    attempts: int
    max_attempts: int
    run_after: datetime
    lease_owner: UUID | None
    lease_until: datetime | None
    result_ref: UUID | None
    error_code: str | None
    aggregate_id: UUID | None
    created_at: datetime
    completed_at: datetime | None
    updated_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Lease:
    id: UUID
    worker_id: UUID
    generation: int


@dataclass(frozen=True, slots=True)
class IdempotentOperation:
    caller_id: UUID
    operation: str
    key: str
    operation_token: UUID
    request_hash: str
    replay: bool
    result_ref: UUID | None
    expires_at: datetime
