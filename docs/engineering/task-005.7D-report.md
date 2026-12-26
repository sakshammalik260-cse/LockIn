# Task 005.7D career readiness

26 December 2026. FR-19. **Implemented. Overall career readiness remains unavailable.** See the
[architecture](../architecture/career-readiness.md) and the
[scoring approval](task-005.7D-scoring-proposal.md).

## Result

- A student's observed mastery can be evaluated against one exact career role version, or the
  pinned roadmap of one enrollment.
- The result gives each skill's outcome, gap, unmet prerequisites and next actions, plus
  separate mandatory and optional coverage.
- Three metrics cover mandatory skills: attainment on assessed skills (the unchanged source
  formula), evidence coverage and verified target coverage.
- **Assessed attainment is not overall career readiness.** A student who meets 3 of 10 equal
  targets, with 7 unknown, gets 100% attainment, 30% evidence coverage, 30% verified target
  coverage and no overall readiness value.
- No table, column, migration, dependency, endpoint, grant or limit was added or changed.

## Baseline

`feature/career-readiness` at 04640e45, clean. Task 005.7C (7415baaa) is an ancestor. Every
expected count matched.

| Item | Before | After |
| --- | ---: | ---: |
| Models, tables, migrations, head | 43, 44, 17, 0017 | Unchanged |
| Unit and engineering tests | 1,092 | 1,137 |
| Integration tests | 355 | 377 |
| All tests | 1,447 | 1,514 |
| Original artifacts; traceability rows | 17; 116 | Unchanged |

The work had two phases. The first, before scoring approval, ended at 1,115 and 375 tests. Exact
collections show no test removed from the starting commit or from that first phase. The raw SHA-256 of migrations 0001-0016 is still
ffc1f2e419c10820547dd9e74e0de66cdc20fbbcff72751f1bbb555c972015d9, and 0017 has no Git change.

**Discrepancies found**

- The task breakdown had no 005.7D entry and listed readiness fixtures under 005.6. Tasks
  005.5D and 005.6A had deferred them. The assigned identifier 005.7D was used and recorded.
- Migration 0018 belongs to projects, not readiness.

## Source audit

| Question | Finding |
| --- | --- |
| Formula and thresholds | Agreed across sources but labelled proposed; approved with conditions during this task |
| Component weights | None for readiness. The 40/25/20/15 weights are for weekly reports |
| Future components | Projects, interviews, coding and GitHub are not terms in the formula |
| Persistence and history | No readiness table in the source. Results are computed live |
| Confidence | Requested by FR-19, but calibrated confidence is prohibited by 005.5D. Evidence counts are returned |
| Weekly report score | A different formula. Stays null; reports are not modified |

## Acceptance evidence

Unless marked "unit", cases run against real PostgreSQL.

| Scenario | Covered |
| --- | --- |
| Software Engineering, Data Science, AI/ML and Full-Stack | Exact role context, no evidence, attainment unavailable |
| 3 of 10 equal skills at target | 100 / 30 / 30, overall unavailable; one millionth more unknown weight withholds attainment |
| Optional skill with high mastery | Cannot supply the third mandatory skill or change any metric |
| Repeated answer to the same item | Metrics unchanged |
| Same evidence, two careers | One estimate misses a 0.8 target and meets a 0.6 target |
| Substantial and mixed mastery | Exact Decimal weights; optional success kept apart |
| All targets met, or none (unit) | Attainment calculated; overall readiness still unavailable |
| Exact boundaries (unit) | At target, 10^-18 below, observed zero, target of 1, extreme weights |
| Invalid values (unit) | Rejected without clamping |
| Unmet prerequisites, missing resources | Reported; no inferred mastery |
| Curriculum mapping, completed lesson, active plan, assisted attempt | None counts as evidence |
| Due review | Adds an action only |
| Career switch, retired role | Earlier enrollment gives the same mastery fingerprint |
| Different mastery model | Shown as pending, never mixed |
| Concurrent mastery, enrollment, switch, role retirement | Consistent result or explicit refusal |
| No side effects | Sixteen student-owned tables identical; weekly report score still null |
| Isolation | Other student refused; expired scope refused |

Historical snapshots were not tested because none exist.

### Required mathematical vectors

Expected values were worked out by hand. Most are in `test_attainment.py`.

| Required vectors | Covered by |
| --- | --- |
| 1-2 no evidence, all unknown | `all-unknown`; attainment null, coverage 0 |
| 3-4 exactly and just below 30% | `exactly-30`, `just-below-30` (3 / 10.000001), `just-above-30` |
| 5-7 three, two, and too few mandatory skills | `three-all-met`, `only-two`, `small-role` |
| 8-9 all met at 30% and 100% | `exactly-30`, `three-all-met` |
| 10-11 all below, exactly at target | `all-below`, exact boundary test (10^-18 below) |
| 12-13 mixed, unequal weights | `unequal-weights-and-half-even` |
| 14-15 optional high and unknown | `test_attainment_ignores_optional_skills` |
| 16 duplicates | Duplicate skill rejected (unit); repeated evidence (PostgreSQL) |
| 17 model priors | Unknown estimates stay null in every career (unit and PostgreSQL) |
| 18 invalid numbers | Rejected, including floats, NaN and infinity |
| 19 maximum role | 256 skills with distinct targets (unit) and PostgreSQL |
| 20 rounding and thresholds | `exact-tie-through-thirds`, hostile Decimal context, reordering |

