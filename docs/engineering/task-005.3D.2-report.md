# Task 005.3D.2 — institution and membership foundation

9 December 2026, Asia/Calcutta. Developer review handoff; no stage, commit, push,
merge, branch change, provider setup, deployment, or developer database mutation is
performed.

## 1. Starting state and authorization

- Branch: `feature/institution-foundation`, starting and current `HEAD` `60a88cbd`
  (`Merge pull request #16 from sakshammalik260-cse/feature/authorization-foundation`).
- At preflight, only [Task 005.3D.1 checkpoint](task-005.3D.1-checkpoint.md) was
  untracked, all 17 original specification files were verified intact, 8 domain models
  were registered, and linear migration head was `0005`.
- Explicit developer approval covers decisions D1–D6 in
  [Task 005.3D.1 checkpoint](task-005.3D.1-checkpoint.md), subject to the Task
  005.3D.2 clarifications. No material conflict was found between the checkpoint and
  the implementation clarifications (filename `0006_institution_membership`, explicit
  pending-to-active membership creation/activation flow, and non-cascading effective
  affiliation evaluation).

## 2. Implemented database schema and migration

Revision `0006_institution_membership` (`down_revision = "0005"`) adds **only**
`lockin.institutions` and `lockin.memberships`. Revisions `0001–0005` are unchanged.
Shared metadata now registers **10 domain models** (11 PostgreSQL tables in `lockin`
including `alembic_version`). All deviations from original `schema.sql` are recorded in
[institution-source-deviations.md](institution-source-deviations.md).

### `lockin.institutions`

| Column | Definition & constraints |
| --- | --- |
| `id` | `UUID NOT NULL PRIMARY KEY DEFAULT gen_random_uuid()` (`pk_institutions`); immutable |
| `name` | `TEXT NOT NULL`; `ck_institutions_name_bounded`: `char_length(name) BETWEEN 1 AND 200 AND name ~ '[^[:space:]]'` |
| `slug` | `TEXT COLLATE "C" NOT NULL`; `uq_institutions_slug` (`UNIQUE`); `ck_institutions_slug_canonical`: `char_length(slug) BETWEEN 1 AND 100 AND slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'`; immutable |
| `status` | `TEXT NOT NULL DEFAULT 'active'`; `ck_institutions_status_allowed`: `status IN ('active','suspended','retired')` |
| `version` | `BIGINT NOT NULL DEFAULT 1`; `ck_institutions_version_positive`: `version >= 1` |
| `created_at` | `TIMESTAMPTZ NOT NULL DEFAULT now()`, overwritten by `clock_timestamp()` on insert; immutable |
| `updated_at` | `TIMESTAMPTZ NOT NULL DEFAULT now()`, stamped by `clock_timestamp()` on insert/update |
| `retired_at` | `TIMESTAMPTZ NULL`; `ck_institutions_retired_timestamp`: `(status = 'retired') = (retired_at IS NOT NULL)`; `ck_institutions_retired_after_created` |

### `lockin.memberships`

| Column | Definition & constraints |
| --- | --- |
| `id` | `UUID NOT NULL PRIMARY KEY DEFAULT gen_random_uuid()` (`pk_memberships`); immutable |
| `institution_id` | `UUID NOT NULL`, `fk_memberships_institution_id_institutions` -> `lockin.institutions(id) ON DELETE NO ACTION`; immutable |
| `user_id` | `UUID NOT NULL`, `fk_memberships_user_id_app_users` -> `lockin.app_users(id) ON DELETE NO ACTION`; immutable |
| `cohort` | `TEXT COLLATE "C" NOT NULL`; `ck_memberships_cohort_bounded`: `char_length(cohort) BETWEEN 1 AND 64 AND cohort ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$'` |
| `membership_role` | `TEXT NOT NULL`; `ck_memberships_role_allowed`: `membership_role IN ('student','coordinator')` |
| `status` | `TEXT NOT NULL DEFAULT 'pending'`; `ck_memberships_status_allowed`: `status IN ('pending','active','suspended','revoked')` |
| `version` | `BIGINT NOT NULL DEFAULT 1`; `ck_memberships_version_positive`: `version >= 1` |
| `created_at` | `TIMESTAMPTZ NOT NULL DEFAULT now()`, overwritten by `clock_timestamp()` on insert; immutable |
| `updated_at` | `TIMESTAMPTZ NOT NULL DEFAULT now()`, stamped by `clock_timestamp()` on insert/update |
| `activated_at` | `TIMESTAMPTZ NULL`; `ck_memberships_activated_after_created`; `ck_memberships_active_has_activated_at`; preserved across suspension/reinstatement |
| `revoked_at` | `TIMESTAMPTZ NULL`; `ck_memberships_revoked_timestamp`; `ck_memberships_revoked_after_created` |

