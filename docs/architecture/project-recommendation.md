# Project recommendation and guided project engine

Task 005.8A implements the approved internal deterministic project recommendation and
guided project foundation under **J1–J8** (approved with conditions) and final **J9**
approval. See the [proposal](../engineering/task-005.8A-proposal.md)
and [verification report](../engineering/task-005.8A-report.md).

No public endpoints, frontend screens, file uploads, object storage, GitHub OAuth,
repository cloning, URL fetching, code execution, LLM evaluation, production auth,
runtime grants, mastery evidence emission or portfolio publication are activated.

## 1. Persistence and domain ownership (`0018_projects`)

Migration `0018_projects` (`down_revision = "0017"`) creates exactly two
`projects`-owned tables (`45` registered domain models, `46` database tables including
`alembic_version`). `content_items`, `content_versions` and `content_skills` remain
the authoritative governed project catalog; no duplicate catalog or third table exists.

- **`lockin.project_enrollments`**: pins `version_id`, `content_item_id`,
  `content_fingerprint`, `content_review_revision`, `graph_version_id`, optional
  `rubric_fingerprint`, optional `career_enrollment_id` / `role_version_id` context,
  `state` (`active`, `completed`, `cancelled`), `revision` CAS, permanent
  `(user_id, command_id)` + `command_fingerprint`, and database-assigned timestamps.
  Partial unique index `uq_project_enrollments_active_item` permits multiple active
  projects across distinct templates while enforcing at most one `active` enrollment
  per `(user_id, content_item_id)` across versions.
- **`lockin.project_artifacts`**: immutable deliverable metadata rows bound by
  composite FK `(enrollment_id, user_id, version_id)` to `project_enrollments`,
  unique `(enrollment_id, milestone_key, submission_ordinal)`, permanent
  `(user_id, command_id)` + `command_fingerprint`, metadata-only deliverable columns
  (requiring at least one of `deliverable_summary`, placeholder `object_key`, or
  unfetched `https://` `external_url`), and single-shot freeze-once synthetic rubric
  review (`pending` at revision `1` -> `approved` or `rejected` at revision `2`).
- **Database fences**: all FKs are `ON DELETE NO ACTION`; `SECURITY INVOKER` guards
  with fixed `search_path = pg_catalog, lockin`; `lockin.rubric_fingerprint(uuid)` owns
  canonical rubric digesting; RLS enabled with zero policies and
  `relforcerowsecurity = false`; zero `PUBLIC` or `lockin_app` grants on tables or
  functions.

## 2. Recommendation algorithm (`project-recommend-lex-v1`)

Pure deterministic ranking in `apps/api/src/lockin_api/projects/recommender.py` (no
ORM, DB, network, LLM or embeddings). Deduplicates canonical skill UUIDs across
`ProjectPayload.objectives` and intersects with `content_skills`.

Eligibility checks:

1. `unavailable_or_incompatible`: content fails `lockin.learning_content_eligible(id)`
   or `graph_version_id` differs from the target role's graph version.
2. Prerequisite checks (exact unrounded `Decimal` comparisons; never substitutes model
   prior `P(L0)`):
   - Prerequisite in the resolved career requirement universe: requires observed
     mastery `>= role_requirements.target` (`below_target` -> `prerequisites_unmet`;
     `unknown`/`excluded_only` -> `prerequisites_need_assessment`;
     `pending_reconstruction` -> `prerequisites_need_assessment`).
   - Prerequisite outside the resolved career requirement universe:
     `prerequisite_threshold_unspecified` (never satisfied, never defaults to `0.80`).
   - Prerequisite-blocked role-aligned candidates are exposed separately in
     `future_opportunities`.
3. `outside_role_requirements`: no target skill intersects the resolved role universe.
4. `exceeds_time_budget`: exceeds optional caller `max_estimated_minutes`.

Lexicographic sort order over `eligible` candidates (no composite weights):

1. `mandatory_gap_weight` descending (exact `Decimal` sum of `role_requirements.weight`
   over deduplicated mandatory gap skills — `below_target`, `unknown`,
   `excluded_only`, or `pending_reconstruction`; measured proficiency deficits and
   assessment/learning needs are reported in separate fields without inventing numeric
   mastery gaps for unknown skills).
2. `mandatory_gap_count` descending.
3. `optional_gap_weight` descending (never overrides mandatory gaps or prerequisites).
4. `novelty` descending (binary `1` if no prior `project_enrollments` row exists for
   `(user_id, content_item_id)`, else `0`).
5. `estimated_minutes` ascending.
6. `content_version_id` UUID bytes ascending.

`difficulty` is always `None` (`"unavailable"`); `ProjectPayload` is unchanged and
`estimated_minutes` is never mapped to beginner/intermediate/advanced.

The measured 256-skill fixture issued 94 statements for both one and 512 candidates.
The observation reader uses batches of up to 100 skills. SQL round trips vary with
skill batches and context. Catalog work still scales with candidate count. The
[verification report](../engineering/task-005.8A-report.md) includes timings and
the query breakdown.

