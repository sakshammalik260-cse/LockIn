# Task 005 implementation breakdown proposal

## Task 005.9A.2 · Internal AI Tutor Engine

The [T1–T10 decisions](../decisions/decision-register.md) authorize a
[synthetic FR-11 workflow](../architecture/ai-tutor-engine.md). The
[execution report](task-005.9A.2-report.md) records the contract tests,
benchmarks and remaining gates. The first slice uses immutable synthetic owner
projections, bounded process-local conversations, deterministic lesson matching,
a scripted teaching port and in-memory usage. The existing 0020 head and 52
registered models remain in place.

Next, review the owner-specific projection interfaces and processing policy.
Keep 0021 Career and 0022 Community ahead of 0023 Mentor. Before separate DDL
approval, revalidate `conversations`, `messages` and `mentor_requests` against
the original sources and current schema. Review lock order, recovery, erasure,
runtime permissions and isolated integration coverage. The 0024 corpus,
public contract, live provider, budget settlement and real-model evaluation
each require additional approval. Voice, paper explanations, transcripts,
visualizers and interviews retain their separate gates.

Task 005.5A implements the [durable operations foundation](../architecture/durable-operations.md)
in 0010 with five planned tables. [Report](task-005.5A-report.md) records actual
verification, source decisions and boundaries. Production workers, product integration,
providers and retention remain deferred; future activation requires separate review.

All slices require developer approval. This is sequencing, not authority to code, migrate, assign people or provision services. Original 30 FR/9 NFR/116 trace entries remain; source P1/P2 functions are not deleted or silently committed to the 90-day deadline.

## Exact recommended Task 005.2

**Recommend a narrow non-personal skill/DAG foundation after explicit signoff.** This is a safer first implementation slice than storing student identities while DEC-003 remains unresolved.

Approval prerequisites: DEC-001's initial slice/acceptance; DEC-004/DF-01/02/09/10 ownership, named constraints/slug/version policy and explicit grant/provisioning behavior; confirmation that no new API, auth or private-data scope is included. Identity-provider, student RLS and model choices are not silently resolved: they remain blockers for later private slices, not reasons to invent them now.

Proposed authorized change set **only if a later task expressly approves it**:

1. Replace blanket current/future runtime DML provisioning with a reviewed allowlisted table/column policy. A proposed zero-table 0002 fence removes unsafe defaults, preserves 0001/vector/migration-history restrictions and is safe under provisioner reruns. Do not create scorer roles until separately approved administrator tooling and a real scorer slice need them.
2. Model exactly **skills, graph_versions, skill_edges** using the existing Base/schema/UUID/timestamp and naming conventions, explicit model registry/Alembic imports, source keys plus approved positive-version/slug/edge constraints. No other **58 source tables**.
3. Author one subsequent three-table migration (illustrative 0003; IDs finalized after approval), graph parent order and explicit minimum grants. No database/application startup DDL, source SQL execution or public admin writer.
4. Include bounded internal draft graph validation/transaction logic in the recommended scope: graph-row serialization, self-edge/cycle checks and deterministic prerequisite traversal using the existing Python stack. There is no authenticated public mutation/publish endpoint in this slice. If developers choose a model-only alternative, revise that scope and acceptance explicitly rather than claiming DAG behavior from schema constraints alone.
5. Add real isolated PostgreSQL schema/FK/unique/check/DAG-concurrency and least-privilege/provisioner-rerun regressions, strengthening the former default-grant expectation; validate one linear head, upgrade/downgrade/re-upgrade, shared vector preservation and clean metadata comparison. Keep all existing gates without skips.
6. Update FR-03/04/29 and NFR-01/06/08 trace entries with actual per-component status/test evidence; do not mark the full FRs implemented from three tables or claim reviewed publication exists.

Acceptance proposal: exactly the three approved catalog tables plus Alembic metadata; no student/private schema; known constraints/indexes present; foreign references/self-edges/duplicate slugs/invalid versions rejected; approved DAG operation tests cannot create cycles under concurrent edits; unlisted/private-table runtime grants absent; no role/history privilege escalation; fresh-database migration cycle and all selected regressions pass. Slug policy, positive-version addition, grant matrix and internal draft graph service are explicit approval items, not changes to original schema in this planning task.

Excluded: app_users/profiles/authentication/JWT/OAuth/consent processing; all other domain tables; product endpoints/UI; assessment scoring/evidence; AI APIs/training/embeddings; new dependencies/lock changes; sandbox execution; cloud/deployment/billing; real student data and production seeds. No paid service or named developer allocation.