Indexes on `lockin.memberships`:
- `uq_memberships_nonterminal_pair`: unique partial index on `(institution_id, user_id) WHERE status IN ('pending','active','suspended')`
- `ix_memberships_user_id`: `(user_id, status)`
- `ix_memberships_institution_cohort`: `(institution_id, cohort, status)`

Two `SECURITY INVOKER` trigger functions (`lockin.guard_institution()` and
`lockin.guard_membership()`, fixed `search_path=pg_catalog,lockin`) enforce physical
`DELETE` denial, immutable identity fields, valid transitions, `version + 1` updates,
parent `FOR NO KEY UPDATE` locks (`app_users` then `institutions`), and timestamp
stamping. Both tables enable RLS with zero policies and no `FORCE`, and retain zero
`lockin_app` / `PUBLIC` privileges. Downgrade `0006 -> 0005` drops `memberships`,
`institutions`, and both guard functions without touching `0001–0005`, `vector`, or the
`0002` permission fence.

## 3. Business rules, lifecycle transitions, and service interfaces

- **Institution lifecycle**: `active <-> suspended`, `active -> retired`, `suspended -> retired`; `retired` is terminal and immutable (`name`, `slug`, `status` cannot change).
- **Membership lifecycle**: `pending -> active | revoked`, `active -> suspended | revoked`, `suspended -> active | revoked`; `revoked` is terminal and immutable.
- **Multiple institutions & rejoin history**: Users may hold memberships across multiple institutions simultaneously; at most one non-terminal membership exists per `(institution_id, user_id)`. Once `revoked`, historical rows remain intact and a subsequent membership creates a new row.
- **Activation, reinstatement, and non-cascading suspension**: Creating `pending`, activating, or reinstating a membership requires both `app_users.status == 'active'` and `institutions.status == 'active'`. Suspending or retiring an institution never silently mutates stored membership rows; `evaluate_effective_membership()` and `effective_only=True` listings fail closed when either parent is inactive. Revocation remains permitted regardless of user or institution state.
- **Role & consent boundaries**: Institution-scoped `coordinator` membership grants no global `admin` or `campus` privileges, no private student data access, and no `institution_analytics` consent.
- **Transactional service contract (`lockin_api.campus.service`)**:
  - Requires explicit caller-owned `Session.begin()`, clean identity map, `READ COMMITTED` isolation, and command savepoints with bounded `lock_timeout <= 1s` / `statement_timeout <= 3s`.
  - Canonical lock order: `app_users -> institutions -> memberships`.
  - Institution primitives: `create_institution`, `get_institution`, `get_institution_by_slug`, `update_institution`, `transition_institution`, `suspend_institution`, `reinstate_institution`, `retire_institution`.
  - Membership primitives: `create_pending_membership`, `transition_membership`, `activate_membership`, `suspend_membership`, `reinstate_membership`, `revoke_membership`, `update_membership_assignment`, `get_membership`, `evaluate_effective_membership`, `list_user_memberships`, `list_institution_memberships` (cursor-paginated, bounded `limit <= 100`, filterable by `cohort`, `membership_role`, `status`, `effective_only`).

## 4. Changed-file inventory

New files:
- `apps/api/src/lockin_api/campus/__init__.py`
- `apps/api/src/lockin_api/campus/models.py`
- `apps/api/src/lockin_api/campus/service.py`
- `database/migrations/versions/0006_institution_membership.py`
- `apps/api/tests/test_campus.py`
- `apps/api/tests/test_campus_integration.py`
- `tests/engineering/test_campus_foundation.py`
- `docs/engineering/task-005.3D.1-checkpoint.md` (existing untracked checkpoint from 005.3D.1)
- `docs/engineering/institution-source-deviations.md`
- `docs/engineering/task-005.3D.2-report.md` (this report)

