# Task 005.8A — Project Recommendation and Guided Project Engine Report

Date: 26 December 2026 (Asia/Calcutta). Branch: `feature/project-recommendation`.
Baseline commit: `af11e3f8` (Merge PR #44; Task `005.7D` commit `18c0971c` in ancestry).
No commit, staging, push, merge or branch change was performed.

**Follow-up.** Task 005.8A.1 resolved the Git history timeout. Both full secret
gates passed and Task 005.8A is ready for publication.
The [scanner report](task-005.8A.1-report.md) records the subsequent publication
decision. The results and blocker below describe the original 005.8A verification.

## 1. Approval and scope summary

J1–J8 were accepted with conditions. Final J9 approval covers the two submission
limits and five Operations events. The developer rejected the global 64-project cap.
The [proposal](task-005.8A-proposal.md) records the decision and the
[architecture](../architecture/project-recommendation.md) defines the contracts.

| Area | Status |
| --- | --- |
| Registered domain models / DB tables | **45** models / **46** tables including `alembic_version` |
| Linear Alembic migrations / head | **18** (`0001`–`0018`), single head `0018` (`down_revision = "0017"`) |
| `0001`–`0017` preservation | `0001`–`0016` raw SHA-256 `ffc1f2e419c10820547dd9e74e0de66cdc20fbbcff72751f1bbb555c972015d9` (LF `e5f5556198823a326fac7ac67c5dbe400b59aefcd6c1c8a322ee085c83be02a2`); `0017_curriculum.py` untouched |
| Original specifications | **17** immutable originals preserved (`30` FR, `9` NFR, `116` traceability rows) |
| Unit & engineering inventory | **1,151** (1,150 retained and one J9 payload contract case) |
| PostgreSQL integration inventory | **391** (387 retained and four J9 cases) |
| Deterministic integration batches | **4** (`intelligence=59`, `learning=102`, `platform=153`, `planning=77`) |
| FR-18 P0/P1 roadmap tension | Preserved openly in `TRACEABILITY.csv` and `decision-register.md` (`DEC-001`) |

## 2. Implemented persistence (`0018_projects`)

Revision `database/migrations/versions/0018_projects.py` creates exactly two
`projects`-owned tables (no third table, no duplicate project catalog; `content_items`,
`content_versions` and `content_skills` remain authoritative):

- **`lockin.project_enrollments`**: `id`, `user_id`, `version_id`, `content_item_id`,
  `content_fingerprint`, `content_review_revision`, `career_enrollment_id` (nullable),
  `role_version_id` (nullable), `graph_version_id`, `rubric_fingerprint` (nullable),
  `state` (`active`, `completed`, `cancelled`), `revision` CAS, `command_id`,
  `command_fingerprint`, `created_at`, `updated_at`, `completed_at`, `cancelled_at`.
  Constraints/indexes: `uq_project_enrollments_id_user_version`,
  `uq_project_enrollments_user_command`, partial unique active index
  `uq_project_enrollments_active_item (user_id, content_item_id) WHERE state = 'active'`,
  history and FK lookup indexes, terminal timestamp ordering, `ON DELETE NO ACTION` on
  all 6 FKs.
- **`lockin.project_artifacts`**: `id`, `enrollment_id`, `user_id`, `version_id`,
  `milestone_key`, `submission_ordinal`, `object_key`, `external_url`,
  `deliverable_summary`, `content_fingerprint`, `submitted_at`, `review_state`
  (`pending`, `approved`, `rejected`), `revision` (`1` pending, `2` reviewed),
  `review` JSONB (`<= 16384` bytes), `rubric_fingerprint`, `reviewer_id`,
  `reviewed_at`, `command_id`, `command_fingerprint`.
  Constraints/indexes: composite FK
  `fk_project_artifacts_enrollment_owner (enrollment_id, user_id, version_id)`,
  `uq_project_artifacts_enrollment_milestone_ordinal`,
  `uq_project_artifacts_user_command`, deliverable-present CHECK, strict `object_key`
  and credential-free `https://` URL CHECKs, summary `1..2000` nonblank CHECK,
  review-state consistency CHECK (`reviewer_id <> user_id`), `ON DELETE NO ACTION` on
  all 5 FKs (11 FKs total across both tables).
- **Database functions & security fences**: `lockin.rubric_fingerprint(uuid)`
  (canonical DB-owned digest matching `lockin.content_fingerprint` style),
  `lockin.guard_project_enrollment()`, and `lockin.guard_project_artifact()` — all
  `SECURITY INVOKER` with `SET search_path = pg_catalog, lockin`. `DELETE`/`TRUNCATE`
  forbidden on both tables. RLS enabled with zero policies and
  `relforcerowsecurity = false`. Zero `PUBLIC` or `lockin_app` privileges on both
  tables and all three functions (verified against `aclexplode` and direct runtime
  connection denials plus idempotent `provision_database` reruns).

## 3. Domain architecture and contracts

See [project-recommendation.md](../architecture/project-recommendation.md) for the
full design specification:

- **Pure contracts & recommender** (`apps/api/src/lockin_api/projects/contracts.py`,
  `recommender.py`): zero ORM, DB, HTTP, subprocess, LLM or embedding imports.
  Implements **`project-recommend-lex-v1`** lexicographic ordering (mandatory gap
  weight desc, mandatory gap count desc, optional gap weight desc, binary novelty desc
  from prior `project_enrollments` history, `estimated_minutes` asc,
  `content_version_id` UUID bytes asc). Deduplicates canonical skill UUIDs across
  objectives intersected with `content_skills`. Separates measured proficiency deficits
  (`below_target`) from assessment/learning needs (`unknown`/`excluded_only`) and
  `pending_reconstruction` without inventing numeric gaps or substituting priors.
- **Prerequisites & `difficulty` (J3)**: exact unrounded `Decimal` comparison
  `observed >= role_requirements.target` inside the resolved career universe;
  `prerequisite_threshold_unspecified` outside it (never defaults to `0.80`).
  Prerequisite-blocked role-aligned projects return in `future_opportunities`.
  `ProjectPayload` is untouched; `difficulty` is always `None` (`"unavailable"`).
- **Lifecycle, milestones, deliverables & review (J4–J7)**: `active -> completed |
  cancelled` only, terminal immutable, no global active-project cap, history preserved
  after content replacement or retirement. Unordered milestones derived live from
  `project_artifacts` (no progress percentage; factual counts only; resubmission
  increments `submission_ordinal`; no submissions once a milestone is `approved`;
  completion requires approved artifact on every milestone). Metadata-only
  deliverables (`deliverable_summary`, placeholder `object_key`, or unfetched
  `https://` `external_url`). Single-shot freeze-once synthetic rubric review by an
  active `reviewer`/`admin` distinct from the student, matching exact
  `rubric_fingerprint`, `content_fingerprint` and `expected_revision = 1`, recording
  strict schema-1 boolean `met` + `notes` with no invented weights or thresholds.
- **Owner persistence & workflows** (`apps/api/src/lockin_api/projects/service.py`,
  `apps/api/src/lockin_api/application/workflows/projects.py`): caller-owned
  `READ COMMITTED` transactions, `lock_timeout <= 1000ms`,
  `statement_timeout <= 3000ms`, savepoint isolation, canonical lock order
  (`app_users` sorted -> catalog -> reads -> `idempotency_keys` ->
  `project_enrollments` -> `project_artifacts`), no hidden commits. Permanent
  `(user_id, command_id)` replay and conflict detection remain distinct from 24-hour
  operational `idempotency_keys`.
- **Preserved boundaries (J8)**: zero writes to `evidence_events`, `skill_estimates`,
  `lesson_progress`, `plan_versions`, `switch_previews` or `portfolio_artifacts`;
  `career_readiness` keeps `projects` unavailable and overall readiness unavailable;
  read-only `EffortProjection` exposes
  `auto_scheduled = False`.

## 4. J9 acceptance and measurements

The initial resource policies permit 10 retained artifacts per milestone per enrollment
and 100 per enrollment. Pending, rejected and approved submissions each count once.
The service and the `0018` guard both check counts after locking the enrollment.
An excess command raises `milestone_submission_limit` or `enrollment_submission_limit`.
Exact replays reuse the existing result. The J4 partial unique index limits active
enrollments per student and stable item. The proposed global limit of 64 was rejected.
Enrollment pagination uses an exclusive `(created_at, id)` cursor, default 20 and
maximum 100. Single-enrollment reads retain complete history.

Operations registers five schema-1 events. The logical identity combines type and
entity UUID. The student's UUID is the outbox owner, the entity UUID is both aggregate
and payload `operation_id`. The envelope contains exactly `schema_version`,
`operation_id` and `outcome`. Enrollment, completion, submission and review use
`succeeded`. Cancellation uses `cancelled`. A successful review records the operation
without exposing the rubric decision. The five types are `project.enrolled`,
`project.completed`, `project.cancelled`, `project.artifact.submitted` and
`project.artifact.reviewed`.

Every successful workflow writes its event before idempotency completion in the same
savepoint. Replays return before the event append. Failed commands and caller rollbacks
leave no outbox rows. The four new integration cases exercise both boundaries, direct
guard enforcement, retained rejection counts, independent students and enrollments,
competing final slots, replay and rollback. The unit case validates registry membership,
schema versions and private-field rejection.

### Recommendation measurements

The earlier 512-project, 256-role-skill fixture measured 1,165.05 ms and 102 SQL
statements. The ranking remains `project-recommend-lex-v1`. The project workflow now
uses the existing locked model read inside its outer mastery command, avoiding one
nested timeout and savepoint cycle. The catalog revalidates role, graph, resource
closure, skill maps and assets in sets. The shared observation reader reads revision
state and processes skill batches of at most 100. Each batch repeats transaction
checks, student locking, model validation, estimate retrieval and evidence aggregation.
Project discovery reads candidates, mappings and eligibility in three statements, then
reads prior item IDs for novelty. PostgreSQL still evaluates eligibility and rubric
functions per version inside the set query.

The final learning batch measured 94 statements for one candidate and 94 for
512 candidates, holding the 256-skill role and captured catalog fixed. The 512-project
evaluation took **1,402.29 ms**. Enrollment took 104.65 ms, submission 87.88 ms,
review 122.05 ms and completion 103.26 ms. These are single synthetic measurements
on PostgreSQL 17.12. The reduction of eight statements establishes less round-trip
work, with no demonstrated latency improvement.

| Statement group | Count |
| --- | ---: |
| Timeout reads and set/restore calls | 35 |
| Savepoints, releases and isolation checks | 21 |
| Student locks and eligibility checks | 11 |
| Model reads and mastery data | 10 |
| Catalog and other reads, including the recursive closure | 15 |
| Project eligibility and prior history | 2 |
| Total | 94 |

The count depends on skill batches and the context path. At fixed role size, the
two measurements show no increase in SQL round trips with candidate count.
Database work and in-memory ranking still scale with catalog size. A future
performance task can measure repeated mastery scope setup and model reads across
batches, and profile database function costs separately.

## 5. Final verification

The frozen setup, both quiet Compose checks, frontend gate and workflow checks passed.
The first full integration attempt encountered a paused Docker Desktop engine and hit
the 600-second subprocess timeout in intelligence. The runner removed its owned
containers and network. After the Linux engine resumed, each batch ran separately
with the same implementation and fresh isolated infrastructure.
ShellCheck was unavailable. Actionlint ran with YAML and expression validation.
The full `pnpm.cmd run check:secrets` rerun failed after 307.25 seconds.
The final rerun also failed after 306.66 seconds with the same generic message.
The wrapper reported a generic failure. A diagnostic invocation of the same pinned
scanner and tool verifier failed in 305.08 seconds with `subprocess_timeout`.
The call chain was `scan:513 → history_inputs:339 → git:129 → execute:107` in
`scripts/secret_scan.py`. The shared 300-second history budget expired during
`git cat-file blob`. The earlier report identified a timeout at the size lookup
on line 336. Both runs stopped before complete history and current-source verification.
All 35 scanner unit tests passed within the backend gate. Publication is blocked.

The backend gate passed locked dependency checks, Ruff, mypy, 1,151 unit and
engineering tests and JUnit validation with zero failures, errors or skips.
Installed dependency compatibility passed. The OSV check reported zero advisories
across 81 locked packages. The two pre-existing cursor cases in `test_content.py`
and `test_roles.py` use `uuid4().hex` during collection. Their generated JUnit
parameter labels vary by run. Both definitions and their four cases are retained.
The raw baseline digest differs. All 1,151 final JUnit identities were unique and
matched a separate collection after normalizing only these two generated labels.
Literal equality to the earlier unit report could not be established.

Specification validation found 17 originals, 30 FRs, nine NFRs and 116 traceability
entries. Git showed no changes to original specifications or migrations 0001–0017.


The first intelligence retry failed in `test_mastery_concurrent_atomic_grading_retries`
with `persistence_conflict` during student scope entry. The complete batch passed on
the next attempt with the same implementation and timeouts. The host clock advanced
during a tool interruption. Pytest reported 6,516.19 seconds for the successful
intelligence run. This elapsed time includes the interruption.

The learning batch passed 102 cases in 275.23 seconds, including the 0018 to 0017
downgrade, vector retention, re-upgrade, Alembic check and permission fences.
The isolated smoke checks verified PostgreSQL, pgvector, Valkey and application
readiness. No developer database or volume was attached.

The four successful isolated batches used the same code and migration state.
The runner verified each report against its partition, then merged the reports and
verified the exact union. All 387 baseline integration identities match the original
JUnit digest. The only additions are the four `test_projects_j9_*` cases.

| Batch | Passed | Pytest seconds | Wall seconds |
| --- | ---: | ---: | ---: |
| Intelligence | 59 | 6,516.19 | 7,662.64 |
| Learning | 102 | 275.23 | 310.99 |
| Platform | 153 | 230.43 | 267.23 |
| Planning | 77 | 257.61 | 290.46 |
| Total | 391 | | |

All 1,542 final test results passed with zero failures, errors or skips. All four
batches cleaned up their owned containers, networks and state. The final migration
inventory has 45 registered models, 46 tables including Alembic, 18 linear migrations
and the sole head `0018`. The failed full-history secret gate blocks publication.

## 6. Changed-file inventory

### New files

- `database/migrations/versions/0018_projects.py`
- `apps/api/src/lockin_api/projects/__init__.py`
- `apps/api/src/lockin_api/projects/models.py`
- `apps/api/src/lockin_api/projects/contracts.py`
- `apps/api/src/lockin_api/projects/recommender.py`
- `apps/api/src/lockin_api/projects/service.py`
- `apps/api/src/lockin_api/application/workflows/projects.py`
- `apps/api/tests/test_projects.py`
- `apps/api/tests/test_projects_integration.py`
- `tests/engineering/test_projects_foundation.py`
- `docs/architecture/project-recommendation.md`
- `docs/engineering/task-005.8A-proposal.md`
- `docs/engineering/task-005.8A-report.md`

### Modified files

- `apps/api/src/lockin_api/db/models.py`, `apps/api/src/lockin_api/operations/contracts.py`
- `scripts/integration.py`
- `tests/engineering/test_career_switching_foundation.py`, `test_curriculum_foundation.py`,
  `test_integration_batches.py`, `test_mastery_foundation.py`, `test_planning_foundation.py`,
  `test_readiness_foundation.py`, `test_revision_foundation.py`
- `apps/api/tests/test_assessment_integration.py`, `test_authorization_integration.py`,
  `test_campus_integration.py`, `test_consent_integration.py`, `test_content_integration.py`,
  `test_curriculum_integration.py`, `test_governance_integration.py`,
  `test_graph_integration.py`, `test_identity_integration.py`, `test_integration.py`,
  `test_mastery_integration.py`, `test_operations_integration.py`,
  `test_planning_integration.py`, `test_revision_integration.py`,
  `test_roles_integration.py`, `test_student_learning_integration.py`
- `database/schemas/README.md`, `domain-ownership.md`, `domain-ownership.json`,
  `domain-ownership.csv`
- `docs/README.md`, `docs/decisions/decision-register.md`, `docs/engineering/ci-cd.md`,
  `docs/engineering/domain-migration-plan.json`, `docs/engineering/domain-migration-plan.md`,
  `docs/engineering/task-005-breakdown.md`, `docs/specifications/TRACEABILITY.csv`

## 7. Remaining product limitations

- No public HTTP endpoints, frontend screens, production authentication or runtime
  grants (`lockin_app` remains denied on both tables and all three functions).
- No file uploads, object storage, GitHub OAuth, repository cloning, external URL
  verification, code execution, automated deployment or LLM evaluation.
- No project `difficulty` classification (`ProjectPayload` unchanged; always `None`).
- No project-derived mastery evidence (`evidence_events` stays `quiz`/`main` only) and
  no project career-readiness component (overall readiness stays unavailable).
- No automated study-plan scheduling (`EffortProjection` is read-only).
- No portfolio artifacts, share links or resume drafts (`0019` deferred).
- ShellCheck is unavailable locally (actionlint YAML/expression checks still run).
- No worker, broker, provider or automatic downstream action consumes project events.
- The full history and current-source gate requires a successful rerun before publication.

## 8. Original tooling handoff

For a separately reviewed tooling change, measure time spent in Git tree enumeration,
size checks and blob reads under the existing history deadline. Replace the repeated
`git cat-file -s` checks with one bounded `git cat-file --batch-check` request over
distinct enumerated object IDs. Require successful exit and exactly one ordered
response per requested ID. Reject missing, extra, malformed, reordered or mismatched
records, non-blob types and excessive sizes. Keep the existing path-and-blob coverage,
byte-length and object-digest checks for every version. Preserve archive expansion,
the revision recheck, current-source verification, redacted probes and all deadlines.

Test malformed and partial output, missing objects, duplicate paths across commits,
both Git object formats, oversized blobs and timeouts. Compare exact input inventories
and full-gate timings on Windows and Linux. This run timed out during blob retrieval,
so measure the remaining per-blob cost before concluding that batching sizes suffices.
Keep the change separate from Projects and require a successful unmodified full gate
on the resulting implementation before publication.
