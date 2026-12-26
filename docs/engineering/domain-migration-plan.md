# Incremental domain migration inventory

Task 005.8B implements **0019_portfolio_resume**, down revision 0018, under `P1`–`P9`
and final `P10` approval of the
[proposal](task-005.8B-proposal.md). Projects owns `portfolio_artifacts` and `share_links`;
Career owns `resume_drafts` (no new persistence-owning Portfolio domain). The current
inventory has 48 models, 49 tables including `alembic_version`, 19 linear revisions and
single head 0019. See the [architecture](../architecture/portfolio-resume.md),
[ResumeBody schema v1](../architecture/resume-body-schema-v1.md) and
[report](task-005.8B-report.md). No developer database was migrated.

Task 005.8A implements **0018_projects**, down revision 0017, under J1–J8 approval
(with conditions) and final J9 approval of the [proposal](task-005.8A-proposal.md).
Projects owns exactly two tables (`project_enrollments`, `project_artifacts`). The
current inventory has 45 models, 46 tables including `alembic_version`, 18 linear
revisions and single head 0018. See the [architecture](../architecture/project-recommendation.md)
and [report](task-005.8A-report.md). No developer database was migrated.

Task 005.7D adds no migration. Readiness is computed from existing records, the source defines
no readiness table, and 0018 remains assigned to projects.

Task 005.7C implements **0017_curriculum**, down revision 0016, under the
[C1-C5 approval](task-005.7C-schema-proposal.md). Campus owns two new tables. The
current inventory has 43 models, 44 tables including alembic_version, 17 linear
revisions and single head 0017. See the [architecture](../architecture/curriculum-integration.md)
and [report](task-005.7C-report.md). No developer database was migrated.

Task 005.7B implements **0016_career_switching**, down revision 0015, under
the [S1-S3 approval](../architecture/career-switching.md). Career owns one new
table. At completion the inventory had 41 models, 42 tables including alembic_version,
16 linear revisions and single head 0016.

Task 005.7A implements **0015_planning**, down revision 0014, under the approved
[P1-P8/A1-A8 contract](task-005.7A-schema-proposal.md). Exactly four planning tables
are implemented (availability, commitments, plan_versions, plan_tasks); 40 models,
41 tables including alembic_version, fifteen linear revisions, single head 0015.
See the [architecture](../architecture/planning-engine.md) and [execution report](task-005.7A-report.md).
No developer database migration or production activation was performed.

Task 005.6A implements **0014_revision_reports**, down revision 0013, under the
[approved R1-R6 contract](task-005.6A-schema-proposal.md). Exactly three intelligence
tables are implemented (revision_states, the approved additional revision_history,
weekly_reports); fourteen linear revisions, single head 0014.
See the [architecture](../architecture/revision-engine.md) and [execution report](task-005.6A-report.md).
No developer database migration or production activation was performed.

Task 005.5B update, 18 December 2026. Original Task 005.1 planning is retained in Git
history. This current inventory separates executed implementation from future proposals.

- Implemented revisions: 0001 infrastructure, 0002 permission fence, 0003 skill graph,
  0004 private identity, 0005 synthetic consent, 0006 institution and membership
  foundation, 0007 career role templates, 0008 draft learning content, 0009 internal governance, 0010 durable operations, 0011 student learning, 0012 assessment engine, 0013 evidence/mastery, 0014 revision reports, 0015 planning, 0016 career switching and 0017 curriculum. No developer database migration was performed.
- 25 review slices below cover 61 original tables plus one separately approved extension,
  auth_identities, exactly once across 24 table slices and one zero-table fence.
- Consent persistence is implemented in 0005 and institution/membership persistence is
  implemented in 0006; role templates are implemented in 0007 and draft content in 0008 and internal governance in 0009, plus durable operations in 0010 and approved student learning in 0011. Later uncreated labels remain illustrative;
  these numbers, tables and activation decisions remain unapproved proposals.
