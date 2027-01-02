# Decision register

## Task 005.9A.2 · Internal synthetic Mentor approval

2 January 2027. The developer approved T1–T10 within the scope of the
[proposal](../engineering/task-005.9A-proposal.md) and
[architecture](../architecture/ai-tutor-engine.md). The
[report](../engineering/task-005.9A.2-report.md) records the execution evidence.

| Decision | Approved scope |
| --- | --- |
| T1 | Preserve 0021 Career, 0022 Community, 0023 Mentor and 0024 Retrieval. The head stays 0020. |
| T2 | Future design for `conversations`, `messages` and `mentor_requests`. Revalidate the exact schema and obtain separate DDL authority. |
| T3 | Explicit per-turn selection, bounded read-only synthetic owner projections and exact purpose, event, revision and policy bindings. Production processing, retention, export and erasure remain pending. |
| T4 | Deterministic `lesson-match-v1` over eligible reviewed lesson fixtures. No external retrieval, embeddings or ingestion. |
| T5 | Typed teaching, three levels, Socratic prompts, progressive practice hints and exclusion of assessment-linked help. |
| T6 | In-memory lifecycle, revision fences, replay, cancellation and bounded retries. Database ordering, recovery and concurrency require future verification. |
| T7 | Synthetic usage and resource ceilings. No prices, expenditure or production budget settlement. |
| T8 | Future public contract direction only. No routes or SSE implementation. |
| T9 | Separate approvals for voice, paper Q&A, transcripts, visualizers and interviews. |
| T10 | Synthetic contract evaluation and future evaluation methodology. Real-model trials, review and promotion require separate approval. |

FR-11 is partial. FR-12 and FR-17 retain their existing status. This approval
narrows DEC-001/003/004/005/006 for the synthetic workflow only. It grants no
production rights, runtime privileges, provider activation or schema change.

## Task 005.7D assessed attainment approved with conditions

26 December 2026. FR-19. The developer approved S1-S6 of the
[proposal](../engineering/task-005.7D-scoring-proposal.md) with conditions that take
precedence over it:

- The source formula is unchanged but labelled "Attainment on assessed skills". **Assessed
  attainment is not overall career readiness**, which stays unavailable.
- Evidence coverage and verified target coverage are separate metrics over all mandatory
  requirements. Attainment is never returned without them.
- Attainment needs at least 30% weighted coverage and three assessed mandatory skills. These
  are versioned synthetic thresholds, not validated ones.
- Optional skills affect none of the three metrics. No weight is redistributed from
  unavailable components.
- No table or migration. 0018 stays with projects. Weekly report scores stay null.

Deferred: overall readiness, stored history, calibration, endpoints and screens. The source API
`score` field needs a reviewed contract change first.

## Task 005.7C approved and implemented

C1-C5 of the [proposal](../engineering/task-005.7C-schema-proposal.md) were approved with
conditions on 26 December 2026. This resolves DEC-003/004/005 for FR-25 and the mapping
part of FR-04 within the synthetic workflow only.

- **C1:** `lineage_id` is the stable subject identity. Versions and mappings are
  append-only, and a complete mapping set is sealed. Exactly two tables, no third.
- **C2:** Institution-owned subjects need an active institution and an active coordinator
  membership. Global roles give no authority. This prepares for P2 and does not complete it.
- **C3:** Every comparison names exact subject versions. A persisted curriculum selection
  is **deferred** and needs a new persistence contract.
- **C4:** NO ACTION foreign keys, required term, bounded title, runtime access denied.
- **C5:** 64 skills per version, 256 subjects per owner, 128 versions per comparison.
  These are synthetic engineering limits, not capacity targets.

Production retention, authentication, grants, imports and public endpoints remain
pending. See the [architecture](../architecture/curriculum-integration.md) and
[report](../engineering/task-005.7C-report.md).

## Task 005.7B approved and implemented

Explicit [S1-S3 authorization](../architecture/career-switching.md) resolves
DEC-004/005 for FR-26 and PRD-B040-R04 within the synthetic workflow.
0016 adds one Career-owned preview table; curriculum follows in 0017.
Preview expiry is 15 minutes. Active enrollment is required. Confirmation
discontinues the old enrollment and Planning supersedes its active plan.
New plans require separate student confirmation. See the [report](../engineering/task-005.7B-report.md).
Production retention, authentication, grants and public DTOs remain pending.

