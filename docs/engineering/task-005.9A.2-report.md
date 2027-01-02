# Task 005.9A.2 · AI Tutor internal intelligence engine

2 January 2027 · `feature/ai-tutor-engine` · base `6111f9fb`

Implemented the internal synthetic text workflow for FR-11. The
[architecture](../architecture/ai-tutor-engine.md) describes the implemented
in-memory path and the distinct future database design. The
[proposal](task-005.9A-proposal.md) contains the source mapping and acceptance
matrix. The [decision register](../decisions/decision-register.md) records
the developer's approvals.

## Approved decisions and implementation evidence

| Decision | Result | Remaining boundary |
| --- | --- | --- |
| T1 | Preserved the sequence 0021 Career, 0022 Community, 0023 Mentor, 0024 Retrieval. | Head 0020. No DDL. |
| T2 | Approved future design for `conversations`, `messages`, `mentor_requests`. Current equivalents are immutable value objects and in-memory records. | Revalidate schema and obtain implementation approval before migration. |
| T3 | Exact per-turn selection, owner isolation, consent and freshness checks on synthetic projections. Unknown, excluded, pending and observed skill states stay distinct. | Owner services, authentication, production processing, retention, export and erasure. |
| T4 | `lesson-match-v1` with NFKC, case folding, whole terms, exact weight ranking, section ordering, scoped handles and versioned citation provenance. | Real Catalog eligibility and licensed corpus integration. |
| T5 | Scripted Python, stacks, algebra, circuits, code, misconceptions, Socratic questions, practice, roadmap and revision examples. Three levels and three successful hint steps. | Real teaching quality and assessment-linked help. |
| T6 | Process-local creation, admission, history, pagination, claims, retries, cancellation, closure and permanent replay within a repository instance. | Persistent lock order, transactional recovery and multi-process concurrency. |
| T7 | Bounded attempts, request and token facts, deduplicated acknowledgements and absent costs. | Provider pricing, settlement, budgets and persistent accounting. |
| T8 | Design direction only. | Public contracts, SSE, authentication, delivery controls and accessibility tests. |
| T9 | Future interfaces retained. | Separate review for voice, research, transcripts, visualizers and interviews. |
| T10 | Synthetic test suite, reproducible benchmark and evaluation case structure. | Reviewed dataset, human ratings, live trial and promotion. |

## Baseline and scope

The initial worktree contained the two untracked Task 005.9A.1 documents.
The tutor branch and commit matched the request. Separate worktree metadata
identified the unfinished GitHub work. All source and test access stayed in
this checkout. The original 0020 implementation is the synthetic integration
described in the [previous report](task-005.8C-report.md).

| Inventory | Verification |
| --- | --- |
| 52 models and 53 tables including Alembic | Checked 52 mapped exports and shared metadata tables, 52 domain table declarations and the version table. |
| 20 migrations, one head 0020 | Checked Alembic's root, each parent and the head. The normalized migration SHA-256 is `a52ad0775956054b05ffbbdf0c16134f96b04bdf6f17592e03fdb1f0844f2d82`. |
| 1,179 prior non-integration identities | Compared sorted pytest node IDs after normalizing path separators, excluding only new Mentor tests from the comparison. SHA-256 `9ff1f1f4c398eb9027150895a33ec7be5eab04f4366452dbaf102c368723da36`. |
| 428 integration identities | Checked the exact disjoint batch union and required names. SHA-256 `06a6c9255eaceff6138e848833d7de356dde56cbed51454117560631a4a2b27a`. |
| 1,607 previously passing | Historical result from Task 005.8C. The new execution is reported separately below. |
| 17 original artifacts, 30 FRs, nine NFRs and 116 traceability entries | Original SHA-256 manifest, archive and specification checks. FR-11 evidence updated. FR-12 remains planned and FR-17 retains partial Catalog coverage. |

## Changed files

- [Mentor package](../../apps/api/src/lockin_api/mentor/) adds `__init__.py`,
  `contracts.py`, `context.py`, `retrieval.py`, `provider.py`, `usage.py`
  and `engine.py`.
