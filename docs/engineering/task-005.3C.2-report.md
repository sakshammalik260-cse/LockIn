# Task 005.3C.2 - consent persistence foundation

4 December 2026, Asia/Calcutta. Developer review handoff; no commit, push, merge,
branch change, provider setup, deployment or developer database mutation is performed.

## Starting state and authorization

Branch feature/consent-foundation, starting/current HEAD
50979634ac7fbb007965f664cf71e8dff3bc744d. Explicitly authorized `git fetch origin develop`
succeeded; fetched origin/develop/FETCH_HEAD matched HEAD and identity commit 1915ebe3
is an ancestor. Only the historical C.1 checkpoint was untracked at preflight.

The developer approves checkpoint C1-C4 and the persistence portion of C10, subject
to the C.2 safeguards: one private consents table, nine exact columns, eight engineering
purpose codes, immutable injected synthetic policies, append/replay/locking semantics
and disposable tests. C5-C9, live identity resolution, operational authorization/RLS,
production policies/notices, retention, institutions and downstream features remain
unapproved. The [checkpoint](task-005.3C.1-checkpoint.md) remains unchanged historical
evidence; [deviations](consent-source-deviations.md) and the decision register record
this narrow explicit approval separately.

Initial mandatory preflight stopped when Docker's Linux engine was unavailable; no
application code was changed then. After the user started Docker and explicitly
resumed the task, docker info reported linux; isolated preflight passed all 17 old
required cases, zero skips, in 30.83s and cleaned its owned project/state. Earlier
backend preflight passed all 129 unit/engineering tests, lint/format/types, installed
compatibility and OSV. Original 17 raw hashes/byte lengths, seven mapped tables,
unchanged fence and linear 0001-0004 were independently confirmed before code edits.

## Exact database schema and migration

0005_consent_foundation has down_revision 0004, one linear head and exactly one new
domain table, lockin.consents. 0001-0004 remain unchanged. Eight domain models are
explicitly registered in shared metadata; PostgreSQL has nine lockin tables including
alembic_version at head. Source inventory remains 61 tables plus the separately
approved auth_identities extension. No other domain table, role, dependency or lock
change is introduced.

| Column | Implemented contract |
| --- | --- |
| id | UUID NOT NULL PK, server gen_random_uuid() default |
| user_id | UUID NOT NULL, named FK to app_users(id) ON DELETE NO ACTION |
| purpose | TEXT COLLATE C NOT NULL; exact eight-code CHECK |
| policy_version | TEXT COLLATE C NOT NULL; CHECK char_length 1..64 and ASCII pattern ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ |
| granted | BOOLEAN NOT NULL, no implicit default |
| revision | BIGINT NOT NULL; positive CHECK; assigned by insert guard |
| recorded_at | TIMESTAMPTZ NOT NULL, clock_timestamp() default, overwritten by insert guard |
| request_id | UUID NOT NULL; owner-scoped opaque replay key |
| expected_revision | BIGINT nullable, nonnegative when present; required for grants |

Named indexes/constraints: pk_consents; fk_consents_user_id_app_users;
uq_consents_user_purpose_revision(user_id,purpose,revision);
uq_consents_user_request(user_id,request_id); ck_consents_revision_positive;
ck_consents_expected_revision_valid; ck_consents_grant_precondition;
ck_consents_purpose_allowed; ck_consents_policy_version_bounded. The revision index
supports backward latest lookup and owner FK lookup without another redundant index.

The eight engineering identifiers are ai_personalization, ai_learning_history,
github_integration, voice_processing, peer_discovery, public_portfolio,
institution_analytics and optional_communications. They do not approve a legal basis,
notice, recipient, downstream feature or real optional processing.

The source's CASCADE owner FK becomes NO ACTION to prevent incidental history loss.
Timestamp ordering is replaced by positive per-user/per-purpose revisions; source
policy/purpose text becomes constrained. These are explicitly approved implementation
deviations, not original-source edits or indefinite retention approval.

