"""FR-27 private, selected, synthetic repository and activity snapshots."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from lockin_api.integrations.contracts import GithubSnapshot, canonical, validate_fact
from lockin_api.projects import portfolio_service as portfolio
from lockin_api.projects.portfolio_contracts import (
    PortfolioArtifactRecord,
    PortfolioError,
)
from lockin_api.projects.portfolio_models import PortfolioArtifact


def insert_snapshot(
    session: Session,
    user: UUID,
    snapshot: GithubSnapshot,
    *,
    title: str,
    description: str,
    command_id: UUID,
    command_fingerprint: str,
) -> PortfolioArtifactRecord:
    source = validate_fact(GithubSnapshot, snapshot)
    return portfolio.insert_artifact(
        session,
        user_id=user,
        title=title,
        description=description,
        evidence_id=None,
        project_artifact_id=None,
        project_enrollment_id=None,
        pinned_content_version_id=None,
        pinned_content_fingerprint=None,
        provenance="external_metadata",
        verification_basis="synthetic_github_observation",
        visibility="private",
        publication_intent="private",
        command_id=command_id,
        command_fingerprint=command_fingerprint,
        github_snapshot=source.model_dump(mode="json"),
    )


def selected_snapshots(
    session: Session, user: UUID, ids: tuple[UUID, ...]
) -> tuple[GithubSnapshot, ...]:
    rows = session.execute(
        select(PortfolioArtifact.id, PortfolioArtifact.github_snapshot).where(
            PortfolioArtifact.user_id == user,
            PortfolioArtifact.id.in_(ids),
            PortfolioArtifact.state == "active",
            PortfolioArtifact.github_snapshot.is_not(None),
        )
    )
    found = {
        key: GithubSnapshot.model_validate_json(canonical(data)) for key, data in rows
    }
    if len(found) != len(ids):
        raise PortfolioError("github_artifact_unavailable")
    return tuple(found[i] for i in ids)
