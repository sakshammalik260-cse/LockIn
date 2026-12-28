"""FR-20: Integrations-owned storage. Call under the student's lifecycle lock."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import Table, column, exists, insert, select, tuple_, update, values
from sqlalchemy.orm import Session

from lockin_api.integrations.contracts import (
    Access,
    Account,
    Activity,
    ActivityPin,
    Connection,
    Contribution,
    GithubError,
    GithubSnapshot,
    Receipt,
    Repository,
    RepositoryRecord,
    Selection,
    fingerprint,
    validate_fact,
)
from lockin_api.integrations.models import (
    GithubActivity,
    GithubCommand,
    Integration,
    RepositoryLink,
)
from lockin_api.integrations.provider import Window


def connection(
    session: Session, user: UUID, *, lock: bool = True
) -> Integration | None:
    query = select(Integration).where(
        Integration.user_id == user, Integration.provider == "github"
    )
    if lock:
        query = query.with_for_update(key_share=True)
    return session.scalar(query.execution_options(populate_existing=True))


def view(row: Integration, eligible: bool) -> Connection:
    return Connection(
        row.id,
        row.provider_account_id,
        row.login,
        row.revision,
        row.selection_revision,
        row.checkpoint,
        row.revoked_at,
        eligible,
    )


def receipt(row: GithubCommand, *, replayed: bool = False) -> Receipt:
    return Receipt(
        row.id, row.command_id, row.integration_id, row.result_id, row.outcome, replayed
    )


def command(session: Session, user: UUID, command_id: UUID) -> GithubCommand | None:
    return session.scalar(
        select(GithubCommand)
        .where(GithubCommand.user_id == user, GithubCommand.command_id == command_id)
        .execution_options(populate_existing=True)
    )


def outstanding(session: Session, parent: Integration) -> GithubCommand | None:
    return session.scalar(
        select(GithubCommand)
        .where(
            GithubCommand.integration_id == parent.id,
            GithubCommand.completed_at.is_(None),
        )
        .execution_options(populate_existing=True)
    )


def links(
    session: Session, parent: Integration, *, include: tuple[str, ...] = ()
) -> dict[str, RepositoryLink]:
    query = select(RepositoryLink).where(RepositoryLink.integration_id == parent.id)
    query = query.where(
        RepositoryLink.selected | RepositoryLink.provider_repo_id.in_(include)
    )
    rows = session.scalars(
        query.order_by(RepositoryLink.id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    return {r.provider_repo_id: r for r in rows}


def select_repos(
    session: Session, parent: Integration, selection: tuple[Selection, ...]
) -> bool:
    desired = {item.provider_repo_id: item for item in selection}
    with session.no_autoflush:
        rows = links(session, parent, include=tuple(desired))
    changed = False
    for key, row in rows.items():
        item = desired.pop(key, None)
        private = item.private_opt_in if item else False
        if (row.selected, row.private_opt_in) != (item is not None, private):
            row.selected = item is not None
            row.private_opt_in = private
            row.accessible = False
            row.revision += 1
            changed = True
    if desired:
        session.execute(
            insert(RepositoryLink).values(
                [
                    {
                        "integration_id": parent.id,
                        "provider_repo_id": k,
                        "selected": True,
                        "private_opt_in": v.private_opt_in,
                    }
                    for k, v in desired.items()
                ]
            ),
        )
        changed = True
    if changed:
        parent.selection_revision += 1
        parent.revision += 1
        parent.checkpoint = None
        session.flush()
    return changed


def observe_account(parent: Integration, account: Account) -> None:
    if account.provider_account_id != parent.provider_account_id:
        raise GithubError("subject_mismatch")
    if account.observed_at < parent.observed_at:
        raise GithubError("stale_observation")
    if account.observed_at == parent.observed_at and account.login != parent.login:
        raise GithubError("observation_conflict")
    parent.login = account.login
    parent.observed_at = account.observed_at


def deny(
    session: Session, parent: Integration, keys: tuple[str, ...], at: datetime
) -> None:
    if at < parent.observed_at:
        raise GithubError("stale_observation")
    rows = links(session, parent)
    for key in keys:
        row = rows.get(key)
        if row is None or (row.observed_at and at < row.observed_at):
            raise GithubError("stale_observation")
        row.accessible = False
        row.revision += 1
    parent.revision += 1
    # Keep the last successful checkpoint, but require fresh affirmative data.
    parent.observed_at = at
    session.flush()


def _fresh(at: datetime, old: datetime | None, digest: str, prior: str | None) -> bool:
    if old is not None and at < old:
        raise GithubError("stale_observation")
    if at == old:
        if digest != prior:
            raise GithubError("observation_conflict")
        return False
    return True


def _update_observations(
    session: Session,
    model: type[RepositoryLink | GithubActivity],
    fields: tuple[str, ...],
    changes: list[tuple[Any, ...]],
) -> None:
    if not changes:
        return
    table = cast(Table, model.__table__)
    batch = values(
        *(column(name, table.c[name].type) for name in ("id", *fields)),
        name="observations",
    ).data(changes)
    statement = (
        update(table)
        .where(table.c.id == batch.c.id)
        .values(
            {
                **{key: batch.c[key].cast(table.c[key].type) for key in fields},
                "revision": table.c.revision + 1,
            }
        )
    )
    session.execute(statement)


def _apply_repositories(
    session: Session, rows: dict[str, RepositoryLink], window: Window
) -> None:
    at = window.account.observed_at
    changed: list[tuple[Any, ...]] = []
    for repo in window.repositories:
        row = rows[repo.provider_repo_id]
        data = repo.model_dump(mode="json")
        digest = fingerprint(data)
        if _fresh(at, row.observed_at, digest, row.source_fingerprint):
            changed.append((row.id, data, at, digest, True))
        elif not row.accessible:
            raise GithubError("fresh_observation_required")
    _update_observations(
        session,
        RepositoryLink,
        ("metadata", "observed_at", "source_fingerprint", "accessible"),
        changed,
    )
    if changed:
        refreshed = session.scalars(
            select(RepositoryLink)
            .where(RepositoryLink.id.in_([v[0] for v in changed]))
            .execution_options(populate_existing=True)
        )
        rows.update({r.provider_repo_id: r for r in refreshed})
    for proof in window.access:
        row = rows[proof.provider_repo_id]
        if (
            not row.accessible
            or row.repo_metadata.get("visibility") != proof.visibility
        ):
            raise GithubError("access_unavailable")
    session.flush()


def _apply_activities(
    session: Session, rows: dict[str, RepositoryLink], window: Window
) -> None:
    at = window.account.observed_at
    subject = window.account.provider_account_id
    items = {
        (rows[a.provider_repo_id].id, a.kind, a.provider_activity_id): a
        for a in window.activities
    }
    if not items:
        return
    existing = session.scalars(
        select(GithubActivity)
        .where(
            tuple_(
                GithubActivity.repository_link_id,
                GithubActivity.kind,
                GithubActivity.provider_activity_id,
            ).in_(list(items))
        )
        .order_by(GithubActivity.id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    current = {
        (a.repository_link_id, a.kind, a.provider_activity_id): a for a in existing
    }
    new: list[dict[str, Any]] = []
    updates: list[tuple[Any, ...]] = []
    for key, item in items.items():
        repo = rows[item.provider_repo_id]
        if not repo.accessible:
            raise GithubError("access_unavailable")
        row = current.get(key)
        if row is None and not item.attributable(subject):
            continue
        digest = fingerprint(item.model_dump(mode="json"))
        if row is None:
            new.append(
                dict(
                    repository_link_id=repo.id,
                    observed_at=at,
                    source_fingerprint=digest,
                    **item.model_dump(exclude={"provider_repo_id"}),
                )
            )
            continue
        if (
            item.author_account_id,
            item.committer_account_id,
            item.submitter_account_id,
            item.occurred_at,
        ) != (
            row.author_account_id,
            row.committer_account_id,
            row.submitter_account_id,
            row.occurred_at,
        ):
            raise GithubError("attribution_conflict")
        if row.state == "merged" and (
            item.state != "merged" or row.merged_at != item.merged_at
        ):
            raise GithubError("merge_regression")
        if _fresh(at, row.observed_at, digest, row.source_fingerprint):
            updates.append((row.id, item.state, item.merged_at, at, digest))
    _update_observations(
        session,
        GithubActivity,
        ("state", "merged_at", "observed_at", "source_fingerprint"),
        updates,
    )
    if new:
        session.execute(insert(GithubActivity).values(new))
    session.flush()


def apply_window(session: Session, parent: Integration, window: Window) -> None:
    rows = links(session, parent)
    observe_account(parent, window.account)
    parent.checkpoint = window.checkpoint
    parent.revision += 1
    session.flush()
    _apply_repositories(session, rows, window)
    _apply_activities(session, rows, window)
    session.flush()


def repository(row: RepositoryLink) -> Repository:
    return Repository.model_validate_json(json.dumps(row.repo_metadata))


def _page(
    query: Any,
    model: type[RepositoryLink | GithubActivity],
    limit: int,
    cursor: tuple[datetime, UUID] | None,
) -> Any:
    if type(limit) is not int or not 1 <= limit <= 100:
        raise GithubError("limit_invalid")
    if cursor is not None:
        if (
            type(cursor) is not tuple
            or len(cursor) != 2
            or not isinstance(cursor[0], datetime)
            or cursor[0].utcoffset() is None
            or type(cursor[1]) is not UUID
        ):
            raise GithubError("cursor_invalid")
        query = query.where(tuple_(model.created_at, model.id) > cursor)
    return (
        query.order_by(model.created_at, model.id)
        .limit(limit)
        .execution_options(populate_existing=True)
    )


def list_repositories(
    session: Session,
    parent: Integration,
    limit: int,
    cursor: tuple[datetime, UUID] | None,
) -> tuple[RepositoryRecord, ...]:
    query = select(
        RepositoryLink,
        exists().where(GithubActivity.repository_link_id == RepositoryLink.id),
    ).where(RepositoryLink.integration_id == parent.id, RepositoryLink.accessible)
    result = []
    for row, contributed in session.execute(
        _page(query, RepositoryLink, limit, cursor)
    ):
        data = repository(row)
        assert row.observed_at and row.synced_at
        result.append(
            RepositoryRecord(
                row.id,
                data,
                row.observed_at,
                row.synced_at,
                row.revision,
                data.owner_account_id == parent.provider_account_id,
                contributed,
                row.created_at,
            )
        )
    return tuple(result)


def list_contributions(
    session: Session,
    parent: Integration,
    limit: int,
    cursor: tuple[datetime, UUID] | None,
) -> tuple[Contribution, ...]:
    query = (
        select(GithubActivity, RepositoryLink.provider_repo_id)
        .join(RepositoryLink, GithubActivity.repository_link_id == RepositoryLink.id)
        .where(RepositoryLink.integration_id == parent.id, RepositoryLink.accessible)
    )
    result = []
    subject = parent.provider_account_id
    for row, repo_id in session.execute(_page(query, GithubActivity, limit, cursor)):
        data = Activity(
            provider_repo_id=repo_id,
            kind=row.kind,
            provider_activity_id=row.provider_activity_id,
            occurred_at=row.occurred_at,
            author_account_id=row.author_account_id,
            committer_account_id=row.committer_account_id,
            submitter_account_id=row.submitter_account_id,
            state=row.state,
            merged_at=row.merged_at,
        )
        result.append(
            Contribution(
                row.id,
                row.repository_link_id,
                data,
                row.observed_at,
                row.revision,
                row.author_account_id == subject,
                row.committer_account_id == subject,
                row.submitter_account_id == subject,
                row.state == "merged",
                row.created_at,
            )
        )
    return tuple(result)


def snapshots(
    session: Session,
    parent: Integration,
    targets: Sequence[tuple[UUID, UUID | None]],
    proofs: tuple[Access, ...],
) -> tuple[GithubSnapshot, ...]:
    """Batch recheck affirmative access and pin exact current source versions."""
    repo_ids = {key for key, _ in targets}
    activity_ids = {key for _, key in targets if key is not None}
    rows = session.scalars(
        select(RepositoryLink)
        .where(
            RepositoryLink.integration_id == parent.id,
            RepositoryLink.id.in_(repo_ids),
            RepositoryLink.accessible,
        )
        .order_by(RepositoryLink.id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    repos = {r.id: r for r in rows}
    acts = {
        a.id: a
        for a in session.scalars(
            select(GithubActivity)
            .where(
                GithubActivity.repository_link_id.in_(repo_ids),
                GithubActivity.id.in_(activity_ids),
            )
            .execution_options(populate_existing=True)
        )
    }
    access = {
        proof.provider_repo_id: proof
        for proof in (validate_fact(Access, p) for p in proofs)
    }
    if (
        len(access) != len(proofs)
        or len(repos) != len(access)
        or len(repos) != len(repo_ids)
    ):
        raise GithubError("source_unavailable")
    result = []
    for rid, aid in targets:
        row = repos[rid]
        data = repository(row)
        assert row.observed_at and row.source_fingerprint
        proof = access.get(row.provider_repo_id)
        if (
            not proof
            or not proof.accessible
            or proof.visibility != data.visibility
            or proof.provider_account_id != parent.provider_account_id
            or proof.observed_at < parent.observed_at
        ):
            raise GithubError("access_unavailable")
        pin = None
        if aid is not None:
            act = acts.get(aid)
            if act is None or act.repository_link_id != rid:
                raise GithubError("source_unavailable")
            pin = ActivityPin.model_validate(
                {field: getattr(act, field) for field in ActivityPin.model_fields}
            )
        result.append(
            GithubSnapshot(
                source="synthetic_fixture_v1",
                integration_id=parent.id,
                provider_account_id=parent.provider_account_id,
                repository_link_id=rid,
                repository=data,
                repository_revision=row.revision,
                repository_fingerprint=row.source_fingerprint,
                observed_at=row.observed_at,
                activity=pin,
            )
        )
    return tuple(result)
