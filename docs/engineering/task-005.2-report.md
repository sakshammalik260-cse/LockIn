# Task 005.2 engineering report

2 December 2026, Asia/Kolkata. Implementation authorized by TASK 005.2B.
Branch: feature/database-foundation; starting HEAD 3b508058ca702b255d35398a325671418cb37902.
No stage, commit, push, merge, branch switch or deployment performed.

## Approval and scope

Developer approved the twelve checkpoint recommendations only for the non-personal
catalog slice, with explicit service/SQL trust boundaries, coordinated concurrency,
savepoint failure isolation and measured limits. DEC-001/004 and DF-01/02/07/09/10
are approved only within this slice. Identity/privacy/AI/production decisions remain
pending; this task does not approve them. Standard-library Kahn replaces proposed
NetworkX without a new dependency. No lockfile, provider, public endpoint, frontend
screen, authentication, private student data or other 58 domain tables is introduced.

## Implementation inventory

- One shared SQLAlchemy Base; catalog owns Skill, GraphVersion and SkillEdge.
  Explicit db/models.py registration is imported by Alembic without I/O.
- 0001 remains byte-identical. 0002 revokes unsafe current table/column/sequence/
  function privileges and global/schema defaults. Its downgrade intentionally
  retains the fence. Provisioning uses the same present policy and checks table
  ownership before granting SELECT. Historical revisions contain frozen SQL.
- 0003 creates exactly skills, graph_versions, skill_edges; UUID server defaults,
  aware timestamps, named PK/FK/unique/check constraints, three explicit indexes,
  three SECURITY INVOKER guard functions and three row triggers. Downgrade removes
  child/parent tables then functions; shared vector survives.
- Alembic uses search_path=public so schema-qualified lockin metadata and reflected
  FKs/history agree. Runtime keeps its existing lockin,public search path.
- Internal create_skill/create_draft/mutate/publish/retire/prerequisites functions;
  GraphError exposes a stable code and at most 100 identifiers, never driver SQL,
  parameters or credentials. There is no privileged runtime pool or writer endpoint.
- Tests cover pure algorithms, real constraints, savepoint rollback, owner-SQL cycle
  rejection by the service, grant reruns, independent writer races, lock timeout,
  exact/over limits, migration cycles and metadata comparison. Existing explicit
  synthetic probe grants retain runtime transaction commit/rollback coverage.
- Integration JUnit requires all ten named test identities and zero skips/errors/
  failures. Raising the count alone cannot substitute for required selections.

## Schema and permission matrix

| Object/principal | Implemented policy |
|---|---|
| skills | UUID PK; unique canonical slug; required title; default empty description; append-only |
| graph_versions | UUID PK; unique positive int version; draft/published/retired; aware creation time |
| skill_edges | Composite PK(graph,prerequisite,target); three mandatory NO ACTION FKs; no self-edge |
| Edge indexes | PK outgoing prefix; graph,target,prerequisite reverse index; prerequisite and target FK indexes |
| lockin_app | CONNECT/schema USAGE; SELECT only on the three catalog tables; drafts are visible to this DB role |
| PUBLIC | No application table/sequence/function privileges |
| lockin_migrator | Trusted migration/schema owner; owns guards and authoring test sessions |
| Administrator | Explicit local provisioning only; absent from application/Alembic runtime identities |
| Unknown objects/history | No runtime access; future sequence/table defaults do not grant runtime privileges |

Slugs: 1?100 ASCII lowercase alphanumeric segments separated by single hyphens.
Titles: nonblank, maximum 200 characters. Descriptions: maximum 10,000 characters.
Skill identities/slugs/labels cannot be updated/deleted in this slice. Graphs start
draft; only draft?published?retired transitions are supported. Multiple published
versions coexist; consumers select an explicit ID. No global active pointer exists.
Graphs persist only edges and their endpoints: no version-specific isolated-vertex
membership or editable historical labels. Empty draft is valid; empty publish fails.
Prerequisite?target edges mean mandatory AND requirements. No weights/OR semantics.

## Enforcement and privileged bypass

Database checks enforce scalar bounds, keys, references and self-edge exclusion.
Invoker-rights row guards enforce append-only skills, immutable graph identity,
legal lifecycle transitions and draft-only edge INSERT/DELETE; edge UPDATE fails.
Published/retired graphs cannot be deleted through ordinary row DML.

