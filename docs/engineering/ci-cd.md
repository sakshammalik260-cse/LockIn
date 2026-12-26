# CI and engineering quality gates

Task 005.5B preserves all 160 prior PostgreSQL identities and adds 36 exact learning
identities: minimum **196 passes with zero failures/errors/skips**. The engineering
identity gates reject unrelated replacements. Each operations/learning case uses a
fresh database inside the owned temporary server; no developer database/volume is attached.
The PostgreSQL tmpfs ceiling is now 2 GiB (allocated on demand): the expanded suite
exhausted the former 512 MiB during its first run. Image pins, loopback bindings,
cleanup and all no-skip gates are preserved. See [execution evidence](task-005.5B-report.md).

## Task 005.8A integration inventory

The current partition requires 391 distinct PostgreSQL identities across intelligence
(59), learning (102), platform (153) and planning (77). Learning includes all 14
project cases. The runner compares each JUnit report with the collected partition,
then verifies the exact merged inventory and zero failures, errors or skips.
Run `pnpm run test:integration` from the root against one implementation state.
The full secret gate independently verifies history and current sources. A timeout
blocks publication even when scanner unit tests pass.

## Architecture and triggers

Four GitHub Actions workflows run on Ubuntu 24.04 hosted runners:

| Workflow | Required job/check name | Gates |
| --- | --- | --- |
| `frontend.yml` | Frontend quality | Frozen pnpm install, ESLint, route types, TypeScript, production build, npm advisory audit |
| `backend.yml` | Backend unit quality | Locked uv sync, Ruff lint/format, mypy, unit/contract/CI-helper tests, JUnit gate, installed compatibility, OSV audit |
| `integration.yml` | Infrastructure integration | Fresh PostgreSQL/pgvector and Valkey, role provisioning, migrations, availability, real tests, no-skip report gate, cleanup |
| `security.yml` | Security checks | Actionlint, Gitleaks history and current source scans, both dependency advisory checks |

All workflows run for pull requests targeting `main`/`develop`, pushes to those
branches, merge-queue groups and manual dispatch. Security also runs every Monday
at 03:23 UTC so new advisories can be detected without source changes. There are
no path filters that could leave required checks permanently pending. Manual dispatch
becomes available after the workflows exist on the default branch.

Each workflow cancels older runs for its PR/ref. Jobs have explicit 10- or 15-minute
timeouts. This is verification only: no deployments, cloud accounts, paid services,
production credentials or automatic migrations at application startup are introduced.
Hosted-runner availability, minutes and storage follow the repository's GitHub plan;
review free allowances and keep paid usage disabled before enabling any billing.

## Toolchain, locks and supply chain

- Node follows `.node-version` (26.13.0); pnpm is 10.34.9, matching `packageManager`.
- Python is pinned to 3.12.16; uv is 0.13.6. Root `tool.uv.required-version` prevents
  accidental use of another uv version. Backend gates also verify Python against
  `.python-version`. Update the corresponding setup-action inputs with intentional
  toolchain changes; do not silently upgrade application dependencies.
- pnpm installs use `--frozen-lockfile`; uv synchronization uses `--locked` and is
  checked afterward. Neither workflow resolves newer dependency versions.
- pnpm caches package content keyed by `pnpm-lock.yaml`, not `node_modules`. uv caches
  downloads/builds keyed by lock/manifests; virtual environments are recreated.
  uv cache writes occur only on push runs. PR cache scoping must never be bypassed
  by a privileged follow-on workflow.
- All `uses:` entries pin immutable 40-character commit SHAs, with release comments.
  Sources were verified in the official repositories: checkout 7.0.1, setup-node
  7.1.0, pnpm/action-setup 6.1.1, setup-uv 10.4.0 and upload-artifact 7.0.2. These
  actions use the Node 24 action runtime supported by current hosted runners;
  this is separate from the application's Node 26 runtime.
- setup-uv requires a known installer checksum. Gitleaks 8.30.1 and actionlint 1.7.12
  are downloaded from upstream releases and SHA-256 checked before execution.
  `.github/ci-tools.json` records the Linux x64 and Windows x64 archive pins.
  Tool binaries remain under ignored `.ci-tools/`; no global install is performed.

Review upstream release notes, action code/provenance and checksums when updating
pins. The checker CLI is used directly, so no Gitleaks action license key or external
paid security service is required.

## Integration lifecycle and data safety

