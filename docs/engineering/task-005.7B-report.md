# Task 005.7B career switching and skill-gap analysis

25 December 2026, Asia/Calcutta. **Internal synthetic implementation under
explicit S1-S3 approval.** The [architecture](../architecture/career-switching.md)
defines the FR-26 and PRD-B040-R04 contracts. The first phase stopped for
approval of migration order, expiry and plan supersession. The implementation
phase followed that authorization.

## Repository baseline

The clean starting checkout was feature/career-switching at cf0ef1c9, the
merge of PR #38. Its ancestry includes c06191d5 and the Planning services,
0015 migration, four-batch manifest and tests. No staging, commits, pushes,
merges or branch changes.

| Check | Observed |
| --- | --- |
| Registered domain models and shared metadata | 40 exports and 40 tables, plus alembic_version for 41 migration-managed tables |
| Alembic | 15 revisions, linear 0001 through 0015, sole head 0015 |
| Unit and engineering | 1,075 selected, 289 integration identities deselected |
| Integration partition | Intelligence 59, learning 88, platform 119, planning 23. Total 289 |
| Original artifacts | 17 verified |
| Traceability | 116 unique IDs, comprising 30 FRs, 9 NFRs and 77 supplemental entries |

All counts match the requested baseline. The initial raw comparison found
one pre-existing difference. The working copy of 0001 uses CRLF and the Git
blob uses LF. Normalizing line endings for comparison gives identical content.
The other 14 files match the blobs byte-for-byte. SHA-256 of the concatenated
working-copy migration bytes in filename order at entry was
aab41363f6f0be26a67c7f4a23464b9db98beba2f131723a2b785206cce837d4.
The final digest matched exactly.

## Source review and approval boundary

The original PRD and SDD, [database rules](../specifications/original/DATABASE.md),
[schema](../specifications/original/schema.sql), [OpenAPI](../specifications/original/openapi.yaml),
[AI design](../specifications/original/AI_ML_ARCHITECTURE.md) and
[illustrative Python](../specifications/original/intelligence_reference.py)
were inspected as reference material. FR-26 requires a preview and owner
confirmation with evidence preservation. Database rule 4 requires storage
in switch_previews, expiry and an input hash. OpenAPI uses preview_id and
an optional expected_active_plan_id. The illustrative functions cover BKT,
readiness and weekly scoring. They supply no transition duration model.

At preflight the [ownership review](../../database/schemas/domain-ownership.md)
and [migration plan](domain-migration-plan.json) assigned the missing table
to Career in 0017, following curriculum in 0016. S1 swapped the two slots.
The approved [0011 contract](task-005.5B-schema-proposal.md) gives
career_explorations append-only comparison history. Its schema lacks expiry
and a consumption transition. Using it for confirmation would change that
contract. Operations supplies temporary replay protection. Neither existing
store fulfills the source preview contract.

Career owns enrollments, despite the original learning label. The student-learning
workflow already supports discontinuation and fresh enrollment with exact pins.
The one-open index covers active and paused. No new enrollment state is needed.
Planning's active-plan lookup selects by student and active state. Discontinuing
the enrollment alone leaves the old plan visible and its pending tasks actionable.
The 005.7A confirmation path superseded only while activating a replacement.
S3 authorized standalone supersession for this workflow. S2 fixed expiry at
15 minutes.

Reviewed implementation boundaries and prior verification in
[roadmaps](task-005.4.5-report.md), [student learning](task-005.5B-report.md),
[assessment](task-005.5C-report.md), [mastery](task-005.5D-report.md),
[revision](task-005.6A-report.md) and [planning](task-005.7A-report.md).
The original roadmap fixtures have distinct track-local skill IDs. The switch
fixtures deliberately reuse stable UUIDs across roles and graphs. The D1–D5 summaries
support observed comparisons and distinct unknown, excluded-only and pending
states. They provide no approved minimum observation count for proficiency.
A declared effort total can be computed without predicting remaining hours.

## Preflight verification

