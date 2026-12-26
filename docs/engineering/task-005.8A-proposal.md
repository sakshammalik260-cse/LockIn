# Task 005.8A project recommendation and guided project engine proposal

**J1–J8 approved with conditions. Final J9 decision, 26 December 2026.**

The initial resource policies allow 10 retained submissions per milestone per enrollment
and 100 per enrollment across all milestones. Pending, rejected and approved rows count.
Exact replays reuse the original result. The proposed global limit of 64 active projects
was rejected. J4 allows one active enrollment per student and stable content item.
The five proposed schema-1 outbox types are approved for atomic lifecycle recording.
The learning batch contains the project integration suite. See the
[architecture](../architecture/project-recommendation.md) and [report](task-005.8A-report.md).

The original proposal below records the options before approval.

26 December 2026, Asia/Calcutta. Working identifier: **005.8A** (verified against the
[Task 005 breakdown](task-005-breakdown.md) `005.8` slot and Task `005.7D` report noting
migration `0018` belongs to projects). Branch: `feature/project-recommendation`.

No migration, model, service, registry edit, dependency or test file was modified. Only
this checkpoint proposal was added.

## 1. Why implementation stopped

Task 005.8A sections 3, 4, 5, 6, 9, 10, 12 and 25 require stopping for narrow approval
when source contracts lack approved persistence, lifecycle or mathematical definitions.
Direct inspection of the 17 immutable originals and implemented codebase confirmed four
blocking gaps:

1. **No project recommendation formula or weights exist in any source (section 6).**
   [AI_ML_ARCHITECTURE.md](../specifications/original/AI_ML_ARCHITECTURE.md) §6 states
   one sentence only: *"Projects: filter by required skill evidence and available time;
   score overlap/novelty and explain why; independent reviewer or tests evaluate
   milestones."* [intelligence_reference.py](../specifications/original/intelligence_reference.py)
   contains only `bkt_update`, `readiness` and `weekly` — **no project recommender**.
   [openapi.yaml](../specifications/original/openapi.yaml) (`get_projects_recommended`,
   line 3354) returns generic `ContentSummaryPage` with no query parameters, weights,
   score fields or tie-breakers.
2. **No prerequisite mastery threshold or project `difficulty` exists (sections 4 & 5).**
   `ProjectPayload` in [content_payloads.py](../../apps/api/src/lockin_api/catalog/content_payloads.py)
   (lines 213–223) has `estimated_minutes`, `objectives`, `prerequisite_skill_ids`,
   `milestones`, `expected_deliverables` and `rubric_refs`, but **no `difficulty` field**
   (unlike `PaperPayload`/`InterviewPayload`). The `p >= 0.80` rule in
   `AI_ML_ARCHITECTURE.md` §2 is an unapproved "candidate mastery" label, explicitly
   excluded as a general gate in [Task 005.7D](task-005.7D-scoring-proposal.md).
3. **Source `0018` schema cannot enforce ownership, pins, immutability or review
   provenance (section 3, `DF-07`).**
   [schema.sql](../specifications/original/schema.sql) lines 470–491 define
   `project_enrollments` with unconstrained `state text` and `user_id ON DELETE CASCADE`,
   and `project_artifacts` with mutable `review jsonb`, no `review_state`, no
   `reviewed_at`, no rubric/content fingerprint provenance, no composite owner/version
   binding and no resubmission lineage. Both
   [domain-ownership.md](../../database/schemas/domain-ownership.md) (lines 756, 772),
   [domain-migration-plan.json](domain-migration-plan.json) (line 354,
   `DEC-001/004/005`) and [evidence-integrity.md](../architecture/domain-foundation/evidence-integrity.md)
   (line 39) explicitly flag these missing contracts.
4. **Source lifecycle, milestone ordering and P0/P1 scope are undefined or conflicting
   (sections 2, 9, 10, 12).**
   No source defines allowed `project_enrollments.state` values, state transitions,
   multiple-active-project policy, duplicate template enrollment rules, self-reported
   versus reviewed completion or sequential milestone enforcement (`ProjectPayload.milestones`
   has no `prerequisite_milestone_codes`). The PRD marks `FR-18` **P0**, while PRD
   block 250 lists `projects` under **P1** (`DEC-001`).

