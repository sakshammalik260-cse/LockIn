"""FR-11/NFR-08. Synthetic Operations-compatible request and token facts."""

from __future__ import annotations

from threading import Lock
from typing import Literal, Protocol
from uuid import UUID

from lockin_api.mentor.contracts import (
    Contract,
    Id,
    MentorError,
    TutorUsage,
    identifier,
)
from lockin_api.operations.contracts import USAGE_UNITS

Result = Literal["succeeded", "failed", "cancelled", "unknown"]


class UsageRecord(Contract):
    operation_id: Id
    provider: Literal["synthetic"] = "synthetic"
    outcome: Result | None = None
    usage: TutorUsage = TutorUsage()

    def quantities(self) -> tuple[tuple[str, str, int], ...]:
        facts = (
            ("ai_request", 1),
            ("input_tokens", self.usage.input_tokens),
            ("output_tokens", self.usage.output_tokens),
        )
        return tuple(
            (category, USAGE_UNITS[category], count)
            for category, count in facts
            if count is not None
        )


class UsagePort(Protocol):
    def claim(self, operation_id: UUID) -> None: ...
    def acknowledge(
        self, operation_id: UUID, outcome: Result, usage: TutorUsage
    ) -> None: ...
    def get(self, operation_id: UUID) -> UsageRecord: ...


class MemoryUsage:
    """One claim per attempt. Late acknowledgements may fill previously absent facts."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._rows: dict[UUID, UsageRecord] = {}

    def claim(self, operation_id: UUID) -> None:
        identifier(operation_id)
        with self._lock:
            if operation_id in self._rows:
                return
            if len(self._rows) >= 1536:
                raise MentorError("capacity_exceeded")
            self._rows[operation_id] = UsageRecord(operation_id=operation_id)

    def get(self, operation_id: UUID) -> UsageRecord:
        with self._lock:
            row = self._rows.get(identifier(operation_id))
            if row is None:
                raise MentorError("usage_unavailable")
            return row

    def acknowledge(
        self, operation_id: UUID, outcome: Result, usage: TutorUsage
    ) -> None:
        with self._lock:
            row = self._rows.get(identifier(operation_id))
            if row is None:
                raise MentorError("usage_unavailable")
            usage = TutorUsage.model_validate(usage)
            if row.outcome and row.outcome != outcome:
                raise MentorError("usage_conflict")
            counts = {}
            for field in ("input_tokens", "output_tokens"):
                known, reported = getattr(row.usage, field), getattr(usage, field)
                if known is not None and reported is not None and known != reported:
                    raise MentorError("usage_conflict")
                counts[field] = known if known is not None else reported
            self._rows[operation_id] = UsageRecord(
                operation_id=operation_id, outcome=outcome, usage=TutorUsage(**counts)
            )
