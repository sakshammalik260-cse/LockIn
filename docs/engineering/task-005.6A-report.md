# Task 005.6A revision engine implementation report

23 December 2026. **Completed: internal synthetic revision/reporting foundation
implemented and verified under explicit R1-R6 approval.** FR-14/15;
NFR-01/03/06/08. Contract: [architecture](../architecture/revision-engine.md);
approval record: [schema proposal](task-005.6A-schema-proposal.md) and the
[decision register](../decisions/decision-register.md). FR-14 and FR-15 remain
*partially* implemented: repeated-recall outcomes, retention modelling, full
performance scoring, adaptive planning, public APIs and production activation are
deferred and unapproved.

## Handover progress checkpoint

Agent handover from OpenAI Codex (usage limit) to Claude Code on 23 December 2026.
No `CODEX_HANDOVER.md` existed. State was reconstructed from this report, the
working tree and the Codex session log. Branch `feature/revision-engine`, HEAD
`e7c064a6`; nothing staged, committed, pushed or switched.

- [x] R1-R6 approved by the developer (continuation brief items 1-21).
- [x] The Codex implementation (migration 0014, models, contracts, service, workflow,
      unit/engineering/integration tests) was treated as unverified and reviewed
      independently against items 1-21.
- [x] Corrections and regression tests below; all gates executed (results below).
- [x] Documentation and traceability updated after verification.
- Next agent: no Task 005.6A work remains. Do not begin the next task without
  instruction. Stage/commit only when the developer asks.

## Approval and clarifications recorded

R1 three Intelligence tables in 0014 (revision_history approved as a deviation);
R2 revision-doubling-v1, configuration schema 1; R3 accepted independent fresh
singleton evidence only; R4 early/late/historical/reschedule semantics; R5 factual
live queues, unavailable retention, read-only roadmap; R6 immutable factual weekly
reports with null score/model_id. Implementation clarifications (brief items 2-19)
are realised as documented in the architecture: deferred projection/history
consistency, permanent per-student command namespaces, trusted database clocks,
explicit midnight policy, as_of semantics, batched resources, exact ceilings.

## Corrections made during takeover

1. **Report resource lookup bound.** Missing-resource checks now run in batches of
   100 skills. Each batch keeps the existing 512-candidate availability ceiling.
   Previously a single call covered up to 1,000 skills, so a valid report with more
   than 512 fresh resource rows failed. Codex's maximum test only passed because
   every item was already used. The test now publishes 600 real fresh resources
   and asserts exactly 400 missing skills.
2. **Breakdown size measure.** The 1 MiB check now measures PostgreSQL `jsonb::text`
   bytes, the same measure the stored CHECK uses. Previously it measured compact
   JSON, so a near-limit report could pass the typed check and fail as an untyped
   conflict. Python and stored byte counts are asserted equal on real reports.
3. **Plan-stable guards (performance).** The history guard's evidence-eligibility
   join was planned from the student's attempts under stale statistics, scanning
   every attempt on each transition. 1,000 guarded initializations took 43.0 s, or
   1.0 s after `ANALYZE`; the experiment and EXPLAIN were run in isolated probes.
   The guards now do primary-key point lookups with the same predicates
   (`IS NOT TRUE`, so NULLs still reject); measured 1.70 s.
4. **Latent full-suite failures.** Earlier suites had been updated for head 0014 but
   not for their exact table inventories, and Codex never ran the full suite. Ten
   migration-cycle/fence assertions now expect 37 tables at head (36 domain tables +
   `alembic_version`), and the graph test's exact set includes the three tables.
5. **Strengthened and added tests**, with no assertion weakened and no test skipped:
   - the deferred failure is asserted at COMMIT, and repairing by non-chained
     history is refused;
   - an `as_of` that differs only in serialization is deduplicated, while a semantic
     `as_of` change creates a new revision;
   - a report whose transition history alone exceeds the limit is rejected;
   - a full 10-page keyset walk over 1,000 schedules;
   - a combined report with 1,000 transitions and 1,000 schedules;
   - exact and +1 CHECK ceilings (8 KiB state and configuration, 1 MiB breakdown);
   - concurrent distinct initialize and report commands;
   - the database guard alone, with assisted, practice, foreign and time-mismatched
     evidence;
   - statement-class breakdowns and fixed-overhead baselines in benchmarks.

   Three new required identities; the exact inventory minimum rises 263 -> 266.

