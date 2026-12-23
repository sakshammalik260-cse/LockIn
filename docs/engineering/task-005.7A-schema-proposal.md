# Task 005.7A planning, corrective roadmap and timetable approval checkpoint

Status: **APPROVED and IMPLEMENTED.** P1-P8 were approved for this proposal; A1-A8
were approved, with clarifications, by the Task 005.7A architecture approval and
final authorization (23 December 2026). Migration `0015_planning` implements this
contract. The [architecture](../architecture/planning-engine.md) is the final
implemented contract; the [report](task-005.7A-report.md) records actual verification.
The text below is the checkpoint as reviewed. Where it differs from the approved
values, the approval wins:

- Task ceiling: **896** tasks per plan (28 days x 480 min / 15 min), tested exact and
  +1; the 448 figure below was the pre-approval value.
- `plan_tasks.skill_id` is NOT NULL for every kind (all approved task kinds are
  skill-bound).
- Grid, duration and modulo checks use `mod(extract(epoch FROM ...), 900) = 0` and
  `mod(duration_minutes, 15) = 0`; they are time-zone independent.
- Prerequisite order in the database covers lesson and assessment tasks; a lesson for
  S requires each graph parent P with tasks in the plan to have both its lesson and
  assessment ending at or before it. Diagnostics are exempt (they establish unknown
  mastery). The confirm-time service validator repeats every check (A6).
- Prerequisite priority uses the catalog roadmap contract: the universe is the
  mandatory requirements plus selected optional requirements plus the prerequisite
  closure, and every prerequisite has an explicit requirement row
  (`enrollment_invalid` otherwise).
- Integration batching (A1) uses four batches: intelligence, learning, platform and
  planning.
- Tie-break precedence (A7): score descending, then the student's preference order
  (pinned skills first, in the given order), then skill UUID bytes, then task kind
  order. Preference only reorders equal scores; it never bypasses a hard constraint.

Requirements: FR-16 (P0) and the corrective-task component of FR-10 (P0); NFR-01,
NFR-03, NFR-04, NFR-06, NFR-08. Sources: `schema.sql` lines 333-387 (reference only,
never executed), `DATABASE.md` rule 3, `AI_ML_ARCHITECTURE.md` section 3, the
ownership registry rows for the four tables and DEC-001/003/004/005.

Deferred: career-switch preview, public endpoints, runtime grants, recurrence,
optimization solvers (CP-SAT/OR-Tools), notifications, retention/erasure (DEC-003),
calibration of any default.

## 1. P1 prerequisite: deterministic integration batches

Evidence: the final 005.6A run took 546.55 s of pytest time (about 576 s wall) inside
the fixed 600 s per-subprocess timeout; the CI job limit is `timeout-minutes: 15`.
Per-file time from that run (s / tests): mastery 132.2/26, revision 101.4/33,
student_learning 93.1/36, authorization 42.7/49, assessment 39.0/11, operations
38.9/19, graph 23.3/5, governance 18.3/12, roadmap 15.5/10, content 8.9/11, roles
7.4/8, integration 7.3/5, consent 7.3/24, campus 6.1/10, identity 3.7/7.

Design (implemented and verified as its own step, before any planning code):

| Batch | Files | Measured pytest time | Tests |
| --- | --- | ---: | ---: |
| `intelligence` | mastery, revision | 233.6 s | 59 |
| `learning` | student_learning, assessment, governance, roadmap, content, roles | 182.2 s | 88 |
| `platform` | authorization, operations, graph, integration, consent, campus, identity | 129.3 s | 119 |
| `planning` | planning (added by 005.7A implementation) | n/a | new |

- **Static manifest.** `scripts/integration.py` holds an explicit file-to-batch map.
  Assignment is by test module, never by timing or hashing, so it is deterministic.
- **Exact partition proof, before any container starts.** The runner collects
  `-m integration` node IDs once (`pytest --collect-only -q`), groups them by module
  and fails if any collected module is unassigned, assigned twice, or assigned to a
  missing file, or if any batch is empty. The union of batch selections must equal
  the full collection, with no duplicate node ID.
