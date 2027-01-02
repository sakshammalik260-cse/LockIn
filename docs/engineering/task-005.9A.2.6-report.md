# Task 005.9A.2.6 · AI Tutor synchronization

**GO for manual synchronization and a draft pull request. NO-GO for
merge or release until Linux CI passes.** The candidate combines the
fetched `develop` tree with the pending Tutor files. The merged lockfile
resolves all seven reported package findings. The branch itself remains
at its original commit. The [previous publication checkpoint](task-005.9A.2.4-report.md)
identified the dependency blocker.

## Fetched revision and preservation

`git fetch --no-tags origin develop` returned
`36430c1089eec1b623e6b6f10444a0b8ffada973` for both `FETCH_HEAD`
and `origin/develop`. This is the merge of PR #52, including
`81a69b31`. The current `feature/ai-tutor-engine` head
`6111f9fb178b040354753d5ba34aca1edd19d41c` is its ancestor. A fast-forward
is available. The two upstream paths are `pnpm-lock.yaml` and
`docs/engineering/task-005.9A.2.5-report.md`. No upstream path overlaps
the 22 pending Tutor files. The only dependency change is the merged
lockfile. Manifests, `uv.lock`, migrations, scripts and workflows match.

I copied the 22 pending files to a separate backup, then changed only the
absolute workspace references in [the proposal](task-005.9A-proposal.md)
and [the diagnostic report](task-005.9A.2.1-report.md). The replacements
refer to the repository root. The other 20 files remained byte-identical.
I checked all new Tutor reports, the architecture document and the merged
maintenance report for machine-specific paths. The current worktree contains
the existing implementation, those two edits and this new report.

The verified candidate was a temporary `git archive` of `origin/develop`
with the 22 pending files overlaid. I verified all 22 byte comparisons,
including the seven Mentor modules and five test, fixture and benchmark
files. The archive had no Git metadata. Its lockfile matched the fetched
blob exactly, SHA-256
`6fca2aca64a17a71d78c7166aaa5cfba9a79d24a73224f9f90bc55d1983c278c`.
The candidate install did not replace the worktree's dependencies.

## Dependency verification

The frozen install used pnpm 10.34.9, Node 26.13.0, uv 0.13.6 and Python
3.12.16. The candidate installed 367 JavaScript packages and 80 Python
packages. The installed versions below meet the published patch floors.
The same advisory covers two package names, giving seven findings across
six unique advisory IDs.

