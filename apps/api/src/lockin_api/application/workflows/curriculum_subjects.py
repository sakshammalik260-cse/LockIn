"""FR-25: synthetic subject authoring for a student or an institution coordinator.

The caller owns the transaction and commits. ActorContext is trusted test provenance,
rechecked against persisted account state under the user row lock on every call.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated
from uuid import UUID

from pydantic import Field
from sqlalchemy.orm import Session

from lockin_api.authorization.service import (
    ActorContext,
    AuthorizationError,
    Role,
    require_current_actor,
)
from lockin_api.campus import curriculum
from lockin_api.campus.curriculum import Owner, SubjectInput, SubjectVersion
from lockin_api.campus.service import CampusError, command
from lockin_api.intelligence.contracts import fingerprint
from lockin_api.operations import service as ops
from lockin_api.operations.contracts import (
    OperationContract,
    OperationsError,
    StrictPayload,
)


class SubjectCommand(StrictPayload):
    request_fingerprint: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


OPERATIONS = (
    OperationContract("campus.subject.create", SubjectCommand),
    OperationContract("campus.subject.revise", SubjectCommand),
)


@contextmanager
def _actor(session: Session, actor: ActorContext) -> Iterator[None]:
    try:
        with command(session):
            require_current_actor(session, actor)
            yield
    except AuthorizationError:
        raise CampusError("actor_unavailable") from None
    except OperationsError as error:
        raise CampusError(str(error)) from None


def _append(
    session: Session,
    actor: ActorContext,
    owner: Owner,
    subject: SubjectInput,
    operation: str,
    key: str,
    *,
    lineage_id: UUID | None = None,
    expected_version: int = 0,
) -> SubjectVersion:
    target = lineage_id or owner.institution_id or actor.user_id
    started = ops.begin_idempotent_operation(
        session,
        actor.user_id,
        operation,
        key,
        SubjectCommand(
            schema_version=1,
            operation_id=target,
            request_fingerprint=fingerprint(
                {
                    "subject": subject.model_dump(mode="json"),
                    "expected_version": expected_version,
                }
            ),
        ),
        user_id=actor.user_id,
        catalogue=OPERATIONS,
    )
    if started.replay:
        assert started.result_ref is not None
        return curriculum.read_versions(session, actor.user_id, (started.result_ref,))[
            0
        ]
    record = curriculum.insert_version(
        session,
        owner,
        subject,
        lineage_id=lineage_id,
        expected_version=expected_version,
    )
    ops.complete_idempotent_operation(session, started, record.id)
    return record


def create_subject(
    session: Session,
    actor: ActorContext,
    subject: SubjectInput,
    *,
    key: str,
    institution_id: UUID | None = None,
) -> SubjectVersion:
    """Create version 1, owned by the student or by a coordinated institution."""
    subject = curriculum.validated(subject)
    with _actor(session, actor):
        if institution_id is None:
            if Role.STUDENT not in actor.roles:
                raise CampusError("student_required")
            owner = Owner(actor.user_id, None)
        else:
            curriculum.authorize_coordinator(session, actor.user_id, institution_id)
            owner = Owner(None, institution_id)
        return _append(session, actor, owner, subject, "campus.subject.create", key)


def revise_subject(
    session: Session,
    actor: ActorContext,
    lineage_id: UUID,
    subject: SubjectInput,
    *,
    expected_version: int,
    key: str,
) -> SubjectVersion:
    """Append the next version of the same subject; earlier versions are untouched."""
    subject = curriculum.validated(subject)
    with _actor(session, actor):
        owner = curriculum.lineage_owner(session, lineage_id)
        if owner.institution_id is not None:
            try:
                curriculum.authorize_coordinator(
                    session, actor.user_id, owner.institution_id
                )
            except CampusError as error:
                if error.code == "coordinator_required":
                    raise CampusError("subject_unavailable") from None
                raise
        elif owner.user_id != actor.user_id or Role.STUDENT not in actor.roles:
            raise CampusError("subject_unavailable")
        return _append(
            session,
            actor,
            owner,
            subject,
            "campus.subject.revise",
            key,
            lineage_id=lineage_id,
            expected_version=expected_version,
        )


def get_subject(
    session: Session, actor: ActorContext, version_id: UUID
) -> SubjectVersion:
    with _actor(session, actor):
        return curriculum.read_versions(session, actor.user_id, (version_id,))[0]


def list_subjects(
    session: Session,
    actor: ActorContext,
    *,
    institution_id: UUID | None = None,
    cursor: UUID | None = None,
    limit: int = curriculum.DEFAULT_PAGE_LIMIT,
) -> curriculum.SubjectPage:
    with _actor(session, actor):
        return curriculum.current_versions(
            session,
            actor.user_id,
            institution_id=institution_id,
            cursor=cursor,
            limit=limit,
        )


def list_subject_versions(
    session: Session,
    actor: ActorContext,
    lineage_id: UUID,
    *,
    after_version: int = 0,
    limit: int = curriculum.DEFAULT_PAGE_LIMIT,
) -> tuple[SubjectVersion, ...]:
    with _actor(session, actor):
        return curriculum.version_history(
            session,
            actor.user_id,
            lineage_id,
            after_version=after_version,
            limit=limit,
        )
