# Task 005.8C GitHub integration engine

The developer approved [G1-G7](task-005.8C-proposal.md) with full G2 and
no automatic mapping. [0020_github_integration](../../database/migrations/versions/0020_github_integration.py)
follows 0019. Four Integrations tables bring the inventory to 52 models,
53 tables including Alembic and 20 linear revisions. The single head is
0020. The [architecture](../architecture/github-integration.md) documents
the original evidence, workflow boundaries, limits and production deferrals.

## Implementation

| Decision | Delivered |
| --- | --- |
| G1 | One synthetic GitHub subject per student and global subject uniqueness through revocation. Exact active consent binding, mutable login, explicit reauthorization and terminal disconnect. |
| G2 | Original integrations and repository_links plus approved github_commands and github_activities. Permanent command receipts, one unfinished sync per connection, guarded terminal history, NO ACTION references and access fences. |
| G3 | Explicit selection, public default, private opt-in and separate access denial. Stable repository identity and exact commit author, committer and pull request submitter attribution. Monotone observations and merge state. |
| G4 | Typed deterministic fixture pages, three attempts, bounded retry hints, claim commit gate, fenced bulk reconciliation, atomic successful checkpoint and terminal recovery. |
| G5 | Projects-owned immutable private snapshots and separate Career factual preview. Sharing denied, exact access and revision rechecks, frozen resume generation and exports preserved. |
| G6 | Language labels remain descriptive. No mapping or scoring. Evidence, estimates, assessed attainment, evidence coverage, verified target coverage and weekly scoring retain their existing inputs. |
| G7 | One scoped job and seven typed events. Existing Operations handles idempotency, leases and outbox. No consumer or production worker. |

The [workflow](../../apps/api/src/lockin_api/application/workflows/github.py)
uses caller-controlled transactions. The [fixture adapter](../../apps/api/src/lockin_api/integrations/provider.py)
validates the complete input before reconciliation. A separate transaction
handles failures, retry or cancellation. The [portfolio workflow](../../apps/api/src/lockin_api/application/workflows/github_portfolio.py)
composes the owner services. Existing records and eligibility are read
under the student lock. The Operations job is authoritative for lease state.

## Preflight

The original review began with a clean tree on `feature/github-integration` at `51e6e9de`.
`git merge-base --is-ancestor da4df0ad HEAD` returned 0. The 005.8B implementation
is the merged branch parent. The original PRD and SDD were inspected as document
XML, alongside the original SQL, database guide, AI/ML design, reference Python,
OpenAPI and API guide. Reference material was read as data. The review used the
root instructions, canonical index, decision register, traceability, ownership,
migration inventory, task breakdown, existing architectures, 005.8B proposal
and report, owner services, guards and tests.

| Baseline | Observed |
| --- | --- |
| ORM and Alembic | 48 registered models, 48 metadata tables, 49 including `alembic_version`. Nineteen linear revisions with single head `0019`. |
| Proposed successor | `0020_external_integrations`, down revision `0019`, planned physical parent `0004`. Only `integrations` and `repository_links`, both owned by Integrations. |
| Sources and requirements | 17 originals matched the SHA-256 manifest. 30 FRs, nine NFRs and 77 supplemental rows total 116. All requirement IDs and original statements preserved. |
| Test collection | 1,171 unit and engineering identities, 401 integration identities, 1,572 total. Intelligence 59, learning 112, platform 153, planning 77. |

The original SQL requires a non-null secret reference and only enforces
student/provider and connection/repository uniqueness. There is no stable
external account key, consent pin, contribution ledger, freshness conflict
rule, sync checkpoint or permanent command receipt. The source API list cursor
does not establish synchronization progress. FR-20 mandates opt-in and
separation of metadata from verified work. FR-23 and FR-27 do not authorize
a new source type. Existing Projects guards and frozen ResumeBody v1 cannot
represent the requested attribution safely. The consent purpose exists but
processing authority, job registration and lifecycle events required approval.

