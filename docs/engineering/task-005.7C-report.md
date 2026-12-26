# Task 005.7C curriculum integration

26 December 2026. **Internal synthetic implementation under conditional C1-C5 approval.**
The [architecture](../architecture/curriculum-integration.md) defines the contracts, and the
[proposal](task-005.7C-schema-proposal.md) records why work paused for approval.

## Result

- Students and institution coordinators can record subjects, link them to existing skills
  and revise them. Every earlier version stays intact.
- A student can compare exact subject versions with an exact career role version. Mapping
  coverage and observed mastery are reported separately.
- **Not included:** LockIn does not persist a student's curriculum selection. The caller
  supplies the subject versions each time. Production use is not enabled.

## Requirements

| Requirement | Implemented here | Still open |
| --- | --- | --- |
| FR-25 P0 manual mapping | Mapping to stable skills, invalid skills rejected, versions kept | Endpoint, screen, persisted selection |
| FR-25 P2 institutions | Synthetic institution-owned subjects and isolation | Imports, term templates, import validation |
| FR-04 alignment | Subject-to-skill mapping and comparison against role and graph | Public delivery |
| NFR-01/03/04 | Ownership checks, runtime denied, bounded queries | Production policies, retention, load testing |

Neither requirement is complete as a product feature.

## Baseline and branch

`feature/curriculum-integration` was created from `develop` at 685e7c4e after a fetch. Local
and remote `develop` were identical, and ce478a84 (Task 005.7B) is an ancestor. The working
tree held only the proposal and its three documentation notes.

| Item | Before | After |
| --- | ---: | ---: |
| Domain models | 41 | 43 |
| Tables including Alembic | 42 | 44 |
| Migrations, single head | 16 (0016) | 17 (0017) |
| Unit and engineering tests | 1,083 | 1,092 |
| Integration tests | 321 | 355 |
| Original specifications | 17 | 17 |
| Traceability rows (30 FR, 9 NFR, 77 supplemental) | 116 | 116 |

A collection of the starting commit and of the final tree found no removed test and 43
additions. Random identifiers in two existing cursor tests were normalized first. The
combined SHA-256 of migrations 0001-0016 is unchanged:
ffc1f2e419c10820547dd9e74e0de66cdc20fbbcff72751f1bbb555c972015d9.

Existing tests changed only where they state the inventory: head revision, table and model
counts, table names and required-test totals. The career-switch check that curriculum tables
did not exist now checks that they do.

## Acceptance evidence

All cases run against real PostgreSQL in `test_curriculum_integration.py`.

| Scenario | Result covered |
| --- | --- |
| Software Engineering, AI/ML and Data Science comparisons | Coverage, optional skills, additional prerequisites, missing requirements |
| One skill in several subjects | Listed and counted once, all subjects shown |
| Unknown, sufficient and insufficient mastery | Reported independently of mapping |
| Two subjects titled "Mathematics" | Separate identities and histories |
| Version replacement | Old comparison unchanged; two versions of one subject rejected |
| Sealing | Update, delete, truncate, extra insert and same-count replacement refused |
| Incomplete or failed creation | Cannot commit; no version, mapping or key left behind |
| Institution and student isolation | Other institutions, members, global roles and outsiders refused |
| Inactive institution, membership or account | Refused, including replays |
| Concurrency | Revisions, duplicate keys, last free slot, membership revocation, mastery update |
| Limits | 64/65 skills, 256/257 subjects, 128/129 selected versions |
| Career switch | Academic history and mapping fingerprint unchanged |
| Planning | Class commitments, active plan and confirmation unaffected |
| No side effects | Sixteen student-owned tables identical before and after a comparison |
| Migration | 0017 to 0016 and back, keeping the prior plan and enrollment |

## Verification

