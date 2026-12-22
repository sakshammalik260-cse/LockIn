# Revision engine architecture

23 December 2026. **Implemented internal synthetic foundation under explicit Task
005.6A R1-R6 approval.** FR-14/15; NFR-01/03/06/08. Approved contract:
[schema proposal](../engineering/task-005.6A-schema-proposal.md); actual verification,
benchmarks and handover checkpoint: [report](../engineering/task-005.6A-report.md).
No public API, frontend, worker, notification provider, runtime grant or production
activation exists. The scheduler is an **uncalibrated deterministic baseline**; no
result here demonstrates human retention or educational effectiveness.

## Authority and boundary

Original AI/ML architecture section 4 and SDD block 55 specify one-day
initialization, doubling of eligible correct reviews up to 30 days and reset to one
day on an incorrect review. They do not specify forgetting probabilities, early
review anchors or immutable review storage; R1-R6 resolve those gaps.

Intelligence owns accepted evidence, mastery and this revision/reporting subdomain
(`intelligence/revision_contracts.py`, `revision_models.py`, `revision_service.py`).
Learning owns grades/attempts; Career owns immutable enrollment snapshots; Catalog
owns graph/content eligibility; Operations owns scoped idempotency and the outbox.
`application/workflows/revision_engine.py` composes owner contracts. Intelligence
imports no Learning/Career/Operations service implementation (engineering gate).
There is one scheduling authority (the projection plus its history) and no second
mastery ledger: history records scheduling transitions, never learning evidence.

## Final schema (migration 0014, down revision 0013)

Exactly three Intelligence-owned tables; 36 registered models, 14 linear revisions,
single head `0014`. Migrations 0001-0013 are byte-for-byte unchanged.

| Table | Identity | Role |
| --- | --- | --- |
| `revision_states` | PK `(user_id, skill_id)` | Current mutable projection |
| `revision_history` | PK `id`; UNIQUE `(user_id, skill_id, revision)`, `(user_id, command_id)`; partial UNIQUE `evidence_event_id` | Authoritative append-only transitions (approved deviation from the source schema) |
| `weekly_reports` | PK `id`; UNIQUE `(user_id, week_start, revision)`, `(user_id, command_id)` | Immutable factual weekly snapshots |

`revision_states`: `due_at`, `interval_days` (1-30), `last_event_id` (FK accepted
evidence, same student/skill, independent), exact `algorithm_version`
`revision-doubling-v1`, `configuration_schema_version` 1, canonical `configuration`
(<= 8 KiB) and SHA-256 `configuration_fingerprint`, `revision` (1-1000),
`initialized_at`, nullable `last_review_at`, `review_count = successful_reviews +
unsuccessful_reviews` with `last_review_at IS NULL` iff zero reviews, database
`updated_at`. Index `revision_due (user_id, due_at, skill_id)` serves queues.

`revision_history`: `revision`, `command_id`, `command_fingerprint`, `kind`
(`initialize`/`review`/`reschedule`), `evidence_event_id` (null only for reschedule),
`correct` (non-null only for review, copied from persisted evidence), `effective_at`,
database `recorded_at`, exact configuration snapshot/fingerprint, `previous_state`
(null only for initialize) and `resulting_state` (each <= 8 KiB). FK
`(user_id, skill_id)` to the projection. Index `revision_history_time
(user_id, effective_at, id)` serves report capture.

`weekly_reports`: `week_start` (ISO Monday), `timezone` (<= 100 chars, must equal the
profile zone at capture and exist in `pg_timezone_names`), UTC `window_start`/
`window_end`, `as_of <= created_at`, `report_algorithm_version`
`revision-weekly-facts-v1`, exact report configuration/fingerprint, `command_id`,
`command_fingerprint`, `breakdown` (<= 1 MiB as `jsonb::text`), and `score`/`model_id`
constrained to NULL.

Security fences are unchanged in kind: RLS enabled with no policies and no FORCE,
zero PUBLIC/`lockin_app` table, column and function privileges, invoker guard
functions, and reprovisioning revokes accidental grants (tested).