- [Fixtures](../../apps/api/tests/mentor_fixtures.py),
  [contract tests](../../apps/api/tests/test_mentor_contracts.py),
  [engine tests](../../apps/api/tests/test_mentor_engine.py),
  [engineering guards](../../tests/engineering/test_mentor_foundation.py)
  and [benchmark](../../apps/api/tests/benchmark_mentor.py).
- [Architecture](../architecture/ai-tutor-engine.md),
  [proposal](task-005.9A-proposal.md), [decision register](../decisions/decision-register.md),
  [breakdown](task-005-breakdown.md), [traceability](../specifications/TRACEABILITY.csv)
  and this report.

## Contract coverage and limitations

The engine accepts a trusted synthetic actor and an immutable snapshot
callback. A snapshot is responsible for validated owner facts, including
skill membership and review eligibility. The context assembler selects only
the requested enrollment, skills, objectives, progress, due items, plan
tasks and successful message pairs. The provider receives reduced teaching
facts and opaque handles. The synthetic prior is excluded. Active grant
bindings are rechecked across dispatch, retry, finalization and delivery.

The repository retains up to 128 threads, 512 turns, 1,024 messages, 1,024
command keys and 1,536 generation attempts. Exact replay is available
within one process until access is withdrawn or the thread is closed.
Capacity rejection preserves earlier records. The lock serializes in-memory
state changes. An uncooperative provider can block the calling thread even
after cancellation. The signal and deadline fence late results. Unknown
dispatch outcomes have no automatic retry. There is no durable recovery,
background timeout worker or process restart guarantee.

Tests cover duplicate and competing turns, forced late completion, retry
limits, stale grants and projections, source withdrawal, malformed responses,
cross-thread history, multibyte limits, usage conflicts and unchanged owner
projections. The engineering guard checks that Mentor imports only the
approved contracts and no database, execution, network or owner mutation
interfaces. This establishes a synthetic read-only boundary. A future
database-backed workflow must verify authoritative rows before and after
each operation in isolated transactions.

The scripted provider answers a finite set of authored examples. Unrecognized
questions return a typed failure. The lesson ranker trusts the fixture's
eligibility facts. Its citation checks establish reference integrity, while
factual support and teaching quality still require human evaluation.

## Verification

The non-integration backend gate passed. It included locked environment
checks, Ruff, formatting, mypy on 235 sources, warnings-as-errors pytest,
JUnit validation, installed dependency compatibility and the OSV advisory
check. All 1,291 tests passed with zero skips in 111.06 seconds. This includes
1,179 preserved identities plus 112 new Mentor tests. The 428 integration
identities were deselected by that gate and run separately. The JUnit gate
confirmed the exact count. All 80 installed packages were compatible. OSV
reported zero advisories for 81 locked registry packages at check time.

The repository's pinned Actionlint passed YAML and expression checks.
ShellCheck was unavailable. The specification verifier passed. The pinned
secret gate checked 539 current text inputs and 1,092 history inputs across
86 commits. It passed with the existing exclusions. `git diff --check`
passed, and new files were checked separately for trailing whitespace and
LF endings. No frontend or dependency changes required a web build or
installation.

### Isolated PostgreSQL integration

The per-user Docker Desktop CLI reported a Linux daemon. The runner validated
the fresh UUID project, pinned images, loopback bindings and temporary storage
before startup. PostgreSQL 17.12, pgvector 0.8.7, Valkey and application
readiness passed. Each batch used independent temporary infrastructure.
The initial aggregate command stopped after the intelligence failure.
The remaining batches were run individually through the same runner.

| Batch | Identities | First pass count | First failures | Pytest seconds |
| --- | ---: | ---: | ---: | ---: |
| Intelligence | 59 | 56 | 3 | 249.66 |
| Learning | 118 | 116 | 2 | 438.11 |
| Platform | 174 | 172 | 2 | 265.35 |
| Planning | 77 | 75 | 2 | 264.30 |
| Total | 428 | 419 | 9 | |