Use `pnpm run test:integration` locally and in CI's equivalent Python command. It
creates a new UUID-named `lockin-ci-...` Compose project from the unchanged base
`compose.yaml` plus `compose.ci.yaml`. The overlay inherits the exact existing image
versions and digest pins; it substitutes tmpfs storage and disables restart policies.
It requires Docker Compose 2.24.4+ for `!override`; the verified local Compose is 5.6.0.

The runner generates three unrelated temporary passwords in an ignored `.ci-state/`
file (mode 0600 on POSIX). It never copies developer `.env` values. Explicit child
process environment overrides and removal of inherited libpq `PG*` settings prevent
provisioning or tests from using developer or
production connection URLs. Docker assigns free, loopback-only host ports, avoiding
5432/6379 conflicts. A new `lockin_test_ci_<uuid>` bootstrap database and the existing
fixture's separate `lockin_test_<uuid>` database exist only in that isolated instance.

The runner invokes the existing least-privilege provisioner, applies revision 0001,
checks Alembic consistency, verifies authenticated PostgreSQL/vector/Valkey and
application readiness, then runs **all** API tests selected by `-m integration` with
`LOCKIN_RUN_INTEGRATION=1` and warnings as errors. It validates JUnit output: at least
100 tests must be present, and every test must pass with zero skips/errors/failures.
A missing report, empty selection or skipped fixture cannot produce a green gate.

A `finally` block stops/removes only the newly owned containers/network and removes
its generated credential/state files. An `always()` workflow step retries cleanup
on command failure. Ownership markers and strict project/path validation prevent
cleanup from targeting `lockin-local` or arbitrary paths. No named volume is attached,
and no volume-deletion or pruning operation is issued. Losing the CI tmpfs database
on removal is intentional; existing developer databases and volumes are untouched.
Abrupt hosted-runner loss relies on runner disposal as the final isolation boundary.

If cleanup itself fails, owned state remains for retry:

```text
uv run --no-project --python 3.12.16 python -m scripts.integration cleanup
```

The legacy direct `LOCKIN_RUN_INTEGRATION=1 pytest ...` command from Task 003 remains
available for explicitly selected local infrastructure and retains its test databases.
It is not used by CI. Prefer the isolated command for ordinary regression checks.

## Security and reports

- Workflow permission is only `contents: read`; checkout does not retain credentials
  or modify global Git safe-directory settings. No repository secrets or OIDC are used.
- Fork pull request code runs only on disposable hosted runners without privileged
  credentials. There is no `pull_request_target`, privileged `workflow_run`, self-hosted
  runner, automatic publishing or deployment job.
- Event-controlled PR titles, branch names and bodies are never interpolated into
  shell commands. Scripts use argument arrays rather than constructing shell commands.
- Gitleaks extends every default rule and scans full Git history, plus versionable
  working files in a temporary snapshot that excludes ignored files. Inline bypass
  comments are disabled. Output is fully redacted. The one allowlist is restricted
  to the exact **public Valkey image tag** in the existing infrastructure guide,
  which generic-api-key misidentified; no credential or entire file is excluded.
- pnpm audit and OSV checks fail on findings. OSV inspects all registry packages in
  `uv.lock`, including platform-specific packages, and fails closed on network errors,
  incomplete responses or pagination. Audits do not prove a dependency is safe.
- Unit and integration JUnit XML plus public advisory JSON are uploaded from explicit
  file allowlists for seven days. No `.env`, `.ci-state`, database dump, full container
  inspection, dependency directory or raw secret-scanner report is uploaded. Integration
  logs/reports redact generated credentials; a detected report leak fails the gate.

PR code can propose changes to CI itself. Read-only tokens do not replace review:
protect workflows, checker scripts, scanner configuration, manifests, lockfiles and
infrastructure through code-owner review after maintainers/teams are defined.

## Portable local commands

From a checkout containing the merged foundation, with the pinned Node/pnpm and uv
available (use `pnpm.cmd` in PowerShell if execution policy blocks `pnpm.ps1`):

```text
pnpm run setup:dev
pnpm run infra:up
pnpm run dev:web
pnpm run dev:api
pnpm run check:web
pnpm run check:api
pnpm run test:integration
pnpm run check:workflows
pnpm run check:secrets
pnpm run check
pnpm run infra:stop
```

Run web/API servers in separate terminals. `setup:dev` installs frozen frontend and
locked backend dependencies. Application startup still needs the local configuration
and explicit role provisioning documented in database-access.md. Isolated integration
requires Docker but no developer credentials or existing infrastructure volumes.
`infra:stop` retains developer data. `check` combines every engineering gate and
requires network access for advisory/tool downloads. No command changes global PATH,
execution policy, Git history or remote repository settings.