Two schema-qualified SECURITY INVOKER functions, guard_consent_append and
guard_consent_immutable, use fixed search_path=pg_catalog,lockin, no arbitrary dynamic
SQL and no runtime/PUBLIC EXECUTE. Before insert, the database locks the parent FOR
NO KEY UPDATE, requires active persisted status and READ COMMITTED isolation, checks
grant expected revision, rejects exhaustion, assigns latest+1 and clock_timestamp.
Before UPDATE/DELETE, the immutable guard rejects the operation. Raw ordinary owner
INSERT cannot choose revision/time; the owner can still alter guards or TRUNCATE.

Downgrade 0005->0004 drops only consents and its two guard functions. It does not
restore broad grants or change catalog/vector/identity. A populated ledger downgrade
loses history and requires separate explicit approval; cycles here use disposable
synthetic tmpfs storage only. No startup DDL or migration is added.

## Service and policy contracts

consent/service.py exposes internal grant, withdraw, record, latest_event and
evaluate_effective primitives. The user UUID is a trusted synthetic test owner,
not an authenticated ActorContext. No endpoint or public DTO is implemented.

A clean active caller-owned Session with an explicit transaction is required; implicit
SQLAlchemy autobegin is rejected, including after a caller SELECT. Each
operation owns a savepoint; callers alone commit/rollback the outer transaction.
READ COMMITTED is required, with other isolation levels rejected. Commands cap
lock_timeout at 1000ms and statement_timeout at 3000ms, preserve any stricter caller
limits, and restore previous settings on success; rollback to the command savepoint
restores settings and discards failed changes. No network/provider call occurs under
locks. No total transaction deadline or throughput SLO is claimed.

Every read/write first locks the active parent account, sharing the lifecycle lock.
New grants require active known policy and exact latest expected revision (zero when
empty). Withdrawal accepts a known current/historical version, ignores a stale
nonnegative precondition but preserves its exact supplied value, and revokes the
whole purpose. It may create revision 1 without a previous grant. Distinct keys are
distinct explicit events, including repeated boolean choices. Revision exhaustion
returns a stable error before overflow; rollback may reuse the removed revision.

After structural bounds and lifecycle prerequisites, replay is checked before
current-policy or stale-revision validation. Exact owner/key/purpose/version/boolean/
precondition returns the original immutable Receipt. A changed payload, even another
purpose, produces idempotency_conflict. Replaying an obsolete grant after withdrawal,
replacement or a disabled catalogue returns history only, never a new event or an
effective authorization. No retry refreshes expected_revision.

The latest query filters by owner/purpose, orders revision DESC and takes one event,
then examines policy. It never filters by historical policy version before choosing
latest. EffectiveConsent is a separate result requiring latest affirmative event,
matching enabled current synthetic policy and active persisted account. Missing or
unavailable authority denies; invalid transaction/isolation fails explicitly. SQL
failures expose stable codes, not driver text/private values.

PolicyCatalogue and SyntheticPolicy are immutable validated dataclasses with tuple
entries. Default DISABLED_CATALOGUE is empty. Only explicit synthetic.* versions with
nonblank immutable contents are accepted for test injection. Duplicate keys, unknown
purposes, invalid versions, nonboolean active flags, mutable entry collections and
multiple active versions per purpose reject. successor() retains every historical
notice with unchanged contents and prevents retired-version reactivation. Separate
catalogues represent trusted independent fixture universes, not a production policy
transition mechanism; arbitrary trusted Python can construct another universe.
Production distributed activation/version governance remains deferred.

## Permission matrix and enforcement boundary

S/I/U/D denote SELECT/INSERT/UPDATE/DELETE. These permissions cover all five private
tables: app_users, auth_identities, profiles, user_roles and consents.

