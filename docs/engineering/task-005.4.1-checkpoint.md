# Task 005.4.1 — career and learning catalog architecture

15 December 2026, Asia/Calcutta. **PROPOSED — awaiting developer approval.**
This checkpoint authorizes no schema, service, provider or production activation.
Only this document is added; the original sources and existing implementation remain intact.

## 1. Preflight and source authority

Verified on `feature/career-learning-catalog`, clean at entry, `HEAD` `b431017e`
(merge PR #18). Institution implementation commit `a7129bc5` is an ancestor.
Alembic's single head is **0006**, with **10 registered domain models**:
skills, graph_versions, skill_edges, app_users, auth_identities, profiles,
user_roles, consents, institutions and memberships. No 0007 migration exists.

Pytest collection confirms **293 unit/engineering cases and 100 integration cases**;
the 100 collected PostgreSQL identities exactly match the required set in
[scripts/integration.py](../../scripts/integration.py). Preserve all of them and
extend, rather than replace, the identity gate when implementation is authorized.
These are collection results, not fresh execution results. Prior execution evidence:
[Task 005.3D.2 report](task-005.3D.2-report.md).

The existing specification validator passed: **17 original sources**, 10 archive
entries, 61 source tables, 103 operations, 110 API schemas and 116 traceability rows.
No reference SQL, Python or prototype was executed. No database was contacted.

Read authority and reconciliation sources:
[AGENTS.md](../../AGENTS.md), [index](../README.md),
[traceability](../specifications/TRACEABILITY.csv),
[decisions](../decisions/decision-register.md), original
[PRD](../specifications/original/LockIn_PRD_v1.0.docx) and
[SDD](../specifications/original/LockIn_SDD_v1.0.docx) through their hash-verified
[PRD transcription](../specifications/converted/LockIn_PRD_v1.0.docx.json) and
[SDD transcription](../specifications/converted/LockIn_SDD_v1.0.docx.json),
[schema.sql](../specifications/original/schema.sql),
[DATABASE.md](../specifications/original/DATABASE.md),
[OpenAPI](../specifications/original/openapi.yaml),
[original intelligence architecture](../specifications/original/AI_ML_ARCHITECTURE.md),
[intelligence inventory](../intelligence/ai-ml-architecture.md),
[ownership](../../database/schemas/domain-ownership.md),
[migration plan](domain-migration-plan.md),
[machine migration inventory](domain-migration-plan.json),
[dependencies](../architecture/domain-foundation/dependency-graph.md),
[SQLAlchemy conventions](../architecture/domain-foundation/sqlalchemy-conventions.md),
and implemented catalog models, graph services and migration 0003.
Source drafts establish requirements and gaps, not approval of the proposals below.

## 2. Requirement mapping and reconciliation

| Requirement / source locator | Catalog responsibility and proposed reconciliation |
| --- | --- |
| FR-02; PRD block 46 | Reusable published roles support discovery. Interest answers, fit recommendations and choices remain private `career_explorations` / `enrollments`, not role metadata. No aptitude labels or automatic enrollment. |
| FR-03; PRD blocks 31, 46; SQL role tables | `career_roles -> role_versions -> role_requirements` supplies eight-semester milestones, targets and effort; each version pins one existing graph. Three tracks are a content target, not migration seed data or an achieved result. |
| FR-04; PRD block 46 | Reuse stable `skills` and versioned prerequisite edges. Curriculum mappings remain campus-owned `subject_skills` / `curriculum_subjects` in planned 0016. No second skill graph. |
| FR-05/06/07/09; PRD block 46 | Reuse `content_items`, `content_versions`, `content_skills`; objectives, examples and practice have typed per-kind payloads. Video captions/license and visualizer definitions are content, not new resource tables. Assessment keys stay private. |
| FR-10/16; PRD blocks 46, 52, 72; intelligence §3 | Generic ordered roadmap is a catalog projection. Evidence-dependent selection and availability-constrained scheduling belong to intelligence/planning; preview and confirmation must not mutate catalog templates. |
| FR-13/19; PRD blocks 52, 74; intelligence §§2–3 | Role target is a desired skill threshold, not observed mastery. Skill estimates remain evidence/model-scoped; unknown is null, not zero or mastered. Coverage and attainment stay separate; no readiness threshold is approved here. |
| FR-17; PRD block 52; intelligence §§5–6 | Papers are `content_items.kind='paper'`, with reviewed metadata, licensed excerpts and prerequisite IDs. `document_chunks` is future retrieval storage, not another paper catalog. Ten open papers is an unfulfilled source target. |
| FR-18/21; PRD blocks 52, 59 | Project/interview templates reuse content kinds. Personal submissions, reviews of student work and transcripts belong to their existing planned domains. Template availability never creates mastery evidence. |
| FR-26; PRD block 59 | New roles reuse stable skill evidence. Private `switch_previews` and confirmed enrollment/plan changes remain future career/application workflows. |
| FR-29, NFR-09; PRD blocks 59, 62, 90; DATABASE rules 2–3 | Independent review, immutable published versions, provenance and rollback are required before real publication. Draft persistence alone cannot claim content governance acceptance. |
| SDD blocks 23, 33, 43, 55; OpenAPI | Catalog owns roles/content despite the product term “career.” `/roles`, role roadmap, `/lessons`, `/videos`, `/papers` and admin operations are future API projections, not implemented routes. |

OpenAPI's `RoleDraft.requirements[]` and content `body` are untyped objects;
`Roadmap` exposes milestones but not a prerequisite schedule. The SQL has no
mandatory/optional flag, standalone learning-objective table, content prerequisite
relation, role-review history or role publication uniqueness. These are explicit
design gaps; do not silently treat API drafts as fully reviewed contracts.

## 3. Entities, ownership and dependency boundaries

| Owner | Existing/planned entities reused | Responsibility |
| --- | --- | --- |
| catalog | Existing `skills`, `graph_versions`, `skill_edges`; next `career_roles`, `role_versions`, `role_requirements` | Shared stable vocabulary, graph snapshots and reusable role targets |
| catalog | `content_items`, `content_versions`, `content_skills`, then `content_reviews`, `assets`, `question_keys`, `judge_cases` | Versioned educational resources, quality provenance and segregated scoring material |
| career | `career_explorations`, `enrollments`, `switch_previews` | Private choices and career transitions; registry ownership supersedes SQL's older “learning” labels |
| learning / intelligence / planning | `lesson_progress`, `attempts`; `evidence_events`, `skill_estimates`, `model_versions`; `plan_versions`, `plan_tasks` | Student activity, evidence, estimates and confirmed personalized schedules |
| retrieval | `document_chunks` | Licensed published corpus and future explicit embedding identity; no private-upload mixing |

Relationships are role 1:N version, version N:M skill through requirements; content
item 1:N version, version N:M skill through content_skills, version 1:N reviews/assets.
All cross-domain references use UUIDs and immutable DTOs, not lazy ORM traversal.
No `careers`, `resources`, `learning_objectives`, `roadmap_nodes`, `paper_skills`,
recommendation-cache or duplicate prerequisite tables are needed now.

Catalog remains a root domain: no imports from career, planning or intelligence.
Career/planning/intelligence consume catalog snapshots; application workflows compose
personalized operations without a career-to-planning reverse dependency.
Author/reviewer user FKs do not require catalog to import identity service code.
Institution membership does not convey catalog authorship or student-data access.

## 4. Recommended first slice: 0007 role templates

**Task 005.4.2 recommendation:** exactly three tables, internal synthetic management
and read services, and tests. Proposed revision `0007_role_templates`,
`revision='0007'`, `down_revision='0006'`; metadata would become **13 domain models**.
No enrollment, content, user evidence, API, AI, audit/job infrastructure or seed corpus.

### Exact proposed schema

All UUID PKs use `gen_random_uuid()`. All columns below are NOT NULL unless marked
nullable. Named constraints use the shared Base naming convention. Foreign keys use
`ON DELETE NO ACTION`; no ORM delete cascade.

| Table | Columns and checks |
| --- | --- |
| `career_roles` | `id UUID PK`; `slug TEXT COLLATE "C" UNIQUE`, canonical lowercase hyphenated ASCII, length 1–100; `title TEXT`, 1–200 nonblank; `description TEXT`, length 0–10000, default `''`. Identity and descriptive fields immutable after creation in this first slice. |
| `role_versions` | `id UUID PK`; `role_id UUID FK career_roles`; `graph_id UUID FK graph_versions`; `version INTEGER >0`; `state TEXT DEFAULT 'draft'` in draft/published/retired; `revision BIGINT DEFAULT 1 >=1`; `created_at TIMESTAMPTZ DEFAULT now()`; nullable `published_at`, `retired_at TIMESTAMPTZ`. UNIQUE(role_id,version). |
| `role_requirements` | Composite PK `(role_version_id,skill_id)`; UUID FKs to role_versions and skills; `weight NUMERIC(12,6)` in 0.000001–999999.999999; `target NUMERIC(7,6)` in 0.000001–1; `semester SMALLINT` in 1–8; `effort_minutes INTEGER >0`; **`is_required BOOLEAN DEFAULT true`**. |

`version` is a semantic release number, allocated under the role parent lock;
`revision` is a separate optimistic command counter, incremented once per successful
draft edit or lifecycle command, including child-map changes. Reject overflow and
boolean-as-integer inputs. Validate Decimal precision before SQL; never silently
round excess precision or accept NaN/Infinity. Bounded numeric upper checks also
reject PostgreSQL numeric NaN. Semester is a milestone bucket, not a timetable.

Indexes: `uq_role_versions_published` UNIQUE(role_id) WHERE state='published';
`ix_role_versions_graph_id(graph_id)`; `ix_role_requirements_skill_id(skill_id)`.
The `(role_id,version)` unique index covers role-parent lookup; the requirement PK
covers version lookup. Add no redundant indexes or speculative vector/search indexes.

Timestamp checks: draft has neither lifecycle timestamp; published has published_at
but no retired_at; retired has both, with created_at <= published_at <= retired_at.
Server guards stamp lifecycle times, preserve immutable IDs/role_id/graph_id/version/
created_at, and require revision+1. Parent and requirement INSERT/UPDATE/DELETE guards
permit only draft authoring; published payload/maps cannot change or be deleted.
Retired versions are terminal. Clone to a new version for corrections or rollback.
No physical role deletion is exposed in this slice; draft deletion, if provided,
removes children first and never permits historical deletion.

**Source deviations requiring approval:** bounds/precision, canonical slug, immutable
role labels, revision/timestamp columns, lifecycle guards, one-published-role partial
index and `is_required`. No new table outside the source inventory is proposed.
Record approved deltas in a separate source-deviation document during implementation;
never modify original SQL or migrations 0001–0006.

### Mapping and publication semantics

- Weight expresses relative role importance, not evidence confidence or mastery.
  Target uses the source normalized `(0,1]` representation. Do not introduce ordinal
  beginner/intermediate/expert levels or map them to unapproved BKT thresholds.
- Mandatory skills form the default roadmap and future readiness denominator.
  Optional skills are opt-in enrichment, excluded from the default denominator;
  display separately. All source-style requirements default mandatory.
- Publication requires a currently published graph, 1–256 total requirement rows,
  at least one mandatory row, valid stable skill IDs and explicit prerequisite
  closure. Every transitive prerequisite of a mandatory skill must also be a
  mandatory row; optional branches may depend on mandatory or optional rows.
  All prerequisites must have semester <= dependent semester. Within a semester,
  topological order determines precedence. Reject incomplete templates; do not
  invent prerequisite effort, target or skill requirements.
- A graph has no vertex-membership table: an existing skill absent from all edges
  is a valid isolated root. Validate existence in `skills`; do not require an edge.
  Apply existing graph limits (5000 vertices, 25000 edges, 256 roots); reject a role
  whose prerequisite closure exceeds the role's 256-row bound. Batch input <=256.
- Pin `graph_id` permanently. Use existing bounded standard-library topology;
  no NetworkX, graph copy or inferred edges. Validate DAG and closure while locks
  are held. Atomic replacement retires the current published role version and
  publishes its draft replacement; rollback restores neither overwritten rows nor
  lost evidence because historical versions remain.
- Graph retirement can occur independently in the existing implementation.
  A role is selectable only when **both role and pinned graph are published**.
  A retired graph makes it unavailable for new selection without cascading role
  mutations. Explicit historical reads may return immutable pinned snapshots,
  marked retired/unavailable. Existing `prerequisites()` requires a published graph;
  a dedicated historical read projection must use immutable edges and `topological`,
  not weaken that existing function's contract.

Publication here means **structural synthetic catalog publication**, as with the
existing graph foundation. It does not prove independent human approval. No runtime
access or real catalog publication is activated before role-review provenance,
authorization and audit workflow decisions are separately resolved.

### SQLAlchemy and transactional interfaces

Add `CareerRole`, `RoleVersion`, `RoleRequirement` in
`lockin_api.catalog.models`, importing only implemented types in `db/models.py`.
Use `Mapped[UUID/str/int/Decimal/datetime/bool]`, explicit Numeric/timezone types,
named CHECKs/indexes, shared schema metadata and schema-qualified string FKs.
Place services in `catalog/roles.py`; use frozen records, never returned ORM entities.

Proposed interfaces (all accept caller-owned Session unless marked pure):

| Interface | Contract |
| --- | --- |
| `create_role(slug,title,description)` | Immutable role identity; duplicate canonical slug is a conflict |
| `create_role_draft(role_id,graph_id)` / `clone_role_version(source_id,graph_id)` | Allocate next semantic version under parent lock; clone into draft only |
| `replace_role_requirements(version_id,requirements,expected_revision)` | Validate bounded complete replacement; draft only; atomic map edit and revision CAS |
| `validate_role_version(version_id)` | Structured bounded issues for closure, graph state, targets and milestone ordering |
| `publish_role_version(version_id,expected_revision,expected_current_id)` | Require expected current published UUID or explicit None; retire/activate atomically |
| `retire_role_version(version_id,expected_revision)` | Published-to-retired only; no role/enrollment/evidence cascade |
| `get_role_version(version_id,include_history=False)` / `list_published_roles(cursor,limit)` | Version-pinned DTO; active selection filters both graph and role; stable cursor, limit 1–100 |
| `load_role_snapshot(version_id)` | Requirements plus pinned graph ID/edges for internal roadmap consumers; no student reads |

Require clean explicit `Session.begin()`, READ COMMITTED, savepoints, bounded lock
and statement timeouts (<=1s / <=3s), and caller-only commit. Lock graph first,
then career_roles parent, then involved role_versions in sorted UUID order;
child edits serialize on the version parent. Re-read state/revision under lock.
No command acquires a graph lock after a role lock. CAS must guard bulk UPDATEs;
return stable code-only validation/conflict errors and restore prior timeout settings.

Migration creates only the three tables, indexes and SECURITY INVOKER guards;
enables RLS with zero policies/no FORCE, and revokes runtime/PUBLIC table, column
and guard-function privileges. Preserve the existing three-table catalog SELECT
allowlist and all private fences. No SECURITY DEFINER or new runtime grants.
Reprovisioning must preserve denial. This is continuation of the existing boundary,
not specialized cybersecurity hardening or production authorization.

## 5. Learning resources, objectives and quality

Use the source eight kinds: lesson, video, visualizer, quiz, problem, paper, project,
interview. “Article/course/external link” can be reviewed lesson formats, not new
enum values without contract approval. `content_skills` maps **taught/assessed skills**;
its weight is not proof of a learning outcome. Do not conflate tags with prerequisites.

For 0008 retain source content fields/keys/FKs and `content_lookup(item_id,state)` /
`one_published_content` indexes. Add positive semantic version and separate draft
revision, canonical immutable slug/kind, bounded title/license/source URL, object-only
JSONB CHECK and bounded typed payload validation; `content_skills` gets the same finite
positive weight representation and reverse skill lookup index. Author references stay
private provenance. No content publication in the draft-only 0008 slice.

Recommended versioned body contract, finalized before 0008 approval:

| Payload | Required educational metadata |
| --- | --- |
| Shared envelope | schema_version, pinned graph_id, estimated_minutes, objectives, prerequisite_skill_ids; required skill IDs resolve against stable skills; objectives use local unique codes, measurable outcome text and taught skill IDs present in content_skills |
| Lesson | Explanation, worked examples, practice references, quiz/assessment version references; objectives are version-local, not student mastery records |
| Video | Authorized source, caption/transcript availability, language and duration; no external fetch in catalog commands |
| Paper | Title, authors, year, DOI or source identifier when available, source URL/license, difficulty band, approved abstract/excerpts and section locators; metadata-only access never implies full-text rights |
| Quiz/problem | Public prompt/examples/rubric references; answers/scoring specification and hidden judge cases are exclusively in planned private tables |
| Visualizer/project/interview | Reviewed configuration or rubric/milestone/question references; no executable reference assets or implicit grading authority |

Reject unknown fields, unresolved version references, excessive depth/size, duplicate
objective codes and missing licenses. Proposed per-body cap is 256 KiB, 32 objectives
and 256 prerequisite skills; these are design limits awaiting content fixtures, not
measured product capacity. Payload prerequisites are an explicit learning gate checked
against the pinned graph; they do not add or override global DAG edges. Derived
prerequisite closure remains computed from that graph. JSON skill references require
transactional service validation; ordinary FKs cannot enforce nested JSON references.
Normalize objectives only if later reuse/query requirements justify a new reviewed table.

0009 adds source `content_reviews`, `assets`, `question_keys`, `judge_cases` and their
ownership/FK indexes. Review binds exact body/map/revision fingerprint; reviewer must
differ from author. Editing invalidates prior approval. Draft -> review -> approved ->
published -> retired; rejection returns to draft with a new revision. Freeze reviewed
material until rejection/new draft. Parent-item locking serializes atomic replacement;
partial unique publication index is the final concurrency constraint. Public DTOs are
constructed from allowed fields and never expose author IDs, review notes or keys.
Rollback to a prior reviewed version is explicit atomic reactivation, as the original
API requires, only after rechecking approval/license and current-publication CAS;
this content exception does not change the terminal role-version lifecycle.
Durable audit/outbox publication requires planned operations 0010 before production.

## 6. Roadmaps and future recommendation interfaces

A generic four-year roadmap is computed from a pinned role snapshot: selected
requirements plus prerequisite closure, deterministic topological order (UUID tie
break), semester buckets and declared effort. An edge always precedes its dependent;
semester-first sorting alone is insufficient. Never duplicate edges into roadmap rows.
No per-student state or separate roadmap tables are required for this projection.

Later a pure `build_roadmap(role_snapshot,graph_snapshot,selected_optional_ids)` returns
milestones/edges/effort and validation reasons. A separate recommendation function takes
explicit synthetic `MasterySnapshot` / preferences inputs and returns ranked resource
**version IDs**, reason codes, unmet/unknown prerequisites and algorithm version.
Unknown skills produce diagnostic suggestions, not asserted deficits; completed lessons
do not prove proficiency. Actual personalized reads require separately approved actor
and consent contracts; no private-data loader is part of this catalog slice.

Filter before ranking: published eligible role/graph/content, licensing, prerequisite
fit and explicit optional selections. Start with deterministic ranking and stable ID
ties. Papers use the same content projection and prerequisite gating, with difficulty
and source provenance; no scraping, embeddings or generated explanation is required.
Ranking weights/coverage thresholds in intelligence sources remain proposals.

Future interfaces: `PublishedRoleSnapshot`, `PublishedResourceSnapshot`,
`SkillGraphSnapshot` and `RecommendationCandidate(version_id,reason,input_versions)`.
AI adapters may suggest candidate IDs; deterministic validation rechecks eligibility.
No model may publish content, write evidence, confirm plans or switch roles. Later
retrieval ingests only licensed published versions with explicit model/dimension and
activation provenance. No provider, vector adapter or new dependency is selected here.

## 7. Practical implementation slices and migration order

| Priority / slice | Exact boundary and migration impact |
| --- | --- |
| 1 — 005.4.2 role foundation | Proposed **0007**, parent 0006: three role tables, immutable snapshots, synthetic internal management/publication, guards and real tests; smallest independently useful catalog foundation |
| 2a — resource/objective drafts | Proposed **0008**, parent 0007: content_items/content_versions/content_skills and typed objective/resource bodies; draft-only, no claims of reviewed availability |
| 2b — resource governance | Proposed **0009**, parent 0008: content_reviews/assets/question_keys/judge_cases; independent review and tested publication; no live uploads, runner or provider |
| 2c — durable operations | Existing proposed **0010**, parent 0009: jobs/outbox/idempotency_keys/audit_events/usage_events, separately reviewed; not bundled into catalog foundation |
| 3 — generic roadmap engine | Pure/read-only catalog projection after 0007; resource selection after 0009; **no new migration**. Can be implemented before personalized state. |
| 3, later personalization | Retain proposed 0011 enrollments/explorations/progress; 0012 assessments; 0013 evidence/estimates; 0014 revision/reports; 0015 planning. Each requires its own approval; no placeholders or reordered applied revisions. |
| 4 — recommendation ports | Immutable catalog DTOs and deterministic candidate validation; **no migration/provider**. Existing proposed 0017 switch and 0024 retrieval remain deferred; no new recommendation table. |

Do not reserve a competing 0008 roadmap migration or renumber later plans in this
checkpoint. All future numbers remain proposals until the preceding head is verified.
Upgrade/downgrade cycles use synthetic isolated tmpfs only; reverse dependency-order
drops never remove vector or weaken the 0002 fence. No developer database migrations.

## 8. Test and implementation acceptance plan

For 0007 add meaningful unit cases for Decimal/bool/range/overflow validation,
mandatory/optional semantics, closure, isolated skills, same-semester precedence,
eight-semester boundaries, stable diagnostics and pagination. Test no-explicit/dirty/
failed transaction rejection and restoration after bounded SQL failures.

Proposed required PostgreSQL identities (finalize in implementation):

| New identity | Required assertions |
| --- | --- |
| `test_role_schema_constraints` | Exact tables/types/nullability, named PK/FK/CHECK/indexes; duplicate slug/version/skill, missing parent, finite numeric limits |
| `test_role_version_lifecycle` | Draft-only edits, immutable historical payload and labels, lifecycle timestamps, revision CAS and overflow; source version differs from row revision |
| `test_role_publication_and_graph_binding` | Nonempty mandatory set, graph state, explicit closure/semester order, isolated root, limits and graph retirement effective-selection behavior |
| `test_role_optional_requirements` | Default mandatory, optional branches, rejection of optional prerequisite of mandatory skill; no student/evidence access |
| `test_role_concurrent_edits_and_publication` | Barrier-synchronized allocation/edit/publish races; one winner for stale CAS, at most one published version, atomic replacement/rollback, no deadlock |
| `test_role_transaction_rollback` | Caller rollback, failed command savepoint isolation, lock timeout and clean session reuse; no internal commit |
| `test_role_runtime_denial_and_reprovision` | Zero new runtime/PUBLIC table/column/function grants, no-policy RLS; provision twice; three existing catalog SELECT grants and private fences intact |
| `test_role_migration_cycle` | Fresh 0001->0007, 0007->0006->0007, repeated head and empty Alembic metadata diff; 13 domain tables plus history; prior rows/vector survive slice downgrade |

If these eight identities are retained, increase the minimum from 100 to **108**;
add parametrized identities explicitly if tests expand. Engineering tests must prove
every previous and new required identity is enforced, not substitute unrelated passes.
Retain all 293 prior unit/engineering cases and 100 PostgreSQL identities unchanged.

For 0008/0009 add per-kind payload/objective validation, taught versus prerequisite
mapping, licensed paper metadata, public/private projection, independent review,
post-review edit invalidation, concurrent publish/rollback and draft-only 0008 denial
tests. For roadmap work add diamond/shared-prerequisite deduplication, optional closure,
topological ties, missing resource/backlog explanations, unknown mastery and stable
version-input output tests. Synthetic timing is not a measured production claim.

Every implementation handoff runs root setup:dev, check:web, check:api,
test:integration (owned UUID tmpfs project, zero selected skips), check:workflows,
check:secrets, specification/documentation validation and tracked/untracked whitespace
checks. Update requirement traceability and execution report with actual evidence;
preserve all 17 originals and applied migrations. No gate is disabled for a pass.

## 9. Decisions requiring developer approval

| ID | Recommended decision / alternative |
| --- | --- |
| C1 — first scope | Approve only 0007's three catalog tables/internal synthetic services; defer content and personalization. Alternative: larger slice increases review and governance coupling. |
| C2 — required skills | Add is_required default true; mandatory prerequisite closure and optional exclusion from default readiness denominator. Alternative: mandatory-only first slice; no elective grouping/“choose N” table now. |
| C3 — numeric and limits | Decimal precision, finite bounds, <=256 explicit rows/roots and explicit prerequisite effort/target rows; no ordinal proficiency or scoring thresholds. |
| C4 — lifecycle | One published role version, semantic version plus revision/timestamps, immutable role labels, terminal retired roles and clone-for-correction. Versioned label snapshots are an alternative requiring extra columns. |
| C5 — graph retirement | Preserve graph implementation; filter new role selection by graph state and retain historical pinned reads. Alternative: later reviewed retirement guard across dependent domains. |
| C6 — publication authority | Structural synthetic role publish only for 0007; defer real reviewer identity/history/audit integration. Do not represent this as satisfying independently reviewed production publication. |
| C7 — resources/objectives | Reuse content kinds and typed version-local JSON objectives/prerequisites; approve exact payloads/bounds before 0008; 0008 draft-only until 0009 governance. |
| C8 — content review/rollback | Fingerprint-bound independent approval, immutable publication, explicit reactivation with licensing/approval recheck; production audit/outbox remains blocked on 0010. |

DEC-001/003/004/005/006 remain open outside any narrowly approved slice. Specialized
cybersecurity work stays delegated; no operational grants/RLS, live identity, provider,
paid service, UI, deployment or real student-data access is proposed for 005.4.2.
**Disposition: ready for developer architecture review; implementation awaits approval.**