Task 005.5A explicitly authorizes the five-table 0010 durable operations foundation
and internal synthetic ports. [Source reconciliation](../engineering/durable-operations-source-deviations.md)
records the necessary lifecycle/lease/idempotency/ledger decisions before coding;
[report](../engineering/task-005.5A-report.md) records actual verification. This resolves
DEC-001/004/005/009 only for this narrow persistence boundary. Runtime roles/grants,
production handlers/providers, privacy retention and product workflows remain pending.

All items below require team/developer review; no new architecture, provider, schema, phase commitment or dependency is approved by this task. Severity describes implementation risk. Reviewer/owner is the team, unassigned to individuals. Recommendations are proposals except the explicit approved design direction.

Task 005.1 elaborates DEC-001/003/004/005/006 in the [decision proposals](../architecture/domain-foundation/decision-proposals.md), including alternatives, trade-offs, security, dependencies and subquestions DF-01–10. No status in this register is approved by that planning work. The exact recommended next slice is in the [Task 005 breakdown](../engineering/task-005-breakdown.md).

| ID | Severity | Affected requirements | Conflict / gap | Alternatives | Recommendation | Status |
|---|---|---|---|---|---|---|
| DEC-001 | High | All FR/NFR and supplemental statements | Source drafts vs approved implementation scope | Approve source release labels/thresholds; revise explicitly; keep pending | Keep all scope; approve phases and acceptance before code. Import is not signoff. | pending review |
| DEC-002 | Medium | FR-01 FR-30; all screens | Older PRD brand/light-later vs approved editorial light/dark; compact mark | Use approved direction; retain primary logo; commission compact variant later | Follow user-approved Digital Campus × Midnight Studio; compact mark/vector/licensing pending. | pending review |
| DEC-003 | Critical | FR-01 FR-20 FR-28 FR-29 NFR-01 NFR-03 | Managed identity, role matrix, consent/deletion and vendor governance unspecified | OIDC provider choices; scoped API checks and optional RLS | Review provider/role matrix, adult pilot, data lifecycle and per-table grants before private data. | pending review |
| DEC-004 | Critical | FR-04 FR-08 FR-09 FR-13 FR-18 FR-27 | Owner FKs/provenance/private grants incomplete; evidence owning module conflicts | Composite FKs + service checks; optional RLS; scorer-specific grants | Approve ownership, evidence writer and JSON lifecycles before any domain migration. | pending review |
| DEC-005 | High | FR-08 FR-09 FR-18 FR-21 FR-23 FR-24 FR-29 | Screen workflows exceed contract detail; runtime/DTO contract conformance pending | Reviewed contract patches; explicit documented projections | Freeze lifecycle and per-kind schemas, reload/list APIs and contract fixtures before client generation. | pending review |
| DEC-006 | High | FR-11 FR-12 FR-13 FR-17 FR-21 NFR-04 | Exact Gemini/embedding model, 768 dimensions, privacy/quotas unverified | Provider adapters; licensed static fallback; delayed optional model training | Verify model/dimension/privacy/cost compatibility; no models or provider calls now. | pending review |
| DEC-007 | Critical | FR-08 NFR-02 | Untrusted execution safety exceeds local app isolation | Dedicated hardened runner; controlled local/browser fallback; disable public runs | Keep public execution disabled until independent sandbox gate; never run code in API. | pending review |
| DEC-008 | High | All P0; FR-06 FR-12 FR-20–FR-30 expansions | Three developers / 90 days / ₹5,000; content and four-week pilot timing | Approve staged P0; defer P1/P2 dates explicitly; extend evaluation | Weekly feasibility review; keep complete vision and report at-risk features without removing them. | pending review |
| DEC-009 | High | NFR-05 NFR-06 NFR-08; FR-30 | Production hosting, TLS, backups, recovery, monitoring and billing unselected | Managed credits with verified terms; controlled private pilot | Choose no paid vendor in this task; prove restore and quotas before release. | pending review |
| DEC-010 | Medium | NFR-07; all screens | Missing font/vector assets; prototype token selectors differ; QA historical | Licensed self-hosted assets; fallbacks; implementation accessibility review | Preserve existing fonts and source tokens; approve assets separately; no UI redesign. | pending review |
| DEC-011 | Medium | FR-29; engineering delivery | Docker infrastructure verification completed on follow-up; global pnpm shim repair and ShellCheck availability remain outside scope | Continue pinned cached pnpm invocation; separately review global-tool repair/shell-lint tooling | Integration passed all 5 required tests with cleanup/preservation; retain toolchain pins and existing gates, no global repair here. | tooling review pending; no architecture approval |

