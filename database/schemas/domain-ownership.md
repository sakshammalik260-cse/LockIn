# Complete database ownership proposal

Task 005.7A implements availability, commitments, plan_versions and plan_tasks in
0015 under [P1-P8/A1-A8](../../docs/engineering/task-005.7A-schema-proposal.md); see the
[architecture](../../docs/architecture/planning-engine.md) and
[report](../../docs/engineering/task-005.7A-report.md). No additional table is added;
the original source definitions below remain unchanged as evidence.

Task 005.6A implements revision_states and weekly_reports plus the explicitly
approved additional Intelligence-owned revision_history in 0014 under
[R1-R6](../../docs/engineering/task-005.6A-schema-proposal.md); see the
[architecture](../../docs/architecture/revision-engine.md) and
[report](../../docs/engineering/task-005.6A-report.md). revision_history is recorded
in approved-extensions.json and is not one of the 61 original tables; the original
source definitions below remain unchanged as evidence.

Task 005.5A implements operations-owned jobs, outbox, idempotency_keys, audit_events
and usage_events in 0010. Source constraints below remain evidence; actual contracts
are in the [reconciliation](../../docs/engineering/durable-operations-source-deviations.md)
and [report](../../docs/engineering/task-005.5A-report.md). Runtime activation and privacy
retention remain deferred.

Task 005.1; **pending developer approval**. All 61 original tables retained, each assigned exactly one proposed owner. This is a planning registry, not ORM code, DDL or a migration. Source constraints below describe immutable schema.sql, not the current database. JSON and CSV provide complete machine-readable detail. Existing [source entity registry](README.md) retains exact definitions; do not overwrite it with proposed corrections. See [identity](../../docs/architecture/domain-foundation/identity-privacy.md), [evidence](../../docs/architecture/domain-foundation/evidence-integrity.md), [migration plan](../../docs/engineering/domain-migration-plan.md) and [review decisions](../../docs/architecture/domain-foundation/decision-proposals.md).

| Owner | Tables |
|---|---:|
| campus | 4 |
| career | 7 |
| catalog | 11 |
| coding | 2 |
| community | 4 |
| identity | 4 |
| integrations | 2 |
| intelligence | 5 |
| learning | 3 |
| mentor | 2 |
| operations | 8 |
| planning | 4 |
| projects | 4 |
| retrieval | 1 |

Cardinality records SQL nullability/PK/UNIQUE guarantees only, not the expected business lifecycle. Parent 0..N means no mandatory child exists. Source NO ACTION is not cascade. Every candidate FK-support index is a proposed review item, not blanket DDL approval. Retention durations are unapproved source proposals; see the per-table policy. RLS and service grants require an explicit future approval. All API operation IDs resolve to the immutable 103-operation contract; internal tables are linked to consuming workflows, not invented endpoints.

## app_users

Owner: **identity** (source label: identity); Internal account and external auth mapping. Plan 0004.

- PK: `id`. NOT NULL/PK columns: id, auth_subject, created_at.
- FK/cardinality/delete: No outbound foreign keys.
- UNIQUE: auth_subject
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: No additional candidate beyond source/PK/UNIQUE identified; reassess actual access paths.
- Classification/access: restricted student/person-linked data; self: id; verified (issuer, subject) mapping; deleted accounts cannot regain access.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: none.
- Requirements: FR-01, FR-29, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_profile`, `patch_profile`, `post_account_export`, `delete_account`, `put_admin_users_user_id_roles`.
- Review finding: auth_subject alone is not a multi-issuer identity key; propose verified issuer + subject unique pair. deleted_at alone neither revokes sessions nor prevents re-enrollment.

## profiles

Owner: **identity** (source label: identity); Private student preferences, eligibility and availability revision. Plan 0004.

- PK: `user_id`. NOT NULL/PK columns: user_id, display_name, timezone, locale, adult_confirmed, preferences, availability_revision.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..1 child; CASCADE
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `education_year BETWEEN 1 AND 4`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: No additional candidate beyond source/PK/UNIQUE identified; reassess actual access paths.
- Classification/access: restricted student/person-linked data; self: user_id; allowlisted preference fields only; planning owns availability revision changes through workflow.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-01, FR-16, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_profile`, `patch_profile`, `get_availability`, `put_availability`.
- Review finding: Validate IANA timezone/locale, bounded typed preferences and nonnegative availability_revision. Cross-domain revision ownership must be explicit.

## user_roles

Owner: **identity** (source label: identity); Application role assignments, never self-granted. Plan 0004.

- PK: `user_id, role`. NOT NULL/PK columns: user_id, role.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `role IN ('student','author','reviewer','admin','campus')`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: No additional candidate beyond source/PK/UNIQUE identified; reassess actual access paths.
- Classification/access: restricted student/person-linked data; user_id identifies subject; only explicit role administrator may grant/revoke; student cannot update.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-01, FR-29, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `put_admin_users_user_id_roles`.
- Review finding: CHECK enumerates roles but does not authorize assignment; define last-admin safeguard and scoped campus role, not a global access override.

## consents

Owner: **identity** (source label: identity); Append-only purpose/policy grant and revocation events. Plan 0005.

- PK: `id`. NOT NULL/PK columns: id, user_id, purpose, policy_version, granted, recorded_at.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: user_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL; user_id,purpose,event_seq DESC (proposed column) — Deterministic latest-consent lookup after causal ordering approval
- Classification/access: restricted student/person-linked data; self: user_id; append-only events for allowed purpose/policy, no history edits.
- Retention/deletion: Append-only until approved legal/policy retention ends; source CASCADE conflicts with possible consent-history retention. Erasure SLA and permissible minimal retained proof require DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-01, FR-11, FR-12, FR-28, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `post_consents`, `post_account_export`, `delete_account`.
- Review finding: recorded_at ties lack causal ordering; propose event sequence/version plus purpose-policy allowlist, prevent append replay and consent races.

Task 005.3C.2 implemented subset (original source details above are retained):

- Status: synthetic private persistence only; zero runtime grants and no-policy RLS, no FORCE.
- Approved deviations: NO ACTION owner FK, positive bigint revision, UUID request_id and nullable expected_revision; server clock timestamp; bounded ASCII/C-collated policy versions and eight purpose codes.
- Unique indexes: (user_id,purpose,revision) and (user_id,request_id); no separate FK/descending index is necessary for this slice.
- Parent-row lock and database guards enforce active lifecycle, grant precondition, generated revision/time and append-only DML. Policy contents/replay receipts are service guarantees; arbitrary owner DDL remains trusted.
- See [consent deviations](../../docs/engineering/consent-source-deviations.md) and [report](../../docs/engineering/task-005.3C.2-report.md). Retention and erasure remain unapproved.

## institutions

Owner: **campus** (source label: campus); Institution identities, not blanket student-data authority. Plan 0006.

- PK: `id`. NOT NULL/PK columns: id, name, slug.
- FK/cardinality/delete: No outbound foreign keys.
- UNIQUE: slug
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: No additional candidate beyond source/PK/UNIQUE identified; reassess actual access paths.
- Classification/access: public curated metadata; restricted drafts; global institution reference; scoped administrator writes, no implicit rights over students.
- Retention/deletion: Retain published referenced versions while historical evidence depends on them; retire rather than overwrite. Redact person references and honor source licensing/withdrawal. Retention/deletion SLA not approved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: none.
- Requirements: FR-25, FR-28, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_curriculum_subjects`, `post_curriculum_subjects`, `get_campus_institution_id_aggregate`.
- Review finding: No tenant-admin governance or institution lifecycle is defined; stable slug is not a permission.

Task 005.3D.2 implemented subset (original source details above are retained):

- Status: synthetic private persistence in 0006; zero runtime/PUBLIC grants and no-policy RLS, no FORCE.
- Approved deviations: active/suspended/retired lifecycle, positive bigint version, created_at/updated_at/retired_at timestamps, bounded name and canonical immutable slug COLLATE C.
- See [institution deviations](../../docs/engineering/institution-source-deviations.md) and [report](../../docs/engineering/task-005.3D.2-report.md).

## memberships

Owner: **campus** (source label: campus); Student/coordinator affiliation and cohort. Plan 0006.

- PK: `institution_id, user_id`. NOT NULL/PK columns: institution_id, user_id, cohort, membership_role.
- FK/cardinality/delete: institution_id → institutions(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default); user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `membership_role IN ('student','coordinator')`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: user_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; institution_id + user_id; verify administrator/coordinator scope and membership state; no raw student-data grant.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users, institutions.
- Requirements: FR-25, FR-28, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_curriculum_subjects`, `post_curriculum_subjects`, `get_campus_institution_id_aggregate`.
- Review finding: No active/revoked/version state; cohort strings and role transitions need a typed contract; membership is not consent.

Task 005.3D.2 implemented subset (original source details above are retained):

- Status: synthetic private persistence in 0006; zero runtime/PUBLIC grants and no-policy RLS, no FORCE.
- Approved deviations: surrogate UUID PK with partial unique index uq_memberships_nonterminal_pair(institution_id,user_id) WHERE status IN ('pending','active','suspended'); ON DELETE NO ACTION for both FKs; pending/active/suspended/revoked lifecycle; positive bigint version; canonical cohort COLLATE C; student/coordinator roles; preserved initial activated_at across suspension/reinstatement.
- See [institution deviations](../../docs/engineering/institution-source-deviations.md) and [report](../../docs/engineering/task-005.3D.2-report.md).

## skills

Owner: **catalog** (source label: catalog); Stable skill identities shared by all career paths. Plan 0003.

