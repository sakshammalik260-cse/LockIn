"""FR-20/23/27, NFR-01/03/04: bounded, credential-free synthetic facts."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_serializer,
    model_validator,
)

from lockin_api.operations.contracts import OperationContract, StrictPayload

PAGE_BYTES = 256 * 1024
MAX_PAGES = 10
MAX_ITEMS = 1000
METADATA_BYTES = 16 * 1024
MAX_REVISION = 2**63 - 1


class GithubError(ValueError):
    pass


def canonical(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf8")


def fingerprint(value: object) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timezone_required")
    return value.astimezone(UTC)


def timestamp(value: datetime) -> str:
    return utc(value).isoformat(timespec="microseconds").replace("+00:00", "Z")


def clean(value: str) -> str:
    if not value.strip() or "\x00" in value:
        raise ValueError("invalid_text")
    value.encode("utf8")
    return value


Opaque = Annotated[str, Field(pattern=r"^[!-~]{1,128}$")]
Cursor = Annotated[str, Field(pattern=r"^[!-~]{1,512}$")]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Time = Annotated[datetime, AfterValidator(utc)]
Login = Annotated[str, Field(max_length=100), AfterValidator(clean)]
Label = Annotated[str, Field(max_length=64), AfterValidator(clean)]
Revision = Annotated[int, Field(ge=1, le=MAX_REVISION)]
Action = Literal["connect", "reauthorize", "selection", "disconnect", "sync"]
Outcome = Literal["succeeded", "failed", "cancelled"]


class Fact(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
        revalidate_instances="always",
        allow_inf_nan=False,
    )

    @field_serializer(
        "observed_at",
        "created_at",
        "updated_at",
        "occurred_at",
        "merged_at",
        check_fields=False,
        when_used="json",
    )
    def serialize_time(self, value: datetime | None) -> str | None:
        return timestamp(value) if value is not None else None


class Account(Fact):
    provider_account_id: Opaque
    login: Login
    observed_at: Time


class Selection(Fact):
    provider_repo_id: Opaque
    private_opt_in: bool = False


class Repository(Fact):
    provider_repo_id: Opaque
    owner_account_id: Opaque
    name: Annotated[str, Field(max_length=200), AfterValidator(clean)]
    url: Annotated[
        str,
        Field(
            max_length=2048,
            pattern=r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$",
        ),
    ]
    visibility: Literal["public", "private"]
    description: Annotated[str, Field(max_length=2000), AfterValidator(clean)] | None
    languages: Annotated[tuple[Label, ...], Field(max_length=32)]
    fork: bool
    archived: bool
    created_at: Time
    updated_at: Time

    @model_validator(mode="after")
    def valid(self) -> Self:
        if (
            len(set(self.languages)) != len(self.languages)
            or self.created_at > self.updated_at
        ):
            raise ValueError("repository_invalid")
        if len(canonical(self.model_dump(mode="json"))) > METADATA_BYTES:
            raise ValueError("metadata_limit")
        return self


class Activity(Fact):
    provider_repo_id: Opaque
    kind: Literal["commit", "pull_request"]
    provider_activity_id: Opaque
    occurred_at: Time
    author_account_id: Opaque | None = None
    committer_account_id: Opaque | None = None
    submitter_account_id: Opaque | None = None
    state: Literal["open", "closed_unmerged", "merged"] | None = None
    merged_at: Time | None = None

    @model_validator(mode="after")
    def valid(self) -> Self:
        if self.kind == "commit":
            if any(
                x is not None
                for x in (self.submitter_account_id, self.state, self.merged_at)
            ):
                raise ValueError("commit_invalid")
        elif (
            self.author_account_id is not None
            or self.committer_account_id is not None
            or self.submitter_account_id is None
            or self.state is None
            or (self.state == "merged") != (self.merged_at is not None)
            or (self.merged_at is not None and self.merged_at < self.occurred_at)
        ):
            raise ValueError("pull_request_invalid")
        return self

    def attributable(self, subject: str) -> bool:
        return subject in (
            self.author_account_id,
            self.committer_account_id,
            self.submitter_account_id,
        )


class Access(Fact):
    """A fresh fixture access decision. No repository contents or user claims."""

    provider_account_id: Opaque
    provider_repo_id: Opaque
    observed_at: Time
    visibility: Literal["public", "private", "unknown"]
    accessible: bool


class ActivityPin(Fact):
    id: UUID
    kind: Literal["commit", "pull_request"]
    provider_activity_id: Opaque
    revision: Revision
    source_fingerprint: Digest
    observed_at: Time
    author_account_id: Opaque | None
    committer_account_id: Opaque | None
    submitter_account_id: Opaque | None
    state: Literal["open", "closed_unmerged", "merged"] | None
    merged_at: Time | None
    occurred_at: Time


class GithubSnapshot(Fact):
    source: Literal["synthetic_fixture_v1"]
    integration_id: UUID
    provider_account_id: Opaque
    repository_link_id: UUID
    repository: Repository
    repository_revision: Revision
    repository_fingerprint: Digest
    observed_at: Time
    activity: ActivityPin | None

    @model_validator(mode="after")
    def validate_snapshot(self) -> Self:
        if len(canonical(self.model_dump(mode="json"))) > METADATA_BYTES:
            raise ValueError("snapshot_limit")
        if self.repository_fingerprint != fingerprint(
            self.repository.model_dump(mode="json")
        ):
            raise ValueError("repository_fingerprint_invalid")
        if self.activity:
            activity = Activity(
                provider_repo_id=self.repository.provider_repo_id,
                **self.activity.model_dump(
                    exclude={"id", "revision", "source_fingerprint", "observed_at"}
                ),
            )
            if (
                not activity.attributable(self.provider_account_id)
                or fingerprint(activity.model_dump(mode="json"))
                != self.activity.source_fingerprint
            ):
                raise ValueError("activity_invalid")
        return self


class GithubRequest(StrictPayload):
    action: Action
    request_fingerprint: Digest


OPERATIONS = tuple(
    OperationContract("github." + action, GithubRequest)
    for action in ("connect", "reauthorize", "selection", "disconnect", "sync")
)


@dataclass(frozen=True, slots=True)
class Receipt:
    id: UUID
    command_id: UUID
    integration_id: UUID
    result_id: UUID
    outcome: str | None
    replayed: bool = False


@dataclass(frozen=True, slots=True)
class Connection:
    id: UUID
    provider_account_id: str
    login: str
    revision: int
    selection_revision: int
    checkpoint: str | None
    revoked_at: datetime | None
    eligible: bool


@dataclass(frozen=True, slots=True)
class RepositoryRecord:
    id: UUID
    repository: Repository
    observed_at: datetime
    synced_at: datetime
    revision: int
    owned: bool
    contributed: bool
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Contribution:
    id: UUID
    repository_link_id: UUID
    activity: Activity
    observed_at: datetime
    revision: int
    authored: bool
    committed: bool
    submitted: bool
    merged: bool
    created_at: datetime


def validate_fact[T: Fact](kind: type[T], value: T) -> T:
    try:
        return kind.model_validate(value)
    except (ValidationError, ValueError, OverflowError):
        raise GithubError("fixture_invalid") from None
