"""Synthetic handlers only; never scheduled or started automatically."""

from dataclasses import dataclass, field
from uuid import UUID

from lockin_api.operations.contracts import OperationsError, WorkRecord


def handle_synthetic_job(job: WorkRecord) -> UUID:
    if job.kind != "synthetic.noop" or job.state != "running":
        raise OperationsError("handler_contract_invalid")
    return job.payload.operation_id


@dataclass
class SyntheticDeliveryAdapter:
    """Test consumer deduplication; memory only, not a durable external receipt."""

    delivered_ids: set[UUID] = field(default_factory=set)

    def deliver(self, event: WorkRecord) -> bool:
        if event.kind != "synthetic.recorded" or event.state != "running":
            raise OperationsError("delivery_contract_invalid")
        if event.id in self.delivered_ids:
            return False
        self.delivered_ids.add(event.id)
        return True
