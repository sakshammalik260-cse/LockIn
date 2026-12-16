# Database access and local provisioning

## Role boundaries

| Identity | Purpose | Permissions |
| --- | --- | --- |
| Task 002 `POSTGRES_USER` | Explicit local bootstrap administrator | Existing superuser; initializes vector and provisions roles only |
| `lockin_migrator` | Alembic/schema owner | Owns `lockin` schema and its objects; no superuser, CREATEDB, CREATEROLE, replication or BYPASSRLS |
| `lockin_app` | Normal API runtime | CONNECT, schema USAGE, SELECT only on skills/graph_versions/skill_edges |

Runtime cannot own/create schemas, create tables, alter migration-owned tables,
create temporary tables, create roles/databases, assume the migration role, or modify
`lockin.alembic_version`. It has no inherited role memberships. The engine validates
its effective role restrictions on each new physical connection before use.

Roles are PostgreSQL cluster-wide; schema and database grants are database-scoped.
Provisioning changes only the named local application/test database and the two
explicitly managed roles. It does not alter access rules on unrelated databases;
other databases' existing PUBLIC grants remain their owners' responsibility.
The bootstrap administrator remains available in the ignored environment file and
is never used by normal API code or Alembic.

## Repeatable local provisioning

Start existing infrastructure, then from the repository root:

```text
docker compose up -d --wait --wait-timeout 120
uv run --locked --package lockin-api python -m lockin_api.db.provision
```

The script accepts administrator credentials through the ignored root `.env` and
real environment overrides (`POSTGRES_HOST`, default loopback, plus the existing
POSTGRES variables). It refuses remote hosts and system databases. It uses safely
quoted identifiers, a transaction/advisory lock, and SCRAM password verifiers rather
than plaintext DDL password literals. It never prints credentials.

If absent, the script generates distinct local role passwords and **appends**
`APPLICATION_DATABASE_URL` and `MIGRATION_DATABASE_URL`. It preserves every existing
value, including Task 002's legacy/bootstrap `DATABASE_URL`. Existing role URLs must
match the local database, role and port. Do not reuse bootstrap passwords. Run one
provisioner at a time; coordinate role/password changes with application connections.

Existing roles must carry the provisioner's management comment; unexpected ownership
or role memberships abort provisioning instead of taking over unrelated resources.
The connected database's `lockin` schema must be absent or already owned by the
migration role. No database, volume, table or existing row is deleted.

Provisioning revokes PUBLIC database access/TEMP and public-schema CREATE in the
**target database**, grants the two roles CONNECT, and creates the `lockin` schema
owned by `lockin_migrator`. Runtime receives only allowlisted SELECT on the three implemented catalog tables.
Unknown tables, columns, sequences and application functions remain inaccessible. Default privileges are configured **FOR ROLE
lockin_migrator**, because PostgreSQL applies the creating role's defaults. Future
migrations must actually execute as that role. PUBLIC execution of future functions
is revoked; grant application function execution only deliberately. Migration-history
access is explicitly revoked after general table grants.

A fresh empty volume runs the existing PostgreSQL initialization SQL to enable
`vector`. An existing volume skips that entrypoint stage. Role provisioning is a
separate explicit command that works against both, requires vector to exist, and
is safe to repeat. It is not a replacement for migrations. Password/environment
changes alone do not modify existing PostgreSQL roles. Re-running this tool applies
the preserved role credentials; credential rotation requires coordinated review.

## SQLAlchemy engine and sessions

The engine is synchronous SQLAlchemy 2.1 using Psycopg 3. Pool defaults per process:
5 persistent connections, 5 overflow connections, 3-second checkout timeout,
3-second connection timeout, pre-ping enabled and 3-second SQL statement timeout.
Search path is `lockin,public`; all future mapped tables also use explicit `lockin`
metadata. Multiply connection limits by API workers before sizing PostgreSQL.
SQL parameters are hidden in engine exception rendering. This does not make arbitrary
query logging safe for student data; keep SQL echo and credential logging disabled.

`db/base.py` supplies the declarative base and named PK/FK/unique/index/check
constraints. Check constraints need explicit descriptive names. Ten domain models
are registered after Task 005.3D.2; no code uses `metadata.create_all()`.

`get_session` is a FastAPI generator dependency. It yields one request-scoped session,
rolls back uncommitted work and closes it on success or exception. It never commits
implicitly. Future synchronous routes use `Depends(get_session)` and explicitly
wrap work in `session.begin()`. Do not share a session across requests or concurrent
threads/tasks. Finish transactions before streaming responses or scheduling work.

For non-request units of work, `transaction(factory)` owns a session and transaction:
commit once on success, rollback on exceptions, always close. Keep network/AI calls
outside database transactions. Do not add helper-level commits that split a business
operation. Engine disposal belongs to lifespan shutdown, not individual routes.

## Verification and production boundaries

The real integration suite authenticates separately as runtime and migration roles,
checks role flags and ownership, confirms DDL denial and default privileges, exercises
commit/rollback and identity sequences, and checks pgvector. Probe tables exist only
in newly created test databases. See backend-configuration.md for exact commands.

This remains local development: bootstrap credentials are present locally, PostgreSQL
TCP has SCRAM but no TLS, local Unix sockets retain upstream trust authentication,
and roles do not yet have domain authorization/RLS policies. No student data belongs
here. Production requires external secret management, network/TLS controls, backups,
least-privilege operational access, role/credential rotation, tested recovery and an
approved data/security design. No cloud infrastructure is provisioned by these tools.