Acyclicity, nonempty publication and resource limits are service invariants. Triggers
DO NOT validate DAG acyclicity. Trusted owner SQL can insert cyclic drafts or publish
without the service; owners can TRUNCATE, disable/replace triggers or change grants.
Those actions are outside supported authoring. The runtime role cannot perform
these operations. No claim of protection against a compromised owner/admin is made.
The canonical sources require transactional DAG validation, not a trigger-only
implementation; this boundary matches the explicit 005.2B authorization.

Reviewer identity, independent approval, audit-backed publication, student-facing
queries and production authoring remain unimplemented. Publishing in tests proves
an internal transaction primitive, not reviewed content governance or full FR-04/29.

## Transactions and concurrency

The caller begins, commits and rolls back a clean active Session. Each command
owns a nested transaction/SAVEPOINT, never an independent commit. Dirty/pending ORM
state is rejected. Candidate topology is validated before writes and persisted
edges are checked again. SQL/validation/deadline failure rolls back the savepoint,
so a caller catching an error cannot accidentally commit the failed batch.

The parent graph is locked FOR NO KEY UPDATE before topology reads or writes.
Fresh Core queries avoid stale ORM identity-map state. Mutations/publish/retire
serialize on that row under READ COMMITTED; separate graphs remain independent.
Publication validates under the same lock and transaction as its state transition.
No network/AI/cache work occurs in the transaction. No automatic retries are made.

Concurrency regressions use independent Sessions and barriers/events, no arbitrary
sleeps. Opposing-edge writers yield one success and one cycle rejection; competing
publishers yield one success and one state rejection. Publish/edit can serialize
with edit first or reject edits after publication. Retire/edit rejects the edit.
An additional held-parent test observes pg_blocking_pids and verifies server lock
timeout plus savepoint rollback before the outer transaction can commit.

## Algorithms and limits

Iterative Kahn uses UUID min-heap tie-breaking: O(E + V log V) processing and O(V+E)
space. Canonical edge sorting/loading used by mutation adds up to O(E log E).
Iterative reverse adjacency traversal computes prerequisite closure; returned
closure follows deterministic topological order. Unknown mastery is not inferred.
Cycle diagnostics contain bounded cycle-blocked vertices, not an asserted exact path.

| Resource | Limit |
|---|---:|
| Distinct graph vertices | 5,000 |
| Graph edges | 25,000 |
| Batch edge additions + removals | 1,000 |
| Query roots | 256 |
| Serialized UUID-pair batch input | 1 MiB |
| Diagnostic IDs | 100 |
| PostgreSQL lock_timeout | 1 second |
| PostgreSQL statement_timeout | 3 seconds |
| Cooperative Python topological deadline | 2 seconds |
| Cooperative command/unit-of-work target | 5 seconds |

Queries retrieve at most 25,001 edges; oversized persisted graphs fail before
unbounded loading. Candidate batches are bounded before serialization. UUID batches
also have the operation-count bound, making 1 MiB a secondary ceiling. Server
statement/lock timeouts are enforceable database controls; Python/overall deadlines
are cooperative checks, not preemptive cancellation. The caller can hold its outer
transaction beyond the command; no hard five-second transaction guarantee is made.
Previous timeout settings are restored on success or by savepoint rollback on failure.

## Actual verification

- Frozen/locked setup: passed; no dependency/lockfile changes.
- Backend: Ruff lint/format and mypy passed; 84 unit/engineering tests passed,
  ten integration tests deliberately deselected from the unit command, zero skips.
- Python compatibility: 80 installed packages compatible; OSV inspected 81 locked
  packages and returned zero packages with advisories. This is not a safety guarantee.
- Frontend: lint, types, production build and audit passed; no known JS vulnerabilities.
- Workflow gate: passed with existing warning that ShellCheck is unavailable;
  actionlint YAML/expression validation executed.
- First secret scan: exit zero/no leaks, but Git's external DOCX converter was missing.
  A process-local converter follow-up is recorded below; no global config is changed.
- Initial isolated runs exposed Alembic default-schema reflection ambiguity. Corrected
  by using public-only migration search path and explicit lockin reflection. Failed
  projects were cleaned. Subsequent ten-test suite passed with zero skips in 35.65s.
- Documentation validation initially reported missing links to this not-yet-created
  report. Final validation, final expanded integration metrics and preservation
  checks are recorded below. No failed checks are suppressed or counted as passes.

