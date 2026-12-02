# Task 005.3B - identity database foundation

2 December 2026, Asia/Kolkata. Developer authorized TASK 005.3B persistence only.
Branch feature/identity-foundation; starting HEAD a0d1b303a8ee20a247a6db17efba32ebd56034b1.
No staging, commit, push, merge, branch change or deployment is performed.

## 1. Summary and approved decisions

Implemented exactly four private tables in linear revision 0004: app_users,
auth_identities, profiles and user_roles. Permanent UUIDs, exact external identity
mapping, application lifecycle/epoch persistence, private bounded profiles, source
role vocabulary, atomic synthetic provisioning and no-policy RLS are implemented.
Approval is narrow: provider, session, consent, retention, institutions, production
operations and authenticated actor authorization remain unapproved/deferred.

The earlier Task 005.2 integration blocker is resolved in starting HEAD. Existing
skill graph models, guards, service behavior and all ten required real-test names
are preserved. Only their current-head/exact-table expectations are extended.

## 2. Persistence inventory and source deviations

| Table | Implementation |
|---|---|
| app_users | UUID PK default gen_random_uuid; aware creation/deletion timestamps; pending default; five-status CHECK; bigint nonnegative auth_epoch default 0 |
| auth_identities | New approved extension; exact issuer/subject text COLLATE C composite PK; mandatory NO ACTION user FK; creation time; user lookup index |
| profiles | Source one-to-one user FK/PK; bounded display/timezone/locale; optional education year 1..4; adult declaration default false; empty-object-only JSONB preferences; nonnegative availability_revision |
| user_roles | Source user/role composite PK and FK; exact student/author/reviewer/admin/campus CHECK |

There are seven implemented domain tables total (three catalog plus four identity),
not seven implemented product features. Alembic metadata is the eighth application
schema table. No consent/institution/privacy/audit table was created.

The source entity and ownership registries retain 61 source entries. The one approved
auth_identities extension is separately recorded in database/schemas/approved-extensions.json.
app_users.auth_subject is not implemented: the extension is the sole external mapping.
The full [deviation record](identity-source-deviations.md) identifies bounds, guards,
lifecycle semantics and source-vs-implementation differences without changing originals.

Issuer bounds: 1..512 characters and <=1024 UTF-8 bytes. Subject: 1..255 characters
and <=512 UTF-8 bytes. Byte bounds keep the composite B-tree key bounded. Identifiers
are never case-folded, trimmed, URL-normalized or merged through email/domain/name.
Display name: nonblank, maximum 100 characters. Timezone: nonblank, maximum 100;
service validates IANA availability, SQL enforces bounds. Locale: 2..35 characters
with bounded language-tag syntax. No broad client JSON contract is implied.

## 3. Lifecycle, identity and role guarantees

Supported service transitions:

- pending -> active
- active -> suspended
- suspended -> active
- pending/active/suspended -> deletion_pending

Each transition atomically increments auth_epoch exactly once. Standalone epoch
advance is allowed only for pending/active/suspended, by one, with an expected-epoch
comparison under parent-row lock. The service rejects stale epochs, overflow,
self-transitions, restoration and deletion completion.

Database guards also protect ordinary owner SQL: account ID/creation time cannot
change; accounts start pending at epoch zero; lifecycle edges must be legal and
increment the epoch. Physical user deletion is blocked in this slice. Only trusted
SQL can make deletion_pending -> deleted, with the guard assigning deleted_at from
the server clock; this is not an exposed completion operation. Deleted accounts
cannot be updated or resurrected. All other states require deleted_at IS NULL.

External mapping UPDATE/DELETE is rejected, including user reassignment. Profiles
cannot change owner. Role UPDATE/DELETE is blocked pending a reviewed workflow.
The synthetic primitive assigns only student. Schema vocabulary permits the other
canonical roles, and trusted owner SQL can insert them: no administrator onboarding,
privileged assignment command or account-linking interface is implemented.

Storage supports multiple mappings per internal user, but no service adds a second
identity to an existing account. No passwords/tokens/raw claims/provider credentials
are stored. An adult declaration is not age verification. Epoch storage is not token
revocation; no authentication or session consumer exists.

## 4. Database permissions and RLS

| Principal | Catalog tables | Four private identity tables | History/functions |
|---|---|---|---|
| lockin_app | Existing SELECT only | No privileges | No migration-history or guard-function privileges |
| PUBLIC | None | None | No application guard execution |
| lockin_migrator | Trusted owner | Trusted owner | DDL/guard ownership; no superuser/CREATEROLE/BYPASSRLS |
| Bootstrap administrator | Explicit local provisioning only | No request-handler usage | Remains outside FastAPI/Alembic runtime |