- PK: `id`. NOT NULL/PK columns: id, slug, title, description.
- FK/cardinality/delete: No outbound foreign keys.
- UNIQUE: slug
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: No additional candidate beyond source/PK/UNIQUE identified; reassess actual access paths.
- Classification/access: reviewed public reference projection; restricted drafts/review metadata; global reviewed reference; owner service/reviewer capability writes; published projection only.
- Retention/deletion: Retain published referenced versions while historical evidence depends on them; retire rather than overwrite. Redact person references and honor source licensing/withdrawal. Retention/deletion SLA not approved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: none.
- Requirements: FR-03, FR-04, FR-05, FR-13, FR-26, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_roles`, `get_roles_role_version_id_roadmap`, `get_skills_graph`, `get_mastery`.
- Review finding: Slug normalization/case uniqueness and immutable skill-ID retirement policy need approval; avoid destructive rename/reuse.

## graph_versions

Owner: **catalog** (source label: catalog); Versioned prerequisite graph lifecycle. Plan 0003.

- PK: `id`. NOT NULL/PK columns: id, version, state, created_at.
- FK/cardinality/delete: No outbound foreign keys.
- UNIQUE: version
- CHECK: `state IN ('draft','published','retired')`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: No additional candidate beyond source/PK/UNIQUE identified; reassess actual access paths.
- Classification/access: reviewed public reference projection; restricted drafts/review metadata; global reviewed reference; owner service/reviewer capability writes; published projection only.
- Retention/deletion: Retain published referenced versions while historical evidence depends on them; retire rather than overwrite. Redact person references and honor source licensing/withdrawal. Retention/deletion SLA not approved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: none.
- Requirements: FR-03, FR-04, FR-10, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_skills_graph`, `post_admin_graphs`, `post_admin_graphs_graph_id_publish`.
- Review finding: No reviewer/publish provenance or single-active graph rule; choose explicit active graph binding. Reject cycles under graph-level serialization.

## skill_edges

Owner: **catalog** (source label: catalog); Version-scoped prerequisite to target edges. Plan 0003.

