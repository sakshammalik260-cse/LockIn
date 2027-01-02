# Task 005.9A.2.1 · PostgreSQL integration stability verification

**NO-GO for publication.** The Windows host clock advanced normally during
the controlled probe. PostgreSQL and the container wall clock moved backward.
That is a confirmed infrastructure instability. It prevents a stable full
verification run. The [previous execution report](task-005.9A.2-report.md)
records the last complete inventory. This checkpoint investigates those
failures without altering product code, tests, migrations or timing policy.

## Scope and preserved inventory

Workspace root (`.`), branch `feature/ai-tutor-engine`,
commit `6111f9fb178b040354753d5ba34aca1edd19d41c`. The Tutor implementation
remains uncommitted. The comparison extracted the relevant tracked paths from
that commit with `git archive` into an independent temporary directory. It
did not switch branches or use the other GitHub worktree. All 115 baseline
application Python files, 57 baseline test files, eight runner scripts and
21 migration-directory Python files matched the current counterparts after
line-ending normalization. The lockfile and both Compose files matched.
No Mentor module is imported by the existing integration paths.

The [isolated runner](../../scripts/integration.py) verified its 428 required
integration identities in four disjoint batches. The previous unit gate
reported 1,291 passes, including 112 new Mentor tests. The combined inventory
is 1,719 cases. This task adds only this report. No implementation files
changed. The unit counts are historical. The current test scope is the
17 unique prior failures in each checkout.

## Environment and clocks

On 2 January 2027, Windows reported UTC `13:19:12.790936` to
`13:19:14.591952` across the Docker availability checks. The Linux daemon
reported `13:19:13.746402013Z` within that interval. Docker Desktop was
running on WSL2, kernel `6.18.58.1-microsoft-standard-WSL2`. The
`docker-desktop` distribution was running as version 2. Docker Engine
reported 29.10.1, Compose 5.8.1, 12 CPUs and 7,940,620,288 bytes of memory.
The isolated PostgreSQL server was 17.12. The probe used the runtime role
in a read-only UTC session.

The probe used a fresh UUID project with the repository's pinned images,
loopback ports and tmpfs. The host recorded UTC before and after each
observation and measured elapsed time with Python's monotonic
`perf_counter`. The SQL observer sampled two calls to `clock_timestamp()`
around `statement_timestamp()` and `transaction_timestamp()` in the same
SELECT. It committed each group of 50 observations to establish a new
transaction. A separate observer sampled UTC with `date -u` inside the
owned PostgreSQL container and collected resource counters. Sampling
intervals were for measurement only. No test acquired a delay or longer
timeout.

| Clock | Samples | Backward steps | Smallest consecutive change |
| --- | ---: | ---: | ---: |
| Windows UTC | 683 | 0 | +0.101636 s |
| PostgreSQL `clock_timestamp()` | 683 | 3 | −1.430890 s |
| PostgreSQL `statement_timestamp()` | 683 | 3 | −1.430889 s |
| PostgreSQL `transaction_timestamp()` | 14 transaction blocks | 0 changes inside a block | Fixed per transaction |
| Container UTC | 89 | 3 | −0.885149 s |

Host UTC advanced 74.982521 s over 74.982554 s of monotonic elapsed time
between the first and last SQL observations. PostgreSQL advanced 74.137096 s
over the same interval. The read-only probe ran for 75.646 s including
observer shutdown. On the first reversal, the host advanced from
`13:22:30.233840` to `13:22:30.338933` UTC and the monotonic counter
advanced 0.104955 s. The server returned `13:22:30.954389` and then
`13:22:29.523499`. Container UTC separately went from `13:22:30.433217`
to `13:22:29.548068` over 0.632814 s of monotonic time.

| Host UTC around the SQL step | Earlier database UTC | Later database UTC | Change |
| --- | --- | --- | ---: |
| 13:22:30.233840–13:22:30.338933 | 13:22:30.954389 | 13:22:29.523499 | −1.430890 s |
| 13:23:01.006792–13:23:01.122472 | 13:23:01.710539 | 13:23:00.317679 | −1.392860 s |
| 13:23:31.644736–13:23:31.751605 | 13:23:32.354229 | 13:23:30.960499 | −1.393730 s |

