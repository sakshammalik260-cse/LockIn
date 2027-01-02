# Task 005.9A.2.5 · Shared dependency maintenance

**All seven advisories are resolved by a lockfile-only update.** Four
transitive packages changed. `pnpm audit` reports no known vulnerabilities,
and the applicable local gates pass. Nothing has been staged, committed or
pushed. Ubuntu CI has not run on this change.

Date: 2 January 2027. Branch: `fix/dependency-audit-dec2026`, in a separate
worktree created from `origin/develop` at
`6111f9fb178b040354753d5ba34aca1edd19d41c`.

## Dependency versions

| Package | Before | After | Published | Accepted by |
| --- | --- | --- | --- | --- |
| `js-yaml` | 4.3.2 | 4.3.3 | 6 December 2026 | `@eslint/eslintrc` 3.3.7, `^4.3.2` |
| `minimatch` (11.x) | 11.0.10 | 11.0.25 | 25 December 2026 | `@typescript-eslint/typescript-estree` 8.x, `^11.0.1` |
| `@isaacs/nonrecursive-glob-match` | 1.1.0 | 1.1.13 | 25 December 2026 | `minimatch` 11.0.25, `^1.1.13` |
| `brace-expansion` (5.x) | 5.1.0 | 5.1.6 | 17 December 2026 | `minimatch` 11.0.25, `^5.1.6` |

`brace-expansion` had no advisory. It changed because patched `minimatch`
requires it. The separate `minimatch` 3.1.5 and `brace-expansion` 1.1.22
entries are unaffected and unchanged.

Versions, dates and ranges come from the npm registry. `js-yaml` 4.3.3 and
`minimatch` 11.0.25 are the lowest 4.x and 11.x versions that clear every
reported advisory. Newer releases exist, some only days old, and were not
needed.

## Advisory resolution

| Advisory | Package | Severity | Fixed in | Status |
| --- | --- | --- | --- | --- |
| GHSA-2xrw-5p2q-h55j | `js-yaml` | High | 4.3.3 | Resolved |
| GHSA-p9q2-3w37-w9wr | `minimatch` | Moderate | 11.0.25 | Resolved |
| GHSA-69rp-mmxg-f33g | `minimatch` | Moderate | 11.0.23 | Resolved |
| GHSA-69rp-mmxg-f33g | `@isaacs/nonrecursive-glob-match` | Moderate | 1.1.11 | Resolved |
| GHSA-x3pc-7mcg-p4r2 | `minimatch` | Moderate | 11.0.14 | Resolved |
| GHSA-49wm-jrhm-7jr8 | `minimatch` | Low | 11.0.12 | Resolved |
| GHSA-2mvf-44v5-7m6v | `minimatch` | Low | 11.0.11 | Resolved |

No advisory was suppressed and no audit setting changed.

## Changed files

- `pnpm-lock.yaml`: 16 lines added, 16 removed, covering only the four packages
- `docs/engineering/task-005.9A.2.5-report.md`: this report

Versions were selected with temporary overrides in a scratch copy outside the
repository. The overrides were then removed and the lockfile resolved again.
No override remains. Manifests, application code, migrations, scripts,
workflows and `uv.lock` are identical to `develop`.

## Validation

| Check | Result |
| --- | --- |
| Frozen dependency installation | Passed |
| `pnpm audit` | Passed, no known vulnerabilities |
| Frontend lint | Passed |
| Route types and TypeScript | Passed |
| Production build | Passed |
| Frontend tests | Not applicable. `apps/web` has no test script or test files. |
| Engineering tests, non-integration | 321 passed |
| Specification verifier | Passed, including all 17 original files |
| Workflow validation | Passed. ShellCheck is not installed locally, so shell steps were not linted. |
| Secret scan | Passed |
| Git diff and whitespace | Passed |
| PostgreSQL integration | Not run, as instructed. Left to Ubuntu CI. |

The first engineering test run had 236 setup errors caused by how it was
invoked. It omitted the fresh temporary directory used by the quality gate
and overlapped with the secret scan, which rewrites a shared tool binary.
The corrected run passed without any code change. The backend unit suite
in `apps/api/tests` was not run here because no Python input changed.
Backend CI will run it.

## Compatibility

- All four updates stay within the same major version and within the ranges
  declared by their parents. No parent package needed an update.
- `minimatch` and `brace-expansion` keep the same Node requirement,
  `20 || >=22`. The repository pins Node 26.13.0.
- The affected packages are reached only through `eslint` and
  `eslint-config-next`, which are development dependencies.
- A direct check loaded both updated libraries from their parent packages.
  Basic glob matching and YAML parsing worked.

## Privacy cleanup for the Tutor branch

Two unpublished Tutor documents contain an absolute local workspace path,
which includes the Windows account name. The Tutor worktree was not modified.

| Document in `docs/engineering/` | Line | Recommended replacement for the path |
| --- | ---: | --- |
| `task-005.9A-proposal.md` | 17 | "the repository root" |
| `task-005.9A.2.1-report.md` | 12 | "Workspace: repository root (`.`)" |

Apply both before the first Tutor commit so the path never enters the public
history. A search of `develop` found no Windows user-directory paths.

## Remaining blockers

1. Review and approval of this change, then a pull request to `develop` with
   all four Ubuntu workflows passing.
2. The GitHub CLI is not installed on this machine, so the pull request must
   be opened in the browser unless the CLI is set up.
3. The Tutor branch needs the two path replacements and the updated `develop`
   before publication.

## Recommended publication commands

Run from the maintenance worktree after approval:

```text
git add pnpm-lock.yaml docs/engineering/task-005.9A.2.5-report.md
git diff --cached --stat
git commit -m "fix(deps): resolve December 2026 lint tooling advisories"
git push -u origin fix/dependency-audit-dec2026
```

Then open a draft pull request targeting `develop`:
<https://github.com/sakshammalik260-cse/LockIn/compare/develop...fix/dependency-audit-dec2026?expand=1>

After that pull request is merged with approval, run from the Tutor worktree
once its reviewed changes are committed locally:

```text
git fetch origin
git merge origin/develop
pnpm install --frozen-lockfile
pnpm audit
```

Repeat the pre-publication gates before pushing the Tutor branch.