- PK: `graph_id, prerequisite_id, skill_id`. NOT NULL/PK columns: graph_id, prerequisite_id, skill_id.
- FK/cardinality/delete: graph_id → graph_versions(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default); prerequisite_id → skills(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default); skill_id → skills(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `prerequisite_id<>skill_id`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: prerequisite_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL; skill_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: reviewed public reference projection; restricted drafts/review metadata; global reviewed reference; owner service/reviewer capability writes; published projection only.
- Retention/deletion: Retain published referenced versions while historical evidence depends on them; retire rather than overwrite. Redact person references and honor source licensing/withdrawal. Retention/deletion SLA not approved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: graph_versions, skills.
- Requirements: FR-04, FR-10, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_skills_graph`, `post_admin_graphs`, `post_admin_graphs_graph_id_publish`.
- Review finding: Self-edge CHECK is insufficient for multi-edge cycles; concurrent edge changes need one graph lock. FK columns in composite PK are NOT NULL implicitly.

## career_roles

Owner: **catalog** (source label: catalog); Stable career track definitions. Plan 0007.

- PK: `id`. NOT NULL/PK columns: id, slug, title, description.
- FK/cardinality/delete: No outbound foreign keys.
- UNIQUE: slug
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: No additional candidate beyond source/PK/UNIQUE identified; reassess actual access paths.
- Classification/access: reviewed public reference projection; restricted drafts/review metadata; global reviewed reference; owner service/reviewer capability writes; published projection only.
- Retention/deletion: Retain published referenced versions while historical evidence depends on them; retire rather than overwrite. Redact person references and honor source licensing/withdrawal. Retention/deletion SLA not approved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: none.
- Requirements: FR-02, FR-03, FR-19, FR-26, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_roles`, `post_career_explorations`, `put_career_enrollment`, `get_roles_role_version_id_roadmap`, `get_career_readiness_role_version_id`, `post_career_switch_preview`, `post_career_switch_confirm`.
- Review finding: Role slug normalization and immutable role identity policy require approval.

Task 005.4.2 implemented subset: catalog-owned career_roles in revision 0007 under approved C1-C6. Source definitions above remain evidence; [approved deviations](../../docs/engineering/role-source-deviations.md) specify bounds, lifecycle and mapping changes. Zero runtime/PUBLIC grants, no-policy RLS; synthetic structural publication only.

## role_versions

Owner: **catalog** (source label: catalog); Immutable role-to-graph versions. Plan 0007.

- PK: `id`. NOT NULL/PK columns: id, role_id, graph_id, version, state.
- FK/cardinality/delete: role_id → career_roles(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default); graph_id → graph_versions(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: role_id,version
- CHECK: `state IN ('draft','published','retired')`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: graph_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: reviewed public reference projection; restricted drafts/review metadata; global reviewed reference; owner service/reviewer capability writes; published projection only.
- Retention/deletion: Retain published referenced versions while historical evidence depends on them; retire rather than overwrite. Redact person references and honor source licensing/withdrawal. Retention/deletion SLA not approved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: career_roles, graph_versions.
- Requirements: FR-02, FR-03, FR-19, FR-26, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_roles`, `post_career_explorations`, `put_career_enrollment`, `get_roles_role_version_id_roadmap`, `get_career_readiness_role_version_id`, `post_career_switch_preview`, `post_career_switch_confirm`, `post_admin_roles`, `post_admin_roles_role_version_id_publish`.
- Review finding: Positive version and reviewed publication/active-version governance absent; bind a published graph of the intended version.

Task 005.4.2 implemented subset: catalog-owned role_versions in revision 0007 under approved C1-C6. Source definitions above remain evidence; [approved deviations](../../docs/engineering/role-source-deviations.md) specify bounds, lifecycle and mapping changes. Zero runtime/PUBLIC grants, no-policy RLS; synthetic structural publication only.

## role_requirements

Owner: **catalog** (source label: catalog); Weighted skill targets, semester and effort per role version. Plan 0007.

- PK: `role_version_id, skill_id`. NOT NULL/PK columns: role_version_id, skill_id, weight, target, semester, effort_minutes.
- FK/cardinality/delete: role_version_id → role_versions(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default); skill_id → skills(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `weight>0`; `target>0 AND target<=1`; `semester BETWEEN 1 AND 8`; `effort_minutes>0`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: skill_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: reviewed public reference projection; restricted drafts/review metadata; global reviewed reference; owner service/reviewer capability writes; published projection only.
- Retention/deletion: Retain published referenced versions while historical evidence depends on them; retire rather than overwrite. Redact person references and honor source licensing/withdrawal. Retention/deletion SLA not approved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: role_versions, skills.
- Requirements: FR-03, FR-10, FR-19, FR-26, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_roles`, `get_roles_role_version_id_roadmap`, `get_career_readiness_role_version_id`, `post_admin_roles`, `post_admin_roles_role_version_id_publish`.
- Review finding: Cross-row completeness/semester ordering and graph membership require service validation; positive values alone do not ensure a coherent roadmap.

Task 005.4.2 implemented subset: catalog-owned role_requirements in revision 0007 under approved C1-C6. Source definitions above remain evidence; [approved deviations](../../docs/engineering/role-source-deviations.md) specify bounds, lifecycle and mapping changes. Zero runtime/PUBLIC grants, no-policy RLS; synthetic structural publication only.

## enrollments

IMPLEMENTED Task 005.5B in 0011; approved D1-D4 synthetic enrollment/exploration/activity only; runtime denied; grading/mastery/readiness deferred. Actual snapshot/pin/lifecycle contract: [approved schema](../../docs/engineering/task-005.5B-schema-proposal.md). Source fields below remain evidence.

Owner: **career** (source label: learning); Versioned student role choices with one active enrollment. Plan 0011.

- PK: `id`. NOT NULL/PK columns: id, user_id, role_version_id, active, started_at.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE; role_version_id â†’ role_versions(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: None in source.
- Source indexes: one_active_enrollment WHERE active
- Proposed required indexes: user_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL; role_version_id â€” Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; self: user_id; generated fields remain server-only.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users, role_versions.
- Requirements: FR-02, FR-03, FR-26, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `put_career_enrollment`, `get_plans_current`, `post_plans`, `get_plans_plan_id`, `post_plans_plan_id_confirm`, `post_career_switch_preview`, `post_career_switch_confirm`.
- Review finding: Partial active index prevents two active rows but not stale switch activation; confirmation must lock/compare enrollment and preserve skill history.

## career_explorations

IMPLEMENTED Task 005.5B in 0011; approved D1-D4 synthetic enrollment/exploration/activity only; runtime denied; grading/mastery/readiness deferred. Append-only safe preview snapshots; no fit inference or career switching. Source fields below remain evidence.

Owner: **career** (source label: learning); Private interest answers and explainable fit recommendations. Plan 0011.

- PK: `id`. NOT NULL/PK columns: id, user_id, answers, recommendations, algorithm_version, created_at.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: user_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; self: user_id; generated fields remain server-only.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-02, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `post_career_explorations`.
- Review finding: Typed answers/recommendations and algorithm version validation absent; recommendations cannot assert aptitude or auto-enroll.

## content_items

Owner: **catalog** (source label: catalog); Stable licensed content identity across lesson/video/problem/paper/project kinds. Plan 0008.

- PK: `id`. NOT NULL/PK columns: id, kind, slug, created_at.
- FK/cardinality/delete: No outbound foreign keys.
- UNIQUE: slug
- CHECK: `kind IN ('lesson','video','visualizer','quiz','problem','paper','project','interview')`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: No additional candidate beyond source/PK/UNIQUE identified; reassess actual access paths.
- Classification/access: reviewed public reference projection; restricted drafts/review metadata; global reviewed reference; owner service/reviewer capability writes; published projection only.
- Retention/deletion: Retain published referenced versions while historical evidence depends on them; retire rather than overwrite. Redact person references and honor source licensing/withdrawal. Retention/deletion SLA not approved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: none.
- Requirements: FR-05, FR-06, FR-07, FR-08, FR-09, FR-17, FR-18, FR-21, FR-29, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_lessons`, `get_content_version_id`, `get_videos`, `get_visualizers`, `get_assessments`, `get_papers`, `get_papers_version_id`, `get_projects_recommended`, `post_projects`, `get_projects`, `post_projects_project_id_artifacts`, `post_admin_content`, `get_admin_content`, `patch_admin_content_version_id`, `post_admin_content_version_id_review`, `post_admin_content_version_id_publish`, `post_admin_content_version_id_rollback`, `post_admin_content_version_id_submit_review`.
- Review finding: Kind-to-payload schema and normalized slug policy pending; paper/project/interview are content kinds, not missing mandatory dedicated tables.

Task 005.4.3 implemented subset: catalog-owned content_items in 0008; strict payload/objective/map validation, separate semantic versions/revisions and draft-only lifecycle. Original source definitions above are preserved. Zero runtime/PUBLIC grants and no-policy RLS. See [actual schema and deviations](../../docs/engineering/task-005.4.3-report.md).

## content_versions

Owner: **catalog** (source label: catalog); Reviewed versioned payload and publishing state. Plan 0008.

- PK: `id`. NOT NULL/PK columns: id, item_id, version, title, body, license, state, created_at.
- FK/cardinality/delete: item_id → content_items(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default); author_id → app_users(id); child -> 0..1 parent; parent -> 0..N children; SET NULL
- UNIQUE: item_id,version
- CHECK: `state IN ('draft','review','approved','published','retired')`
- Source indexes: one_published_content WHERE state='published'; content_lookup
- Proposed required indexes: author_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: reviewed public reference projection; restricted drafts/review metadata; published catalog projection; author/reviewer references confer no access to student records.
- Retention/deletion: Retain published referenced versions while historical evidence depends on them; retire rather than overwrite. Redact person references and honor source licensing/withdrawal. Retention/deletion SLA not approved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users, content_items.
- Requirements: FR-05, FR-06, FR-07, FR-08, FR-09, FR-17, FR-18, FR-21, FR-29, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_lessons`, `get_content_version_id`, `get_videos`, `get_visualizers`, `get_assessments`, `get_papers`, `get_papers_version_id`, `get_projects_recommended`, `post_projects`, `get_projects`, `post_projects_project_id_artifacts`, `post_admin_content`, `get_admin_content`, `patch_admin_content_version_id`, `post_admin_content_version_id_review`, `post_admin_content_version_id_publish`, `post_admin_content_version_id_rollback`, `post_admin_content_version_id_submit_review`.
- Review finding: Positive version, typed per-kind body, kind/state governance and immutable publication need enforcement; role/graph review provenance gaps remain.

Task 005.4.3 implemented subset: catalog-owned content_versions in 0008; strict payload/objective/map validation, separate semantic versions/revisions and draft-only lifecycle. Original source definitions above are preserved. Zero runtime/PUBLIC grants and no-policy RLS. See [actual schema and deviations](../../docs/engineering/task-005.4.3-report.md).

## content_skills

Owner: **catalog** (source label: catalog); Content-version skill tags and weights. Plan 0008.

- PK: `content_version_id, skill_id`. NOT NULL/PK columns: content_version_id, skill_id, weight.
- FK/cardinality/delete: content_version_id → content_versions(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default); skill_id → skills(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `weight>0`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: skill_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: reviewed public reference projection; restricted drafts/review metadata; global reviewed reference; owner service/reviewer capability writes; published projection only.
- Retention/deletion: Retain published referenced versions while historical evidence depends on them; retire rather than overwrite. Redact person references and honor source licensing/withdrawal. Retention/deletion SLA not approved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: content_versions, skills.
- Requirements: FR-04, FR-05, FR-09, FR-17, FR-18, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_lessons`, `get_content_version_id`, `get_assessments`, `get_papers`, `get_papers_version_id`, `get_projects_recommended`, `post_projects`, `get_projects`, `post_projects_project_id_artifacts`.
- Review finding: Validate intended single primary assessment skill or explicit rubric weights; positive tag weight is not source-grade provenance.

Task 005.4.3 implemented subset: catalog-owned content_skills in 0008; strict payload/objective/map validation, separate semantic versions/revisions and draft-only lifecycle. Original source definitions above are preserved. Zero runtime/PUBLIC grants and no-policy RLS. See [actual schema and deviations](../../docs/engineering/task-005.4.3-report.md).

## content_reviews

Owner: **catalog** (source label: catalog); Independent reviewer approve/reject records. Plan 0009.

- PK: `id`. NOT NULL/PK columns: id, version_id, decision, notes, created_at.
- FK/cardinality/delete: version_id → content_versions(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default); reviewer_id → app_users(id); child -> 0..1 parent; parent -> 0..N children; SET NULL
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `decision IN ('approve','reject')`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: version_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL; reviewer_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: reviewed public reference projection; restricted drafts/review metadata; reviewer_id is provenance, not student ownership; author != reviewer; approval bound to exact version.
- Retention/deletion: Retain published referenced versions while historical evidence depends on them; retire rather than overwrite. Redact person references and honor source licensing/withdrawal. Retention/deletion SLA not approved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users, content_versions.
- Requirements: FR-05, FR-29, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `post_admin_content`, `get_admin_content`, `patch_admin_content_version_id`, `post_admin_content_version_id_review`, `post_admin_content_version_id_publish`, `post_admin_content_version_id_rollback`, `post_admin_content_version_id_submit_review`.
- Review finding: Independent reviewer check is cross-row; source does not bind immutable reviewed payload hash or prevent subsequent draft edits invalidating approval.

Task 005.4.4 implemented: catalog-owned content_reviews in 0009; original ownership retained. Source details above remain evidence. Typed bounded material, revision/hash-bound governance and runtime/PUBLIC denial are implemented; [report](../../docs/engineering/task-005.4.4-report.md) records actual schema/deviations. No live grading, execution, upload or production publication.

## assets

Owner: **catalog** (source label: catalog); Licensed object metadata, checksums and media types. Plan 0009.

- PK: `id`. NOT NULL/PK columns: id, version_id, kind, object_key, mime_type, sha256, license.
- FK/cardinality/delete: version_id → content_versions(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: object_key
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: version_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: reviewed public reference projection; restricted drafts/review metadata; version_id -> content_versions; public projection only after reviewed publication; object keys private.
- Retention/deletion: Retain published referenced versions while historical evidence depends on them; retire rather than overwrite. Redact person references and honor source licensing/withdrawal. Retention/deletion SLA not approved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: content_versions.
- Requirements: FR-05, FR-06, FR-17, FR-29, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_content_version_id`, `post_uploads`, `post_admin_content`, `get_admin_content`, `patch_admin_content_version_id`, `post_admin_content_version_id_review`, `post_admin_content_version_id_publish`, `post_admin_content_version_id_rollback`, `post_admin_content_version_id_submit_review`.
- Review finding: Validate MIME/size/checksum format, quarantine/verified upload state, license and source ownership; no verified-size/status columns in source.

Task 005.4.4 implemented: catalog-owned assets in 0009; original ownership retained. Source details above remain evidence. Typed bounded material, revision/hash-bound governance and runtime/PUBLIC denial are implemented; [report](../../docs/engineering/task-005.4.4-report.md) records actual schema/deviations. No live grading, execution, upload or production publication.

## question_keys

Owner: **learning** (source label: private); Private version-bound scoring specification. Plan 0009.

- PK: `version_id`. NOT NULL/PK columns: version_id, scoring_spec.
- FK/cardinality/delete: version_id → content_versions(id); child -> exactly 1 parent; parent -> 0..1 child; NO ACTION (source default)
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: No additional candidate beyond source/PK/UNIQUE identified; reassess actual access paths.
- Classification/access: restricted scoring secrets and hidden tests; version_id -> content_versions; scorer/authorized reviewer only, never student/catalog API projection.
- Retention/deletion: Retain published referenced versions while historical evidence depends on them; retire rather than overwrite. Redact person references and honor source licensing/withdrawal. Retention/deletion SLA not approved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: content_versions.
- Requirements: FR-09, FR-29, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `post_attempts`, `get_attempts_attempt_id`, `put_admin_questions_version_id_key`, `post_attempts_attempt_id_hint`.
- Review finding: Typed immutable scorer schema and private DB grants required; source only revokes PUBLIC, current provisioner would grant app DML.

Task 005.4.4 implemented: learning-owned question_keys in 0009; original ownership retained. Source details above remain evidence. Typed bounded material, revision/hash-bound governance and runtime/PUBLIC denial are implemented; [report](../../docs/engineering/task-005.4.4-report.md) records actual schema/deviations. No live grading, execution, upload or production publication.

## judge_cases

Owner: **coding** (source label: private); Version-bound visible and hidden judge fixtures. Plan 0009.

- PK: `id`. NOT NULL/PK columns: id, version_id, ordinal, is_public, input, expected_output.
- FK/cardinality/delete: version_id → content_versions(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: version_id,ordinal
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: No additional candidate beyond source/PK/UNIQUE identified; reassess actual access paths.
- Classification/access: restricted scoring secrets and hidden tests; version_id -> content_versions; scorer/broker only; public samples via separate allowed projection.
- Retention/deletion: Retain published referenced versions while historical evidence depends on them; retire rather than overwrite. Redact person references and honor source licensing/withdrawal. Retention/deletion SLA not approved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: content_versions.
- Requirements: FR-08, FR-29, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `post_runs`, `get_runs_run_id`, `delete_runs_run_id`, `put_admin_problems_version_id_cases`.
- Review finding: Nonnegative ordinal, hidden-case response projection and immutable test-version hash needed; public flag does not authorize reading expected hidden output.

Task 005.4.4 implemented: coding-owned judge_cases in 0009; original ownership retained. Source details above remain evidence. Typed bounded material, revision/hash-bound governance and runtime/PUBLIC denial are implemented; [report](../../docs/engineering/task-005.4.4-report.md) records actual schema/deviations. No live grading, execution, upload or production publication.

## lesson_progress

IMPLEMENTED Task 005.5B in 0011; approved D1-D4 synthetic enrollment/exploration/activity only; runtime denied; grading/mastery/readiness deferred. Composite user/version identity, bounded per-kind state, revision and activity counters; see [contract](../../docs/architecture/student-learning.md). Source fields below remain evidence.

Owner: **learning** (source label: learning); Owned lesson activity, separate from assessed mastery. Plan 0011.

- PK: `user_id, version_id`. NOT NULL/PK columns: user_id, version_id, status, updated_at.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE; version_id â†’ content_versions(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `status IN ('started','completed')`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: version_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; self: user_id; generated fields remain server-only.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users, content_versions.
- Requirements: FR-05, FR-09, FR-13, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `post_lesson_progress`.
- Review finding: No activity-based mastery; validate published lesson kind and latest status/version concurrency, not arbitrary content.

## attempts

IMPLEMENTED Task 005.5C in 0012; internal synthetic assessment attempt lifecycle, exact content/review pins, deterministic quiz scoring and atomic progress sync; runtime/PUBLIC denied; AI grading, public endpoints and mastery admission deferred. See [Task 005.5C report](../../docs/engineering/task-005.5C-report.md). Source fields below remain evidence.

Owner: **learning** (source label: learning); Owned answers, grading state, assistance and score. Plan 0012.

- PK: `id`. NOT NULL/PK columns: id, user_id, version_id, mode, answer, hints_used, independent, state, created_at.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE; version_id â†’ content_versions(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `mode IN ('practice','diagnostic','independent','revision')`; `hints_used>=0`; `state IN ('queued','graded','failed')`; `score BETWEEN 0 AND 1`
- Source indexes: attempts_user_time
- Proposed required indexes: version_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; self: user_id; generated fields remain server-only.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users, content_versions.
- Requirements: FR-09, FR-13, FR-14, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_assessments`, `post_attempts`, `get_attempts_attempt_id`, `post_attempts_attempt_id_hint`.
- Review finding: Submit-only states do not model start/hint lifecycle; client mode/independent cannot confer eligibility. Add approved grading/version/terminal invariants.

## code_runs

IMPLEMENTED Task 005.5C in 0012; coding-owned validated submission metadata, composite `(attempt_id, user_id, version_id)` binding and cancellation boundary; untrusted code execution explicitly deferred/unavailable (`DEC-007`). Source fields below remain evidence.

Owner: **coding** (source label: learning); Owned code source reference, attempt linkage and sanitized terminal verdict. Plan 0012.

- PK: `id`. NOT NULL/PK columns: id, user_id, version_id, mode, language, source_key, state, created_at.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE; version_id â†’ content_versions(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default); attempt_id â†’ attempts(id); child -> 0..1 parent; parent -> 0..1 child; CASCADE
- UNIQUE: attempt_id
- CHECK: `mode IN ('custom','sample','submit')`; `state IN ('queued','running','succeeded','failed','cancelled')`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: user_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL; version_id â€” Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; self: user_id; generated fields remain server-only.
- Retention/deletion: Source proposal: code blobs 30 days unless saved; row/evidence provenance retention separately approved. Delete blob before dropping its reference; account erasure must not leave source objects. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users, attempts, content_versions.
- Requirements: FR-08, FR-09, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `post_runs`, `get_runs_run_id`, `delete_runs_run_id`.
- Review finding: Composite user/attempt/version binding, source-size/language limits, broker job/result identity and cancel race rules missing; state string is not a sandbox.

## evidence_events

Task 005.5D implements the [approved D1-D5 reconciliation](../../docs/engineering/task-005.5D-schema-proposal.md)
for this table, model_versions and skill_estimates in 0013. These three tables are
intelligence-owned with closed runtime access. [Architecture](../../docs/architecture/evidence-mastery.md)
and [report](../../docs/engineering/task-005.5D-report.md) describe the actual added
fields/constraints and verification. The original source inventory below is retained
as historical evidence, not a replacement for the approved implemented schema.

Owner: **intelligence** (source label: learning); Canonical accepted independent evidence and source deduplication. Plan 0013.

- PK: `id`. NOT NULL/PK columns: id, user_id, skill_id, source_type, source_id, correct, independent, occurred_at.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE; skill_id â†’ skills(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default); attempt_id â†’ attempts(id); child -> 0..1 parent; parent -> 0..N children; CASCADE; item_id â†’ content_items(id); child -> 0..1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: user_id,skill_id,source_type,source_id
- CHECK: `source_type IN ('assessment','judge','project_review')`
- Source indexes: one_independent_item WHERE independent AND item_id IS NOT NULL; evidence_replay
- Proposed required indexes: skill_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL; attempt_id â€” Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL; item_id â€” Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; self: user_id; generated fields remain server-only.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users, attempts, content_items, skills.
- Requirements: FR-09, FR-13, FR-18, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `post_attempts`, `get_attempts_attempt_id`, `post_runs`, `get_runs_run_id`, `delete_runs_run_id`, `get_mastery`, `post_admin_project_artifacts_artifact_id_review`, `post_attempts_attempt_id_hint`.
- Review finding: Nullable item_id bypasses independent-item partial index; polymorphic source_id has no FK; exact content/scorer/review provenance missing. Define correction/revocation, not mutable score rewrites.

## model_versions

Owner: **intelligence** (source label: intelligence); Immutable algorithm/prompt/model configuration versions without secrets. Plan 0013.

- PK: `id`. NOT NULL/PK columns: id, family, version, config, created_at.
- FK/cardinality/delete: No outbound foreign keys.
- UNIQUE: family,version
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: No additional candidate beyond source/PK/UNIQUE identified; reassess actual access paths.
- Classification/access: restricted operational/model or licensed corpus data; published projection only; global immutable version definition; restricted config writes, no provider secrets in config.
- Retention/deletion: Retain published referenced versions while historical evidence depends on them; retire rather than overwrite. Redact person references and honor source licensing/withdrawal. Retention/deletion SLA not approved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: none.
- Requirements: FR-11, FR-13, FR-15, FR-19, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_mastery`, `get_reports`, `get_career_readiness_role_version_id`, `get_mentor_conversations`, `post_mentor_conversations`, `get_mentor_conversations_conversation_id_messages`, `post_mentor_conversations_conversation_id_stream`, `delete_mentor_conversations_conversation_id`, `post_mentor_voice_session`.
- Review finding: Version registry lacks evaluated/active/rollback lifecycle and secret-free typed config; model entries are not trained models.

## skill_estimates

Owner: **intelligence** (source label: intelligence); Rebuildable per-student/skill/model mastery projections. Plan 0013.

- PK: `user_id, skill_id, model_id`. NOT NULL/PK columns: user_id, skill_id, model_id, evidence_count, distinct_items, last_event_seq, updated_at.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE; skill_id â†’ skills(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default); model_id â†’ model_versions(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `probability BETWEEN 0 AND 1`; `evidence_count>=0`; `distinct_items>=0`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: skill_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL; model_id â€” Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; self: user_id; generated fields remain server-only.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users, model_versions, skills.
- Requirements: FR-13, FR-19, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_mastery`, `get_career_readiness_role_version_id`.
- Review finding: Prevent student/LLM writes; null for unknown; enforce distinct_items <= evidence_count, nonnegative replay cursor and stale-event/model replay policy.

## revision_states

Owner: **intelligence** (source label: intelligence); Versioned review interval/due projection from accepted evidence. Plan 0014.

- PK: `user_id, skill_id`. NOT NULL/PK columns: user_id, skill_id, due_at, interval_days, algorithm_version.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE; skill_id â†’ skills(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default); last_event_id â†’ evidence_events(id); child -> 0..1 parent; parent -> 0..N children; SET NULL
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `interval_days>=1`
- Source indexes: revision_due
- Proposed required indexes: skill_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL; last_event_id â€” Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; self: user_id; generated fields remain server-only.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users, evidence_events, skills.
- Requirements: FR-14, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_reviews`, `patch_reviews_skill_id`.
- Review finding: last_event_id must match user and skill; due interval/version is derived, rescheduling must not generate mastery evidence.

## availability

Owner: **planning** (source label: planning); Student weekly local-time study windows. Plan 0015.

- PK: `id`. NOT NULL/PK columns: id, user_id, weekday, start_local, end_local.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `weekday BETWEEN 0 AND 6`; `start_local<end_local`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: user_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; self: user_id; generated fields remain server-only.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-01, FR-16, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_availability`, `put_availability`, `get_plans_current`, `post_plans`, `get_plans_plan_id`, `post_plans_plan_id_confirm`.
- Review finding: Timezone is stored elsewhere; no uniqueness/nonoverlap or compare revision; crossing-midnight input policy must be frozen.

## commitments

Owner: **planning** (source label: planning); Owned fixed class/exam/rest/deadline blocks. Plan 0015.

- PK: `id`. NOT NULL/PK columns: id, user_id, kind, title, starts_at, ends_at.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `kind IN ('class','exam','rest','personal','deadline')`; `starts_at<ends_at`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: user_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; self: user_id; generated fields remain server-only.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-16, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_commitments`, `post_commitments`, `delete_commitments_commitment_id`, `get_plans_current`, `post_plans`, `get_plans_plan_id`, `post_plans_plan_id_confirm`.
- Review finding: Validate owner/type/timezone and repeated-event semantics; reversed endpoints CHECK alone does not ensure calendar capacity.

## plan_versions

Owner: **planning** (source label: planning); Immutable candidate/active/superseded plan snapshots. Plan 0015.

- PK: `id`. NOT NULL/PK columns: id, user_id, enrollment_id, graph_id, version, state, reason, input_hash, unscheduled_skill_ids, created_at.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE; enrollment_id â†’ enrollments(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE; graph_id â†’ graph_versions(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default); model_id â†’ model_versions(id); child -> 0..1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: user_id,version
- CHECK: `state IN ('draft','active','superseded')`
- Source indexes: one_active_plan WHERE state='active'
- Proposed required indexes: enrollment_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL; graph_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL; model_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; self: user_id; generated fields remain server-only.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users, enrollments, graph_versions, model_versions.
- Requirements: FR-03, FR-10, FR-16, FR-26, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_plans_current`, `post_plans`, `get_plans_plan_id`, `post_plans_plan_id_confirm`, `post_career_switch_preview`, `post_career_switch_confirm`.
- Review finding: enrollment_id can belong to another user; unscheduled_skill_ids array lacks FKs; positive version and trusted input-hash/version set pending.

## plan_tasks

Owner: **planning** (source label: planning); Version-bound scheduled actions with mutable operational status. Plan 0015.

- PK: `id`. NOT NULL/PK columns: id, plan_id, kind, starts_at, ends_at, state, reason.
- FK/cardinality/delete: plan_id → plan_versions(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE; skill_id → skills(id); child -> 0..1 parent; parent -> 0..N children; NO ACTION (source default); version_id → content_versions(id); child -> 0..1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `state IN ('pending','done','skipped')`; `starts_at<ends_at`
- Source indexes: plans_tasks_time
- Proposed required indexes: skill_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL; version_id â€” Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; global reviewed reference; owner service/reviewer capability writes; published projection only.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: content_versions, plan_versions, skills.
- Requirements: FR-10, FR-16, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_plans_current`, `post_plans`, `get_plans_plan_id`, `post_plans_plan_id_confirm`, `patch_tasks_task_id`.
- Review finding: No overlap/capacity/prerequisite enforcement; kind/state/content compatibility and historical-task mutability need specification.

## weekly_reports

Owner: **intelligence** (source label: intelligence); Private week/model/revision score breakdown and coverage. Plan 0014.

- PK: `id`. NOT NULL/PK columns: id, user_id, week_start, revision, breakdown, created_at.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE; model_id â†’ model_versions(id); child -> 0..1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: user_id,week_start,revision
- CHECK: `score BETWEEN 0 AND 100`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: model_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; self: user_id; generated fields remain server-only.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users, model_versions.
- Requirements: FR-15, FR-19, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_reports`.
- Review finding: Positive revision/local Monday week and model/coverage comparability absent; source scoring field is guidance, never ranking.

## curriculum_subjects

IMPLEMENTED Task 005.7C C1-C5 in 0017. The [approved contract](../../docs/architecture/curriculum-integration.md)
stores one immutable row per subject
version. lineage_id is the stable subject identity; skill_count seals the mapping set.
All FKs use NO ACTION and runtime access is denied.
The source fields and constraints below are retained for comparison.

Owner: **campus** (source label: campus); Either student-owned or institution-owned subject mapping versions. Plan 0017.

- PK: `id`. NOT NULL/PK columns: id, title, version.
- FK/cardinality/delete: institution_id → institutions(id); child -> 0..1 parent; parent -> 0..N children; NO ACTION (source default); user_id → app_users(id); child -> 0..1 parent; parent -> 0..N children; CASCADE
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `term BETWEEN 1 AND 8`; `(institution_id IS NULL)<>(user_id IS NULL)`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: institution_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL; user_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; XOR user_id / institution_id; student self mapping or explicit institution management permission.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users, institutions.
- Requirements: FR-04, FR-25, FR-28, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_curriculum_subjects`, `post_curriculum_subjects`, `get_campus_institution_id_aggregate`.
- Review finding: XOR ownership exists, but stable subject identity/version uniqueness and institution membership/import lifecycle incomplete.

## subject_skills

IMPLEMENTED Task 005.7C C1-C5 in 0017. The [approved contract](../../docs/architecture/curriculum-integration.md)
stores explicit associations that
cannot be changed after the subject version commits. Both FKs use NO ACTION and
runtime access is denied.
The source fields and constraints below are retained for comparison.

Owner: **campus** (source label: campus); Subject version to stable skill association. Plan 0017.

- PK: `subject_id, skill_id`. NOT NULL/PK columns: subject_id, skill_id.
- FK/cardinality/delete: subject_id → curriculum_subjects(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE; skill_id → skills(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: skill_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; subject_id -> curriculum_subjects; inherit exactly one student/institution scope.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: curriculum_subjects, skills.
- Requirements: FR-04, FR-25, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_curriculum_subjects`, `post_curriculum_subjects`.
- Review finding: Enforce source owner scope through parent mapping and correct skill retirement/version compatibility.

## conversations

Owner: **mentor** (source label: mentor); Private student mentor thread identity and mode. Plan 0023.

- PK: `id`. NOT NULL/PK columns: id, user_id, mode, created_at.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: user_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; self: user_id; generated fields remain server-only.
- Retention/deletion: Source proposal: history until user deletes; erase thread/messages and authorized provider artifacts, then honor backup expiry. Numeric completion SLA and vendor retention unapproved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-11, FR-12, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_mentor_conversations`, `post_mentor_conversations`, `get_mentor_conversations_conversation_id_messages`, `post_mentor_conversations_conversation_id_stream`, `delete_mentor_conversations_conversation_id`.
- Review finding: Define allowed mode/consent and deletion/export completion semantics before voice/private history.

## messages

Owner: **mentor** (source label: mentor); Private conversation text, citations and generation provenance. Plan 0023.

- PK: `id`. NOT NULL/PK columns: id, conversation_id, speaker, body, citations, created_at.
- FK/cardinality/delete: conversation_id → conversations(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE; model_id → model_versions(id); child -> 0..1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `speaker IN ('user','assistant')`
- Source indexes: mentor_client_message WHERE client_message_id IS NOT NULL; messages_thread
- Proposed required indexes: model_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; conversation_id -> conversations.user_id; model/speaker/citations are server controlled.
- Retention/deletion: Source proposal: history until user deletes; erase thread/messages and authorized provider artifacts, then honor backup expiry. Numeric completion SLA and vendor retention unapproved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: conversations, model_versions.
- Requirements: FR-11, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_mentor_conversations`, `post_mentor_conversations`, `get_mentor_conversations_conversation_id_messages`, `post_mentor_conversations_conversation_id_stream`, `delete_mentor_conversations_conversation_id`.
- Review finding: client_message_id/speaker uniqueness semantics, assistant-only validated citations, bounded body and immutable final persistence need freeze.

## switch_previews

IMPLEMENTED Task 005.7B S1-S3 in 0016. The [approved contract](../../docs/architecture/career-switching.md)
uses NO ACTION for both FKs, owner/expiry/id and role-version indexes, immutable
bounded JSONB, trusted expiry and one consumption. Runtime access is denied.
The source fields and constraints below are retained for comparison.

Owner: **career** (source label: career); Expiring owner-bound target-role/input-hash previews. Plan 0016.

- PK: `id`. NOT NULL/PK columns: id, user_id, role_version_id, input_hash, result, expires_at.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE; role_version_id â†’ role_versions(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: user_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL; role_version_id â€” Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; self: user_id; generated fields remain server-only.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users, role_versions.
- Requirements: FR-26, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `post_career_switch_preview`, `post_career_switch_confirm`.
- Review finding: Verify target role, owner, expiry, single consumption and current input hash under lock; stale preview must not mutate plans/enrollment.

## document_chunks

Owner: **retrieval** (source label: mentor); Licensed content-version chunks and embedding-model outputs. Plan 0024.

- PK: `id`. NOT NULL/PK columns: id, version_id, ordinal, section_label, body, embedding_model.
- FK/cardinality/delete: version_id → content_versions(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: version_id,ordinal,embedding_model
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: No additional candidate beyond source/PK/UNIQUE identified; reassess actual access paths.
- Classification/access: restricted operational/model or licensed corpus data; published projection only; version_id -> published content_versions; global licensed corpus only; no student-private upload owner exists.
- Retention/deletion: Retain published referenced versions while historical evidence depends on them; retire rather than overwrite. Redact person references and honor source licensing/withdrawal. Retention/deletion SLA not approved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: content_versions.
- Requirements: FR-11, FR-17, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_mentor_conversations`, `post_mentor_conversations`, `get_mentor_conversations_conversation_id_messages`, `post_mentor_conversations_conversation_id_stream`, `delete_mentor_conversations_conversation_id`, `post_mentor_voice_session`, `get_papers`, `get_papers_version_id`.
- Review finding: 768 dimensions unapproved; no license/checksum/activation fields beyond parent body; no private owner column. Do not mix private uploaded documents into shared corpus.

## project_enrollments

Owner: **projects** (source label: career); **IMPLEMENTED in `0018_projects`** (Task 005.8A, J1–J8 approved with conditions; runtime access denied, `NO ACTION` FKs, no-policy RLS). Owned selected project template and workspace state. Plan 0018.

- PK: `id`. NOT NULL/PK columns: id, user_id, version_id, content_item_id, content_fingerprint, content_review_revision, graph_version_id, state, revision, command_id, command_fingerprint, created_at, updated_at.
- FK/cardinality/delete: `user_id -> app_users(id)`, `version_id -> content_versions(id)`, `content_item_id -> content_items(id)`, `career_enrollment_id -> enrollments(id)`, `role_version_id -> role_versions(id)`, `graph_version_id -> graph_versions(id)`; all `ON DELETE NO ACTION` (implemented deviation from source `CASCADE`).
- UNIQUE / partial UNIQUE: `(id, user_id, version_id)`, `(user_id, command_id)`, partial unique active index `(user_id, content_item_id) WHERE state = 'active'`.
- CHECK / guards: `state IN ('active','completed','cancelled')`, positive revisions, 64-hex fingerprints, terminal timestamp ordering, invoker guard pinning content/rubric/graph and requiring approved artifacts across all milestones on `completed`.
- Indexes: `(user_id, created_at, id)`, `(version_id)`, `(content_item_id)`, `(career_enrollment_id)`, `(role_version_id)`, `(graph_version_id)`.
- Classification/access: restricted student/person-linked data; self: `user_id`; RLS enabled with zero policies; zero `PUBLIC`/`lockin_app` grants.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003.
- Migration parents: app_users, content_versions, content_items, graph_versions (optional enrollments, role_versions).
- Requirements: FR-18, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_projects_recommended`, `post_projects`, `get_projects`, `post_projects_project_id_artifacts`.
- Review finding: Resolved for `0018_projects` synthetic internal foundation; J9 uses Operations lifecycle events. Public endpoints, uploads and runtime grants remain deferred.

## project_artifacts

Owner: **projects** (source label: career); **IMPLEMENTED in `0018_projects`** (Task 005.8A, J1–J8 approved with conditions; runtime access denied, `NO ACTION` FKs, no-policy RLS). Submitted milestone artifacts with one frozen reviewer outcome per submission. Plan 0018.

- PK: `id`. NOT NULL/PK columns: id, enrollment_id, user_id, version_id, milestone_key, submission_ordinal, content_fingerprint, submitted_at, review_state, revision, command_id, command_fingerprint.
- FK/cardinality/delete: composite `(enrollment_id, user_id, version_id) -> project_enrollments(id, user_id, version_id)`, `enrollment_id -> project_enrollments(id)`, `user_id -> app_users(id)`, `version_id -> content_versions(id)`, `reviewer_id -> app_users(id)`; all `ON DELETE NO ACTION` (implemented deviation from source `CASCADE`/`SET NULL`).
- UNIQUE: `(enrollment_id, milestone_key, submission_ordinal)`, `(user_id, command_id)`.
- CHECK / guards: at least one metadata-only deliverable (`object_key`, unfetched `https://` `external_url`, or `deliverable_summary`), single-shot freeze-once `pending` (`revision 1`) -> `approved|rejected` (`revision 2`), distinct active `reviewer`/`admin`, exact rubric/content fingerprint match, `DELETE`/`TRUNCATE` forbidden.
- Indexes: `(enrollment_id, submitted_at, id)`, `(user_id)`, `(version_id)`, `(reviewer_id)`.
- Classification/access: restricted student/person-linked data; `enrollment_id -> project_enrollments.user_id`; reviewer cannot review own artifact; RLS enabled with zero policies; zero `PUBLIC`/`lockin_app` grants.
- Retention/deletion: Quarantine temporary uploads (source proposal 24h); saved artifacts require approved retention. No uploads or object storage exist in Task 005.8A; completion SLA unresolved.
- Migration parents: app_users, project_enrollments, content_versions.
- Requirements: FR-18, FR-20, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_projects_recommended`, `post_projects`, `get_projects`, `post_projects_project_id_artifacts`, `post_uploads`, `post_admin_project_artifacts_artifact_id_review`.
- Review finding: Resolved for `0018_projects` metadata-only submissions and synthetic rubric review; J9 guards enforce 10 per milestone and 100 per enrollment. Uploads, external URL verification, mastery evidence emission and public endpoints remain deferred.

## integrations

Owner: **integrations** (source label: career); Opted-in provider connection and encrypted-token secret reference. Implemented in 0020 for synthetic fixtures. Source fields below preserve the original contract.

- PK: `id`. NOT NULL/PK columns: id, user_id, provider, encrypted_token_ref, scopes.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE
- UNIQUE: user_id,provider
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: No additional candidate beyond source/PK/UNIQUE identified; reassess actual access paths.
- Classification/access: restricted secret/capability references; no plaintext tokens; self: user_id; generated fields remain server-only.
- Retention/deletion: Revoke vendor tokens and delete secret-store objects on disconnect/erasure, then redact metadata. Exact retry/SLA and minimal audit retention unapproved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-20, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `post_integrations_github_connect`, `get_integrations_github_repos`, `put_integrations_github_repos`, `delete_integrations_github`, `github_oauth_callback`.
- Review finding: Provider/state/scopes contract and secret-store lifecycle pending; encrypted_token_ref must be a reference, never encrypted token contents exposed to client. Task 005.8C implements 0020 with NULL reference and empty scopes. Stable subject and consent binding. Terminal revocation.

## repository_links

Owner: **integrations** (source label: career); User-selected provider repository metadata, not authorship proof. Implemented in 0020 for synthetic fixtures. Source fields below preserve the original contract.

- PK: `id`. NOT NULL/PK columns: id, integration_id, provider_repo_id, metadata.
- FK/cardinality/delete: integration_id → integrations(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE
- UNIQUE: integration_id,provider_repo_id
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: No additional candidate beyond source/PK/UNIQUE identified; reassess actual access paths.
- Classification/access: restricted student/person-linked data; integration_id -> integrations.user_id; require opted-in repository and unrevoked connection.
- Retention/deletion: Revoke vendor tokens and delete secret-store objects on disconnect/erasure, then redact metadata. Exact retry/SLA and minimal audit retention unapproved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: integrations.
- Requirements: FR-20, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_integrations_github_repos`, `put_integrations_github_repos`.
- Review finding: Provider repo ID belongs to authorized connection; never infer authorship; private ingestion opt-in and freshness metadata bounded. Task 005.8C implements typed selected observations and access checks. Attribution and receipts use the approved extensions.

See the [approved extensions](approved-extensions.json) for Integrations-owned
github_commands and github_activities. The [0020 contract](../../docs/engineering/task-005.8C-proposal.md)
replaces CASCADE with NO ACTION and adds the Projects-owned private snapshot.

## interview_sessions

Owner: **career** (source label: career); Private technical/HR rubric feedback and transcript reference. Plan 0021.

- PK: `id`. NOT NULL/PK columns: id, user_id, kind, state, created_at.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE; role_version_id â†’ role_versions(id); child -> 0..1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `kind IN ('technical','hr')`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: user_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL; role_version_id â€” Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; self: user_id; generated fields remain server-only.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users, role_versions.
- Requirements: FR-21, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `post_interviews`, `post_interviews_interview_id_answers`, `delete_interviews_interview_id`.
- Review finding: Open state/feedback and transcript retention need typed rubric lifecycle and reload contract; no direct mastery credit.

## opportunities

Owner: **career** (source label: career); Curated permitted opportunity metadata and freshness. Plan 0021.

- PK: `id`. NOT NULL/PK columns: id, title, kind, source_url, eligibility, checked_at, state.
- FK/cardinality/delete: No outbound foreign keys.
- UNIQUE: source_url
- CHECK: `state IN ('draft','published','expired')`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: state,closes_at,id — Proposed freshness/filter pagination; query/NULL order contract pending
- Classification/access: public curated metadata; restricted drafts; global published projection; curation worker/admin writes; bookmarks remain private.
- Retention/deletion: Retain published referenced versions while historical evidence depends on them; retire rather than overwrite. Redact person references and honor source licensing/withdrawal. Retention/deletion SLA not approved. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: none.
- Requirements: FR-22, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_opportunities`, `put_opportunities_opportunity_id_saved`, `delete_opportunities_opportunity_id_saved`.
- Review finding: Eligibility JSON, freshness/deadline/expiry invariants and permitted-source workflow incomplete; no student writes to curated source.

## saved_opportunities

Owner: **career** (source label: career); Owned opportunity bookmarks. Plan 0021.

- PK: `user_id, opportunity_id`. NOT NULL/PK columns: user_id, opportunity_id.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE; opportunity_id â†’ opportunities(id); child -> exactly 1 parent; parent -> 0..N children; NO ACTION (source default)
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: opportunity_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; self: user_id; generated fields remain server-only.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users, opportunities.
- Requirements: FR-22, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_opportunities`, `put_opportunities_opportunity_id_saved`, `delete_opportunities_opportunity_id_saved`.
- Review finding: Owned bookmark only; source missing explicit timestamp for cursor ordering if UI offers pagination.

## portfolio_artifacts

Owner: **projects** (source label: career); Owned provenance-labelled evidence/project presentation. **IMPLEMENTED in `0019_portfolio_resume` (Task 005.8B)**.

- PK: `id`. NOT NULL/PK columns: id, user_id, title, description, provenance, verification_basis, visibility, publication_intent, state, revision, command_id, command_fingerprint, created_at, updated_at.
- FK/cardinality/delete: `user_id` → `app_users(id)`; `evidence_id` → `evidence_events(id)` (nullable); `project_artifact_id` → `project_artifacts(id)` (nullable); `project_enrollment_id` → `project_enrollments(id)` (nullable); `pinned_content_version_id` → `content_versions(id)` (nullable); all `ON DELETE NO ACTION` (approved deviation from source `CASCADE`/`SET NULL` to protect historical provenance).
- UNIQUE: `(id, user_id)` (composite FK target for `share_links`); `(user_id, command_id)` (permanent idempotency).
- CHECK: `visibility IN ('private','shared')`; `publication_intent IN ('private','share_requested')`; `state IN ('active','archived')`; `provenance IN ('self_reported','reviewed','assessed')`; bounded `title` (`1..200`), `description` (`1..2000`), disjoint optional sources (`evidence_id` XOR `project_artifact_id`/`project_enrollment_id`), exact `verification_basis` pairings, `revision >= 1`, `command_fingerprint` lowercase 64-hex, `archived_at` consistency.
- Guards/RLS/grants: `SECURITY INVOKER` trigger `lockin.guard_portfolio_artifact()` (`search_path = pg_catalog, lockin`) enforces server-derived provenance, same-owner binding to `evidence_events` and `project_artifacts`/`project_enrollments`, pinned content/fingerprint matching, immutable identity/source fields, `active -> archived` lifecycle, and blocks `DELETE`/`TRUNCATE`. No-policy RLS (`relforcerowsecurity = false`); zero `PUBLIC`/`lockin_app` grants.
- Migration parents: `app_users`, `evidence_events`, `project_artifacts`, `project_enrollments`, `content_versions`.
- Requirements: FR-27, NFR-01, NFR-03, NFR-04, NFR-06, NFR-08. API operation IDs remain deferred (internal services only).

## share_links

Owner: **projects** (source label: career); Hashed revocable expiring portfolio capabilities. **IMPLEMENTED in `0019_portfolio_resume` (Task 005.8B)**.

- PK: `id`. NOT NULL/PK columns: id, artifact_id, user_id, token_hash, consent_event_id, consent_revision, consent_policy_version, expires_at, command_id, command_fingerprint, created_at.
- FK/cardinality/delete: `(artifact_id, user_id)` → `portfolio_artifacts(id, user_id)`; `user_id` → `app_users(id)`; `consent_event_id` → `consents(id)`; `artifact_id` (via composite); all `ON DELETE NO ACTION` (approved deviation from source `CASCADE`).
- UNIQUE: `token_hash` (lowercase 64-hex SHA-256); `(user_id, command_id)` (permanent idempotency).
- CHECK: `token_hash` and `command_fingerprint` lowercase 64-hex; `consent_revision >= 1`; `expires_at > created_at` and TTL `60s..30d`; `revoked_at` consistency.
- Guards/RLS/grants: `SECURITY INVOKER` trigger `lockin.guard_share_link()` (`search_path = pg_catalog, lockin`) enforces immutable identity/hash/consent binding, single-shot revocation (`revoked_at` cannot be cleared or mutated), and blocks `DELETE`/`TRUNCATE`. No-policy RLS (`relforcerowsecurity = false`); zero `PUBLIC`/`lockin_app` grants. Plaintext tokens are never stored; exact replays return `raw_token = None`.
- Migration parents: `portfolio_artifacts`, `app_users`, `consents`.
- Requirements: FR-27, NFR-01, NFR-03, NFR-04, NFR-06, NFR-08. Public routes/URL resolver remain disabled.

## resume_drafts

Owner: **career** (source label: career); Owned versioned factual resume documents. **IMPLEMENTED in `0019_portfolio_resume` (Task 005.8B)**.

- PK: `id`. NOT NULL/PK columns: id, lineage_id, version, user_id, title, template_id, algorithm_version, body_schema_version, body, body_fingerprint, state, revision, command_id, command_fingerprint, created_at, updated_at.
- FK/cardinality/delete: `user_id` → `app_users(id)`; `career_enrollment_id` → `career_enrollments(id)` (nullable); `(role_version_id, graph_version_id)` paired optional FKs to `role_versions(id)` and `graph_versions(id)`; `model_id` → `model_versions(id)` (nullable); all `ON DELETE NO ACTION` (approved deviation from source `CASCADE`).
- UNIQUE: `(lineage_id, version)`; `(user_id, command_id)` (permanent idempotency).
- CHECK: `version >= 1`, `(version = 1) = (lineage_id = id)`, `state IN ('draft','finalized')`, `finalized_at` consistency, `template_id = 'structured-factual-v1'`, `algorithm_version = 'resume-generate-factual-v1'`, `body_schema_version = 1`, `octet_length(lockin.mastery_canonical(body)) <= 131072`, `body_fingerprint` and `command_fingerprint` lowercase 64-hex, `revision >= 1`.
- Guards/RLS/grants: `SECURITY INVOKER` trigger `lockin.guard_resume_draft()` (`search_path = pg_catalog, lockin`) enforces canonical fingerprint parity, `draft -> finalized` immutability (finalize cannot alter title/body), owner continuity within a lineage, and blocks `DELETE`/`TRUNCATE`. No-policy RLS (`relforcerowsecurity = false`); zero `PUBLIC`/`lockin_app` grants.
- Migration parents: `app_users`, `career_enrollments`, `role_versions`, `graph_versions`, `model_versions`.
- Requirements: FR-23, NFR-01, NFR-03, NFR-04, NFR-06, NFR-08. Structured JSON export (`resume-export-json-v1`) only; PDF/DOCX and public APIs remain deferred.

## peer_profiles

Owner: **community** (source label: community); Private opt-in matching preferences and approved sharing projection. Plan 0022.

- PK: `user_id`. NOT NULL/PK columns: user_id, opted_in, interests, availability.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..1 child; CASCADE
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: No additional candidate beyond source/PK/UNIQUE identified; reassess actual access paths.
- Classification/access: restricted student/person-linked data; self: user_id; generated fields remain server-only.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-24, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `put_peers_profile`, `get_peers_matches`, `post_peers_requests`, `patch_peers_requests_request_id`, `put_peers_user_id_block`, `post_peers_user_id_report`.
- Review finding: No persisted skill-sharing permission/projection is specified; interests/availability alone do not define skill matching. Approve derived explicit sharing or a separate extension, not silent private mastery access.

## peer_requests

Owner: **community** (source label: community); Sender/recipient request state and actor-dependent transitions. Plan 0022.

- PK: `id`. NOT NULL/PK columns: id, sender_id, recipient_id, state.
- FK/cardinality/delete: sender_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE; recipient_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE
- UNIQUE: sender_id,recipient_id
- CHECK: `state IN ('pending','accepted','declined','cancelled')`; `sender_id<>recipient_id`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: recipient_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; sender_id/recipient_id; actor-specific accept/decline/cancel; matching exclusion checks both block directions.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-24, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `post_peers_requests`, `patch_peers_requests_request_id`.
- Review finding: Directed unique pair does not prevent reciprocal pending duplicates or blocked-user requests; define canonical pair and re-request/state policy.

## peer_blocks

Owner: **community** (source label: community); Directed block relation enforced bidirectionally in matching. Plan 0022.

- PK: `blocker_id, blocked_id`. NOT NULL/PK columns: blocker_id, blocked_id.
- FK/cardinality/delete: blocker_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE; blocked_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `blocker_id<>blocked_id`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: blocked_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; blocker_id writes own block; blocked_id cannot delete it; no public exposure.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-24, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `put_peers_profile`, `get_peers_matches`, `post_peers_requests`, `patch_peers_requests_request_id`, `put_peers_user_id_block`, `post_peers_user_id_report`.
- Review finding: Matching exclusion applies in both directions; blocking must invalidate pending/accepted visibility according to approved safety policy.

## peer_reports

Owner: **community** (source label: community); Restricted moderation reports with redacted retention. Plan 0022.

- PK: `id`. NOT NULL/PK columns: id, reason, state, created_at.
- FK/cardinality/delete: reporter_id → app_users(id); child -> 0..1 parent; parent -> 0..N children; SET NULL; reported_id → app_users(id); child -> 0..1 parent; parent -> 0..N children; SET NULL
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: reporter_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL; reported_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; reporter_id may submit; reported_id is subject, not reader; only scoped moderation access.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-24, FR-29, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `put_peers_profile`, `get_peers_matches`, `post_peers_requests`, `patch_peers_requests_request_id`, `put_peers_user_id_block`, `post_peers_user_id_report`, `post_admin_content`, `get_admin_content`, `patch_admin_content_version_id`, `post_admin_content_version_id_review`, `post_admin_content_version_id_publish`, `post_admin_content_version_id_rollback`, `put_admin_questions_version_id_key`, `put_admin_problems_version_id_cases`, `post_admin_graphs`, `post_admin_graphs_graph_id_publish`, `post_admin_content_version_id_submit_review`, `post_admin_roles`, `post_admin_roles_role_version_id_publish`, `put_admin_users_user_id_roles`, `post_admin_project_artifacts_artifact_id_review`.
- Review finding: No self-report check or moderated state enum; restrict reporter text, retention and disclosure; reported user cannot read reports by default.

## notifications

Owner: **operations** (source label: ops); Owned scheduled reminders, delivery/read status and quiet-hour checks. Plan 0025.

- PK: `id`. NOT NULL/PK columns: id, user_id, kind, payload, due_at, state.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: user_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted student/person-linked data; self: user_id; generated fields remain server-only.
- Retention/deletion: Retain only for approved student workflow; account erasure/revocation removes or anonymizes this row and derived/object/vendor data under approved policy. No numeric retention/deletion SLA is approved; backup expiry and audit exceptions need DEC-003. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-30, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_notifications`, `put_notifications_settings`, `patch_notifications_notification_id_read`.
- Review finding: Preferences/quiet hours/delivery attempts lack explicit storage contract; propose typed profile.preferences fields or separately approved extension.

## subscriptions

Owner: **operations** (source label: ops); Server-controlled entitlement/provider linkage. Plan 0026.

- PK: `id`. NOT NULL/PK columns: id, user_id, provider_ref, state, plan_code.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE
- UNIQUE: provider_ref
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: user_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted operational/security/accounting data; minimize personal payloads; self: user_id; generated fields remain server-only.
- Retention/deletion: Approve purpose-specific security/accounting/legal retention; redact actor/provider metadata on erasure. Operational log 30d and backup 7–30d source proposals are not universal row-retention rules. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-30, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_billing_subscription`, `post_billing_checkout`, `post_billing_cancel`.
- Review finding: No user/current-entitlement uniqueness or state transition invariants; provider_ref is not a verified checkout result.

## jobs

Owner: **operations** (source label: ops); Owned or privileged background work with leases and sanitized results. Plan 0010.

- PK: `id`. NOT NULL/PK columns: id, kind, payload, state, attempts, run_after, created_at.
- FK/cardinality/delete: user_id → app_users(id); child -> 0..1 parent; parent -> 0..N children; CASCADE
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: `state IN ('queued','running','succeeded','failed','cancelled')`
- Source indexes: jobs_claim
- Proposed required indexes: user_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted operational/security/accounting data; minimize personal payloads; nullable user_id: own-job read or explicit internal capability; NULL never means all students may read.
- Retention/deletion: Minimize typed IDs/payloads; approve terminal-state retention/retry horizon. Finish/reassign erasure/revocation work before user CASCADE removes durable cleanup state; expired delivery state purged under approved SLA. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-01, FR-08, FR-10, FR-11, FR-16, FR-18, FR-23, FR-29, FR-30, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `post_account_export`, `post_runs`, `get_runs_run_id`, `delete_runs_run_id`, `get_plans_current`, `post_plans`, `get_plans_plan_id`, `post_plans_plan_id_confirm`, `post_resumes`, `patch_resumes_resume_id`, `post_resumes_resume_id_export`, `get_jobs_job_id`.
- Review finding: Nonnegative attempts, lease ownership/fencing, terminal/cancel compare-and-swap and owned result projection missing; payload cannot carry arbitrary executable instructions.

## outbox

Owner: **operations** (source label: ops); Transactional reference-only at-least-once event delivery. Plan 0010.

- PK: `id`. NOT NULL/PK columns: id, event_type, aggregate_id, payload, created_at.
- FK/cardinality/delete: user_id → app_users(id); child -> 0..1 parent; parent -> 0..N children; CASCADE
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: None in source.
- Source indexes: outbox_pending WHERE delivered_at IS NULL
- Proposed required indexes: user_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted operational/security/accounting data; minimize personal payloads; nullable user_id is subject reference; internal dispatcher only; typed aggregate provenance.
- Retention/deletion: Minimize typed IDs/payloads; approve terminal-state retention/retry horizon. Finish/reassign erasure/revocation work before user CASCADE removes durable cleanup state; expired delivery state purged under approved SLA. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-09, FR-10, FR-13, FR-29, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `post_attempts`, `get_attempts_attempt_id`, `get_plans_current`, `post_plans`, `get_plans_plan_id`, `post_plans_plan_id_confirm`, `post_admin_content`, `get_admin_content`, `patch_admin_content_version_id`, `post_admin_content_version_id_review`, `post_admin_content_version_id_publish`, `post_admin_content_version_id_rollback`, `post_admin_content_version_id_submit_review`, `post_attempts_attempt_id_hint`.
- Review finding: aggregate_id is polymorphic and delivery lacks consumer-level dedupe/dead-letter state; define typed versioned events and atomic source write.

## idempotency_keys

Owner: **operations** (source label: ops); Actor/method/route/request-hash mutation replay protection. Plan 0010.

- PK: `user_id, route, key`. NOT NULL/PK columns: user_id, route, key, request_hash, expires_at.
- FK/cardinality/delete: user_id → app_users(id); child -> exactly 1 parent; parent -> 0..N children; CASCADE
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: expires_at — Proposed bounded expiry cleanup; require workload evidence
- Classification/access: restricted operational/security/accounting data; minimize personal payloads; self: user_id; generated fields remain server-only.
- Retention/deletion: 24h retention is a source proposal, not approved; never persist auth tokens/SSE deltas in response_body. Erase/sanitize person-linked responses on account deletion. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-01, FR-08, FR-09, FR-10, FR-11, FR-16, FR-18, FR-29, FR-30, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `post_account_export`, `delete_account`, `post_attempts`, `get_attempts_attempt_id`, `post_runs`, `get_runs_run_id`, `delete_runs_run_id`, `get_plans_current`, `post_plans`, `get_plans_plan_id`, `post_plans_plan_id_confirm`, `get_mentor_conversations`, `post_mentor_conversations`, `get_mentor_conversations_conversation_id_messages`, `post_mentor_conversations_conversation_id_stream`, `delete_mentor_conversations_conversation_id`, `post_mentor_voice_session`, `get_projects_recommended`, `post_projects`, `get_projects`, `post_projects_project_id_artifacts`, `post_attempts_attempt_id_hint`.
- Review finding: route must canonically include HTTP method + normalized route and actor; define 24h proposal, in-flight serialization/hash mismatch and response redaction.

## audit_events

Owner: **operations** (source label: ops); Privileged append-only minimal security/content/admin activity trail. Plan 0010.

- PK: `id`. NOT NULL/PK columns: id, action, target_type, metadata, created_at.
- FK/cardinality/delete: actor_id → app_users(id); child -> 0..1 parent; parent -> 0..N children; SET NULL
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: actor_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted operational/security/accounting data; minimize personal payloads; actor_id is provenance, not owner access; privileged support/security scope only.
- Retention/deletion: Approve purpose-specific security/accounting/legal retention; redact actor/provider metadata on erasure. Operational log 30d and backup 7–30d source proposals are not universal row-retention rules. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-01, FR-24, FR-29, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `post_account_export`, `delete_account`, `post_admin_content`, `get_admin_content`, `patch_admin_content_version_id`, `post_admin_content_version_id_review`, `post_admin_content_version_id_publish`, `post_admin_content_version_id_rollback`, `put_admin_questions_version_id_key`, `put_admin_problems_version_id_cases`, `post_admin_graphs`, `post_admin_graphs_graph_id_publish`, `post_admin_content_version_id_submit_review`, `post_admin_roles`, `post_admin_roles_role_version_id_publish`, `put_admin_users_user_id_roles`, `post_admin_project_artifacts_artifact_id_review`.
- Review finding: target_id polymorphic and JSON may leak PII; approve append-only writer, trusted request metadata and redaction/erasure exception policy.

## provider_events

Owner: **operations** (source label: ops); Signature-verified provider webhook deduplication. Plan 0026.

- PK: `provider, event_id`. NOT NULL/PK columns: provider, event_id, received_at.
- FK/cardinality/delete: No outbound foreign keys.
- UNIQUE: None beyond primary key; see partial unique indexes.
- CHECK: None in source.
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: No additional candidate beyond source/PK/UNIQUE identified; reassess actual access paths.
- Classification/access: restricted operational/security/accounting data; minimize personal payloads; privileged webhook receipt; no student API access.
- Retention/deletion: Approve purpose-specific security/accounting/legal retention; redact actor/provider metadata on erasure. Operational log 30d and backup 7–30d source proposals are not universal row-retention rules. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: none.
- Requirements: FR-30, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `billing_webhook`.
- Review finding: Signature/issuer verification precedes dedupe; no provider event payload retention or entitlement transition is defined.

## usage_events

Owner: **operations** (source label: ops); Provider usage/cost accounting and proposed reservation reconciliation. Plan 0010.

- PK: `id`. NOT NULL/PK columns: id, provider, request_key, input_tokens, output_tokens, estimated_cost_inr, created_at.
- FK/cardinality/delete: user_id → app_users(id); child -> 0..1 parent; parent -> 0..N children; SET NULL
- UNIQUE: request_key
- CHECK: `estimated_cost_inr>=0`
- Source indexes: Only PK/UNIQUE implied indexes.
- Proposed required indexes: user_id — Proposed FK lookup/delete and owner-access support; verify representative query plan before DDL
- Classification/access: restricted operational/security/accounting data; minimize personal payloads; user_id is nullable accounting subject, not write authority; authorized quota service only.
- Retention/deletion: Approve purpose-specific security/accounting/legal retention; redact actor/provider metadata on erasure. Operational log 30d and backup 7–30d source proposals are not universal row-retention rules. Outbound delete actions are above; hard-delete ordering must account for inbound references, blobs, vendor state and backup expiry.
- Migration parents: app_users.
- Requirements: FR-11, FR-12, FR-21, FR-30, NFR-01, NFR-03, NFR-06, NFR-08. API operation IDs: `get_mentor_conversations`, `post_mentor_conversations`, `get_mentor_conversations_conversation_id_messages`, `post_mentor_conversations_conversation_id_stream`, `delete_mentor_conversations_conversation_id`, `post_mentor_voice_session`, `post_interviews`, `post_interviews_interview_id_answers`, `delete_interviews_interview_id`, `get_billing_subscription`, `post_billing_checkout`, `post_billing_cancel`.
- Review finding: Token counters lack nonnegative CHECKs; cost reservation/reconciliation states, timeout refunds and global/user budget locking absent. No AI call until budget gate designed.

## Task 005.2B implemented slice

Only skills, graph_versions and skill_edges are implemented in 0003 after the 0002
permission fence. Source constraints above remain historical evidence; approved additions
include bounded canonical slugs/text, positive versions and lifecycle/immutability guards.
Graphs persist edge endpoints, with no isolated-vertex membership, historical label editing
or global active pointer. See [report](../../docs/engineering/task-005.2-report.md).

## Task 005.3B private identity implementation

app_users, profiles and user_roles now have implemented persistence evidence; their
source definitions remain unchanged historical entries. auth_identities is an approved
addition tracked separately in [approved extensions](approved-extensions.json), outside
the original 61-table inventory. There is no competing app_users.auth_subject column.
All four private tables have zero runtime grants and default-deny RLS with no policies.
Consents and institutions are implemented in subsequent revisions 0005 and 0006 respectively. See [source deviations](../../docs/engineering/identity-source-deviations.md)
and [implementation report](../../docs/engineering/task-005.3B-report.md).

## Task 005.3D.2 institution and membership implementation

institutions and memberships are implemented in 0006_institution_membership (ten domain
tables total). Both tables enable RLS with zero policies, no FORCE and zero
runtime/PUBLIC privileges. Curriculum subjects, dashboards, analytics and operational
RLS remain deferred. See [institution deviations](../../docs/engineering/institution-source-deviations.md)
and [implementation report](../../docs/engineering/task-005.3D.2-report.md).
