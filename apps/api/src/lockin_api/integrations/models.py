"""FR-20/NFR-01/03/06/08. Private synthetic connections, commands and activity."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from lockin_api.db.base import Base

_ID = Text(collation="C")
_TIME = DateTime(timezone=True)
_HASH = "^[0-9a-f]{64}$"


def opaque(field: str, maximum: int = 128) -> CheckConstraint:
    return CheckConstraint(
        f"octet_length({field}) BETWEEN 1 AND {maximum} AND {field} ~ '^[!-~]+$'",
        name=field + "_bounded",
    )


class ConsentBinding:
    consent_event_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.consents.id", ondelete="NO ACTION")
    )
    consent_revision: Mapped[int] = mapped_column(BigInteger)
    consent_policy_version: Mapped[str] = mapped_column(_ID)


class Integration(ConsentBinding, Base):
    __tablename__ = "integrations"
    __table_args__ = (
        UniqueConstraint("user_id", "provider"),
        UniqueConstraint(
            "provider", "provider_account_id", name="uq_integrations_provider_subject"
        ),
        UniqueConstraint("id", "user_id"),
        CheckConstraint(
            "provider='github' AND source='synthetic_fixture_v1' AND encrypted_token_ref IS NULL AND cardinality(scopes)=0",
            name="fixture",
        ),
        opaque("provider_account_id"),
        CheckConstraint(
            "char_length(login) BETWEEN 1 AND 100 AND login ~ '[^[:space:]]'",
            name="login_bounded",
        ),
        CheckConstraint(
            "revision>0 AND selection_revision>=0 AND consent_revision>0",
            name="revisions",
        ),
        CheckConstraint(
            "updated_at>=created_at AND (revoked_at IS NULL OR revoked_at=updated_at)",
            name="times",
        ),
        opaque("checkpoint", 512),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.app_users.id", ondelete="NO ACTION")
    )
    provider: Mapped[str] = mapped_column(_ID, server_default=text("'github'"))
    source: Mapped[str] = mapped_column(
        _ID, server_default=text("'synthetic_fixture_v1'")
    )
    provider_account_id: Mapped[str] = mapped_column(_ID)
    login: Mapped[str] = mapped_column(Text)
    observed_at: Mapped[datetime] = mapped_column(_TIME)
    created_at: Mapped[datetime] = mapped_column(
        _TIME, server_default=func.clock_timestamp()
    )
    updated_at: Mapped[datetime] = mapped_column(
        _TIME, server_default=func.clock_timestamp()
    )
    revoked_at: Mapped[datetime | None] = mapped_column(_TIME)
    revision: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    selection_revision: Mapped[int] = mapped_column(
        BigInteger, server_default=text("0")
    )
    checkpoint: Mapped[str | None] = mapped_column(_ID)
    encrypted_token_ref: Mapped[str | None] = mapped_column(Text)
    scopes: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default=text("'{}'::text[]")
    )


class RepositoryLink(Base):
    __tablename__ = "repository_links"
    __table_args__ = (
        UniqueConstraint("integration_id", "provider_repo_id"),
        Index("ix_repository_links_history", "integration_id", "created_at", "id"),
        opaque("provider_repo_id"),
        CheckConstraint(
            "revision>0 AND (NOT accessible OR (selected AND observed_at IS NOT NULL))",
            name="eligibility",
        ),
        CheckConstraint(
            "jsonb_typeof(metadata)='object' AND octet_length(lockin.mastery_canonical(metadata))<=16384",
            name="metadata_bounded",
        ),
        CheckConstraint(
            f"""(observed_at IS NULL AND synced_at IS NULL AND source_fingerprint IS NULL AND metadata='{{}}'::jsonb)
        OR (observed_at IS NOT NULL AND synced_at IS NOT NULL AND source_fingerprint IS NOT NULL AND source_fingerprint ~ '{_HASH}' AND metadata->>'provider_repo_id' IS NOT DISTINCT FROM provider_repo_id)""",
            name="observation",
        ),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    integration_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.integrations.id", ondelete="NO ACTION")
    )
    provider_repo_id: Mapped[str] = mapped_column(_ID)
    selected: Mapped[bool] = mapped_column(Boolean)
    private_opt_in: Mapped[bool] = mapped_column(Boolean)
    accessible: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    repo_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, server_default=text("'{}'::jsonb")
    )
    observed_at: Mapped[datetime | None] = mapped_column(_TIME)
    synced_at: Mapped[datetime | None] = mapped_column(_TIME)
    source_fingerprint: Mapped[str | None] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(
        _TIME, server_default=func.clock_timestamp()
    )


class GithubCommand(ConsentBinding, Base):
    __tablename__ = "github_commands"
    __table_args__ = (
        UniqueConstraint("user_id", "command_id"),
        UniqueConstraint("job_id"),
        ForeignKeyConstraint(
            ["integration_id", "user_id"],
            ["lockin.integrations.id", "lockin.integrations.user_id"],
            ondelete="NO ACTION",
        ),
        Index(
            "uq_github_commands_live",
            "integration_id",
            unique=True,
            postgresql_where=text("completed_at IS NULL"),
        ),
        CheckConstraint(
            "action IN ('connect','reauthorize','selection','disconnect','sync')",
            name="action",
        ),
        CheckConstraint(
            f"request_fingerprint ~ '{_HASH}' AND expected_revision>=0 AND auth_epoch>=0 AND consent_revision>0",
            name="identity",
        ),
        CheckConstraint(
            "(completed_at IS NULL)=(outcome IS NULL) AND outcome IN ('succeeded','failed','cancelled') AND completed_at>=created_at",
            name="terminal",
        ),
        CheckConstraint(
            """(action='sync' AND job_id IS NOT NULL AND result_id=job_id AND selection_revision>0 AND ((outcome IS NOT DISTINCT FROM 'succeeded')=(end_checkpoint IS NOT NULL)))
        OR (action<>'sync' AND job_id IS NULL AND selection_revision IS NULL AND start_checkpoint IS NULL AND end_checkpoint IS NULL AND outcome IS NOT DISTINCT FROM 'succeeded' AND result_id=integration_id AND attempts='[]'::jsonb)""",
            name="scope",
        ),
        CheckConstraint(
            "jsonb_typeof(attempts)='array' AND jsonb_array_length(attempts)<=10 AND octet_length(attempts::text)<=8192",
            name="attempts_bounded",
        ),
        opaque("start_checkpoint", 512),
        opaque("end_checkpoint", 512),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[UUID]
    command_id: Mapped[UUID]
    integration_id: Mapped[UUID]
    action: Mapped[str] = mapped_column(Text)
    request_fingerprint: Mapped[str] = mapped_column(Text)
    expected_revision: Mapped[int] = mapped_column(BigInteger)
    auth_epoch: Mapped[int] = mapped_column(BigInteger)
    result_id: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(
        _TIME, server_default=func.clock_timestamp()
    )
    completed_at: Mapped[datetime | None] = mapped_column(_TIME)
    outcome: Mapped[str | None] = mapped_column(Text)
    job_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("lockin.jobs.id", ondelete="NO ACTION")
    )
    selection_revision: Mapped[int | None] = mapped_column(BigInteger)
    start_checkpoint: Mapped[str | None] = mapped_column(_ID)
    end_checkpoint: Mapped[str | None] = mapped_column(_ID)
    attempts: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )


class GithubActivity(Base):
    __tablename__ = "github_activities"
    __table_args__ = (
        UniqueConstraint("repository_link_id", "kind", "provider_activity_id"),
        Index("ix_github_activities_history", "repository_link_id", "created_at", "id"),
        opaque("provider_activity_id"),
        opaque("author_account_id"),
        opaque("committer_account_id"),
        opaque("submitter_account_id"),
        CheckConstraint(
            f"revision>0 AND source_fingerprint ~ '{_HASH}' AND occurred_at<=observed_at",
            name="observation",
        ),
        CheckConstraint(
            """(kind='commit' AND (author_account_id IS NOT NULL OR committer_account_id IS NOT NULL) AND submitter_account_id IS NULL AND state IS NULL AND merged_at IS NULL)
        OR (kind='pull_request' AND author_account_id IS NULL AND committer_account_id IS NULL AND submitter_account_id IS NOT NULL AND state IS NOT NULL AND state IN ('open','closed_unmerged','merged') AND (state='merged')=(merged_at IS NOT NULL) AND (merged_at IS NULL OR merged_at BETWEEN occurred_at AND observed_at))""",
            name="attribution",
        ),
    )
    id: Mapped[UUID] = mapped_column(
        primary_key=True, server_default=func.gen_random_uuid()
    )
    repository_link_id: Mapped[UUID] = mapped_column(
        ForeignKey("lockin.repository_links.id", ondelete="NO ACTION")
    )
    kind: Mapped[str] = mapped_column(Text)
    provider_activity_id: Mapped[str] = mapped_column(_ID)
    author_account_id: Mapped[str | None] = mapped_column(_ID)
    committer_account_id: Mapped[str | None] = mapped_column(_ID)
    submitter_account_id: Mapped[str | None] = mapped_column(_ID)
    state: Mapped[str | None] = mapped_column(Text)
    merged_at: Mapped[datetime | None] = mapped_column(_TIME)
    occurred_at: Mapped[datetime] = mapped_column(_TIME)
    observed_at: Mapped[datetime] = mapped_column(_TIME)
    source_fingerprint: Mapped[str] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(
        _TIME, server_default=func.clock_timestamp()
    )
