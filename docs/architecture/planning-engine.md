# Planning engine architecture

23 December 2026. **Implemented internal synthetic foundation under the explicit
Task 005.7A P1-P8/A1-A8 approval and final authorization.** FR-16 and the
corrective-task component of FR-10; NFR-01/03/04/06/08. Approved contract:
[schema proposal](../engineering/task-005.7A-schema-proposal.md); actual verification,
measurements and limitations: [report](../engineering/task-005.7A-report.md).
No public API, frontend, worker, notification, recurrence,
runtime grant, provider or production activation exists. The scheduler
`planning-greedy-v1` is a **synthetic, uncalibrated, deterministic greedy baseline**.
It makes no optimality claim, and nothing here demonstrates learning outcomes.

## Authority and boundary

Planning owns calendar capacity, candidate plans, plan confirmation and task
operational status (`planning/contracts.py`, `scheduler.py`, `models.py`,
`service.py`). Other domains own the rest:

- Identity owns `profiles.timezone` and `profiles.availability_revision`. The
  revision is advanced only through `identity.advance_availability_revision`
  (expected-revision CAS).
- Career owns immutable enrollment snapshots.
- Catalog owns the graph, role requirements and content publication.
- Intelligence owns evidence, mastery and revision schedules.
- Operations owns time-bounded idempotency and the outbox.

`application/workflows/planning_engine.py` composes these owner contracts. The pure
modules (`contracts.py`, `scheduler.py`) import no ORM, database or service code;
an engineering gate checks this. Planning never writes evidence, estimates, revision
state, enrollments, content or profiles. **Completing a task never awards mastery.**

## Final schema (migration 0015, down revision 0014)

At Task 005.7A completion, the four planning tables brought the inventory to 40 registered models, 41 tables including
`alembic_version`, 15 linear revisions, single head `0015`. Migrations 0001-0014 are
byte-for-byte unchanged.

| Table | Identity | Role |
| --- | --- | --- |
| `availability` | PK `id`; index `(user_id, weekday)` | Weekly local study windows at the profile's availability revision |
| `commitments` | PK `id`; index `(user_id, starts_at)` | Immutable class/exam/rest/personal blocks and zero-length deadline markers |
| `plan_versions` | PK `id`; UNIQUE `(user_id, version)`, `(user_id, command_id)`; partial UNIQUE `one_active_plan (user_id) WHERE state='active'` | Immutable candidate/active/superseded plan snapshots |
| `plan_tasks` | PK `id`; UNIQUE `(plan_id, ordinal)` | Version-bound scheduled actions; only status changes |

### `availability`

- Columns: `weekday` 0-6 (ISO Monday = 0), `start_minute` and `end_minute` as integer
  minutes, 15-minute aligned, `0 <= start < end <= 1440`, half-open; `revision` > 0.
- UPDATE is refused; a replacement deletes and inserts the whole set.
- A deferred constraint trigger checks two things at COMMIT:
  - no overlap within a weekday (touching windows are allowed);
  - every row's revision equals `profiles.availability_revision`, which rejects a
    partial or stale set.
- Matching revisions cannot prove the set is *complete*. The service therefore
  re-reads the stored set after insertion and requires an exact match with the
  normalized request (`availability_incomplete`). The database enforces structure;
  the service enforces completeness; tests cover both.
- Input normalization: a window whose end is at or before its start crosses
  midnight. It is split atomically into `[start, 1440)` and `[0, end)` on the next
  weekday, with Sunday rolling over to Monday. An end of 0 means end-of-day only.
  `start == end` is rejected. The maximum is 64 stored windows. An empty set is
  allowed.

### `commitments`

- Kinds `class`, `exam` and `rest` are always fixed; `personal` may be fixed or not.
- `deadline` is a zero-duration marker (`starts_at = ends_at`, not fixed). Every
  other kind needs `starts_at < ends_at` and spans at most 14 days.
- Only fixed, non-deadline commitments block time. Overlapping blocks are merged
  (a union), so they never subtract capacity twice.
- Deadline markers have no priority effect, and skill-linked deadline priorities do
  not exist.
- Rows are immutable (UPDATE refused). Deletion is a hard delete; a plan keeps its
  own snapshot of the commitments it used.
- Recurrence is deferred.