References: [PostgreSQL schema privileges](https://www.postgresql.org/docs/17/ddl-schemas.html),
[default privileges](https://www.postgresql.org/docs/17/sql-alterdefaultprivileges.html),
[SQLAlchemy Psycopg dialect](https://docs.sqlalchemy.org/en/21/dialects/postgresql.html#module-sqlalchemy.dialects.postgresql.psycopg).

## Task 005.2B writer boundary

Provisioning removes current table/column/sequence/function grants and both global and
schema-scoped runtime defaults before applying the three-table SELECT allowlist. Reruns
retain this fence. The internal catalog service requires a clean, active caller-owned
Session; the caller begins/commits/rolls back. Commands use savepoints to remove failed
edits even when callers catch errors. No migration credentials enter FastAPI.
Published-only API projections and authenticated authoring remain future work; base-table
SELECT includes non-personal drafts. Owner SQL can bypass DAG validation and TRUNCATE or
alter/drop guards; migration/admin identities are trusted, never public authoring roles.

## Task 005.3B private identity boundary

Revision 0004 adds app_users/auth_identities/profiles/user_roles. lockin_app has no
read/write privileges on any of them. All four enable RLS, with no policies and no
FORCE: non-owners default-deny even under temporary test grants, while the trusted
lockin_migrator owner bypasses RLS. This is not authenticated per-student access.
No GUC actor context, production database identity or SECURITY DEFINER function was
added. Existing provisioning removes unexpected private table/column/function grants
and regrants SELECT only to catalog tables. No additional grant allowlist is required.
The provider-independent identity service accepts only a clean caller-owned Session;
callers begin/commit/rollback, commands isolate failures with savepoints. No FastAPI
handler or startup path imports migration credentials or provisions accounts.

## Task 005.3C.2 consent persistence boundary

Revision 0005 adds only private consents. All five identity/consent tables have zero
runtime/PUBLIC table or column grants, enabled RLS with zero policies, no FORCE.
Guard functions have no runtime/PUBLIC EXECUTE; no definer function or new role exists.
The same fence/provisioner revokes accidental private table/column/function grants
and preserves SELECT on exactly skills/graph_versions/skill_edges. Migrator remains
a trusted synthetic persistence caller, never a request-handler identity.

Consent services accept clean explicit caller transactions, reject non-READ-COMMITTED
isolation, use command savepoints and cap lock/statement timeouts at 1s/3s while
preserving tighter caller limits and restoring prior settings. Parent account locks
serialize lifecycle and consent events. Policy catalogues are synthetic-only inputs;
default authority enables no optional processing. See [deviations](consent-source-deviations.md)
and [report](task-005.3C.2-report.md). This does not enable a consent API or actor policies.

## Task 005.3C.3 synthetic authorization boundary

The [authorization contract](../architecture/authorization-foundation.md) adds owner-operated synthetic actor validation, narrow read decisions and an opt-in transaction/pool helper. No production engine, request dependency, grants, policies, roles or migrations are changed. The parent locking flow requires privilege unavailable under the conditional runtime matrix; it remains an operational activation blocker. Disposable fixtures verify the exact column matrix and RLS predicates, then restore the existing fence. Custom settings never authenticate a principal.

## Task 005.3D.2 institution and membership boundary

Revision `0006_institution_membership` adds `institutions` and `memberships`. Both enable
RLS with zero policies, no `FORCE`, and zero `lockin_app` / `PUBLIC` table, column, or
guard-function privileges. `lockin.guard_institution()` and `lockin.guard_membership()`
are `SECURITY INVOKER` with fixed `search_path=pg_catalog,lockin` and enforce canonical
`app_users -> institutions -> memberships` parent locking. Existing catalog `SELECT`
remains restricted to `skills`, `graph_versions`, and `skill_edges`. See
[deviations](institution-source-deviations.md) and [report](task-005.3D.2-report.md).

## Task 005.4.2 role template boundary

The three role template tables in 0007 enable RLS with zero policies/no FORCE and zero lockin_app/PUBLIC table, column or guard-function privileges. Existing catalog SELECT remains limited to skills, graph_versions and skill_edges. Internal commands use the migration owner's synthetic test connection; they are not production request handlers. Sorted graph locks precede role and sorted version locks, including cross-graph publication replacement. Structural publication supplies no human-review or authentication authority. See [report](task-005.4.2-report.md).

## Task 005.4.3 draft content boundary

The three content tables in 0008 retain zero runtime/PUBLIC table, column and guard-function privileges, RLS with no policies/no FORCE, and no public ready-content interface. Source author FKs record existing synthetic identity provenance; they do not grant author capability. Commands lock author (creation only), graph, item, version, and own savepoints without internal commits. Existing graph SELECT grants remain the only catalog runtime allowlist. See [report](task-005.4.3-report.md).

## Task 005.4.4 governance boundary

Four governance/private assessment tables use no-policy RLS/no FORCE and zero runtime/PUBLIC table, column or new function privileges. Existing graph SELECT remains the three-table allowlist. Reviewer eligibility is synthetic active existing reviewer/admin, independent from author; global role mutation remains denied. Workflows lock sorted reviewer users, graphs, content parents and versions, and use owner write ports in catalog/learning/coding under one caller transaction. Production publication is not activated. See [report](task-005.4.4-report.md).
