"""FR-23/FR-27: synthetic caller-owned portfolio and resume workflows.

Trusted internal orchestration only. Composes projects-owned portfolio_artifacts/
share_links and career-owned resume_drafts with atomic schema-1 SyntheticEvent
outbox persistence under approved P1-P10 contracts without modifying
0013/0015/0016/0018. No public routes, PDF/DOCX export, GitHub integration,
LLM calls or production runtime grants exist.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from lockin_api.application.workflows import student_learning as learning
from lockin_api.application.workflows.career_switching import _observations
from lockin_api.career import resume_builder
from lockin_api.career import resume_service as resume_store
from lockin_api.career import service as career
from lockin_api.career.resume_contracts import (
    DEFAULT_PAGE_LIMIT,
    MAX_PROJECT_ENTRIES,
    ResumeDraftRecord,
    ResumeError,
    ResumeJsonExport,
    ResumeState,
    SkillEvidenceStatus,
    StudentResumeSections,
)
from lockin_api.career.resume_contracts import (
    canonical_fingerprint as resume_fingerprint,
)
from lockin_api.career.resume_contracts import (
    require_uuid as require_resume_uuid,
)
from lockin_api.catalog.content_payloads import ContentError
from lockin_api.catalog.models import CareerRole, ContentSkill, RoleVersion, Skill
from lockin_api.catalog.roadmap import build_roadmap
from lockin_api.catalog.roadmap_contracts import RoadmapError
from lockin_api.consent import service as consent_service
from lockin_api.consent.policy import DISABLED_CATALOGUE, PolicyCatalogue
from lockin_api.identity.models import Profile
from lockin_api.intelligence import service as mastery
from lockin_api.intelligence.contracts import MasteryError
from lockin_api.intelligence.models import EvidenceEvent
from lockin_api.learning.models import LessonProgress
from lockin_api.learning.progress_contracts import LearningError
from lockin_api.operations import service as ops
from lockin_api.operations.contracts import (
    OperationContract,
    OperationsError,
    StrictPayload,
    SyntheticEvent,
)
from lockin_api.projects import portfolio_service as portfolio_store
from lockin_api.projects import service as project_store
from lockin_api.projects.contracts import derive_milestone_progress
from lockin_api.projects.models import ProjectArtifact, ProjectEnrollment
from lockin_api.projects.portfolio_contracts import (
    MAX_SHARE_TTL_SECONDS,
    MIN_SHARE_TTL_SECONDS,
    ArtifactState,
    PortfolioArtifactRecord,
    PortfolioError,
    PublicationIntent,
    ShareLinkCreateResult,
    ShareLinkRecord,
    Visibility,
    VisibilityEligibility,
    canonical_fingerprint,
    derive_provenance,
    generate_share_token,
    hash_share_token,
    require_uuid,
)


class PortfolioResumeCommand(StrictPayload):
    action: Literal[
        "create_artifact",
        "update_artifact",
        "archive_artifact",
        "create_share",
        "revoke_share",
        "create_resume",
        "update_resume",
        "finalize_resume",
    ]
    request_fingerprint: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


WORKFLOW_OPERATIONS = (
    OperationContract("portfolio.artifact.create", PortfolioResumeCommand),
    OperationContract("portfolio.artifact.update", PortfolioResumeCommand),
    OperationContract("portfolio.artifact.archive", PortfolioResumeCommand),
    OperationContract("portfolio.share.create", PortfolioResumeCommand),
    OperationContract("portfolio.share.revoke", PortfolioResumeCommand),
    OperationContract("resume.draft.create", PortfolioResumeCommand),
    OperationContract("resume.draft.update", PortfolioResumeCommand),
    OperationContract("resume.draft.finalize", PortfolioResumeCommand),
)


def _begin(
    session: Session,
    user_id: UUID,
    operation: str,
    key: str,
    subject: UUID,
    action: Literal[
        "create_artifact",
        "update_artifact",
        "archive_artifact",
        "create_share",
        "revoke_share",
        "create_resume",
        "update_resume",
        "finalize_resume",
    ],
    cmd_fp: str,
):
    return ops.begin_idempotent_operation(
        session,
        user_id,
        operation,
        key,
        PortfolioResumeCommand(
            schema_version=1,
            operation_id=subject,
            action=action,
            request_fingerprint=cmd_fp,
        ),
        user_id=user_id,
        catalogue=WORKFLOW_OPERATIONS,
    )


def _emit_event(
    session: Session,
    user_id: UUID,
    event_type: str,
    operation_id: UUID,
    aggregate_id: UUID,
    *,
    outcome: Literal["succeeded", "cancelled"] = "succeeded",
) -> None:
    ops.append_outbox_event(
        session,
        event_type,
        SyntheticEvent(
            schema_version=1,
            operation_id=operation_id,
            outcome=outcome,
        ),
        user_id=user_id,
        aggregate_id=aggregate_id,
    )


def create_portfolio_artifact(
    scope: learning.StudentScope,
    *,
    title: str,
    description: str,
    command_id: UUID,
    key: str,
    evidence_id: UUID | None = None,
    project_artifact_id: UUID | None = None,
    project_enrollment_id: UUID | None = None,
    visibility: Visibility = "private",
    publication_intent: PublicationIntent = "private",
) -> PortfolioArtifactRecord:
    """Create owned portfolio artifact with server-derived provenance only."""
    session = learning._require(scope)
    user = scope.actor.user_id
    require_uuid(command_id)
    if evidence_id is not None:
        require_uuid(evidence_id)
    if project_artifact_id is not None:
        require_uuid(project_artifact_id)
    if project_enrollment_id is not None:
        require_uuid(project_enrollment_id)
    cmd_fp = canonical_fingerprint(
        {
            "action": "create_artifact",
            "command_id": str(command_id),
            "title": title,
            "description": description,
            "evidence_id": str(evidence_id) if evidence_id else None,
            "project_artifact_id": (
                str(project_artifact_id) if project_artifact_id else None
            ),
            "project_enrollment_id": (
                str(project_enrollment_id) if project_enrollment_id else None
            ),
            "visibility": visibility,
            "publication_intent": publication_intent,
        }
    )
    try:
        with portfolio_store.command(session):
            operation = _begin(
                session,
                user,
                "portfolio.artifact.create",
                key,
                command_id,
                "create_artifact",
                cmd_fp,
            )
            if operation.replay:
                assert operation.result_ref is not None
                existing = portfolio_store.load_artifact(
                    session, user, operation.result_ref
                )
                return PortfolioArtifactRecord(
                    **{
                        **{
                            f: getattr(existing, f)
                            for f in existing.__dataclass_fields__
                        },
                        "replayed": True,
                    }
                )
            permanent = portfolio_store.find_artifact_by_command(
                session, user, command_id
            )
            if permanent is not None:
                if permanent.command_fingerprint != cmd_fp:
                    raise PortfolioError("command_id_conflict")
                ops.complete_idempotent_operation(session, operation, permanent.id)
                return permanent

            if evidence_id is not None and (
                project_artifact_id is not None or project_enrollment_id is not None
            ):
                raise PortfolioError("source_disjoint_violation")

            pinned_vid: UUID | None = None
            pinned_fp: str | None = None
            actual_enr_id = project_enrollment_id
            pa_review_state: str | None = None

            if evidence_id is not None:
                ev = session.scalar(
                    select(EvidenceEvent).where(EvidenceEvent.id == evidence_id)
                )
                if ev is None or ev.user_id != user:
                    raise PortfolioError("source_owner_mismatch")
                pinned_vid = ev.content_version_id
                pinned_fp = str(ev.provenance["content_fingerprint"])
            elif project_artifact_id is not None:
                pa = session.scalar(
                    select(ProjectArtifact).where(
                        ProjectArtifact.id == project_artifact_id
                    )
                )
                if pa is None or pa.user_id != user:
                    raise PortfolioError("source_owner_mismatch")
                if actual_enr_id is not None and actual_enr_id != pa.enrollment_id:
                    raise PortfolioError("source_owner_mismatch")
                actual_enr_id = pa.enrollment_id
                pinned_vid = pa.version_id
                pinned_fp = pa.content_fingerprint
                pa_review_state = pa.review_state
            elif project_enrollment_id is not None:
                pe = session.scalar(
                    select(ProjectEnrollment).where(
                        ProjectEnrollment.id == project_enrollment_id
                    )
                )
                if pe is None or pe.user_id != user:
                    raise PortfolioError("source_owner_mismatch")
                pinned_vid = pe.version_id
                pinned_fp = pe.content_fingerprint

            provenance, verification_basis = derive_provenance(
                has_evidence=evidence_id is not None,
                project_artifact_review_state=pa_review_state,
                has_project_enrollment=actual_enr_id is not None,
            )
            record = portfolio_store.insert_artifact(
                session,
                user_id=user,
                title=title,
                description=description,
                evidence_id=evidence_id,
                project_artifact_id=project_artifact_id,
                project_enrollment_id=actual_enr_id,
                pinned_content_version_id=pinned_vid,
                pinned_content_fingerprint=pinned_fp,
                provenance=provenance,
                verification_basis=verification_basis,
                visibility=visibility,
                publication_intent=publication_intent,
                command_id=command_id,
                command_fingerprint=cmd_fp,
            )
            _emit_event(
                session,
                user,
                "portfolio.artifact.created",
                operation.operation_token,
                record.id,
            )
            ops.complete_idempotent_operation(session, operation, record.id)
            return record
    except PortfolioError:
        raise
    except OperationsError as err:
        raise PortfolioError(str(err)) from None


def update_portfolio_artifact(
    scope: learning.StudentScope,
    *,
    artifact_id: UUID,
    expected_revision: int,
    key: str,
    title: str | None = None,
    description: str | None = None,
    visibility: Visibility | None = None,
    publication_intent: PublicationIntent | None = None,
) -> PortfolioArtifactRecord:
    session = learning._require(scope)
    user = scope.actor.user_id
    require_uuid(artifact_id)
    cmd_fp = canonical_fingerprint(
        {
            "action": "update_artifact",
            "artifact_id": str(artifact_id),
            "expected_revision": expected_revision,
            "title": title,
            "description": description,
            "visibility": visibility,
            "publication_intent": publication_intent,
        }
    )
    try:
        with portfolio_store.command(session):
            operation = _begin(
                session,
                user,
                "portfolio.artifact.update",
                key,
                artifact_id,
                "update_artifact",
                cmd_fp,
            )
            if operation.replay:
                assert operation.result_ref is not None
                existing = portfolio_store.load_artifact(
                    session, user, operation.result_ref
                )
                return PortfolioArtifactRecord(
                    **{
                        **{
                            f: getattr(existing, f)
                            for f in existing.__dataclass_fields__
                        },
                        "replayed": True,
                    }
                )
            record = portfolio_store.update_artifact(
                session,
                user_id=user,
                artifact_id=artifact_id,
                expected_revision=expected_revision,
                title=title,
                description=description,
                visibility=visibility,
                publication_intent=publication_intent,
            )
            _emit_event(
                session,
                user,
                "portfolio.artifact.updated",
                operation.operation_token,
                record.id,
            )
            ops.complete_idempotent_operation(session, operation, record.id)
            return record
    except PortfolioError:
        raise
    except OperationsError as err:
        raise PortfolioError(str(err)) from None


def archive_portfolio_artifact(
    scope: learning.StudentScope,
    *,
    artifact_id: UUID,
    expected_revision: int,
    key: str,
) -> PortfolioArtifactRecord:
    session = learning._require(scope)
    user = scope.actor.user_id
    require_uuid(artifact_id)
    cmd_fp = canonical_fingerprint(
        {
            "action": "archive_artifact",
            "artifact_id": str(artifact_id),
            "expected_revision": expected_revision,
        }
    )
    try:
        with portfolio_store.command(session):
            operation = _begin(
                session,
                user,
                "portfolio.artifact.archive",
                key,
                artifact_id,
                "archive_artifact",
                cmd_fp,
            )
            if operation.replay:
                assert operation.result_ref is not None
                existing = portfolio_store.load_artifact(
                    session, user, operation.result_ref
                )
                return PortfolioArtifactRecord(
                    **{
                        **{
                            f: getattr(existing, f)
                            for f in existing.__dataclass_fields__
                        },
                        "replayed": True,
                    }
                )
            record = portfolio_store.archive_artifact(
                session,
                user_id=user,
                artifact_id=artifact_id,
                expected_revision=expected_revision,
            )
            _emit_event(
                session,
                user,
                "portfolio.artifact.archived",
                operation.operation_token,
                record.id,
            )
            ops.complete_idempotent_operation(session, operation, record.id)
            return record
    except PortfolioError:
        raise
    except OperationsError as err:
        raise PortfolioError(str(err)) from None


def list_portfolio_artifacts(
    scope: learning.StudentScope,
    *,
    state: ArtifactState | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
    cursor: tuple[datetime, UUID] | None = None,
) -> tuple[tuple[PortfolioArtifactRecord, ...], tuple[datetime, UUID] | None]:
    return portfolio_store.list_artifacts(
        learning._require(scope),
        scope.actor.user_id,
        state=state,
        limit=limit,
        cursor=cursor,
    )


def get_portfolio_artifact(
    scope: learning.StudentScope, *, artifact_id: UUID
) -> PortfolioArtifactRecord:
    return portfolio_store.load_artifact(
        learning._require(scope), scope.actor.user_id, artifact_id
    )


def create_share_link(
    scope: learning.StudentScope,
    *,
    artifact_id: UUID,
    ttl_seconds: int,
    command_id: UUID,
    key: str,
    catalogue: PolicyCatalogue = DISABLED_CATALOGUE,
) -> ShareLinkCreateResult:
    """Create consent-gated hash-only share link; never regenerates token on replay."""
    session = learning._require(scope)
    user = scope.actor.user_id
    require_uuid(artifact_id)
    require_uuid(command_id)
    if (
        type(ttl_seconds) is not int
        or not MIN_SHARE_TTL_SECONDS <= ttl_seconds <= MAX_SHARE_TTL_SECONDS
    ):
        raise PortfolioError("share_link_ttl_invalid")
    cmd_fp = canonical_fingerprint(
        {
            "action": "create_share",
            "command_id": str(command_id),
            "artifact_id": str(artifact_id),
            "ttl_seconds": ttl_seconds,
        }
    )
    try:
        with portfolio_store.command(session):
            operation = _begin(
                session,
                user,
                "portfolio.share.create",
                key,
                command_id,
                "create_share",
                cmd_fp,
            )
            if operation.replay:
                assert operation.result_ref is not None
                existing = next(
                    (
                        r
                        for r in portfolio_store.list_share_links(
                            session, user, artifact_id
                        )
                        if r.id == operation.result_ref
                    ),
                    None,
                )
                if existing is None:
                    raise PortfolioError("share_link_not_found")
                return ShareLinkCreateResult(
                    link=existing,
                    raw_token=None,
                    replayed=True,
                    token_recoverable=False,
                )
            permanent = portfolio_store.find_share_by_command(session, user, command_id)
            if permanent is not None:
                if permanent.command_fingerprint != cmd_fp:
                    raise PortfolioError("command_id_conflict")
                ops.complete_idempotent_operation(session, operation, permanent.id)
                return ShareLinkCreateResult(
                    link=permanent,
                    raw_token=None,
                    replayed=True,
                    token_recoverable=False,
                )

            if portfolio_store.load_artifact(session, user, artifact_id).github_linked:
                raise PortfolioError("artifact_not_share_eligible")
            effective = consent_service.evaluate_effective(
                session, user, "public_portfolio", catalogue=catalogue
            )
            if not effective.effective or effective.latest is None:
                raise PortfolioError("public_portfolio_consent_required")

            raw_token, token_hash = generate_share_token()
            record = portfolio_store.insert_share_link(
                session,
                artifact_id=artifact_id,
                user_id=user,
                token_hash=token_hash,
                consent_event_id=effective.latest.id,
                consent_revision=effective.latest.revision,
                consent_policy_version=effective.latest.policy_version,
                ttl_seconds=ttl_seconds,
                command_id=command_id,
                command_fingerprint=cmd_fp,
            )
            _emit_event(
                session,
                user,
                "portfolio.share.created",
                operation.operation_token,
                record.id,
            )
            ops.complete_idempotent_operation(session, operation, record.id)
            return ShareLinkCreateResult(
                link=record,
                raw_token=raw_token,
                replayed=False,
                token_recoverable=True,
            )
    except PortfolioError:
        raise
    except OperationsError as err:
        raise PortfolioError(str(err)) from None


def revoke_share_link(
    scope: learning.StudentScope, *, share_id: UUID, key: str
) -> ShareLinkRecord:
    session = learning._require(scope)
    user = scope.actor.user_id
    require_uuid(share_id)
    cmd_fp = canonical_fingerprint(
        {"action": "revoke_share", "share_id": str(share_id)}
    )
    try:
        with portfolio_store.command(session):
            operation = _begin(
                session,
                user,
                "portfolio.share.revoke",
                key,
                share_id,
                "revoke_share",
                cmd_fp,
            )
            if operation.replay:
                row = session.scalar(
                    select(portfolio_store.ShareLink).where(
                        portfolio_store.ShareLink.id == share_id,
                        portfolio_store.ShareLink.user_id == user,
                    )
                )
                if row is None:
                    raise PortfolioError("share_link_not_found")
                return portfolio_store._share_record(row)
            revoked = portfolio_store.revoke_share_link(
                session, user_id=user, share_id=share_id
            )
            _emit_event(
                session,
                user,
                "portfolio.share.revoked",
                operation.operation_token,
                revoked.id,
                outcome="cancelled",
            )
            ops.complete_idempotent_operation(session, operation, revoked.id)
            return revoked
    except PortfolioError:
        raise
    except OperationsError as err:
        raise PortfolioError(str(err)) from None


def evaluate_share_eligibility(
    session: Session,
    *,
    raw_token: str,
    catalogue: PolicyCatalogue = DISABLED_CATALOGUE,
) -> VisibilityEligibility:
    """Internal read-only P5 eligibility check; never exposes public URLs."""
    token_hash = hash_share_token(raw_token)
    link = portfolio_store.load_share_link_by_hash(session, token_hash)
    if link is None:
        raise PortfolioError("share_link_not_found")
    artifact = portfolio_store.load_artifact(session, link.user_id, link.artifact_id)
    account_status = session.scalar(
        text("SELECT status FROM lockin.app_users WHERE id = :id"),
        {"id": link.user_id},
    )
    now = session.scalar(select(func.clock_timestamp()))
    assert isinstance(now, datetime)
    consent = consent_service.evaluate_effective(
        session, link.user_id, "public_portfolio", catalogue=catalogue
    )
    consent_matches = (
        consent.effective
        and consent.latest is not None
        and consent.latest.id == link.consent_event_id
        and consent.latest.revision == link.consent_revision
        and consent.latest.policy_version == link.consent_policy_version
    )
    if account_status != "active":
        eligible, reason = False, "account_ineligible"
    elif artifact.state != "active":
        eligible, reason = False, "artifact_archived"
    elif artifact.visibility != "shared":
        eligible, reason = False, "artifact_private"
    elif artifact.publication_intent != "share_requested":
        eligible, reason = False, "publication_intent_absent"
    elif link.revoked_at is not None:
        eligible, reason = False, "share_link_revoked"
    elif link.expires_at <= now:
        eligible, reason = False, "share_link_expired"
    elif artifact.github_linked:
        eligible, reason = False, "github_private"
    elif not consent.effective:
        eligible, reason = False, f"consent_{consent.reason}"
    elif not consent_matches:
        eligible, reason = False, "consent_binding_superseded"
    else:
        eligible, reason = True, "eligible_internal_only"
    return VisibilityEligibility(
        artifact_id=artifact.id,
        visibility=artifact.visibility,
        publication_intent=artifact.publication_intent,
        consent_effective=consent.effective,
        consent_reason=consent.reason,
        effective_publication_eligible=eligible,
        eligibility_reason=reason,
    )


def _gather_resume_inputs(
    scope: learning.StudentScope,
    *,
    sections: StudentResumeSections,
    role_version_id: UUID | None,
    graph_version_id: UUID | None,
    model_id: UUID | None,
    career_enrollment_id: UUID | None,
    selected_optional_skill_ids: tuple[UUID, ...],
    project_enrollment_ids: tuple[UUID, ...] | None,
) -> tuple[
    resume_builder.ResumeGenerationInputs, UUID | None, UUID | None, UUID | None
]:
    session = learning._require(scope)
    user = scope.actor.user_id

    profile = session.scalar(select(Profile).where(Profile.user_id == user))
    if profile is None:
        raise ResumeError("profile_missing")

    # Resolve optional career context & role targets without inventing skills.
    mandatory_ids: set[UUID] = set()
    optional_ids: set[UUID] = set()
    role_weights: dict[UUID, Decimal] = {}
    role_targets: dict[UUID, Decimal] = {}
    role_required: dict[UUID, bool] = {}
    role_title: str | None = None
    actual_role_id: UUID | None = role_version_id
    actual_graph_id: UUID | None = graph_version_id
    actual_model_id: UUID | None = model_id
    model_version: str | None = None

    if career_enrollment_id is not None:
        ce = career._owned(session, user, career_enrollment_id, snapshot=True)
        roadmap = build_roadmap(career._stored_inputs(ce))
        actual_role_id = ce.role_version_id
        actual_graph_id = ce.graph_version_id
        role_row = session.execute(
            select(CareerRole.title)
            .join(RoleVersion, RoleVersion.role_id == CareerRole.id)
            .where(RoleVersion.id == actual_role_id)
        ).one_or_none()
        role_title = role_row[0] if role_row else None
        for sk in roadmap.skills:
            sid = sk.requirement.skill_id
            role_weights[sid] = sk.requirement.weight
            role_targets[sid] = sk.requirement.target
            role_required[sid] = sk.requirement.is_required
            (mandatory_ids if sk.requirement.is_required else optional_ids).add(sid)
    elif role_version_id is not None:
        capture = scope._capture
        if (
            capture is None
            or capture.role.version.id != role_version_id
            or (
                graph_version_id is not None
                and capture.role.version.graph_id != graph_version_id
            )
            or tuple(sorted(capture.selected_optional_skill_ids))
            != tuple(sorted(set(selected_optional_skill_ids)))
        ):
            raise ResumeError("context_mismatch")
        roadmap = build_roadmap(
            learning._fresh_capture(scope, unavailable_code="target_unavailable")
        )
        actual_role_id = capture.role.version.id
        actual_graph_id = capture.role.version.graph_id
        role_title = capture.role.version.role.title
        for sk in roadmap.skills:
            sid = sk.requirement.skill_id
            role_weights[sid] = sk.requirement.weight
            role_targets[sid] = sk.requirement.target
            role_required[sid] = sk.requirement.is_required
            (mandatory_ids if sk.requirement.is_required else optional_ids).add(sid)
    elif graph_version_id is not None:
        raise ResumeError("context_mismatch")

    # Collect student's owned project enrollments and portfolio artifacts.
    pe_stmt = select(ProjectEnrollment).where(ProjectEnrollment.user_id == user)
    if project_enrollment_ids is not None:
        unique_project_ids = set(project_enrollment_ids)
        if len(unique_project_ids) > MAX_PROJECT_ENTRIES:
            raise ResumeError("project_section_limit")
        if not unique_project_ids:
            pe_rows: list[ProjectEnrollment] = []
        else:
            pe_rows = list(
                session.scalars(
                    pe_stmt.where(ProjectEnrollment.id.in_(unique_project_ids))
                ).all()
            )
            if len(pe_rows) != len(unique_project_ids):
                raise ResumeError("project_not_found")
    else:
        pe_rows = list(
            session.scalars(
                pe_stmt.order_by(
                    ProjectEnrollment.created_at, ProjectEnrollment.id
                ).limit(MAX_PROJECT_ENTRIES + 1)
            ).all()
        )
        if len(pe_rows) > MAX_PROJECT_ENTRIES:
            raise ResumeError("project_selection_required")

    all_portfolio = portfolio_store.all_user_artifacts(
        session, user, include_archived=False, include_github=False
    )
    portfolio_by_id = {row.id: row for row in all_portfolio}
    portfolio_by_enrollment: dict[UUID, list[PortfolioArtifactRecord]] = {}
    for art in all_portfolio:
        if art.project_enrollment_id is not None:
            portfolio_by_enrollment.setdefault(art.project_enrollment_id, []).append(
                art
            )

    # Batch-load project titles, payloads, skills and artifacts (zero N+1).
    proj_facts: list[resume_builder.ProjectFactInput] = []
    project_skill_sources: dict[UUID, set[UUID]] = {}
    if pe_rows:
        version_ids = sorted({r.version_id for r in pe_rows})
        enr_ids = [r.id for r in pe_rows]
        meta_by_ver = {
            vid: project_store.load_project_content_meta(session, vid)
            for vid in version_ids
        }
        cs_rows = session.execute(
            select(ContentSkill.content_version_id, ContentSkill.skill_id).where(
                ContentSkill.content_version_id.in_(version_ids)
            )
        ).all()
        cs_map: dict[UUID, list[UUID]] = {}
        for vid, sid in cs_rows:
            cs_map.setdefault(vid, []).append(sid)
        pa_rows = session.scalars(
            select(ProjectArtifact)
            .where(
                ProjectArtifact.user_id == user,
                ProjectArtifact.enrollment_id.in_(enr_ids),
            )
            .order_by(ProjectArtifact.submitted_at, ProjectArtifact.id)
        ).all()
        pa_by_enr: dict[UUID, list[ProjectArtifact]] = {}
        for pa in pa_rows:
            pa_by_enr.setdefault(pa.enrollment_id, []).append(pa)

        for pe in pe_rows:
            title, payload, _, _ = meta_by_ver[pe.version_id]
            art_records = tuple(
                project_store._artifact_record(pa) for pa in pa_by_enr.get(pe.id, ())
            )
            summary = derive_milestone_progress(
                tuple((m.code, m.outcome) for m in payload.milestones), art_records
            )
            linked = portfolio_by_enrollment.get(pe.id, [])
            primary_art = linked[0] if linked else None
            latest_pa = art_records[-1] if art_records else None
            rubric_basis = (
                "synthetic_rubric_approved"
                if summary.approved_count > 0
                else (
                    "synthetic_rubric_pending_or_rejected"
                    if art_records
                    else "no_reviewed_artifacts"
                )
            )
            obj_skills = {sid for obj in payload.objectives for sid in obj.skill_ids}
            mapped = set(cs_map.get(pe.version_id, ()))
            assoc = tuple(sorted(obj_skills & mapped))
            for sid in assoc:
                project_skill_sources.setdefault(sid, set()).add(pe.id)
            proj_facts.append(
                resume_builder.ProjectFactInput(
                    enrollment_id=pe.id,
                    portfolio_artifact_id=primary_art.id if primary_art else None,
                    content_version_id=pe.version_id,
                    title=primary_art.title if primary_art else title,
                    project_state=pe.state,
                    total_milestones=summary.total_milestones,
                    approved_milestones=summary.approved_count,
                    pending_milestones=summary.pending_review_count,
                    rejected_milestones=summary.rejected_revision_required_count,
                    not_submitted_milestones=summary.not_submitted_count,
                    rubric_review_basis=rubric_basis,
                    associated_skill_ids=assoc,
                    student_summary=(
                        primary_art.description
                        if primary_art
                        else (latest_pa.deliverable_summary if latest_pa else None)
                    ),
                    external_url=latest_pa.external_url if latest_pa else None,
                    object_key=latest_pa.object_key if latest_pa else None,
                )
            )

    # Completed learning resources skill associations (never treated as mastery!).
    lp_vids = list(
        session.scalars(
            select(LessonProgress.version_id).where(
                LessonProgress.user_id == user, LessonProgress.status == "completed"
            )
        ).all()
    )
    learning_skill_sources: dict[UUID, set[UUID]] = {}
    if lp_vids:
        for vid, sid in session.execute(
            select(ContentSkill.content_version_id, ContentSkill.skill_id).where(
                ContentSkill.content_version_id.in_(lp_vids)
            )
        ).all():
            learning_skill_sources.setdefault(sid, set()).add(vid)

    # Evidence-backed skill observations (when model_id supplied).
    obs_map = {}
    if model_id is not None:
        all_query_skills = tuple(
            sorted(
                set(role_weights)
                | set(project_skill_sources)
                | set(learning_skill_sources)
            )
        )
        with mastery.command(session, user):
            model = mastery.get_model_version(session, model_id)
            model_version = model.version
            if all_query_skills:
                for obs in _observations(session, user, all_query_skills, model.id):
                    obs_map[obs.skill_id] = obs

    # Never add missing role skills merely because they appear in the target role.
    # Include only skills backed by observed/pending/excluded evidence, projects, or completed lessons.
    candidate_skill_ids = sorted(
        {
            sid
            for sid, obs_entry in obs_map.items()
            if obs_entry.status
            in {"observed", "pending_reconstruction", "excluded_only"}
        }
        | set(project_skill_sources)
        | set(learning_skill_sources)
    )
    skill_names = (
        dict(
            session.execute(
                select(Skill.id, Skill.title).where(Skill.id.in_(candidate_skill_ids))
            ).all()
        )
        if candidate_skill_ids
        else {}
    )
    skill_facts: list[resume_builder.SkillFactInput] = []
    for sid in candidate_skill_ids:
        skill_obs = obs_map.get(sid)
        sources: set[UUID] = set()
        indep_count = 0
        status: SkillEvidenceStatus
        if (
            skill_obs is not None
            and skill_obs.status == "observed"
            and skill_obs.probability is not None
        ):
            target = role_targets.get(sid)
            status = (
                "observed_meets_target"
                if target is not None and skill_obs.probability >= target
                else "observed_below_target"
            )
            indep_count = skill_obs.independent_count
            if skill_obs.last_evidence_id is not None:
                sources.add(skill_obs.last_evidence_id)
        elif skill_obs is not None and skill_obs.status == "pending_reconstruction":
            status = "pending_reconstruction"
            indep_count = skill_obs.independent_count
        elif skill_obs is not None and skill_obs.status == "excluded_only":
            status = "excluded_only"
        elif sid in project_skill_sources:
            status = "project_associated_only"
            sources.update(project_skill_sources[sid])
        elif sid in learning_skill_sources:
            status = "learning_resource_only"
            sources.update(learning_skill_sources[sid])
        elif sid in role_weights:
            # In target role with zero evidence -> strictly 'unknown', never mastered.
            status = "unknown"
        else:
            continue
        skill_facts.append(
            resume_builder.SkillFactInput(
                skill_id=sid,
                skill_name=skill_names.get(sid, str(sid)),
                is_required=role_required.get(sid),
                role_weight=role_weights.get(sid, Decimal(0)),
                evidence_status=status,
                independent_evidence_count=indep_count,
                source_ids=tuple(sorted(sources)),
            )
        )

    # Server-validate achievement provenance (never let caller forge provenance!).
    achievement_facts: list[resume_builder.AchievementFactInput] = []
    for entry in sections.achievements:
        if entry.portfolio_artifact_id is not None:
            art_id = require_resume_uuid(UUID(entry.portfolio_artifact_id))
            linked_art = portfolio_by_id.get(art_id)
            if linked_art is None or linked_art.provenance == "external_metadata":
                raise ResumeError("portfolio_artifact_not_found")
            achievement_facts.append(
                resume_builder.AchievementFactInput(
                    title=entry.title,
                    description=entry.description,
                    portfolio_artifact_id=linked_art.id,
                    provenance=linked_art.provenance,
                )
            )
        else:
            if entry.provenance != "self_reported":
                raise ResumeError("forged_provenance_rejected")
            achievement_facts.append(
                resume_builder.AchievementFactInput(
                    title=entry.title,
                    description=entry.description,
                    portfolio_artifact_id=None,
                    provenance="self_reported",
                )
            )

    return (
        resume_builder.ResumeGenerationInputs(
            display_name=profile.display_name,
            education_year=profile.education_year,
            contact_fields=sections.contact_fields,
            career_enrollment_id=career_enrollment_id,
            role_version_id=actual_role_id,
            role_title=role_title,
            graph_version_id=actual_graph_id,
            model_id=actual_model_id,
            model_version=model_version,
            mandatory_skill_ids=frozenset(mandatory_ids),
            optional_skill_ids=frozenset(optional_ids),
            education=sections.education,
            experience=sections.experience,
            certifications=sections.certifications,
            awards=sections.awards,
            achievements=tuple(achievement_facts),
            skills=tuple(skill_facts),
            projects=tuple(proj_facts),
        ),
        actual_role_id,
        actual_graph_id,
        actual_model_id,
    )


def create_resume_draft(
    scope: learning.StudentScope,
    *,
    title: str,
    command_id: UUID,
    key: str,
    lineage_id: UUID | None = None,
    sections: StudentResumeSections | None = None,
    role_version_id: UUID | None = None,
    graph_version_id: UUID | None = None,
    model_id: UUID | None = None,
    career_enrollment_id: UUID | None = None,
    selected_optional_skill_ids: tuple[UUID, ...] = (),
    project_enrollment_ids: tuple[UUID, ...] | None = None,
) -> ResumeDraftRecord:
    """Deterministically generate and persist a versioned factual resume draft."""
    session = learning._require(scope)
    user = scope.actor.user_id
    require_resume_uuid(command_id)
    if lineage_id is not None:
        require_resume_uuid(lineage_id)
    user_sections = sections or StudentResumeSections()
    cmd_fp = resume_fingerprint(
        {
            "action": "create_resume",
            "command_id": str(command_id),
            "lineage_id": str(lineage_id) if lineage_id else None,
            "title": title,
            "role_version_id": str(role_version_id) if role_version_id else None,
            "graph_version_id": str(graph_version_id) if graph_version_id else None,
            "model_id": str(model_id) if model_id else None,
            "career_enrollment_id": (
                str(career_enrollment_id) if career_enrollment_id else None
            ),
            "sections": user_sections.model_dump(mode="json"),
        }
    )
    try:
        with resume_store.command(session):
            operation = _begin(
                session,
                user,
                "resume.draft.create",
                key,
                command_id,
                "create_resume",
                cmd_fp,
            )
            if operation.replay:
                assert operation.result_ref is not None
                existing = resume_store.load_resume(session, user, operation.result_ref)
                return ResumeDraftRecord(
                    **{
                        **{
                            f: getattr(existing, f)
                            for f in existing.__dataclass_fields__
                        },
                        "replayed": True,
                    }
                )
            permanent = resume_store.find_by_command(session, user, command_id)
            if permanent is not None:
                if permanent.command_fingerprint != cmd_fp:
                    raise ResumeError("command_id_conflict")
                ops.complete_idempotent_operation(session, operation, permanent.id)
                return permanent

            gen_inputs, actual_role, actual_graph, actual_model = _gather_resume_inputs(
                scope,
                sections=user_sections,
                role_version_id=role_version_id,
                graph_version_id=graph_version_id,
                model_id=model_id,
                career_enrollment_id=career_enrollment_id,
                selected_optional_skill_ids=selected_optional_skill_ids,
                project_enrollment_ids=project_enrollment_ids,
            )
            body, _, _ = resume_builder.build_resume_body(gen_inputs)
            record = resume_store.insert_resume(
                session,
                user_id=user,
                lineage_id=lineage_id,
                title=title,
                role_version_id=actual_role,
                graph_version_id=actual_graph,
                model_id=actual_model,
                body=body,
                command_id=command_id,
                command_fingerprint=cmd_fp,
            )
            _emit_event(
                session,
                user,
                "resume.draft.created",
                operation.operation_token,
                record.id,
            )
            ops.complete_idempotent_operation(session, operation, record.id)
            return record
    except ResumeError:
        raise
    except (
        OperationsError,
        MasteryError,
        LearningError,
        RoadmapError,
        ContentError,
        career.CareerError,
    ) as err:
        raise ResumeError(str(err)) from None


def update_resume_draft(
    scope: learning.StudentScope,
    *,
    resume_id: UUID,
    expected_revision: int,
    title: str,
    sections: StudentResumeSections,
    key: str,
) -> ResumeDraftRecord:
    """Update only student-entered sections on an editable draft; preserve factual projections."""
    session = learning._require(scope)
    user = scope.actor.user_id
    require_resume_uuid(resume_id)
    cmd_fp = resume_fingerprint(
        {
            "action": "update_resume",
            "resume_id": str(resume_id),
            "expected_revision": expected_revision,
            "title": title,
            "sections": sections.model_dump(mode="json"),
        }
    )
    try:
        with resume_store.command(session):
            operation = _begin(
                session,
                user,
                "resume.draft.update",
                key,
                resume_id,
                "update_resume",
                cmd_fp,
            )
            if operation.replay:
                assert operation.result_ref is not None
                existing = resume_store.load_resume(session, user, operation.result_ref)
                return ResumeDraftRecord(
                    **{
                        **{
                            f: getattr(existing, f)
                            for f in existing.__dataclass_fields__
                        },
                        "replayed": True,
                    }
                )
            current = resume_store.load_resume(session, user, resume_id, lock=True)
            if current.state != "draft":
                raise ResumeError("resume_finalized")
            if current.revision != expected_revision:
                raise ResumeError("stale_revision")
            all_portfolio = {
                a.id: a
                for a in portfolio_store.all_user_artifacts(
                    session, user, include_archived=False, include_github=False
                )
            }
            validated_achievements: list[dict[str, object]] = []
            for entry in sections.achievements:
                if entry.portfolio_artifact_id is not None:
                    art_id = UUID(entry.portfolio_artifact_id)
                    linked = all_portfolio.get(art_id)
                    if linked is None:
                        raise ResumeError("portfolio_artifact_not_found")
                    prov = linked.provenance
                else:
                    if entry.provenance != "self_reported":
                        raise ResumeError("forged_provenance_rejected")
                    prov = "self_reported"
                validated_achievements.append(
                    {
                        "title": entry.title,
                        "description": entry.description,
                        "portfolio_artifact_id": entry.portfolio_artifact_id,
                        "provenance": prov,
                    }
                )
            updated_body = dict(current.body)
            raw_header = updated_body.get("header")
            if not isinstance(raw_header, dict):
                raise ResumeError("resume_body_invalid")
            header = dict(raw_header)
            header["contact_fields"] = dict(sorted(sections.contact_fields.items()))
            updated_body["header"] = header
            updated_body["education"] = [
                e.model_dump(mode="json") for e in sections.education
            ]
            updated_body["experience"] = [
                e.model_dump(mode="json") for e in sections.experience
            ]
            updated_body["certifications"] = [
                c.model_dump(mode="json") for c in sections.certifications
            ]
            updated_body["awards"] = [
                a.model_dump(mode="json") for a in sections.awards
            ]
            updated_body["achievements"] = validated_achievements
            record = resume_store.update_draft(
                session,
                user_id=user,
                resume_id=resume_id,
                expected_revision=expected_revision,
                title=title,
                body=updated_body,
            )
            _emit_event(
                session,
                user,
                "resume.draft.updated",
                operation.operation_token,
                record.id,
            )
            ops.complete_idempotent_operation(session, operation, record.id)
            return record
    except ResumeError:
        raise
    except OperationsError as err:
        raise ResumeError(str(err)) from None


def finalize_resume_draft(
    scope: learning.StudentScope,
    *,
    resume_id: UUID,
    expected_revision: int,
    key: str,
) -> ResumeDraftRecord:
    session = learning._require(scope)
    user = scope.actor.user_id
    require_resume_uuid(resume_id)
    cmd_fp = resume_fingerprint(
        {
            "action": "finalize_resume",
            "resume_id": str(resume_id),
            "expected_revision": expected_revision,
        }
    )
    try:
        with resume_store.command(session):
            operation = _begin(
                session,
                user,
                "resume.draft.finalize",
                key,
                resume_id,
                "finalize_resume",
                cmd_fp,
            )
            if operation.replay:
                assert operation.result_ref is not None
                existing = resume_store.load_resume(session, user, operation.result_ref)
                return ResumeDraftRecord(
                    **{
                        **{
                            f: getattr(existing, f)
                            for f in existing.__dataclass_fields__
                        },
                        "replayed": True,
                    }
                )
            record = resume_store.finalize_resume(
                session,
                user_id=user,
                resume_id=resume_id,
                expected_revision=expected_revision,
            )
            _emit_event(
                session,
                user,
                "resume.draft.finalized",
                operation.operation_token,
                record.id,
            )
            ops.complete_idempotent_operation(session, operation, record.id)
            return record
    except ResumeError:
        raise
    except OperationsError as err:
        raise ResumeError(str(err)) from None


def get_resume(scope: learning.StudentScope, *, resume_id: UUID) -> ResumeDraftRecord:
    return resume_store.load_resume(
        learning._require(scope), scope.actor.user_id, resume_id
    )


def list_resumes(
    scope: learning.StudentScope,
    *,
    lineage_id: UUID | None = None,
    state: ResumeState | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
    cursor: tuple[datetime, UUID] | None = None,
) -> tuple[tuple[ResumeDraftRecord, ...], tuple[datetime, UUID] | None]:
    return resume_store.list_resumes(
        learning._require(scope),
        scope.actor.user_id,
        lineage_id=lineage_id,
        state=state,
        limit=limit,
        cursor=cursor,
    )


def export_resume_json(
    scope: learning.StudentScope, *, resume_id: UUID
) -> ResumeJsonExport:
    """Internal structured JSON export only (P9); never renders PDF/DOCX."""
    return resume_builder.export_json(get_resume(scope, resume_id=resume_id))