### `plan_versions`

- Columns: `enrollment_id`, `graph_id`, `model_id`, `prior_plan_id`, `version`,
  `state` (`draft`/`active`/`superseded`), `reason`, canonical SHA-256 `input_hash`,
  `unscheduled_skill_ids uuid[]`, `backlog_reasons` (keys equal the array),
  `horizon_start`/`horizon_end`, `timezone`, `scheduler_config` with its fingerprint,
  the `inputs` snapshot, `task_count`, `command_id`/`command_fingerprint`, and the
  lifecycle times `created_at`, `activated_at`, `superseded_at`.
- CHECKs:
  - `inputs` <= 1 MiB, config <= 8 KiB, backlog <= 256 KiB, all as `jsonb::text`;
  - `task_count` 0-896;
  - backlog cardinality <= 512 with no NULLs;
  - horizon 7-28 days on the 15-minute epoch grid;
  - lifecycle timestamps consistent with the state.
- The INSERT guard refuses:
  - an enrollment owned by another student or a different graph, or a prior plan
    of another student (`plan ownership invalid`);
  - a version other than max+1;
  - a backlog that is not unique, not in `skills`, outside the role-requirement or
    graph universe, has keys not equal to the array, or has an invalid reason, kind
    or entry shape;
  - an `input_hash` that is not `planning_hash(inputs)`, or a config fingerprint,
    horizon stamps or timezone that disagree with the snapshot.
- UPDATE may change only `state`/`activated_at`/`superseded_at`, along
  `draft -> active` or `active -> superseded`. DELETE and TRUNCATE are refused.
- A deferred constraint trigger on the plan INSERT checks at COMMIT:
  - the task count equals `task_count`, which seals the plan;
  - no task overlap;
  - no task inside a hard block from the snapshot;
  - lesson before assessment;
  - prerequisite order over `skill_edges` for lesson and assessment tasks.

### `plan_tasks`

- Columns: `user_id`, `skill_id` (NOT NULL), `version_id` (NULL only for revision),
  `ordinal` 1-896, `kind` (`revision`/`diagnostic`/`lesson`/`assessment`), aligned
  `starts_at`/`ends_at`, `duration_minutes` 15-45 (a multiple of 15, equal to the
  interval), `state` (`pending`/`done`/`skipped`), `priority` numeric(7,6) in [0, 1],
  `reason`, `provenance` (<= 8 KiB), `state_changed_at`.
- The INSERT guard requires:
  - a draft plan of the same student, within its horizon, with `ordinal <= task_count`;
  - a pending state and `provenance.graph_id` equal to the plan's graph;
  - for non-revision kinds, a published content version of the matching item kind
    (lesson -> lesson, otherwise quiz) that is mapped to the skill.
- UPDATE may change only `state`/`state_changed_at`, `pending -> done | skipped`,
  and only while the plan is active. DELETE and TRUNCATE are refused.

### Security

- RLS is enabled with no policies and no FORCE.
- Runtime and PUBLIC have zero table, column and function privileges, including on
  `planning_hash` and the six trigger functions (all SECURITY INVOKER with a fixed
  `search_path`).
- Reprovisioning revokes accidental grants (tested).
- Downgrade drops only this slice's objects and never the vector extension.

## Inputs and the prerequisite-priority policy

The catalog roadmap contract ([catalog-roadmap](catalog-roadmap.md)) is
authoritative:

- The skill universe is the enrollment's mandatory requirements, plus the selected
  optional requirements, plus their prerequisite closure, as resolved by the stored
  roadmap (`build_roadmap`).
- Every prerequisite must itself be an explicit requirement providing target, weight,
  semester and effort. Missing metadata, a non-active enrollment or an empty universe
  returns `enrollment_invalid`.
- Denominators (maximum weight, maximum semester, targets) are positive because they
  come from validated requirement rows.
- `gather` reads every material input under the student lock and builds a canonical
  snapshot document (schema `planning-inputs-v1`). The document contains:
  - horizon, timezone and scheduler fingerprint;
  - availability revision and windows;
  - commitments in the horizon;
  - enrollment id, revision, status, role/graph versions and input fingerprint;
  - requirements;
  - model id and mastery summaries (status, probability, estimate revision, last event);
  - the latest failed independent evidence per skill;
  - revision states;
  - eligible lesson and fresh quiz versions;
  - the prior plan and its carry-over;
  - overrides.
