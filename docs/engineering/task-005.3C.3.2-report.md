# Task 005.3C.3.2 — authorization transaction security remediation

5 December 2026, Asia/Calcutta. NFR-01/03/06. Explicit developer approval covers
only the two reviewed synthetic transaction-context findings, related tests and
derived security documentation. Operational authentication/private access remains
disabled. No stage, commit, push, merge, branch change or institution work occurred.

## Starting branch, index and preservation baseline

Branch: `feature/authorization-foundation`.
HEAD: `2e56e6f37afb0abed50acbad35fdc4ec91a0f609`.
The index was empty. Exactly 19 changed/new versionable files were present; all
existing uncommitted work was retained. A raw-byte SHA-256 inventory covered all
226 existing versionable files. Preflight verified the previous JUnit evidence:
212 unit/engineering and 60 PostgreSQL passes, zero skips/errors/failures, eight
mapped domain tables, five migrations through 0005, all 17 original source hashes
and the approved minimatch 11.0.10 lockfile.

Read root instructions, current context/service/tests, native engine/session
configuration, [authorization architecture](../architecture/authorization-foundation.md),
[original authorization report](task-005.3C.3-report.md),
[dependency checkpoint](task-005.3C.3.1-checkpoint.md),
[dependency report](task-005.3C.3.1-report.md), current integration inventory and
the applicable engineering/security/requirement guidance.

Complete starting working-tree inventory, with before-remediation SHA-256:

| Existing changed/new path | Starting raw SHA-256 |
| --- | --- |
| apps/api/src/lockin_api/authorization/__init__.py | `538cd17f32e1af5b798a2274753461c795d705255b66de82ca4cbafd01cff5ee` |
| apps/api/src/lockin_api/authorization/context.py | `70d6a13a4616c30dfe523cedc14c8d50877912a90b18fd52a82c8360f2592257` |
| apps/api/src/lockin_api/authorization/service.py | `24be6a22ff52f1bb2e4cd6cffb6c56f5b95e351bb8ecb974dae2abefee094458` |
| apps/api/tests/test_authorization.py | `b995868feaea6a70de03964c9ec9b43878af539ed7a0cc2949aab5542b295230` |
| apps/api/tests/test_authorization_integration.py | `e38176324d231a491270b03838a7c9a7415697fc4971020f9583b568081541ea` |
| docs/README.md | `02a55abde18bd3eead43da87a86444c30d64145bd42a30583a47ac9545c3dd75` |
| docs/architecture/authorization-foundation.md | `14811e9eeb5c74061769674ec7bb3cce4f7bafdef0042d31d0f7334c8cb77487` |
| docs/architecture/security-architecture.md | `f20f251f88ea0dd184cbb2857ee4f334a9ec8eba093d11ddfd42b4fe2f8eda8e` |
| docs/decisions/decision-register.md | `50cd2deae4e34f77c8cf7eba4a41038107bd6c177bb766909e50d0c196c5819e` |
| docs/engineering/ci-cd.md | `e0501da88c20aa71630492ae4a0126b628a11f2d5cb8efd33f4d2ae53edb36d9` |
| docs/engineering/database-access.md | `cb54c60c2744ea7b0e1d9a5e0832da5704f3b2cd500be52875bc4d6141b62f36` |
| docs/engineering/task-005-breakdown.md | `2269d3c8aa3a6b2cfbcdd43c3a8e1a0b58f6425e6ca23120c56784c1ce432324` |
| docs/engineering/task-005.3C.3-report.md | `0d31526db8e0e224152f99cfdd0302735058efa68f5f97643836e1f7061963da` |
| docs/engineering/task-005.3C.3.1-checkpoint.md | `e57391d608f20d3a9e070f15160e03acee056b259d4daa959d540c8b701fe8d1` |
| docs/engineering/task-005.3C.3.1-report.md | `aeb969339d7468ff0f55d84283815fdc19f1b56fd597f4ad806155eb518c2176` |
| docs/specifications/TRACEABILITY.csv | `db2a4d0b819db860f453d586ab532ba57631beaa25866edc6b9fcba1eb02b995` |
| pnpm-lock.yaml | `51be6ff0155d8533d61c199bcdfd731c6af2a83cf2cfd414e7a252c1d048a926` |
| scripts/integration.py | `3f620719b14b973e4a2597fcaefbdd47668798f334f61048bf4260f37fa97194` |
| tests/engineering/test_consent_foundation.py | `4fbfe3d4d53aa34395cccf0db0e45e5a69ca5d29c71e61cdb22b83c7ed7dbc7f` |

