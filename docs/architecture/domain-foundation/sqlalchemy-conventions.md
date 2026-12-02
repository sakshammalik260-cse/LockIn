# Proposed SQLAlchemy conventions

Status: pending developer approval. Installed SQLAlchemy **2.1.9**, Alembic **1.20.1**. Preserve existing `db/base.py`, synchronous pooled engine, request-scoped Session, explicit `transaction(factory)`, migration NullPool and lifespan cleanup. No dependency changes are proposed as an implicit prerequisite for the initial public-catalog slice.

| Concern | Proposed convention |
|---|---|
| Declarative base | All models subclass the one existing Base with `lockin` schema; no per-module metadata/base |
| Registration | Add a deliberate model registry importing only implemented module models, then import it in Alembic before target_metadata comparison. No wildcard discovery, connection side effects or startup create_all |
| Typing | SQLAlchemy `Mapped[T]`/`mapped_column`, explicit nullability/types and schema-qualified string FKs; API schemas separate from persistence |
| Keys | Preserve source UUID identifiers with PostgreSQL gen_random_uuid server default; composite PKs retained. Use Python uuid4 only where a pre-flush ID is needed, without a new library. Do not use sequence/event IDs as authorization |
| Time | timestamptz/aware UTC for instants; user IANA timezone and local weekday/time only for recurring availability. Reject naive inputs and ambiguous/nonexistent DST times according to approved API policy; timestamps are not optimistic versions |
| Names | Retain existing naming_convention; supply descriptive CHECK names, explicit collision-safe names for composite/partial indexes and owner FKs. Do not globally rename applied constraints |
| Relationships | Bidirectional back_populates only where useful; cross-domain references normally use IDs/query DTOs, not traversal into another service. Explicit loading; no lazy loads during response serialization/SSE. ORM delete cascade must match approved FK behavior; no universal delete-orphan |
| Enumerations | Prefer typed application enums plus named text CHECKs for evolving source states, rather than introducing PostgreSQL native ENUM lifecycle complexity without approval. Validate complete transition state machines in services |
| JSONB | Freeze bounded per-kind Pydantic request/persistence schemas, schema version and allowed fields; reject privilege/control fields. Replace whole values or use explicitly tested mutation tracking; nested in-place JSON edits must not silently disappear. No arbitrary JSON-to-SQL/LLM tools |
| Vector | Source document_chunks proposes vector(768), not approved dimensions. Migration dimension/model and a compatible ORM adapter must be selected/tested before mapping/ingestion. No pgvector Python adapter is declared currently; do not install one or invent an untested custom type during this task |
| Unit of work | Workflow/service owns Session.begin and one commit; repositories neither commit nor open a separate Session. get_session remains rollback-on-cleanup; pool/Session never shared across concurrent tasks |
| External work | Provider/judge/OAuth/object-storage calls outside database transactions; persist safe job/request references and reconcile terminal result in a fresh bounded unit of work |
| Repositories | Explicit domain queries, owner/scope filters and pagination; no generic CRUD exposed directly as resource API; no global session or automatic nested commit |
| Concurrency | Expected version/input hash for plans/switches/preferences, graph-row lock for DAG writes, user-skill lock for evidence replay, source-row lock for grade/review once. Add approved integer version columns where source lacks them; do not equate content semantic version with generic row revision |
| Optimistic versioning | version_id_col may guard ORM flush updates; bulk DML bypasses that mechanism, so use explicit WHERE expected-version, increment and affected-row checks for service CAS operations |
| Errors | Roll back failed transaction before reuse; map named unique/FK/check/stale errors to approved 409/422 or inaccessible-object response. Never return driver input values, SQL parameters, hidden keys or raw exceptions. Bounded whole-UOW retry only for retryable concurrency errors with idempotency |
| Fixtures | Synthetic identities and actor scopes; Alembic-managed real PostgreSQL for FK/partial-index/RLS/vector/concurrency semantics. No SQLite substitute or metadata.create_all migration test. Session fixtures close/rollback and isolate per test or purpose-owned instance |

## Proposed correction controls

Published content/graph/role/model definitions are immutable; corrections create reviewed versions. Server-generated grades/evidence/projections are protected from student writes independently of ORM field typing. CHECKs that allow NULL do not imply a populated graded score; approve explicit state-dependent non-null/check invariants. Numeric probability/weight precision and tolerance must be agreed before model fixtures are frozen; no measured model accuracy is implied.

Adding an owner composite FK often needs a matching referenced UNIQUE key even when the referenced row also has a globally unique ID; review names/index redundancy, both logical identity and owner columns, and NULL behavior. Actor-scoped queries still execute when the DB rejects a mismatched pair. Keep migration-history permissions excluded from general domain grants. A future provisioner rerun must preserve the approved grant matrix.

References: [SQLAlchemy typed declarative tables](https://docs.sqlalchemy.org/en/21/orm/declarative_tables.html), [version counters and bulk-operation limitation](https://docs.sqlalchemy.org/en/21/orm/versioning.html), [PostgreSQL constraints](https://www.postgresql.org/docs/17/ddl-constraints.html). These inform proposals; they do not authorize a model or migration.

## Task 005.2B approved subset

The three-table catalog foundation, shared metadata registration, internal bounded
graph service and permission fence are implemented under explicit developer approval.
All other proposals remain pending. See [implementation report](../../engineering/task-005.2-report.md).