## Task 005.2B narrow approval and implementation (2 December 2026)

Developer authorization approves only the permission fence, skills/graph_versions/skill_edges,
explicit metadata registration, bounded standard-library graph primitives, parent-row locking,
immutability guards and isolated PostgreSQL tests. DEC-001/004 and DF-01/02/07/09/10 are
resolved only for this slice; unrelated decisions remain pending. NetworkX is deliberately
not added. See [Task 005.2 report](../engineering/task-005.2-report.md) for exact limits,
trust boundaries and executed verification. No private-data, identity, AI or production
operation approval is implied. No reviewer identity or audit-backed publication is implemented.

## Task 005.3B narrowly approved identity persistence

TASK 005.3B approves permanent UUID users, sole issuer/subject mapping in the new
identity-owned auth_identities table, pending/active/suspended/deletion_pending/deleted
states, atomic epoch persistence, private bounded profiles, the source role vocabulary,
four-table default-deny RLS and atomic synthetic provisioning under caller transactions.
DEC-003/004 are resolved only for these persistence boundaries. No provider, session,
consent, retention, institutional or production-operation decision is approved. Exact
[deviations](../engineering/identity-source-deviations.md) and
[verification report](../engineering/task-005.3B-report.md) delimit implemented behavior.

## Task 005.3C.2 narrow developer approval (4 December 2026)

Explicit developer authorization approves checkpoint C1-C4 and only the persistence
portion of C10, subject to the Task 005.3C.2 safeguards: one consents table in 0005,
nine approved columns, exactly eight purpose codes, NO ACTION FK deviation, ordered
append-only events, exact owner-scoped replay, immutable injected synthetic policies,
and isolated acceptance/security tests. Default optional authority is disabled.
DEC-003/004 are resolved only for this synthetic persistence subset. No C5-C9
implementation, live authentication, runtime grants, operational RLS, legal notice,
retention period, erasure, institution, provider or production activation is approved.
The [historical checkpoint](../engineering/task-005.3C.1-checkpoint.md) is unchanged;
[deviations](../engineering/consent-source-deviations.md) and the
[report](../engineering/task-005.3C.2-report.md) record the actual narrow implementation.

## Task 005.3C.3 narrow developer approval

Explicit authorization approves only provider-independent synthetic ActorContext validation, two own-resource read capabilities, persisted lifecycle/epoch/ownership decisions, consent constraints, opt-in transaction/pool hygiene and disposable RLS verification. DEC-003/004 and checkpoint C5?C7/C10 are resolved only for this synthetic scope. C8 processing/worker and C9 operational/legal activation remain deferred. Administrative/processing capability mappings, real resolver/session provenance, parent-lock command permissions, operational pool integration and exact future grants/policies remain unapproved. No migration is reserved; 0005 remains head. See [authorization contract](../architecture/authorization-foundation.md) and [report](../engineering/task-005.3C.3-report.md).

## Task 005.3D.2 narrow developer approval (9 December 2026)

Explicit developer authorization approves decisions D1–D6 in
[the institution checkpoint](../engineering/task-005.3D.1-checkpoint.md), subject to the
Task 005.3D.2 clarifications: `0006_institution_membership` (down revision `0005`) with
only `lockin.institutions` and `lockin.memberships`, surrogate membership UUID PK with
partial non-terminal uniqueness, `ON DELETE NO ACTION` FKs, canonical slug/cohort bounds,
lifecycle/version guards, preserved initial `activated_at`, zero runtime/PUBLIC grants,
no-policy RLS, and internal `campus` services using `app_users -> institutions -> memberships`
lock ordering. Curriculum subjects, dashboards, analytics, operational RLS/grants,
providers, public endpoints, and specialized security remediation remain deferred. See
[deviations](../engineering/institution-source-deviations.md) and
[report](../engineering/task-005.3D.2-report.md).

## Task 005.4.2 narrow developer approval (15 December 2026)