## Independent real PostgreSQL reproduction before implementation changes

The previous review used an in-memory DBAPI double. This task independently
reproduced the defects on actual PostgreSQL 17.12 using installed, pinned
SQLAlchemy **2.1.9**, Python 3.12.16 and the existing isolated runner. No SQLite,
mock database, developer database or real student data was substituted.

Before editing context.py, six security regressions were added to the existing
integration module. The original context module still had SHA-256
`70d6a13a4616c30dfe523cedc14c8d50877912a90b18fd52a82c8360f2592257`.
The unmodified helper then produced:

| Actual PostgreSQL observation | Before-fix result |
| --- | --- |
| Two Sessions, one Connection/physical transaction | Second actor overwrote the first; second cleanup cleared the first actor while its scope remained active |
| External Connection.commit() | Accepted; cleanup used a replacement physical transaction |
| External Connection.rollback() | Accepted; cleanup used a replacement physical transaction |
| Commit followed by replacement attempt | Accepted; original physical transaction was no longer the captured one |
| Externally created savepoint | Accepted; rolling it back after scope exit restored the old actor settings |
| Unexpected ValueError during cleanup | Caller caught it and successfully ran further SQL; stale actor remained readable; connection was not invalidated |

The run failed **six new regressions**, while all **60 existing cases passed**,
zero skips, in 50.19s. The shared-session failure also exposed a transaction
deassociation warning under the unchanged warnings-as-errors policy. Sanitized
before-fix JUnit evidence is retained in ignored
`reports/task-005.3C.3.2-before.xml`; it is not a source/publication artifact.
The owned project `lockin-ci-e99acbe895cc46c892a2a4a48d140fd3` was cleaned.

## Root causes and revised ownership contract

The old helper checked a logical SessionTransaction and stored a marker in
session.info. Two Sessions could have distinct logical roots while sharing one
physical Connection transaction. External physical commit/rollback was invisible
to those logical checks. Unconditional cleanup SQL could start a replacement
transaction. A physical savepoint outside Session tracking could later roll back
the cleanup and restore settings.

The revised helper explicitly rejects unsupported Connection-bound Sessions
before actor reads or installation. Supported use is a clean explicit
Session.begin(), a single default synchronous PostgreSQL/Psycopg Engine bind,
and a dedicated QueuePool with synthetic hygiene installed. Native
create_session_factory sessions are exercised. Unbound/two-phase Sessions,
StaticPool/SingletonThreadPool, shared/external connections, custom/multiple bind
routing and externally owned transaction/savepoint control are unsupported.

The binding captures the actual Connection, physical RootTransaction, logical
Session root and underlying Psycopg driver. A connection-info marker associates
that physical root once; session.info is only an additional repetition guard.
The physical identity/activity and expected Session-owned nested transaction are
checked before SQL and cleanup. No helper recovery opens a new transaction or
reinstalls an actor after termination.

Connection begin/commit/rollback events reject forbidden completion before driver
commit. The physical driver is discarded immediately. Logical Session invalidation
is deferred until the Connection method unwinds, avoiding recursive teardown of
the same RootTransaction and the resulting deassociation warnings. Tests perform
actual profile writes, attempt premature Session/Connection commits, and verify
those writes were rolled back on a new connection.

