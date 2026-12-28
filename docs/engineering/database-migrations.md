# Database migrations

Head is [0020_github_integration](domain-migration-plan.md#0020-github_integration)
after 0019. Four Integrations tables and a private Projects snapshot extension
bring the total to 52 mapped tables and 53 including Alembic. The revision
updates the existing Operations retry guard for github.sync only. See the
[approved DDL](task-005.8C-proposal.md) and [report](task-005.8C-report.md).

## Layout and configuration

Alembic configuration is `database/alembic.ini`; scripts are under
`database/migrations`, with revisions in `versions/`. The ini uses `%(here)s` for
working-directory-independent script paths and contains no connection URL/password.
Run commands from the repository root, or supply an absolute `-c` configuration path.
The uv-installed editable package supplies application imports.

`env.py` loads validated `MigrationSettings`, uses `MIGRATION_DATABASE_URL` exclusively
and connects as `lockin_migrator` with a short-lived NullPool engine. It uses bounded
connection/SQL timeouts, PostgreSQL transactional DDL and a transaction per revision.
The default migration statement timeout is 30 seconds; an explicit shared
`DATABASE_STATEMENT_TIMEOUT` overrides it. Long operations need a reviewed budget.

Autogeneration uses the shared `Base.metadata`, compares types and limits schema
inspection to `lockin`. Alembic's version table lives in `lockin`, with runtime DML
revoked. Public extension objects are outside the autogeneration scope. Future model
modules must be imported into the metadata registry before generating revisions.
Never use `create_all`, startup migrations or a different role's default privileges.

## Infrastructure baseline

Revision `0001_vector_prerequisite.py` records the administrator-provisioned vector
prerequisite and protects migration metadata. It fails if vector is absent. It adds
no student, course, assessment, roadmap or other domain tables. Its downgrade does
not remove vector, the provisioned schema or roles. This baseline allows the real
upgrade/downgrade/idempotency path to be verified before domain design is imported.

The original detailed product schema must be imported and reviewed **before** domain
models or revisions are authored. No substitute schema has been invented.

## Commands and revision conventions

First provision roles and the schema as documented in database-access.md. Then:

```text
uv run --locked --package lockin-api alembic -c database/alembic.ini heads
uv run --locked --package lockin-api alembic -c database/alembic.ini upgrade head
uv run --locked --package lockin-api alembic -c database/alembic.ini current
uv run --locked --package lockin-api alembic -c database/alembic.ini check
```

`upgrade head` is repeatable. Keep one linear head and use explicit sequential,
zero-padded revision IDs (`0001`, `0002`, ...), descriptive snake-case messages and
explicit `down_revision`. The dependency chain controls deterministic execution;
filenames are for review, not chronological inference. Never edit an applied revision.

After schema/model approval, a future revision can be generated with an explicit ID:

```text
uv run --locked --package lockin-api alembic -c database/alembic.ini revision --autogenerate --rev-id 0002 -m approved_change
```

This is a documented future command, not an instruction to create domain tables now.
Review every generated operation, naming convention, default, lock impact and data
migration. Autogeneration does not understand application intent. Changes that remove
or transform data require explicit approval and a backup/restore plan.

Downgrades are tested only in a newly created test database. A future operator can
use `alembic ... downgrade <revision>` after reviewing that revision and obtaining
any necessary approval. Never run downgrade/reset against existing application data
as a routine troubleshooting step. The shared vector extension must survive downgrade.
Offline SQL generation is supported through Alembic's standard `--sql` mode; inspect
it before execution and keep secrets out of generated artifacts/logs.

## Real tests and local security

The opt-in integration suite creates a new `lockin_test_<uuid>` database as the local
administrator, enables vector there, provisions roles and runs upgrade ? downgrade
? upgrade ? repeated upgrade. It asserts revision state, extension preservation,
autogeneration consistency and denied runtime migration-history writes. It does not
delete or reset existing databases. Test databases are retained per the task boundary;
see backend-configuration.md for their temporary-directory inventory and test commands.

PowerShell and Git Bash use the same uv commands. If Docker is missing from the
PowerShell PATH, use its existing explicit path from local-infrastructure.md. Do not
change global PATH, execution policy, filesystem permissions or PostgreSQL global
configuration. Production migration jobs need private network access, verified TLS,
separate migration secrets, a single authorized runner, backups and deployment review.
The API must never receive administrator credentials or run migrations at startup.

## Task 005.2B revisions

0001 is unchanged. 0002 removes unsafe grants/defaults and intentionally retains the
secure fence on downgrade. 0003 creates exactly three catalog tables, three invoker-rights
guard functions, three row triggers and three explicit edge indexes. Its downgrade drops
children/parents/functions, preserving vector. Test destructive rollback only in disposable
infrastructure. Alembic now connects with search_path=public so lockin is always reflected
explicitly; runtime retains lockin,public. This avoids default-schema FK/history ambiguity.
Historical revisions contain frozen SQL and never import mutable current model/grant code.

## Task 005.3B identity revision

0004_identity_foundation follows 0003 and creates exactly four private identity
tables with four invoker guard functions and four row triggers. Existing revisions
0001/0002/0003 are unchanged. 0004 installs RLS and explicit revocations transactionally.
Downgrade drops children then app_users then guard functions; no vector, catalog or
permission-fence downgrade is required. Only disposable synthetic databases exercise
destructive rollback. Developer databases were not migrated. Consents remain deferred;
auth_identities is an approved extension separate from the 61 source tables.

## Task 005.3C.2 revision 0005

The linear chain is 0001->0002->0003->0004->0005. 0005 adds only consents and two
SECURITY INVOKER guard functions; 0001-0004 are unchanged. ENABLE RLS without policies
or FORCE and zero runtime/PUBLIC grants precede commit. No roles, definer interface,
policy table, provider, startup DDL or developer database mutation is introduced.
Downgrade removes consent history/functions only; populated ledger loss requires
separate explicit approval. Fresh/cycle/repeated-head and metadata comparisons are
executed only in owned disposable tmpfs infrastructure. See [report](task-005.3C.2-report.md).

## Task 005.3D.2 revision 0006

The linear chain is `0001->0002->0003->0004->0005->0006`. `0006_institution_membership`
adds `lockin.institutions`, `lockin.memberships`, three membership indexes, and two
`SECURITY INVOKER` guard functions (`guard_institution()` and `guard_membership()`);
`0001–0005` are unchanged. `ENABLE RLS` without policies or `FORCE` and zero
runtime/`PUBLIC` grants precede commit. Downgrade `0006->0005` drops `memberships`,
`institutions`, and their guard functions only; populated downgrade loses history and
requires separate explicit approval. See [report](task-005.3D.2-report.md).

## Task 005.4.2 revision 0007

0007_role_templates follows 0006 and creates only career_roles, role_versions and role_requirements, three explicit indexes and three SECURITY INVOKER guards. Applied 0001-0006 remain unchanged. Lifecycle/revision guards and draft-only child writes preserve history; downgrade removes the three tables and guards in reverse order, never vector or the permission fence. Destructive cycles are confined to owned synthetic tmpfs infrastructure. Head is 0007 with 13 domain models. See [report](task-005.4.2-report.md).

## Task 005.4.3 revision 0008

0008_learning_content follows 0007, adding only three content tables and three SECURITY INVOKER guards. Metadata registers 16 domain models; lockin has 17 tables including Alembic history. State is constrained to draft; future publication requires an explicitly reviewed migration. Downgrade removes content_skills/content_versions/content_items and guards only, never vector or the permission fence. Revisions 0001-0007 remain unchanged. See [report](task-005.4.3-report.md).

## Task 005.4.4 revision 0009

0009_content_governance follows 0008, adds four source tables, review revision/fingerprint columns and the content lifecycle extension. It freezes canonical SQL hashing and invoker guards; it does not modify 0001-0008 or career role retirement. Downgrade refuses non-draft history; in a fresh synthetic database it restores the frozen 0008 draft guard/CHECK and removes governance children/bindings only. Vector, prior rows and fences remain. Head 0009, nine revisions, 20 domain models. See [report](task-005.4.4-report.md).