- Use one linear head. Models share Base/lockin metadata and explicit registration;
  revisions contain frozen SQL. No startup migrations, reference SQL execution or create_all.
- Private identity tables have RLS without policies and zero runtime grants. Future
  actor policies/grants require their own approval; ownership is not authentication.
- Downgrades are destructive for populated slices and tested only in owned disposable
  databases. Never restore unsafe blanket grants or drop shared vector. Production
  rollback/data-loss/backup decisions require separate operational approval.

See [machine inventory](domain-migration-plan.json), [ownership registry](../../database/schemas/domain-ownership.md),
[approved extension](../../database/schemas/approved-extensions.json),
[source deviations](identity-source-deviations.md), and [Task 005.3B report](task-005.3B-report.md).

| Revision | Slice | Tables in creation order | Physical parents | Linear predecessor | Status |
|---|---|---|---|---|---|
| 0002 | permission_fence | none | infrastructure | 0001 | implemented |
| 0003 | skill_graph | skills, graph_versions, skill_edges | infrastructure | 0002 | implemented |
| 0004 | identity_foundation | app_users, auth_identities, profiles, user_roles | infrastructure | 0003 | implemented |
| 0005 | consent_foundation | consents | 0004 | 0004 | implemented |
| 0006 | institutions | institutions, memberships | 0004 | 0005 | implemented |
| 0007 | role_templates | career_roles, role_versions, role_requirements | 0003 | 0006 | implemented |
| 0008 | learning_content | content_items, content_versions, content_skills | 0003, 0004 | 0007 | implemented |
| 0009 | content_governance | content_reviews, assets, question_keys, judge_cases | 0004, 0008 | 0008 | implemented |
| 0010 | durable_operations | jobs, outbox, idempotency_keys, audit_events, usage_events | 0004 | 0009 | implemented synthetic foundation |
| 0011 | learning_progress | enrollments, career_explorations, lesson_progress | 0004, 0007, 0008 | 0010 | implemented synthetic foundation |
| 0012 | assessment_runs | attempts, code_runs | 0004, 0008 | 0011 | implemented synthetic foundation |
| 0013 | evidence_mastery | model_versions, evidence_events, skill_estimates | 0003, 0004, 0008, 0012 | 0012 | implemented approved synthetic foundation |
| 0014 | revision_reports | revision_states, revision_history, weekly_reports | 0003, 0004, 0013 | 0013 | implemented approved synthetic foundation |
| 0015 | planning | availability, commitments, plan_versions, plan_tasks | 0003, 0004, 0008, 0011, 0013 | 0014 | implemented approved synthetic foundation |
| 0016 | career_switching | switch_previews | 0004, 0007 | 0015 | implemented approved synthetic foundation |
| 0017 | curriculum | curriculum_subjects, subject_skills | 0003, 0004, 0006 | 0016 | implemented approved synthetic foundation |
| 0018 | projects | project_enrollments, project_artifacts | 0004, 0008 | 0017 | implemented |
| 0019 | portfolio_resume | portfolio_artifacts, share_links, resume_drafts | 0004, 0013, 0018 | 0018 | proposal |
| 0020 | external_integrations | integrations, repository_links | 0004 | 0019 | proposal |
| 0021 | career_extensions | interview_sessions, opportunities, saved_opportunities | 0004, 0007 | 0020 | proposal |
| 0022 | community | peer_profiles, peer_requests, peer_blocks, peer_reports | 0004 | 0021 | proposal |
| 0023 | mentor | conversations, messages | 0004, 0013 | 0022 | proposal |
| 0024 | retrieval | document_chunks | 0008 | 0023 | proposal |
| 0025 | notifications | notifications | 0004 | 0024 | proposal |
| 0026 | billing | subscriptions, provider_events | 0004 | 0025 | proposal |

## Review cards

### 0002: permission_fence