| Database identity | S/I/U/D and column grants | RLS/admin boundary |
| --- | --- | --- |
| lockin_app | none/none/none/none; no private column grants, no guard EXECUTE | All private tables enable RLS, zero policies, no FORCE; runtime cannot read/write even with a forged actor setting |
| PUBLIC | none/none/none/none; no private column or guard grants | No anonymous runtime authority |
| lockin_migrator | owner authority on all columns; constraints/triggers still apply to ordinary DML | Trusted table/function/schema owner; normally bypasses RLS, can alter/drop guards/tables; never in request handling |
| Bootstrap administrator | superuser authority, explicit local provisioning only | Can bypass/alter protections; never used as runtime or service actor |

Existing catalog SELECT remains exactly skills, graph_versions and skill_edges.
No migration-history access, new role/membership, privileged request pool, definer
interface, operational policy or actor session setting is introduced. The existing
fence/provisioner is unchanged and removes accidental private table/column/function
grants on repeat execution.

Database guarantees are scalar/FK/unique constraints, parent locking, active lifecycle,
READ COMMITTED check, grant precondition, generated revision/time and UPDATE/DELETE
immutability. Supported-service guarantees additionally cover validated synthetic
policy contents/current versions, exact replay and effective latest-event semantics.
Raw trusted owner SQL may insert syntactically valid unknown policies. Triggers are
not cryptographic notice/authentication validation and do not resist owner/admin
DDL/TRUNCATE or compromise. Self-supplied UUIDs in synthetic tests do not establish
student ownership authentication; role/capability enforcement remains deferred.

## Testing and actual verification

Root commands use existing Node 26.13.0, pnpm 10.34.9, Python 3.12.16 and uv 0.13.6.
The global Program Files pnpm shim fails because its Corepack target is absent.
The already installed AppData pnpm 10.34.9 package was invoked through Node, with
AppData npm prepended to PATH for that process only. No global repair occurred.

| Executed command | Actual result |
| --- | --- |
| git fetch origin develop | Passed with authorized filesystem/network escalation; HEAD equals fetched develop |
| Docker info format OSType | linux after user started engine; initial unavailable-engine failure was reported/stopped |
| pinned pnpm run setup:dev | Passed; frozen pnpm install and uv sync --locked, no dependency/lock changes |
| pinned pnpm run check:web | Passed eslint, Next type generation, TypeScript, production build and audit; no known JS advisories |
| uv run --locked --package lockin-api python -m scripts.quality backend | Passed Ruff lint/format (58 files), mypy (57 files), 154 unit/engineering tests, zero skips, 41 integration tests deselected; installed compatibility and OSV 81 locked packages/zero advisory packages |
| uv run --locked --package lockin-api python -m scripts.integration isolated | Preflight 17/17 passed, zero skips, 30.83s; first consent run 38/38 passed, zero skips, 38.37s; interim 39/39 passed in 36.99s; strengthened 41/41 passed in 39.40s; final explicit-transaction run 41/41 passed in 38.73s, zero skips |
| uv run --no-project --python 3.12.16 python -m scripts.ci_tools workflows | Passed actionlint; existing ShellCheck-unavailable warning |

All real tests use fresh lockin-ci UUID Compose projects, generated unrelated
credentials, random loopback ports, pinned images and tmpfs. The runner rejects
named volume attachment and cleans only its owned resources in finally. Legacy
retained fixture databases exist only inside those disposable instances; their
instances are removed, and no developer database/container/volume is targeted.

New tests cover schema/constraints, grant/withdrawal and first withdrawal, latest
policy replacement, retired withdrawal, default denial, historical replay after
replacement/disable, payload conflicts, owner-key scope, simultaneous identical and
conflicting requests, concurrent stale grants, both forced grant/withdrawal orders,
both lifecycle serialization orders, every denied account state, outer rollback,
nested savepoint rollback, unsupported isolation, dirty-session/autobegin rejection, generated
revision/time, append-only DML, overflow, ACL/RLS/forged context, reprovisioning and
migration cycles/metadata. Lock-order tests observe pg_blocking_pids on independent
backends before releasing the first writer; they do not use arbitrary sleeps.

