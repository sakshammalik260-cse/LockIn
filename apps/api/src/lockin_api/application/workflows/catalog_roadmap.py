"""FR-03/04/29: bounded read-only catalog composition, no roadmap persistence.

Caller must own a clean explicit REPEATABLE READ, READ ONLY transaction. This
gives all batched projections one consistent view without catalog row locks.
No grants, migrations, database connections or student reads are created here.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, SessionTransactionOrigin

from lockin_api.application.workflows.content_governance import (
    SYNTHETIC_LICENSE_POLICY,
    LicensePolicy,
)
from lockin_api.catalog import content as c
from lockin_api.catalog.content_payloads import (
    ContentError,
    InterviewPayload,
    LessonPayload,
    PaperPayload,
    VideoPayload,
    content_references,
    validate_payload,
)
from lockin_api.catalog.governance_contracts import AssetMetadata, validate_asset_owner
from lockin_api.catalog.graph import load_edges
from lockin_api.catalog.models import (
    Asset,
    CareerRole,
    ContentSkill,
    ContentVersion,
    GraphVersion,
    RoleRequirement,
    RoleVersion,
    Skill,
)
from lockin_api.catalog.roadmap import build_roadmap, validate_roadmap
from lockin_api.catalog.roadmap_contracts import (
    MAX_RESOURCES,
    ResourceSnapshot,
    Roadmap,
    RoadmapError,
    RoadmapInputs,
)
from lockin_api.catalog.roles import (
    MAX_REQUIREMENTS,
    Requirement,
    RoleRecord,
    RoleSnapshot,
    RoleVersionRecord,
)


@contextmanager
def _read(session: Session) -> Iterator[None]:
    transaction = session.get_transaction()
    if (
        transaction is None
        or transaction.origin is not SessionTransactionOrigin.BEGIN
        or not session.is_active
        or session.new
        or session.dirty
        or session.deleted
    ):
        raise RoadmapError("clean_transaction_required")
    try:
        with session.begin_nested():
            settings = session.execute(
                text(
                    "SELECT current_setting('transaction_isolation'),"
                    "current_setting('transaction_read_only'),"
                    "current_setting('statement_timeout'),"
                    "(SELECT setting::int FROM pg_settings WHERE name='statement_timeout')"
                )
            ).one()
            if settings[0:2] != ("repeatable read", "on"):
                raise RoadmapError("readonly_repeatable_read_required")
            timeout = min(settings[3], 3000) if settings[3] else 3000
            session.execute(
                text("SELECT set_config('statement_timeout',:v,true)"),
                {"v": f"{timeout}ms"},
            )
            yield
            session.execute(
                text("SELECT set_config('statement_timeout',:v,true)"),
                {"v": settings[2]},
            )
    except SQLAlchemyError:
        raise RoadmapError("catalog_read_conflict") from None


def _role(session: Session, version_id: UUID) -> RoleSnapshot:
    row = session.execute(
        select(RoleVersion, CareerRole, GraphVersion.state)
        .join(CareerRole, CareerRole.id == RoleVersion.role_id)
        .join(GraphVersion, GraphVersion.id == RoleVersion.graph_id)
        .where(RoleVersion.id == version_id)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if row is None:
        raise RoadmapError("role_missing")
    v, role, state = row
    rows = session.execute(
        select(
            RoleRequirement.skill_id,
            RoleRequirement.weight,
            RoleRequirement.target,
            RoleRequirement.semester,
            RoleRequirement.effort_minutes,
            RoleRequirement.is_required,
        )
        .where(RoleRequirement.role_version_id == version_id)
        .order_by(RoleRequirement.skill_id)
        .limit(MAX_REQUIREMENTS + 1)
    ).all()
    if len(rows) > MAX_REQUIREMENTS:
        raise RoadmapError("requirement_limit")
    requirements = tuple(Requirement(*r) for r in rows)
    # Foreign keys cover persisted references, including isolated skills. Explicit
    # existence projection also detects corrupted/incomplete externally supplied data.
    existing = set(
        session.scalars(
            select(Skill.id).where(Skill.id.in_([r.skill_id for r in requirements]))
        )
    )
    if existing != {r.skill_id for r in requirements}:
        raise RoadmapError("skill_missing")
    return RoleSnapshot(
        RoleVersionRecord(
            v.id,
            RoleRecord(role.id, role.slug, role.title, role.description),
            v.graph_id,
            state,
            v.version,
            v.state,
            v.revision,
            v.created_at,
            v.published_at,
            v.retired_at,
            requirements,
        ),
        tuple(load_edges(session, v.graph_id)),
    )


def _candidate_ids(
    session: Session,
    role: RoleSnapshot,
    mode: str,
    pins: tuple[UUID, ...] | None,
) -> tuple[UUID, ...]:
    if mode == "historical":
        if pins is None:
            raise RoadmapError("historical_resource_pins_required")
        if (
            type(pins) is not tuple
            or len(pins) > MAX_RESOURCES
            or any(type(v) is not UUID for v in pins)
            or len(set(pins)) != len(pins)
        ):
            raise RoadmapError("resource_pins_invalid")
        return tuple(sorted(pins))
    if pins is not None:
        raise RoadmapError("current_resource_pins_forbidden")
    # Discover ALL versions matching the complete role, including optional rows.
    # Limit+1 rejects overflow, never silently changes ranking semantics.
    identifiers = tuple(
        session.scalars(
            select(ContentVersion.id)
            .where(
                ContentVersion.state == "published",
                select(ContentSkill.skill_id)
                .where(
                    ContentSkill.content_version_id == ContentVersion.id,
                    ContentSkill.skill_id.in_(
                        [r.skill_id for r in role.version.requirements]
                    ),
                )
                .exists(),
            )
            .order_by(ContentVersion.id)
            .limit(MAX_RESOURCES + 1)
        )
    )
    if len(identifiers) > MAX_RESOURCES:
        raise RoadmapError("resource_catalog_limit")
    return identifiers


def _resource_rows(session: Session, ids: tuple[UUID, ...]):
    # One recursive set query obtains transitive version-pinned public references.
    # UNION deduplicates reference cycles. Fetch at most 513 identities, reject
    # overflow before retrieving bodies/maps/assets or invoking fingerprint SQL.
    closure = tuple(
        session.scalars(
            text("""
        WITH RECURSIVE refs(id) AS (
          SELECT unnest(CAST(:ids AS uuid[]))
          UNION
          SELECT CAST(x.value AS uuid) FROM refs r
          JOIN lockin.content_versions v ON v.id=r.id
          CROSS JOIN LATERAL jsonb_array_elements_text(
            coalesce(v.body->'practice_refs','[]'::jsonb) ||
            coalesce(v.body->'assessment_refs','[]'::jsonb) ||
            coalesce(v.body->'rubric_refs','[]'::jsonb) ||
            coalesce(v.body->'question_refs','[]'::jsonb) ||
            coalesce((SELECT scoring_spec->'rubric_refs' FROM lockin.question_keys WHERE version_id=v.id),'[]'::jsonb)
          ) x(value)
        ) SELECT id FROM refs LIMIT :cap
    """),
            {"ids": list(ids), "cap": MAX_RESOURCES + 1},
        )
    )
    if len(closure) > MAX_RESOURCES:
        raise RoadmapError("resource_reference_limit")
    # No private answer/case/note fields are selected. The database fingerprint
    # function checks private material internally without projecting it to Python.
    rows = (
        session.execute(
            text("""
        SELECT v.id,v.item_id,v.version,i.kind,v.title,v.body,v.license,v.source_url,
          v.state,g.state AS graph_state,v.review_fingerprint,
          lockin.content_fingerprint(v.id) AS material_fingerprint,
          (r.id IS NOT NULL AND r.fingerprint=v.review_fingerprint
           AND v.author_id IS NOT NULL AND r.reviewer_id<>v.author_id
           AND u.status='active' AND EXISTS(SELECT 1 FROM lockin.user_roles ur
              WHERE ur.user_id=r.reviewer_id AND ur.role IN ('reviewer','admin'))
          ) AS provenance_valid,
          coalesce((SELECT scoring_spec->'rubric_refs' FROM lockin.question_keys WHERE version_id=v.id),'[]'::jsonb) AS rubric_refs,
          NOT EXISTS(SELECT 1 FROM jsonb_array_elements_text(v.body->'prerequisite_skill_ids') p(id)
            WHERE NOT EXISTS(SELECT 1 FROM lockin.skills s WHERE s.id=CAST(p.id AS uuid))) AS prerequisites_valid
        FROM lockin.content_versions v JOIN lockin.content_items i ON i.id=v.item_id
        JOIN lockin.graph_versions g ON g.id=CAST(v.body->>'graph_id' AS uuid)
        LEFT JOIN lockin.content_reviews r ON r.version_id=v.id
          AND r.content_revision=v.review_revision AND r.decision='approve'
        LEFT JOIN lockin.app_users u ON u.id=r.reviewer_id
        WHERE v.id=ANY(:ids) ORDER BY v.id
    """),
            {"ids": list(closure)},
        )
        .mappings()
        .all()
    )
    if {r["id"] for r in rows} != set(closure):
        raise RoadmapError("resource_version_missing")
    return rows, closure


def _resources(
    session: Session,
    ids: tuple[UUID, ...],
    role: RoleSnapshot | UUID | None,
    mode: str,
    policy: LicensePolicy,
) -> tuple[ResourceSnapshot, ...]:
    if not ids:
        return ()
    rows, closure = _resource_rows(session, ids)
    maps = session.execute(
        select(
            ContentSkill.content_version_id, ContentSkill.skill_id, ContentSkill.weight
        )
        .where(ContentSkill.content_version_id.in_(closure))
        .order_by(ContentSkill.content_version_id, ContentSkill.skill_id)
        .limit(MAX_RESOURCES * MAX_REQUIREMENTS + 1)
    ).all()
    if len(maps) > MAX_RESOURCES * MAX_REQUIREMENTS:
        raise RoadmapError("resource_mapping_limit")
    taught: dict[UUID, list[c.TaughtSkill]] = {v: [] for v in closure}
    for version_id, skill_id, weight in maps:
        taught[version_id].append(c.TaughtSkill(skill_id, weight))
    assets = session.scalars(
        select(Asset)
        .where(Asset.version_id.in_(closure))
        .order_by(Asset.version_id, Asset.object_key)
        .limit(MAX_RESOURCES * 64 + 1)
    ).all()
    if len(assets) > MAX_RESOURCES * 64:
        raise RoadmapError("resource_asset_limit")
    licenses: dict[UUID, list[str]] = {v: [] for v in closure}
    for asset in assets:
        metadata = AssetMetadata.model_validate(
            {name: getattr(asset, name) for name in AssetMetadata.model_fields}
        )
        validate_asset_owner(metadata, asset.version_id)
        licenses[asset.version_id].append(asset.license)
    snapshots: dict[UUID, ResourceSnapshot] = {}
    references: dict[UUID, tuple[tuple[UUID, tuple[str, ...]], ...]] = {}
    valid: dict[UUID, bool] = {}
    states = {"published", "retired"} if mode == "historical" else {"published"}
    for row in rows:
        identifier = row["id"]
        payload = validate_payload(row["kind"], row["body"])
        tags = c.validate_taught_skills(taught[identifier])
        c._metadata(row["title"], row["license"], row["source_url"])
        public_valid = (
            bool(tags)
            and {s for o in payload.objectives for s in o.skill_ids}
            <= {s.skill_id for s in tags}
            and (
                not isinstance(payload, (PaperPayload, VideoPayload))
                or payload.source_url == row["source_url"]
            )
            and (
                not isinstance(payload, PaperPayload)
                or (payload.title == row["title"] and payload.license == row["license"])
            )
            and (
                not isinstance(payload, VideoPayload)
                or payload.captions_available
                or payload.transcript_available
            )
            and (not isinstance(payload, LessonPayload) or bool(payload.practice_refs))
            and (
                not isinstance(payload, InterviewPayload) or bool(payload.question_refs)
            )
        )
        references[identifier] = content_references(payload) + tuple(
            (UUID(v), ("project", "interview")) for v in row["rubric_refs"]
        )
        snapshots[identifier] = ResourceSnapshot(
            identifier,
            row["item_id"],
            row["version"],
            row["kind"],
            payload.graph_id,
            row["graph_state"],
            row["state"],
            tuple(tags),
            payload.prerequisite_skill_ids,
            payload.estimated_minutes,
            row["license"],
            tuple(licenses[identifier]),
            row["material_fingerprint"],
            row["review_fingerprint"] or "0" * 64,
            bool(row["provenance_valid"]),
            bool(row["prerequisites_valid"]) and public_valid,
        )
        s = snapshots[identifier]
        valid[identifier] = (
            public_valid
            and s.references_valid
            and s.provenance_valid
            and s.material_fingerprint == s.review_fingerprint
            and (
                role is None
                or s.graph_id
                == (role if isinstance(role, UUID) else role.version.graph_id)
            )
            and s.graph_state in states
            and s.state in {"published", "retired"}
            and s.license in policy.allowed
            and len(s.asset_licenses) <= 64
            and all(v in policy.allowed for v in s.asset_licenses)
        )
    result = []
    for identifier in ids:
        pending = [identifier]
        visited: set[UUID] = set()
        eligible = True
        while pending:
            current = pending.pop()
            if current in visited:
                continue
            visited.add(current)
            if not valid[current]:
                eligible = False
            for target, kinds in references[current]:
                if target == current or snapshots[target].kind not in kinds:
                    eligible = False
                pending.append(target)
        if len(visited) > 65:
            eligible = False  # Existing governance cap: 64 OTHER referenced versions.
        from dataclasses import replace

        result.append(replace(snapshots[identifier], references_valid=eligible))
    return tuple(result)


def load_roadmap_inputs(
    session: Session,
    role_version_id: UUID,
    *,
    selected_optional_skill_ids: tuple[UUID, ...] = (),
    mode: str = "current",
    resource_version_ids: tuple[UUID, ...] | None = None,
    policy: LicensePolicy = SYNTHETIC_LICENSE_POLICY,
) -> RoadmapInputs:
    if type(role_version_id) is not UUID or mode not in {"current", "historical"}:
        raise RoadmapError("request_invalid")
    with _read(session):
        role = _role(session, role_version_id)
        if role.version.state not in {"published", "retired"} or (
            mode == "current" and not role.version.selectable
        ):
            raise RoadmapError("role_unavailable")
        candidate = RoadmapInputs(
            role,
            selected_optional_skill_ids=selected_optional_skill_ids,
            mode=mode,
            allowed_licenses=tuple(sorted(policy.allowed)),
        )
        issues = validate_roadmap(candidate)
        if issues:
            raise RoadmapError("template_invalid", issues)
        ids = _candidate_ids(session, role, mode, resource_version_ids)
        try:
            resources = _resources(session, ids, role, mode, policy)
        except ContentError as error:
            raise RoadmapError(error.code) from None
        return RoadmapInputs(
            role,
            resources,
            selected_optional_skill_ids,
            mode,
            allowed_licenses=tuple(sorted(policy.allowed)),
        )


def generate_catalog_roadmap(
    session: Session,
    role_version_id: UUID,
    *,
    selected_optional_skill_ids: tuple[UUID, ...] = (),
    mode: str = "current",
    resource_version_ids: tuple[UUID, ...] | None = None,
    policy: LicensePolicy = SYNTHETIC_LICENSE_POLICY,
) -> Roadmap:
    return build_roadmap(
        load_roadmap_inputs(
            session,
            role_version_id,
            selected_optional_skill_ids=selected_optional_skill_ids,
            mode=mode,
            resource_version_ids=resource_version_ids,
            policy=policy,
        )
    )