- Status: IMPLEMENTED under Task 005.2B approval; isolated tests only; developer database unchanged
- Approval/activation: DEC-003/004: replace broad future DML with explicit table grants; separately authorize scorer/worker roles. No domain table in this slice.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Required tests: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0003: skill_graph

- Status: IMPLEMENTED under Task 005.2B approval; isolated tests only; developer database unchanged
- Approval/activation: DEC-001/004: approve stable IDs, named graph constraints, draft-only management and cycle serialization tests.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Required tests: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0004: identity_foundation

- Status: IMPLEMENTED Task 005.3B persistence only; no developer database changes
- Approval/activation: TASK 005.3B approves four private tables, zero runtime grants, RLS enabled without policies; all authentication and consent decisions deferred
- Constraints: UUID identity; exact bounded issuer/subject PK; account status/epoch/timestamp guards; source role vocabulary; bounded private profiles with empty-only preferences
- Security: No runtime privileges on four private tables. RLS enabled, zero policies, owner bypass explicit. No new role or SECURITY DEFINER. Existing catalog SELECT/fence preserved.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Required tests: Seven required identity PostgreSQL tests plus all ten foundation/graph tests; test_identity.py unit cases
- Data-loss risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0005: consent_foundation

- Status: IMPLEMENTED synthetic persistence under Task 005.3C.2, not operational consent processing.
- Approval: checkpoint C1-C4 and persistence C10 only, explicitly authorized by the developer.
- Table: only consents, nine approved columns; NO ACTION source deviation; bigint revision/request UUID/precondition; immutable policy catalogue explicitly injected for tests.
- Security: default-deny fence, zero runtime/PUBLIC table/column/function privileges; RLS enabled, no policies/no FORCE. Invoker guards lock active account and assign revision/time. Owner/admin compromise is outside the guarantee.
- Required tests: all 17 prior cases plus 24 consent cases, unit/engineering regressions and metadata/cycles in disposable tmpfs infrastructure.
- Downgrade: 0005->0004 drops consent history and guard functions only; no vector/fence changes. Populated ledger loss requires separate explicit approval.
- Evidence: [report](task-005.3C.2-report.md), [deviations](consent-source-deviations.md).

### 0006: institutions

- Status: IMPLEMENTED synthetic private persistence under Task 005.3D.2 (`0006_institution_membership`), not operational dashboards, curriculum subjects, or RLS policies.
- Approval: decisions D1–D6 of [checkpoint](task-005.3D.1-checkpoint.md), explicitly authorized by the developer.
- Tables: institutions and memberships; surrogate membership UUID PK, partial unique non-terminal pair index, NO ACTION FKs, canonical slug/cohort COLLATE C, active/suspended/retired and pending/active/suspended/revoked lifecycles, positive bigint version, preserved initial activated_at.
- Security: default-deny fence, zero runtime/PUBLIC table, column or guard-function privileges; RLS enabled, zero policies, no FORCE. SECURITY INVOKER guards enforce canonical lock order (`app_users -> institutions -> memberships`).
- Required tests: all 90 existing required integration identities plus 10 campus cases, unit and engineering regressions in disposable tmpfs infrastructure.
- Downgrade: 0006->0005 drops memberships, institutions and guard functions only; no 0001-0005, vector or fence changes. Populated downgrade loses history and requires separate explicit approval.
- Evidence: [report](task-005.3D.2-report.md), [deviations](institution-source-deviations.md).

### 0007: role_templates

- Status: IMPLEMENTED Task 005.4.2; synthetic structural publication only; developer database unchanged
- Approval/activation: C1-C6 approved; real reviewer provenance, public endpoints and operational activation remain deferred.
- Constraints: Canonical immutable role identity; pinned graph; draft-only requirements; one published version; semantic versions, bigint revisions, finite Decimal bounds and mandatory prerequisite closure. See [deviations](role-source-deviations.md).
- Security: Zero runtime/PUBLIC table, column or function privileges; no-policy RLS/no FORCE. Preserve the existing three graph-table SELECT grants and all private fences.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Required tests: Eight named role PostgreSQL identities, all prior 100 required identities, and unit/engineering regressions; minimum 108 real passes with zero skips. See [report](task-005.4.2-report.md).
- Data-loss risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0008: learning_content