| Gate | Result |
| --- | --- |
| Frozen setup | Passed |
| Web: lint, types, build, pnpm audit | Passed, no known vulnerabilities |
| API: Ruff, formatting, mypy, tests, package and OSV checks | 1,092 passed, no skips; packages compatible; 81 locked packages, no OSV advisories |
| Integration | 355 passed, no skips; exact partition and merged JUnit inventory verified |
| Workflow validation | Actionlint passed. **ShellCheck unavailable on this machine** |
| Compose validation | Passed for the base file and for base plus CI override |
| Specification integrity | Passed: 17 originals, 116 traceability rows |
| Secret scan | Passed on working tree and history |
| Git whitespace | Passed, new files included |

Audit results reflect the advisory databases on the day of the run.

**How integration ran.** The four batches ran at the same time, each in its own scratch copy
of the tree with its own `lockin-ci-*` project. The runner keeps one state file per checkout,
so batches cannot share one. Each used the unmodified runner and timeouts, as the CI matrix
does. The reports were then merged with the runner's own inventory check, and the tested
code was compared with the working tree and matched. The sequential
`pnpm run test:integration` command was not used. Wall times below include contention.

| Batch | Tests | Pytest seconds | Wall seconds |
| --- | ---: | ---: | ---: |
| Intelligence | 59 | 242.09 | 277 |
| Learning | 88 | 202.78 | 239 |
| Platform | 153 | 200.00 | 235 |
| Planning | 55 | 177.61 | 213 |

## Failures and fixes

- **First curriculum run: 29 passed, 5 failed.** One cause was a real defect: a deprecated
  `DISTINCT ON` form that the warnings-as-errors gate rejects. The others were wrong test
  assumptions: that one correct answer reaches a 0.8 target (the model gives about 0.69), and
  that a role row can be deleted (an existing guard forbids it). After the fixes all 34 passed.
- **API gate: failed twice, then passed.** Two older engineering modules held stale inventory:
  a required-test total of 321 in both, and a migration chain ending at 0016 in one. They now
  expect exactly 355 and 0017. No application code changed after the integration run.
- During review, unselected optional skills were being listed as unrelated to the career.
  They are now flagged separately.

## Measurements

Single-machine synthetic observations on Windows with PostgreSQL in Docker, taken while the
other batches ran. Five comparisons per case. These are not capacity claims.

| Comparison | 2 subjects, 2 mappings | 128 subjects, 8,192 mappings |
| --- | ---: | ---: |
| Total, median (range) | 139 ms (138-147) | 307 ms (239-434) |
| Reading subjects and mappings | 8.3 ms | 66.1 ms |
| Roadmap projection | 1.3 ms | 1.0 ms |
| Mastery read | 31.7 ms | 37.3 ms |
| SQL statements (mapping queries) | 62 (1) | 62 (1) |
| Result size | 7,520 bytes | 1,202,736 bytes |
| Peak Python memory traced | 0.09 MB | 3.6 MB |

- The statement count does not grow with the number of subjects. It includes savepoints and
  session settings.
- Creating one subject with 64 mappings took 140 ms and 52 statements.
- The database cases used a two-skill role. A separate in-memory run used the maximum role
  (256 requirements, 512 resources, 25,000 edges): the roadmap took 603 ms and the
  comparison 17-109 ms across ten runs, with up to 1.8 MB of output. That maximum was not
  measured end to end against the database.

## Known limitations

- Curriculum selection is not persisted. This needs a separate approved contract.
- No comparison is stored. Mapping results can be reproduced; mastery and content eligibility
  at a past moment cannot.
- Subjects cannot be deleted or withdrawn, and the number of versions is not limited.
- A create repeated with the same key after 24 hours makes a second subject.
- A member loses access to institution subjects when the membership or institution becomes
  inactive, including versions compared earlier.
- Guards do not stop a database owner who disables triggers.
- Production authentication, grants, retention and erasure, endpoints and screens are pending.

Nothing was staged, committed, pushed or merged. No developer database was migrated.