## 2. Verified preflight baseline

All expected baseline counts matched verbatim on clean branch
`feature/project-recommendation` at `af11e3f8` (Merge PR #44; Task `005.7D` commit
`18c0971c` is in ancestry):

| Item | Verified baseline |
| --- | --- |
| Registered domain models / DB tables | `43` models / `44` tables including `alembic_version` |
| Linear Alembic migrations / head | `17` (`0001`–`0017`) / single head `0017` |
| Raw SHA-256 of `0001`–`0016` | `ffc1f2e419c10820547dd9e74e0de66cdc20fbbcff72751f1bbb555c972015d9` |
| Unit and engineering tests collected | `1,137` |
| PostgreSQL integration tests collected | `377` (`1,514` total collected identities) |
| Deterministic integration batches | `4` (`intelligence`, `learning`, `platform`, `planning` in `scripts/integration.py`) |
| Original specification artifacts | `17` (`61` tables, `103` operations, `110` schemas, `116` trace rows) |
| Requirements | `30` FR / `9` NFR / `116` traceability rows |
| `scripts.verify_specifications` | Passed (`656` local links, `0` credential pattern hits) |

Note on `scripts/integration.py` batch modules: `intelligence` (`mastery`, `revision`),
`learning` (`student_learning`, `assessment`, `governance`, `roadmap`, `content`,
`roles`), `platform` (`authorization`, `operations`, `graph`, `integration`, `consent`,
`campus`, `identity`, `curriculum`), `planning` (`planning`, `career_switching`,
`career_readiness`).

## 3. Source requirements and existing contracts

| Requirement / source | Current state / boundary |
| --- | --- |
| `FR-18` (P0; PRD block 46 / SDD block 566) | Governed `project` content kind exists in `0008`/`0009` with `ProjectPayload` and `RubricSpec` (`question_keys` criterion `target_id`s match `{m.code for m in payload.milestones}`). Operational `project_enrollments` and `project_artifacts` (`0018`) are **not implemented**. |
| `PRD-B084` / `API_GUIDE.md` | `/projects/recommended`, `POST/GET /projects`, `POST /projects/{project_id}/artifacts`, `POST /admin/project-artifacts/{artifact_id}/review` (P0), `POST /uploads` (P0, excluded here). |
| `FR-15` (weekly report) | `15%` reviewed-milestone dimension stays unavailable until reviewed milestones exist; Task `005.8A` does not alter `weekly_reports` (`score = NULL`). |
| `FR-19` ([career readiness](../architecture/career-readiness.md)) | `projects` remains listed in `UNAVAILABLE_SOURCES`; readiness metrics (`attainment`, `evidence_coverage`, `verified_target_coverage`) stay unchanged and overall readiness stays unavailable. |
| `FR-13` ([evidence/mastery](../architecture/evidence-mastery.md)) | `evidence_events` (`0013`) accepts **only** singleton `quiz` `main` assessments (`D1–D5`). Project completion or review **must not** emit mastery evidence in `005.8A`. |
| `FR-27` (portfolio, `0019`) | `portfolio_artifacts` / `share_links` / `resume_drafts` are deferred to `0019`. Stable IDs (`project_enrollments.id`, `project_artifacts.id`) are preserved for future links. |
| `NFR-01/03/04/06/08` | Zero `PUBLIC`/`lockin_app` grants, no-policy RLS (`relforcerowsecurity=false`), `SECURITY INVOKER` guards, `NO ACTION` FKs, explicit caller transactions and bounded idempotency/outbox. |

## 4. Narrow decisions requested (`J1`–`J9`)

### J1. Migration `0018_projects` schema extensions (`projects` domain, blocking)