- Status: IMPLEMENTED Task 005.4.3; three draft catalog tables; head 0008, 16 domain models.
- Approval/activation: C7 draft persistence authorized; C8 human review/publication/rollback and operational access remain deferred.
- Constraints: Immutable kind/slug, semantic version versus revision, pinned JSON graph, object-only JSONB, strict bounded eight-kind contracts and objective/taught-map consistency; see [report](task-005.4.3-report.md).
- Security: No-policy RLS/no FORCE and zero runtime/PUBLIC table, column and invoker-function privileges. Preserve existing graph SELECT and all private fences.
- Upgrade/downgrade: Owned isolated synthetic infrastructure only; drop reverse dependency order on downgrade, never vector or the permission fence; no developer database changes.
- Required tests: Eleven named content identities plus all 108 prior PostgreSQL identities; minimum 119 passes with no skips. Existing 354 unit/engineering cases retained and extended.
- Data loss: Dropping populated content loses draft history; separately approve any non-disposable destructive downgrade.

### 0009: content_governance

- Status: IMPLEMENTED Task 005.4.4; internal synthetic lifecycle/review/publication/restoration only.
- Tables/owners: catalog reviews/assets, learning question_keys, coding judge_cases; 20 registered models, head 0009.
- Contract: exact submission revision and deterministic material fingerprint; independent active existing reviewer/admin; private typed metadata and learner projection exclusions.
- Security: unchanged fences; zero runtime/PUBLIC table, column or new function grants, no-policy RLS/no FORCE; no production identity or publication.
- Downgrade: refuse non-draft history; fresh owned synthetic cycles restore frozen 0008 guard/CHECK and preserve vector, prior rows and privileges.
- Tests: 12 new exact governance identities plus all 119 prior identities, minimum 131 passes/no skips; full prior unit/engineering cases retained. See [report](task-005.4.4-report.md).

### 0010: operations_core

- Status: PROPOSED ONLY; no revision file exists
- Approval/activation: DEC-003/005/006: typed minimal payloads, idempotency method scope, quotas/reservations and scrubbed audit retention.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Required tests: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0011: learning_progress

- Status: IMPLEMENTED Task 005.5B in 0011; approved D1-D4 synthetic enrollment/exploration/activity only; runtime denied; grading/mastery/readiness deferred
- Approval/activation: Explicit continuation approval D1-D4; [schema and deviations](task-005.5B-schema-proposal.md), [verification report](task-005.5B-report.md). Runtime activation remains denied.
- Constraints: Approved immutable 32 MiB snapshots, one active-or-paused enrollment, append-only exploration and composite activity with 64 KiB state; all FKs NO ACTION; see approved schema proposal
- Security: No-policy RLS without FORCE and zero runtime/PUBLIC table/function grants; reprovisioning removes column grants. Operational activation remains deferred.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Required tests: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0012: assessment_runs

- Status: IMPLEMENTED Task 005.5C in 0012; deterministic quiz scoring, immutable graded provenance, atomic learning-progress sync and deferred code-run metadata boundary; runtime denied; untrusted code execution, public APIs and mastery estimation deferred
- Approval/activation: Task 005.5C authorization across `attempts` and `code_runs` in `0012_assessment_engine`, down revision `0011`. See [Task 005.5C report](task-005.5C-report.md).
- Constraints: `in_progress -> submitted -> graded/failed` and `in_progress -> cancelled` guards, CAS `revision >= 1`, immutable `content_fingerprint`/`content_review_revision` pins, 64 KiB JSONB envelopes, exact `NUMERIC(12,6)` points/score, server-derived `independent`, composite FK `(attempt_id, user_id, version_id)` on `code_runs`, all FKs `NO ACTION`.
- Security: No-policy RLS without FORCE and zero runtime/PUBLIC table, column or function grants. Operational activation and untrusted sandbox runner remain denied (`DEC-007`).
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Required tests: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0013: evidence_mastery

