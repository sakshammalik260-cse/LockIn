# Task 005.3C.3 — synthetic authorization foundation

5 December 2026, Asia/Calcutta. Developer review report. Synthetic internal work
only; operational authentication and private-data access remain disabled.

## Starting state and preflight

Starting branch `feature/authorization-foundation`, HEAD
`2e56e6f37afb0abed50acbad35fdc4ec91a0f609`. Working tree and index were clean.
Fresh `git fetch origin develop` succeeded; HEAD...origin/develop was 0/0.
HEAD merges consent persistence and scanner remediation (f8993800 and 7a8a82e5),
following identity foundation 1915ebe3. No stage, commit, push, merge or branch
change was performed by this task.

Read root instructions, canonical index/traceability/decisions, checkpoint,
identity/consent/remediation reports, original contract excerpts and canonical
PRD/SDD transcriptions, ownership/migration registries, session/engine/permission
code and existing persistence services/tests. Original source integrity and
transcriptions were verified by the existing specification validator. An initial
inspection assumed a register_models function; corrected inspection imports the
actual explicit model registration module and verifies eight mapped domain tables.
AST inspection confirms exactly linear 0001 through 0005.

Mandatory preflight completed before implementation:

| Gate | Actual result |
| --- | --- |
| Existing backend gate | 189 passed, 41 deselected, zero skips, 146.33s; Ruff/mypy passed; 80 installed packages compatible; OSV checked 81 locked packages, zero advisories |
| Existing isolated PostgreSQL gate | All 41 exact required identities passed, zero skips, 101.85s; permission denial, migrations, provisioning, vector/cache/readiness passed; owned cleanup succeeded |
| Hardened scanner | Passed: 29 history commits, 388 history text inputs, 310 current text inputs; 24 binary exclusions per stage, 3 history / 1 current existing configuration exclusions |
| Specification/document validator | All 17 original hashes/byte lengths, 61 source tables, 103 operations, 110 schemas, 116 traceability rows and 249 local links verified |

The global pnpm.cmd shim referenced missing Corepack files. No global repair was
attempted. Initial uv commands also lacked sandbox cache-lock access; authorized
normal-permission runs succeeded. Existing pnpm 10.34.9 under the user's npm
installation was later located and selected through process-only PATH. Node remains
26.13.0, Python 3.12.16 and uv 0.13.6. Docker was absent from PATH; the existing
isolated runner found the standard per-user Docker Desktop installation, checked
Linux mode and used only fresh UUID projects/tmpfs storage.

## Scope, actor and decisions

The [authorization architecture](../architecture/authorization-foundation.md) defines
the complete actor contract, role/capability and permission matrices, transaction
semantics, trust boundaries and activation blockers. Explicit authorization approves
only this synthetic subset of checkpoint C5–C7/C10; no operational C8/C9 activation
is implied. No dependencies, lockfiles, database models, migrations or original
specifications were added or changed.

ActorContext contains UUID, persisted AccountStatus, auth_epoch, validated immutable
roles and derived capabilities. It excludes provider claims, email, credentials and
tokens. Malformed/unsupported/missing structural values reject. Frozen objects do
not prove authentication. The persisted synthetic loader is an internal test boundary,
not a production UUID-to-user resolver. There is no request integration.

| Role | Capabilities |
| --- | --- |
| student | own_profile_read; own_consent_history_read |
| author, reviewer, admin, campus | None; additional student role confers only the two own-resource capabilities |

Flow: require explicit clean transaction; reread/lock persisted account and roles;
deny unavailable/inactive or mismatched authority; require supported operation and
capability; load actual persisted resource owner; require same owner; evaluate any
additional synthetic purpose constraints; return a boolean decision only. No client
owner/role/capability assertion is authority. Unknown resources/operations, role
modification and mapping access deny. No administrative wildcard is supplied.

The existing bounded consent command wrapper provides READ COMMITTED/savepoints
and timeouts. Parent FOR NO KEY UPDATE serializes lifecycle/epoch/consent changes
through the caller's transaction. All five unavailable-account cases deny; stale
epochs deny. No lifecycle transition or token revocation mechanism is introduced.
Independent NOWAIT contention tests verify the parent lock boundary. Multi-owner
lock orchestration, retroactive revocation of read bytes and atomic external sends
remain outside the guarantee.

Consent constraints narrow supported read decisions only. They never grant a
processing capability or resource access. Missing/withdrawn/obsolete/disabled
consent denies; production catalogue remains disabled. No downstream operation,
worker, provider call or optional processing is implemented.

## Transactions, RLS and database fence

Dedicated synthetic engines opt into checkout/reset sanitation: rollback, clear and
verify both session-level settings under autocommit, restore connection mode, discard
on error. The transaction helper rejects engines without that wrapper, requires a
caller-owned outer transaction and validates live actor facts before verified
transaction-local binding. It never commits. Anonymous binding clears both values.
Nested/repeated/switching bindings deny; later command savepoints preserve binding.
Normal scope cleanup clears/verifies settings. Installation failure, failed SQL,
premature commit/rollback and unverifiable cleanup discard the connection. Tests
check physical backend PID reuse for clean actors and replacement after faults.
Injected pool-reset failure intentionally produces SQLAlchemy's sanitized error log;
the connection is discarded and the test verifies replacement.

Disposable fixtures install only the checkpoint's exact conditional column matrix
and inline predicates on existing tables/roles, then remove policies/FORCE and
reapply the existing provisioner. Own rows are visible; cross-owner/missing/malformed/
stale/inactive context denies; column restrictions hold; owner bypass and FORCE
denial are exercised. Forged valid victim settings deliberately expose victim rows,
demonstrating that custom GUCs do not independently authenticate identity.