Keep **strictly two** source-assigned tables (`project_enrollments`, `project_artifacts`,
owned by a new `projects` package — total becomes **45 models / 46 tables**, single head
`0018`, physical parents `0004`, `0008`, `0009`). No third table and no duplicate project
catalog (`content_items`/`content_versions`/`content_skills` remain authoritative).

**Proposed `lockin.project_enrollments` columns:**

| Column | Proposed contract |
| --- | --- |
| `id` | UUID PK, `gen_random_uuid()` |
| `user_id` | UUID NOT NULL FK `app_users(id) ON DELETE NO ACTION` |
| `version_id` | UUID NOT NULL FK `content_versions(id) ON DELETE NO ACTION` (guard verifies `content_items.kind = 'project'`) |
| `content_item_id` | UUID NOT NULL FK `content_items(id) ON DELETE NO ACTION` (matches `content_versions.item_id`; supports duplicate-lineage policy in `J4`) |
| `content_fingerprint` | TEXT NOT NULL `^[0-9a-f]{64}$` (pins `review_fingerprint` and `lockin.content_fingerprint(version_id)` at enrollment) |
| `content_review_revision` | BIGINT NOT NULL `>= 1` |
| `career_enrollment_id` | UUID NULL FK `enrollments(id) ON DELETE NO ACTION` (optional pinned career context; guard checks same `user_id`) |
| `role_version_id` | UUID NULL FK `role_versions(id) ON DELETE NO ACTION` (paired with `graph_version_id` if provided) |
| `graph_version_id` | UUID NOT NULL FK `graph_versions(id) ON DELETE NO ACTION` (matches `body->>'graph_id'`) |
| `rubric_fingerprint` | TEXT NULL `^[0-9a-f]{64}$` (pins `RubricSpec` digest if present on the project version) |
| `state` | TEXT NOT NULL (exact enum per `J4`) |
| `revision` | BIGINT NOT NULL `>= 1` (optimistic CAS) |
| `command_id` | UUID NOT NULL, UNIQUE `(user_id, command_id)` (permanent creation idempotency) |
| `command_fingerprint` | TEXT NOT NULL `^[0-9a-f]{64}$` |
| `created_at` / `updated_at` / `completed_at` / `cancelled_at` | `TIMESTAMPTZ` database-assigned via `clock_timestamp()` |

Unique composite `uq_project_enrollments_id_user_version (id, user_id, version_id)` for
composite FK binding from `project_artifacts`. Indexes: `(user_id, created_at, id)`,
`(version_id)`, `(content_item_id)`.

**Proposed `lockin.project_artifacts` columns:**

| Column | Proposed contract |
| --- | --- |
| `id` | UUID PK, `gen_random_uuid()` |
| `enrollment_id` | UUID NOT NULL FK `project_enrollments(id) ON DELETE NO ACTION` |
| `user_id` | UUID NOT NULL FK `app_users(id) ON DELETE NO ACTION` |
| `version_id` | UUID NOT NULL FK `content_versions(id) ON DELETE NO ACTION` |
| `milestone_key` | TEXT NOT NULL (`^[a-z][a-z0-9_-]{0,63}$`, validated against `ProjectPayload.milestones`) |
| `submission_ordinal` | INTEGER NOT NULL `>= 1` (`UNIQUE (enrollment_id, milestone_key, submission_ordinal)` — immutable resubmissions create new rows) |
| `object_key` | TEXT NULL (bounded synthetic metadata reference only; see `J6`) |
| `external_url` | TEXT NULL (`https://` syntax-validated only, never fetched; see `J6`) |
| `deliverable_summary` | TEXT NULL (bounded `1..2000` chars plain text; see `J6`) |
| `content_fingerprint` | TEXT NOT NULL `^[0-9a-f]{64}$` (matches parent enrollment pin) |
| `submitted_at` | `TIMESTAMPTZ` NOT NULL `clock_timestamp()` |
| `review_state` | TEXT NOT NULL (`pending`, `approved`, `rejected`, default `pending`) |
| `revision` | BIGINT NOT NULL `>= 1` (`1` on insert, `2` once reviewed) |
| `review` | JSONB NULL (schema-1 strict rubric criterion outcomes `<= 16384` bytes; NULL iff `review_state='pending'`; frozen once reviewed) |
| `rubric_fingerprint` | TEXT NULL `^[0-9a-f]{64}$` (required when reviewed against a `RubricSpec`) |
| `reviewer_id` | UUID NULL FK `app_users(id) ON DELETE NO ACTION` (distinct from `user_id`, active `reviewer`/`admin` role) |
| `reviewed_at` | `TIMESTAMPTZ` NULL (required iff `review_state IN ('approved','rejected')`) |
| `command_id` / `command_fingerprint` | Permanent submission command identity, UNIQUE `(user_id, command_id)` |