- Status: IMPLEMENTED under Task 005.5D D1-D5 explicit approval.
- Tables/owner: model_versions, evidence_events, skill_estimates / intelligence only.
- Constraints: exact source ownership/provenance, append-only accepted evidence,
  immutable synthetic BKT config, canonical fingerprints, Decimal scale 18, revisions
  and bounded replay; [final contract](../architecture/evidence-mastery.md).
- Security: no-policy RLS/no FORCE; zero runtime/PUBLIC table/column/function/sequence
  privileges; invoker guards; no operational activation.
- Upgrade/downgrade: isolated disposable fixtures only; preserve 0001-0012 and vector;
  populated production downgrade/retention requires separate approval.
- Verification: preserve 813 unit/engineering and 207 exact PostgreSQL identities;
  extended mastery/scientific/concurrency/bounds/permissions coverage in the [report](task-005.5D-report.md).
- Data loss: dropping these tables erases accepted evidence/model history; no such
  developer database operation is authorized or performed.

### 0014: revision_reports

- Status: IMPLEMENTED under Task 005.6A R1-R6 explicit approval ([proposal](task-005.6A-schema-proposal.md)).
- Tables/owner: revision_states, revision_history (approved additional table),
  weekly_reports / intelligence only; down revision 0013.
- Constraints: composite schedule identity, positive bounded revisions, permanent
  scoped command identity and canonical fingerprints, immutable before/after and
  configuration snapshots, append-only history with deferred projection equality,
  exact evidence ownership/eligibility, factual append-only reports with null
  score/model_id; [final contract](../architecture/revision-engine.md).
- Security: no-policy RLS/no FORCE; zero runtime/PUBLIC table/column/function
  privileges; invoker guards; reprovisioning revokes accidental grants.
- Upgrade/downgrade: isolated disposable fixtures only; 0013 downgrade/upgrade cycle
  preserves accepted evidence and the vector extension; 0001-0013 unchanged.
- Verification: preserve 899 unit/engineering and 233 exact PostgreSQL identities;
  266 required PostgreSQL identities in total; actual results in the [report](task-005.6A-report.md).
- Data loss: dropping these tables erases scheduling history and reports; no such
  developer database operation is authorized or performed.

### 0015: planning

- Status: IMPLEMENTED under Task 005.7A P1-P8/A1-A8 explicit approval ([proposal](task-005.7A-schema-proposal.md)).
- Tables/owner: availability, commitments, plan_versions, plan_tasks / planning only;
  down revision 0014; physical parents skills (0003), app_users/profiles (0004),
  content_versions (0008), enrollments (0011), model_versions (0013).
- Constraints: 15-minute aligned half-open availability with identity-owned revision
  and deferred structural consistency; immutable commitments (14-day span, zero-length
  deadline markers); immutable plan versions with one active plan per student, sealed
  task sets (task_count <= 896), canonical input hash, enrollment/graph/prior-plan
  ownership, backlog membership/uniqueness, deferred completeness/overlap/hard-block/
  prerequisite-order checks; task status pending -> done/skipped on the active plan only;
  [final contract](../architecture/planning-engine.md).
- Security: no-policy RLS/no FORCE; zero runtime/PUBLIC table/column/function
  privileges; invoker guards; reprovisioning revokes accidental grants.
- Upgrade/downgrade: isolated disposable fixtures only; 0014 downgrade/upgrade cycle
  preserves revision, evidence, operations and profile availability revisions and
  the vector extension; 0001-0014 unchanged.
- Verification: preserve 997 unit/engineering and 266 PostgreSQL identities; 289
  required PostgreSQL identities in total; actual results in the [report](task-005.7A-report.md).