- **Full isolation per batch.** Each batch runs the existing `isolated()` lifecycle
  unchanged: fresh `lockin-ci-<uuid>` project, generated credentials, loopback ports,
  tmpfs, provision, `alembic upgrade head` + `check`, smoke, then its subset, then
  `cleanup()` in `finally`. No state is shared between batches. Every subprocess
  keeps `timeout=600`; no limit is raised.
- **Inventory gates.** Each batch writes `reports/integration-<batch>.xml`, verified
  with `verify_junit` (no skips/failures/errors) against its exact collected node
  set. After all batches, the runner merges the reports into
  `reports/integration.xml` and proves: merged node set == collected set; no
  duplicates; count >= required minimum (266 + new planning identities); the
  explicit required-name set is a subset; credential redaction check unchanged.
- **Commands.** `pnpm run test:integration` runs all batches sequentially and stops
  at the first failure (cleanup still runs). `scripts.integration isolated --batch
  <name>` runs one batch, after the same partition proof.
- **Projected runtime.** Each batch adds one container/migration setup (to be
  measured; previously about 25-35 s). Sequential local wall time is projected at
  about 700-800 s once planning is added, which is **close to the 15-minute CI job
  limit** (see [A1]).
- **Verification of P1 itself:** engineering tests for the partition proof
  (unassigned, duplicate, missing, empty batch, merged-set mismatch, skipped test),
  then one full run showing per-batch and merged results equal to the 266 current
  identities, with no planning code present.

## 2. Tables (migration `0015_planning`, down revision `0014`, owner `planning`)

All four tables live in `lockin`, use explicit constraint names, `ON DELETE NO ACTION`
on every foreign key (P8; source uses CASCADE), RLS enabled with no policies, no
FORCE, zero runtime/PUBLIC table, column and function privileges, and invoker-rights
guard functions with `SET search_path=pg_catalog,lockin`. Columns beyond the source
are listed as additions **[A2]**.

### 2.1 `availability` — weekly local study windows

| Column | Type | Notes |
| --- | --- | --- |
| id | uuid PK | source |
| user_id | uuid NOT NULL FK app_users | source |
| weekday | smallint NOT NULL | source; 0 = Monday ... 6 = Sunday (ISO-1) |
| start_minute | smallint NOT NULL | **replaces `start_local time`**; 0-1425 |
| end_minute | smallint NOT NULL | **replaces `end_local time`**; 15-1440 |
| revision | bigint NOT NULL | addition; the `profiles.availability_revision` that wrote the set |

- CHECKs: `weekday BETWEEN 0 AND 6`; `start_minute % 15 = 0 AND end_minute % 15 = 0`;
  `0 <= start_minute < end_minute <= 1440`.
- Minutes replace `time` because the half-open end of a day is 24:00, which Python
  `datetime.time` cannot represent **[A3]**.
- Index: `(user_id, weekday, start_minute)`.
- **Write contract (`put_availability`).** It replaces the whole set atomically with
  an expected `availability_revision` (CAS). Input windows are local wall-clock
  `[start, end)`. A window with `end <= start` crosses midnight and is normalized
  into `[start, 1440)` on weekday d and `[0, end)` on weekday `(d+1) % 7`; `start ==
  end` is rejected. An end of 24:00 is accepted as 1440. After normalization, any
  overlap is rejected (`availability_overlap`); touching windows are allowed.
- **Consistency validation.** A deferred constraint trigger, at commit, rejects any
  two rows of the same user and weekday with `a.start_minute < b.end_minute AND
  b.start_minute < a.end_minute`. It also requires every row of the user to carry
  the user's current `profiles.availability_revision`, so a partial replacement
  cannot commit. Writers hold the student lock first. No `btree_gist`.
- **Revision ownership.** `profiles.availability_revision` is incremented only by a
  new identity-owned function (`identity.service.advance_availability_revision(session,
  user, expected)`), called inside the same transaction. A mismatch raises
  `availability_revision_conflict`.

### 2.2 `commitments` — one-off owned blocks and markers

