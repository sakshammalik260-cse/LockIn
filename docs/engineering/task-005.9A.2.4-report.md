# Task 005.9A.2.4 · Linux CI verification

**NO-GO. The branch was not published, so Linux CI has not run.** One
mandatory pre-publication gate failed: `pnpm audit` reports seven advisories
in frontend lint tooling. Publication was conditional on those gates passing.
Nothing was staged, committed or pushed, and no pull request exists.

## Publication status

| Item | Status on 2 January 2027 |
| --- | --- |
| Commit hash | None. HEAD remains `6111f9fb178b040354753d5ba34aca1edd19d41c`. |
| Draft PR | None |
| CI runs for the Tutor changes | None |
| Merge recommendation | **NO-GO** |

## Blocking gate

`pnpm audit` is the last step of `check:web`. It also runs in
[Frontend CI](../../.github/workflows/frontend.yml) and
[Security CI](../../.github/workflows/security.yml), so a pull request would
be expected to fail both with the current lockfile.

| Package | Locked | Severity | Advisory | Fixed in |
| --- | --- | --- | --- | --- |
| `js-yaml` | 4.3.2 | High | GHSA-2xrw-5p2q-h55j | 4.3.3 |
| `minimatch` | 11.0.10 | Moderate | GHSA-p9q2-3w37-w9wr | 11.0.25 |
| `minimatch` | 11.0.10 | Moderate | GHSA-69rp-mmxg-f33g | 11.0.23 |
| `minimatch` | 11.0.10 | Moderate | GHSA-x3pc-7mcg-p4r2 | 11.0.14 |
| `minimatch` | 11.0.10 | Low | GHSA-49wm-jrhm-7jr8 | 11.0.12 |
| `minimatch` | 11.0.10 | Low | GHSA-2mvf-44v5-7m6v | 11.0.11 |
| `@isaacs/nonrecursive-glob-match` | 1.1.0 | Moderate | GHSA-69rp-mmxg-f33g | 1.1.11 |

The Tutor changes did not introduce these. The lockfile, manifests and
workflows are identical to `develop`. The advisory records are dated 30 and
31 December 2026, after the last successful CI runs on 28 December. Every
reported path goes through `eslint` or `eslint-config-next`.

The fix is a dependency update. This task excludes unrelated changes, so none
was made. The audit gate was not bypassed.

## Pre-publication results

| Check | Result |
| --- | --- |
| Workspace and branch | Correct worktree, `feature/ai-tutor-engine`, based on current `develop` |
| Unit and engineering tests | 1,291 passed, zero failures, errors or skips, 102.77 s |
| Ruff, formatting, mypy, lock and package checks | Passed |
| Python advisories | 81 locked packages checked, none with advisories |
| Frontend lint, types and production build | Passed |
| `pnpm audit` | **Failed**, seven advisories |
| Workflow validation | Passed. ShellCheck is not installed locally, so shell steps were not linted. |
| Secret scan | Passed: 542 current text inputs, 1,092 history inputs, 86 commits |
| Specification verifier | Passed |
| `git diff --check` | Passed |

The PostgreSQL suite was collected but not executed. Local infrastructure
work was out of scope.

## Baseline preservation

- All 1,291 unit and engineering identities match the previous JUnit report.
- Collection returned 428 integration identities in the exact four-batch
  partition: intelligence 59, learning 118, platform 174, planning 77.
  The total is 1,719.
- All 17 original artifacts match their SHA-256 manifest.
- The head is 0020, with 20 linear migrations and 52 domain models. Alembic's
  version table brings the expected database total to 53. The live count was
  last checked in [Task 005.9A.2.3](task-005.9A.2.3-report.md).
- T1–T10 remain recorded in the [decision register](../decisions/decision-register.md).
- The pending files are the Mentor package, its tests and benchmark, and
  Tutor documentation. The task reports contain a local workspace path that
  includes the Windows account name. The repository is public.

## Can the existing workflows run the full suite?

Yes, by configuration. Backend CI runs the 1,291 cases.
[Infrastructure CI](../../.github/workflows/integration.yml) runs all four
batches on `ubuntu-24.04`, and an aggregate job requires each to succeed.
A pull request targeting `develop` triggers both. No CI change is needed.

## Historical failures

The last full local integration gate passed 419 of 428 cases. Local
PostgreSQL clock reversals persisted after Docker Desktop and WSL2 restarts.
The [comparison report](task-005.9A.2.1-report.md) linked five failing
identities to those reversals.

The unmodified baseline `6111f9fb` passed
[Infrastructure CI on Ubuntu](https://github.com/sakshammalik260-cse/LockIn/actions/runs/52267634813)
on 28 December. That supports a local environment cause. It does not verify
the Tutor changes, and the historical failures stay open until Linux CI runs
on this branch. That includes the two unresolved cases,
`test_projects_j9_enrollment_limit` and `test_projects_concurrency_matrix`.

## Remaining blockers

1. Resolve the `pnpm audit` failure through a separately approved dependency
   update on `develop`, then bring this branch up to date.
2. Provide a way to open the draft pull request. The GitHub CLI is not
   installed on this machine and no API token is configured. The pull request
   can also be opened in the browser after a push.
3. Run Linux CI on the published commit. Require all 1,719 tests to pass with
   zero failures, errors or skips, and all four batches to succeed.

Merging still requires explicit user approval after those results.