Session.begin_nested() remains supported, including multiple lazily materialized
parents. Session after_begin events associate physical savepoints parent-first.
External Connection.begin_nested() rejects; direct release/rollback of an owned
physical savepoint is detected before subsequent SQL or cleanup and discards the
connection. Successful RELEASE, rollback after SQL errors, nested consent service
commands and unchanged actor settings are covered by real PostgreSQL tests.

Caller-owned outer commit/rollback occurs only after the helper scope ends.
A failed Session is discarded, not treated as a recoverable authorization source.

## Fail-closed cleanup and exception guarantees

The original selected-exception tuple missed ValueError and other failures.
Installation, verification, sanitation and cleanup now handle BaseException
deliberately, including interruption/cancellation. Ordinary failures retain a
stable AuthorizationError code and the original cause. KeyboardInterrupt and
CancelledError retain their original type/object.

Physical Connection invalidation, independent closure of the captured Psycopg
driver, and logical Session invalidation are attempted through ExitStack cleanup,
so another cleanup attempt still runs when an invalidation call itself raises.
Checkout/reset also independently close the driver if pool-record invalidation
fails. Tests inject Connection.invalidate and Session.invalidate failures, verify
the real driver is closed, deny further SQL, then verify a different backend PID
and empty context on subsequent checkout.

When the protected operation is already raising, that original exception remains
primary and secondary cleanup/invalidation errors remain chained. The existing
failed-SQL integration identity now asserts the original PostgreSQL division-by-zero
SQLSTATE 22012 and its secondary cleanup cause; the previous masking behavior is
intentionally corrected, not weakened. All previous test identities remain.

Useful chains are internal diagnostics. No helper logs them or serializes them
to clients. Future runtime adapters must keep error responses bounded and review
logging of causes; preserving a Python exception cause is not permission to expose
SQL/driver diagnostics or student identifiers.

If invalidation itself fails, driver closure still prevents the compromised
transaction from executing SQL. Recovery of the failed Session's interrupted
Python bookkeeping is not guaranteed; tests use explicit public teardown after
fault injection ends and never resume protected work. If every invalidation and
driver-close mechanism fails simultaneously, physical termination cannot be proven:
failed guards remain and the affected engine must be retired for investigation.
This does not claim protection against arbitrary trusted Python, direct driver
transaction calls, arbitrary SQL transaction control, GUC forgery or guard removal.

## Regression coverage and before/after evidence

All 60 previous PostgreSQL identities remain required, including all 41
pre-authorization identities. The inventory adds exactly **30** required
transaction-security cases, making a minimum/exact tested inventory of **90**.
The four new unit cases reject unsupported pool/Session configurations before SQL,
preserving every previous unit/engineering case and increasing the suite to **216**.

Added PostgreSQL identities:

- test_transaction_all_exception_paths[1-CancelledError]
- test_transaction_all_exception_paths[1-OSError]
- test_transaction_all_exception_paths[1-ValueError]
- test_transaction_all_exception_paths[2-ValueError]
- test_transaction_all_exception_paths[3-KeyboardInterrupt]
- test_transaction_all_exception_paths[3-TypeError]
- test_transaction_all_exception_paths[3-ValueError]
- test_transaction_anonymous_after_failure
- test_transaction_discard_failure_fallback[connection]
- test_transaction_discard_failure_fallback[session]
- test_transaction_external_savepoint_interference[release]
- test_transaction_external_savepoint_interference[rollback]
- test_transaction_external_session_before_install
- test_transaction_physical_boundary[commit]
- test_transaction_physical_boundary[replacement]
- test_transaction_physical_boundary[rollback]
- test_transaction_physical_boundary[savepoint]
- test_transaction_pool_unexpected_failure[checkout-OSError]
- test_transaction_pool_unexpected_failure[checkout-ValueError]
- test_transaction_pool_unexpected_failure[reset-OSError]
- test_transaction_pool_unexpected_failure[reset-ValueError]
- test_transaction_premature_commit_rolls_back_write[connection]
- test_transaction_premature_commit_rolls_back_write[session]
- test_transaction_primary_error_survives_cleanup[KeyboardInterrupt]
- test_transaction_primary_error_survives_cleanup[ValueError]
- test_transaction_shared_connection_rejected
- test_transaction_supported_service_savepoints
- test_transaction_unexpected_cleanup
- test_transaction_verification_mismatch[cleanup]
- test_transaction_verification_mismatch[installation]

