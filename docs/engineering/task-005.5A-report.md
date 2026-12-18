# Task 005.5A — durable operations foundation

18 December 2026, Asia/Calcutta. Internal synthetic persistence and service ports;
production workers, product workflows and runtime activation remain deferred.

## Authority and preflight

Started clean on feature/durable-operations at `7c39276b`, the merge of roadmap PR #26;
roadmap implementation `79400742` is in ancestry. Confirmed 20 registered models, nine
linear migrations, single head 0009, **584 unit/engineering cases**, **141 required
PostgreSQL identities** and all 17 original specifications. No branch change occurred.

Read AGENTS.md, canonical index, original PRD/SDD via integrity-checked transcriptions,
original SQL/DATABASE, API guide and relevant OpenAPI contracts, AI/ML architecture,
ownership and migration inventories, decision register, SQLAlchemy/transaction conventions,
005.4.5 report and relevant graph/identity/consent/catalog/governance reports. Existing
architecture assigns all five planned tables to root operations and already recommends
PostgreSQL leased jobs and a transactional outbox. No material architecture conflict
required developer approval; the task explicitly authorizes the necessary scope.

[Source deviations](durable-operations-source-deviations.md) were documented **before
application/migration implementation**. Original specifications remain unchanged evidence.
No reference SQL/Python/prototype was executed as application code.

## Architecture and schema decisions

The [architecture contract](../architecture/durable-operations.md) records interfaces,
transaction boundaries, locking and guarantees. Root operations owns models/contracts/
services and imports no product-domain implementations. Shared metadata now registers
**25 domain models**. Exactly one new frozen migration, `0010_durable_operations`, follows
0009 and adds exactly jobs, outbox, idempotency_keys, audit_events and usage_events.

Source identity/relationship intent is retained, with explicit deviations: NO ACTION
identity FKs; pending rather than source queued; worker UUID and attempt-generation
fencing; bounded retries and delivery lifecycle; scalar UUID result references; actor/
system idempotency scope; transaction-completion guard; audit correlation/category and
allowlisted metadata; category-based exact usage with separate estimated/actual costs.
The migration imports no live application models. DDL was frozen from the five newly
implemented models during development, not copied/executed from reference SQL.

All new tables have RLS enabled/no policies/no FORCE and zero runtime/PUBLIC table,
column and function grants. Four invoker guard functions have fixed search paths.
Existing graph SELECT allowlist, private material fences and provisioner behavior remain.
No worker role, default grant, startup migration, dependency or infrastructure pin changes.

## Work lifecycle, leases and retries

Jobs: pending -> running -> succeeded/failed, with retry to pending and cancellation
from pending/running. Outbox: pending -> running -> delivered/failed, with retries.
Payload/provenance/max-attempts are immutable; terminal work rejects updates/deletes.
UUID IDs and lifecycle timestamps come from PostgreSQL. Scheduled jobs remain pending
until run_after according to database clock_timestamp, independent of host time.

Claims lock bounded due rows using SKIP LOCKED and order by run_after/created_at/UUID.
Every claim increments attempts, also the lease generation. Owner UUID plus work UUID
plus generation fences completion, renewal and failure; fresh-lease SQL predicates
reject stale/expired owners. Reusing the same worker UUID does not reuse a generation.
Expired recovery never resets attempts and can terminally exhaust abandoned work.

Engineering baseline: batch <=100, max attempts 1–10 (default 3), lease 1–300s (default
60), retry delay min(300,5*2**(attempt-1)) seconds. Error codes are only transient,
permanent and lease_expired; arbitrary error messages are not stored. Cancellation and
fencing cannot undo/stop external effects already in flight. These bounds are synthetic
policy, not production capacity or reliability claims.

Claims must commit before synthetic handler/delivery execution, which occurs outside
transactions. Acknowledgement occurs in a new transaction. No persistent process starts
automatically. Only synthetic.noop and synthetic.recorded schema-1 contracts are
registered. Future contracts/handlers need explicit reviewed registration/composition.

## Outbox and idempotency

Outbox appends share caller-owned business transactions and roll back atomically.
Claims/leases/recovery mirror jobs; delivered_at is recorded only for successful ack.
A crash after delivery before ack can repeat delivery. This is **at-least-once**, not
exactly-once. SyntheticDeliveryAdapter demonstrates stable-ID deduplication in memory;
it is not a durable external receipt. No broker, webhook or notification is contacted.

