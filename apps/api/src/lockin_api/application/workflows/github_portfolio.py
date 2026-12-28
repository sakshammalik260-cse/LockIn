"""FR-20/23/27: explicit private portfolio selection and synthetic preview."""

from dataclasses import asdict
from uuid import UUID

from lockin_api.application.workflows import github, portfolio_resume, student_learning
from lockin_api.career.github_preview import GithubPreviewItem
from lockin_api.consent.policy import DISABLED_CATALOGUE, PolicyCatalogue
from lockin_api.integrations import service as store
from lockin_api.integrations.contracts import Access, canonical, fingerprint
from lockin_api.operations import service as ops
from lockin_api.projects import github as projects
from lockin_api.projects import portfolio_service as portfolio
from lockin_api.projects.portfolio_contracts import (
    PortfolioArtifactRecord,
    PortfolioError,
    require_uuid,
)


def create_snapshot(
    scope: student_learning.StudentScope,
    *,
    repository_link_id: UUID,
    activity_id: UUID | None = None,
    access: Access,
    title: str,
    description: str,
    command_id: UUID,
    key: str,
    catalogue: PolicyCatalogue = DISABLED_CATALOGUE,
) -> PortfolioArtifactRecord:
    session = student_learning._require(scope)
    user = scope.actor.user_id
    require_uuid(repository_link_id)
    require_uuid(command_id)
    if activity_id is not None:
        require_uuid(activity_id)
    digest = fingerprint(
        {
            "action": "github_snapshot",
            "repository": str(repository_link_id),
            "activity": str(activity_id) if activity_id else None,
            "command": str(command_id),
            "title": title,
            "description": description,
        }
    )
    with portfolio.command(session):
        operation = portfolio_resume._begin(
            session,
            user,
            "portfolio.artifact.create",
            key,
            command_id,
            "create_artifact",
            digest,
        )
        parent = github._bound(session, user, catalogue)
        (snapshot,) = store.snapshots(
            session, parent, ((repository_link_id, activity_id),), (access,)
        )
        prior = portfolio.find_artifact_by_command(session, user, command_id)
        if prior:
            if (
                prior.command_fingerprint != digest
                or operation.replay
                and operation.result_ref != prior.id
            ):
                raise PortfolioError("command_id_conflict")
            if not operation.replay:
                ops.complete_idempotent_operation(session, operation, prior.id)
            return prior
        if operation.replay:
            raise PortfolioError("command_id_conflict")
        result = projects.insert_snapshot(
            session,
            user,
            snapshot,
            title=title,
            description=description,
            command_id=command_id,
            command_fingerprint=digest,
        )
        portfolio_resume._emit_event(
            session,
            user,
            "portfolio.artifact.created",
            operation.operation_token,
            result.id,
        )
        ops.complete_idempotent_operation(session, operation, result.id)
        return result


def preview(
    scope: student_learning.StudentScope,
    *,
    artifact_ids: tuple[UUID, ...],
    access: tuple[Access, ...],
    catalogue: PolicyCatalogue = DISABLED_CATALOGUE,
) -> tuple[GithubPreviewItem, ...]:
    session = student_learning._require(scope)
    user = scope.actor.user_id
    if (
        type(artifact_ids) is not tuple
        or not 1 <= len(artifact_ids) <= 64
        or len(set(map(require_uuid, artifact_ids))) != len(artifact_ids)
    ):
        raise PortfolioError("github_selection_invalid")
    if type(access) is not tuple or len(access) > 64:
        raise PortfolioError("github_selection_invalid")
    with portfolio.command(session):
        parent = github._bound(session, user, catalogue)
        pins = projects.selected_snapshots(session, user, artifact_ids)
        targets = [
            (p.repository_link_id, p.activity.id if p.activity else None) for p in pins
        ]
        if pins != store.snapshots(session, parent, targets, access):
            raise PortfolioError("github_source_stale")
        items = []
        for artifact_id, pin in zip(artifact_ids, pins, strict=True):
            item = pin.activity
            subject = pin.provider_account_id
            items.append(
                GithubPreviewItem(
                    artifact_id,
                    pin.repository.name,
                    pin.repository.languages,
                    pin.repository.owner_account_id == subject,
                    item.provider_activity_id if item else None,
                    bool(item and item.author_account_id == subject),
                    bool(item and item.committer_account_id == subject),
                    bool(item and item.submitter_account_id == subject),
                    bool(item and item.state == "merged"),
                )
            )
        if (
            len(
                canonical(
                    [{**asdict(i), "artifact_id": str(i.artifact_id)} for i in items]
                )
            )
            > 131072
        ):
            raise PortfolioError("github_preview_limit")
        return tuple(items)