The developer approved C1-C6 of the [catalog checkpoint](../engineering/task-005.4.1-checkpoint.md). Only career_roles, role_versions and role_requirements in 0007, catalog-owned internal synthetic services, Decimal precision/bounds, mandatory prerequisite closure, pinned graphs, optimistic revisions, atomic structural publication and isolated tests are implemented. C7/C8 are architectural directions only; content, governance, enrollment, personalization, operational authorization and providers remain deferred. Structural publication is not independent human approval. See [deviations](../engineering/role-source-deviations.md) and [report](../engineering/task-005.4.2-report.md).

## Task 005.4.3 draft catalog authorization (16 December 2026)

Explicit authorization implements C7 direction from the [checkpoint](../engineering/task-005.4.1-checkpoint.md): exactly content_items/content_versions/content_skills, strict eight-kind payloads, graph/objective/map consistency, author provenance, optimistic draft services and isolated tests. All decisions and bounds are recorded in the [report](../engineering/task-005.4.3-report.md). C8 review/approval/publication/rollback, operational activation, private scoring, personalization and providers remain deferred. No material table/ownership/dependency departure was needed.

## Task 005.4.4 bounded C8 authorization (16 December 2026)

The developer authorized 0009's four source tables and internal synthetic review/publication/restoration under C8. [Report](../engineering/task-005.4.4-report.md) finalizes typed keys/rubrics/cases/assets, exact revision/fingerprint binding, active independent reviewer/admin eligibility and synthetic license policy. Original learning/coding ownership is retained with application-level orchestration. Existing global-role mutation denial is preserved. No production authentication/grants, actual grading/execution, uploads, new dependencies or durable audit/outbox are approved.


## Task 005.5B explicit continuation approval (18 December 2026)

The developer approved D1-D4 of the [three-table proposal](../engineering/task-005.5B-schema-proposal.md)
after the historical snapshot checkpoint. Exactly enrollments/career_explorations
(career) and lesson_progress (learning) are implemented in 0011_learning_progress,
down revision 0010. This resolves snapshot persistence, one active-or-paused enrollment,
strict interval activity and factual coverage for this synthetic foundation only.

Implementation clarifications: canonical input JSON is retained as text in the JSONB
schema-1 envelope so PostgreSQL can verify its SHA-256 without storing a second copy;
32 MiB is enforced before SQL and by CHECK. UUID/Decimal round trips are exact. Unused
role labels/timestamps are excluded from semantic inputs. Historical replay requires
retaining compatible algorithm code and conveys no current media entitlement.
The combined [lock order](../architecture/student-learning.md) was documented before
implementation; READ ONLY/REPEATABLE READ capture and READ COMMITTED mutations remain
separate. Compatible idempotency replays return current owned projections, without
reapplying changes. Explicit video completion requires complete reported interval
coverage; playback remains unverified activity. Empty/missing resources never imply
completion, and shared curriculum never implies mastery. Only two minimal lifecycle
event types are registered. Runtime grants/policies, authentication, grading, mastery,
readiness, switching, destructive reset and production privacy activation remain deferred.
See the [implementation report](../engineering/task-005.5B-report.md) for actual results.

## Task 005.5C assessment engine foundation (18 December 2026)

Task 005.5C implements the two-table `0012_assessment_engine` slice (`lockin.attempts`
owned by `learning` and `lockin.code_runs` owned by `coding`), down revision `0011`,
with 30 registered domain models and no additional tables. Deterministic scoring uses
exact Python `Decimal` (`ROUND_HALF_EVEN` to 6 places), strict answer validation and
persisted `question_keys.AnswerSpec` (`exact` / `alternatives` on `question_id="main"`).
Explicit persisted multi-question assessments, MCQ option lists, numerical tolerances,
partial-credit policies, negative marking and feedback-release timing policies are not
in the existing `AnswerSpec`/`AssessmentPayload` schemas and remain open contract gaps
requiring future developer approval. Code execution remains explicitly unavailable
(`DEC-007`). See the [Task 005.5C report](../engineering/task-005.5C-report.md).

## Task 005.5D D1-D5 explicit implementation approval (21 December 2026)