## Final schema, formulas and contracts

See the [architecture](../architecture/revision-engine.md) for the full contract.
Summary:
- **Tables:** `revision_states` (PK user/skill), `revision_history` (append-only,
  UNIQUE user/skill/revision and user/command, evidence consumed once) and
  `weekly_reports` (append-only, UNIQUE user/week/revision and user/command, score
  and model_id NULL).
- **Model state:** 36 models, 14 linear migrations, single head 0014.
- **Formulas:** `interval' = min(interval*2, 30)` if correct, else `1`;
  `due_at' = actual_review_at + interval'*86400 s`; initialization uses interval 1
  and zero counters.
- **History contract:** INSERT-only history, predecessor chaining, server-recomputed
  results, and deferred projection/history equality at COMMIT.
- **Eligibility limitation:** no repeated recall of the same item. A future
  revision-specific outcome contract must separate mastery eligibility, recall
  eligibility, repeated activity and verified revision outcomes; it is not approved.
- **Temporal rules:** early is `early_review` and stays permanently ineligible; the
  exact due instant is eligible; late reviews have no penalty; historical and future
  observations are rejected; reschedules are separate transitions, can enable
  same-day advancement, and must fall strictly after the trusted command time.
- **Reporting:** local Monday half-open windows; earliest valid midnight, with a
  nonexistent midnight rejected; schedule state reconstructed at as_of from
  history; a changed as_of alone is a new semantic input.
- **Concurrency:** student lock first, then operations key, lock-free source reads,
  model share lock, schedule, history and outbox. Verified as a consistent extension
  of the existing workflows, with no lock inversion.

## Synthetic journeys

These are persisted PostgreSQL journeys for Python programming, data structures and
algorithms, Java programming, full-stack web development, and mathematics/machine
learning. Each one initializes from accepted independent evidence, reaches the due
opportunity through a trusted-clock reschedule, records a fresh correct review
(interval 1 -> 2, one review) and reconstructs the state from history. The pure
journeys in `test_revision.py` run 11 reviews per subject against the hand-written
interval sequence 2, 4, 8, 16, 30, 30, 30, 1, 1, 2, 4 (9 successful, 2 unsuccessful).
A separate rational-arithmetic reference checks every interval from 1 to 30. These
are synthetic implementation tests only; they make
no claim about human retention or educational effectiveness.

## Benchmarks (actual, final full-gate run)

Final full-gate run (attempt 4). Windows 11 host, Docker Linux engine 29.10.1, PostgreSQL 17.12 with vector 0.8.7 in
the isolated CI project (2-GiB tmpfs). Times are single-run wall clock, including
the synthetic student scope. *Total* counts every client statement. *Operation* is
statements issued by revision, Operations-domain and source functions; the rest is
fixed scope setup and reused guard wrappers (savepoints, timeout set/restore,
isolation checks, account lock, authorization/consent re-validation).
Attribution was taken by a one-off tracing run that recorded SQL text and the
issuing frame, with no bound values. The empty scope baseline is 46 statements; a
one-read owner command is 67.

| Measurement | Workload | ms | Total | Operation |
| --- | --- | ---: | ---: | ---: |
| initialize_one | 1 | 287.3 | 136 | 16 |
| review_one | 1 | 285.3 | 136 | 16 |
| review_at_history_limit | revision 1000 | 275.8 | 136 | 16 |
| pure_10000_reviews | 10,000 pure | 106.3 | 0 | 0 |
| reconstruct_one / reconstruct_1000 | 1 / 1,000 | 120.3 / 289.2 | 58 / 59 | 2 / 3 |
| history_page_100 | 100 | 172.1 | 57 | 1 |
| queue_mastery_one / _100 | 1 / 100 | 235.8 / 419.3 | 106 / 106 | 10 / 10 |
| mastery_batch_100 | 100 skills | 141.6 | 59 | 3 |
| report_one_transition | 1 | 495.0 | 137 | 17 |
| report_1000_transitions | 1,000 | 598.0 | 138 | 18 |
| report_1000_schedules | 1,000 + 600 fresh | 1,361.9 | 272 | 62 (10 batches) |
| report_1000_transitions_1000_schedules | both ceilings | 1,693.2 | 273 | not traced |
| seed_1000_guarded_initializations | 1,000 rows | 1,699.5 | 20 | 20 fixture INSERT...SELECT (guards run in the database) |