### Discrepancies and corrections

- Git reports no historical migration or source changes against `da4df0ad`.
  Raw comparison found pre-existing CRLF in local `0001_vector_prerequisite.py`
  versus LF in the Git blob. Its bytes match after newline normalization.
  The local file was preserved. The other 18 migrations and all 17 originals
  matched exactly.
- The migration inventory summary called 0019 a proposal and its machine entry
  listed section limits and eight events as pending. The final P10 decision,
  code and [005.8B report](task-005.8B-report.md) confirm implementation.
  Both inventory summaries now reflect that decision.
- Twelve pre-existing, unrelated ownership findings differ between CSV and JSON.
  All 61 table names and owners agree. The two 0020 findings agree across all
  registry formats. A CSV check caught an unquoted comma in the new repository
  finding. Quoting the field restored the original column count and parity.

## Acceptance coverage

The implementation updates the ownership registry, extension inventory,
migration plan, decisions, task breakdown, navigation and FR-20/23/27
traceability. The [platform tests](../../apps/api/tests/test_github_integration.py)
cover the connection, selection, worker and recovery contract. The
[learning tests](../../apps/api/tests/test_github_portfolio_integration.py)
cover cross-owner isolation, private snapshots and previews.
[Unit tests](../../apps/api/tests/test_github.py) exercise the adapter and
[engineering checks](../../tests/engineering/test_github_foundation.py)
protect the migration chain, ownership, job catalogue and previous cases.

### Acceptance matrix

| Requested journeys | Required assertions |
| --- | --- |
| 1–5 | No connection, absent grant, synthetic link, login change and concurrent competing ownership. Verify unique stable subject, exact grant binding and denied cross-owner disclosure. |
| 6–9 | Explicit selection, sync, rename, fork and private metadata. Verify access, visibility changes, opt-in, stable key and no automatic publication. |
| 10–13 | Separate author and committer, missing attribution, submitted unmerged and explicitly merged requests. Reject name/email inference, state contradiction and false merge claims. |
| 14–19 | Repeat records and pages, interrupted windows, stale responses, rate limits, retryable and permanent errors. Verify no duplicate effects, stale lease rejection and no false checkpoint advance. |
| 20–23 | Withdrawal, regrant, suspension, disconnection, historical artifact and factual preview. Race projection against changing sources. Verify no stale eligibility, public exposure or finalized resume rewrite. |
| 24–28 | Unknown mastery and unchanged readiness, maximum inputs and overflow, cross-student isolation, failed writes and rollback. Verify no orphaned receipt or event. |

The PostgreSQL suite also exercises concurrency, stale commands, recovery,
event-write rollback, no-policy RLS, runtime privilege fences and the
0020 to 0019 to 0020 migration cycle in disposable fixtures.

## Baseline verification before approval

Commands ran from the repository root. The default pnpm shim lacked Corepack's
`pnpm.js`. The user-local `pnpm.cmd` supplied the pinned 10.34.9. The first
frozen setup stopped at a noninteractive modules purge prompt. Pointing pnpm
at the existing store resolved the mismatch without purging modules. The
process-local environment prepended the user npm directory to PATH, set
`npm_config_store_dir` to the existing user-local pnpm store and used
`UV_CACHE_DIR=reports/task004-uv-cache`. Node 26.13.0, Python 3.12.16 and
uv 0.13.6 matched the pins. The sandbox denied WSL and the Docker Desktop
executable. The permitted direct Docker CLI check returned Linux. The integration
run used its existing bin directory on the process PATH.