Initial failures involved existing tests. The original source files,
migrations, integration tests and quality gates stayed intact.

- Intelligence reported `integrity_conflict` in
  `test_mastery_outer_transaction_rollback_and_standalone_backfill`
  and `test_mastery_exact_resource_bound_and_measured_workloads`.
  The data structures and algorithms case in
  `test_revision_five_persisted_subject_journeys` returned `early_review`
  after the fixture had waited for the database due instant.
- Learning reported `integrity_conflict` in
  `test_assessment_synthetic_five_domains_and_feedback_mastery_handoff`
  and `test_projects_j9_enrollment_limit`.
- Platform reported `integrity_conflict` during job completion in
  `test_github_reauthorization_and_selection_reset`.
  `test_curriculum_comparison_serializes_with_mastery_and_revision`
  received an error marker in a concurrent result.

- Planning reported `integrity_conflict` during assessment setup in
  `test_planning_migration_cycle_preserves_revision_and_operations` and
  during preview creation in `test_switch_rollback[outbox]`.

During platform execution, 12 consecutive daemon time samples showed one
backward step. The measured daemon offset crossed from at least 0.722 s
ahead of the host to at least 0.458 s behind it between consecutive probes.
The database uses wall-clock ordering checks. This observation may explain
time-sensitive failures, but the sanitized integrity errors do not identify
each underlying constraint. The task made no host or daemon clock changes.

### Fresh isolated retries

Each affected batch was rerun in a new project without editing test code,
migrations or timing policy. A retry is a separate full run. Passing
cases from different runs cannot be combined to manufacture a passing batch.

| Batch | Passed | Failed | Pytest seconds |
| --- | ---: | ---: | ---: |
| Intelligence | 55 | 4 | 243.11 |
| Learning | 115 | 3 | 416.45 |
| Platform | 174 | 0 | 263.55 |
| Planning | 75 | 2 | 290.32 |
| Total | 419 | 9 | |

The three first-run intelligence failures passed on retry. Four different
cases failed on the second run. `test_mastery_concurrent_stable_item_first_committer_wins`,
`test_mastery_five_subject_persisted_synthetic_journeys` and the full-stack
web development case of `test_revision_five_persisted_subject_journeys`
reported `integrity_conflict`. The revision schedule/report bounds case
reported `report_window_invalid`. The intelligence retry failed.

The two first-run learning failures passed on retry. Three different cases
failed. The project case in `test_learning_standalone_all_content_kinds` and
`test_github_portfolio_preview_limit` reported `integrity_conflict`.
`test_projects_concurrency_matrix` received an error result where it expected
success. The learning retry failed.

The platform retry passed all 174 cases with no failures, errors or skips.
Its exact inventory and JUnit gates passed.

The planning retry passed the migration-cycle case. The outbox rollback
case failed again, and `test_switch_software_to_ai_ml` also failed. Both
reported `integrity_conflict` in the existing Learning transaction boundary.

**Integration gate failed.** The latest four reports cover the exact expected
428 identities with 419 passes, nine failures, zero errors and zero skips.
No successful merged report was produced. All eight isolated projects
reported owned container and network cleanup. A project-filtered Docker
check found zero remaining containers and networks. The runner state file
and generated environment files were absent after the last run. The tests
exercise the existing database-backed domains. Mentor adds no integration
test identity or database dependency.

## Synthetic performance · FR-11 and NFR-05

Run `python -m apps.api.tests.benchmark_mentor` from the repository root
with the workspace Python 3.12.16 environment. The Windows 11 AMD64 host
reported 12 logical CPUs. The run used the in-memory engine and fixture-v1. Each scenario used a new repository,
five warm-up turns and 100 timed turns. The worker pool scheduled one
turn per student per wave. Near-limit context used eight skills, 16
prerequisite references, five due items, five plan tasks and six prior
pairs totaling 16,026 UTF-8 bytes. Empty context used no personal selection.
The candidate count represents the eligible fixture pool before ranking.

