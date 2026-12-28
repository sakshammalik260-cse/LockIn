"""FR-27: pure portfolio artifact and share-link capability contracts."""

from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

MAX_TITLE_CHARS = 200
MAX_DESCRIPTION_CHARS = 2000
MAX_ACTIVE_SHARE_LINKS = 5
MIN_SHARE_TTL_SECONDS = 60
MAX_SHARE_TTL_SECONDS = 30 * 24 * 60 * 60
MAX_PAGE_LIMIT = 100
DEFAULT_PAGE_LIMIT = 20
MAX_REVISION = 9223372036854775807

Provenance = Literal["self_reported", "reviewed", "assessed", "external_metadata"]
VerificationBasis = Literal[
    "self_reported_only",
    "project_enrollment_unverified",
    "synthetic_rubric_approved",
    "synthetic_rubric_pending_or_rejected",
    "accepted_quiz_evidence",
    "synthetic_github_observation",
]
Visibility = Literal["private", "shared"]
PublicationIntent = Literal["private", "share_requested"]
ArtifactState = Literal["active", "archived"]

UNAVAILABLE_PORTFOLIO_CAPABILITIES = (
    "public_portfolio_hosting",
    "public_share_url_resolver",
    "github_public_sharing",
    "external_artifact_verification",
)


class PortfolioError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def require_uuid(value: object, code: str = "identifier_invalid") -> UUID:
    if type(value) is not UUID:
        raise PortfolioError(code)
    return value


def require_limit(limit: int) -> int:
    if type(limit) is not int or not 1 <= limit <= MAX_PAGE_LIMIT:
        raise PortfolioError("limit_invalid")
    return limit


def require_revision(value: int) -> int:
    if type(value) is not int or not 1 <= value <= MAX_REVISION:
        raise PortfolioError("revision_invalid")
    return value


def require_text(value: object, maximum: int, code: str) -> str:
    if (
        type(value) is not str
        or not 1 <= len(value) <= maximum
        or not value.strip()
        or "\x00" in value
    ):
        raise PortfolioError(code)
    return value


def canonical_fingerprint(payload: object) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def generate_share_token() -> tuple[str, str]:
    """Return (plaintext_token, sha256_hex_hash). Plaintext is never persisted."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_share_token(raw)


def hash_share_token(raw_token: str) -> str:
    if type(raw_token) is not str or not 16 <= len(raw_token) <= 256:
        raise PortfolioError("share_token_invalid")
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def derive_provenance(
    *,
    has_evidence: bool,
    project_artifact_review_state: str | None,
    has_project_enrollment: bool,
) -> tuple[Provenance, VerificationBasis]:
    """Server-side provenance derivation; callers never dictate verification."""
    if has_evidence and (
        project_artifact_review_state is not None or has_project_enrollment
    ):
        raise PortfolioError("source_disjoint_violation")
    if has_evidence:
        return "assessed", "accepted_quiz_evidence"
    if project_artifact_review_state == "approved":
        return "reviewed", "synthetic_rubric_approved"
    if project_artifact_review_state is not None:
        return "self_reported", "synthetic_rubric_pending_or_rejected"
    if has_project_enrollment:
        return "self_reported", "project_enrollment_unverified"
    return "self_reported", "self_reported_only"


@dataclass(frozen=True, slots=True)
class PortfolioArtifactRecord:
    id: UUID
    user_id: UUID
    title: str
    description: str
    evidence_id: UUID | None
    project_artifact_id: UUID | None
    project_enrollment_id: UUID | None
    pinned_content_version_id: UUID | None
    pinned_content_fingerprint: str | None
    provenance: Provenance
    verification_basis: VerificationBasis
    visibility: Visibility
    publication_intent: PublicationIntent
    state: ArtifactState
    revision: int
    command_id: UUID
    command_fingerprint: str
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None
    github_linked: bool = False
    replayed: bool = False


@dataclass(frozen=True, slots=True)
class ShareLinkRecord:
    id: UUID
    artifact_id: UUID
    user_id: UUID
    token_hash: str
    consent_event_id: UUID
    consent_revision: int
    consent_policy_version: str
    expires_at: datetime
    revoked_at: datetime | None
    created_at: datetime
    command_id: UUID
    command_fingerprint: str


@dataclass(frozen=True, slots=True)
class ShareLinkCreateResult:
    """Plaintext token returned only on initial creation, never on replay."""

    link: ShareLinkRecord
    raw_token: str | None
    replayed: bool
    token_recoverable: bool


@dataclass(frozen=True, slots=True)
class VisibilityEligibility:
    """Five-way separation (P5): actual public publication stays disabled."""

    artifact_id: UUID
    visibility: Visibility
    publication_intent: PublicationIntent
    consent_effective: bool
    consent_reason: str
    effective_publication_eligible: bool
    eligibility_reason: str
    actual_public_publication: Literal[False] = False
    public_publication_status: Literal["disabled_in_milestone"] = (
        "disabled_in_milestone"
    )