| Command | Result |
| --- | --- |
| `pnpm.cmd run setup:dev` | Passed frozen install and locked sync, 80 packages checked. A pnpm update metadata request failed, with no effect on the locked setup. |
| `pnpm.cmd run check:web` | Lint, type generation, typing and production build passed. The first advisory query hit EACCES. The complete retry with network access passed with no known vulnerabilities reported. |
| `pnpm.cmd run check:api` | First run had 1,155 passes and 16 scanner fixture setup errors from WinError 10013. Network-enabled retry passed lock/sync, Ruff, formatting, mypy (209 sources), 1,171 tests, JUnit, dependency inspection and OSV (81 locked packages, zero reported advisories). A further run after the registry edits passed in full. |
| `pnpm.cmd run check:workflows` | First actionlint download hit WinError 10013. Retry passed checksum verification and YAML/expression checks. ShellCheck unavailable. |
| `docker info --format '{{.OSType}}'` | Linux. |
| `docker compose config --quiet` | Passed. |
| `docker compose -f compose.yaml -f compose.ci.yaml config --quiet` | Passed. |

Advisory checks reflect the queried databases. These are local runs. The
integration harness uses fresh isolated CI projects and temporary storage.
The direct local pytest integration mode was not used.

The separate collection command was
`.venv\Scripts\python.exe -m pytest -c apps/api/pyproject.toml apps/api/tests tests/engineering -m "not integration" -W error --collect-only -q -p no:cacheprovider`.
The first ad hoc comparison split parameter values containing slashes and
dropped class names. Preserving complete parametrized IDs and class names
matched all 1,171 unique JUnit identities exactly. The integration harness
checks each batch and the merged inventory independently.

The learning batch measured the existing portfolio and resume services on
isolated PostgreSQL 17.12 with vector 0.8.7. Artifact creation took 92.21 ms
(45 queries), listing 22.26 ms and resume generation 125.75 ms (60 queries).
The maximum-section resume took 146.77 ms (60 queries, 29,378 bytes).
These are single local synthetic baseline observations. They cover no GitHub
calls or GitHub lock duration. The platform suite exercised deliberate
sanitation failures in pool tests and passed those assertions.

### Pre-implementation baseline gates

`pnpm.cmd run test:integration` passed on one unchanged implementation.
All four projects verified PostgreSQL, pgvector, Valkey and readiness.
The learning suite exercised the existing 0019 downgrade to 0018 and
re-upgrade. Each project removed its containers and network. A final check
found no CI state or generated environment file. The harness matched exact
batch and merged JUnit identities. A second inventory check confirmed all
1,572 identities across both suites with zero failures, errors or skips.

| Integration batch | Passed | pytest seconds | Wall seconds |
| --- | ---: | ---: | ---: |
| Intelligence | 59 | 310.10 | 358.0 |
| Learning | 112 | 443.21 | 478.7 |
| Platform | 153 | 208.18 | 241.7 |
| Planning | 77 | 265.71 | 295.3 |

`pnpm.cmd run check:secrets` passed with the existing full-history scanner.
`.venv\Scripts\python.exe -m scripts.verify_specifications` passed original
hashes, archive integrity, 61 tables, 103 operations, 110 schemas,
116 traceability rows and documentation links, with zero credential hits.
`git diff --check` and a separate whitespace check of new files passed.
`git diff --exit-code da4df0ad -- database/migrations/versions docs/specifications/original apps scripts tests`
confirmed the implementation and test baseline. At that checkpoint the working tree contained
only the review documents and inventory updates.

## Implementation diagnostics

- The initial metadata boundary fixture exceeded 2,000 characters before
  reaching 16 KiB. Mixed-width Unicode now reaches the exact byte limit.
- The first isolated migration exposed a PL/pgSQL CASE parsing error. The retry
  ceiling expression is parenthesized. The test helper now passes the result
  without an extra owner parameter and flushes deferred checks before restoring
  the expiry fixture guard.
- PostgreSQL rejected a repetition count of 512. The DDL now checks byte
  length independently from the ASCII alphabet. Attempt timestamps include
  the UTC suffix and date separators. The connection revision advances before
  flushing the observation. The reauthorization read avoids premature autoflush.