The global pnpm shim failed because its Corepack module was missing. The
sandbox initially denied access to the uv cache and per-user Docker Desktop.
Using the existing user pnpm 10.34.9 on the command-local PATH and authorized
tool access resolved setup. The Linux daemon was verified before the isolated
run. The CI override alone failed Compose validation because it omits base
images. Both the base and the merged base plus override passed quiet validation.

| Baseline command | Result |
| --- | --- |
| pnpm run setup:dev | Frozen install and locked uv sync passed |
| pnpm run check:web | ESLint, route types, TypeScript, production build and pnpm audit passed |
| pnpm run check:api | Ruff, formatting, mypy, 1,075 tests and JUnit passed with zero skips. Installed packages compatible. OSV checked 81 locked packages with zero advisories |
| pnpm run check:workflows | Actionlint passed. ShellCheck unavailable on Windows |
| docker compose config --quiet | Base and merged CI configuration passed |
| python -m scripts.verify_specifications | 17 originals, 116 rows, 605 local links and zero credential-pattern hits after documentation updates |
| pnpm run test:integration | 289 passed. Exact partition and merged JUnit inventory verified. All four projects cleaned up and the CI state directory was empty |
| pnpm run check:secrets | Initial generic scan failure. Retry with Git's native executable first on the command-local PATH passed. Verified 67 commits, 797 historical and 451 current text inputs |
| git diff --check | Passed |

Both JUnit inventories had unique test identities and zero failures, errors
or skips. Measured isolated integration wall times include project setup
and cleanup.

| Batch | Tests | Pytest seconds | Wall seconds |
| --- | ---: | ---: | ---: |
| Intelligence | 59 | 261.989 | 298.7 |
| Learning | 88 | 225.619 | 254.2 |
| Platform | 119 | 162.054 | 195.7 |
| Planning | 23 | 103.747 | 118.8 |
| Total | 289 | 753.409 | 867.4 |

Advisory results reflect the databases queried during this run. The baseline
checks provide no switch acceptance evidence. The implementation results below cover the new engine.


## Implementation and acceptance

0016_career_switching follows 0015 and adds only Career's switch_previews.
The ORM registers 41 domain tables. With alembic_version the database has
42 tables. The 16-revision chain has one head, 0016. The migration plan,
ownership Markdown, JSON and CSV reserve 0017 for curriculum. The original
17 artifacts and the working-copy bytes of 0001 through 0015 were preserved.

The internal preview uses exact enrollment and catalog pins and the approved
eight-semester roadmap. The comparison uses stable skill UUIDs, selected
optional closure, changed targets and exact observed Decimal gaps. It exposes
unknown, excluded-only and pending reconstruction separately. Declared effort
is a sum of role minutes. No remaining-time forecast or readiness score is
available. The [architecture](../architecture/career-switching.md) specifies
the algorithm, bounds and consistency limits.

Confirmation discontinues the old active enrollment, creates the new one
through the student-learning workflow and supersedes the matching plan
through Planning. The guarded update sets confirmed_at before the two outbox
events and Operations completion. Commit belongs to the caller. The original
enrollment ID, revision, plan relationship, target eligibility, catalog
fingerprint and observed model inputs are rechecked. The student lock
serializes participating writers. A publication outside the captured set
after the membership read can become visible later. A new plan requires
separate candidate creation and confirmation.

The three synthetic journeys cover Software Engineering to AI/ML Engineering,
Software Engineering to Data Science and Data Science to Full-Stack
Development. They exercise shared identities, changed targets, new and
removed skills, optional prerequisites, missing content and observed and
unknown comparisons. The history test compares every owned row across
lesson progress, attempts, evidence, estimates, revision states, revision
history, weekly reports and prior plan tasks before and after the switch.
The tests cover a planless switch, supersession, stale drafts, explicit
replacement, foreign access, duplicate commands, consumed previews, catalog
retirement and publication, and concurrent confirmation, pause/resume,
mastery, plan confirmation and retirement. Injected failures after each
handoff write and outbox insertion roll back inside the command savepoint.
A separate test rolls back the caller transaction.

Expiry cases inject the trusted clock at one microsecond before, exactly at
and one microsecond after the deadline. The during-processing case injects
expiry at consumption to test rollback. The live database guard independently
checks clock_timestamp() and prevents timestamp edits or a second consumption.
These tests use controlled boundary times instead of waiting 15 minutes.
The real 0015 downgrade and re-upgrade ran in a disposable database and
preserved the prior plan and enrollment. The downgrade discarded previews
as expected.