All 17 prior required test identities are unchanged. Only exact head/table-count
expectations expand for the newly authorized table. The runner requires every exact
new case, including parameterized orders/states, and rejects missing names regardless
of total count; engineering tests replace a required case with an unrelated pass to
verify that failure. Existing skip/error/failure rejection and cleanup gates remain.

Synthetic unit-of-work timing on the first consent run: grant/replacement/withdrawal
0.305561s. These are local observations including multiple statements/validations,
not production percentiles or throughput guarantees. The final measured lock-failure
and regression observations are recorded below after execution.

## Remaining risks, disabled features and next scope

No regulatory compliance, age assurance, lawful retention duration, external erasure,
production consent notice or live token/session revocation is claimed. Append-only
person-linked history still needs a legally reviewed retention/erasure design.
Synthetic catalogue contents are not student consent. The ledger is not a statutory
registered Consent Manager. Optional purpose defaults remain disabled.

No authentication provider, token processing, ActorContext, operational authorization,
RLS policy, public consent API/frontend, institution/membership, privacy request,
audit/outbox/worker, AI/GitHub/voice integration, paid resource or real student data
is implemented. Core processing is not indiscriminately gated by optional consent.

Recommend separately authorized C.3 for minimal provider-independent synthetic actor
validation, authorization predicates and transaction/pool context cleanup tests.
Keep operational private access denied until trusted identity resolution, session
revocation, capability policy and pool reset are reviewed. The current runtime cannot
acquire parent row locks without extra UPDATE authority; do not grant account UPDATE
just to make consent writes run. A narrow reviewed command boundary and its exact
trust/grants need separate approval. Forgeable PostgreSQL settings alone never provide
independent authenticated identity. No next migration number/provider/role is reserved.

## Final verification and changed-file inventory

Final real gate: **41 passed**, zero skips/errors/failures, 38.73s, with 122
non-integration tests deselected. All 17 original identities plus 24 consent cases
are enforced. Both new conflicting-key orders and direct SQL lifecycle denials pass.
The final backend gate passes 154 unit/engineering tests, zero skips, in 1.88s;
41 real tests deliberately deselected. Ruff (58 files), mypy (57 files), locked
compatibility and OSV (81 packages/no advisory packages) pass.

Fresh head migration, full base downgrade/re-upgrade, 0005->0004->0005/repeated head
and existing identity/graph cycles passed with empty Alembic metadata differences.
Vector 0.8.7 and existing identity/catalog schema/data preservation assertions passed.
Final synthetic timing observations: grant/replacement/withdrawal unit 0.345650s;
caller-bounded lock failure 0.068158s; graph exact-limit publish 0.415346s; 25 graph
mutation batches plus publish 15.325749s; graph held-parent timeout 1.001786s. These
are local synthetic measurements, not performance acceptance thresholds or SLOs.

Static preservation checks pass: all 17 original sizes/raw SHA-256, 0001-0004 after
Git line-ending normalization, 16 protected manifests/config/fence files unchanged,
exactly eight domain tables, one 0005 head, 61 source entities with every original
SQL definition unchanged, separate auth_identities extension, 25 migration slices
covering 62 unique domain tables and consistent JSON/CSV owner/migration status.
Branch/HEAD unchanged, index empty. No owned temporary CI state remains after each
successful run; final UUID-label inspection confirms no owned containers/network remain and the
generated .ci-state/context.json is absent. Developer resources were never attached.

Initial implementation lint/type findings were corrected before gates passed. A
derived-document update used Windows' default decoding and failed; only this task's
partial edits were restored from HEAD and reapplied using explicit UTF-8. Final
review removed the duplicate block and preserved original Unicode. No developer
changes or original specifications were discarded. No failing gate was suppressed.