Composite FK `fk_project_artifacts_enrollment_owner (enrollment_id, user_id, version_id)
REFERENCES project_enrollments (id, user_id, version_id) ON DELETE NO ACTION`. Guards:
reject `DELETE`/`TRUNCATE`; freeze all submission fields after insert; allow exactly one
transition `pending -> approved | rejected` (`revision 1 -> 2`), locking all review
fields permanently afterward.

**Alternatives:** keep bare source columns (cannot enforce ownership, pin integrity,
CAS or freeze-once review); add a 3rd `project_milestones` or `project_reviews` table
(unnecessary extra persistence beyond `0018`).
**Recommendation:** approve the two-table column extensions above.

### J2. Deterministic project recommendation ranking formula (blocking)

Sources specify **eligibility filters** (skill evidence, available time) and qualitative
signals (*"overlap/novelty and explain why"*), with **no numeric weights**.

For each governed published project `P` matching the active `graph_version_id`:
let `R` be the student's role requirement universe (mandatory closure `M`, selected
optional closure `O`), `S_target(P)` be the deduplicated union of canonical skill UUIDs
in `P.objectives` (intersected with `content_skills`), and `G` be the subset of `R`
whose observed mastery is `below_target`, `unknown` or `excluded_only` (separating
mandatory gap skills `G_M` from optional gap skills `G_O`, and non-gap already-met
skills `R_met`).

- **Option A (Recommended — transparent lexicographic baseline, no magic weights):**
  Mirrors `catalog/roadmap.py` (`mapping-weight-1`). Hard filter eligible projects
  (optionally bounded by caller `max_estimated_minutes`), classify every candidate
  (`eligible`, `prerequisites_unmet`, `prerequisites_need_assessment`,
  `outside_role_requirements`, `unavailable_or_incompatible`), and rank **only**
  eligible role-aligned candidates deterministically by:
  1. `mandatory_gap_weight_covered` descending (exact `Decimal` sum of
     `role_requirements.weight` over `S_target(P) ∩ G_M`, deduplicated per skill UUID),
  2. `mandatory_gap_skill_count` descending (`|S_target(P) ∩ G_M|`),
  3. `optional_gap_weight_covered` descending (never overrides mandatory gaps),
  4. `novelty_flag` descending (`1` if no prior enrollment for `P.content_item_id`, else `0`),
  5. `estimated_minutes` ascending (prefer smaller effort on ties),
  6. `content_version_id` UUID bytes ascending (canonical total tie-breaker).
  Every component is reported factually alongside algorithm version
  `project-recommend-lex-v1`. Zero invented percentage weights or "success probability".
- **Option B (explicitly approved composite weights):** define exact rational/Decimal
  weights `(w_gap, w_overlap, w_novelty, w_effort)` summing to `1` and exact
  normalization bounds (e.g., `overlap = |S_target ∩ R| / |S_target|`,
  `novelty = 1 / (1 + prior_count)`).
- **Option C (eligibility/filter only, defer ranking):** return matching projects sorted
  by UUID without claiming relevance order.

### J3. Prerequisite mastery threshold & project `difficulty` (blocking)

