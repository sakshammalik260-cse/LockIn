# Task 005.7A planning engine implementation report

23 December 2026. **Completed: internal synthetic planning foundation (FR-16 and the
FR-10 corrective-task component) implemented and verified under the explicit
P1-P8/A1-A8 approval and final authorization.** NFR-01/03/04/06/08.

- Contract: [architecture](../architecture/planning-engine.md).
- Approval record: [schema proposal](task-005.7A-schema-proposal.md) and the
  [decision register](../decisions/decision-register.md).
- FR-16 and FR-10 remain *partially* implemented.
- Deferred and unapproved: public endpoints, runtime grants, recurrence,
  notifications, career-switch preview, calibrated priorities, solver-based
  scheduling and production activation.

## Progress checkpoint

Branch `feature/planning-engine`, created from `d26b66cd` (= `origin/main`) under the
final authorization. The two proposal documents were carried over; their SHA-256
digests matched after the switch. Nothing has been staged, committed, pushed, merged
or switched since.

- [x] Preflight on `main`, all matching:
  - 36 models and 37 tables;
  - 14 migrations, head 0014;
  - 997 unit/engineering and 266 integration identities;
  - 17 unchanged originals.
- [x] Phase A: CI integration batching, verified by an actual isolated run *before*
      any planning code existed.
- [x] Phase B: migration 0015, models, pure scheduler and validator, service,
      workflow, identity revision function, events, and unit, engineering and
      integration tests.
- [x] Phase C: every gate executed (results below); documentation and traceability
      updated.
- Next agent: no Task 005.7A work remains. Do not begin the next task without
  instruction. Stage and commit only when the developer asks.

## Approval and clarifications recorded

- **P1-P8:** approved before the checkpoint.
- **A1-A8:** approved with the clarifications in the
  [decision register](../decisions/decision-register.md).
- **Final authorization:**
  - the branch;
  - prerequisite-priority resolution by the catalog roadmap contract. The universe is
    mandatory requirements, plus selected optional requirements, plus prerequisite
    closure; every prerequisite has an explicit requirement, else
    `enrollment_invalid`;
  - Phase A, then B, then C, without a further stop.
- **Where the proposal's text differs from the approved values, the approved values
  were implemented:**
  - 896 tasks;
  - `plan_tasks.skill_id` NOT NULL;
  - `mod()`-based grid checks;
  - four batches.

## Phase A: integration batching (measured first)

Measured before any planning code existed, on a single local machine with other CPU
work running concurrently. The 600 s per-subprocess timeout and the 15-minute job
limit were unchanged.

| Batch | Identities | pytest | Batch wall (provision, migrate, smoke, tests, cleanup) |
| --- | ---: | ---: | ---: |
| intelligence | 59 | 272.44 s | 302.1 s |
| learning | 88 | 221.90 s | 250.9 s |
| platform | 119 | 147.00 s | 175.3 s |
| **total** | **266** | | **734 s sequential** |

- The merged report confirmed "JUnit gate: 266 passed, no skips" and the merged
  identities equalled the collection. Exit 0.
- Cleanup left no `.ci-state` and no `lockin-ci` containers.
- On CI the batches run in parallel, so the critical path is the slowest batch, not
  the sum.