Updated files:
- `apps/api/src/lockin_api/db/models.py`
- `scripts/integration.py`
- `apps/api/tests/test_integration.py`
- `apps/api/tests/test_graph_integration.py`
- `apps/api/tests/test_identity_integration.py`
- `apps/api/tests/test_consent_integration.py`
- `apps/api/tests/test_authorization_integration.py`
- `database/schemas/README.md`
- `database/schemas/domain-ownership.md`
- `docs/README.md`
- `docs/decisions/decision-register.md`
- `docs/engineering/ci-cd.md`
- `docs/engineering/database-access.md`
- `docs/engineering/database-migrations.md`
- `docs/engineering/domain-migration-plan.md`
- `docs/engineering/domain-migration-plan.json`
- `docs/engineering/task-005-breakdown.md`
- `docs/specifications/TRACEABILITY.csv`

## 5. Verification results

Verification completed on **15 December 2026, Asia/Calcutta**, on
`feature/institution-foundation` at unchanged `HEAD` `60a88cbd`. The existing
implementation was retained. Only the campus integration assertion described below,
trailing whitespace in the new migration, and this verification record were corrected
during resumption. No application behavior, dependency, prior migration, quality gate,
or specialized cybersecurity scope was changed.

### Executed gates

All commands ran from the repository root using Node 26.13.0, pnpm 10.34.9,
Python 3.12.16 and uv 0.13.6.

| Gate / command | Actual result |
| --- | --- |
| `pnpm.cmd run setup:dev` | Passed: frozen pnpm install and locked uv sync; no dependency changes |
| `uv run --locked --package lockin-api python -m scripts.quality backend` (the `check:api` implementation) | Passed: lock/sync checks, Ruff lint and format (72 files), mypy (71 source files), **293 unit/engineering tests**, warnings as errors, zero skips/failures/errors; final pytest duration 58.85s |
| Backend compatibility and advisory audit (included above) | All 80 installed packages compatible; OSV checked 81 locked registry packages, zero packages with advisories |
| `uv run --locked --package lockin-api python -m scripts.integration isolated` (the `test:integration` implementation) | Passed: **100 PostgreSQL integration tests**, zero skips/failures/errors; final pytest duration 93.15s; exact required-identity gate passed |
| `pnpm.cmd run check:web` | Passed: ESLint, Next route generation, TypeScript, production build and pnpm audit; no known vulnerabilities |
| `uv run --no-project --python 3.12.16 python -m scripts.ci_tools workflows` | Passed: actionlint YAML/expression validation; ShellCheck unavailable locally (see limitations below) |
| `uv run --no-project --python 3.12.16 python -m scripts.ci_tools secrets` | Passed: existing redacted history and current versionable-source scans, including untracked implementation files |
| `uv run --locked --package lockin-api python -m scripts.verify_specifications` | Passed: all 17 originals, 10 archive entries, 61 source tables, 103 operations, 110 schemas, 116 traceability rows, 84 token values, 28 contrast pairs and 343 local links; zero credential-pattern hits |
| Existing Docker CLI: `compose config --quiet` and `info --format '{{.OSType}} {{.ServerVersion}}'` | Passed without printing interpolated configuration; Linux daemon 29.10.1 |
| `git diff --check` plus `git diff --no-index --check -- /dev/null <path>` for every untracked file | Passed for tracked changes and all ten new files; trailing spaces in the new migration SQL were removed |

### Regression preservation and campus evidence

- **216 previous unit/engineering cases preserved**: all prior non-integration test
  source files match their `HEAD` Git blobs, including parametrization. The final
  293-case JUnit report consists of those 216 cases, **67 new campus unit cases** and
  **10 campus engineering identity checks**. The full collection contains 393 cases;
  the unit gate deselects the 100 integration cases by marker.
- **90 previous required PostgreSQL identities preserved verbatim**: an AST comparison
  of `HEAD:scripts/integration.py` against the working file proves the old 90-name set
  is a subset of the current 100-name set. All 100 required identities passed in the
  final JUnit report. The integration collection contains 315 API cases and deselects
  215 non-integration cases; engineering cases are executed by the unit gate.