Statement counts stay constant from 1 to 1,000 inputs (no N+1). Report resource
lookups scale with ceil(skills/100). The guard work inside the database is included
in wall time but not in client counts.

**Stored breakdown sizes:**

| Report | Bytes |
| --- | ---: |
| 1,000 transitions | 402,262 |
| 1,000 schedules | 585,777 |
| 1,000 transitions + 1,000 schedules + 400 missing skills | 984,778 |

**Measured headroom.** The largest measured report, 984,778 bytes, leaves 63,798
bytes (about 6.1%) under the 1,048,576-byte (1 MiB) `jsonb::text` ceiling. Its
schedules were all freshly initialized: no review timestamp, zero counters and
revision 1.

**Model-derived estimates.** These figures are *not measured*. They come from a
scratch model that builds synthetic breakdowns and sizes them with the production
`breakdown_bytes` function. The model reproduces the measured combined report to
within 10 bytes.

| Scenario (estimated, both 1,000-row ceilings, 1,000 missing skills) | Bytes | Against 1 MiB |
| --- | ---: | ---: |
| Fresh schedules, as measured, plus 600 more missing skills | about 1,008,788 | about 39,800 under (3.8%) |
| Mature student: revision 100, 99 reviews (50/49) per skill, review timestamps set, UTC | about 1,043,788 | about 4,800 under (0.46%) |
| Large schema-permitted shape: revision 1,000, 999 reviews (500/499), review timestamps set, reschedule history at revision 1,000, 32-character IANA timezone | about 1,051,817 | **about 3,241 over** |

The last row is a workload the schema constraints permit. It shows the ceiling can
be exceeded. The model is not an exhaustive search, so this figure is not proven to
be the theoretical maximum.

**Limitation.** The two independent 1,000-row input ceilings (`report_limit`) do
*not* guarantee that the serialized breakdown fits the 1 MiB ceiling. When it does
not, the service raises the typed `report_size_limit` error before the insert, and
nothing is stored or truncated. The database CHECK remains the backstop. The unit
test `test_revision_report_breakdown_ceiling_exact_and_plus_one` covers this
rejection at the exact limit and at +1. No real-data integration test reaches it.
The earlier statement of a worst case of about 1,009,778 bytes with 3.7% headroom
was wrong: it assumed fresh schedules and is withdrawn.

## Verification results