- **Prerequisite mastery check** (for each `prereq_id` in `P.prerequisite_skill_ids`):
  - **Option A (Recommended):**
    - If `prereq_id` has an explicit requirement row in the pinned `role_version_id`,
      require observed mastery `p >= role_requirements.target` (exact unrounded comparison).
      `below_target` -> `prerequisites_unmet`; `unknown`/`excluded_only` ->
      `prerequisites_need_assessment`; `pending_reconstruction` ->
      `prerequisites_need_assessment` (with `pending_reconstruction` diagnostic).
    - If `prereq_id` is **outside** the selected role's requirement rows, report
      `prerequisite_threshold_unspecified` (and treat as `prerequisites_need_assessment`,
      never satisfied automatically and never inventing `0.80`!).
    - Never substitute model prior `P(L0)=0.30` for unknown mastery.
  - **Option B:** adopt a single explicit synthetic threshold (e.g., `0.80`) for all
    prerequisites (requires explicit versioned policy approval, distinct from `005.7D`).
  - **Option C:** require any accepted independent observation (`>= 1` event) regardless
    of probability.
- **Difficulty field:** `ProjectPayload` (`0008`/`0009`) has no `difficulty` column.
  **Recommendation:** expose `difficulty = None` (`"unavailable"`) in `005.8A` rather
  than altering `ProjectPayload` or inferring difficulty from `estimated_minutes`.

### J4. Student project lifecycle & concurrency policy (blocking)

- **State enum & transitions:**
  - **Option A (Recommended):** `active`, `completed`, `cancelled` (no implicit pause/archive
    yet). Allowed: `active -> completed` (explicit student action; does **not** claim
    reviewer verification unless every milestone has an `approved` artifact — record
    completion status separately from artifact review status!), `active -> cancelled`.
    Terminal `completed`/`cancelled` rows are immutable; restarting creates a new
    enrollment row.
  - **Option B:** add `paused` (`active <-> paused`) and/or `archived`.
- **Duplicate/concurrent active projects:**
  - **Option A (Recommended):** allow **multiple** concurrent active projects across
    distinct templates, but enforce **at most one `active` enrollment per
    `(user_id, content_item_id)`** via partial unique index
    `uq_project_enrollments_active_item ON project_enrollments (user_id, content_item_id) WHERE state = 'active'`.
  - **Option B:** strictly one active project globally per student (like `0011` career
    enrollments).
- **Career switching:** active/historical project enrollments are **never** cancelled,
  restarted or transferred by a career switch. Historical reads report relevance against
  both the original pinned context and an optional current role version.

### J5. Milestone ordering & progress derivation (blocking)

`ProjectPayload.milestones` is an ordered tuple (`1..32`) with no
`prerequisite_milestone_codes`.

- **Progress storage:** derive milestone status live from `project_artifacts` (`not_submitted`,
  `submitted_pending_review`, `approved`, `rejected_resubmit_available`) — **no**
  duplicated milestone progress table/column. Keep `lesson_progress` (`0011`) untouched
  unless explicitly invoked by the learner; project enrollment/completion never writes
  `lesson_progress` automatically.
- **Ordering:**
  - **Option A (Recommended):** allow submitting milestones in **any** order (since the
    source payload defines no milestone dependency edges); still expose ordinal position.
  - **Option B:** enforce strict sequential ordinal order (`i` requires `i - 1` approved
    or submitted).

### J6. Deliverable metadata contract without uploads/GitHub (blocking)

Task `005.8A` forbids arbitrary file uploads, object storage, GitHub OAuth, repo
cloning, URL fetching and code execution.

- **Recommendation:** `project_artifacts` requires **at least one** of:
  - `deliverable_summary` (`1..2000` nonblank plain text chars, no NUL bytes),
  - `object_key` (bounded synthetic placeholder key `projects/{user_id}/{enrollment_id}/{milestone_key}/...`, never read from storage), or
  - `external_url` (syntax-only `https://`, `<= 2048` chars, no credentials/whitespace, never fetched).
  Reject any raw upload bytes or unvalidated schemes (`http://`, `file://`, `javascript:`).
  Mark external verification / automated tests / upload storage as `"unavailable"`.