- All **10 campus PostgreSQL identities** passed: creation/retrieval and constraints;
  institution lifecycle/retirement/concurrency; membership constraints/FKs;
  multiple institutions and rejoin history; lifecycle/activation timestamps and parent
  guards; effective affiliation without cascade; pagination/filtering/rollback;
  concurrent creation and lifecycle races; runtime denial/provisioner reruns; migration
  cycle. These provide synthetic persistence evidence for `FR-25`, `FR-28`, `NFR-01`,
  `NFR-03` and `NFR-06`; they do not establish deferred product acceptance.
- **Exactly ten registered domain models**: `skills`, `graph_versions`, `skill_edges`,
  `app_users`, `auth_identities`, `profiles`, `user_roles`, `consents`, `institutions`,
  `memberships`. Alembic has one linear head, **`0006`**, with parent `0005`.
- Real PostgreSQL tests passed fresh upgrade through `0006`, full downgrade to base
  and re-upgrade, `0006 -> 0005 -> 0006`, repeated head upgrade, and `alembic check`
  with no generated operations. The campus cycle verifies the preexisting active
  account survives its downgrade and that pgvector 0.8.7 remains installed; previous
  graph, identity and consent migration regression cases also passed. At head there
  are ten domain tables plus `alembic_version`; at `0005` there are eight plus history.
- All **17 original specification files are byte-identical to `HEAD`** and pass the
  source-manifest hashes. Revisions **`0001` through `0005` have identical Git blob
  hashes** after repository line-ending normalization; none was edited. Windows
  checkout line endings are not treated as a migration content change.
- Both isolated runs used generated credentials, random loopback ports, pinned images
  and fresh UUID `lockin-ci-*` tmpfs projects. PostgreSQL 17.12, pgvector 0.8.7,
  authenticated Valkey PING and application readiness passed. Owned containers,
  networks and generated state were cleaned after both the failed and successful
  runs; developer databases and named volumes were untouched.

Local ignored evidence: `reports/unit.xml`, `reports/integration.xml`,
`reports/task004-validation.json` and `reports/task0053d2-preservation.json`.
Traceability retains links to this report for the executed campus evidence.

### Resolved failure and verification limitations

The first isolated run produced **99 passes and one failure** in
`test_campus_runtime_denial_and_provisioner_rerun`: passing the string `PUBLIC` to
`has_table_privilege()` attempts to resolve a role that does not exist. The corrected
test inspects PUBLIC ACL entries using `aclexplode()` and grantee OID 0 for tables
and trigger functions, including default ACLs, while retaining the runtime-role
privilege assertions. The full backend and isolated integration gates then passed.
No privilege restriction or required test was removed.

The first `pnpm.cmd` on PATH references a missing Corepack module. The existing
`%APPDATA%/npm/pnpm.cmd` is the pinned 10.34.9 version and was selected with a
process-local PATH adjustment; global configuration was untouched. The initial
sandboxed uv invocation could not access its existing external cache; the required
gates subsequently ran with approved cache/tool access. There were no remaining
network or dependency-audit failures. Expected pool-reset error logs came from
passing, intentionally fault-injected authorization regressions.

**Outstanding local blockers: none.** ShellCheck is unavailable on this Windows host;
actionlint passed, but local shell analysis is not claimed. GitHub-hosted checks,
including available ShellCheck coverage, remain to be executed after publication.
The approved foundation is ready for developer review and PR publication on the
strength of these local gates; production activation and the teammate's separately
delegated cybersecurity work are not certified by this task. No staging, commit,
push, merge, branch change or publication was performed.

## 6. Specification preservation, limitations, and next task

- **Original specifications**: All 17 files under `docs/specifications/original/` remain byte-identical.
- **Remaining limitations**: No `curriculum_subjects`/`subject_skills` (`0016`), no `FR-28` analytics/suppression, no operational RLS policies or runtime `lockin_app` grants, no live OIDC/institutional affiliation verification, and no public API routes or frontend UI exist yet.
- **Recommended next implementation task**: Separately review and authorize either (a) live identity-resolution/session provenance and narrow parent-lock command interfaces required before activating operational RLS/grants, or (b) the catalog/curriculum persistence extensions (`0007` role templates / `0016` curriculum subjects) after appropriate schema review.