The developer approved D1-D5 of the [three-table schema contract](../engineering/task-005.5D-schema-proposal.md)
and clarified first committed admission versus earliest observation, compatible replay
after retirement, immutable canonical configurations, no-op revisions, assisted/mode
exclusion, quantization boundaries, explicit historical time axes and atomic grading
versus backfill. Exactly 0013 adds three intelligence-owned tables with preserved
permission fences and no fourth table or dependency. [Architecture](../architecture/evidence-mastery.md)
defines the implemented contracts; the [report](../engineering/task-005.5D-report.md)
records actual verification. This resolves the approved statistical/persistence subset
of DEC-004/005/006 only. Production calibration/activation, richer question attribution,
providers, privacy activation, readiness and adaptive scheduling remain deferred.

## Task 005.6A R1-R6 explicit implementation approval (23 December 2026)

The 22 December checkpoint stopped under task sections 2/14 because source
revision_states lacked immutable history, exact configuration, CAS and durable
command identity. The developer then explicitly approved R1-R6 of the
[proposal](../engineering/task-005.6A-schema-proposal.md) with clarifications:
exactly three Intelligence-owned tables in 0014, including the additional
revision_history (a documented deviation from the source schema); the uncalibrated
revision-doubling-v1 baseline (1/1/30/x2/reset 1); initialization from accepted
independent evidence only; conservative fresh-item review eligibility with D1-D5
preserved; early/late/historical/reschedule temporal policies; separate per-student
scheduling and reporting command namespaces; factual live queues; unavailable
retention; read-only roadmap composition; and immutable factual weekly reports with
null score/model_id. The [architecture](../architecture/revision-engine.md) defines
the implemented contract; the [report](../engineering/task-005.6A-report.md) records
actual verification. This resolves the approved revision/reporting subset of
DEC-001/004/005/006 only. Repeated-recall outcomes (a future revision-specific
outcome contract), retention modelling, full FR-15 scoring, adaptive planning,
providers and production activation remain deferred and unapproved.

## Task 005.7A P1-P8/A1-A8 explicit implementation approval (23 December 2026)

The 23 December checkpoint stopped before persistence. P1-P8 had been approved, so
it asked for approval of A1-A8 in the [proposal](../engineering/task-005.7A-schema-proposal.md).
The developer approved A1-A8 with clarifications and then gave a final
authorization, which also resolved the prerequisite-priority policy.

What was approved:

- **CI (A1):** deterministic CI integration batching with an exact-union check, a
  parallel `fail-fast: false` matrix and a stable aggregate check named
  "Infrastructure integration". The four batches are intelligence, learning, platform
  and planning.
- **Schema (A2):** exactly four Planning-owned tables in `0015_planning`.
- **Availability (A3):**
  - integer-minute, 15-minute aligned, half-open availability;
  - atomic cross-midnight normalization;
  - an identity-owned `availability_revision` CAS;
  - completeness enforced by the service and structure by the database.
- **Commitments (A4):** immutable commitments with zero-length deadline markers, a
  14-day span and union blocking. Recurrence is deferred.
- **Ownership (A5):** trigger-based enrollment and graph ownership; enrollment
  constraints are unchanged.
- **Confirmation (A6):**
  - independent revalidation at confirmation against authoritative inputs, with
    explicit stale reasons (`prior_changed`, `elapsed`, `inputs_changed`);
  - a ceiling of 896 tasks;
  - the 1 MiB input bound preserved.
- **Priority (A7):**
  - the synthetic, uncalibrated `0.40/0.25/0.20/0.15` priority;
  - Decimal arithmetic;
  - tie-break precedence: preference before UUID;
  - unknown mastery stays unknown.
- **Retention (A8):** immutable history, with unbounded growth documented as a
  production limitation.

Prerequisite-priority resolution: the catalog roadmap contract is authoritative.

- The universe is the mandatory requirements, plus the selected optional
  requirements, plus the prerequisite closure.
- Every prerequisite has an explicit requirement row giving target, weight, semester
  and effort.
- Missing metadata returns `enrollment_invalid`.
- Denominators are positive because they come from that universe.

The [architecture](../architecture/planning-engine.md) defines the implemented
contract; the [report](../engineering/task-005.7A-report.md) records actual
verification. This resolves the approved planning subset of DEC-001/004/005 only.

Still deferred and unapproved:

- public endpoints, runtime grants and production authentication;
- recurrence and notifications;
- providers;
- frontend;
- calibrated priorities and solver-based or optimal scheduling;
- retention and archival.