Idempotency uses (caller UUID, operation, key), optional matching user attribution,
canonical request hash, random database operation token and UUID result reference.
Only strict synthetic.command requests are accepted. Sorted compact UTF-8 JSON and
canonical UUIDs produce SHA-256 fingerprints; no float/raw body/header/private response
is persisted. Revalidate even copied/constructed DTOs in Python mode before serialization.

Compatible completed operations replay; different hashes conflict within the window.
Unique-key/row locking serializes competitors with inherited <=1s lock waits. Begin,
protected database work and complete share one caller transaction. A deferred constraint
trigger rejects committing an unfinished reservation, so interrupted operations roll
back rather than leaving a committed running record. Expired completed keys can be
reused with a fresh token, fencing old completion DTOs. The 24-hour window is an API-draft
synthetic baseline, not retention approval; expiry does not purge data. Database
idempotency cannot make external side effects exactly once.

## Audit and usage

Audit records UUID identity, optional actor, registered category/action, target UUID,
correlation UUID, database time and strict versioned metadata. Metadata allows only
operation UUID, bounded count and enumerated outcome. No passwords, tokens, prompts,
student content, full requests or sensitive provider responses are accepted. Audit/
usage guards reject ordinary updates/deletes. Privileged admins can disable guards;
there is no cryptographic tamper-resistance guarantee or production erasure/export.

Usage supports registered AI-request, input/output-token, embedding, execution and
background categories with exact matching units. Finite nonnegative NUMERIC(20,6)
quantities use integral discrete units; cost NUMERIC(18,6) values remain separate nullable
estimated/actual INR fields. Services reject excess precision before SQL coercion.
Unique operation/category prevents duplicate accounting. Costs attach only to the
request category, avoiding repeated request cost on token rows. Fixtures are synthetic:
no provider pricing, actual expenditure or real student usage is claimed.

## Transactions and concurrency

Services require clean explicit caller-owned READ COMMITTED transactions, own only
savepoints, preserve tighter SQL/lock timeouts and never commit. Flush pending ORM
business changes first. Composition locks identity lifecycle/actor parents before
idempotency scopes, then follows reviewed business-parent ordering, work UUID ordering
and append-only ledgers. Standalone claim/recovery touches one queue only in scheduling
order. Future workflows must review the combined lock order before activation.

Concurrency tests use barriers/events and actual row locks, not arbitrary sleeps. Lease
and retry tests wait with pg_sleep_until at the **actual database eligibility timestamp**.
To test a 24-hour expiry without waiting a day, one isolated fixture ages a completed
idempotency row while its ordinary transition guard is temporarily disabled inside a
single DDL transaction, forces deferred checks, then restores the guard before commit.
This fixture is confined to a fresh owned tmpfs database; no service clock override,
production guard bypass or timeout weakening is exposed.

## Verification and initial failures

| Gate | Actual result |
| --- | --- |
| `pnpm.cmd run setup:dev` | Passed frozen pnpm install/locked uv sync; no dependency changes |
| `pnpm.cmd run check:web` | Passed ESLint, route types, TypeScript, production build and advisory audit; no known vulnerabilities |
| `pnpm.cmd run check:api` | Passed lint/format (116 files), mypy (115 files), **666 unit/engineering cases**, zero failures/errors/skips, warnings as errors; final pytest 50.08s |
| Installed compatibility / OSV | Passed: 80 installed packages compatible, 81 locked packages checked, zero packages with advisories |
| `pnpm.cmd run test:integration` | Passed **160 real PostgreSQL cases**, zero failures/errors/skips, all exact required identities; final pytest 180.26s |
| `pnpm.cmd run check:workflows` | Passed actionlint; ShellCheck unavailable on this Windows host |
| Existing secret scanner | Passed unchanged scanner: 384 current text inputs, 554 history inputs across 49 commits; existing exclusions verified, no rule/timeout changes |
| Specification/documentation validation | Passed: 17 originals, 61 source tables, 103 operations, 110 schemas, 116 traceability rows, 453 local links, zero credential-pattern hits |
| Tracked/untracked whitespace | Passed tracked diff check and all 12 untracked files |

All **584 prior unit/engineering cases** remain, plus 63 operations unit cases and
19 engineering identity-substitution regressions (666 total). All **141 prior required
PostgreSQL identities** remain, plus 19 operations identities (160 total). The exact-name
inventory and no-skip minimum were extended; unrelated passes cannot replace a required
case. Prior integration assertions changed only for current head/model/table counts
and the five new table names; no test identity or behavioral assertion was removed.

