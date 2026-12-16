"""FR-09/29/NFR-09: bounded synthetic review/publication; no live authorization.

All mutations use caller transactions and catalog savepoints. Sorted reviewer users
precede sorted graphs, sorted item parents, then sorted versions. Publication locks
both old/new graphs and referenced material before any content parent lock.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from lockin_api.catalog import content as c
from lockin_api.catalog import governance as governance_store
from lockin_api.catalog.content_payloads import (
    AssessmentPayload,
    ContentError,
    Envelope,
    InterviewPayload,
    LessonPayload,
    ProjectPayload,
    VideoPayload,
    content_references,
    validate_payload,
)
from lockin_api.catalog.governance_contracts import (
    AnswerSpec,
    AssetMetadata,
    CaseSpec,
    RubricSpec,
    ScoringSpec,
    validate_asset_owner,
    validate_cases,
    validate_scoring_spec,
)
from lockin_api.catalog.models import (
    Asset,
    ContentReview,
    ContentVersion,
)
from lockin_api.coding import cases as judge_cases
from lockin_api.learning import specifications


@dataclass(frozen=True, slots=True)
class LicensePolicy:
    allowed: frozenset[str]


SYNTHETIC_LICENSE_POLICY = LicensePolicy(
    frozenset({"CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "LicenseRef-LockIn-Original"})
)


@dataclass(frozen=True, slots=True)
class ReviewRecord:
    id: UUID
    version_id: UUID
    reviewer_id: UUID | None
    content_revision: int
    fingerprint: str
    decision: str
    notes: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class ReviewPage:
    items: tuple[ReviewRecord, ...]
    next_cursor: int | None


@dataclass(frozen=True, slots=True)
class PublicAsset:
    kind: str
    mime_type: str
    sha256: str
    license: str
    source_url: str | None


@dataclass(frozen=True, slots=True)
class PublicSample:
    input: str
    expected_output: str


@dataclass(frozen=True, slots=True)
class PublishedSnapshot:
    version_id: UUID
    item_id: UUID
    version: int
    kind: str
    title: str
    body: Envelope
    license: str
    source_url: str | None
    skills: tuple[c.TaughtSkill, ...]
    assets: tuple[PublicAsset, ...]
    samples: tuple[PublicSample, ...]


def content_fingerprint(session: Session, version_id: UUID) -> str:
    """Internal fingerprint projection; the database owns canonical encoding."""
    c._uuid(version_id)
    with c.command(session):
        c._locked_version(session, version_id)
        return _fingerprint(session, version_id)


def _fingerprint(session: Session, version_id: UUID) -> str:
    value = session.scalar(
        text("SELECT lockin.content_fingerprint(:id)"), {"id": version_id}
    )
    if value is None:
        raise ContentError("content_version_missing")
    return value


def _check_revision(version: ContentVersion, expected: int) -> None:
    c._integer(expected, c.MAX_REVISION, "revision_invalid")
    if version.revision != expected:
        raise ContentError("stale_revision")
    if version.revision == c.MAX_REVISION:
        raise ContentError("revision_exhausted")


def _change(
    session: Session, version: ContentVersion, state: str, **extra
) -> ContentVersion:
    identifier = governance_store.change_state(
        session, version.id, version.revision, state, **extra
    )
    return c._version(session, identifier)


def _prepare_edit(
    session: Session, version: ContentVersion, expected: int
) -> ContentVersion:
    _check_revision(version, expected)
    if version.state not in {"draft", "review", "approved"}:
        raise ContentError("draft_required")
    return _change(
        session, version, "draft", review_revision=None, review_fingerprint=None
    )


def _assets(session: Session, version_id: UUID) -> tuple[AssetMetadata, ...]:
    rows = list(
        session.scalars(
            select(Asset)
            .where(Asset.version_id == version_id)
            .order_by(Asset.object_key)
            .limit(65)
        )
    )
    if len(rows) > 64:
        raise ContentError("asset_limit")
    return tuple(
        AssetMetadata.model_validate(
            {
                "kind": r.kind,
                "object_key": r.object_key,
                "mime_type": r.mime_type,
                "sha256": r.sha256,
                "license": r.license,
                "source_url": r.source_url,
                "source_identifier": r.source_identifier,
            }
        )
        for r in rows
    )


def _key(session: Session, version_id: UUID) -> ScoringSpec | None:
    return specifications.read_specification(session, version_id)


def _cases(session: Session, version_id: UUID) -> tuple[CaseSpec, ...]:
    return judge_cases.read_cases(session, version_id)


def _assessment_valid(
    session: Session, version: ContentVersion, spec: ScoringSpec
) -> None:
    item = c._item(session, version.item_id)
    payload = validate_payload(item.kind, version.body)
    if isinstance(spec, AnswerSpec):
        if item.kind not in {"quiz", "problem"}:
            raise ContentError("answer_kind_invalid")
        if spec.rubric_refs:
            rows: dict[UUID, str] = dict(
                session.execute(
                    text(
                        "SELECT v.id,i.kind FROM lockin.content_versions v JOIN lockin.content_items i ON i.id=v.item_id WHERE v.id=ANY(:ids)"
                    ),
                    {"ids": list(spec.rubric_refs)},
                ).all()
            )
            if any(
                rows.get(identifier, "") not in {"project", "interview"}
                for identifier in spec.rubric_refs
            ):
                raise ContentError("rubric_reference_invalid")
    else:
        if isinstance(payload, ProjectPayload):
            targets = {m.code for m in payload.milestones}
        elif isinstance(payload, InterviewPayload):
            targets = {str(identifier) for identifier in payload.question_refs}
        else:
            raise ContentError("rubric_kind_invalid")
        if {criterion.target_id for criterion in spec.criteria} != targets:
            raise ContentError("rubric_target_invalid")


def replace_assets(
    session: Session,
    version_id: UUID,
    assets: Sequence[AssetMetadata],
    *,
    expected_revision: int,
) -> c.ContentDraft:
    c._uuid(version_id)
    if len(assets) > 64 or len({a.object_key for a in assets}) != len(assets):
        raise ContentError("asset_limit_or_duplicate")
    for asset in assets:
        validate_asset_owner(asset, version_id)
    with c.command(session):
        version = c._locked_version(session, version_id)
        version = _prepare_edit(session, version, expected_revision)
        governance_store.replace_asset_rows(session, version_id, assets)
        return c._record(session, version)


def set_assessment_spec(
    session: Session,
    version_id: UUID,
    body: dict[str, object] | None,
    *,
    expected_revision: int,
) -> c.ContentDraft:
    c._uuid(version_id)
    spec = validate_scoring_spec(body) if body is not None else None
    with c.command(session):
        version = c._locked_version(session, version_id)
        if spec is not None:
            _assessment_valid(session, version, spec)
        version = _prepare_edit(session, version, expected_revision)
        specifications.replace_specification(session, version_id, spec)
        return c._record(session, version)


def replace_judge_cases(
    session: Session,
    version_id: UUID,
    cases: Sequence[CaseSpec],
    *,
    expected_revision: int,
) -> c.ContentDraft:
    c._uuid(version_id)
    ordered = validate_cases(tuple(cases)) if cases else ()
    with c.command(session):
        version = c._locked_version(session, version_id)
        if c._item(session, version.item_id).kind != "problem":
            raise ContentError("problem_required")
        version = _prepare_edit(session, version, expected_revision)
        judge_cases.replace_cases(session, version_id, ordered)
        return c._record(session, version)


def get_private_assessment(
    session: Session, version_id: UUID
) -> tuple[ScoringSpec | None, tuple[CaseSpec, ...]]:
    c._uuid(version_id)
    with c.command(session):
        c._locked_version(session, version_id)
        return _key(session, version_id), _cases(session, version_id)


def _approval(session: Session, version: ContentVersion) -> ContentReview | None:
    return session.scalar(
        select(ContentReview)
        .where(
            ContentReview.version_id == version.id,
            ContentReview.content_revision == version.review_revision,
            ContentReview.decision == "approve",
        )
        .execution_options(populate_existing=True)
    )


def _reviewer(
    session: Session, reviewer_id: UUID, author_id: UUID | None, *, lock: bool
) -> None:
    c._uuid(reviewer_id)
    if author_id is None or reviewer_id == author_id:
        raise ContentError("independent_reviewer_required")
    statement = "SELECT status FROM lockin.app_users WHERE id=:id" + (
        " FOR NO KEY UPDATE" if lock else ""
    )
    state = session.scalar(text(statement), {"id": reviewer_id})
    eligible = session.scalar(
        text(
            "SELECT EXISTS(SELECT 1 FROM lockin.user_roles WHERE user_id=:id AND role IN ('reviewer','admin'))"
        ),
        {"id": reviewer_id},
    )
    if state != "active" or not eligible:
        raise ContentError("reviewer_ineligible")


def _refs(session: Session, version: ContentVersion) -> set[UUID]:
    payload = validate_payload(c._item(session, version.item_id).kind, version.body)
    identifiers = {identifier for identifier, _ in content_references(payload)}
    key = _key(session, version.id)
    if isinstance(key, AnswerSpec):
        identifiers.update(key.rubric_refs)
    return identifiers


def _closure(session: Session, version_id: UUID) -> dict[UUID, ContentVersion]:
    pending = [version_id]
    found: dict[UUID, ContentVersion] = {}
    while pending:
        identifier = pending.pop()
        if identifier in found:
            continue
        if len(found) >= 65:
            raise ContentError("publication_reference_limit")
        version = c._version(session, identifier)
        found[identifier] = version
        refs = _refs(session, version)
        if identifier in refs:
            raise ContentError("self_reference")
        pending.extend(sorted(refs - found.keys()))
    return found


def _locked(
    session: Session,
    version_id: UUID,
    *,
    current_id: UUID | None = None,
    reviewer_id: UUID | None = None,
    references: bool = True,
) -> tuple[ContentVersion, dict[UUID, ContentVersion]]:
    c._uuid(version_id)
    if current_id is not None:
        c._uuid(current_id)
    found = (
        _closure(session, version_id)
        if references
        else {version_id: c._version(session, version_id)}
    )
    if current_id is not None:
        old = c._version(session, current_id)
        if old.item_id != found[version_id].item_id:
            raise ContentError("current_version_conflict")
        found[current_id] = old
    identities = {
        identifier: (
            row.item_id,
            validate_payload(c._item(session, row.item_id).kind, row.body).graph_id,
        )
        for identifier, row in found.items()
    }
    reviewers: set[UUID] = set()
    if reviewer_id is not None:
        reviewers.add(reviewer_id)
    for row in found.values():
        approval = _approval(session, row)
        if approval is not None and approval.reviewer_id is not None:
            reviewers.add(approval.reviewer_id)
    # User locks first; no user locks are acquired after any graph/content lock.
    for identifier in sorted(reviewers):
        session.execute(
            text("SELECT id FROM lockin.app_users WHERE id=:id FOR NO KEY UPDATE"),
            {"id": identifier},
        )
    c._lock_graphs(session, [graph_id for _, graph_id in identities.values()])
    for item_id in sorted({pair[0] for pair in identities.values()}):
        c._lock_item(session, item_id)
    for identifier in sorted(found):
        session.execute(
            text(
                "SELECT id FROM lockin.content_versions WHERE id=:id FOR NO KEY UPDATE"
            ),
            {"id": identifier},
        )
    refreshed = (
        _closure(session, version_id)
        if references
        else {version_id: c._version(session, version_id)}
    )
    if not refreshed.keys() <= found.keys():
        raise ContentError("catalog_changed")
    for row in refreshed.values():
        approval = _approval(session, row)
        if approval is not None and approval.reviewer_id not in reviewers:
            raise ContentError("catalog_changed")
    return c._version(session, version_id), refreshed


def _material_ready(
    session: Session, version: ContentVersion, policy: LicensePolicy
) -> None:
    record = c._record(session, version)
    c._metadata(record.title, record.license, record.source_url)
    c._validate_references(
        session,
        record.body,
        record.skills,
        title=record.title,
        license=record.license,
        source_url=record.source_url,
    )
    if record.license not in policy.allowed:
        raise ContentError("license_ineligible")
    if (
        session.scalar(
            text("SELECT state FROM lockin.graph_versions WHERE id=:id"),
            {"id": record.body.graph_id},
        )
        != "published"
    ):
        raise ContentError("graph_ineligible")
    for asset in _assets(session, version.id):
        validate_asset_owner(asset, version.id)
        if asset.license not in policy.allowed:
            raise ContentError("asset_license_ineligible")
    spec = _key(session, version.id)
    if spec is not None:
        _assessment_valid(session, version, spec)
    payload = record.body
    if record.item.kind == "quiz" and not isinstance(spec, AnswerSpec):
        raise ContentError("answer_spec_required")
    if isinstance(payload, (ProjectPayload, InterviewPayload)) and not isinstance(
        spec, RubricSpec
    ):
        raise ContentError("rubric_spec_required")
    if isinstance(payload, InterviewPayload) and not payload.question_refs:
        raise ContentError("questions_required")
    if isinstance(payload, LessonPayload) and not payload.practice_refs:
        raise ContentError("practice_required")
    if isinstance(payload, VideoPayload) and not (
        payload.captions_available or payload.transcript_available
    ):
        raise ContentError("accessible_video_required")
    cases = _cases(session, version.id)
    if record.item.kind == "problem":
        if (
            not cases
            or not any(case.is_public for case in cases)
            or not any(not case.is_public for case in cases)
        ):
            raise ContentError("sample_and_hidden_cases_required")
        assert isinstance(payload, AssessmentPayload)
        if [(case.input, case.expected_output) for case in cases if case.is_public] != [
            (e.input_text, e.output_text) for e in payload.examples
        ]:
            raise ContentError("sample_example_conflict")


def _approved(session: Session, version: ContentVersion) -> ContentReview:
    approval = _approval(session, version)
    if (
        approval is None
        or approval.fingerprint != version.review_fingerprint
        or approval.fingerprint != _fingerprint(session, version.id)
    ):
        raise ContentError("approval_stale")
    if approval.reviewer_id is None:
        raise ContentError("reviewer_ineligible")
    _reviewer(session, approval.reviewer_id, version.author_id, lock=False)
    return approval


def _ready(
    session: Session,
    version: ContentVersion,
    refs: dict[UUID, ContentVersion],
    policy: LicensePolicy,
) -> None:
    _material_ready(session, version, policy)
    for identifier, reference in refs.items():
        if identifier == version.id:
            continue
        if reference.state not in {"published", "retired"}:
            raise ContentError("reference_not_published")
        _material_ready(session, reference, policy)
        _approved(session, reference)


def submit_content_for_review(
    session: Session,
    version_id: UUID,
    *,
    expected_revision: int,
    policy: LicensePolicy = SYNTHETIC_LICENSE_POLICY,
) -> c.ContentDraft:
    with c.command(session):
        version, refs = _locked(session, version_id)
        _check_revision(version, expected_revision)
        if version.state != "draft":
            raise ContentError("draft_required")
        _ready(session, version, refs, policy)
        fingerprint = _fingerprint(session, version_id)
        row = _change(
            session,
            version,
            "review",
            review_revision=version.revision + 1,
            review_fingerprint=fingerprint,
        )
        return c._record(session, row)


def record_content_review(
    session: Session,
    version_id: UUID,
    *,
    reviewer_id: UUID,
    expected_revision: int,
    expected_fingerprint: str,
    decision: str,
    notes: str = "",
    policy: LicensePolicy = SYNTHETIC_LICENSE_POLICY,
) -> ReviewRecord:
    c._uuid(reviewer_id)
    if (
        decision not in {"approve", "reject"}
        or not isinstance(notes, str)
        or len(notes) > 10000
        or "\x00" in notes
    ):
        raise ContentError("review_invalid")
    with c.command(session):
        version, refs = _locked(session, version_id, reviewer_id=reviewer_id)
        _check_revision(version, expected_revision)
        _reviewer(session, reviewer_id, version.author_id, lock=False)
        if version.state != "review" or version.review_revision != expected_revision:
            raise ContentError("review_required")
        if (
            expected_fingerprint != version.review_fingerprint
            or expected_fingerprint != _fingerprint(session, version_id)
        ):
            raise ContentError("fingerprint_conflict")
        if decision == "approve":
            _ready(session, version, refs, policy)
        review_id = governance_store.append_review(
            session,
            version_id=version_id,
            reviewer_id=reviewer_id,
            content_revision=expected_revision,
            fingerprint=expected_fingerprint,
            decision=decision,
            notes=notes,
        )
        review = session.scalars(
            select(ContentReview).where(ContentReview.id == review_id)
        ).one()
        result = ReviewRecord(
            review.id,
            review.version_id,
            review.reviewer_id,
            review.content_revision,
            review.fingerprint,
            review.decision,
            review.notes,
            review.created_at,
        )
        if decision == "approve":
            _change(session, version, "approved")
        else:
            _change(
                session, version, "draft", review_revision=None, review_fingerprint=None
            )
        return result


def publish_content(
    session: Session,
    version_id: UUID,
    *,
    expected_revision: int,
    expected_current_id: UUID | None,
    policy: LicensePolicy = SYNTHETIC_LICENSE_POLICY,
) -> c.ContentDraft:
    return _activate(
        session,
        version_id,
        expected_revision=expected_revision,
        expected_current_id=expected_current_id,
        restoring=False,
        policy=policy,
    )


def restore_content_version(
    session: Session,
    version_id: UUID,
    *,
    expected_revision: int,
    expected_current_id: UUID | None,
    policy: LicensePolicy = SYNTHETIC_LICENSE_POLICY,
) -> c.ContentDraft:
    return _activate(
        session,
        version_id,
        expected_revision=expected_revision,
        expected_current_id=expected_current_id,
        restoring=True,
        policy=policy,
    )


def _activate(
    session: Session,
    version_id: UUID,
    *,
    expected_revision: int,
    expected_current_id: UUID | None,
    restoring: bool,
    policy: LicensePolicy,
) -> c.ContentDraft:
    with c.command(session):
        version, refs = _locked(session, version_id, current_id=expected_current_id)
        _check_revision(version, expected_revision)
        if version.state != ("retired" if restoring else "approved"):
            raise ContentError("activation_state_invalid")
        current = session.scalar(
            select(ContentVersion.id).where(
                ContentVersion.item_id == version.item_id,
                ContentVersion.state == "published",
            )
        )
        if current != expected_current_id:
            raise ContentError("current_version_conflict")
        _approved(session, version)
        _ready(session, version, refs, policy)
        if current is not None:
            _change(session, c._version(session, current), "retired")
        return c._record(session, _change(session, version, "published"))


def retire_content(
    session: Session, version_id: UUID, *, expected_revision: int
) -> c.ContentDraft:
    with c.command(session):
        version, _ = _locked(session, version_id, references=False)
        _check_revision(version, expected_revision)
        if version.state != "published":
            raise ContentError("published_required")
        return c._record(session, _change(session, version, "retired"))


def list_content_reviews(
    session: Session, version_id: UUID, *, after_revision: int = 0, limit: int = 20
) -> ReviewPage:
    c._uuid(version_id)
    c._integer(limit, 100, "limit_invalid")
    if type(after_revision) is not int or not 0 <= after_revision <= c.MAX_REVISION:
        raise ContentError("cursor_invalid")
    with c.command(session):
        c._version(session, version_id)
        rows = list(
            session.scalars(
                select(ContentReview)
                .where(
                    ContentReview.version_id == version_id,
                    ContentReview.content_revision > after_revision,
                )
                .order_by(ContentReview.content_revision)
                .limit(limit + 1)
            )
        )
        records = tuple(
            ReviewRecord(
                r.id,
                r.version_id,
                r.reviewer_id,
                r.content_revision,
                r.fingerprint,
                r.decision,
                r.notes,
                r.created_at,
            )
            for r in rows[:limit]
        )
        return ReviewPage(
            records, records[-1].content_revision if len(rows) > limit else None
        )


def get_published_snapshot(
    session: Session,
    version_id: UUID,
    *,
    include_history: bool = False,
    policy: LicensePolicy = SYNTHETIC_LICENSE_POLICY,
) -> PublishedSnapshot:
    if type(include_history) is not bool:
        raise ContentError("history_flag_invalid")
    with c.command(session):
        version, refs = _locked(session, version_id)
        if version.state != "published" and not (
            include_history and version.state == "retired"
        ):
            raise ContentError("content_unavailable")
        _approved(session, version)
        _ready(session, version, refs, policy)
        record = c._record(session, version)
        return PublishedSnapshot(
            version.id,
            version.item_id,
            version.version,
            record.item.kind,
            record.title,
            record.body,
            record.license,
            record.source_url,
            record.skills,
            tuple(
                PublicAsset(a.kind, a.mime_type, a.sha256, a.license, a.source_url)
                for a in _assets(session, version.id)
            ),
            tuple(
                PublicSample(case.input, case.expected_output)
                for case in _cases(session, version.id)
                if case.is_public
            ),
        )