## Task 005.8A J1–J8 approval and final J9 approval (26 December 2026)

Under the developer's approval of [task-005.8A-proposal.md](../engineering/task-005.8A-proposal.md):

- **J1 (`0018_projects`):** exactly two `projects`-owned tables
  (`project_enrollments`, `project_artifacts`), `NO ACTION` FKs, invoker guards,
  no-policy RLS, zero `PUBLIC`/`lockin_app` grants; no third table or duplicate catalog.
- **J2 (`project-recommend-lex-v1`):** deterministic lexicographic ranking without
  aggregate weights or invented unknown-skill numeric gaps; binary novelty flag from
  prior `project_enrollments` history; explicit measured-deficit vs assessment-need
  reporting.
- **J3 (Prerequisites & `difficulty`):** exact unrounded `observed >= target` for
  prerequisites inside the resolved career universe; `prerequisite_threshold_unspecified`
  outside the role universe (no universal `0.80`); `difficulty = None` (`unavailable`).
- **J4 (Lifecycle):** `active -> completed | cancelled`, terminal immutable, multiple
  active projects across distinct templates, partial unique index per
  `(user_id, content_item_id) WHERE state = 'active'`, no global active-project cap.
- **J5 (Milestones):** unordered milestone completion derived live from immutable
  `project_artifacts` (no progress percentage; resubmissions append rows; completion
  requires approved artifact for every milestone).
- **J6 (Deliverables):** metadata-only (`deliverable_summary`, placeholder
  `object_key`, or unfetched `https://` `external_url`); no uploads, storage, GitHub,
  fetching or execution.
- **J7 (Synthetic rubric review):** single-shot freeze-once `pending -> approved | rejected`
  (`revision 1 -> 2`) by active `reviewer`/`admin` distinct from student, matching exact
  `rubric_fingerprint` and `content_fingerprint`; boolean `met` criterion outcome only
  (no invented numeric weights/thresholds); zero mastery evidence emission.
- **J8 (Boundaries):** `0013` evidence/mastery, `005.7D` readiness, `0015` plans,
  `0016` switching, `0011` lesson progress and deferred `0019` portfolio stay untouched.
- **J9 (final)** approves 10 retained submissions per enrollment and milestone and
  100 per enrollment across all review states. The developer rejected the proposed
  global 64-project cap. J4 governs active enrollment uniqueness. Operations records
  `project.enrolled`, `project.completed`, `project.cancelled`, `project.artifact.submitted`
  and `project.artifact.reviewed` using schema-1 `SyntheticEvent` in the mutation
  transaction. Exact replays create no additional events or submissions.
  Existing bounds include 512 candidates, 256 skills, 32 milestones, 512 characters
  for keys, 2048 for URLs, 2000 for summaries, 16384 review bytes, 1–100 records per
  page and 1000 ms / 3000 ms lock and statement timeouts. Projects runs in `learning`.

This resolves the approved `0018` project foundation subset of `DEC-001/004/005` only;
the broader FR-18 P0/P1 roadmap tension remains explicitly open in traceability.
See [architecture](../architecture/project-recommendation.md) and
[report](../engineering/task-005.8A-report.md).

## Task 005.8B — Portfolio and resume engine (P1–P9 approved; P10 selective)

Developer approval in [task-005.8B-proposal.md](../engineering/task-005.8B-proposal.md)
authorizes `0019_portfolio_resume` (down revision `0018`) subject to explicit conditions:

- **P1 (Ownership & migration):** canonical ownership retained — `projects` owns
  `portfolio_artifacts` and `share_links`; `career` owns `resume_drafts` (no new
  `lockin_api.portfolio` package). Strictly three tables (`48` registered models,
  `49` tables including `alembic_version`, `19` linear migrations, single head `0019`);
  `0001`–`0018` preserved byte-for-byte.
- **P2 (Portfolio persistence):** `NO ACTION` FKs, composite `(id, user_id)` keys,
  pinned content/fingerprint columns, permanent `(user_id, command_id)` identity,
  same-owner `SECURITY INVOKER` trigger (`search_path = pg_catalog, lockin`),
  `DELETE`/`TRUNCATE` blocked, no-policy RLS (`relforcerowsecurity = false`), zero
  `PUBLIC`/`lockin_app` grants.
