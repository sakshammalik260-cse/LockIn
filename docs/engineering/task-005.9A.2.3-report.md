# Task 005.9A.2.3 · WSL2 clock stability verification

**NO-GO for publication.** After the user fully stopped Docker Desktop,
shut down WSL2 and restarted Docker Desktop, PostgreSQL still recorded
10 backward steps over five minutes. The largest was 528.678 ms.
The stop condition applied before test execution. Local troubleshooting
ended at this checkpoint.

## Scope and methodology

On 2 January 2027, the existing Tutor worktree on `feature/ai-tutor-engine`
was at `6111f9fb178b040354753d5ba34aca1edd19d41c`. The
[implementation report](task-005.9A.2-report.md),
[baseline comparison](task-005.9A.2.1-report.md) and
[Docker restart checkpoint](task-005.9A.2.2-report.md) establish the
prior evidence. The Linux Docker daemon reported Docker Desktop on
kernel `6.18.58.1-microsoft-standard-WSL2`.

The [isolated runner](../../scripts/integration.py) created one new project
using the pinned images, generated credentials, loopback ports and temporary
storage. Provisioning, Alembic consistency, PostgreSQL 17.12, pgvector 0.8.7,
Valkey and application readiness passed. The diagnostic workload replaced
test execution for this process only. The runner's setup and cleanup were
unchanged. Existing LockIn and Ararat containers were outside the probe.

The read-only `lockin_app` session used UTC. Each SQL sample captured
`clock_timestamp()`, `statement_timestamp()`, `transaction_timestamp()`
and a second `clock_timestamp()`. The observer started a new transaction
every 50 queries. Windows UTC readings bracketed the queries and container
`date -u` calls. Python's `perf_counter` supplied monotonic elapsed time.
Sampling used the previous 100 ms SQL cadence and 400 ms container cadence
plus query and command overhead. No host settings were changed.

## Clock measurements

The probe lasted **301.112 seconds** including observer shutdown.
There were 3,127 observation cycles, comprising 2,746 SQL samples and
381 independent container samples. The table counts each cycle once per
clock. Each SQL sample included two wall-clock readings. The first reading
was used for consecutive-sample comparisons.

| Clock | Samples | Backward steps | Maximum reversal |
| --- | ---: | ---: | ---: |
| Windows UTC at SQL sample start | 2,746 | 0 | 0 ms |
| Windows monotonic clock | 2,746 | 0 | 0 ms |
| PostgreSQL wall clock | 2,746 | 10 | 528.678 ms |
| PostgreSQL statement timestamp | 2,746 | 10 | 528.676 ms |
| Container UTC | 381 | 0 | 0 ms |

The transaction timestamp remained fixed within each of 55 transaction
blocks. None of the 2,746 same-statement wall-clock pairs reversed. The
reversals occurred between separate statements. The first occurred while
Windows UTC advanced from `16:36:32.740324` to `16:36:32.858075` and
monotonic time advanced 117.710 ms. PostgreSQL moved from
`16:36:32.714004` back to `16:36:32.212961`.

| Host UTC at the later sample | PostgreSQL backward step |
| --- | ---: |
| 16:36:32.858075 | 501.043 ms |
| 16:37:04.389012 | 491.436 ms |
| 16:37:36.094900 | 518.683 ms |
| 16:38:07.645556 | 514.957 ms |
| 16:38:39.259575 | 522.506 ms |
| 16:39:10.917610 | 507.836 ms |
| 16:39:42.574763 | 520.262 ms |
| 16:40:14.188857 | 522.920 ms |
| 16:40:45.832743 | 528.678 ms |
| 16:41:17.356069 | 508.614 ms |

The nine intervals averaged 31.61 seconds. Across the first and last SQL
observations, Windows UTC advanced 301.072821 s and monotonic time advanced
301.072851 s. PostgreSQL advanced 300.725829 s, **346.992 ms less than
Windows UTC**. The database-to-host offset at the start of each query
changed from −279.562 ms to −626.554 ms. The observed offset bounds,
including query latency, spanned −647.436 to +5.579 ms.

