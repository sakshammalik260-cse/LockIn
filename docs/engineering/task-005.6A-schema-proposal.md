# Task 005.6A revision and reporting approval checkpoint

22 December 2026. **R1-R6 explicitly APPROVED by the implementation continuation.**
The report records implementation clarifications and actual verification.
FR-14/15; NFR-01/03/06/08. See the [checkpoint report](task-005.6A-report.md)
and [revision architecture](../architecture/revision-engine.md).

## Historical reason for the approval checkpoint

Task 005.6A sections 2 and 14 explicitly require a concrete proposal and a stop
before unapproved persistence when the source cannot retain reproducible schedules,
immutable review history, exact configuration, concurrency or idempotency.

At checkpoint the [migration plan](domain-migration-plan.json) assigned exactly
`revision_states` and `weekly_reports` to `0014`, label `revision_reports`, after
`0013`. The continuation approves adding `revision_history` to that slice.
The [ownership registry](../../database/schemas/domain-ownership.json), original
[DATABASE.md](../specifications/original/DATABASE.md) and SDD block 23 assign both
to Intelligence. Revision is an Intelligence responsibility within the modular
monolith, not a new service or a Planning-owned schedule.

| Requirement | Original schema | Material gap |
| --- | --- | --- |
| Current schedule | `(user_id,skill_id)` PK, due_at, interval_days >= 1, last_event_id, algorithm_version | No revision CAS, initial/last-review times, counts or exact configuration |
| Review history | Only last_event_id, nullable with SET NULL deletion | Prior events, outcomes, previous/resulting schedules and commands are lost on update |
| Provenance | Individual evidence FK | FK alone does not enforce the same student/skill or eligible independent outcome |
| Weekly report | UUID, user, week_start, nullable model_id/score, revision, breakdown, created_at | No frozen timezone/window, strict retained inputs, configuration identity or append-only guard |

The existing operations key expires after 24 hours; it cannot supply permanent
review-command deduplication or learning history. Outbox payloads are deliberately
minimal. The existing model registry accepts only immutable BKT configurations;
using it for a scheduling model would violate approved D1-D5. None of those stores
is a substitute for explicit revision persistence.

## R1: three-table slice and explicit history

Approve `0014_revision_reports`, down revision `0013`, creating in order
`revision_states`, **new `revision_history`**, `weekly_reports`, all Intelligence-owned.
This adds one table to the source-assigned two-table slice: **36 registered models**,
14 linear migrations and one head `0014` after implementation. Machine registries now record the approved third table separately from the
61 original source definitions. Preserve 0001-0013 byte-for-byte.

Prefer a mutable projection plus a dedicated immutable history table over changing
the source schedule PK into an append-only journal. This retains the source's
one-row-per-student/skill contract and makes bounded queue queries direct. An
unbounded array of reviews in a schedule/report/outbox JSON field is rejected.

Proposed concrete columns and constraints:

| Table | Contract to approve |
| --- | --- |
| revision_states | Retain composite PK user_id/skill_id, TIMESTAMPTZ due_at, INTEGER interval_days, UUID last_event_id and TEXT algorithm_version. Require last_event_id for every initialized row. Add positive BIGINT revision; SMALLINT configuration_schema_version=1; strict JSONB configuration <=8 KiB; canonical SHA-256 configuration_fingerprint; TIMESTAMPTZ initialized_at, updated_at, nullable last_review_at; nonnegative BIGINT review_count, successful_reviews, unsuccessful_reviews. Counts sum exactly; last_review_at is null iff review_count=0. Interval is 1..30. Missing row means unscheduled; no competing persisted due/overdue flags. |
| revision_history | UUID id PK; user_id/skill_id composite FK to revision_states; positive BIGINT revision with UNIQUE(user_id,skill_id,revision); UUID command_id with UNIQUE(user_id,command_id); canonical SHA-256 command_fingerprint; kind initialize/review/reschedule; nullable UUID evidence_event_id FK; nullable BOOLEAN correct; TIMESTAMPTZ effective_at and database-assigned recorded_at; algorithm_version, configuration_schema_version, strict configuration and fingerprint as above; nullable strict JSONB previous_state, required strict JSONB resulting_state (each <=8 KiB). Initialization alone has null previous_state and revision=1. Only review has non-null correct; initialize/review require evidence_event_id, reschedule forbids it. Partial unique evidence_event_id across initialize/review prevents consuming one accepted event twice. |
| weekly_reports | Retain UUID id PK, user_id FK, DATE week_start, nullable model_id FK, positive BIGINT revision, JSONB breakdown, nullable NUMERIC score and database created_at; retain UNIQUE(user_id,week_start,revision). Add timezone TEXT (validated IANA identity, <=100 characters), UTC window_start/window_end and as_of TIMESTAMPTZ; report_algorithm_version, strict configuration <=8 KiB and SHA-256 fingerprint; UUID command_id plus UNIQUE(user_id,command_id) and command_fingerprint. Strict schema-1 breakdown <=1 MiB retains the factual source snapshots described in R6. This slice requires score IS NULL and model_id IS NULL. |