- Data loss: dropping these tables erases plan history; no such developer database
  operation is authorized or performed. Plan history growth is unbounded (documented).

### 0016: career_switching

- Status: IMPLEMENTED Task 005.7B S1-S3. Career owns switch_previews. Synthetic only.
- Parents: 0004 and 0007. Linear predecessor 0015.
- Constraints: immutable seven-field preview, exact database expiry, guarded single consumption, NO ACTION FKs and 32 MiB JSONB ceiling.
- Security: invoker guard, no-policy RLS and zero runtime or PUBLIC privileges.
- Verification: owner, expiry, stale inputs, concurrency, rollback, history and 0015 downgrade/re-upgrade in disposable fixtures. See the [report](task-005.7B-report.md).
- Downgrade discards all switch previews. Use only in disposable tests.

### 0017: curriculum

- Status: IMPLEMENTED Task 005.7C C1-C5. Campus owns curriculum_subjects and subject_skills. Synthetic only.
- Parents: 0003, 0004 and 0006. Linear predecessor 0016.
- Constraints: stable lineage identity, unique version per lineage, one immutable owner, sealed mapping count, required term, bounded title, NO ACTION FKs, 64 skills per version and 256 subjects per owner.
- Security: invoker guards with a fixed search path, no-policy RLS and zero runtime or PUBLIC privileges.
- Verification: sealing, history, isolation, limits, concurrency, rollback and 0016 downgrade/re-upgrade in disposable fixtures. See the [report](task-005.7C-report.md).
- Downgrade discards all curriculum subjects and mappings. Use only in disposable tests.

### 0018: projects

- Status: IMPLEMENTED in `0018_projects` (Task 005.8A, J1–J8 approved with conditions; J9 submission limits and five Operations outbox types approved, global cap rejected). Projects owns `project_enrollments` and `project_artifacts`. Synthetic only.
- Parents: 0004, 0008, 0009 (plus optional 0007/0011 references). Linear predecessor 0017.
- Constraints: exact content/rubric/graph pins, `NO ACTION` FKs, partial unique active enrollment per `(user_id, content_item_id)`, permanent `(user_id, command_id)` identity, metadata-only deliverables (`summary`/`object_key`/`https://` URL), unordered milestone completion requiring approved artifacts across all milestones, single-shot freeze-once synthetic rubric review.
- Security: invoker guards with `search_path = pg_catalog, lockin`, no-policy RLS (`relforcerowsecurity = false`), zero runtime or `PUBLIC` table/function privileges.
- Verification: schema/guards/RLS/fences, 20 synthetic journeys, concurrency matrix, J9 limits and outbox rollback, max-512 catalog measurements, 0017 downgrade/re-upgrade in disposable fixtures. See the [report](task-005.8A-report.md).
- Downgrade discards all project enrollments and artifacts. Use only in disposable tests.

### 0019: portfolio_resume

- Status: IMPLEMENTED in `0019_portfolio_resume` (Task 005.8B, `P1`–`P10` final approval — `5` active links/artifact, `60s`–`30d` TTL, `128 KiB` canonical `ResumeBody`, per-section limits, and eight schema-1 `SyntheticEvent` Operations outbox events approved and implemented; `200`/`50`/`20` global retention caps rejected). Projects owns `portfolio_artifacts` and `share_links`; Career owns `resume_drafts`. Synthetic only.
- Parents: 0004, 0005, 0007, 0008, 0013, 0016, 0018 (plus optional 0003/0011 references). Linear predecessor 0018.
- Constraints: `NO ACTION` FKs, composite `(id, user_id)` keys, server-derived provenance and `verification_basis`, `active -> archived` terminal lifecycle, hash-only SHA-256 `token_hash` bound to exact consent event/revision/policy, lineage-versioned `draft -> finalized` resumes with canonical UTF-8 `body_fingerprint` and `128 KiB` limit, permanent `(user_id, command_id)` idempotency.
- Security: three `SECURITY INVOKER` guards (`search_path = pg_catalog, lockin`), `DELETE`/`TRUNCATE` blocked, no-policy RLS (`relforcerowsecurity = false`), zero `PUBLIC`/`lockin_app` table or function privileges. Public routes, URL resolver and PDF/DOCX exports remain disabled.
- Verification: schema/guards/RLS/fences/reprovisioning, provenance & isolation, share-link consent/TTL/replay, resume lineage/export, Unicode 128 KiB parity with `lockin.mastery_canonical`, concurrency matrix, readiness/boundary preservation, measurements and `0018` downgrade/re-upgrade in disposable fixtures. See the [report](task-005.8B-report.md).
- Downgrade discards all portfolio artifacts, share links and resume drafts. Use only in disposable tests.