- The portfolio assertion now checks the empty items and cursor pair. An
  all-commit update exposed an untyped NULL timestamp in a bulk VALUES list.
  Explicit column casts corrected it. The suite verifies 1,000 updated rows.
- Ruff and mypy identified import ordering, optional field narrowing, typed
  fixture construction and legacy provenance boundaries. These were corrected
  without excluding any existing test. The old inventory assertions now
  target head 0020, and earlier required-name hashes still verify their slices.
- Targeted runs used the existing harness with a temporary in-process batch
  of the two GitHub modules. The harness created and cleaned up fresh CI
  projects. The final targeted run passed 27 PostgreSQL identities. The
  normal four-batch command remains authoritative for the final result.
- The first full backend run passed 1,178 tests and failed the prior Projects
  import check. Its allowlist now admits only the three integration projection
  symbols in projects/github.py. The original dependency graph already allowed
  this edge. The full rerun passed all 1,179 tests.
- The first full integration run stopped after 58 intelligence passes and a
  persistence conflict in test_mastery_concurrent_atomic_grading_retries.
  The database exception was normalized by the learning scope. The harness
  cleaned up. The full run was repeated without concurrent unit execution.
  No lock limits, assertions or existing mastery code were changed.
- The next run passed intelligence and learning, then stopped on
  test_graph_integrity_and_atomicity. Its exact table comparison still
  enumerated the 49-table baseline. The comparison now includes all four
  approved tables, retaining exact equality. The harness cleaned up and
  the entire four-batch run was repeated against that final test inventory.

## Implementation verification

The approved run retained the previously reviewed toolchain. A pre-edit
inventory in ignored reports captured all 1,572 test identities and 37 raw
file hashes. Those hashes cover migrations 0001-0019, the original 17
artifacts and scripts/secret_scan.py. All 37 matched after implementation.
The four integration inventories preserved every previous identity in its
existing batch. The 12 unrelated ownership findings were left alone.

| Command | Result |
| --- | --- |
| `pnpm.cmd run setup:dev` | Frozen lockfile and locked environment passed. |
| `pnpm.cmd run check:web` | Lint, typing, build and advisory query passed. Zero known vulnerabilities reported. |
| `pnpm.cmd run check:api` | Lock/sync, Ruff, formatting, mypy (223 sources), 1,179 tests, JUnit and 80 compatible installed packages passed. OSV checked 81 packages, zero findings. |
| `pnpm.cmd run check:workflows` | actionlint passed. ShellCheck unavailable. |
| `docker info --format '{{.OSType}}'` | Linux. |
| `docker compose config --quiet` | Passed. |
| `docker compose -f compose.yaml -f compose.ci.yaml config --quiet` | Passed. |
| `.venv\Scripts\python.exe -m scripts.integration verify-partition` | 59 intelligence, 118 learning, 174 platform, 77 planning. |
| `.venv\Scripts\python.exe -m pytest -c apps/api/pyproject.toml apps/api/tests/test_github.py -W error -p no:cacheprovider -q --tb=short` | Six adapter tests passed. |

## PostgreSQL measurements

The final isolated learning and platform suites used PostgreSQL 17.12 and
pgvector 0.8.7 on the local Linux Docker daemon. These are individual
synthetic observations, without a production network or concurrency load.
SQL counts are client cursor executions, including savepoints and timeout
management. They exclude internal trigger statements. Database wall time
includes application-side work and outer transaction completion. Student
lock time starts when the first student lock query returns and ends after
the outer transaction finishes. For combined start and claim measurements
the interval includes both transactions and the gap between them.