The parent UPDATE privilege blocker is retained: the conditional matrix cannot
perform the consent guard's parent lock. No broad app_users UPDATE grant or definer
interface is introduced. That matrix also cannot run this synthetic owner-operated
authorizer unchanged; operational command authority needs separate review.

Deployed revision head remains 0005 with eight domain tables, catalog SELECT only
on skills/graph_versions/skill_edges, zero private runtime/PUBLIC grants and zero
operational policies. Existing PUBLIC restrictions, migration ownership and all 41
previous integration identities are preserved. No developer database/volume was
attached, reset or deleted. Only owned disposable containers/network/state are removed.

## Changed-file inventory

- apps/api/src/lockin_api/authorization/__init__.py
- apps/api/src/lockin_api/authorization/service.py
- apps/api/src/lockin_api/authorization/context.py
- apps/api/tests/test_authorization.py
- apps/api/tests/test_authorization_integration.py
- tests/engineering/test_consent_foundation.py
- scripts/integration.py
- docs/README.md
- docs/architecture/authorization-foundation.md
- docs/architecture/security-architecture.md
- docs/decisions/decision-register.md
- docs/engineering/database-access.md
- docs/engineering/ci-cd.md
- docs/engineering/task-005-breakdown.md
- docs/specifications/TRACEABILITY.csv
- docs/engineering/task-005.3C.3-report.md (this report)

## Verification record

Commands run from repository root. Results below are actual local execution, not remote CI evidence.

- `pnpm.cmd run setup:dev` with process-only pinned pnpm PATH: passed frozen pnpm
  install and locked uv sync; no manifest or lock changes.
- New structural unit suite: 22 passed, zero skips, 0.18s.
- First extended isolated run: 57 passed / 3 failed, zero skips, 63.87s. Failures
  were new test-harness errors: missing-actor convenience helper dereference and
  fault probes hitting timeout settings rather than actor settings. They were
  corrected without weakening assertions; the rerun is recorded below. Failure
  cleanup removed owned infrastructure successfully.
- `pnpm.cmd run check:api`: passed Ruff lint/format, mypy (64 source files),
  212 unit/engineering tests, zero skips, 60 integration deselections, 63.76s;
  installed compatibility passed (80 packages), OSV checked 81 locked packages,
  zero advisories. Final explicit capability-allowlist refinement passed 25 targeted
  unit/engineering tests (0.63s), Ruff and mypy; final source-set mypy passed all
  64 files after strengthened integration assertions.
- `uv run --locked --package lockin-api python -m scripts.integration isolated`:
  60 passed, zero skips, 144 deselected, 65.19s. All 41 prior identities retained,
  plus 19 new required authorization identities. The final `pnpm.cmd run
  test:integration` rerun, adding genuinely unset context, savepoint RELEASE and
  precise permission-denied SQLSTATE assertions, also passed all 60 in 62.13s,
  zero skips. PostgreSQL/vector/cache/readiness, migrations and owned cleanup passed;
  .ci-state/context.json was absent afterward.
- `pnpm.cmd run check:web`: lint, route types, TypeScript and production build
  passed. The command **failed** at pnpm audit: one low-severity minimatch finding,
  GHSA-3924-r96c-gp9w, installed range >=11.0.6 <=11.0.9, patched >=11.0.10,
  through eslint-config-next / eslint-plugin-import / @typescript-eslint/parser /
  @typescript-eslint/typescript-estree. Existing dependencies/locks were unchanged.
  No upgrade, suppression or audit threshold change is authorized in this task.
- `pnpm.cmd run check:workflows`: actionlint passed. ShellCheck was unavailable;
  shell analysis was not executed locally.
- `pnpm.cmd run check:secrets`: passed full coverage, 29 history commits,
  388 history text inputs and 317 current text inputs; 24 binary exclusions per
  stage, 3 history / 1 current existing configuration exclusions. No scanner changes,
  exceptions or weakened checks were introduced. This report's final result-only
  update follows that completed scan.
- `.venv/Scripts/python.exe -m scripts.verify_specifications`: passed all 17 original
  byte hashes/sizes and specification checks, 116 traceability rows and 262 local
  links; no credential-pattern hits. Repeated after the final result-only report update.
- `git diff --check` passed; index remained empty. Static comparison against HEAD
  verified all 41 old required test identities remain, all five migrations remain
  byte-identical after Git line-ending normalization, and all manifests/lockfiles
  are unchanged. Changed text files use LF per .gitattributes.

## Threat model, limitations and next slice

Defended synthetic boundaries: malformed/missing structure, stale/inactive account
state, omitted ownership filters, unsupported privileges, consent misuse and pooled
identity contamination. SQL injection/arbitrary trusted Python or owner SQL, stolen
provider sessions, integrity-error existence leaks, unreviewed policy activation,
long-lived snapshots and external transfers remain outside these guarantees.
No compliance, provider authentication or production readiness claim is made.

Recommend a separately authorized architecture review of authenticated provenance,
session-to-epoch revocation and a narrow resolver/parent-lock command interface.
Specify exact privileges and trust contracts before operational code or grants.
Then review operational pool integration, role governance, consent activation and
notices/rights/retention. Do not reserve a policy migration number until the existing
illustrative institutions/migration plan is reconciled. Stop here for developer review.

The full repository gate is not green because the frontend dependency audit failed.
The synthetic implementation is delivered for developer review with that unresolved
audit finding; dependency remediation needs a separately authorized scope.