- With planning added, the final measured batch durations are in
  [Benchmarks](#benchmarks-actual).

Engineering coverage (`test_integration_batches.py`, 15 identities):

- the real partition is exact against the collection;
- disjoint keys;
- rejection of unassigned, duplicate, missing and empty assignments;
- rejection of duplicate nodes and uncollected required names;
- report inventory checks for missing, extra and duplicate entries;
- batch runs select only their modules;
- merged reports require every batch;
- all subprocess timeouts equal 600;
- workflow shape: the matrix equals `BATCHES`, `fail-fast: false`, a single
  15-minute limit, the batch name passed through an env var, and the aggregate job's
  name, `needs`, `always()`, `permissions: {}` and result check, with no
  `pull_request_target`.

## Phase B: implementation summary

- **Pure contracts and scheduler** (`planning/contracts.py`, `planning/scheduler.py`):
  - availability normalization;
  - commitment validation and union blocking;
  - `SchedulerConfig` (fingerprinted, synthetic-uncalibrated);
  - the 15-minute UTC slot grid with DST-contained local days;
  - Decimal priority;
  - greedy first-fit placement with prerequisite release, deterministic backlog
    reasons, corrective provenance and carry-over dispositions;
  - an **independent validator** used at candidate creation *and* at confirmation.
- **Persistence** (`planning/models.py`, migration `0015_planning`): four tables,
  invoker guards, deferred consistency triggers, no-policy RLS and zero runtime
  privileges. See the architecture for the complete contract.
- **Service and workflow** (`planning/service.py`,
  `application/workflows/planning_engine.py`):
  - the student lock plus FOR SHARE on the enrollment;
  - canonical input gathering;
  - candidate, confirm and task-status commands;
  - three idempotency classes;
  - five outbox events.
- **Identity**: `advance_availability_revision` (expected-revision CAS) is the only
  writer of `profiles.availability_revision`.

## Findings and corrections during implementation

1. **PL/pgSQL CASE inside IF.**
   - Problem: the first real PostgreSQL run of 0015 failed with "syntax error at end
     of input", because the CASE expression's `THEN` ended the IF condition early.
   - Fix: the CASE is now parenthesised.
2. **Backlog guard gap.**
   - Problem: the database guard did not validate the kinds inside
     `remaining`/`scheduled`, so a test inserting `remaining: ["nap"]` was accepted.
   - Fix: the guard now requires exactly three keys, array types, a non-empty
     `remaining`, and string elements drawn from the four task kinds.
3. **Enrollment consistency gap.**
   - Problem: enrollment pause/resume locks the enrollment row (FOR UPDATE), not the
     student row. A lifecycle change could therefore commit between a confirmation's
     gather and its COMMIT.
   - Fix: gather now takes FOR SHARE on the owned enrollment. Lock order is student
     row, then enrollment; enrollment writers take no student lock, so no cycle is
     introduced.
   - Proof: both interleavings are tested.
4. **Non-material mastery change.**
   - Observation: a concurrency test first failed because a repeated attempt on an
     already-used quiz was accepted after confirmation.
   - Analysis: such an attempt is excluded evidence. The estimate and the snapshot
     did not change, so accepting the candidate was *correct*.
   - Change: the test now uses a fresh quiz, which is a material change and is
     rejected as `inputs_changed`.
5. **SQLAlchemy 2.1 deprecation.** `Result.tuples()` raised under warnings-as-errors;
   it was replaced with explicit row unpacking.
6. **Typing.**
   - `check:api` mypy found five errors in the Phase A test file, which had only been
     run under pytest, and two in planning code.
   - All seven are fixed: typed `BATCHES`, a `_pair` helper, a typed `values`
     mapping, and a renamed backlog variable.
7. **Existing schema-state assertions.**
   - Head assertions were updated from 0014/36/37 to 0015/40/41 in 14 existing
     integration modules and 2 engineering modules, plus the graph test's exact table
     set.
   - The first full Phase C gate run failed 3 learning-batch tests (governance,
     content and roles migration cycles). Their `(37,)` tuple-form assertions had not
     been updated. Platform's campus, consent and identity modules had the same
     omission.
   - All six were corrected and the gate was rerun (result below). Intermediate
     downgrade-state counts are unchanged.
8. **Migration plan inconsistency from Task 005.6A.** The inventory table still showed
   0014 as "proposal" and omitted `revision_history`. It is corrected alongside 0015.
9. **Package marker.** `lockin_api/planning/__init__.py` was added, consistent with
   the sibling domain packages.

## Benchmarks (actual)

The figures below are from the final full-gate run (`test_planning_measured_candidate_and_confirm`
and `test_planning_storage_ceilings_exact_and_plus_one`). An earlier development run
measured 545.9/523.9/786.3 ms for the same three wall times, which shows the run-to-run
variance. These are local, single-run measurements on the same Windows workstation through
Docker, with concurrent workstation load. They are indicative only and are not
production capacity claims. The JSON measurements are written to the ignored
`reports/task0057A-benchmarks.json`.

### Planning measurements

| Measurement | Value |
| --- | --- |
| Candidate: 2-skill universe, 4 tasks (client statements include scope setup, savepoints and session settings) | 526.8 ms, 185 statements |
| Confirm with full re-gather and revalidation | 637.6 ms, 184 statements |
| Stored input snapshot | 7,426 bytes `jsonb::text` (bound 1 MiB) |
| Stored scheduler config / backlog | 391 / 2 bytes |
| Guarded INSERT of an exact 896-task plan, including deferred checks | 550.8 ms |
| 896 task rows (`pg_column_size`) | 198,912 bytes (~222 B/row) |
| 897 tasks | rejected (`counts_bounded`) |
| Pure scheduler, worst case (896 tasks, 449 skills) | 1.42 s build, 0.04 s validation |

### Final integration gate

This is the final `pnpm run test:integration` after the corrections in finding 7.
The partition was verified first: intelligence=59, learning=88, platform=119,
planning=23; total 289.

| Batch | Identities | pytest | Batch wall |
| --- | ---: | ---: | ---: |
| intelligence | 59 | 271.21 s | 299.8 s |
| learning | 88 | 218.45 s | 247.5 s |
| platform | 119 | 145.52 s | 173.7 s |
| planning | 23 | 103.74 s | 129.9 s |
| **total** | **289** | | **850.9 s sequential; slowest batch 299.8 s** |

- Each batch stays well below the 600 s per-subprocess timeout and the 15-minute job
  limit. The slowest (intelligence) uses about 50% of the 600 s timeout.
- The merged report confirmed "JUnit gate: 289 passed, no skips" and "merged 289
  identities".
- Cleanup left no `lockin-ci` containers and removed the owned state files. The
  empty, ignored `.ci-state/` directory is kept by the pre-existing cleanup design.
- The three `context_cleanup_failed` tracebacks in the log come from intentional
  authorization fault-injection tests that pass; they also appear in the Phase A log.

## Verification results

Every command was executed from the repository root on the final tree (Windows,
`pnpm.cmd`).

| Gate | Result |
| --- | --- |
| `pnpm run setup:dev` | exit 0 (frozen installs; 83 Python packages resolved, 80 checked) |
| `pnpm run check:web` | exit 0 (lint, typecheck, build; `pnpm audit`: no known vulnerabilities) |
| `pnpm run check:api` | exit 0: Ruff clean; mypy no issues in 167 files; **1075 passed, 289 deselected, no skips**; OSV 81 locked packages, 0 with advisories (advisory only) |
| `pnpm run test:integration` | exit 0: **289 passed** in four isolated batches, merged and verified, no skips; cleanup complete |
| `pnpm run check:workflows` | exit 0; ShellCheck unavailable locally (reported by the gate); actionlint checks ran |
| `pnpm run check:secrets` | exit 0 (current tree and 64 history commits) |
| `git diff --check` and an untracked-file whitespace scan | clean |
| `docker compose config --quiet` | exit 0 (no configuration printed) |
| `python -m scripts.verify_specifications` | exit 0 (573 local links, 0 credential-pattern hits) |

**Failures and retries, reported in full:**

- **First Phase C integration run:** exit 1 with 3 failures in the learning batch
  (finding 7). The run stopped before the platform and planning batches. It was
  rerun after the correction and passed as shown.
- **First `check:api` run:** exit 1 (mypy, finding 6).
- **Second `check:api` run:** exit 1 on the planning static-fence test, which
  matched the word "vector" in the downgrade comment. The check now matches
  executable `DROP EXTENSION` instead.
- Both `check:api` failures were fixed and the gate was rerun to exit 0.
- No test was skipped, removed or weakened to obtain a pass.

### Identity preservation

- Main (`d26b66cd`) was exported with `git archive` and collected with the same
  configuration as the branch.
- All **997** baseline unit/engineering identities and all **266** baseline
  PostgreSQL identities are present on the branch. New identities: 35 `test_planning.py`, 15
  `test_integration_batches.py`, 28 `test_planning_foundation.py` and 23
  `test_planning_integration.py`, for 1075/289 in total.
- Two pre-existing tests, `test_content_page_cursors` and `test_role_page_cursors`,
  use random `uuid4` parameter IDs that change on every collection. Those identities
  are compared by test function.
- Migrations 0001-0014 are byte-identical to `d26b66cd`.
- The 17 original specifications are unchanged.
- End state: 40 models, 41 tables, 15 linear revisions, single head 0015.

## Remaining risks and limitations

- **Synthetic, uncalibrated policy.** The priority weights, durations and caps are
  synthetic. The greedy scheduler makes no optimality claim and can leave feasible
  work in the backlog.
- **Consistency boundary.** Catalog writers do not take the student lock. A plan
  reflects content as of its confirm-time reads, and learning re-checks eligibility
  at consumption.
- **Idempotency expiry.**
  - After 24 h, an availability replay meets the CAS
    (`availability_revision_conflict`).
  - After 24 h, a commitment-create replay inserts a new row. This is documented and
    tested.
  - Candidates stay durable through their plan row.
- **Retention.** Plan history grows without bound; no archival exists (A8).
- **Commitment deletion** is a hard delete; plans retain snapshots.
- **Statement counts.** About 185 client statements per candidate are dominated by
  scope, savepoint and session-setting overhead shared with the other domains. They
  are not optimised in this task.
- **Branch protection.** The aggregate check keeps the required-check name
  "Infrastructure integration". The per-batch check names are new; the repository
  owner should confirm the required checks on `main` and `develop` after the first
  remote run. No remote setting was changed, and remote workflow success is not
  claimed.
- **Tooling.** ShellCheck is unavailable locally; the workflow gate reports this.
  Dependency audits are advisory.

## Complete changed-file inventory

New:

- `apps/api/src/lockin_api/planning/{__init__,contracts,scheduler,models,service}.py`
- `apps/api/src/lockin_api/application/workflows/planning_engine.py`
- `database/migrations/versions/0015_planning.py`
- `apps/api/tests/test_planning.py`, `apps/api/tests/test_planning_integration.py`
- `tests/engineering/test_integration_batches.py`, `tests/engineering/test_planning_foundation.py`
- `docs/architecture/planning-engine.md`, `docs/engineering/task-005.7A-schema-proposal.md`,
  `docs/engineering/task-005.7A-report.md`

Modified:

- `scripts/integration.py` (batching, partition, merge, 289 required identities)
- `.github/workflows/integration.yml` (matrix plus aggregate)
- `apps/api/src/lockin_api/db/models.py` (registration)
- `apps/api/src/lockin_api/identity/service.py` (availability revision CAS)
- `apps/api/src/lockin_api/operations/contracts.py` (five planning events)
- Head-state assertions in 14 existing integration modules (`test_assessment`,
  `test_authorization`, `test_campus`, `test_consent`, `test_content`, `test_governance`,
  `test_graph` table set, `test_identity`, `test_integration`, `test_mastery`,
  `test_operations`, `test_revision`, `test_roles`, `test_student_learning`)
- `tests/engineering/test_mastery_foundation.py`, `tests/engineering/test_revision_foundation.py`
- `database/schemas/domain-ownership.{csv,json,md}`
- `docs/README.md`, `docs/decisions/decision-register.md`, `docs/engineering/ci-cd.md`,
  `docs/engineering/domain-migration-plan.{md,json}`, `docs/engineering/task-005-breakdown.md`,
  `docs/specifications/TRACEABILITY.csv` (FR-16, FR-10)