Complete versionable changed/new file inventory (including the pre-existing untracked
C.1 checkpoint, retained unchanged as historical evidence):

- `apps/api/src/lockin_api/consent/__init__.py`
- `apps/api/src/lockin_api/consent/models.py`
- `apps/api/src/lockin_api/consent/policy.py`
- `apps/api/src/lockin_api/consent/service.py`
- `apps/api/src/lockin_api/db/models.py`
- `apps/api/tests/test_consent.py`
- `apps/api/tests/test_consent_integration.py`
- `apps/api/tests/test_graph_integration.py`
- `apps/api/tests/test_identity_integration.py`
- `apps/api/tests/test_integration.py`
- `database/migrations/versions/0005_consent_foundation.py`
- `database/schemas/README.md`
- `database/schemas/domain-ownership.csv`
- `database/schemas/domain-ownership.json`
- `database/schemas/domain-ownership.md`
- `database/schemas/entity-registry.json`
- `docs/README.md`
- `docs/decisions/decision-register.md`
- `docs/engineering/ci-cd.md`
- `docs/engineering/consent-source-deviations.md`
- `docs/engineering/database-access.md`
- `docs/engineering/database-migrations.md`
- `docs/engineering/domain-migration-plan.json`
- `docs/engineering/domain-migration-plan.md`
- `docs/engineering/task-005-breakdown.md`
- `docs/engineering/task-005.3C.1-checkpoint.md`
- `docs/engineering/task-005.3C.2-report.md`
- `docs/specifications/TRACEABILITY.csv`
- `scripts/integration.py`
- `tests/engineering/test_consent_foundation.py`

Documentation validation passed with all 17 originals, 61 source tables, 103
operations, 110 schemas, 116 trace rows, 248 global local-link checks and zero
credential-pattern hits. Additional changed-file audit passed: all 30 versionable
changed/new files decode as UTF-8, have no trailing whitespace and have final newlines;
113 relative Markdown links resolve. git diff --check passed.

Secret gate initially returned exit zero despite a DOCX converter encoding error and
an incomplete seven-commit scan. That result was rejected as incomplete. With
PYTHONUTF8/PYTHONIOENCODING and the existing converter supplied through process-local
Git configuration (including -X utf8), the complete gate scanned 11 history commits
and the current versionable source with no leaks and no converter error. Scanner
rules/exclusions, global Git settings and the ignored converter were not modified.
Workflow validation passed actionlint with the existing ShellCheck-unavailable warning.
No remote workflow success or production readiness is claimed. All required gates
have actually executed; no skip/error result is treated as a pass.

The complete file inventory contains 30 versionable paths, including the C.1 checkpoint
that was already untracked and is retained unchanged. Only the other 29 are this
implementation's new/modified files. Index remains empty; branch/HEAD remain at the
verified starting state. Work is ready for developer review. No staging, commit, push,
merge, branch change, deployment or production activation was performed.

New exact required consent identities (all original 17 are preserved):

```text
test_consent_account_states[deleted]
test_consent_account_states[deletion_pending]
test_consent_account_states[missing]
test_consent_account_states[pending]
test_consent_account_states[suspended]
test_consent_concurrent_conflicting_requests
test_consent_concurrent_grants
test_consent_concurrent_identical_requests
test_consent_conflicting_request_orders[False]
test_consent_conflicting_request_orders[True]
test_consent_database_failure_savepoint
test_consent_database_generation_and_append_only
test_consent_grant_withdrawal_races[False]
test_consent_grant_withdrawal_races[True]
test_consent_idempotent_historical_receipts
test_consent_lifecycle_serialization[False]
test_consent_lifecycle_serialization[True]
test_consent_migration_cycle
test_consent_ordering_and_effective_policy
test_consent_provisioner_rerun
test_consent_revision_overflow
test_consent_rollback_savepoints_and_timeouts
test_consent_runtime_denial_and_rls
test_consent_schema_constraints
```