## Verification

| Command | Result |
| --- | --- |
| `pnpm run setup:dev` | Passed |
| `pnpm run check:web` | Passed; pnpm audit reported no known vulnerabilities |
| `pnpm run check:api` | 1,137 passed, no skips; 81 locked packages, no OSV advisories |
| Integration batches | 377 passed, no skips; exact merged inventory verified |
| `pnpm run check:workflows` | Actionlint passed. **ShellCheck is not installed here** |
| `pnpm run check:secrets` | Passed on working tree and history |
| `docker compose config --quiet`, base and with CI override | Passed |
| `python -m scripts.verify_specifications` | Passed |
| `git diff --check` | Passed; new files checked separately |

**The sequential `pnpm run test:integration` command was not run.** The four batches ran at the
same time, each through the unmodified batch runner in its own copy of the tree and its own
`lockin-ci-*` project. The runner's merge check then verified the combined reports. The tested
source, migrations, scripts and integration tests match the final tree.

| Batch | Tests | Pytest seconds | Wall seconds |
| --- | ---: | ---: | ---: |
| Intelligence | 59 | 241 | 277 |
| Learning | 88 | 194 | 231 |
| Platform | 153 | 195 | 233 |
| Planning (includes 22 readiness tests) | 77 | 247 | 283 |

## Failures and fixes

First phase:

- **First readiness run: 17 passed, 3 failed.** All were test mistakes: a wrong helper name, and
  two race tests that did not catch this module's error type. The rerun passed all 20.
- **An engineering run outside the gate** reported 220 errors because the temporary-directory
  option used by the gate was omitted. It also had 2 failures. The gate was used from then on.
- **First API gate: 1 failed, 1,114 passed.** An older test listed the exact modules in the
  planning batch. It now includes the readiness module.

Scoring phase:

- **First integration run: 21 passed, 1 failed.** The expected value was miscalculated by hand
  (85.83). Reworking 5.578591786 / 6.500001 gives 85.82, which the implementation returned. All
  batches then passed.
- The first-phase tests that asserted "score unavailable" now assert "overall readiness
  unavailable". Their names are unchanged.

Existing tests from before this task changed only in inventory totals, prefix filters and that module list.

## Measurements

Synthetic, single Windows machine, PostgreSQL in Docker, with three other batches running. Five
evaluations per case, median (range) in milliseconds. These are not capacity claims.

| Measure | 2 skills | 256 skills, role mode | 256 skills, enrollment mode |
| --- | ---: | ---: | ---: |
| Evaluation | 145 (138-148) | 663 (601-869) | 563 (510-607) |
| **Student lock held** | 232 (224-234) | 928 (816-1,157) | 632 (586-705) |
| Whole transaction | 270 (260-276) | 1,139 (1,002-1,379) | 655 (612-740) |
| Mastery read | 27 | 104 | 156 |
| Metric calculation | 0.2 | 9 | 7 |
| SQL statements (evidence queries) | 66 (1) | 92 (3) | 78 (3) |
| Result size, bytes | 3,867 | 175,321 | 175,393 |
| Peak Python memory traced | 0.1 MB | 2.7 MB | 3.0 MB |

Both maximum cases used 256 skills with accepted evidence and 512 eligible resources, read from
PostgreSQL. The lock is measured from when the student row lock is granted until COMMIT is
issued. It is longer than the evaluation because entering the student scope also checks the
catalog under that lock.

**Change made.** Role mode loaded and checked every resource twice under the same lock. It now
does so once, with the same locks and checks. Median evaluation at maximum size fell from 867 ms
in the first phase to 663 ms, and statements from 96 to 92. The lock itself was not measured in
the first phase; the earlier "over one second" figure was the whole transaction.

**Contention.** In three trials, a second command for the same student was started during a
maximum evaluation. All three completed after waiting 585-618 ms. **The lock can still exceed
the one-second timeout under load**, as the 1,157 ms sample shows. A waiting command would then
fail with `persistence_conflict` and need a retry. No timeout or lock rule was changed.

**Not measured with a database:** the maximum graph of 25,000 edges, evaluated only in memory.

## Known limitations

- FR-19 is incomplete: overall readiness has no approved contract, and there is no endpoint or
  screen. The source API `score` field needs a reviewed change first.
- The 30% and three-skill thresholds are synthetic. Calibration is deferred.
- Roles with fewer than three mandatory skills never have an attainment value.
- Results are not stored, so an earlier evaluation cannot be retrieved, or exactly
  reproduced unless its inputs were kept elsewhere.
- Mastery comes from an uncalibrated synthetic model.
- At maximum size another command for the same student can time out and need a retry.
- In enrollment mode, resource eligibility is read live and is not locked.
- Production authentication, grants, retention and calibration are pending.

Nothing was staged, committed, pushed or merged. No developer database was changed.