- **P3 (Provenance & lifecycle):** server-derived `provenance` and `verification_basis`
  (synthetic rubric approval never labeled independent external verification);
  lifecycle `active -> archived` (terminal immutable; archives preserve history and
  invalidate share-link eligibility).
- **P4 (Share links):** hash-only SHA-256 `token_hash`; raw token returned only on
  initial creation (exact replay returns `raw_token = None, replayed = True,
  token_recoverable = False` without regenerating or consuming a slot); no public
  routes, URL resolver or hosting.
- **P5 (Five-way visibility & consent):** separates private content,
  `publication_intent`, `public_portfolio` consent availability (disabled in
  production), read-time effective eligibility (bound to exact consent event,
  revision and policy version so re-granting never reactivates old links) and actual
  public publication (`False` / `disabled_in_milestone`).
- **P6 (Resume versioning):** `lineage_id`/`version` lineage (`draft -> finalized`,
  immutable finalized snapshots, `body_fingerprint`, CAS `revision`, permanent
  `(user_id, command_id)` identity).
- **P7 (Frozen `ResumeBody` v1):** documented in
  [resume-body-schema-v1.md](../architecture/resume-body-schema-v1.md); strict
  canonical UTF-8 JSON matching `lockin.mastery_canonical(jsonb)`; student-entered
  sections tagged `self_reported`; no invented facts, proficiency tiers or `P(L0)` priors.
- **P8 (`resume-generate-factual-v1`):** pure lexicographic career tailoring (no
  aggregate weights, ATS scores or LLM); zero-evidence missing role skills omitted.
- **P9 (Export & boundaries):** structured JSON export (`resume-export-json-v1`,
  `actual_pdf_available = False`) only; no PDF/DOCX libs, GitHub (`0020`), `0013`
  mastery writes, `005.7D` readiness changes, `0018` project mutations or `0015` plan edits.
- **P10 (Final approval):** approved `5` active (unrevoked, unexpired) share links
  per artifact, TTL `60s`–`30 days`, `128 KiB` (`131072` bytes) canonical UTF-8
  `ResumeBody`, per-snapshot section limits (`education <= 16`, `experience <= 32`,
  `certifications <= 32`, `awards <= 32`, `achievements <= 64`, `projects <= 64`,
  `contact_fields <= 16` entries / `<= 200` Unicode chars per value; no silent
  truncation; `project_selection_required` on auto-gather `> 64`), eight schema-1
  `SyntheticEvent` Operations outbox events (`portfolio.artifact.{created,updated,archived}`,
  `portfolio.share.{created,revoked}`, `resume.draft.{created,updated,finalized}`;
  `outcome = cancelled` on `portfolio.share.revoked`, `succeeded` otherwise;
  zero replay/read/expiry emission), and `test_portfolio_resume_integration.py` in
  `BATCHES["learning"]`. Rejected global retention caps (`200` artifacts/student,
  `50` resumes/student, `20` versions/lineage). See
  [report](../engineering/task-005.8B-report.md).

This resolves the approved internal `0019` foundation subset of `FR-23`/`FR-27`;
PDF/DOCX rendering, public portfolio publication, GitHub integration (`0020`) and
historical retention/deletion policy (`DEC-003`) remain open.
See [architecture](../architecture/portfolio-resume.md) and
[report](../engineering/task-005.8B-report.md).

## Task 005.8C synthetic GitHub integration

The developer approved [G1-G7](../engineering/task-005.8C-proposal.md) with
full G2 and no automatic mapping. G1 binds one stable subject and exact consent,
with terminal disconnect and explicit reauthorization of a live subject. G2
adds permanent receipts and attributed activity alongside the original pair.
G3 requires selection and affirmative access, exact attribution and monotone
observations. G4 uses bounded fixtures, one live sync, three attempts and fenced
reconciliation. G5 limits Projects snapshots to private use and Career to a
separate factual preview. G6 preserves unknown mastery and readiness. G7 adds
one job and seven events, with no downstream automation.

The [architecture](../architecture/github-integration.md) and
[report](../engineering/task-005.8C-report.md) record implementation and tests.
DEC-003 and DEC-005 remain open for production credentials, external access,
retention, erasure and reconnection. Terminal disconnection is an internal
milestone limitation.