### J7. Project evaluation & P0/P1 scope (`DEC-001`)

- **Option A (Recommended):** implement internal synthetic single-shot rubric review
  (`review_artifact`: `pending -> approved | rejected`, distinct active `reviewer`/`admin`
  actor distinct from student, matching `RubricSpec` criterion `target_id` = `milestone_key`
  or explicit `criteria_results`, frozen once, zero LLM calls, **zero `evidence_events`
  emission**). Clearly distinguish `self_reported_completion` from `reviewed_milestone`.
- **Option B:** submission metadata only; leave reviewer evaluation to a later task.

### J8. Read-only / deferred domain boundaries (confirmation)

Confirm:
- **Evidence & mastery (`0013`):** unchanged; zero writes from projects.
- **Career readiness (`005.7D`):** unchanged; `projects` remains unavailable; overall
  readiness stays unavailable.
- **Planning (`0015`):** export read-only project recommendation/effort projection DTOs
  only; no silent modification or auto-scheduling of `plan_versions`.
- **Career switching (`0016`):** unchanged; preserves all project history.
- **Portfolio (`0019`):** deferred; zero premature portfolio/share records.

### J9. Resource limits, events & integration batching

Proposed explicit bounds (none alter existing approved limits):
- Candidate project retrieval: max `512` governed `project` versions (matching
  `catalog.roadmap_contracts.MAX_RESOURCES`).
- Pagination: `limit` `1..100` (default `20`), tuple cursor `(created_at, id)`.
- Active/total enrollments per student: max `64` active projects (or `1` if `J4` Option B);
  max `10` artifact submissions per `(enrollment_id, milestone_key)`; max `100` artifacts
  per enrollment.
- Review JSON: max `16384` bytes; `deliverable_summary`: max `2000` chars.
- Outbox event types (minimal `SyntheticEvent` envelope, **no** raw deliverables or URLs):
  `project.enrolled`, `project.completed`, `project.cancelled`,
  `project.artifact.submitted`, `project.artifact.reviewed` (only if `J7` Option A).
- Integration batch: add `test_projects_integration.py` to `learning` or a new `projects`
  batch (confirming balanced runtime under the 600 s subprocess ceiling; exact-union
  partition check preserved).

## 5. Planned implementation & test scope after approval

Once `J1`–`J9` are approved:

- **Migration `0018_projects`** (`down_revision = "0017"`, strictly `project_enrollments`
  and `project_artifacts`, `NO ACTION` FKs, invoker guards, no-policy RLS, zero
  `PUBLIC`/`lockin_app` grants; `0001`–`0017` byte-for-byte untouched).
- **New `projects` package**: `projects/models.py`, `projects/contracts.py`,
  `projects/recommender.py` (pure deterministic eligibility & approved ranking, zero ORM),
  `projects/service.py` (owner persistence primitives, lock order `app_users -> catalog ->
  enrollments/intelligence reads -> idempotency -> project_enrollments -> project_artifacts
  -> outbox`).
- **Application workflow**: `application/workflows/projects.py` (reusing `StudentScope`
  read/write patterns and separate reviewer scope for `J7` Option A).
- **Architecture & report**: `docs/architecture/project-recommendation.md` and
  `docs/engineering/task-005.8A-report.md`, plus registry/traceability/breakdown updates.
- **Tests**: pure unit tests + PostgreSQL integration tests covering all 20 synthetic
  journeys in Task 005.8A section 21 (SWE, DS, AI/ML, Full-Stack, beginner with unmet
  prerequisites, unknown mastery, substantial mastery, mandatory vs optional gaps,
  deterministic ordering, missing eligible projects, incompatible graph/content, selection
  & milestones, history preservation after retirement/replacement, career switching with
  projects, duplicate commands & rollback, cross-student isolation, completion without
  mastery update, max-supported sizes & timings, unavailable capabilities), preserving all
  `1,137` unit/engineering and `377` integration identities.