| Package | Previous | Installed | Fixed since | Advisory |
| --- | --- | --- | --- | --- |
| js-yaml | 4.3.2 | 4.3.3 | 4.3.3 | [GHSA-2xrw-5p2q-h55j](https://github.com/advisories/GHSA-2xrw-5p2q-h55j) |
| minimatch | 11.0.10 | 11.0.25 | 11.0.25 | [GHSA-p9q2-3w37-w9wr](https://github.com/advisories/GHSA-p9q2-3w37-w9wr) |
| minimatch | 11.0.10 | 11.0.25 | 11.0.23 | [GHSA-69rp-mmxg-f33g](https://github.com/advisories/GHSA-69rp-mmxg-f33g) |
| @isaacs/nonrecursive-glob-match | 1.1.0 | 1.1.13 | 1.1.11 | [GHSA-69rp-mmxg-f33g](https://github.com/advisories/GHSA-69rp-mmxg-f33g) |
| minimatch | 11.0.10 | 11.0.25 | 11.0.14 | [GHSA-x3pc-7mcg-p4r2](https://github.com/advisories/GHSA-x3pc-7mcg-p4r2) |
| minimatch | 11.0.10 | 11.0.25 | 11.0.12 | [GHSA-49wm-jrhm-7jr8](https://github.com/advisories/GHSA-49wm-jrhm-7jr8) |
| minimatch | 11.0.10 | 11.0.25 | 11.0.11 | [GHSA-2mvf-44v5-7m6v](https://github.com/advisories/GHSA-2mvf-44v5-7m6v) |

The fourth changed package, `brace-expansion`, moved from 5.1.0 to 5.1.6
as required by the new minimatch version. The separate minimatch 3.1.5
and brace-expansion 1.1.22 entries remained unchanged. The live
`pnpm.cmd audit --json` returned **zero advisories at every severity**
across 443 registry-reported dependencies, with no ignored advisories.
The Python OSV check reported zero findings across 81 locked registry
packages. These are point-in-time advisory checks.

## Non-integration verification

| Check | Result |
| --- | --- |
| Candidate `pnpm.cmd run setup:dev` | Passed frozen pnpm install and locked uv sync. |
| Candidate `pnpm.cmd run check:web` | Passed ESLint, route type generation, TypeScript, Next.js production build and live audit. |
| Candidate `pnpm.cmd run check:api` | Passed lock checks, Ruff, formatting, mypy on 235 sources, pytest with warnings as errors, JUnit validation, installed compatibility and OSV. |
| Candidate unit and engineering tests | **1,291 passed**, zero failed, errors or skips in 123.09 s. The 428 integration cases were deselected by the backend gate. |
| Workflow validation | The archive lacks Git metadata for automatic workflow discovery. Pinned Actionlint passed all four explicit candidate paths. The normal `check:workflows` command passed in the Git worktree. ShellCheck was unavailable locally. |
| Secret scan | The normal `check:secrets` gate passed in the Git worktree. It checked 544 current text inputs and 1,094 history inputs across 89 commits. The merged lockfile and maintenance report are present in fetched history. |
| Specification and whitespace checks | Specification verification and `git diff --check` passed. New documents were checked separately for trailing whitespace and local paths. |

An initial automatic approval review could not complete because of a
usage limit. The restricted session lacked write access to the first
temporary directory. A second archive in a sandbox-writable directory
lacked required cached packages and could not reach the registry. The local backend run passed 1,291 tests but its OSV request failed.
After approval became available, the original candidate completed the
frozen setup and both full gates. The results above use that candidate.
No gates, scanner rules or dependency settings were weakened.

## Preserved inventory

- The 1,291 actual JUnit identities matched the previous report exactly,
  including 112 Tutor tests. The 428 integration identities matched the
  prior batch reports. The disjoint partition is intelligence 59, learning
  118, platform 174 and planning 77. Total inventory **1,719**.
- The registry and shared metadata each contain 52 domain models or tables.
  The 20 linear migrations have one head, **0020**. Alembic's version
  table brings the expected total to **53**. The migration digest matches
  the previous checkpoint. The last live count is documented in
  [Task 005.9A.2.3](task-005.9A.2.3-report.md).
- All 17 original specification artifacts matched their SHA-256 manifest.
  All ten T1–T10 decisions are present in the
  [decision register](../decisions/decision-register.md).
- Local PostgreSQL execution was excluded. The last local integration
  results remain 419 passes and nine failures. The clock instability
  and unresolved project enrollment-limit and concurrency cases require
  verification on Linux.

## Manual synchronization commands

Run these from the Tutor worktree root. Check the branch and both hashes
before the fast-forward. If the fetched revision differs or the pending
file set changes, stop and review the new diff. The fast-forward is a
manual action. No stash or rebase is needed for this disjoint change set.

```powershell
git branch --show-current
git status --short --untracked-files=all
git fetch --no-tags origin develop
git rev-parse HEAD origin/develop
git merge-base --is-ancestor HEAD origin/develop
git diff --name-only HEAD origin/develop
git merge --ff-only origin/develop
git status --short --untracked-files=all
git diff --exit-code origin/develop -- pnpm-lock.yaml uv.lock
pnpm.cmd run setup:dev
pnpm.cmd run check:web
pnpm.cmd run check:api
pnpm.cmd run check:workflows
pnpm.cmd run check:secrets
.venv\Scripts\python.exe -m scripts.verify_specifications
.venv\Scripts\python.exe -m scripts.integration verify-partition
git diff --check
```

Expect `feature/ai-tutor-engine` and the two verified revisions above.
After the fast-forward, confirm the 22 pending files plus this report.
The two upstream paths should have no local diff. The partition check
collects tests without starting PostgreSQL. The commands leave publication
to the user.

## Publication recommendation

The dependency blocker is cleared on the candidate. After manual
synchronization and review, open a draft pull request targeting `develop`
to trigger the existing Ubuntu workflows. Keep the branch unmerged while
the [integration matrix](../../.github/workflows/integration.yml) and
backend, frontend and security jobs run. A feature-branch push alone
does not match the push filters. Require all 1,719 cases to pass with
zero failures, errors or skips and all mandatory jobs green on the same
revision. Investigate any recurring historical failures before approval.

This checkpoint performed no staging, commit, push, merge, rebase,
Docker restart or local integration run.
