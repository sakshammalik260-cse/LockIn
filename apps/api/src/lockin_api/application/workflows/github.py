"""FR-20/NFR-01/03/06/08. Synthetic application workflow, no provider I/O under locks."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from lockin_api.authorization.service import (
    AccountStatus,
    ActorContext,
    Role,
    load_synthetic_actor,
)
from lockin_api.consent.policy import DISABLED_CATALOGUE, PolicyCatalogue
from lockin_api.consent.service import Receipt as Grant
from lockin_api.consent.service import evaluate_effective
from lockin_api.integrations import service as store
from lockin_api.integrations.contracts import (
    MAX_REVISION,
    OPERATIONS,
    Account,
    Action,
    Connection,
    Contribution,
    GithubError,
    GithubRequest,
    Outcome,
    Receipt,
    RepositoryRecord,
    Selection,
    fingerprint,
    timestamp,
    validate_fact,
)
from lockin_api.integrations.models import GithubCommand, Integration
from lockin_api.integrations.provider import Claim, Result, after_claim
from lockin_api.operations import service as ops
from lockin_api.operations.contracts import (
    IdempotentOperation,
    Lease,
    SyntheticEvent,
    SyntheticJob,
    WorkRecord,
    identifier,
)

PURPOSE = "github_integration"


def _student(session: Session, user: UUID, *, revoke: bool = False) -> ActorContext:
    actor = load_synthetic_actor(session, user)
    allowed = {AccountStatus.ACTIVE}
    if revoke:
        allowed.update({AccountStatus.SUSPENDED, AccountStatus.DELETION_PENDING})
    if actor.status not in allowed or Role.STUDENT not in actor.roles:
        raise GithubError("student_ineligible")
    return actor


def _grant(session: Session, user: UUID, catalogue: PolicyCatalogue) -> Grant | None:
    decision = evaluate_effective(session, user, PURPOSE, catalogue=catalogue)
    return decision.latest if decision.effective else None


def _matches(parent: Integration, grant: Grant | None) -> bool:
    return bool(
        grant
        and parent.revoked_at is None
        and (
            parent.consent_event_id,
            parent.consent_revision,
            parent.consent_policy_version,
        )
        == (grant.id, grant.revision, grant.policy_version)
    )


def _bound(session: Session, user: UUID, catalogue: PolicyCatalogue) -> Integration:
    _student(session, user)
    grant = _grant(session, user, catalogue)
    row = store.connection(session, user)
    if row is None or not _matches(row, grant):
        raise GithubError("connection_unavailable")
    return row


def get_connection(
    session: Session, user: UUID, *, catalogue: PolicyCatalogue = DISABLED_CATALOGUE
) -> Connection | None:
    with ops.command(session):
        _student(session, user, revoke=True)
        grant = _grant(session, user, catalogue)
        row = store.connection(session, user)
        return store.view(row, _matches(row, grant)) if row else None


def _event(
    session: Session,
    parent: Integration,
    command_id: UUID,
    name: str,
    outcome: Outcome = "succeeded",
) -> None:
    ops.append_outbox_event(
        session,
        "github." + name,
        SyntheticEvent(schema_version=1, operation_id=command_id, outcome=outcome),
        user_id=parent.user_id,
        aggregate_id=parent.id,
    )


def _begin(
    session: Session,
    user: UUID,
    command_id: UUID,
    key: str,
    action: Action,
    expected: int,
    body: object,
) -> IdempotentOperation:
    identifier(command_id)
    if type(expected) is not int or not 0 <= expected <= MAX_REVISION:
        raise GithubError("revision_invalid")
    request = GithubRequest(
        schema_version=1,
        operation_id=command_id,
        action=action,
        request_fingerprint=fingerprint({"expected_revision": expected, "body": body}),
    )
    return ops.begin_idempotent_operation(
        session,
        user,
        "github." + action,
        key,
        request,
        user_id=user,
        catalogue=OPERATIONS,
    )


def _replay(
    session: Session, user: UUID, command_id: UUID, operation: IdempotentOperation
) -> Receipt | None:
    previous = store.command(session, user, command_id)
    if previous is None:
        if operation.replay:
            raise GithubError("receipt_missing")
        return None
    if (
        previous.request_fingerprint != operation.request_hash
        or operation.replay
        and operation.result_ref != previous.id
    ):
        raise GithubError("command_id_conflict")
    if not operation.replay:
        ops.complete_idempotent_operation(session, operation, previous.id)
    return store.receipt(previous, replayed=True)


def _record(
    session: Session,
    actor: ActorContext,
    parent: Integration,
    action: Action,
    expected: int,
    command_id: UUID,
    operation: IdempotentOperation,
) -> Receipt:
    row = GithubCommand(
        id=uuid4(),
        command_id=command_id,
        user_id=actor.user_id,
        integration_id=parent.id,
        action=action,
        request_fingerprint=operation.request_hash,
        expected_revision=expected,
        auth_epoch=actor.auth_epoch,
        consent_event_id=parent.consent_event_id,
        consent_revision=parent.consent_revision,
        consent_policy_version=parent.consent_policy_version,
    )
    if action == "sync":
        job = ops.enqueue_job(
            session,
            "github.sync",
            SyntheticJob(schema_version=1, operation_id=row.id),
            user_id=actor.user_id,
            max_attempts=3,
        )
        row.job_id = row.result_id = job.id
        row.selection_revision = parent.selection_revision
        row.start_checkpoint = parent.checkpoint
    else:
        row.result_id = parent.id
        row.outcome = "succeeded"
    session.add(row)
    session.flush()
    ops.complete_idempotent_operation(session, operation, row.id)
    return store.receipt(row)


def _attempt(row: GithubCommand, job: WorkRecord, outcome: str) -> None:
    entries = list(row.attempts)
    while len(entries) < job.attempts:
        generation = len(entries) + 1
        entries.append(
            {
                "generation": generation,
                "at": timestamp(job.completed_at or job.updated_at or job.run_after),
                "outcome": outcome if generation == job.attempts else "lease_expired",
            }
        )
    row.attempts = entries


def _finish(
    session: Session,
    parent: Integration,
    row: GithubCommand,
    job: WorkRecord,
    *,
    reason: str | None = None,
    checkpoint: str | None = None,
) -> None:
    if row.completed_at is not None:
        return
    if (
        job.state not in ("succeeded", "failed", "cancelled")
        or job.completed_at is None
    ):
        raise GithubError("job_unresolved")
    _attempt(row, job, reason or job.error_code or job.state)
    row.completed_at = job.completed_at
    row.outcome = job.state
    row.end_checkpoint = checkpoint
    session.flush()
    names: dict[str, tuple[str, Outcome]] = {
        "succeeded": ("completed", "succeeded"),
        "failed": ("failed", "failed"),
        "cancelled": ("cancelled", "cancelled"),
    }
    name, outcome = names[job.state]
    _event(session, parent, row.command_id, "sync." + name, outcome)


def _reconcile(session: Session, parent: Integration, *, cancel: bool = False) -> None:
    row = store.outstanding(session, parent)
    if not row:
        return
    assert row.job_id
    job = ops.load_github_job(session, parent.user_id, row.job_id)
    if job.state in ("pending", "running"):
        if not cancel:
            raise GithubError("sync_in_progress")
        job = ops.cancel_job(session, job.id)
    _finish(session, parent, row, job)


def reconcile_terminal(session: Session, user: UUID) -> None:
    """Recover a terminal Operations result even after withdrawal or suspension."""
    with ops.command(session):
        _student(session, user, revoke=True)
        parent = store.connection(session, user)
        if parent:
            _reconcile(session, parent)


def connect(
    session: Session,
    user: UUID,
    account: Account,
    *,
    command_id: UUID,
    key: str,
    catalogue: PolicyCatalogue = DISABLED_CATALOGUE,
) -> Receipt:
    return _connect(session, user, account, command_id, key, catalogue, 0, "connect")


def reauthorize(
    session: Session,
    user: UUID,
    account: Account,
    *,
    expected_revision: int,
    command_id: UUID,
    key: str,
    catalogue: PolicyCatalogue = DISABLED_CATALOGUE,
) -> Receipt:
    return _connect(
        session,
        user,
        account,
        command_id,
        key,
        catalogue,
        expected_revision,
        "reauthorize",
    )


def _connect(
    session: Session,
    user: UUID,
    account: Account,
    command_id: UUID,
    key: str,
    catalogue: PolicyCatalogue,
    expected: int,
    action: Literal["connect", "reauthorize"],
) -> Receipt:
    account = validate_fact(Account, account)
    with ops.command(session):
        actor = _student(session, user)
        grant = _grant(session, user, catalogue)
        if not grant:
            raise GithubError("consent_required")
        operation = _begin(
            session,
            user,
            command_id,
            key,
            action,
            expected,
            account.model_dump(mode="json"),
        )
        parent = store.connection(session, user)
        if parent and parent.revoked_at:
            raise GithubError("disconnected")
        prior = _replay(session, user, command_id, operation)
        if prior:
            if not parent or not _matches(parent, grant):
                raise GithubError("consent_superseded")
            return prior
        if action == "connect":
            if parent:
                raise GithubError("already_connected")
            parent = Integration(user_id=user, **account.model_dump())
            event = "connection.created"
        else:
            if not parent or parent.revision != expected:
                raise GithubError("stale_revision")
            if grant.revision <= parent.consent_revision:
                raise GithubError("new_grant_required")
            parent.consent_event_id = grant.id
            parent.consent_revision = grant.revision
            parent.consent_policy_version = grant.policy_version
            store.observe_account(parent, account)
            store.select_repos(session, parent, ())
            if parent.revision == expected:
                parent.selection_revision += 1
                parent.revision += 1
                parent.checkpoint = None
            event = "connection.reauthorized"
        parent.consent_event_id = grant.id
        parent.consent_revision = grant.revision
        parent.consent_policy_version = grant.policy_version
        session.add(parent)
        session.flush()
        _reconcile(session, parent, cancel=True)
        result = _record(
            session, actor, parent, action, expected, command_id, operation
        )
        _event(session, parent, command_id, event)
        return result


@contextmanager
def _mutate(
    session: Session,
    user: UUID,
    action: Action,
    expected: int,
    command_id: UUID,
    key: str,
    body: object,
    catalogue: PolicyCatalogue,
) -> Iterator[tuple[ActorContext, Integration, IdempotentOperation, Receipt | None]]:
    with ops.command(session):
        actor = _student(session, user, revoke=action == "disconnect")
        grant = None if action == "disconnect" else _grant(session, user, catalogue)
        operation = _begin(session, user, command_id, key, action, expected, body)
        parent = store.connection(session, user)
        if not parent or (action != "disconnect" and not _matches(parent, grant)):
            raise GithubError("connection_unavailable")
        prior = _replay(session, user, command_id, operation)
        if prior is None and (parent.revoked_at or parent.revision != expected):
            raise GithubError("stale_revision")
        yield actor, parent, operation, prior


def select_repositories(
    session: Session,
    user: UUID,
    selection: tuple[Selection, ...],
    *,
    expected_revision: int,
    command_id: UUID,
    key: str,
    catalogue: PolicyCatalogue = DISABLED_CATALOGUE,
) -> Receipt:
    if type(selection) is not tuple:
        raise GithubError("selection_invalid")
    validated = tuple(
        sorted(
            (validate_fact(Selection, s) for s in selection),
            key=lambda s: s.provider_repo_id,
        )
    )
    if len({s.provider_repo_id for s in validated}) != len(validated):
        raise GithubError("selection_invalid")
    with _mutate(
        session,
        user,
        "selection",
        expected_revision,
        command_id,
        key,
        [s.model_dump() for s in validated],
        catalogue,
    ) as (actor, parent, operation, prior):
        if prior:
            return prior
        if store.select_repos(session, parent, validated):
            _reconcile(session, parent, cancel=True)
            _event(session, parent, command_id, "selection.changed")
        return _record(
            session,
            actor,
            parent,
            "selection",
            expected_revision,
            command_id,
            operation,
        )


def disconnect(
    session: Session, user: UUID, *, expected_revision: int, command_id: UUID, key: str
) -> Receipt:
    with _mutate(
        session,
        user,
        "disconnect",
        expected_revision,
        command_id,
        key,
        None,
        DISABLED_CATALOGUE,
    ) as (actor, parent, operation, prior):
        if prior:
            return prior
        parent.revoked_at = session.scalar(select(func.clock_timestamp()))
        parent.checkpoint = None
        parent.revision += 1
        session.flush()
        _reconcile(session, parent, cancel=True)
        result = _record(
            session,
            actor,
            parent,
            "disconnect",
            expected_revision,
            command_id,
            operation,
        )
        _event(session, parent, command_id, "connection.disconnected", "cancelled")
        return result


def start_sync(
    session: Session,
    user: UUID,
    *,
    expected_revision: int,
    command_id: UUID,
    key: str,
    catalogue: PolicyCatalogue = DISABLED_CATALOGUE,
) -> Receipt:
    with _mutate(
        session, user, "sync", expected_revision, command_id, key, None, catalogue
    ) as (actor, parent, operation, prior):
        if prior:
            return prior
        if not store.links(session, parent):
            raise GithubError("selection_required")
        pending = store.outstanding(session, parent)
        if pending:
            _reconcile(
                session,
                parent,
                cancel=not _valid(
                    actor, parent, pending, _grant(session, user, catalogue)
                ),
            )
        return _record(
            session, actor, parent, "sync", expected_revision, command_id, operation
        )


def _valid(
    actor: ActorContext, parent: Integration, row: GithubCommand, grant: Grant | None
) -> bool:
    return (
        actor.status is AccountStatus.ACTIVE
        and Role.STUDENT in actor.roles
        and _matches(parent, grant)
        and actor.auth_epoch == row.auth_epoch
        and row.expected_revision == parent.revision
        and row.consent_event_id == parent.consent_event_id
        and row.consent_revision == parent.consent_revision
        and row.consent_policy_version == parent.consent_policy_version
        and row.selection_revision == parent.selection_revision
        and row.start_checkpoint == parent.checkpoint
    )


def _selection(session: Session, parent: Integration) -> tuple[Selection, ...]:
    return tuple(
        Selection(provider_repo_id=key, private_opt_in=repo.private_opt_in)
        for key, repo in sorted(store.links(session, parent).items())
    )


def claim_sync(
    session: Session,
    user: UUID,
    command_id: UUID,
    worker_id: UUID,
    *,
    catalogue: PolicyCatalogue = DISABLED_CATALOGUE,
    page_size: int = 20,
    lease_seconds: int = 60,
) -> Claim:
    if type(page_size) is not int or not 1 <= page_size <= 100:
        raise GithubError("page_limit")
    with ops.command(session):
        actor = _student(session, user)
        grant = _grant(session, user, catalogue)
        parent = store.connection(session, user)
        row = store.command(session, user, command_id)
        if (
            not parent
            or not row
            or not row.job_id
            or row.completed_at
            or not _valid(actor, parent, row, grant)
        ):
            raise GithubError("sync_unavailable")
        selection = _selection(session, parent)
        job = ops.claim_github_job(
            session, worker_id, row.job_id, lease_seconds=lease_seconds
        )
        return Claim(
            session,
            user,
            row.id,
            Lease(job.id, worker_id, job.attempts),
            parent.provider_account_id,
            selection,
            parent.checkpoint,
            page_size,
            after_claim(session),
        )


def _fenced(
    session: Session, claim: Claim, catalogue: PolicyCatalogue
) -> tuple[Integration, GithubCommand, WorkRecord, bool]:
    if not claim.gate.committed:
        raise GithubError("claim_not_committed")
    actor = load_synthetic_actor(session, claim.user_id)
    grant = _grant(session, claim.user_id, catalogue)
    parent = store.connection(session, claim.user_id)
    if parent is None:
        raise GithubError("connection_unavailable")
    row = store.outstanding(session, parent)
    if not row or row.job_id != claim.lease.id or row.id != claim.receipt_id:
        raise GithubError("sync_unavailable")
    matches = (
        _valid(actor, parent, row, grant)
        and claim.subject == parent.provider_account_id
        and claim.checkpoint == parent.checkpoint
        and _selection(session, parent) == claim.selection
    )
    job = ops.load_github_job(session, claim.user_id, claim.lease.id, lease=claim.lease)
    return parent, row, job, matches


def complete_sync(
    session: Session, result: Result, *, catalogue: PolicyCatalogue = DISABLED_CATALOGUE
) -> Receipt:
    """On failure roll back the savepoint and resolve in a separate transaction."""
    if result.window is None or result.failure is not None:
        raise GithubError("complete_window_required")
    with ops.command(session):
        parent, row, _, valid = _fenced(session, result.claim, catalogue)
        if not valid:
            raise GithubError("sync_invalidated")
        store.apply_window(session, parent, result.window)
        job = ops.complete_job(session, result.claim.lease, result_ref=row.id)
        _finish(session, parent, row, job, checkpoint=result.window.checkpoint)
        return store.receipt(row)


def resolve_failure(
    session: Session, result: Result, *, catalogue: PolicyCatalogue = DISABLED_CATALOGUE
) -> Receipt:
    """Fenced retry, terminal failure or cancellation after the outer rollback."""
    with ops.command(session):
        parent, row, _, valid = _fenced(session, result.claim, catalogue)
        if not valid:
            job = ops.cancel_job(session, result.claim.lease.id)
            _finish(session, parent, row, job)
        else:
            if (
                result.denied
                and result.observed_at
                and result.observed_at >= parent.observed_at
            ):
                store.deny(session, parent, result.denied, result.observed_at)
            failure = result.failure
            reason: str = failure.code if failure else "permanent"
            hint = failure.retry_after if failure else None
            if hint and hint > 86400:
                reason = "manual_retry"
            retryable = reason in ("rate_limited", "transient")
            job = ops.fail_job(
                session,
                result.claim.lease,
                "transient" if retryable else "permanent",
                retryable=retryable,
                minimum_delay_seconds=hint if retryable and hint else None,
            )
            if job.state == "pending":
                _attempt(row, job, reason)
                session.flush()
            else:
                _finish(session, parent, row, job, reason=reason)
        return store.receipt(row)


def list_repositories(
    session: Session,
    user: UUID,
    *,
    catalogue: PolicyCatalogue = DISABLED_CATALOGUE,
    limit: int = 20,
    cursor: tuple[datetime, UUID] | None = None,
) -> tuple[RepositoryRecord, ...]:
    with ops.command(session):
        return store.list_repositories(
            session, _bound(session, user, catalogue), limit, cursor
        )


def list_contributions(
    session: Session,
    user: UUID,
    *,
    catalogue: PolicyCatalogue = DISABLED_CATALOGUE,
    limit: int = 20,
    cursor: tuple[datetime, UUID] | None = None,
) -> tuple[Contribution, ...]:
    with ops.command(session):
        return store.list_contributions(
            session, _bound(session, user, catalogue), limit, cursor
        )