The first full PostgreSQL run had **153 passes, seven failures** (178.90s): five earlier
migration tests still expected 21 tables rather than the new 26; the new FK test assumed
SQLAlchemy would return the default NO ACTION option; the expiry-aging fixture tried
DDL with pending deferred trigger events. Counts were updated, FK behavior is now also
asserted directly as pg_constraint confdeltype='a', and the fixture executes deferred
checks before restoring its guard. The complete isolated suite then passed. A final full run (160 passes, 180.26s) additionally verified
reprovisioned metadata column privileges explicitly, alongside table/runtime denial. The
intermediate successful run took 178.22s. No
unexplained transient failure or gate weakening remains.

The first backend run passed 661 cases. Five additional copied-contract regressions
included a focused failure: JSON serialization coerced a boolean quantity to 1 before
revalidation. Python-mode strict revalidation fixes the cause; all five regressions and
the complete 666-case suite pass. Initial lint/type feedback was resolved without
suppressions. Expected authorization pool-reset ERROR logs are intentional passing
fault-injection tests, not unresolved runtime failures.

All three isolated projects used generated credentials, random loopback ports, pinned
PostgreSQL 17.12/pgvector 0.8.7 and Valkey images, and tmpfs. Fresh upgrades, slice/full
downgrades/re-upgrades, repeated head and empty Alembic metadata comparison passed.
Owned containers/network/generated state were cleaned after failure and success;
developer credentials, containers, databases and named volumes were preserved. Final
owned CI state is absent, and both JUnit reports pass their no-skip validators.
Pinned pnpm was selected through process-local PATH because the default Corepack shim
is already broken. No global tooling/execution-policy change was made. Hosted GitHub
workflows were not executed or claimed successful.

Ignored evidence: reports/unit.xml, reports/integration.xml,
reports/durable-first-run.json and reports/durable-preservation.json.

Final preservation checks confirm 25 models, ten linear migrations and one head 0010.
The previous nine revisions, all 17 originals, manifests/locks/toolchain/Compose/ignore
files and prior unit/engineering sources have unchanged Git content. Every previous
PostgreSQL test name/signature/parametrization and required identity is preserved.

## Limitations and next task

Runtime fences remain closed. Leases fence database acknowledgements, not external
computation; at-least-once handlers require idempotency. The synthetic delivery receipt
is in memory only. No production dispatcher, metrics/dashboard, provider, price table,
quota reservation, retention/erasure, notification, API, frontend, student state or paid
infrastructure is introduced. New registered categories/versions require reviewed code
and matching database-contract changes. Current SQL numeric precision coercion is not
misrepresented as pre-coercion excess-scale rejection; that check belongs to services.

Recommended next task: separately review narrow synthetic composition of these ports
with existing content-governance/authorization contracts, including atomic audit/outbox
and actor/retention boundaries. Production worker permissions/identity and privacy
activation need their own approval; no product workflow is authorized by this foundation.

## Complete changed-file inventory

- `apps/api/src/lockin_api/db/models.py`
- `apps/api/src/lockin_api/operations/__init__.py`
- `apps/api/src/lockin_api/operations/contracts.py`
- `apps/api/src/lockin_api/operations/models.py`
- `apps/api/src/lockin_api/operations/service.py`
- `apps/api/src/lockin_api/operations/synthetic.py`
- `apps/api/tests/test_authorization_integration.py`
- `apps/api/tests/test_campus_integration.py`
- `apps/api/tests/test_consent_integration.py`
- `apps/api/tests/test_content_integration.py`
- `apps/api/tests/test_governance_integration.py`
- `apps/api/tests/test_graph_integration.py`
- `apps/api/tests/test_identity_integration.py`
- `apps/api/tests/test_integration.py`
- `apps/api/tests/test_operations.py`
- `apps/api/tests/test_operations_integration.py`
- `apps/api/tests/test_roles_integration.py`
- `database/migrations/versions/0010_durable_operations.py`
- `database/schemas/README.md`
- `database/schemas/domain-ownership.csv`
- `database/schemas/domain-ownership.json`
- `database/schemas/domain-ownership.md`
- `docs/README.md`
- `docs/architecture/domain-boundaries.md`
- `docs/architecture/durable-operations.md`
- `docs/decisions/decision-register.md`
- `docs/engineering/ci-cd.md`
- `docs/engineering/domain-migration-plan.json`
- `docs/engineering/domain-migration-plan.md`
- `docs/engineering/durable-operations-source-deviations.md`
- `docs/engineering/task-005-breakdown.md`
- `docs/engineering/task-005.5A-report.md`
- `docs/specifications/TRACEABILITY.csv`
- `scripts/integration.py`
- `tests/engineering/test_operations_foundation.py`