All four tables ENABLE ROW LEVEL SECURITY with zero policies, no FORCE and no
per-student actor context. A non-owner with test-only SELECT grants sees no rows;
inserts are denied even with an arbitrary forged actor setting. row_security=off
does not turn a non-owner query into a bypass. The actual runtime has no grants.

Table owners normally bypass RLS; FORCE is not claimed. Migration/admin identities
remain trusted and can change guards, TRUNCATE/drop tables or grant access. RLS and
triggers do not protect against owner/admin compromise. No new production database
identity or SECURITY DEFINER function was added. Runtime application credentials
still cannot assume the migration role. No permissive test policy was introduced.

The existing fence/provisioner is unchanged: all current/default table, column,
sequence and function grants are removed before the catalog SELECT allowlist is
reapplied. Rerun tests deliberately inject private column/function grants and prove
that provisioning removes them while preserving catalog access/history restrictions.

## 5. Transactions and concurrency

identity/service.py accepts a clean active caller-owned Session. The caller begins,
commits or rolls back the outer transaction. Commands never commit independently;
they use a SAVEPOINT so caught validation or SQL failures leave no partial account,
profile, role or mapping in the outer transaction. SQL failures produce stable
IdentityError codes without driver text or personal input values.

Provisioning inserts user, initial profile, student role and finally the external
mapping. A late mapping conflict rolls back all preceding inserts. Duplicate
provisioning returns a conflict, never an email merge or a second account mapping.
Independent sessions racing the same issuer/subject produce one success and one
conflict without orphans. Expected-epoch checks and FOR NO KEY UPDATE serialize
security transitions; concurrent writers with the same epoch yield one success and
one stale_epoch rejection. Tests use barriers, no arbitrary sleeps.

Commands set transaction-local 1s lock and 3s statement timeouts and restore previous
settings on success; savepoint rollback restores them after failure. No provider/
network/cache call occurs inside the identity unit of work. No automatic retries or
hard total transaction deadline is claimed. Service functions are not authorization
checks, are not public endpoints and do not load migration credentials.

## 6. Migration and planning inventory

0001/0002/0003 are preserved unchanged. 0004 contains frozen reviewed SQL, creates
parents then children, four SECURITY INVOKER guard functions and four row triggers,
enables RLS and revokes private access before commit. Models use the existing Base
and are explicitly registered alongside catalog models.

Downgrade 0004 removes identity children then app_users then guard functions, retaining
catalog, vector and the permission fence. It is destructive for identity data and
was run only in disposable synthetic databases. There is no startup DDL or migration.

The planning inventory now has 25 slices covering 61 original tables plus one approved
extension exactly once. Consent is deferred to illustrative 0005; uncreated later
labels shift by one. Their numbers/scopes are not approved or reserved by this task.
The machine sequence/FK-order consistency check passed.

## 7. Tests and actual verification

Focused identity unit run: 45 passed in 0.33s. Full initial backend gate: 129 passed,
17 integration tests deliberately deselected, zero skips, in 1.85s; Ruff lint/format,
mypy (49 source files), installed compatibility and Python audit passed. OSV checked
81 locked packages and found zero packages with advisories, not a safety guarantee.

Initial real run: 16 passed / 1 failed in 35.05s. All seven identity tests passed;
the failure was the pre-identity exact-table expectation in the graph integrity test.
It was updated to require exactly the authorized eight tables including metadata;
no test was deleted/skipped or assertion weakened to an unbounded subset.

Fresh repeat real run: 17 passed / 99 non-integration tests deselected, zero skips,
in 33.48s. The required-name gate preserves all ten Task 005.2 tests and requires
seven identity tests. Both runs cleaned owned Docker containers/network/state and
never attached developer volumes. Synthetic databases were retained only inside the
owned tmpfs instance until runner teardown removed that instance.

New real-test identities and coverage:

- test_identity_atomic_provisioning: UUID uniqueness, exact issuer/subject cases,
  same subject/different issuer, one-to-many storage, late conflict and outer rollback.
- test_identity_lifecycle_and_epochs: legal transitions, stale epochs, protected
  terminal timestamps, no completion/restore interface and no resurrection.
- test_identity_database_constraints: direct SQL keys/FKs, scalar/JSON/role bounds,
  ownership/mapping/role guards, collation/index definitions.
- test_identity_runtime_denial_and_rls: runtime ACL denial; independent default-deny
  RLS under transaction-local grants, forged context and row_security=off rejection.
- test_identity_provisioner_rerun: private table/column/function denial and catalog
  SELECT preservation after two reruns.
- test_identity_concurrent_provisioning_and_epoch: independently coordinated sessions,
  one mapping without orphan parents and one successful expected-epoch update.
- test_identity_migration_cycle: metadata check, 0004->0003->0004/repeated head,
  exact table counts, vector and catalog schema preservation.

