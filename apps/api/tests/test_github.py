"""FR-20/23/27, NFR-01/03/04: fixture admission and byte budgets."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from lockin_api.integrations.contracts import (
    METADATA_BYTES,
    PAGE_BYTES,
    Account,
    Activity,
    Repository,
    Selection,
    canonical,
)
from lockin_api.integrations.provider import Claim, CommitGate, Fixture, Page, retrieve
from lockin_api.operations.contracts import Lease

NOW = datetime(2026, 1, 1, tzinfo=UTC)
SUBJECT = "synthetic-subject"


def account(
    *, offset: int = 0, subject: str = SUBJECT, login: str = "student"
) -> Account:
    return Account(
        provider_account_id=subject,
        login=login,
        observed_at=NOW + timedelta(days=offset),
    )


def repo(
    name: str = "project", *, repo_id: str = "repo", private: bool = False
) -> Repository:
    return Repository(
        provider_repo_id=repo_id,
        owner_account_id=SUBJECT,
        name=name,
        url="https://github.com/fixture/project",
        visibility="private" if private else "public",
        description="synthetic",
        languages=("Python", "TypeScript"),
        fork=True,
        archived=False,
        created_at=NOW,
        updated_at=NOW,
    )


def commit(
    identifier: str = "commit",
    *,
    author: str | None = SUBJECT,
    committer: str | None = None,
) -> Activity:
    return Activity(
        provider_repo_id="repo",
        kind="commit",
        provider_activity_id=identifier,
        occurred_at=NOW,
        author_account_id=author,
        committer_account_id=committer,
    )


def page(claim: Claim, *, offset: int = 1, **changes) -> Page:
    data = {
        "account": account(offset=offset),
        "scope": claim.scope,
        "snapshot": "snapshot",
        "start_checkpoint": claim.checkpoint,
        "cursor": None,
        "next_cursor": None,
        "complete": True,
        "checkpoint": f"checkpoint-{offset}",
    }
    data.update(changes)
    return Page.model_validate(data)


def pages(
    claim: Claim, items: tuple[Activity, ...], *, offset: int = 1
) -> tuple[Page, ...]:
    batches = []
    for start in range(0, len(items), 100):
        final = start + 100 >= len(items)
        batches.append(
            page(
                claim,
                offset=offset,
                cursor=str(start) if start else None,
                next_cursor=None if final else str(start + 100),
                complete=final,
                checkpoint=f"checkpoint-{offset}" if final else None,
                activities=items[start : start + 100],
            )
        )
    return tuple(batches)


def claim() -> Claim:
    return Claim(
        Session(),
        uuid4(),
        uuid4(),
        Lease(uuid4(), uuid4(), 1),
        SUBJECT,
        (Selection(provider_repo_id="repo"),),
        None,
        100,
        CommitGate(committed=True),
    )


def test_github_boundaries_and_exact_unicode() -> None:
    assert len(account(login="名" * 100).login) == 100
    data = repo().model_dump()
    data.update(
        provider_repo_id="x" * 128,
        name="名" * 200,
        description="é" * 2000,
        languages=tuple(str(i).ljust(64, "x") for i in range(32)),
        url="https://github.com/a/" + "z" * (2048 - 21),
    )
    assert len(Repository.model_validate(data).url) == 2048
    for field, value in (
        ("provider_repo_id", "a" * 129),
        ("provider_repo_id", "č"),
        ("name", "名" * 201),
        ("name", "x\x00"),
        ("description", "a" * 2001),
        ("url", data["url"] + "a"),
        ("languages", data["languages"] + ("a",)),
        ("languages", ("a" * 65,)),
        ("languages", ("a", "a")),
        ("created_at", datetime(2026, 1, 1)),
    ):
        with pytest.raises(ValidationError):
            Repository.model_validate({**data, field: value})
    with pytest.raises(ValidationError):
        account(login="x" * 101)
    with pytest.raises(ValidationError):
        page(claim(), checkpoint="c" * 513)
    assert page(claim(), checkpoint="c" * 512).checkpoint
    assert len(commit("x" * 128).provider_activity_id) == 128
    with pytest.raises(ValidationError):
        commit("x" * 129)


def test_github_canonical_metadata_byte_limit() -> None:
    data = repo().model_dump()
    data.update(
        languages=tuple(str(i).ljust(64, "名") for i in range(32)),
        url="https://github.com/a/" + "z" * 2000,
        description="🌐" * 1700,
    )
    size = len(canonical(Repository.model_validate(data).model_dump(mode="json")))
    remaining = METADATA_BYTES - size
    data["description"] += "\U0001f310" * (remaining // 4) + "a" * (remaining % 4)
    assert (
        len(canonical(Repository.model_validate(data).model_dump(mode="json")))
        == METADATA_BYTES
    )
    with pytest.raises(ValidationError):
        Repository.model_validate({**data, "description": data["description"] + "x"})


def test_github_page_and_aggregate_byte_limits() -> None:
    ticket = claim()
    raw = canonical(page(ticket).model_dump(mode="json")).ljust(PAGE_BYTES, b" ")
    assert retrieve(ticket, Fixture((raw,))).window
    assert retrieve(ticket, Fixture((raw + b" ",))).failure

    class Sized:
        def page(self, cursor: str | None) -> bytes:
            idx = int(cursor or 0)
            item = page(
                ticket,
                cursor=cursor,
                next_cursor=str(idx + 1) if idx < 9 else None,
                complete=idx == 9,
                checkpoint="last" if idx == 9 else None,
            )
            return canonical(item.model_dump(mode="json")).ljust(PAGE_BYTES, b" ")

    assert retrieve(ticket, Sized()).window


def test_github_page_count_and_duplicate_limits() -> None:
    ticket = claim()
    duplicate = commit()
    result = retrieve(ticket, Fixture(pages(ticket, (duplicate,) * 1000)))
    assert result.window and result.window.activities == (duplicate,)
    assert retrieve(ticket, Fixture(pages(ticket, (duplicate,) * 1001))).failure
    assert retrieve(
        ticket, Fixture((page(ticket, activities=(duplicate,) * 101),))
    ).failure
    assert retrieve(
        ticket,
        Fixture((page(ticket, activities=(duplicate,) * 100, repositories=(repo(),)),)),
    ).failure


def test_github_envelope_scope_and_completion() -> None:
    ticket = claim()
    first = page(ticket, complete=False, next_cursor="b", checkpoint=None)
    for second in (
        page(ticket, cursor="b", snapshot="other"),
        page(ticket, cursor="b", offset=2),
        page(ticket, cursor="b", complete=False, checkpoint=None, next_cursor="b"),
        page(ticket, cursor="b", scope="a" * 64),
        page(ticket, cursor="b", account=account(subject="other")),
    ):
        assert retrieve(ticket, Fixture((first, second))).failure
    for bad in (
        page(ticket, complete=False),
        page(ticket, checkpoint=None),
        page(ticket, repositories=(repo(repo_id="other"),)),
        page(ticket, activities=(commit(), commit(author="other"))),
        page(ticket, start_checkpoint="old"),
    ):
        assert retrieve(ticket, Fixture((bad,))).failure
    for raw in (
        b'{"code":"permanent","unknown":true}',
        b'{"code":"rate_limited","retry_after":true}',
        b'{"code":"transient","retry_after":12}',
        b"{}",
    ):
        assert retrieve(ticket, Fixture((raw,))).failure


def test_github_invalid_attribution_and_merge_time() -> None:
    data = commit().model_dump()
    with pytest.raises(ValidationError):
        Activity.model_validate({**data, "state": "merged"})
    data.update(
        kind="pull_request",
        author_account_id=None,
        submitter_account_id=SUBJECT,
        state="merged",
    )
    with pytest.raises(ValidationError):
        Activity.model_validate(data)
    for state, when in (
        ("open", NOW),
        ("closed_unmerged", NOW),
        ("merged", NOW - timedelta(days=1)),
    ):
        with pytest.raises(ValidationError):
            Activity.model_validate({**data, "state": state, "merged_at": when})