## Scheduling formula (revision-doubling-v1, configuration schema 1)

Configuration: initial 1, minimum 1, maximum 30 elapsed days, success multiplier 2,
unsuccessful interval 1. All arithmetic is integer days over UTC instants:

```text
initialize:   interval = 1;  due_at = observed_at + 1 * 86400 s
correct:      interval' = min(interval * 2, 30)
incorrect:    interval' = 1
              due_at'   = actual_review_at + interval' * 86400 s
```

Correct reviews from initialization progress 1, 2, 4, 8, 16, 30, 30 days. There are
no ease factors, difficulty parameters, fractional intervals, lateness penalties,
SM-2, FSRS or exponential forgetting. Booleans posing as integers, out-of-range
intervals, naive timestamps, unsupported configuration/version values and
timestamp/counter overflow are rejected with typed `RevisionError` codes. The pure
functions (`initialize`, `calculate_next_review`) take every clock explicitly.

## Immutable history contract

Every successful scheduling command writes exactly one history row and one
projection change in the same savepoint. Database guards enforce:

- History is INSERT-only; UPDATE, DELETE and TRUNCATE raise. Projection rows cannot
  be deleted or truncated; projection updates must keep identity/configuration and
  increment `revision` by exactly one (compare-and-swap).
- Each new row's `revision` is the predecessor's plus one, its `previous_state` must
  equal the predecessor's `resulting_state`, its `resulting_state` must equal the
  server-recomputed transition and the current projection snapshot, and its command
  fingerprint must equal the canonical request.
- Two `DEFERRABLE INITIALLY DEFERRED` constraint triggers check at transaction end
  that the projection equals the latest history result. Several transitions can
  occur inside one caller transaction; a projection change without matching history
  fails at COMMIT. A repair by appending non-chained history is rejected; history is
  never rewritten to fit a projection (tested).

`reconstruct_revision` replays retained history up to an `as_of` cutoff (at most
1,000 rows), recomputing each transition and rejecting any inconsistency.

Guards read evidence, attempt and content version by primary key, then evaluate the
eligibility predicates; a combined join was planned from the student's attempts
under stale statistics and scanned them on every transition (measured in the report).

## Evidence eligibility (R3) and its documented limitation

Initialization and reviews consume only **already accepted, independently graded,
singleton** assessment evidence for the exact student and skill. Callers pass
evidence IDs, never correctness. The workflow re-reads the source attempt through
Learning's owner contract, and the history guard re-validates against the attempt:
owner, skill, stable item, content version, `main` question, grading provenance
(`scoring_algorithm_version:content_fingerprint`), `independent` mode, zero hints,
persisted correctness and observation time (`graded_at`). Each evidence event can be
consumed once across all schedules (partial unique index), so an initialization
event is never also a review. Recording a review writes no evidence and does not
touch mastery; D1-D5, including lifetime independent-item deduplication, are
preserved. Assisted, practice, diagnostic and revision modes return typed
ineligible results (`hint_assisted`, `non_independent_mode`), and another student's
evidence returns `evidence_unavailable`; none mutates anything or reserves a command
identity. Evidence for a different skill raises `source_skill_mismatch`. Skills
without accepted independent evidence stay unscheduled, labelled
`further_assessment_required`. Lecture completion and new resources never schedule
anything.

**Limitation.** Because only fresh independent items become accepted evidence, the
baseline cannot support unrestricted repeated recall of the same item. Existing
revision/practice/diagnostic modes stay excluded. Modes are not reinterpreted,
deduplication is not weakened, no independent observation is fabricated, and no
product text may ask students to label revision attempts as independent.

**Future requirement (not approved here).** A revision-specific outcome contract must
separate: (1) authoritative mastery-evidence eligibility, (2) revision-specific
recall eligibility, (3) repeated review activity and (4) independently verified
revision outcomes, so repeated recall can schedule reviews without duplicating
mastery evidence.

## Temporal semantics (R4) and timezone handling