## Remaining risks and Task 005.3 recommendation

No benchmark establishes production capacity, recovery, reviewer governance or
privacy compliance. The measured fixtures are synthetic and local. Owner credentials
remain powerful; deployment, TLS/backups/rotation and trusted authoring need later
approval. Existing developer infrastructure remains at revision 0001 intentionally.
Do not run provisioning/migrations against it without separate operator authorization.

Recommend Task 005.3 as an identity/privacy architectural checkpoint: approve issuer+
subject mapping, actor/capability matrix, consent/erasure/retention, private-table
RLS/grants and production authoring provenance before implementing private tables.
Persisted isolated vertices, skill aliases/corrections or graph activation require
separate schema review; do not add them informally to this three-table slice.

## Final expanded verification and measurements

The expanded isolated suite passed all ten required tests, zero skips/errors/failures,
54 non-integration tests deselected, in 39.18 seconds. The runner removed its own
containers/network/state; both test databases were inside its tmpfs PostgreSQL instance
and disappeared with that instance. Fixture wording "retained" refers only to fixture
teardown inside that disposable instance, never to the developer database.

| Synthetic local measurement | Actual seconds |
|---|---:|
| Pure Kahn, 5,000 vertices / 25,000 edges (initial focused run) | 0.145120 |
| PostgreSQL exact-limit publication command | 0.372893 |
| 25 x 1,000-edge transactions plus publication | 22.941438 |
| Observed blocked writer / configured 1s lock timeout | 1.075860 |

These are individual local observations, not production percentiles or throughput
promises. Each bounded mutation used its own transaction; 22.94 seconds does not
represent one transaction or a five-second hard deadline. Over-limit edge/vertex/root/
batch cases and cooperative deadline errors are tested; exact-limit long chains do not
recurse. No timeouts or limits were raised to obtain a pass.

Final backend gate: 84 tests, ten integration tests deselected, zero skips, 3.24s;
Ruff and mypy passed. Documentation validator passed: 17 originals, 61 tables,
103 operations, 110 schemas, 116 trace rows, 84 token values, 28 contrast pairs,
214 local links, zero credential-pattern hits. Original byte sizes/SHA-256 match.

## Files changed

- `apps/api/src/lockin_api/catalog/__init__.py`
- `apps/api/src/lockin_api/catalog/graph.py`
- `apps/api/src/lockin_api/catalog/models.py`
- `apps/api/src/lockin_api/db/models.py`
- `apps/api/src/lockin_api/db/permissions.py`
- `apps/api/tests/conftest.py`
- `apps/api/tests/test_graph.py`
- `apps/api/tests/test_graph_integration.py`
- `database/migrations/versions/0002_permission_fence.py`
- `database/migrations/versions/0003_skill_graph.py`
- `docs/engineering/task-005.2-report.md`
- `apps/api/src/lockin_api/db/provision.py`
- `apps/api/tests/test_integration.py`
- `database/migrations/env.py`
- `database/schemas/README.md`
- `database/schemas/domain-ownership.csv`
- `database/schemas/domain-ownership.json`
- `database/schemas/domain-ownership.md`
- `database/schemas/entity-registry.json`
- `docs/architecture/domain-foundation/README.md`
- `docs/architecture/domain-foundation/sqlalchemy-conventions.md`
- `docs/decisions/decision-register.md`
- `docs/engineering/ci-cd.md`
- `docs/engineering/database-access.md`
- `docs/engineering/database-migrations.md`
- `docs/engineering/domain-migration-plan.json`
- `docs/engineering/domain-migration-plan.md`
- `docs/engineering/task-005-breakdown.md`
- `docs/specifications/TRACEABILITY.csv`
- `scripts/integration.py`

## Final security and preservation record

The follow-up established secret gate passed: nine history commits and the current
versionable source snapshot, no leaks and no converter errors. A task-local ignored
DOCX XML text converter was supplied through process-local GIT_CONFIG_* environment
values only. No global Git configuration, scanner rules or exclusions changed.
ShellCheck remains the existing workflow-check limitation; actionlint passed.
Git whitespace check passed. Exactly 30 versionable files are changed/new, all listed
above. The original 17 files, applied revision 0001, dependency locks/manifests and
Compose files match the starting committed contents. No owned CI state remains.
Final developer catalog inspection is read-only; it remains at 0001 with only
alembic_version. All implementation changes remain unstaged for developer review.