## 3. Lifecycle, milestones, deliverables and review

- **Enrollment lifecycle (J4)**: `active -> completed` and `active -> cancelled`
  only. Terminal states are immutable. No global active-project cap. Content
  replacement or retirement preserves existing historical enrollments and never
  authorizes new consumption of retired content.
- **Unordered milestone progress (J5)**: derived live from `project_artifacts`
  (`not_submitted`, `submitted_pending_review`, `approved`,
  `rejected_revision_required`). No third table and no progress percentage — factual
  counts only. Resubmissions create new immutable rows with incremented
  `submission_ordinal`; no new submissions are accepted once a milestone is `approved`.
  Completion requires an `approved` artifact on every milestone in the pinned
  `ProjectPayload.milestones`.
- **Deliverables (J6)**: metadata-only. Placeholder `object_key` is never read from
  storage and must match `projects/{user_id}/{enrollment_id}/{milestone_key}/...`
  without traversal. `external_url` is syntax-only `https://` without credentials,
  never fetched or executed. `deliverable_summary` is `1..2000` nonblank characters.
- **Synthetic rubric review (J7)**: active `reviewer` or `admin` actor distinct from
  student `user_id`, exact `rubric_fingerprint`, `content_fingerprint` and
  `expected_revision = 1`, recording strict schema-1 `synthetic_rubric_review` JSON
  (`met: bool`, `notes: 1..2000 chars`) matching the 1-to-1 `RubricCriterion` target.
  No numeric scores, invented weights or passing thresholds; frozen once recorded.

## 4. Existing domain boundaries (J8) and transaction guarantees

- **Evidence & mastery (`0013`)**: zero writes; `evidence_events` accepts only
  singleton `quiz` `main` assessments.
- **Career readiness (`005.7D`)**: `projects` remains unavailable; attainment,
  evidence coverage and verified target coverage are unchanged; overall readiness
  remains unavailable.
- **Planning (`0015`)**: read-only `EffortProjection` DTO (`auto_scheduled = False`);
  zero writes to `plan_versions`.
- **Career switching (`0016`)**: switches never cancel, reset or transfer projects;
  historical reads accept an optional `current_role_version_id` for read-only
  alignment checks.
- **Portfolio (`0019`) & learning progress (`0011`)**: deferred / untouched; stable
  enrollment and artifact IDs are retained for future integration.
- **Locking & idempotency**: explicit caller-owned `READ COMMITTED` transactions with
  `lock_timeout <= 1000ms`, `statement_timeout <= 3000ms`, savepoint failure isolation
  and canonical lock order `app_users` (sorted) -> catalog -> reads ->
  `idempotency_keys` -> `project_enrollments` -> `project_artifacts`. Permanent
  `(user_id, command_id)` replay and conflict detection remain independent of
  time-bounded 24-hour operational `idempotency_keys`.

## 5. J9 resource policies and lifecycle events

The initial product limits are policy choices without empirical tuning. Every pending,
approved or rejected submission consumes one of **10 slots per enrollment and
milestone** and one of **100 slots per enrollment**. Reviews never release slots.
The service counts retained rows under the enrollment lock. The `0018` insert guard
independently checks both counts under the student and enrollment locks. A concurrent
writer sees the committed count after waiting under READ COMMITTED. The typed errors
are `milestone_submission_limit` and `enrollment_submission_limit`, in that order if
both apply. The existing approved-milestone rejection also applies. History is retained.

The proposed global cap of 64 active projects was rejected. Students can hold one
active enrollment per stable content item. Listings use an exclusive `(created_at, id)`
cursor with page sizes 1–100, default 20. Artifact pages use `(submitted_at, id)`.
Single-enrollment reads verify ownership and return its complete artifact history.

Operations registers exactly these five schema-1 `SyntheticEvent` types.

| Event type | Aggregate and operation ID | Outcome |
| --- | --- | --- |
| `project.enrolled` | Enrollment UUID | `succeeded` |
| `project.completed` | Enrollment UUID | `succeeded` |
| `project.cancelled` | Enrollment UUID | `cancelled` |
| `project.artifact.submitted` | Artifact UUID | `succeeded` |
| `project.artifact.reviewed` | Artifact UUID | `succeeded` for either review decision |

The stable logical identity is `(event_type, operation_id)`. The outbox row carries
the student's `user_id` and the entity's `aggregate_id`. The payload contains only
`schema_version`, `operation_id` and `outcome`. Deliverables, URLs, object keys,
rubrics, reviewer notes, credentials and raw submissions stay outside the envelope.

The workflow appends the event after the domain write and before idempotency completion
in the same savepoint. A failure or caller rollback removes all three changes.
Operational replays return before emission. Enrollment and submission additionally
check permanent command identities before validation of available slots. Completion,
cancellation and review have one-way state guards after key expiry. No workers,
brokers, external notification providers or downstream automation are introduced.