Schedule snapshots contain exactly schema version, interval, due_at, last_event_id,
initialized_at, last_review_at, counts and schedule revision, with canonical UTC
timestamp/UUID/integer representations. Algorithm/configuration are retained in
the history row, not inferred from today's projection. No arbitrary text, answers,
private rubric, judge cases or reviewer notes are retained.

History guards reject UPDATE/DELETE/TRUNCATE. Schedule guards enforce immutable
identity/initialization, next revision, exact count transitions and matching history.
A deferred consistency check requires the current projection to equal the latest
history result at commit; history predecessor must equal the prior result. Evidence
FK validation additionally checks exact immutable student, skill, item, version,
independence and outcome against accepted evidence, without changing 0013. All FKs
use NO ACTION, replacing source account CASCADE/evidence SET NULL. No erasure or
retention policy is activated by this approval.

Indexes: retain `(user_id,due_at)` with stable skill tie-breaking support;
history `(user_id,skill_id,revision)` and `(user_id,effective_at,id)`;
report `(user_id,week_start,revision)`; explicit supporting FK indexes where needed.
No-policy RLS/no FORCE, zero PUBLIC/runtime table/column/function grants and fixed
search_path SECURITY INVOKER guards follow existing migrations/provisioning.

Proposed engineering bounds: pages/batches 1..100, at most 1,000 history transitions
per student/skill (read at most 1,001 and reject overflow), and at most 1,000 retained
history inputs per report (reject overflow, never truncate). These are resource
approved limits, not educational thresholds. A full history needs a
separate approved archival design before more transitions; no silent deletion.
Existing 1-second lock/3-second statement budgets and 2-GiB CI tmpfs remain fixed.

## R2: source baseline and initialization

Approve the deterministic baseline from original AI_ML_ARCHITECTURE section 4 and
SDD block 55 as `revision-doubling-v1`. Configuration schema 1 fixes initial/minimum
interval=1 day, maximum=30 days and success multiplier=2, plus the explicit R3/R4
eligibility/time policies. Canonical configuration bytes and fingerprint are
retained; no BKT-family expansion, separate configuration table or dependency.

For prior integer interval I and independently verified binary outcome c:

```text
I_initial = 1
I_next = min(2 * I, 30) if c is true else 1
due_next = actual_review_at + I_next * 86,400 seconds
```

Use bounded integer arithmetic and aware timestamps at microsecond precision;
reject invalid ranges, booleans masquerading as integers, naive/non-finite times,
unsupported versions and timestamp/counter overflow. No ease, difficulty,
stability, rounding, fractional-day policy or lateness multiplier is introduced.
Pure calculation receives all inputs explicitly and performs no I/O/wall-clock read.

Initialize only from a retained eligible independent assessment event for the exact
student/skill, regardless of whether that first outcome is correct. Initial due time
is that event's occurred_at + one elapsed day; delayed initialization can be overdue.
Initialization retains provenance but creates **zero reviews**, null last_review_at
and zero success/failure counts. The initialization event cannot also become a review.
New resources, lecture completion, unknown skills and assisted-only evidence stay
unscheduled with factual reasons. No forgetting/proficiency conclusion is inferred.

## R3: verified outcomes and mastery boundary

Approve only already accepted, independent singleton quiz events with a fresh stable
item as review outcomes. The workflow obtains source identity/outcome itself and
checks persisted ownership, exact content version/item/main question, grading and
hint/mode provenance through existing owner contracts. Callers provide an evidence
identifier, not a trusted correctness flag or fabricated source DTO.

Preserve D1-D5: only mode independent plus zero hints is independent. Existing modes
practice/diagnostic/revision remain excluded; self-report, learning activity, assisted
attempts, unexecuted code, projects and interviews cannot change this baseline
schedule. Return an explicit ineligible reason without a schedule/history mutation.
Those activities remain available in their original owner records, not a second
accepted-evidence ledger. A repeated stable item cannot bypass lifetime mastery
deduplication, even after an operational key expires.

Review recording consumes existing evidence and never re-admits it, mutates it,
updates a model configuration or automatically changes mastery. Composition of
grading/admission/review would require one declared outer workflow/transaction;
backfill cannot claim atomicity with an earlier committed grade. Read mastery via
existing frozen contracts with exact model ID, nullable probability, eligible and
distinct counts, recency and exclusion diagnostics. BKT prior is not observed skill.

## R4: clocks, rescheduling and command ordering

Approve these unresolved product policies explicitly:

- Reject a new review before current due_at with early_review; retain its existing
  evidence but do not reset or advance the schedule. Eligible late reviews use actual
  review time with no penalty. The precise due instant is eligible. An approved manual reschedule can change
  the actual opportunity and permit same-day advancement independently of interval.
- Reject new historical input whose effective_at precedes the latest transition;
  reject future review observations relative to the explicit command clock. No
  inserting a late review into the middle of history or silent incremental replay.
- Manual reschedule requires expected revision and a new due_at strictly after the
  explicit command time. Record a reschedule transition, retain interval/configuration,
  all review counters and evidence pointer, and never write mastery evidence. Reject
  an unchanged due_at explicitly without a successful transition. A future approved
  algorithm/config change requires a distinct transition policy; this slice rejects
  it instead of reinterpreting history.
- Use UTC elapsed days for interval arithmetic. Profile IANA timezone controls local
  date/week projections only. DST days need not last 24 local hours; leap dates work
  through aware date arithmetic. Timezone changes do not rebase stored due/history
  instants. Reject invalid profile zones rather than guessing. Store report timezone
  and both UTC week boundaries so later profile changes do not rewrite old weeks.

Canonical command fingerprints include action, student/skill, command UUID, expected
revision, exact source ID, applicable timestamps, configuration fingerprint and all
semantic options. Resolve the durable history command before applying CAS: identical
retries return its immutable result plus separately labelled current projection;
conflicting reuse fails. This survives 24-hour operations expiry. No duplicate history,
counter, interval or outbox effect. Every successful scheduling command creates a
durable transition; already initialized, unchanged-due and ineligible requests do
not become successful scheduling commands. Their original activity/evidence remains
unchanged. Validation failures do not reserve a permanent command UUID.

## R5: factual queues, retention and roadmap composition

Approve due_at ascending then skill UUID ascending, without weighted scoring. Return
actual due timestamp, overdue duration, local date and factual reason. At aware
as_of, overdue means due_at < as_of; due-now means equality; future means greater.
Due-today is a separate local-date filter and can overlap overdue/future; never sum
those overlapping filters. Scheduled includes every persisted schedule; unscheduled
means no row; further-assessment-required is a reason on unsupported/unknown cases.

Retention probability, forgetting rate, confidence intervals and predictive priority
are unavailable: source supplies no calibrated or executable forgetting model. BKT
probability, evidence quantity and time since review remain separate labelled facts.
No FSRS, SM-2, exponential decay, role weights or prerequisite penalties are added.

Use typed keyset cursors bound to student, filter, timezone and explicit as_of, with
limit+1 completeness indicators. Queues are live projections, not unretained MVCC
snapshots; concurrent mutations can change later pages. Batch skill/content/mastery
and roadmap reads; do not load an unbounded ledger or perform per-row queries.
Historical content/role/graph identities remain pinned. Current recommendations
use only eligible catalog alternatives; missing resources are explicit. Roadmap
composition reads immutable enrollment targets/semesters/mandatory flags/effort and
does not change enrollment, readiness, career selection or study plans.

## R6: factual reporting foundation

Approve private append-only weekly snapshots for local Monday 00:00 through next
Monday 00:00 (half-open, independently converted to UTC). A timezone change produces
a new labelled report revision under the existing user/week key, never an overwrite.
One explicit as_of and a retained input set describe the actual captured report;
recording time alone does not reconstruct an old transaction's MVCC visibility.

Breakdown schema 1 retains bounded safe source snapshots: transition IDs and their
kind/effective/recording times, independent outcomes/config identities; selected
schedule revisions/due instants at as_of; timezone/window; counts of completed
reviews and success/failure, scheduled/due/overdue, and current missing resources.
Initializations/reschedules do not count as completed reviews. Assisted activity is
labelled excluded/unavailable for this report rather than claimed zero across all
learning records. Include distinct applicable algorithm/configuration versions.
Declared roadmap effort is separately labelled and never observed study duration.

Retain immutable input facts, not only IDs pointing at mutable schedules. Counts
must be reproducible from the retained input snapshot under compatible report code.
Use a strict bounded schema, source-set fingerprint and capture under the student
serialization lock; reject oversized reports. A new late accepted input creates a
new report revision. A compatible command retry returns its retained report;
a new command with unchanged inputs fails explicitly with unchanged_report rather
than creating a successful command without durable identity. Prior reports remain
historical. Cross-student snapshot references and numeric scores are denied.

The original illustrative 40/25/20/15 score depends on planning/projects outside
this slice. Do not execute the reference Python or produce partial weighted scores,
engagement claims, adherence denominators, readiness or educational effectiveness.
`score` and `model_id` remain null; unavailable dimensions are explicit. FR-15's full
performance report remains partial even after this foundation is implemented.

Approval of R1-R6 authorizes the three-table synthetic implementation and associated
guards/contracts/tests described here, not public endpoints, production grants,
calibration, erasure, providers, new dependencies or unrelated features.
