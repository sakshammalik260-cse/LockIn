"""FR-29/NFR-01/03/06/08: typed, bounded, synthetic operations contracts."""

from dataclasses import FrozenInstanceError
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from lockin_api.operations import service as ops
from lockin_api.operations.contracts import (
    AuditMetadata,
    IdempotentOperation,
    OperationsError,
    SyntheticEvent,
    SyntheticJob,
    SyntheticRequest,
    canonical_name,
    decode_payload,
    exact_number,
    integer,
    payload,
    request_fingerprint,
    retry_seconds,
)


@pytest.mark.parametrize(
    "attempt,seconds",
    [(1, 5), (2, 10), (3, 20), (4, 40), (5, 80), (6, 160), (7, 300), (10, 300)],
)
def test_bounded_exponential_retry(attempt: int, seconds: int) -> None:
    assert retry_seconds(attempt) == seconds


@pytest.mark.parametrize("attempt", [True, 0, -1, 11, "1"])
def test_retry_invalid_attempt(attempt) -> None:
    with pytest.raises(OperationsError, match="attempt_invalid"):
        retry_seconds(attempt)


@pytest.mark.parametrize(
    "field,value",
    [
        ("password", "synthetic"),
        ("prompt", "synthetic"),
        ("authorization", "synthetic"),
        ("private_response", {}),
        ("quantity", True),
        ("quantity", -1),
        ("quantity", 1000001),
    ],
)
def test_request_rejects_private_unknown_and_invalid_fields(field, value) -> None:
    data = {"schema_version": 1, "operation_id": uuid4(), "quantity": 1}
    data[field] = value
    with pytest.raises(ValidationError):
        SyntheticRequest.model_validate(data)


def test_canonical_request_fingerprint_and_immutable_contracts() -> None:
    values = {"quantity": 2, "operation_id": UUID(int=1), "schema_version": 1}
    first = SyntheticRequest.model_validate(values)
    second = SyntheticRequest.model_validate(dict(reversed(list(values.items()))))
    assert request_fingerprint(first) == request_fingerprint(second)
    assert len(request_fingerprint(first)) == 64
    assert request_fingerprint(first) != request_fingerprint(
        first.model_copy(update={"quantity": 3})
    )
    with pytest.raises(ValidationError):
        field = "quantity"
        setattr(first, field, 3)


@pytest.mark.parametrize("kind", ["unknown", "synthetic.noop.v2", "__import__", ""])
def test_job_registration_is_explicit(kind: str) -> None:
    with pytest.raises(OperationsError, match="unregistered_contract"):
        payload(kind, SyntheticJob(schema_version=1, operation_id=uuid4()))


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"schema_version": 2},
        {"schema_version": True},
        {"schema_version": []},
        {"schema_version": 1, "operation_id": "bad"},
    ],
)
def test_invalid_persisted_contracts(body) -> None:
    with pytest.raises(OperationsError):
        decode_payload("synthetic.noop", body)


def test_event_contract_is_distinct_from_job() -> None:
    event = SyntheticEvent(schema_version=1, operation_id=uuid4(), outcome="succeeded")
    encoded = payload("synthetic.recorded", event, event=True)
    assert decode_payload("synthetic.recorded", encoded, event=True) == event
    with pytest.raises(OperationsError):
        payload("synthetic.noop", event)


@pytest.mark.parametrize(
    "value",
    [
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal(-1),
        Decimal("1.0000001"),
        Decimal(100),
        1.5,
        True,
    ],
)
def test_exact_numeric_bounds(value) -> None:
    with pytest.raises(OperationsError):
        exact_number(value, Decimal("99.999999"))


@pytest.mark.parametrize(
    "value", [Decimal(0), Decimal("0.000001"), Decimal("99.999999")]
)
def test_exact_numbers_preserved(value: Decimal) -> None:
    assert exact_number(value, Decimal("99.999999")) is value


@pytest.mark.parametrize("key", ["", "x" * 129, "has space", "Upper", "x\x00", "a/b"])
def test_bounded_canonical_scope_keys(key: str) -> None:
    with pytest.raises(OperationsError):
        canonical_name(key, 128)


@pytest.mark.parametrize("value", [0, 101, True, "1"])
def test_batch_bounds(value) -> None:
    with pytest.raises(OperationsError):
        integer(value, 100, "batch_invalid")


def test_no_hidden_transaction_or_dirty_session_allowed() -> None:
    with Session() as session:
        with (
            pytest.raises(OperationsError, match="clean_transaction_required"),
            ops.command(session),
        ):
            pytest.fail("must reject missing transaction")
        with session.begin(), pytest.raises(OperationsError, match="schedule_invalid"):
            ops.enqueue_job(
                session,
                "synthetic.noop",
                SyntheticJob(schema_version=1, operation_id=uuid4()),
                run_after=datetime(2026, 1, 1),
            )


@pytest.mark.parametrize(
    "field", ["password", "token", "prompt", "request_body", "provider_response"]
)
def test_audit_metadata_cannot_store_sensitive_free_text(field: str) -> None:
    data = {
        "schema_version": 1,
        "operation_id": uuid4(),
        "outcome": "failed",
        "count": 1,
        field: "synthetic private text",
    }
    with pytest.raises(ValidationError):
        AuditMetadata.model_validate(data)


def test_idempotency_snapshot_is_frozen() -> None:
    from datetime import UTC

    operation = IdempotentOperation(
        uuid4(),
        "synthetic.command",
        "key",
        uuid4(),
        "a" * 64,
        False,
        None,
        datetime(2026, 1, 1, tzinfo=UTC),
    )
    with pytest.raises(FrozenInstanceError):
        field = "key"
        setattr(operation, field, "changed")


@pytest.mark.parametrize("value", [True, -1, 1000001, "private body"])
def test_programmatic_copy_cannot_bypass_request_validation(value) -> None:
    request = SyntheticRequest(schema_version=1, operation_id=uuid4(), quantity=1)
    with pytest.raises(OperationsError, match="payload_invalid"):
        request_fingerprint(request.model_copy(update={"quantity": value}))


def test_programmatic_copy_cannot_bypass_job_validation() -> None:
    job = SyntheticJob(schema_version=1, operation_id=uuid4())
    with pytest.raises(OperationsError, match="payload_invalid"):
        payload("synthetic.noop", job.model_copy(update={"operation_id": "private"}))
