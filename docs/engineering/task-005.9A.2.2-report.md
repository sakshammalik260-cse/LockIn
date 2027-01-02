# Task 005.9A.2.2 · Final integration verification

**NO-GO for publication.** After the user restarted Docker Desktop,
PostgreSQL's wall clock moved backward three times and container UTC
moved backward twice. The Windows host and monotonic clocks advanced
throughout the probe. The requested stop condition applied before test
execution. No application, test, migration or infrastructure configuration
changed.

## Post-restart evidence

2 January 2027, UTC. The existing `feature/ai-tutor-engine` worktree at
`6111f9fb178b040354753d5ba34aca1edd19d41c` retained the uncommitted
Tutor implementation. The [implementation report](task-005.9A.2-report.md)
and [prior diagnostic report](task-005.9A.2.1-report.md) supply the
historical comparison.

The Docker daemon reported Linux on Docker Desktop with the
`6.18.58.1-microsoft-standard-WSL2` kernel. The repository's
[isolated runner](../../scripts/integration.py) checked pinned images,
loopback binds and temporary storage. Provisioning, Alembic consistency,
PostgreSQL 17.12, pgvector 0.8.7, Valkey and readiness checks passed.
The probe used a read-only UTC session as `lockin_app`, an independent
container `date -u` observer and host UTC readings bracketing each query.
Python `perf_counter` measured elapsed time. The observer recorded two
wall-clock readings per SQL statement and began a new transaction every
50 observations.

The first diagnostic collected samples but my additional inventory query
tried to read `alembic_version` as `lockin_app`. PostgreSQL correctly
denied that query before the summary printed. I repeated the measurement
in a new isolated project and used a separate read-only `lockin_migrator`
connection for the inventory check. No permissions changed. The first
project's measurements are excluded because the summary was unavailable.

| Clock | Samples | Backward steps | Smallest consecutive change |
| --- | ---: | ---: | ---: |
| Windows UTC | 695 | 0 | +0.101567 s |
| PostgreSQL `clock_timestamp()` | 695 | 3 | −1.165735 s |
| PostgreSQL `statement_timestamp()` | 695 | 3 | −1.165737 s |
| PostgreSQL `transaction_timestamp()` | 14 blocks | 0 changes within a block | Fixed per transaction |
| Container UTC | 95 | 2 | −0.609062 s |

The completed probe took 75.170 s including observer shutdown. Between
the first and last SQL samples, monotonic elapsed time was 75.043096 s,
Windows UTC advanced 75.043181 s and PostgreSQL advanced 74.311852 s.
The largest PostgreSQL reversal occurred between consecutive statements.

| Observation | Before UTC | After UTC | Monotonic elapsed |
| --- | --- | --- | ---: |
| Windows during first SQL reversal | 16:20:09.380522 | 16:20:09.484752 | 0.104221 s |
| PostgreSQL wall clock | 16:20:10.004705 | 16:20:08.838970 | 0.104221 s |
| Container during its first reversal | 16:20:40.860450 | 16:20:40.251388 | 0.673428 s |

The transaction timestamp held at `16:19:57.130124` through sample 49
and changed to `16:20:02.677249` at sample 50, as expected. No pair of
readings within one statement reversed. Independent container readings
confirm the wall-clock problem outside PostgreSQL's transaction semantics.
The probe confirms instability after restart. It does not identify the
underlying host or WSL2 time synchronization mechanism.

Twelve container resource samples peaked at 14.72% CPU and 1.12%
memory. The cgroup recorded zero memory pressure, OOM events or CPU
throttles. No evidence of resource exhaustion appeared in this probe.

## Inventory and test results

The current collection contained **1,719 distinct identities**. The 1,291
unit and engineering node IDs matched the previous JUnit inventory,
including all 112 Tutor cases. The 428 integration IDs matched the
previous batch reports exactly, including parameterized cases. The
repository's partition and required-name checks verified intelligence 59,
learning 118, platform 174 and planning 77. The recorded SHA-256 for the
integration identity set remains
`06a6c9255eaceff6138e848833d7de356dde56cbed51454117560631a4a2b27a`.

| Scope | Inventory | Executed | Passed | Failed | Skipped | Errors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Current checkpoint, unit and engineering | 1,291 | 0 | 0 | 0 | 0 | 0 |
| Current checkpoint, PostgreSQL | 428 | 0 | 0 | 0 | 0 | 0 |
| Historical unit and engineering gate, 005.9A.2 | 1,291 | 1,291 | 1,291 | 0 | 0 | 0 |
| Historical integration gate, 005.9A.2 | 428 | 428 | 419 | 9 | 0 | 0 |

Collection is separate from execution. The explicit stop on a clock
reversal prevented the full integration and unit runs and remaining
execution gates. No tests were marked skipped. The two unresolved
historical cases remain `test_projects_j9_enrollment_limit` and
`test_projects_concurrency_matrix`. Neither was exercised during this
checkpoint, so recurrence could not be assessed.

The live isolated database returned Alembic head **0020** and **53**
base tables in `lockin`, including `alembic_version`. The registry and
shared metadata each contained **52** domain models or tables. Alembic
reported 20 linear revisions and a single head. The normalized migration
digest matched the prior report.

## Cleanup and publication decision

The two temporary projects were `lockin-ci-c606ffbd3c7d4692b90c7ec890179201`
and `lockin-ci-2418c882f6f84c9e87fcae44216c7118`. Project-filtered Docker
checks found zero remaining containers and networks for each. The runner
state and generated environment files were gone. No integration project
was started. The existing test reports were preserved.

**NO-GO.** Investigate the Docker Desktop/WSL2 clock source before
another integration run. A normal Docker Desktop restart did not
resolve the reversals. Repeat the read-only probe after the infrastructure
is stable. Only then run the full 428-case gate, the 1,291-case backend
suite and the applicable quality checks. If either unresolved case
recurs, retain the failing stage and database diagnostics. Publication
requires all mandatory gates to pass.