## Implementation verification and retries

- Frozen setup, frontend lint, type generation, TypeScript, production build
  and pnpm audit passed. The Linux daemon and both quiet Compose validations
  passed. Actionlint passed. ShellCheck was unavailable.
- Initial development checks found a broad string type for mastery status,
  import ordering issues and two nested-context lint errors. The status
  annotation now reflects the existing four values. Ruff formatting and
  lint, mypy and the locked dependency checks passed.
- The first isolated planning run passed 50 of 54. The lesson fixture lacked
  required practice material, two retirement checks received catalog_changed
  and a mastery race returned persistence_conflict. The fixture now uses a
  governed quiz. The workflow distinguishes target_unavailable. The mastery
  test synchronizes on the waiting student lock after the writer records
  evidence. The retry included a resume race and passed all 55 cases.
- The first backend gate passed 1,080 tests and failed the old revision
  chain range assertion. Extending that exact range to 0016 and adding
  two engineering checks yielded 1,083 passes. The rerun checked 173
  sources with mypy, 175 files with Ruff formatting and 80 installed
  packages for compatibility. OSV reported zero advisories for 81 locked
  packages. Advisory checks reflect the queried databases.
- JUnit showed zero failures, errors or skips in the final backend and
  integration runs. The original 289 integration identities matched exactly.
  A raw unit identity comparison found two changing parameter IDs in
  test_content_page_cursors and test_role_page_cursors. Both use uuid4().hex
  at collection. Comparing the starting commit and current collection with
  only those random values normalized found all 1,075 prior cases and
  exactly eight additions. The original cursor tests were preserved.
- The final partition added 32 PostgreSQL cases to planning. The runner
  verified each batch, the merged inventory and cleanup. The CI state
  directory was empty. The aggregate check and batch timeouts were preserved.

| Batch | Tests | Pytest seconds | Wall seconds |
| --- | ---: | ---: | ---: |
| Intelligence | 59 | 230.931 | 259.0 |
| Learning | 88 | 170.554 | 195.6 |
| Platform | 119 | 124.636 | 150.0 |
| Planning | 55 | 156.821 | 180.1 |
| Total | 321 | 682.942 | 784.7 |

## Measurements

Single local synthetic observations on Windows with isolated PostgreSQL.
The representative Software Engineering to Data Science run included the
separate read-only capture, student scope, command and commit with an
existing active plan. SQLAlchemy cursor executions count SQL statements,
including savepoints and session settings. Reads count SELECT and WITH
statements, including lock reads. Driver-level connection housekeeping
is outside this measurement.

| Operation | Wall ms | Statements | Reads |
| --- | ---: | ---: | ---: |
| Preview | 420.720 | 172 | 130 |
| Confirmation | 555.014 | 234 | 172 |

The stored result occupied 10,779 bytes as JSONB text. The pure maximum-count
fixture used 256 requirements per role, 512 distinct skills in the union,
512 target resource versions, 5,000 graph vertices and 25,000 edges. The
roadmap took 615.36 ms and the comparison including gap calculation took
9.27 ms. The encoded result occupied 1,004,737 bytes. A denser run with
73,822 resource mappings took 1,910.14 ms for the roadmap and 6.64 ms for
comparison. Its spaced JSON envelope occupied 33,554,385 bytes, 47 bytes
below the 32 MiB ceiling. One additional mapping returned preview_limit.
The dense measurement used the pure codec, without a database write.
These are individual measurements, with no production latency or capacity
claims. Resource mappings can exceed the storage ceiling before reaching
the independent catalog count limits.

The new tests live in test_career_switching.py,
test_career_switching_integration.py and test_career_switching_foundation.py.
The final specification checks retained 17 originals, 30 FRs, nine NFRs
and 116 traceability rows. FR-26 and PRD-B040-R04 carry the new evidence.
The switch remains private and synthetic. Public endpoints, authentication,
production grants, retention policy, predictive timing and curriculum are
outside this release.