The repeated transaction timestamp is normal. The statement timestamp
identifies the beginning of each statement. The wall clock can change
during a statement. In the first transaction, the transaction timestamp
stayed at `13:22:28.383608` through sample 49. At sample 50 the next
transaction started at `13:22:32.612322`. No same-statement pair went
backward. The three reversals occurred **between** statements and also
appeared in independent container observations. This rules out ordinary
transaction timestamp semantics as an explanation for the observed
reversals. [PostgreSQL 17 date and time functions](https://www.postgresql.org/docs/17/functions-datetime.html#FUNCTIONS-DATETIME-CURRENT)

The 12 container resource samples peaked at 19.02% CPU and 1.30% memory.
The last sample showed 95.09 MiB of 7.395 GiB. The container cgroup reported
zero memory high, max, OOM and OOM-kill events and zero CPU throttles.
These observations provide no evidence of resource exhaustion in the
probe. They do not identify the mechanism causing the clock corrections.

## Failure inventory from Task 005.9A.2

The original four batches and their retries each ran all 428 cases.
Each set produced 419 passes and nine failures, with zero errors and zero
skips. Platform passed all 174 on retry. Only the outbox rollback case
failed in both sets. The latest JUnit files replaced the earlier files.
The previous report preserves the first set. The available JUnit XML
contains a suite start time and durations, without individual failure
timestamps. Exact historical failure instants are unavailable. The table
uses the suite start in UTC on 2 January 2027 and cumulative case duration
through the failed case as an approximate location within that run. It
does not infer a precise wall-clock event from those durations.

Batch codes are I for intelligence (59), L for learning (118), P for
platform (174) and S for planning (77). Unless indicated otherwise, the
exception's actual code was `integrity_conflict`. The expected result
describes the next operation or assertion the test was trying to reach.

### First execution

| Batch | Exact pytest case | Expected and actual |
| --- | --- | --- |
| I | `test_mastery_outer_transaction_rollback_and_standalone_backfill` | Backfill should produce one evidence item. `MasteryError` during admission. |
| I | `test_mastery_exact_resource_bound_and_measured_workloads` | Multi-skill attempt should return `ambiguous_skill_attribution`. `AssessmentError` at attempt start. |
| I | `test_revision_five_persisted_subject_journeys[Data structures and algorithms]` | `AssertionError` after rescheduling. Expected interval 2 days and review count 1. Actual 1 day, 0 reviews, `early_review`. |
| L | `test_assessment_synthetic_five_domains_and_feedback_mastery_handoff` | Expected successful grading with score 1.000000. `AssessmentError` before feedback. |
| L | `test_projects_j9_enrollment_limit` | Expected sequential submission ordinal from 1 through 10 per milestone. `ProjectError` on submission. |
| P | `test_github_reauthorization_and_selection_reset` | Expected completed sync and one repository. `OperationsError` on job completion. Lease path, no explicit lease-expiry result. |
| P | `test_curriculum_comparison_serializes_with_mastery_and_revision` | `AssertionError`. Expected three non-string results. At least one concurrent result was a string. Original error text unavailable. |
| S | `test_planning_migration_cycle_preserves_revision_and_operations` | Expected evidence before migration-cycle checks. `AssessmentError` at attempt start. |
| S | `test_switch_rollback[outbox]` | Expected preview and injected rollback. `LearningError` during preview. On retry the same exception occurred during confirmation before the expected injected error. |

### Retry execution

| Batch | Exact pytest case | Suite start UTC | Approx. elapsed s | Expected and actual |
| --- | --- | --- | --- | --- |
| I | `test_mastery_concurrent_stable_item_first_committer_wins` | 11:14:57.927880 | 50.66 | Expected a graded attempt before competing admissions. `AssessmentError` at setup, before the race. |
| I | `test_mastery_five_subject_persisted_synthetic_journeys` | 11:14:57.927880 | 142.14 | Expected graded assessment and evidence. `MasteryError` in combined admission. |
| I | `test_revision_five_persisted_subject_journeys[Full-stack web development]` | 11:14:57.927880 | 203.06 | Expected initial evidence followed by a due review. `AssessmentError` at attempt start. |
| I | `test_revision_schedule_report_bounds_and_batched_measurements` | 11:14:57.927880 | 233.83 | Expected a report with 1,000 schedules. `RevisionError` with `report_window_invalid` during report creation. |
| L | `test_learning_standalone_all_content_kinds[project]` | 11:19:37.648756 | 45.68 | Expected completed activity with count 3. `LearningError` on completion. |
| L | `test_projects_concurrency_matrix` | 11:19:37.648756 | 259.22 | `AssertionError` in cancellation versus submission. Expected `cs1[0]` to equal `ok`. Actual `err`. Underlying error code unavailable. |
| L | `test_github_portfolio_preview_limit` | 11:19:37.648756 | 412.07 | Expected 64 artifacts before preview. `LearningError` while creating the fixture set. |
| S | `test_switch_software_to_ai_ml` | 12:44:22.648362 | 108.12 | Expected active replacement enrollment. `LearningError` during confirmation. |
| S | `test_switch_rollback[outbox]` | 12:44:22.648362 | 167.36 | Expected injected `RuntimeError` and unchanged history. `LearningError` before injection. |

The original activation errors were raised before most target assertions.
For example, the migration-cycle failure occurred before any migration
cycle was exercised. The project and curriculum failures were actual
concurrency assertions. No retained evidence identifies their underlying
worker errors. The observed GitHub operation involved a lease, but the
captured exception was an integrity conflict. No explicit lease expiry
or expired career preview was reported in these two sets.

## Matched comparison

A is the baseline archive. B is the current checkout. Each ran the
same 17 pytest node IDs in the same order, using the same Python 3.12.16
workspace interpreter, pinned dependencies and isolated infrastructure.
The ordered selection SHA-256 was
`815b3369d1e3a2acceb5fd14a35fe8ddeef52c89a056bb8c5d1e92b75b338fa7`.
The temporary harness verified the Python package location for each run.
It used the repository's isolated project setup, smoke tests and cleanup.
For this comparison only, the workload callback selected the 17 prior
failures together in a fresh project per checkout. The fixture still creates
its own disposable database for each module. This diagnostic run does not
replace the four-batch gate.

A temporary pytest listener recorded host UTC and monotonic time for
test outcomes. A SQLAlchemy error listener recorded exception types,
SQLSTATE and constraint names without SQL text, parameter values or
credentials. Neither listener intercepted or handled errors. The comparator
required the exact JUnit inventory, retained failures and used the original
warnings-as-errors and integration selection. The existing tests ran once
per checkout. No source file, assertion, timeout, migration or security
tool changed.

### Baseline evidence

A ran 17 cases in 186.653 s. **13 passed, four failed, zero errors and zero
skips.** The SQL observer saw six backward steps in 1,746 samples.
The container observer saw five in 240 samples. Host UTC never stepped
backward. All 35 transaction blocks retained their transaction timestamp.
The 30 resource samples peaked at 94.79% CPU and 6.94% memory, with no
memory pressure or CPU throttling events.

All four failures surfaced SQLSTATE `23514` (`CheckViolation`). The observed
SQL timestamps below are **host UTC at exception capture**. The failure
column is the host UTC time when pytest reported the call failure.
The gap is the time from the first post-step SQL observation to the
database exception, using the host clock. A negative gap means the
exception fell inside the sampling interval spanning the reversal.

| Case | Observed constraint | SQL event UTC | Failure UTC | Gap |
| --- | --- | --- | --- | ---: |
| `test_mastery_concurrent_stable_item_first_committer_wins` | `ck_idempotency_keys_time_order` | 13:24:33.307750 | 13:24:34.170399 | +89 ms |
| `test_revision_five_persisted_subject_journeys[Data structures and algorithms]` | `ck_attempts_time_order` | 13:25:34.636176 | 13:25:34.750146 | −33 ms |
| `test_assessment_synthetic_five_domains_and_feedback_mastery_handoff` | `ck_attempts_time_order` | 13:26:05.454811 | 13:26:05.544152 | −30 ms |
| `test_curriculum_comparison_serializes_with_mastery_and_revision` | `ck_attempts_time_order` | 13:27:06.918846 | 13:27:07.344568 | −36 ms |

The first error occurred during assessment setup. The next two appeared
during the baseline's assessment or evidence workflow. In the curriculum
case the assessment path raised `MasteryError` before the original concurrency
assertion. The baseline reproduced failures in the same identities, with
different failing stages in the revision and curriculum cases.

The [idempotency guard](../../database/migrations/versions/0010_durable_operations.py)
sets creation and completion from separate clock readings. The table
requires expiry after creation and completion at or after creation.
The [assessment guard](../../database/migrations/versions/0012_assessment_engine.py)
requires nondecreasing creation, submission, grading and update times.
At the four observed SQL errors the sampled database clock fell by
1.405, 1.411, 1.373 and 1.404 seconds respectively. These are direct
constraint observations on the unchanged code during independent
wall-clock reversals. They establish a timing failure mechanism without
establishing which exact row values failed each check. No row contents
were logged. Expected database exceptions in passing negative tests
were excluded from failure counts.

### Current checkout evidence

B ran the same 17 cases in 180.325 s. **16 passed, one failed, zero
errors and zero skips.** The only failure was
`test_mastery_exact_resource_bound_and_measured_workloads`. At
`13:28:39.131103` UTC PostgreSQL raised `23514` on
`ck_attempts_time_order`. Pytest recorded the failure at
`13:28:39.772518` UTC. The database clock fell from
`13:28:39.758512` to `13:28:38.342276` while host UTC advanced from
`13:28:39.037023` to `13:28:39.142273`. The error fell within that
sampling interval. The test was loading a 999-attempt synthetic history,
not checking the final resource bound. The [mastery transaction wrapper](../../apps/api/src/lockin_api/intelligence/service.py)
translated the database exception to `MasteryError` with
`persistence_conflict`. The first historical failure in that identity
had occurred earlier in the multi-skill setup.

B had five backward steps in 1,692 PostgreSQL readings and five in
234 container readings. No host reversal was recorded. All 34 transaction
blocks were consistent. Across 30 resource samples, peak CPU was 103.59%
and peak memory 6.77%. Docker reports CPU relative to a single logical CPU.
Memory event and CPU throttle counters remained zero. None of the three
projects showed a memory limit or OOM event.

### Classification by identity

The classification applies to the evidence available for each test.
**Confirmed infrastructure instability** means the comparison captured a
time-order violation at an independently observed wall-clock reversal.
This is evidence for that occurrence. It does not prove every earlier
failure with the same identity had the same cause. **Suspected timing
instability** means the failing path has a time-sensitive condition but
the original run lacks a matching clock and constraint observation.
**Unresolved** means the evidence does not isolate even that mechanism.
No case demonstrated a Tutor regression or a product defect reproducible
on a stable clock.

| Batch | Case | A | B | Classification |
| --- | --- | --- | --- | --- |
| I | `test_mastery_outer_transaction_rollback_and_standalone_backfill` | Pass | Pass | Suspected timing instability |
| I | `test_mastery_exact_resource_bound_and_measured_workloads` | Pass | Fail | Confirmed infrastructure instability |
| I | `test_revision_five_persisted_subject_journeys[Data structures and algorithms]` | Fail | Pass | Confirmed infrastructure instability |
| L | `test_assessment_synthetic_five_domains_and_feedback_mastery_handoff` | Fail | Pass | Confirmed infrastructure instability |
| L | `test_projects_j9_enrollment_limit` | Pass | Pass | Unresolved |
| P | `test_github_reauthorization_and_selection_reset` | Pass | Pass | Suspected timing instability |
| P | `test_curriculum_comparison_serializes_with_mastery_and_revision` | Fail | Pass | Confirmed infrastructure instability |
| S | `test_planning_migration_cycle_preserves_revision_and_operations` | Pass | Pass | Suspected timing instability |
| S | `test_switch_rollback[outbox]` | Pass | Pass | Suspected timing instability |
| I | `test_mastery_concurrent_stable_item_first_committer_wins` | Fail | Pass | Confirmed infrastructure instability |
| I | `test_mastery_five_subject_persisted_synthetic_journeys` | Pass | Pass | Suspected timing instability |
| I | `test_revision_five_persisted_subject_journeys[Full-stack web development]` | Pass | Pass | Suspected timing instability |
| I | `test_revision_schedule_report_bounds_and_batched_measurements` | Pass | Pass | Suspected timing instability |
| L | `test_learning_standalone_all_content_kinds[project]` | Pass | Pass | Suspected timing instability |
| L | `test_projects_concurrency_matrix` | Pass | Pass | Unresolved |
| L | `test_github_portfolio_preview_limit` | Pass | Pass | Suspected timing instability |
| S | `test_switch_software_to_ai_ml` | Pass | Pass | Suspected timing instability |

The five confirmed rows correspond to the four A constraint events and the
one B event. The two original concurrency assertions deserve particular
care. The curriculum comparison failed in A during evidence admission on
the same time-order constraint. This confirms the infrastructure problem
during that test, while the original string-valued worker result remains
unidentified. The project race passed in both targeted runs. Its original
`err` marker did not identify a database error. The enrollment-limit case
also passed twice. Its historical error could involve submission limits,
ordering or a transaction conflict. Neither case has a demonstrated cause.

For the suspected cases, the following checks explain the classification.

- Mastery backfill, combined grading, the full-stack revision setup and
  the planning migration-cycle fixture all pass through assessment,
  evidence or command transactions. They depend on the same database
  clock used by the observed checks. Their original errors lack SQLSTATE
  and constraint names. No evidence establishes a failure of mastery
  calculation or migration logic.
- The [weekly report trigger](../../database/migrations/versions/0014_revision_reports.py)
  compares a previously captured cutoff with a new database timestamp.
  A backward step can move the cutoff into the future. The same error
  can arise from other window or configuration predicates. The original
  `report_window_invalid` error alone cannot distinguish them.
- The [learning progress migration](../../database/migrations/versions/0011_learning_progress.py)
  compares update and completion timestamps with initial activity and
  enrollment timestamps. The project activity and portfolio preview
  failures surfaced through the Learning transaction wrapper. The precise
  constraint is unknown.
- The GitHub completion path uses the [Operations job guard](../../database/migrations/versions/0010_durable_operations.py)
  with a time-order check and a live lease requirement. The captured
  exception is an integrity conflict. No lease expiry was observed.
- Career switching uses time-bound previews, enrollment transitions and
  idempotent commands. The outbox rollback case failed twice in earlier
  runs, at different stages, then passed in A and B. The other switch
  failed once at confirmation. Neither emitted an expiry code. The
  evidence does not establish that the outbox rollback itself is defective.

## Verification outcome and cleanup

| Scope | Selected | Passed | Failed | Skipped | Errors |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline A, targeted | 17 | 13 | 4 | 0 | 0 |
| Current B, targeted | 17 | 16 | 1 | 0 | 0 |
| Last full integration inventory, Task 005.9A.2 | 428 | 419 | 9 | 0 | 0 |
| Last full unit and engineering run, Task 005.9A.2 | 1,291 | 1,291 | 0 | 0 | 0 |

The current collection returned 1,719 identities, including 1,291
non-integration cases and 428 integration cases. The 1,179 pre-Tutor
non-integration identities retained their recorded digest. The 112
Tutor tests remain present. Alembic still has 20 revisions and one head,
`0020`. The model registry contains 52 domain tables, plus Alembic's
version table. The normalized migration digest remains
`a52ad0775956054b05ffbbdf0c16134f96b04bdf6f17592e03fdb1f0844f2d82`.

The probe and both comparisons used distinct isolated projects. Each
passed startup, role provisioning, Alembic consistency, vector, Valkey
and application readiness checks. The runner removed its containers,
network and generated state after each run. Project-specific Docker
queries confirmed zero remaining containers and networks for all three.
Both workspaces had no runner state or generated environment files.
No persistent volume or shared development project was used. The
comparison is diagnostic only. It cannot replace a complete stable
integration run. The observed clock instability blocked that run.

## Publication decision

**Post-restart update.** The [Task 005.9A.2.2 report](task-005.9A.2.2-report.md) confirms that clock reversals persisted after the user restarted Docker Desktop. The full gate remains blocked. The original diagnostic results and restart instructions below are historical.

**NO-GO.** Only documentation changed. No evidence justified a Tutor fix.
A stable full integration gate remains outstanding. A host or infrastructure
intervention is outside this checkpoint.

1. Save active work and coordinate interruption of Docker workloads.
   In Docker Desktop, open **Troubleshoot** and select **Restart Docker
   Desktop**. Use the normal restart option. Allow the WSL2 backend and
   Linux daemon to become ready. [Docker Desktop troubleshooting](https://docs.docker.com/desktop/troubleshoot-and-support/troubleshoot/)
2. Repeat the read-only clock probe against a fresh isolated project.
   Observe host UTC, monotonic time, container UTC and PostgreSQL over
   several of the previously observed roughly 31-second correction
   intervals. Require no backward wall-clock steps. If they recur, stop
   and investigate the Docker Desktop/WSL2 time source before running
   another gate.
3. Once stable, run `pnpm.cmd run test:integration` from the tutor
   workspace root, retaining all four batch reports and exact identity
   checks. Require 428 passes with zero failures, errors or skips. If a
   failure persists on a stable clock, capture its exact SQLSTATE,
   constraint and test stage before considering a domain change.

No restart, clock adjustment, global Docker change, staging or publication
was performed.