If developers instead choose identity-first, require DEC-003's issuer/actor/consent/retention/RLS/grant approvals and replace this scope explicitly; do not add identity to the catalog slice informally.

## Later independently reviewable slices

| Phase | Dependencies | Review/implementation boundary |
|---|---|---|
| 005.3 identity/privacy | Approved DEC-003 and permission policy | Verified subject mapping, private ownership/consent and role tests; auth vendor/package additions require their own approval |
| 005.4 role/content/campus roots | Skill roots + identity as required | Immutable role/content versions, reviewed content workflow, institute/membership/curriculum scope; no wholesale 61-table migration |
| 005.5 trusted assessment/coding source | Typed DEC-005 lifecycle + private grants | Persisted submissions, deterministic scorer/leased job boundaries and reviewed sandbox gate; public runs remain disabled until approved |
| 005.6 intelligence integrity | Approved source provenance/atomic worker transaction | Evidence admission/replay, unknown/null, BKT/version/revision/report/readiness fixtures; priors and accuracy remain provisional |
| 005.7 constrained planning/switching | Enrollment/graph/mastery + availability contracts | Candidate/confirm/CAS, no overlap/rest/exam violation, immutable skill history and explicit user agency |
| 005.8 mentor/research/projects | Content/licenses/privacy/provider/cost and review contracts | Reviewed corpus/RAG, projects/reviewer evidence, factual portfolio; no private corpus leakage or invented evidence |
| Later P1/P2 | Relevant consent/integration/tenant/retention/provider approvals | GitHub/voice/interviews/opportunities/resume/shares/peers/notifications; institutional dashboards/imports/mobile/billing retain scope but no dates or implementation authorization here |

The [24-slice migration plan](domain-migration-plan.md) is a complete dependency review aid, not an instruction to execute all revisions during Task 005. Decide exact scope and capacity at each gate, then record any source deviation and update traceability with actual evidence.

## Task 005.2B implementation status

Developer authorized only 0002 permission_fence and 0003 skill_graph. These revisions and
three models/internal graph primitives are now implemented; all subsequent slices remain
proposals. See [implementation report](task-005.2-report.md). No developer database was migrated.

## Task 005.3B authorized and implemented subset

Only app_users, auth_identities (approved addition), profiles and user_roles are in
0004, with private persistence primitives and default-deny RLS. The previous planning
identity slice included consents; that table is explicitly deferred. Provider, sessions,
authenticated actor policies, institutional relationships, audit/privacy requests and
retention remain separate approval gates. See [report](task-005.3B-report.md).

## Task 005.3C.2 authorized and implemented subset

0005 implements only synthetic consent persistence under explicit checkpoint C1-C4
and persistence-C10 approval: nine columns, eight engineering purpose codes, ordered
append-only grant/withdrawal events, exact request replay, NO ACTION source deviation
and disabled-by-default synthetic policy catalogue. Private runtime access stays denied;
all 17 prior integration cases remain required with additional consent cases.
See [report](task-005.3C.2-report.md) and [deviations](consent-source-deviations.md).

Recommend separately authorized Task 005.3C.3 for provider-independent synthetic actor
validation and transaction/pool context tests only, without production policy/grant
activation. Live resolver/session authority, parent-lock command privileges and pool
cleanup must be reviewed before any operational consent write. No new role, definer
interface, authentication provider, institutional membership or privacy worker is
implicitly authorized. Later illustrative migration numbers are not reservations.

## Task 005.3C.3 implemented synthetic subset

Explicit developer authorization covers the [synthetic authorization foundation](../architecture/authorization-foundation.md): minimal persisted actors, own-profile and own-consent-history decisions, default denial, lifecycle/epoch revalidation, consent composition and transaction/pool/RLS tests. All 41 prior PostgreSQL identities remain required. No runtime activation, new migration, role or dependency is introduced. Recommend a separately authorized resolver/session and narrow locking-command architecture review next, before operational authorization or optional processing. Actual results are in the [report](task-005.3C.3-report.md).

## Task 005.3D.2 implemented institution and membership subset

Explicit developer authorization approves D1–D6 in [the institution checkpoint](task-005.3D.1-checkpoint.md)
and implements `0006_institution_membership` (`lockin.institutions` and `lockin.memberships`)
plus internal `lockin_api.campus` models and transactional services. All 90 prior PostgreSQL
integration identities remain required alongside 10 new campus identities (minimum 100).
No curriculum subjects, dashboards, analytics, operational RLS, runtime grants, or endpoints
are introduced. See [deviations](institution-source-deviations.md) and [report](task-005.3D.2-report.md).

## Task 005.4.2 completed implementation scope