- Unknown mastery stays unknown. It schedules a diagnostic and is never treated as
  zero probability.

## Priority (A7)

`priority = 0.40 gap + 0.25 importance + 0.20 urgency + 0.15 relevance`. It uses
Decimal arithmetic and is quantized to 6 places with ROUND_HALF_EVEN. The components:

- **gap:** `clamp((target - p) / target)`; 1 when mastery is unknown.
- **importance:** `weight / max weight`.
- **urgency:**
  - revision: 1 when overdue, otherwise `1 - days_until_due / horizon_days`;
  - other work: `(max_semester - semester + 1) / max_semester`.
- **relevance:** a student override in {0, 0.5, 1}; default 0.5.

The weights are a **synthetic, uncalibrated policy**. Tie-break precedence: higher
score, then the student's preference order (pinned skills first, in order), then
skill UUID bytes, then kind order (revision, diagnostic, lesson, assessment).

Overrides:

- They can change relevance, exclude *optional* skills or pin a preference order.
- An unknown skill, an excluded required skill, a duplicate pin or a value outside
  {0, 0.5, 1} returns `override_invalid`.
- They never bypass ownership, prerequisites, hard blocks, availability, the break
  rule or capacity.

## Prerequisite semantics

These four facts are distinct:

| Fact | Source | Effect |
| --- | --- | --- |
| Mastered | Observed estimate >= target | Releases dependants; the skill needs no learning work |
| Scheduled earlier | Parent's lesson and assessment placed earlier in this plan | Releases dependants' learning in this plan only |
| Task completed | `plan_tasks.state = 'done'` | Operational status only; never evidence or mastery |
| Independently assessed | Accepted independent evidence | Intelligence only |

Prospective ordering never establishes mastery and never permits restricted
activity elsewhere. Diagnostics are exempt from prerequisite ordering because they
measure unknown mastery. An unknown or unmastered parent without scheduled learning
blocks its dependants' learning (`prerequisite_unmet`).

## Corrective tasks (FR-10)

Take a dependent skill S whose latest accepted independent evidence is incorrect.
For each graph parent P of S that is not mastered, P's work gets provenance
`corrective: [{dependent_skill_id: S, edge: [P, S], evidence_ids: [...]}]` and reason
`corrective_prerequisite`. That work is ordered before S's learning. The validator
re-derives corrective provenance from the inputs and rejects any claimed provenance
that differs from the derived one.

## Scheduler `planning-greedy-v1`

- **Slots and windows:**
  - 15-minute UTC slots over a 7-28 day horizon starting at the next 15-minute
    boundary;
  - a slot is available only if its local wall-clock interval lies inside a window
    of the local start weekday;
  - a slot whose local end is exactly the next local midnight counts as 1440;
  - DST gaps and repeats are therefore contained within local days;
  - a UTC offset that is not a multiple of 15 minutes returns `timezone_unsupported`;
  - any overlap with a hard block makes a slot unavailable.
- **Default limits** (configurable within bounds and fingerprinted):
  - daily cap 240 minutes per local date (15-480);
  - at most 45 continuous minutes;
  - a break of at least 15 minutes;
  - durations: lesson, assessment and diagnostic 30; revision 15.
- **Work per skill:**
  - unknown mastery: a diagnostic;
  - observed below target: lesson then assessment;
  - mastered: none;
  - plus a revision task when the revision state is due by the horizon end, placed
    at or after its due time.
- **Placement:** greedy first-fit from a priority heap. Learning is released when the
  parents are mastered or their lesson and assessment are placed. Content picks the
  first eligible version not yet used in the plan.
- **Backlog:** unplaced work gets one deterministic reason, in precedence order
  `prerequisite_unmet`, `no_published_content`, `capacity_exhausted`,
  `horizon_exhausted`, with `remaining` and `scheduled` kinds. Partial scheduling is
  never represented as complete.
- **Carry-over:** pending tasks of the prior active plan are re-derived, never copied,
  and each gets a disposition:
  - `regenerated` (`provenance.carried_from`);
  - `backlog`;
  - `satisfied` (the work is no longer required).

  Missed tasks are derived (pending tasks whose time has passed). Nothing is
  duplicated.