Coverage includes competing Sessions and actors; rejection before installation;
physical commit/rollback/replacement and savepoint interference; ValueError at first
and partial installation and cleanup; TypeError/OSError/KeyboardInterrupt/cancellation;
verification mismatch; caught-error continuation denial; backend replacement;
independent invalidation fallbacks; sanitation faults; primary-error retention;
native service-owned savepoints; anonymous RLS denial after failure; and rollback
of writes after forbidden commits. Assertions inspect real driver.closed,
Connection.closed/invalidated, failed subsequent SQL, pg_backend_pid and GUC/RLS
results rather than only observing an exception.

SQLAlchemy reports invalidated=False once some Connection objects are fully closed.
The security proof is immediate physical driver closure plus unusable old Session/
Connection and a different clean backend, not that one metadata flag must remain true.

Development run history is retained accurately:

| Run | Actual result |
| --- | --- |
| Original helper + six new regressions | 60 passed, 6 failed, 0 skips; 50.19s |
| First repaired helper, expanded coverage | 83 passed, 5 failed, 0 skips; 85.85s |
| Corrected physical callbacks/lazy nesting | 89 passed, 1 failed, 0 skips; 88.28s |
| Final full PostgreSQL gate | **90 passed, 0 failures/errors/skips; 84.21s** |

The first repaired run exposed recursive Session invalidation inside physical
commit/rollback callbacks, lazy parent-savepoint materialization, and interrupted
fault-test teardown. The second run's remaining failure was teardown of a driver
already closed by the injected invalidation failure. Callback timing, parent-first
tracking and explicit public test teardown were corrected. No warning filter,
assertion weakening, test skip or reduced gate produced the final pass.

Every run used a fresh UUID-owned disposable project and removed its resources.
The final project was `lockin-ci-5c2ac8b3fde04805a186528e8e81fe0b`.

## Full required quality gates

Commands ran from repository root using the existing pnpm 10.34.9 installation
through process-only PATH, preserving the pre-existing global shim issue:

```powershell
$env:PATH="$env:APPDATA\npm;$env:PATH"
pnpm.cmd run setup:dev
pnpm.cmd run check:web
pnpm.cmd run check:api
pnpm.cmd run test:integration
pnpm.cmd run check:workflows
pnpm.cmd audit --prod
pnpm.cmd run check:secrets
```

| Gate | Actual completed result |
| --- | --- |
| Frozen/locked setup | PASS: frozen pnpm install, locked uv sync; no dependency/lock changes |
| Frontend | PASS: lint, route type generation, TypeScript, production build and full unfiltered audit; no known vulnerabilities |
| Production-only audit | PASS: no known vulnerabilities |
| Ruff | PASS: lint; 65 files formatted; repeated after LF normalization |
| mypy | PASS: 64 source files |
| Full unit/engineering suite | PASS: **216**, zero skips/errors/failures; 90 integration deselections; 54.82s |
| Python compatibility | PASS: all 80 installed packages compatible |
| Python OSV | PASS: 81 locked packages checked, zero packages with advisories |
| Full isolated PostgreSQL suite | PASS: **90**, zero skips/errors/failures; 148 non-integration deselections; 84.21s |
| Workflow validation | PASS: actionlint YAML/expression checks; ShellCheck unavailable locally |
| Hardened history/current scan | PASS: 29 history commits, 388 history / 319 current text inputs; 24 binary exclusions per stage; 3 history / 1 current existing-config exclusions |
| Specification/documentation validator | PASS: all 17 originals and specification checks, 116 traceability rows, 272 local links; zero credential-pattern hits |
| Git whitespace / empty index | PASS |