Container UTC advanced 298.994786 s over 299.360532 s of monotonic time,
a net lag of 365.746 ms. The smallest positive container step was
0.617 ms. The independent container series sampled less frequently than
the SQL observer. Its zero observed reversals cannot rule out shorter
backward steps between samples.

The 48 resource samples peaked at 22.64% CPU and 1.17% memory.
The final memory sample was 84.41 MiB of 7.395 GiB. The cgroup recorded
zero memory pressure events, OOM events and CPU throttles. No observer
errors were recorded.

| Probe | Duration | PostgreSQL reversals | Largest reversal | Container reversals |
| --- | ---: | ---: | ---: | ---: |
| 005.9A.2.1, before restart | 75.646 s | 3 | 1,430.890 ms | 3 |
| 005.9A.2.2, Docker Desktop restart | 75.170 s | 3 | 1,165.735 ms | 2 |
| 005.9A.2.3, full WSL2 shutdown and restart | 301.112 s | 10 | 528.678 ms | 0 |

The smaller reversal size still violates the stability requirement.
The prior baseline comparison linked some failed cases to timestamp-order
constraints near reversals. This probe reproduces the clock instability
without determining the cause of every historical test failure.

## Preserved baseline and execution status

The live isolated database reported **53 base tables** in `lockin`,
including Alembic, with head **0020**. The registry and shared metadata
contained 52 domain models and tables. The 20-revision chain and migration
digest matched the previous checkpoint. All 17 original artifacts matched
their SHA-256 manifest. All seven Mentor modules and the T1–T10 approvals
in the [decision register](../decisions/decision-register.md) were present.

Collection matched all **1,719 distinct identities** against the prior
JUnit inventories. The unit and engineering collection included 112 Tutor
cases. The integration partition preserved intelligence 59, learning 118,
platform 174 and planning 77. No test was executed or marked skipped
during this checkpoint.

| Scope | Collected | Executed | Passed | Failed | Errors | Skipped |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Current unit and engineering | 1,291 | 0 | 0 | 0 | 0 | 0 |
| Current PostgreSQL integration | 428 | 0 | 0 | 0 | 0 | 0 |
| Historical unit and engineering, 005.9A.2 | 1,291 | 1,291 | 1,291 | 0 | 0 | 0 |
| Historical integration, 005.9A.2 | 428 | 428 | 419 | 9 | 0 | 0 |

The stop condition prevented the full suites and remaining quality gates.
The historical `test_projects_j9_enrollment_limit` and
`test_projects_concurrency_matrix` cases remain unresolved. They passed
both targeted comparisons in 005.9A.2.1. Recurrence was not assessed here.

## Cleanup and Linux CI recommendation

The only isolated project was `lockin-ci-7e602e99807f46f1ad561079f4bbabf6`.
The runner removed its containers, network and generated state. Project-filtered
Docker queries confirmed zero remaining containers and networks. No runner
state file or generated environment files remained. No integration project
started. The sole workspace addition is this report.

**NO-GO.** Stop local troubleshooting. With separate publication approval,
use a non-merged feature branch containing the exact reviewed Tutor changes.
The existing [Infrastructure CI](../../.github/workflows/integration.yml)
runs the four isolated batches on GitHub-hosted Ubuntu 24.04 and requires
all four to pass. Use a pull request targeting `develop` or `main` to
trigger the existing workflows. A feature-branch push alone does not match
their push filters. Keep the branch unmerged during review.

Check the [backend](../../.github/workflows/backend.yml),
[frontend](../../.github/workflows/frontend.yml) and
[security](../../.github/workflows/security.yml) results for the same
revision. Compare the uploaded JUnit identities with the preserved
inventory and inspect any recurring failures before reconsidering
publication. Require all mandatory checks and all 1,719 tests to pass
with zero failures, errors or skips. No branch was staged, committed,
pushed or merged, and no remote workflow was started.