Geist and Geist Mono are now self-hosted through `next/font/local`, retaining their
existing CSS variables, typefaces, weights and display behavior. The font assets, SIL
Open Font License and immutable upstream provenance are versionable under
`apps/web/src/app/fonts`. Production builds no longer download Google Fonts.
`.gitattributes` enforces LF for text and preserves binary font/image bytes; no index
renormalization is performed automatically.

## Troubleshooting

- Lock mismatch: update the appropriate lock intentionally, inspect the diff and
  rerun a frozen/locked install. Do not weaken the CI install flags.
- Advisory service unavailable: retry after checking upstream/network health; the
  job must remain failed until a complete inspection succeeds.
- Secret finding: investigate redacted rule/path metadata privately. Rotate real
  exposed credentials and review history handling. Never print the value or add a
  broad allowlist to obtain a pass.
- Integration skip/zero tests: check the opt-in flag and test selection. JUnit
  validation intentionally fails either case.
- Docker missing/wrong OS: make the existing Linux daemon available. On Windows,
  the runner checks the standard per-user Docker Desktop location without changing
  PATH. Do not point integration at an existing developer database instead.
- Cleanup failure: preserve `.ci-state` and retry the owned cleanup command. Never
  delete or prune unrelated containers, databases or named volumes.
- Pytest permissions: gates use unique temporary base directories and disable the
  shared pytest cache; do not change ACLs.
- Tool checksum mismatch: investigate upstream metadata; never bypass verification.
- Actionlint on Windows: YAML/expression checks run natively. ShellCheck runs too
  when installed (normally available on Ubuntu hosted runners); its absence is
  explicitly reported, not represented as successful shell analysis.

## Recommended branch protections and review

Apply manually to **both main and develop**, after the first remote runs exist:

1. Require pull requests and the four named checks in the table above; require the
   branch to be up to date, or enable a merge queue with these checks.
2. Require at least one approving review, dismiss stale approvals after new commits,
   require approval of the latest push and resolve review conversations.
3. Define CODEOWNERS for `.github/`, `scripts/`, scanner configuration, manifests,
   lockfiles, Compose files and migrations; require those owners' reviews.
4. Block force pushes/deletion and minimize bypass privileges, including administrator
   bypass where the repository plan supports enforcement.
5. Review permissions/triggers, dependency and image changes, transaction/security
   effects, test evidence and migration impact before approval. A PR cannot approve
   its own weakening of security gates without trusted human review.

Select the exact check names from actual remote executions. No branch protection,
repository permission or billing setting was changed by this task.

## Deployment boundary and verification status

Future deployment should use separate reviewed workflows, protected environments,
short-lived credentials, immutable release artifacts and migration/recovery plans.
No deployment or paid hosting is authorized or implemented here. Import/review the
original product schema before domain migrations or product features begin.

The CI configuration was exercised locally in a fresh detached worktree based on
merged foundation commit `6f761a3`, with newly created `.venv` and `node_modules`, no
developer `.env`, and fresh isolated containers. Package download caches were reused;
existing dependency directories, developer credentials and volumes were not reused.
The final engineering report records results and any branch/application blockers.
GitHub-hosted workflow execution remains pending until a developer commits/pushes
these changes and opens an appropriate PR. Local checks are not remote CI success.

## Task 003.2 local verification record

Verified in the isolated merged-foundation worktree on 2026-11-29:

- Fresh frozen frontend install and fresh locked Python environment succeeded.
- ESLint, route type generation, TypeScript and production build passed with local
  font assets. npm audit reported zero vulnerabilities across 443 dependencies.
- The final backend command passed 71 unit/contract/helper tests with warnings as
  errors and zero skips. The original 51 non-integration tests are preserved; 20
  helper cases cover no-skip reports, incomplete audits, checksum rejection, secret
  redaction, inherited libpq isolation and cleanup ownership/failure handling.
- All five real tests passed in a fresh isolated PostgreSQL/Valkey instance with
  generated credentials. Migration consistency, vector and application readiness
  passed. Normal cleanup removed owned resources; an intentional test-command fault
  independently verified failure-path cleanup and unchanged named-volume inventory.
- Ruff lint/format and mypy passed. Frozen/locked validation and 80-package installed
  compatibility passed. OSV found no advisories for 81 locked registry packages.
- Actionlint validated all four workflows. Windows has no ShellCheck, so only its
  unavailable shell-analysis component was explicitly omitted locally; Ubuntu CI
  runs it when available. GitHub Actions itself has not been executed remotely.