C1-C6 of [005.4.1](task-005.4.1-checkpoint.md) authorize the three-table 0007 role template slice and internal synthetic catalog services. [Implementation report](task-005.4.2-report.md) records actual gates and limitations. C7/C8 remain architecture only. Recommended next task: detailed 0008 content/objective contract checkpoint, then separately authorized draft persistence; no personalized generator or provider is bundled here.

## Task 005.4.3 completed draft content scope

0008 implements three catalog content tables, eight typed payload kinds, version-local objectives and atomic internal draft services under the [005.4.1 C7 direction](task-005.4.1-checkpoint.md). [005.4.3 report](task-005.4.3-report.md) records exact contracts, source decisions and actual checks. Recommended next: separately review/authorize 0009 content-governance and private scoring contracts. No publication, student state, personalized engine or provider is included.

## Task 005.4.4 implemented internal governance

0009 implements C8's bounded synthetic review/publication workflow and four source tables, retaining registry ownership and private/public projection separation. [Report](task-005.4.4-report.md) records exact contracts and actual gates. Recommended next: separate architecture review for 0010 durable audit/outbox/idempotency integration; production identity, permissions and activation still require approval. No student grading, runner, upload or provider is included.

## Task 005.4.5 implemented generic roadmaps

The deterministic [catalog roadmap engine](../architecture/catalog-roadmap.md) follows
checkpoint section 6 without a migration. It projects exact role/graph versions into
eight semester milestones, adds explicitly selected optional closure, matches eligible
governed resources and reports exact effort/coverage with stable input fingerprints.
Read-only database composition requires a consistent catalog snapshot. The
[report](task-005.4.5-report.md) records tests, synthetic measurements and historical
replay limitations. Student readiness, adaptive schedules and production activation
remain deferred. Recommended next: separately reviewed 0010 durable operations.

## Task 005.5C implemented assessment engine

`0012_assessment_engine` (down revision `0011`) implements `attempts` (`learning`) and `code_runs` (`coding`), pure deterministic `Decimal` scoring, atomic submit/grade + `lesson_progress` synchronization, learner-safe feedback without exposing private answer keys, Task `005.5D` mastery handoff DTOs, and a deferred code-execution metadata boundary (`DEC-007`). Untrusted sandbox execution, `0013` evidence/mastery models, public endpoints and LLM grading remain deferred. See [Task 005.5C report](task-005.5C-report.md).

## Task 005.5D implemented evidence and synthetic mastery

Under explicit D1-D5 approval, 0013 adds exactly model_versions, evidence_events and
skill_estimates (intelligence): authoritative validated singleton observations,
immutable synthetic BKT configuration, bounded deterministic replay and versioned
projections. Grading composition/backfill and read-only enrollment-roadmap projection
preserve domain boundaries. No public API, provider, calibrated confidence/readiness
score, career switch or scheduling. See [architecture](../architecture/evidence-mastery.md)
and [verification report](task-005.5D-report.md). Next: review evidence lifecycle and
long-history policy, followed by separately approved 0014 revision/report contracts.

## Task 005.6A implemented revision scheduling and factual weekly reports

Under explicit R1-R6 approval, 0014 (down revision 0013) adds revision_states,
the approved additional append-only revision_history and weekly_reports
(intelligence). Deterministic revision-doubling-v1 scheduling, deferred
projection/history equality, permanent per-student command namespaces and
immutable factual report revisions (score/model_id null). Repeated recall,
retention modelling, full FR-15 scoring and reports whose breakdown exceeds
1 MiB remain deferred. See [architecture](../architecture/revision-engine.md)
and [verification report](task-005.6A-report.md).

## Task 005.7A implemented planning, corrective roadmap and timetable

Under explicit P1-P8/A1-A8 approval and final authorization:

- **Migration:** 0015 (down revision 0014) adds availability, commitments,
  plan_versions and plan_tasks (planning).
- **CI:** Phase A first split the integration gate into four deterministic isolated
  batches (intelligence, learning, platform, planning). It has an exact-union check
  and a stable aggregate "Infrastructure integration" check.
- **Scheduler:** deterministic, uncalibrated `planning-greedy-v1`.
- **Candidates and confirmation:** immutable candidates; CAS confirmation with
  independent revalidation and explicit stale reasons; corrective prerequisite tasks
  with derived provenance.
- **Never:** task completion never awards mastery.
- **Deferred:** career-switch preview, public endpoints, runtime grants, recurrence,
  notifications, calibrated priorities and solvers.

See [architecture](../architecture/planning-engine.md) and the
[verification report](task-005.7A-report.md).

## Task 005.7B career switching and skill gaps