### 0020: external_integrations

- Status: PROPOSED ONLY; no revision file exists
- Approval/activation: DEC-003/005: provider scopes, state/PKCE, selected repositories, encrypted secret references and revoke/delete.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Required tests: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0021: career_extensions

- Status: PROPOSED ONLY; no revision file exists
- Approval/activation: DEC-003/005/006: rubric/consent and transcript lifecycle, licensed opportunity freshness and owned bookmarks.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Required tests: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0022: community

- Status: PROPOSED ONLY; no revision file exists
- Approval/activation: DEC-003/005: opt-in skill-sharing contract, two-party state machine, symmetric request/block semantics and moderation scope.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Required tests: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0023: mentor

- Status: PROPOSED ONLY; no revision file exists
- Approval/activation: DEC-003/005/006: private history, message idempotency/speaker limits, model provenance and cancellation.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Required tests: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0024: retrieval

- Status: PROPOSED ONLY; no revision file exists
- Approval/activation: DEC-003/006: approve embedding model/dimension/client adapter; licensed published corpus only, activation/versioning and no private-upload mixing.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Required tests: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0025: notifications

- Status: PROPOSED ONLY; no revision file exists
- Approval/activation: DEC-003/005: quiet-hour/preferences persistence, opt-in/out and safe delivery payloads.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Required tests: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

### 0026: billing

- Status: PROPOSED ONLY; no revision file exists
- Approval/activation: DEC-003/005/009: provider choice, verified signatures, deduplication/entitlement and legal retention; P2, no paid service now.
- Constraints: Preserve source PK/FK/UNIQUE/CHECK/partial indexes, adopt approved corrections and explicit names; see per-table registry
- Security: Apply reviewed per-table grants/RLS in the same transactional slice before runtime access. No PUBLIC access; no student/scorer-secret crossover. Never grant runtime migration-history DML.
- Upgrade: Fresh or synthetic isolated database only during development; create parents first; no real student seed or source SQL execution; inspect generated SQL and lock budget
- Downgrade: Reverse dependency order only in disposable fixtures. Production rollback normally rolls application forward/back against compatible schema; destructive table drops require separate approval/backup. Never drop vector or restore insecure grants.
- Required tests: T-01 T-02 T-03 T-04 T-05 T-06 T-09; also domain tests T-07/08/10/11/12 where relevant; see database test strategy
- Data-loss risk: Dropping any populated table loses its domain history and may invalidate downstream evidence/shares. Fence reversal risks privilege escalation; refuse implicit broad-grant restoration.

## Task 005.4.2 implemented 0007

Three catalog-owned role tables, approved C1-C6; 13 domain models and head 0007. Prior revisions are unchanged. Synthetic structural publication and internal snapshots only; content 0008/0009, real review/audit, student enrollment and personalization remain deferred. See [report](task-005.4.2-report.md).

Task 005.5A: [source decisions](durable-operations-source-deviations.md),
[architecture](../architecture/durable-operations.md) and [verification report](task-005.5A-report.md)
record exact lease/retry/idempotency/ledger contracts. No runtime grant, provider,
production worker, product integration or privacy-retention activation is implied.