| Operation | SQL calls | Wall ms | Student lock interval ms |
| --- | ---: | ---: | ---: |
| Connect | 62 | 121.20 | 99.45 |
| Reauthorize | 63 | 127.94 | 103.73 |
| Select repository | 64 | 110.04 | 89.92 |
| Initial start and claim | 103 | 179.89 | 161.08 |
| Initial reconciliation, one repository and one commit | 68 | 123.94 | 103.87 |
| Duplicate reconciliation, repeated commit | 65 | 132.20 | 107.16 |
| Incremental start and claim | 132 | 248.73 | 229.40 |
| Incremental reconciliation, 1,000 new commits | 66 | 820.94 | 800.72 |
| Update 1,000 newer observations | 66 | 456.23 | 434.93 |
| Repository listing, one result | 30 | 89.44 | 62.34 |
| Contribution listing, 100 results | 30 | 87.43 | 50.43 |
| Terminal receipt reconciliation | 41 | 86.30 | 63.92 |
| Private portfolio snapshot | 114 | 266.37 | 247.35 |
| Factual preview, three selected artifacts | 82 | 147.82 | 133.89 |
| Factual preview, 64 selected artifacts | 82 | 210.57 | 195.61 |

The 1,000-item operation took 1,112.27 ms from start through final commit,
including fixture construction. Retrieving the ten serialized pages took
10.15 ms and validating the preloaded data took 9.56 ms. The two 1,000-item
cases used the same SQL count. Bulk writes and batched source reads avoid
per-record queries. Preview SQL count stayed constant across three and 64
artifacts. The run did not measure 1,000 distinct repositories, a full
2.5 MiB database write, concurrent maximum loads or external network latency.
The adapter tests exercise the byte ceilings independently.

## Final results and publication readiness

**Ready for review and publication of the internal synthetic milestone.**
All 1,572 original identities were preserved. The 35 additions comprise
six unit tests, two engineering checks and 27 PostgreSQL cases. Final
verified inventory is **1,607 passed, zero failures, errors or skips**
across the accepted reports. No staging, commit, push or deployment was
performed.

The final `pnpm.cmd run test:integration` invocation passed the first
three batches. During planning the tool connection timed out. The test
process continued, but test_switch_data_science_to_full_stack took
1,399.55 seconds and returned preview_expired. The original 77-case
planning run ended with 76 passes. The isolated project cleaned up.
`pnpm.cmd run test:integration --batch planning` reran the entire batch
in a fresh project with the same code, tests and expiry policy. The
retry passed all 77 cases. No changes to the implementation or tests
occurred between these accepted batches.

| Batch | Passed | New | pytest seconds |
| --- | ---: | ---: | ---: |
| Intelligence | 59 | 0 | 254.11 |
| Learning | 118 | 6 | 369.22 |
| Platform | 174 | 21 | 236.85 |
| Planning retry | 77 | 0 | 247.10 |
| Integration total | 428 | 27 | |
| Unit and engineering | 1,179 | 8 | |

The merge used the repository's normal exact inventory and no-skip gates
from the root.

```powershell
.venv\Scripts\python.exe -c "from scripts.integration import merge_reports, plan_batches; merge_reports(plan_batches(None))"
.venv\Scripts\python.exe -m scripts.verify_specifications
git diff --check
git diff --exit-code da4df0ad -- database/migrations/versions docs/specifications/original scripts/secret_scan.py
pnpm.cmd run check:secrets
```

The merged JUnit report matched all 428 collected keys. Each batch used
temporary storage, verified PostgreSQL, pgvector, Valkey and application
readiness, and removed its containers and network. The final cleanup check
found no CI state or generated environment. Migration 0020 downgraded to
0019 and upgraded again with vector preserved. Specification integrity,
traceability, full-history secret scanning and whitespace checks passed.
The repository retains all 17 originals, 30 FRs, nine NFRs and 116 rows.
The existing scanner remains byte-identical. ShellCheck was unavailable.

GitHub remains fixture-only. Terminal disconnection reserves the subject
for this milestone. Production reconnect, retention and erasure require
separate review. Credentials, live synchronization, public portfolio sharing,
GitHub resume persistence, skill mapping and production access remain
deferred. The preview is descriptive and cannot create mastery evidence or
raise readiness. Overall readiness remains unavailable.