- Gitleaks initially flagged the published Valkey image tag in historical docs.
  The exact path/match/rule exception resolved that false positive. Full history
  and a snapshot of versionable working files then scanned without findings.
- An initial sandboxed uv lock check could not access the default cache; the full
  normal-permission backend gate passed. An exploratory mypy invocation without
  application source roots reported missing package typing; the complete documented
  source-set invocation passed without ignoring missing imports.

The primary branch was found at initial commit `a81b396`, while the merged foundation
exists at `origin/main` (`6f761a3`). No merge, reset, checkout, stage, commit or push was
performed on that branch. CI implementation and clean verification were prepared in
an isolated detached worktree, with a reviewable patch for application after the
working branch includes the foundation. Branch protection and hosted CI execution
remain explicit developer actions.

Upstream action and checker sources:
[checkout](https://github.com/actions/checkout/releases/tag/v7.0.1),
[setup-node](https://github.com/actions/setup-node/releases/tag/v7.1.0),
[pnpm setup](https://github.com/pnpm/action-setup/releases/tag/v6.1.1),
[setup-uv](https://github.com/astral-sh/setup-uv/releases/tag/v10.4.0),
[artifact upload](https://github.com/actions/upload-artifact/releases/tag/v7.0.2),
[actionlint](https://github.com/rhysd/actionlint/releases/tag/v1.7.12),
[Gitleaks](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1).

## Task 005.2B integration selection

The real-test gate now requires ten named test identities (five infrastructure and five
graph tests), at least ten passing results, and zero skips/errors/failures. Required graph
names cover integrity/atomicity, permission reruns, opposing edges, lifecycle races and
exact limits. Future test additions must extend this identity contract deliberately.

## Task 005.3B required test identities

The isolated gate retains the ten Task 005.2 identities and additionally requires
seven identity identities: atomic_provisioning, lifecycle_and_epochs, database_constraints,
runtime_denial_and_rls, provisioner_rerun, concurrent_provisioning_and_epoch and
migration_cycle (each prefixed test_identity_). At least seventeen cases and every
required name must pass, with zero selected skips/errors/failures. Test-only grants
that isolate RLS from ACL denial are transaction-local and rolled back in the owned
disposable database; no permissive policies or production identities are created.

## Task 005.3C.2 required integration inventory

The runner now requires all 41 exact JUnit identities: the 17 prior foundation,
graph and identity cases are retained verbatim, plus 24 consent cases. Both explicit
race/lifecycle orders and all five denied-account states are required independently.
See the executable allowlist in `scripts/integration.py` and
[implementation report](task-005.3C.2-report.md). New cases cover schema constraints,
policy replacement/latest semantics, exact/conflicting replay, concurrent replay and
grants, withdrawal races, lifecycle serialization, failed SQL/savepoints/timeouts,
database-assigned values, append-only/overflow, ACL/RLS, reprovisioning and migration
cycles/metadata. Engineering tests prove an unrelated passing test cannot substitute
for a missing identity while meeting the minimum count. Zero skips/errors/failures
and owned cleanup remain mandatory. These are synthetic persistence security tests,
not live authenticated authorization evidence.

## Task 005.3C.3 authorization integration inventory

The exact executable allowlist now preserves all 41 prior identities and adds 19 authorization identities, requiring at least 60 passing real PostgreSQL results and zero skips. Added cases cover ownership/default denial, all five unavailable-account cases, epoch/consent composition, same-backend reuse, installation/cleanup faults, checkout/reset faults, prematurely ended/failed transactions, lifecycle lock contention, checkpoint RLS/forgery, column/owner/FORCE behavior and fence/reprovisioning. See scripts/integration.py and the [report](task-005.3C.3-report.md).

## Task 005.3C.3.2 required security regressions

The executable inventory preserves all 60 prior exact identities and adds 30 transaction-security identities, requiring at least 90 passing PostgreSQL cases with zero skips/errors/failures. These cover shared/external Sessions, all physical boundaries and savepoint interference, unexpected and interruption exceptions, partial installation/verification mismatch, continuation denial, discard/sanitation failures, primary-error preservation, nested service savepoints, anonymous denial and rollback of writes after forbidden premature commits. See the [remediation report](task-005.3C.3.2-report.md). The earlier 60-case addition remains historical context, not the current minimum.

## Task 005.3D.2 campus integration inventory

The executable inventory preserves all 90 prior exact identities and adds 10 campus
identities, requiring at least 100 passing PostgreSQL cases with zero skips/errors/failures.
These cover institution CRUD/constraints/lifecycle/retirement, membership FK/constraints/partial
uniqueness, multi-institution affiliations, revocation and rejoin history, activation
timestamp preservation, parent-status gating without cascade, effective affiliation
evaluation, bounded pagination/filtering, rollback/savepoint isolation, concurrent
creation/races, runtime denial/provisioner rerun, and `0001->0006` migration cycles.
See `scripts/integration.py` and the [report](task-005.3D.2-report.md).

## Task 005.4.2 required role test inventory

The isolated gate preserves all 100 prior exact identities and adds eight role-template identities, requiring at least 108 real PostgreSQL passes with zero skips/errors/failures. The executable names cover schema, lifecycle, graph binding, optional skills, concurrency, transactions, permissions/reprovision and migration consistency. Engineering tests prove an unrelated pass cannot replace any required role identity. All prior 293 unit/engineering cases are retained. See [report](task-005.4.2-report.md).

## Task 005.4.3 content identity inventory

The isolated gate retains all 108 previous PostgreSQL identities and adds 11 exact content identities, minimum 119 passes with zero skips/errors/failures. Coverage includes schema, eight kinds, objectives/maps, version lifecycle, atomic updates/references, concurrent allocation/editing, papers, listing, transactions, permissions and migration consistency. Engineering tests reject substituting unrelated passes for any content identity. All prior 354 unit/engineering cases remain. See [report](task-005.4.3-report.md).

## Task 005.4.4 governance identity inventory

All 119 previous required PostgreSQL identities remain verbatim; 12 governance identities extend the minimum to 131, zero skips/errors/failures. They cover schema, reviewer eligibility, review history, material fingerprints/edit invalidation, asset/assessment contracts, replacement/restoration, reference/graph/license gates, races, learner projection exclusions, transactions, fences and migration consistency. Engineering tests reject missing identities and preserve original domain ownership/import direction. All prior 446 unit/engineering cases remain. See [report](task-005.4.4-report.md).

## Task 005.7A batched integration gate and planning inventory

**Why batches:** the full PostgreSQL gate approached the fixed 600 s per-subprocess
timeout, so `integration.yml` now runs whole test modules in deterministic batches:

| Batch | Modules |
| --- | --- |
| `intelligence` | mastery, revision |
| `learning` | student learning, assessment, governance, roadmap, content, roles |
| `platform` | authorization, operations, graph, infrastructure, consent, campus, identity, curriculum |
| `planning` | planning, career switching |

**How the partition is checked:**

- `scripts/integration.py` collects the real `-m integration` inventory and checks the
  partition before any batch runs.
- It rejects:
  - unassigned, duplicate or empty assignments;
  - modules without collected tests;
  - duplicate node identities;
  - any union that differs from the collection;
  - required names missing from the collection.
- `python -m scripts.integration verify-partition` prints the partition.

**How a batch runs:**

- Each batch is a fresh isolated `lockin-ci-<uuid>` project with its own provisioning,
  migrations, smoke checks and cleanup.
- Each batch writes `reports/integration-<batch>.xml`. That report must equal the
  batch's expected inventory exactly and contain that batch's required names.
- The 600 s per-subprocess timeout and the 15-minute job limit are unchanged.

**Workflow:** a matrix job "Infrastructure integration (`<batch>`)" runs with
`fail-fast: false`. An aggregate job keeps the original required-check name,
**Infrastructure integration**. It runs `if: always()` with `permissions: {}` and
succeeds only if every matrix job succeeded. Actions stay pinned to reviewed SHAs.
The batch name reaches the shell only through an environment variable. There is no
`pull_request_target`.

**Locally:** `pnpm run test:integration` runs every batch sequentially, merges the
reports into `reports/integration.xml` (all reports must be present, and the merged
set must equal the collection) and writes `reports/integration-timings.json`.

**Inventory:** Task 005.7B preserves 289 PostgreSQL identities and adds
32 career-switch cases in the planning batch. Task 005.7C preserves those 321 and adds
34 curriculum cases in the platform batch. Task 005.7D preserves those 355 and adds
22 readiness cases in the planning batch. The gate requires exactly 377 collected
and reported identities with zero skips, errors or failures.
See [Task 005.7D](task-005.7D-report.md) for measured durations.

**Branch protection:** this task changed no remote setting. Because the aggregate
check keeps the old name, an existing required check "Infrastructure integration"
continues to gate merges. The per-batch check names are new; the repository owner
should confirm the required-check list on `main` and `develop` after the first
remote run.