| Check | Actual result |
| --- | --- |
| `pnpm run setup:dev` | Passed; pnpm 10.34.9 frozen lockfile, uv locked sync; no dependency changes |
| `pnpm run check:web` | Passed (22s): lint, route types/TypeScript, production build; audit: no known vulnerabilities |
| `pnpm run check:api` | Passed on the final tree (80s): Ruff check/format (157 files), mypy 156 files, **997 passed, 0 skips** in 72.22s, `-W error`, JUnit validated; 80 packages compatible; OSV 81 locked packages, 0 with advisories |
| `pnpm run test:integration` | Passed on attempt 3 (552.18s) and again on the final tree, attempt 4: **266 passed, 0 skips/failures** in 546.55s of pytest test execution, about 576s wall-clock for the whole gate command; exact 266-identity inventory accepted; owned containers/network/state removed |
| `pnpm run check:workflows` | Passed (actionlint YAML/expressions); ShellCheck unavailable, reported by the gate |
| `pnpm run check:secrets` | Passed: 435 current and 713 historical text inputs across 61 commits, no findings |
| Specification/doc validator | Passed after final docs: 17 originals, 61 source tables, 103 operations, 110 schemas, 116 traceability rows, 542 local links, 0 credential hits |
| `docker compose config --quiet` / `git diff --check` | Passed / passed; all 12 untracked files UTF-8, LF, no trailing whitespace (79 trailing spaces inside 0014's DDL string were stripped, followed by full `check:api` and integration reruns) |
| Preservation | Migrations 0001-0013 byte hashes equal preflight and HEAD; 17 originals unchanged; all 899 unit/engineering and 233 PostgreSQL baseline identities present (997 / 266 now) |
| Final state | 36 registered models = 36 metadata tables; 37 `lockin` tables at head (36 + alembic_version); 14 linear revisions, single head 0014 |

Initial failures, retries and environment notes:
- **Integration attempt 1:** failed with `TimeoutExpired` against the runner's
  unchanged 600-second per-command ceiling; fixed by correction 3.
- **Integration attempt 2:** 11 failed and 255 passed; fixed by correction 4.
- **Integration attempt 3:** passed. Attempt 4 reran the gate after the whitespace-only strip of 0014 and passed.
- **Re-run of `check:api`:** mypy failed on a stale incremental cache in four
  untouched files. `--no-incremental` passed. The ignored, generated `.mypy_cache`
  was cleared and the unmodified gate passed.
- **Sandbox temp folder:** pytest's default temp folder was not writable in the
  sandbox; the gates' own `--basetemp` was unaffected.
- **Probes:** focused development runs used a scratch wrapper around the runner's
  `isolated()` path (same isolation and cleanup); they are not gates.
- No resource ceiling, dependency, permission fence or assertion was relaxed.

## Remaining risks

- **Integration runtime margin.** On the final run, attempt 4, pytest reported
  546.55 s of test execution, and the whole gate command took about 576 s
  wall-clock. The fixed 600 s timeout applies to each runner subprocess, and the
  pytest subprocess also includes collection and startup. The margin is therefore
  between about 53 s (546.55 s) and about 24 s (576 s); plan against the
  conservative 24 s (about 4%). The suite exceeded the timeout before correction 3, and run
  times varied by up to about 40% between runs. A slower runner could time out.
  Raising the ceiling or splitting the run needs approval.
- **Report size ceiling is not implied by the input ceilings (future engineering
  debt).** Measured headroom is 63,798 bytes (about 6.1%) for fresh schedules. The
  estimates leave about 0.46% for a mature student and exceed the ceiling by about
  3,241 bytes (about 1,051,817 bytes) for a large schema-permitted shape. Such
  reports are rejected with the typed `report_size_limit` error rather than stored.
  This is not completed functionality. A fix (compact encoding, paging, or
  reconciled ceilings) needs approval. Any added per-input field needs size review.
- **Weeks starting at a nonexistent local midnight** (for example DST gaps at
  00:00) are rejected rather than reported; a future policy is needed.
- **Repeated recall is unsupported.** This blocks realistic spaced repetition until
  a revision-specific outcome contract is approved.
- **Queue pages are live**, and queue `as_of` is a projection instant, not a
  captured fact.
- **Guard SQL plan stability** relies on primary-key lookups; other legacy guards
  were not audited (out of scope).

## Complete changed-file inventory

New (untracked):
- Migration: `database/migrations/versions/0014_revision_reports.py`.
- Source: `intelligence/revision_contracts.py`, `revision_models.py`,
  `revision_service.py` and `application/workflows/revision_engine.py`.
- Tests: `apps/api/tests/revision_fixtures.py`, `test_revision.py`,
  `test_revision_integration.py` and `tests/engineering/test_revision_foundation.py`.
- Docs: `docs/architecture/revision-engine.md`, this report and the schema proposal.

Modified:
- Source: `db/models.py` (registration) and `operations/contracts.py` (two events).
- Integration test expectations for the approved head and table count:
  `test_{assessment,authorization,campus,consent,content,governance,graph,identity,integration,mastery,operations,roles,student_learning}_integration.py`.
- Engineering gate: `tests/engineering/test_mastery_foundation.py` (36 models) and
  `scripts/integration.py` (exact 266 inventory).
- Registries and documentation: the ownership registries (`.csv`, `.json`, `.md`),
  `approved-extensions.json`, `domain-map.json`, the migration plan (`.json`, `.md`),
  the decision register, `TRACEABILITY.csv` and `docs/README.md`.

Generated, ignored reports: `reports/task0056A-benchmarks.json`, `unit.xml` and
`integration.xml`. No staging, commit, push, merge or branch change was performed.

## Historical checkpoint (22 December 2026, before approval)

Preflight started clean at HEAD `e7c064a6`, with 33 models, head 0013, and 899/233
baseline identities, all gates passing. The source schedule was only a mutable
last-state projection: it could not retain immutable review inputs, results,
configuration or commands, or support CAS. Reports lacked frozen local-window and
input contracts. Task sections 2/14 therefore required stopping for R1-R6 approval,
which the developer granted on 23 December 2026.