Each measured turn included one deliberately competing submission while the
thread was busy and one exact replay after completion. Across 36 scenarios,
3,600 turns succeeded, 3,600 competing turns were rejected as expected and
3,600 duplicates replayed. There were zero unexpected errors. Each successful
turn had one usage claim. The benchmark measured admission plus generation
and finalization, excluding the actual simulated wait and separate times for
the competitor and duplicate. Processing includes lock contention, fixture
construction and scheduling. The wait used a 5 ms target and measured actual
elapsed time. Windows scheduling can extend that wait.

The table gives median, nearest-rank p95 and maximum in milliseconds per
100-turn scenario. The final two columns give p95 for the duplicate and
competing submissions. A dash denotes a zero-delay run.

| Students | Context | Candidates | Target delay ms | Processing ms | Actual wait ms | Replay p95 ms | Busy p95 ms |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Empty | 0 | 0 | 1.436 / 2.022 / 2.396 | — | 0.36 | 0.193 |
| 1 | Empty | 1 | 0 | 2.346 / 3.225 / 3.785 | — | 0.597 | 0.239 |
| 1 | Empty | 128 | 0 | 8.805 / 12.625 / 17.703 | — | 3.757 | 0.263 |
| 1 | Near | 0 | 0 | 6.48 / 7.642 / 8.843 | — | 2.325 | 0.282 |
| 1 | Near | 1 | 0 | 7.047 / 10.128 / 11.347 | — | 2.585 | 0.304 |
| 1 | Near | 128 | 0 | 15.668 / 17.229 / 61.532 | — | 5.285 | 0.311 |
| 5 | Empty | 0 | 0 | 1.173 / 1.931 / 3.088 | — | 0.402 | 0.258 |
| 5 | Empty | 1 | 0 | 2.008 / 3.676 / 6.255 | — | 0.876 | 0.614 |
| 5 | Empty | 128 | 0 | 15.587 / 28.768 / 38.39 | — | 10.828 | 7.419 |
| 5 | Near | 0 | 0 | 16.615 / 23.385 / 25.758 | — | 10.198 | 7.79 |
| 5 | Near | 1 | 0 | 17.673 / 27.107 / 29.912 | — | 9.899 | 9.419 |
| 5 | Near | 128 | 0 | 47.752 / 76.694 / 115.002 | — | 25.628 | 20.738 |
| 20 | Empty | 0 | 0 | 1.75 / 27.09 / 32.916 | — | 6.199 | 9.222 |
| 20 | Empty | 1 | 0 | 16.816 / 54.01 / 79.596 | — | 22.001 | 21.069 |
| 20 | Empty | 128 | 0 | 86.622 / 146.166 / 168.879 | — | 72.166 | 47.414 |
| 20 | Near | 0 | 0 | 68.122 / 99.145 / 121.094 | — | 29.358 | 34.772 |
| 20 | Near | 1 | 0 | 70.156 / 110.172 / 123.893 | — | 43.042 | 38.127 |
| 20 | Near | 128 | 0 | 153.338 / 245.232 / 283.711 | — | 86.466 | 72.112 |
| 1 | Empty | 0 | 5 | 2.034 / 3.416 / 3.909 | 12.489 / 13.819 / 19.955 | 0.674 | 0.22 |
| 1 | Empty | 1 | 5 | 2.74 / 4.039 / 6.763 | 11.668 / 12.693 / 19.327 | 0.754 | 0.293 |
| 1 | Empty | 128 | 5 | 12.647 / 30.419 / 87.873 | 16.111 / 22.113 / 31.884 | 8.119 | 0.302 |
| 1 | Near | 0 | 5 | 6.853 / 8.865 / 11.59 | 7.205 / 19.716 / 20.971 | 2.422 | 0.299 |
| 1 | Near | 1 | 5 | 7.578 / 12.211 / 51.796 | 7.644 / 19.801 / 20.05 | 2.744 | 0.375 |
| 1 | Near | 128 | 5 | 16.628 / 20.219 / 39.557 | 9.297 / 18.465 / 19.69 | 6.003 | 0.32 |
| 5 | Empty | 0 | 5 | 1.623 / 2.57 / 3.112 | 10.425 / 19.808 / 22.54 | 0.358 | 0.16 |
| 5 | Empty | 1 | 5 | 2.145 / 3.336 / 4.515 | 12.325 / 21.916 / 26.345 | 0.597 | 0.175 |
| 5 | Empty | 128 | 5 | 8.994 / 18.629 / 22.257 | 18.125 / 32.052 / 39.69 | 8.563 | 5.47 |
| 5 | Near | 0 | 5 | 10.613 / 17.071 / 25.037 | 16.709 / 24.502 / 27.649 | 3.125 | 8.213 |
| 5 | Near | 1 | 5 | 14.175 / 60.551 / 94.833 | 16.838 / 28.259 / 35.445 | 6.308 | 9.111 |
| 5 | Near | 128 | 5 | 38.267 / 57.497 / 90.943 | 14.699 / 24.954 / 42.093 | 23.586 | 20.421 |
| 20 | Empty | 0 | 5 | 1.383 / 2.054 / 2.222 | 16.526 / 24.273 / 26.892 | 0.377 | 0.139 |
| 20 | Empty | 1 | 5 | 1.831 / 2.42 / 4.321 | 18.7 / 28.598 / 32.934 | 0.439 | 0.149 |
| 20 | Empty | 128 | 5 | 44.481 / 102.279 / 132.584 | 16.077 / 45.9 / 76.659 | 38.15 | 34.806 |
| 20 | Near | 0 | 5 | 53.702 / 79.466 / 104.604 | 13.602 / 20.828 / 22.107 | 31.609 | 38.395 |
| 20 | Near | 1 | 5 | 62.49 / 91.152 / 104.289 | 13.349 / 20.998 / 21.634 | 39.728 | 43.928 |
| 20 | Near | 128 | 5 | 156.291 / 218.477 / 297.491 | 14.971 / 22.67 / 24.156 | 74.743 | 80.547 |