Under S1-S3, 0016 implements the Career-owned switch_previews table.
The internal student workflow compares exact role and graph versions,
projects skill gaps and declared effort and confirms a single atomic switch.
Planning supersedes the previous plan and requires separate confirmation for
any replacement. See the [architecture](../architecture/career-switching.md)
and [verification](task-005.7B-report.md).

## Task 005.7C curriculum integration

Under C1-C5, 0017 implements the Campus-owned curriculum_subjects and subject_skills
tables. Students and institution coordinators create immutable subject versions with
explicit skill mappings. A read-only workflow compares exact subject versions with an
exact career role version, keeping mapping coverage separate from observed mastery.
Persisted curriculum selection, imports, term templates, academic progress and public
endpoints remain deferred. See the [architecture](../architecture/curriculum-integration.md)
and [verification](task-005.7C-report.md).

## Task 005.7D career readiness

A read-only workflow evaluates observed mastery against one exact role version or pinned
enrollment, with separate mandatory and optional coverage, prerequisite gaps and next
actions. No table, migration, endpoint or ranking was added. The breakdown originally listed
readiness fixtures under 005.6; Tasks 005.5D and 005.6A deferred them, and 005.7D was assigned
by the developer. Under the [S1-S6 approval](task-005.7D-scoring-proposal.md) it reports
attainment on assessed skills, evidence coverage and verified target coverage. Assessed
attainment is not overall career readiness, which stays unavailable.
See the [architecture](../architecture/career-readiness.md) and
[verification](task-005.7D-report.md).

## Task 005.8A project recommendation and guided project engine

Under J1–J8 approval (with conditions) and final J9 approval in
[task-005.8A-proposal.md](task-005.8A-proposal.md), `0018_projects` (down revision
`0017`) implements exactly `project_enrollments` and `project_artifacts` (`projects`
domain; `45` models, `46` tables including Alembic, single head `0018`). Delivers pure
`project-recommend-lex-v1` deterministic ranking, exact prerequisite/difficulty gates,
explicit version-pinned lifecycle, unordered derived milestone progress, metadata-only
deliverables, single-shot synthetic rubric review and read-only planning effort
projections. J9 enforces 10 retained submissions per milestone per enrollment and
100 per enrollment and records five typed Operations outbox events. The global
64-project cap was rejected. The only active uniqueness rule is per student and
stable item. Evidence, mastery, readiness, planning, lesson progress, career switching
and portfolio publication are outside the project event contract.
See [architecture](../architecture/project-recommendation.md) and
[verification](task-005.8A-report.md).

## Task 005.8B portfolio and resume engine

Under `P1`–`P9` and final `P10` approval in
[task-005.8B-proposal.md](task-005.8B-proposal.md), `0019_portfolio_resume` (down
revision `0018`) implements exactly `portfolio_artifacts`, `share_links` (`projects`
domain) and `resume_drafts` (`career` domain) — `48` registered models, `49` tables
including `alembic_version`, `19` linear migrations, single head `0019`. Delivers
server-derived provenance, `active -> archived` artifact lifecycle, hash-only expiring
revocable share links with five-way consent-gated read-time eligibility, lineage-versioned
`draft -> finalized` resumes against frozen [ResumeBody v1](../architecture/resume-body-schema-v1.md),
pure lexicographic `resume-generate-factual-v1` tailoring and structured JSON export
(`resume-export-json-v1`). Enforces all approved P10 bounds (`5` active links/artifact,
`60s`–`30d` TTL, `128 KiB` canonical `ResumeBody`, `education <= 16`, `experience <= 32`,
`certifications <= 32`, `awards <= 32`, `achievements <= 64`, `projects <= 64`,
`contact_fields <= 16` entries / `<= 200` Unicode chars per value; no silent truncation;
`project_selection_required` on auto-gather `> 64`) and emits all eight schema-1
`SyntheticEvent` Operations lifecycle events atomically inside each mutating savepoint.
Rejected global retention caps (`200`/`50`/`20`) remain omitted. No PDF/DOCX rendering,
public routes/hosting, GitHub (`0020`), LLM calls or runtime grants are included.
See [architecture](../architecture/portfolio-resume.md) and
[verification](task-005.8B-report.md).

## Task 005.8C GitHub integration

[Full G1-G7 approval](task-005.8C-proposal.md) implements 0020 after 0019.
Integrations owns connections, selected repository metadata, permanent commands
and exact commit and pull request attribution. Operations owns fenced retries and
outbox events. Projects pins private snapshots. Career offers a read-only preview.
The [architecture](../architecture/github-integration.md) and
[report](task-005.8C-report.md) describe the synthetic scope. Production OAuth,
live sync, public sharing, resume persistence and mapping require separate review.