Frontend lint/type generation/TypeScript/production build/audit passed; no known JS
vulnerabilities reported. Frozen/locked setup passed without dependency changes.
Workflow gate passed with the existing warning: ShellCheck unavailable; actionlint
YAML/expression checks ran. Final backend/security/documentation/preservation checks
are recorded below after execution. No remote workflow success is claimed.

## 8. Limitations and next slice

No authenticated cross-student isolation, live-provider security, session ownership,
token revocation, legal compliance, age verification, consent, retention, erasure or
institutional functionality is implemented or claimed. Private tables deliberately
remain inaccessible to ordinary runtime. Raw owner SQL is trusted. Schema vocabulary
and synthetic fixtures are not an operational administrator workflow.

Recommend a separate consent/authorization design-and-approval slice: freeze purpose/
policy/event-order/idempotency/withdrawal rules; review actor resolution and minimal
column grants; design transaction-local RLS context and pooled-connection negative
tests; select any provider/library only through separate approval. Do not grant
identity-table access merely to make an endpoint work. Consent persistence and actor
policies should be independently testable before live authentication is enabled.

## 9. Files changed

- `apps/api/src/lockin_api/identity/__init__.py`
- `apps/api/src/lockin_api/identity/models.py`
- `apps/api/src/lockin_api/identity/service.py`
- `apps/api/tests/test_identity.py`
- `apps/api/tests/test_identity_integration.py`
- `database/migrations/versions/0004_identity_foundation.py`
- `database/schemas/approved-extensions.json`
- `docs/engineering/identity-source-deviations.md`
- `docs/engineering/task-005.3B-report.md`
- `apps/api/src/lockin_api/db/models.py`
- `apps/api/tests/test_graph_integration.py`
- `apps/api/tests/test_integration.py`
- `database/schemas/README.md`
- `database/schemas/domain-ownership.csv`
- `database/schemas/domain-ownership.json`
- `database/schemas/domain-ownership.md`
- `database/schemas/entity-registry.json`
- `docs/README.md`
- `docs/architecture/domain-foundation/identity-privacy.md`
- `docs/decisions/decision-register.md`
- `docs/engineering/ci-cd.md`
- `docs/engineering/database-access.md`
- `docs/engineering/database-migrations.md`
- `docs/engineering/domain-migration-plan.json`
- `docs/engineering/domain-migration-plan.md`
- `docs/engineering/task-005-breakdown.md`
- `docs/specifications/TRACEABILITY.csv`
- `scripts/integration.py`

## 10. Final verification record

Final backend gate passed Ruff lint/format (50 files), mypy (49 source files),
129 unit/engineering tests with zero skips in 1.84s (17 integration tests deliberately
deselected), installed compatibility and OSV (81 locked packages, no advisories).
Final real PostgreSQL gate passed all 17 required identities, zero skips/errors/
failures, in 32.40s (99 non-integration tests deselected). It additionally checks
actual private INSERT denial, missing-context RLS denial and a catalog row surviving
0004 downgrade/re-upgrade. Metadata comparison remains clean. Owned containers,
network and generated state were removed on both failed and successful runs.

Existing graph regression measurements on the final run: exact-limit publish
0.287959s; 25 mutation batches plus publish 15.310077s across separate transactions;
held-parent lock timeout 1.111066s. These local synthetic observations are not identity
throughput claims, production percentiles or hard deadline guarantees.

Final secret gate passed: ten history commits plus versionable current source,
no leaks. Existing ignored DOCX text converter was supplied by process-local Git
configuration only; scanner rules/exclusions and global configuration were unchanged.
No provider was called. ShellCheck remains unavailable, with actionlint passing.

A deleted persistence state is not an erasure certificate: this slice retains
profile/mapping rows, performs no external deletion and makes no retention claim.
A future reviewed erasure workflow and migration must address those obligations.

## 11. Final preservation and handoff

Final static checks passed: original 17 sizes/SHA-256, applied revisions 0001/0002/0003,
existing provisioner/fence, Compose, manifests and lockfiles are preserved. There is
one Alembic head (0004) and exactly seven mapped domain tables. The original registry
still has 61 entries; the approved extension is separate. JSON/CSV migration labels
and the 25-slice chain agree. All 17 required integration identities remain enforced.
Documentation validation passed with 209 local links, 116 trace rows and zero credential
pattern hits; git diff --check passed. No owned CI state remains.

Read-only final developer PostgreSQL inspection confirmed revision 0001 and only
alembic_version. No developer database was provisioned or migrated. Exactly 28
versionable files are modified/new and are all listed above. The index is empty;
branch and HEAD remain feature/identity-foundation at a0d1b303. Changes are ready
for developer review; no Git history or branch operations are authorized or performed.