Independent JUnit parsing verifies exact passing counts, no skip/failure/error
elements and equality of the integration names with the entire 90-name required
set. Deselections above are marker selections, not skips. The isolated runner also
verified Linux Docker mode, PostgreSQL/vector, Valkey, readiness, migrations and
owned cleanup. Its final state file is absent. No developer database, credential,
container or named volume was attached/reset/deleted; no volume deletion or pruning
was run. Existing fault tests intentionally emit sanitized pool-reset error logs;
they are passing fault-injection evidence, not suppressed warnings or test failures.

## Complete changed-file inventory for this remediation

Only seven existing versionable files change relative to the 226-file preflight,
plus this new report:

- apps/api/src/lockin_api/authorization/context.py
- apps/api/tests/test_authorization.py
- apps/api/tests/test_authorization_integration.py
- docs/architecture/authorization-foundation.md
- docs/architecture/security-architecture.md
- docs/engineering/ci-cd.md
- scripts/integration.py
- docs/engineering/task-005.3C.3.2-report.md (new)

The original 19-file uncommitted work therefore becomes a 20-file overall working
tree inventory; this is not a claim of 20 newly modified files in this slice.
New requirement/test evidence is in this report and derived security guides.
The historical traceability CSV and previous reports remain unchanged under the
explicit preservation scope.

## Final preservation and security boundaries

All **219 other preflight files** remain raw-byte SHA-256 identical. In particular:

- pnpm-lock.yaml remains `51be6ff0155d8533d61c199bcdfd731c6af2a83cf2cfd414e7a252c1d048a926`;
  minimatch 11.0.10 and unaffected 3.1.5 are unchanged.
- All manifests, uv.lock, workflow actions/permissions, security thresholds and
  hardened scanner implementation/configuration remain unchanged.
- The original authorization report, dependency checkpoint and dependency report
  remain byte-identical historical records.
- Identity, consent, graph, provisioning and permission-fence code are unchanged.
- All 17 original specification bytes/sizes/hashes match their manifest.
- All five migrations are unchanged and linear; migration head remains **0005**.
- Explicit metadata still contains **eight** domain tables.
- Private runtime/PUBLIC grants and operational private RLS policies remain zero;
  the three-table catalog SELECT allowlist and provisioning fence are preserved.
- No provider, public protected endpoint, permanent role, SECURITY DEFINER
  interface, table, migration, production RLS/grant or real student data was added.

Permission-fence/provisioner tests execute in disposable PostgreSQL. This report
does not claim to have connected to or inspected a developer/production database.
No migration credential enters FastAPI request handling.

## Remaining limitations and publication recommendation

These changes repair a synthetic transaction boundary, not authenticated identity.
Custom PostgreSQL settings remain forgeable under arbitrary SQL. Live provenance,
session/epoch revocation, operational resolver/locking privileges, policy activation
and other previously documented authentication/privacy blockers are unchanged.
No institution membership development or other next slice has begun.

The first post-report normal secret-gate invocation failed closed with the generic
completion error and no detailed cause. A report-only scan then passed with full
probe coverage. A full diagnostic invocation of the unchanged scanner also passed:
29 history commits, 388 history text inputs, 320 current text inputs, 24 binary
exclusions per stage and the existing three history/one current configuration
exclusions. The diagnostic wrapper printed only a fixed ScanError code on failure;
it changed no scanner rules, inputs, limits or success criteria. No cause for the
earlier failure was established, so it is recorded as unexplained, not dismissed.
The normal secret gate is rerun after this final report edit.

The changed source passes the completed local gates. Specification/link validation
is run once this report exists; after recording its result, the hardened scanner
and documentation validator are rerun after the final report is written, followed
by another preservation/whitespace check. The final handoff records those latest
rerun verdicts without rewriting this report afterward.

Recommend independent developer review once those final report checks pass. No
remote workflow success, merge, publication or production activation is claimed.