Distinct instants: observation (`graded_at` = evidence `occurred_at`), effective
transition time (`effective_at`: the observation for initialize/review, the trusted
database command clock for reschedule), database recording time (`recorded_at`),
`due_at`, report capture (`created_at`) and local calendar dates (profile IANA zone).

- A review observed before `due_at` returns `early_review`: no interval change, no
  counter change, no evidence consumption. Observation exactly at `due_at` is
  eligible. Late reviews use the actual observation time, without penalty.
- A new transition whose effective time precedes the latest transition fails with
  `historical_transition`. Observations later than the trusted command clock fail
  with `future_observation`. The command clock is PostgreSQL `clock_timestamp()`,
  never a caller value.
- **Re-eligibility of rejected evidence:** an early observation stays ineligible
  forever. Its instant is immutable, a later review moves `due_at` beyond it and a
  reschedule moves `due_at` strictly after the command time. Waiting therefore cannot
  make it on time. Historical rejections are equally permanent. Only failures of
  command validation (stale revision, lock conflict) can be retried while the
  observation remains temporally eligible.
- Manual rescheduling is its own transition. It requires the expected revision, a
  new command ID, a due time strictly after the trusted command time and different
  from the current one. It keeps interval, configuration, counters, `last_review_at`
  and the evidence pointer, and creates no evidence. A reschedule can move the real
  review opportunity independently of the interval, so a one-day interval does
  **not** universally prevent same-day advancement after an approved reschedule.
  No algorithm/configuration replacement workflow exists.
- Intervals are UTC elapsed seconds; DST days, leap days and midnights affect only
  local projections. Profile timezone changes never rebase stored instants. Invalid
  IANA identifiers are rejected.

## Command identity (R10)

Permanent identity lives in two separate namespaces, both scoped per student:
`revision.schedule.v1` (UNIQUE `(user_id, command_id)` in `revision_history`, across
all skills) and `revision.report.v1` (UNIQUE `(user_id, command_id)` in
`weekly_reports`). There is **no global uniqueness**: one UUID may name one
scheduling command and one report command (tested). Operations idempotency keys
are separately scoped by operation name (`revision.schedule`, `revision.report`).
Fingerprints canonicalize namespace, student, skill, command, action, expected
revision, evidence ID, normalized UTC timestamps and configuration fingerprint.

Durable history/report lookup runs before stale-revision checks. A compatible retry
returns the original immutable result and, separately labelled, the current
projection (`TransitionResult.original/current/replayed`). It works after operations
idempotency expiry and never duplicates history, evidence consumption, counters,
revisions or outbox events. Conflicting reuse raises `idempotency_conflict`.
Validation failures roll back and reserve nothing.

## Queues, mastery and roadmap (R5)

`list_revision_queue` orders by `due_at` then skill UUID, with filters `scheduled`,
`overdue` (due < as_of), `due_now` (=), `upcoming` (>), `due_today` (the local date of
due equals the local date of as_of; overlaps others), `unscheduled` and
`further_assessment_required`. Overlapping filters are never summed. Items carry the
actual schedule, local due date, overdue seconds, a factual reason and optionally
batched mastery summaries. Pages hold 1-100 items, use typed keyset cursors bound to
student/filter/as_of/timezone, and report completeness via limit+1. Pages are **live
projections**, not retained MVCC snapshots: concurrent changes can move later pages.
Queue `as_of` is an explicit projection instant over the current schedule. It is not
a captured fact, and only reports and commands enforce the trusted clock.

Mastery is read only through `get_student_skill_summaries`, with model version,
nullable probability and evidence counts. Unknown stays null; the BKT prior is never
shown as observed proficiency. Retention probability, forgetting rate, calibrated
uncertainty and predictive priority are explicitly unavailable
(`retention_probability=None`, `retention_status="unavailable_no_approved_retention_model"`).
Revision urgency, mastery and retention remain separate.

Roadmap composition is read-only over immutable enrollment snapshots (role/graph
version, skills, mandatory flags, semesters, targets, declared effort) with factual
schedule state. Recommended resources are only currently eligible, unused,
published quizzes; retired or replaced versions stay historical references, and no
progress or mastery transfers. Enrollment, career selection, plans and readiness are
untouched.