| Column | Type | Notes |
| --- | --- | --- |
| id, user_id, kind, title, starts_at, ends_at | source | kind IN (class, exam, rest, personal, deadline) |
| is_fixed | boolean NOT NULL | addition: is a hard block |
| created_at | timestamptz NOT NULL | addition |

- CHECKs **[A4]**:
  - `kind IN ('class','exam','rest') => is_fixed`;
  - `kind='deadline' => NOT is_fixed AND starts_at = ends_at` (a marker; replaces the
    source `starts_at < ends_at` for deadlines only);
  - otherwise `starts_at < ends_at`;
  - `char_length(title) BETWEEN 1 AND 200`; finite timestamps;
  - span at most 14 days.
- Hard blocks: class, exam, rest, and personal with `is_fixed`. Non-fixed personal
  entries and deadlines never occupy time.
- Blocked time is the **union** of hard-block intervals. A slot is blocked if it
  overlaps any hard block; overlapping commitments never reduce capacity twice.
- Writes: create and delete (hard delete; plans keep their own input snapshot). Both
  take the student lock. No update; no recurrence.
- Index: `(user_id, starts_at)`.

### 2.3 `plan_versions` — immutable candidates and active plans

Source columns: id, user_id, enrollment_id, graph_id, model_id (nullable), version,
state (`draft`, `active`, `superseded`), reason, input_hash, unscheduled_skill_ids
uuid[], created_at.

Additions **[A2]**:

- `prior_plan_id` uuid nullable, self-FK: the active plan when the candidate was built.
- `horizon_start`, `horizon_end` timestamptz: UTC, 15-minute aligned, 7-28 days apart.
- `timezone` text.
- `scheduler_config` jsonb and `scheduler_config_fingerprint` text.
- `inputs` jsonb (canonical input snapshot) and `backlog_reasons` jsonb.
- `task_count` int.
- `command_id` uuid and `command_fingerprint` text.
- `activated_at` and `superseded_at` timestamptz nullable.
- `input_hash` keeps the source name and holds the canonical SHA-256.

Constraints:

- `UNIQUE(user_id, version)` (source); `version >= 1`.
- Partial unique `one_active_plan ON (user_id) WHERE state='active'` (source).
- `UNIQUE(user_id, command_id)`.
- Hash and fingerprint columns match `^[0-9a-f]{64}$`.
- `inputs` <= 1 MiB and `scheduler_config` <= 8 KiB, measured as `jsonb::text`.
- `task_count BETWEEN 0 AND 448` (28 days x 240 min / 15). **Approved: 896.**
- Backlog: at most 512 elements, no NULLs, no duplicates
  (`cardinality = count(DISTINCT)` via guard).
- Keys of `backlog_reasons` equal the array set.
- State/timestamp consistency: `active => activated_at` set;
  `superseded => activated_at` and `superseded_at` set; `draft =>` neither.

Guards:

- **Owner and graph match.** `enrollment.user_id = user_id` and `graph_id =
  enrollment.graph_version_id`, checked by an insert trigger. I recommend this over a
  composite FK, which would need a new UNIQUE on the existing `enrollments` table
  **[A5]**.
- **Backlog validation.** Every element exists in `skills` and belongs to the plan's
  skill universe: the enrollment role version's requirements union the skills in
  `skill_edges` of `graph_id`. Uniqueness is enforced.
- **Immutability.** UPDATE may change only `state`, `activated_at` and
  `superseded_at`, and only along `draft -> active` and `active -> superseded`.
  DELETE is always refused.
- **Sealed tasks (deferred, at commit).** `count(plan_tasks) = task_count`, so no task
  can be added after the creating transaction.
- `prior_plan_id` must belong to the same user.
- `version` must equal the user's previous maximum + 1. The insert runs under the
  student lock.

### 2.4 `plan_tasks` — version-bound actions with operational status

Source columns: id, plan_id, skill_id (nullable), version_id (content_versions,
nullable), kind, starts_at, ends_at, state (`pending`, `done`, `skipped`), reason.

Additions **[A2]**:

- `user_id` (denormalized owner, guarded equal to the plan's user).
- `ordinal` int.
- `duration_minutes` smallint.
- `priority` numeric(7,6).
- `provenance` jsonb: evidence ids, graph id, edge ids, revision state.
- `state_changed_at` timestamptz nullable.

Constraints and guards:

- `kind IN ('lesson','assessment','revision','diagnostic')`.
- `starts_at < ends_at`, both on the 15-minute UTC grid.
- `duration_minutes = (ends_at - starts_at)/60`; a multiple of 15, at most 45.
- `UNIQUE(plan_id, ordinal)`; `priority BETWEEN 0 AND 1`; `provenance` <= 8 KiB.
- Kind/content compatibility:
  - `revision` requires `skill_id` and no `version_id`;
  - lesson, assessment and diagnostic require `skill_id` and a published
    `version_id` of the matching payload kind.
- **Within a plan (deferred, at commit):**
  - no two tasks overlap;
  - every task lies inside the horizon;
  - no task overlaps the plan's snapshot of hard blocks;
  - prerequisite order: for every edge P -> S in `graph_id` where both have tasks,
    P's last task ends at or before S's first non-corrective task starts.
- **Status.** UPDATE may change only `state` (`pending -> done` or
  `pending -> skipped`) and `state_changed_at`, and only while the plan is `active`.
  Other columns are immutable; DELETE is refused.
- **No mastery credit.** No trigger or service turns `done` into evidence or an
  estimate.

Indexes: `(plan_id, starts_at)`; `(user_id, state)` partial `WHERE state='pending'`.

**Database vs. service split [A6].**

- The database enforces the structural invariants above: ownership, alignment,
  overlap, hard blocks, prerequisite order, immutability and sealing.
- The pure scheduler enforces availability windows, the daily cap and breaks. These
  need IANA timezone expansion, which PL/pgSQL cannot do with Python-equal results.
  Exhaustive unit tests cover them, and the input fingerprint binds every candidate
  to its inputs.

## 3. Lifecycle, fingerprint and freshness

**Canonical inputs** (`planning-inputs-v1`, canonical JSON via
`lockin.mastery_canonical`, SHA-256):

- `availability`: rows sorted by (weekday, start), plus `availability_revision`.
- `commitments`: all owned commitments intersecting `[horizon_start, horizon_end)`,
  sorted by (starts_at, id), with kind, is_fixed, starts_at, ends_at (titles are
  excluded).
- `timezone`: the profile timezone.
- `enrollment`: id, revision, status, role_version_id, graph_version_id.
- `graph`: id plus sorted edge list; role requirements (skill, weight, target,
  semester, effort, is_required).
- `mastery`: per universe skill, model id, estimate revision, `last_event_seq`,
  probability (or null).
- `revision`: per skill, revision-state revision and due_at.
- `content`: per skill and kind, the published content version id that would be
  bound.
- `carry_over`: pending tasks of the prior active plan (id, state).
- `prior_plan`: id and version of the active plan, or null.
- `horizon`: start and end.
- `overrides`: the request's validated preferences and priorities.
- `scheduler`: configuration fingerprint.

Every input that materially affects the output is included; anything excluded (for
example commitment titles) cannot change the schedule.

**Commands** (existing operations idempotency keys, permanent per-student namespaces,
as in 0014):

| Namespace | Operation |
| --- | --- |
| `planning.availability.v1` | put availability set |
| `planning.commitment.v1` | create or delete a commitment |
| `planning.candidate.v1` | build a draft |
| `planning.confirm.v1` | confirm a draft |
| `planning.task.v1` | change a task's status |

- A same-key retry with the same fingerprint replays the result; a different
  fingerprint raises `idempotency_conflict`.
- Outbox events: `planning.availability.replaced`, `planning.commitment.changed`,
  `planning.plan.drafted`, `planning.plan.activated`, `planning.task.status_changed`.

**Candidate freshness (no arbitrary expiry).** A draft may be confirmed only if all
of the following hold under the student lock at confirm time:

1. Its `prior_plan_id` equals the current active plan (or both are null).
2. The inputs recomputed for its stored horizon and overrides hash to its
   `input_hash`.
3. Its earliest task starts at or after the confirm instant (`now`).

Otherwise confirm raises a typed `stale_candidate` conflict with reason
`prior_changed`, `inputs_changed` or `elapsed`. Endpoints will later map this to
HTTP 409. The prior active plan is untouched. A draft whose earliest task is days
away stays confirmable until then. A draft with no tasks (all backlog) is
confirmable while conditions 1-2 hold.

**Confirm (atomic CAS).** Confirm locks the active plan row `FOR UPDATE`, sets it to
`superseded`, then sets the draft to `active`, then appends the outbox event, in one
transaction. Other drafts stay `draft` and become stale through condition 1.

**Missed tasks.** A missed task is a pending task of the active plan whose `ends_at`
is past; it is a derived condition, not a state. Replanning builds a new draft that
re-includes the work. Historical plans are never edited.

## 4. Lock order

1. Student `app_users` row `FOR NO KEY UPDATE`. Mastery and revision writers take the
   same lock (`intelligence/service.py`), so confirm is linearized with new evidence.
2. Operations idempotency key.
3. Lock-free reads: enrollment, graph, requirements, content, estimates, revision
   states, profile.
4. Model `FOR SHARE` (when a model id is bound).
5. Identity `advance_availability_revision` (profile row).
6. Availability and commitments rows.
7. Plan: active `plan_versions` row `FOR UPDATE`, then the draft row.
8. `plan_tasks`.
9. Outbox.

## 5. Scheduler (`planning-greedy-v1`, pure and deterministic)

**Configuration (validated, synthetic and uncalibrated).**

| Setting | Default | Bounds |
| --- | ---: | --- |
| horizon_days | 14 | 7-28 |
| slot_minutes | 15 | fixed at 15 |
| max_daily_study_minutes | 240 | 15-480, multiple of 15 |
| max_continuous_minutes | 45 | 15-45, multiple of 15 |
| min_break_minutes | 15 | 15-60, multiple of 15 |
| lesson / assessment / diagnostic minutes | 30 / 30 / 30 | 15-45, multiples of 15 |
| revision minutes | 15 | 15-45, multiple of 15 |

**Break reconciliation.** "At least 10 minutes after 50 continuous minutes" on a
15-minute grid gives at most 45 continuous study minutes (60 would exceed 50),
followed by at least one free 15-minute slot (>= 10). Any non-study slot counts as a
break. A task is never split, so every duration is at most `max_continuous_minutes`.

**Slots.**

- Slots are 15-minute UTC intervals in `[horizon_start, horizon_end)`.
- A slot is available if its whole `[s, s+15m)` lies inside an availability window of
  the local weekday of its local start, and overlaps no hard block.
- The local date and weekday come from zoneinfo:
  - spring-forward gaps produce no slots;
  - a repeated fall-back hour produces slots for both occurrences, still limited by
    the daily cap.
- Zones whose offset in the horizon is not a multiple of 15 minutes are rejected
  (`timezone_unsupported`).
- The daily cap applies per local calendar date.

**Work items** (universe = enrollment requirements, plus prerequisites from the
graph):

- Revision due at or before `horizon_end`: one revision task, placed at or after
  `due_at`.
- Requirement skill with unknown probability: a diagnostic task. Unknown is never
  treated as a confirmed deficit.
- Known `p < target`: a lesson, then an assessment, for the same skill.
- `p >= target`: no task.
- **Corrective (FR-10).**
  - Trigger: the latest independent evidence for skill S is incorrect, and there is
    an edge P -> S with P below target or unknown.
  - Action: insert a corrective task for P (a lesson, or a diagnostic if P is
    unknown) before S's tasks.
  - Provenance: the evidence event ids, `graph_id`, the edge (P, S) and the reason
    code `corrective_prerequisite`.

**Priority** (source weights, each component in [0, 1]):

```
score = 0.40 gap + 0.25 importance + 0.20 urgency + 0.15 relevance
```

- `gap = clamp((target - p) / target, 0, 1)`; for unknown p, `gap = 1` (diagnostic
  only).
- `importance = weight / max(weight in the role version)`.
- `urgency`:
  - revision tasks: 1 if overdue, else `1 - (days until due / horizon_days)`, clamped;
  - other tasks: `(max_semester - semester + 1) / max_semester` over the role's
    requirements.
- `relevance`: the student override in {0, 0.5, 1}; default 0.5 **[A7]**.

The score is computed with `Decimal` and quantized to 6 places. Ties are broken by
skill id (ascending UUID bytes), then by kind order (revision, diagnostic, lesson,
assessment).

**Placement (greedy first-fit).**

- Ready skills are those whose prerequisites are mastered or already placed. They
  are processed with a priority queue (Kahn order with priority).
- Each task goes into the earliest available run of slots that satisfies: duration,
  no overlap, the daily cap, the break rule, revision `due_at`, and prerequisite
  end-before-start.
- Hard filter: no lesson or assessment for S while a prerequisite is neither mastered
  nor scheduled earlier. Remediation for the prerequisite is allowed.
- Unplaced skills go to the backlog with one deterministic reason, by precedence:
  `prerequisite_unmet`, `no_published_content`, `capacity_exhausted`,
  `horizon_exhausted`.

**Overrides.** Overrides may change relevance, exclude optional skills, or pin a
preference order among equally ready skills. They can never bypass ownership,
prerequisites, hard blocks, rest, availability, breaks or capacity; violating
overrides are rejected (`override_invalid`).

## 6. Resource bounds and failure semantics

| Bound | Value | Exceeded |
| --- | --- | --- |
| Stored availability windows per student | 64 | `availability_limit` |
| Commitments in a horizon | 500 | `commitment_limit` |
| Universe skills | 512 (existing catalog ceiling) | `plan_limit` |
| Tasks per plan | 448 (**approved: 896**) | structural |
| Backlog per plan | 512 | structural |
| Input snapshot | 1 MiB (`jsonb::text`) | `plan_size_limit` |

The 1 MiB snapshot limit is checked before insert. Estimated worst case: about 0.35
MiB. This estimate will be measured during implementation and reported separately
from measured sizes.

Typed errors (`PlanningError`): `availability_overlap`,
`availability_revision_conflict`, `availability_invalid`, `commitment_invalid`,
`commitment_limit`, `timezone_unsupported`, `enrollment_invalid`,
`stale_candidate(prior_changed | inputs_changed | elapsed)`,
`invalid_transition`, `not_found` (also returned for other students' rows,
without disclosure), `idempotency_conflict`, `override_invalid`, `plan_limit`,
`plan_size_limit`, `history_limit`.

Any failure rolls back the whole transaction, including the idempotency
reservation, the revision bump and the outbox event.

## 7. Acceptance criteria and test inventory

| Requirement | Acceptance criterion | Unit (pure) | PostgreSQL integration (`planning` batch) |
| --- | --- | --- | --- |
| FR-16 availability | Cross-midnight input splits atomically; overlap rejected; revision CAS | normalize/split/rollover, 24:00, `start==end` | `test_planning_availability_split_overlap_and_revision_cas`; `test_planning_availability_deferred_guard_rejects_partial_set` |
| FR-16 commitments | Hard blocks never booked; union counted once; deadlines occupy nothing | union, marker, is_fixed rules | `test_planning_commitment_constraints_and_markers` |
| FR-16 exam/rest/zero | Exam, rest and zero-availability fixtures never overbook | exam day, rest block, zero capacity -> all backlog | `test_planning_exam_rest_zero_availability_never_overbook` |
| FR-16 DST/timezone | Gap and fold handled; unsupported offset rejected | Kolkata, New York spring/fall, Kathmandu | `test_planning_dst_horizon_and_daily_cap` |
| FR-16 capacity/breaks | Daily cap, 45/15 break rule, no split tasks | exact cap and +1, break boundaries | covered by the DST and greedy tests |
| FR-16 infeasibility | Unplaced work is in the backlog with a deterministic reason | each reason code and precedence | `test_planning_backlog_guard_membership_uniqueness` |
| FR-16 stale confirm | A stale candidate returns a typed conflict; the prior active plan is preserved | n/a | `test_planning_confirm_cas_prior_inputs_elapsed`; `test_planning_concurrent_confirm_single_active` |
| FR-16 missed tasks | Replanning creates a new draft; history is unchanged | carry-over | `test_planning_missed_tasks_replan_preserves_history` |
| FR-16 overrides | Overrides cannot bypass constraints | each rejection | `test_planning_overrides_bounded` |
| FR-10 corrective | A failed-prerequisite fixture yields a corrective task with evidence and graph provenance; the plan is unchanged until confirm | trigger and non-trigger cases | `test_planning_corrective_task_provenance_and_order` |
| FR-10 order | Accepted tasks follow prerequisite order | Kahn order, priority ties | `test_planning_database_rejects_prerequisite_inversion` |
| Priority | Weights, normalization, tie-break | golden vectors, permutation invariance | n/a |
| Immutability | Plan and task contents frozen; only approved transitions | n/a | `test_planning_immutability_and_status_transitions`; `test_planning_task_done_never_awards_mastery` |
| Ownership/security | Cross-tenant refusal; zero grants; no-policy RLS | n/a | `test_planning_tenant_isolation_and_not_found`; `test_planning_runtime_permission_fence_and_reprovision`; `test_planning_guard_rejects_foreign_enrollment_and_graph` |
| Idempotency/atomicity | Replay, conflict, rollback with no residue | fingerprint canonicality | `test_planning_idempotent_replay_and_rollback` |
| Migration | 0014 <-> 0015 cycle preserves data and vector; single head 0015 | inventory counts | `test_planning_migration_cycle_preserves_revision_and_operations` |
| Bounds | Exact limit and +1 for every bound in section 6 | config bounds | `test_planning_storage_ceilings_exact_and_plus_one` |
| Benchmarks | Measured candidate build, confirm and status change; statement attribution | 10k-slot pure run | `test_planning_measured_candidate_and_confirm` |

Expected counts:

- Model and table counts become 40 models and 41 `lockin` tables, including
  `alembic_version`.
- Unit/engineering identities grow from 997; integration identities from 266 by
  about 20.
- All existing identities are preserved; the new required minimum is the exact
  final count.

## 8. Approval points and genuine conflicts

- **[A1] CI job limit (genuine conflict).**
  - Batches keep every subprocess under 600 s, but sequential execution is projected
    at about 700-800 s against the CI job's `timeout-minutes: 15` (900 s).
  - Recommendation: run batches as a GitHub Actions matrix (one job per batch, same
    pinned actions, same permissions, `fail-fast: false`, 15-minute limit each, one
    report artifact per batch). Each job repeats the static partition proof, so the
    union is guaranteed without a new aggregation action.
  - This changes CI configuration. Required status-check names on the remote branch
    protection would change; that remote setting is yours to update, and I will not
    change it.
  - Alternative: sequential in one job, accepting a likely limit breach as planning
    grows.
- **[A2] Source column additions.** The added columns on `plan_versions`,
  `plan_tasks`, `availability` and `commitments` stay within the four tables, but
  they deviate from the source schema (precedent: 0013/0014 additions).
- **[A3] Availability as minutes.** `availability` stores minutes (0-1440) instead of
  `time`, and requires 15-minute alignment.
- **[A4] Commitment semantics.**
  - Add `is_fixed`.
  - Deadlines become `starts_at = ends_at` markers.
  - Non-fixed personal entries never block.
  - A 14-day maximum span.
  - Deadlines have no skill link in the source, so in P0 they are displayed but do
    not affect priority.
- **[A5] Enrollment ownership by trigger**, not a composite FK, so the existing 0011
  `enrollments` table needs no new UNIQUE constraint.
- **[A6] Database/service split.** Availability, daily cap and break rules are
  enforced by the pure scheduler plus the fingerprint, not by database triggers.
  Structural invariants are enforced in the database.
- **[A7] Priority definitions and overrides.**
  - The source names the urgency and relevance components but does not define them;
    the definitions in section 5 are proposals.
  - Overrides are stored only as candidate input snapshots. No preferences table is
    in scope.
- **[A8] Retention debt.** Draft and plan versions grow without a per-student cap
  until DEC-003 is resolved. Commitment hard delete relies on plan snapshots for
  provenance.