- **Validator:** an independent check repeats every scheduling rule and must pass
  before a draft is stored *and again at confirmation*. It covers bounds, ordering,
  kinds, duplicates, alignment, duration, horizon, availability and blocks, overlap,
  revision due times, content eligibility and reuse, the daily cap, breaks,
  lesson-before-assessment, prerequisite order, completeness and corrective
  provenance.

## Lifecycle, freshness and consistency

- **Candidate** (`create_plan_candidate`): takes the student lock and FOR SHARE on
  the enrollment, gathers, schedules, validates and inserts an immutable draft. The
  active plan is unchanged.
- **Confirm** (`confirm_plan`): takes the student lock, the draft lock and the active
  plan lock, then makes these checks in order:
  1. The prior active plan must still match (`stale_candidate: prior_changed`).
  2. It must not be elapsed on trusted database time (`stale_candidate: elapsed`).
     A plan is elapsed when its first task has started, or when it has no tasks and
     its horizon has ended; so an empty candidate can never activate an elapsed
     horizon.
  3. It re-gathers with the stored horizon, config and overrides. The input hash must
     match (`stale_candidate: inputs_changed`).
  4. Independent validation of the persisted tasks and backlog must pass
     (`candidate_invalid`).

  Only then does it supersede the active plan and activate the draft. A rejection
  never supersedes the active plan.
- **Writers:**
  - Mastery, revision, availability, commitment and planning writers serialize on
    the student row (`FOR NO KEY UPDATE`).
  - Enrollment lifecycle writers lock the enrollment row FOR UPDATE, which conflicts
    with the FOR SHARE held by gather.
  - Lock order is student row, then enrollment; enrollment writers take no student
    lock, so no cycle exists.
  - Tests run both interleavings for every writer class.
- **Consistency boundary:** catalog writers (content publication and retirement) do
  not take the student lock. A plan reflects content as of its confirm-time reads.
  Content published or retired after that is not reflected until a re-plan, and
  learning re-checks eligibility when the content is consumed.

Task 005.7B adds one authorized exception to replacement activation.
[Career switch confirmation](career-switching.md) calls Planning's
supersede_for_career_switch for the matched prior plan after the owned
enrollment handoff. The method checks the discontinued and active enrollment
IDs and the expected active plan. Pending tasks remain historical. A new
timetable needs the ordinary candidate and confirmation sequence.

## Idempotency classes

| Class | Mechanism | Duration |
| --- | --- | --- |
| Durable candidate identity | `plan_versions UNIQUE (user_id, command_id)` with request fingerprint | Permanent; replays survive operations-key expiry |
| Natural transitions | Confirming an active plan, or setting a task to its current state, returns the current state | Permanent |
| Operational idempotency | `operations` keys for availability, commitment, confirm and task commands | 24 h; after expiry an availability replay meets the CAS (`availability_revision_conflict`) and a commitment create inserts a new row (documented) |

Failed commands reserve nothing: version numbers, keys and rows all roll back
(tested). Outbox events (`SyntheticEvent` v1): `planning.availability.replaced`,
`planning.commitment.changed`, `planning.plan.drafted`, `planning.plan.activated`,
`planning.task.status_changed`.

## Bounds

| Bound | Value | Exceeded |
| --- | --- | --- |
| Availability windows | 64 | `availability_limit` |
| Commitments in a horizon | 500 | `commitment_limit` |
| Commitment span | 14 days | `commitment_invalid` |
| Universe skills | 512 | `plan_limit` |
| Tasks per plan | 896 (28 x 480 / 15), tested exact and +1 | `counts_bounded` / `plan_limit` |
| Backlog entries | 512 | `plan_limit` / `counts_bounded` |
| Input snapshot | 1 MiB | `plan_size_limit` |

## Retention (A8) and deferred items

- Plan versions, tasks and commitments' snapshots are immutable history.
- Nothing is silently deleted or archived. Unbounded growth of plan history is a
  documented production limitation.
- Deferred:
  - recurrence;
  - public endpoints;
  - runtime grants and production authentication;
  - notifications;
  - providers;
  - frontend;
  - calibrated priorities;
  - optimal or solver-based scheduling;
  - retention and archival policy.