## Weekly reporting (R6)

The window is local Monday 00:00 to the next Monday 00:00 (half-open). Each boundary
is converted to UTC independently. Ambiguous midnight resolves to the **earliest**
valid instant; a **nonexistent** midnight (DST or date-line gap) is rejected with
`nonexistent_local_midnight`. Python and PostgreSQL (`lockin.revision_midnight`)
implement the same rule, tested for Havana, Kolkata, New York and Apia.

Captured inputs: in-window transitions (`effective_at` within the window and
`<= as_of`) and, per skill, the latest transition with `effective_at <= as_of`,
reconstructed from retained history rather than today's projection. Also captured:
timezone, UTC window, as_of, algorithm, configuration fingerprint and skills without
a fresh eligible resource at capture. Counts (completed, successful and unsuccessful
reviews; initializations; reschedules; scheduled, overdue, due-now and upcoming
schedules at as_of; missing resources) are recomputed by the guard from those
inputs. Initializations and reschedules are never completed reviews. Assisted and
other learning activity is labelled `outside-captured-revision-scope`, not zero.
Declared effort is never study duration. `score` and `model_id` stay null. There is no
40/25/20/15 score, adherence denominator, engagement, readiness or effectiveness
claim. Recording time alone cannot reconstruct unretained MVCC visibility.

Future `as_of` is rejected (`future_as_of`). A changed `as_of` alone **is** a new
semantic input, because due/overdue counts are relative to it: it creates a new
labelled revision. The same instant in another UTC offset is only a serialization
difference: compatible retry or `unchanged_report`. Fingerprints are canonical
SHA-256 over sorted keys and normalized UTC stamps, covering timezone, window,
as_of, algorithm/configuration, transition set and schedule snapshots. Late
transitions or a profile timezone change produce a new report revision; earlier
reports are never overwritten.

## Concurrency and transactions

Caller-owned READ COMMITTED transactions; every port runs in a savepoint with the
existing 1-second lock and 3-second statement timeouts restored afterwards; no
hidden commits. Lock order, verified against existing workflows: student account
(`FOR NO KEY UPDATE`, held by the scope and every command), operations
idempotency key, lock-free source attempt/evidence/catalog reads, model `FOR SHARE`
on mastery reads, schedule row, history append, then outbox and key completion.
This extends the grading/mastery prefix without inversion. The student lock
serializes initialization, schedule CAS, history and report revision allocation.
Concurrent identical commands yield one effect; concurrent distinct commands yield
one success and `stale_revision`/`unchanged_report` (tested with barriers, no sleeps).

## Durable operations

Existing idempotency and outbox only. Two typed events,
`revision.transition.recorded` and `revision.report.created`, carry schema version,
history/report ID and outcome. They hold no answers, metadata, judge cases or notes.
No new worker, broker, notification provider or operational table.

## Resource ceilings (initial engineering values, not educational policy)

Pages/batches 1-100; at most 1,000 transitions per student/skill (revision 1000);
at most 1,000 in-window transitions and 1,000 schedule snapshots per report, each
checked independently, with limit+1 rejected (`report_limit`); 8 KiB configuration
and state snapshots; 1 MiB breakdown, measured as PostgreSQL `jsonb::text` bytes in
both Python and the CHECK. The input ceilings do not guarantee that the breakdown
fits: model-derived estimates for mature, schema-permitted workloads exceed 1 MiB.
Such a report is rejected with the typed `report_size_limit` error before the
insert. Measured and estimated sizes are in the
[report](../engineering/task-005.6A-report.md). Missing-resource lookups run in batches of 100 skills,
each within the existing 512-candidate catalog ceiling. Nothing is truncated or
reported as complete when incomplete. Existing timeouts and the 2-GiB CI tmpfs are
unchanged.

## Deferred

Repeated-recall outcomes, reports for workloads whose breakdown exceeds 1 MiB, retention/forgetting models, calibration, full FR-15
performance scoring, adaptive planning, public APIs, production grants, privacy
erasure/retention, notifications and the illustrative weighted score.