At 20 students and 128 candidates with near-limit context, the no-delay
processing p95 was 245.232 ms. The single repository lock serializes
admission and revalidation. These numbers cover a local fixture workload.
Public latency, network behavior, database contention and teaching quality
require separate measurements.

## Future owner integration and activation

1. Identity must provide an authenticated actor, purpose policy and the
   current grant binding. Review access to history separately from reuse
   in a prompt. Decide handling of code retention, withdrawal, deletion,
   export, backup restoration and vendor artifacts.
2. Career and Catalog must resolve the exact active enrollment, role, graph
   and skill universe. Catalog must expose approved lesson sections and
   source rights under a bounded read contract. Check live eligibility at
   handoff and delivery, including retirement and replacement. The fixture
   ranker cannot prove publication or license status.
3. Learning must provide selected lesson activity. Intelligence must expose
   evidence-conditioned summaries and current due items. Planning must
   return selected active tasks with version and owner checks. Review
   scope and isolation for these reads. Keep assessment, scoring and
   learning mutations outside Mentor.
4. Revalidate T2 against the current inventory after 0022. Resolve
   combined lock order, permanent replay, recovery of abandoned claims,
   RLS, runtime role permissions and deletion sequencing. Test fresh
   upgrade, disposable rollback, CAS, races and authoritative invariants.
5. Approve a provider and model version, data terms, tokenizer, redaction,
   per-student and global caps, pricing, reservation and reconciliation.
   The append-only Operations ledger and BKT-only model registry require
   explicit integration decisions before live usage. Evaluate the reviewed
   held-out cases and adversarial set using the
   [evaluation specification](task-005.9A-proposal.md). Real-model
   evaluation has not been performed.
6. Review the public contract, status and cancellation endpoints,
   streaming policy, source delivery, accessibility and quota behavior
   before activation. Keep voice, research, visualizers, transcripts and
   interviews under separate approvals.
