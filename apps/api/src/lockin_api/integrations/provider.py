"""FR-20. A bounded, deterministic fixture exchange outside database transactions."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Annotated, Literal, Protocol
from uuid import UUID

from pydantic import Field, ValidationError
from sqlalchemy import event
from sqlalchemy.orm import Session, SessionTransaction

from lockin_api.integrations.contracts import (
    MAX_ITEMS,
    MAX_PAGES,
    PAGE_BYTES,
    Access,
    Account,
    Activity,
    Cursor,
    Digest,
    Fact,
    GithubError,
    Opaque,
    Repository,
    Selection,
    canonical,
    fingerprint,
)
from lockin_api.operations.contracts import Lease


class Page(Fact):
    account: Account
    scope: Digest
    snapshot: Opaque
    start_checkpoint: Cursor | None
    cursor: Cursor | None
    next_cursor: Cursor | None
    complete: bool
    checkpoint: Cursor | None
    repositories: tuple[Repository, ...] = ()
    activities: tuple[Activity, ...] = ()
    access: tuple[Access, ...] = ()


class Failure(Fact):
    code: Literal["rate_limited", "transient", "permanent"]
    retry_after: Annotated[int, Field(ge=0, le=2**63 - 1)] | None = None


class Provider(Protocol):
    def page(self, cursor: str | None) -> bytes: ...


@dataclass(frozen=True, slots=True)
class Fixture:
    responses: tuple[Page | Failure | bytes, ...]

    def page(self, cursor: str | None) -> bytes:
        for index, response in enumerate(self.responses[:MAX_PAGES]):
            prior = self.responses[index - 1] if index else None
            if (
                index == 0
                and cursor is None
                or index > 0
                and isinstance(prior, Page)
                and prior.next_cursor == cursor
            ):
                if isinstance(response, bytes):
                    return response
                return canonical(response.model_dump(mode="json"))
        raise GithubError("incomplete_window")


@dataclass(slots=True)
class CommitGate:
    committed: bool = False


def _mark_committed(session: Session) -> None:
    if not session.in_nested_transaction():
        for gate in session.info.pop("github_claims", ()):
            gate.committed = True


def _clear_pending(session: Session, transaction: SessionTransaction) -> None:
    if transaction.parent is None:
        session.info.pop("github_claims", None)


def after_claim(session: Session) -> CommitGate:
    """Only a successful outer commit opens this ticket, including on session reuse."""
    if not event.contains(session, "after_commit", _mark_committed):
        event.listen(session, "after_commit", _mark_committed)
        event.listen(session, "after_transaction_end", _clear_pending)
    gate = CommitGate()
    session.info.setdefault("github_claims", []).append(gate)
    return gate


@dataclass(frozen=True, slots=True)
class Claim:
    session: Session
    user_id: UUID
    receipt_id: UUID
    lease: Lease
    subject: str
    selection: tuple[Selection, ...]
    checkpoint: str | None
    page_size: int
    gate: CommitGate = field(repr=False, compare=False)

    @property
    def scope(self) -> str:
        return fingerprint([s.model_dump(mode="json") for s in self.selection])


@dataclass(frozen=True, slots=True)
class Window:
    account: Account
    checkpoint: str
    repositories: tuple[Repository, ...]
    activities: tuple[Activity, ...]
    access: tuple[Access, ...]


@dataclass(frozen=True, slots=True)
class Result:
    claim: Claim
    window: Window | None
    failure: Failure | None
    observed_at: datetime | None = None
    denied: tuple[str, ...] = ()


def _put[K, T](records: dict[K, T], key: K, item: T) -> None:
    if records.setdefault(key, item) != item:
        raise GithubError("observation_conflict")


def retrieve(claim: Claim, provider: Provider) -> Result:
    """No ORM reads or writes. Do not fetch while the claim transaction is open."""
    if claim.session.in_transaction():
        raise GithubError("claim_transaction_open")
    if not claim.gate.committed:
        raise GithubError("claim_not_committed")
    try:
        return _retrieve(claim, provider)
    except (GithubError, ValidationError, ValueError, OverflowError, UnicodeError):
        return Result(claim, None, Failure(code="permanent"))


def _retrieve(claim: Claim, provider: Provider) -> Result:
    selected = {s.provider_repo_id: s for s in claim.selection}
    cursor = None
    seen: set[str] = set()
    repos: dict[str, Repository] = {}
    activities: dict[tuple[str, str, str], Activity] = {}
    access: dict[str, Access] = {}
    account = None
    snapshot = None
    count = size = 0
    scope = claim.scope
    for _ in range(MAX_PAGES):
        raw = provider.page(cursor)
        if type(raw) is not bytes or len(raw) > PAGE_BYTES:
            raise GithubError("page_limit")
        size += len(raw)
        if size > MAX_PAGES * PAGE_BYTES:
            raise GithubError("window_limit")
        try:
            page = Page.model_validate_json(raw)
        except ValidationError:
            failure = Failure.model_validate_json(raw)
            if failure.retry_after is not None and failure.code != "rate_limited":
                raise GithubError("retry_hint_invalid")
            return Result(claim, None, failure)
        if (
            page.account.provider_account_id != claim.subject
            or page.scope != scope
            or page.cursor != cursor
            or page.start_checkpoint != claim.checkpoint
        ):
            raise GithubError("page_scope_invalid")
        if account is None:
            account = page.account
            snapshot = page.snapshot
        elif account != page.account or snapshot != page.snapshot:
            raise GithubError("snapshot_mismatch")
        items = len(page.repositories) + len(page.activities) + len(page.access)
        count += items
        if items > claim.page_size or count > MAX_ITEMS:
            raise GithubError("item_limit")
        for repo in page.repositories:
            if (
                repo.provider_repo_id not in selected
                or repo.updated_at > account.observed_at
            ):
                raise GithubError("repository_scope_invalid")
            _put(repos, repo.provider_repo_id, repo)
        for activity in page.activities:
            if (
                activity.provider_repo_id not in selected
                or activity.occurred_at > account.observed_at
                or (activity.merged_at and activity.merged_at > account.observed_at)
            ):
                raise GithubError("activity_scope_invalid")
            _put(
                activities,
                (
                    activity.provider_repo_id,
                    activity.kind,
                    activity.provider_activity_id,
                ),
                activity,
            )
        for proof in page.access:
            if (
                proof.provider_account_id != claim.subject
                or proof.provider_repo_id not in selected
                or proof.observed_at != account.observed_at
            ):
                raise GithubError("access_scope_invalid")
            _put(access, proof.provider_repo_id, proof)
        if page.complete:
            if page.next_cursor is not None or page.checkpoint is None:
                raise GithubError("completion_invalid")
            denied = {
                k
                for k, v in access.items()
                if not v.accessible
                or v.visibility == "unknown"
                or (v.visibility == "private" and not selected[k].private_opt_in)
            }
            denied.update(
                k
                for k, v in repos.items()
                if v.visibility == "private" and not selected[k].private_opt_in
            )
            if denied:
                return Result(
                    claim,
                    None,
                    Failure(code="permanent"),
                    account.observed_at,
                    tuple(sorted(denied)),
                )
            if any(
                k in access and v.visibility != access[k].visibility
                for k, v in repos.items()
            ):
                raise GithubError("visibility_mismatch")
            return Result(
                claim,
                Window(
                    account,
                    page.checkpoint,
                    tuple(repos.values()),
                    tuple(activities.values()),
                    tuple(access.values()),
                ),
                None,
            )
        if (
            page.checkpoint is not None
            or page.next_cursor is None
            or page.next_cursor in seen
        ):
            raise GithubError("continuation_invalid")
        cursor = page.next_cursor
        seen.add(cursor)
    raise GithubError("page_limit")
