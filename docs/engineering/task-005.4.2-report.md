# Task 005.4.2 — career role template foundation

15 December 2026, Asia/Calcutta. Local developer review handoff.

## 1. Authorization and preserved starting state

Started and remained on `feature/career-learning-catalog`, HEAD `b431017e` (PR #18).
Institution commit `a7129bc5` is merged. At entry only the
[005.4.1 checkpoint](task-005.4.1-checkpoint.md) was untracked, migration head was
0006 and metadata registered ten domain models. Pytest baseline collection recorded
293 unit/engineering cases and 100 required PostgreSQL identities in ignored local
`reports/role-baseline.json`. All 17 original specification hashes validated.

Explicit approval covers C1-C6; C7/C8 remain architecture only. No branch change,
staging, commit, push, merge, production access or developer database migration occurs.
No dependency, toolchain, image pin or quality gate is weakened.

## 2. Implemented schema

`0007_role_templates` is revision 0007, parent 0006. Exactly three catalog tables and
three SECURITY INVOKER guard functions are added. Shared metadata registers **13**
domain models; the `lockin` schema has **14 tables including alembic_version**.
All source deltas are in [role-source-deviations.md](role-source-deviations.md).

| Table | Columns / constraints |
| --- | --- |
| career_roles | UUID id PK, canonical unique C-collated slug (1–100), nonblank title (1–200), description (<=10000, default empty); immutable identity/labels |
| role_versions | UUID id PK, NO ACTION role/graph FKs, positive INTEGER semantic version, draft/published/retired state (draft default), BIGINT revision >=1 default 1, TIMESTAMPTZ created_at default now(), nullable published_at/retired_at; unique role/version and state-dependent chronology |
| role_requirements | UUID version/skill composite PK, NO ACTION FKs, NUMERIC(12,6) weight 0.000001–999999.999999, NUMERIC(7,6) target 0.000001–1, SMALLINT semester 1–8, positive INTEGER effort_minutes, BOOLEAN is_required default true |

Explicit indexes: `uq_role_versions_published` unique role_id WHERE state='published',
`ix_role_versions_graph_id`, `ix_role_requirements_skill_id`. Existing PK/unique
indexes cover parent lookup. Guards `guard_career_role`, `guard_role_version` and
`guard_role_requirement` have fixed pg_catalog,lockin search paths. They enforce
immutable identity, draft-only requirement writes, legal lifecycle/revision changes,
terminal retirement and server timestamps. No deletion service is exposed.

Services reject non-Decimal, nonfinite, out-of-range or more-than-six-fractional-place
values before SQL. Database NUMERIC itself rounds excess scale; the distinction is
documented and tested. New tables enable no-policy RLS without FORCE and retain zero
runtime/PUBLIC table/column/function privileges. Existing graph SELECT grants remain.

## 3. Services, publication and graph integration

`catalog/roles.py` provides create_role, create_role_draft, clone_role_version,
replace_role_requirements, validate_role_version, publish_role_version,
retire_role_version, get_role_version, list_published_roles and load_role_snapshot.
Frozen DTOs contain only catalog records. Publication requires an explicit expected
current UUID (or explicit None), correct optimistic revision and a complete valid
template. Previous publication is retired atomically before activating its replacement.
Semantic allocation and map edits serialize on the role parent; revision increases
once per successful mutation, including retirement of the replaced version.

Validation requires 1–256 explicit skills, a mandatory skill, existing IDs, complete
transitive prerequisite closure, mandatory ancestors of mandatory skills and semester
precedence. Within semesters DTO order is topological with deterministic UUID ties.
An edge-free stable skill is valid. Optional skills remain separately identifiable
and are excluded from mandatory_skill_ids; no readiness calculation is implemented.

The existing bounded graph algorithms and edge tables are reused. A graph is pinned
for each immutable role release; there is no duplicated graph or roadmap persistence.
Selection filters both role and graph publication. Explicit internal historical
interfaces can read retired snapshots without cascading retirement or weakening the
existing published-graph prerequisites function. Cloning creates a new draft for
correction, optionally using another graph. Publication is synthetic structural
validation, not independently reviewed human publication or production authorization.

## 4. Transactions and concurrency

Commands require clean explicit caller-owned Session.begin(), active READ COMMITTED
transactions and command savepoints. No internal commit or separate Session is opened.
Timeouts are capped at 1s lock / 3s statement, preserving tighter caller limits and
restoring prior settings. Validation/SQL failures unwind their savepoint; errors are
stable codes without parameters or driver messages.

Lock order is sorted graph UUIDs -> career role parent -> sorted role-version UUIDs.
Publication resolves target and explicit expected-current graph IDs before any role
lock. After locks, it re-reads state/revisions/current publication and rejects stale
expectations. Thus cross-graph replacement never acquires a graph lock after a role
lock. Cloning likewise locks source and target graphs first. Barrier races cover
allocation, revision edits and competing publication. Caller rollback restores the
previous publication and replacement draft.

## 5. Changed-file inventory

Modified tracked files (21):

- `apps/api/src/lockin_api/catalog/models.py`
- `apps/api/src/lockin_api/db/models.py`
- `apps/api/tests/test_authorization_integration.py`
- `apps/api/tests/test_campus_integration.py`
- `apps/api/tests/test_consent_integration.py`
- `apps/api/tests/test_graph_integration.py`
- `apps/api/tests/test_identity_integration.py`
- `apps/api/tests/test_integration.py`
- `database/schemas/README.md`
- `database/schemas/domain-ownership.md`
- `docs/README.md`
- `docs/architecture/domain-foundation/domain-architecture.md`
- `docs/decisions/decision-register.md`
- `docs/engineering/ci-cd.md`
- `docs/engineering/database-access.md`
- `docs/engineering/database-migrations.md`
- `docs/engineering/domain-migration-plan.json`
- `docs/engineering/domain-migration-plan.md`
- `docs/engineering/task-005-breakdown.md`
- `docs/specifications/TRACEABILITY.csv`
- `scripts/integration.py`

New files (8, including the unchanged checkpoint present at entry):

- `apps/api/src/lockin_api/catalog/roles.py`
- `apps/api/tests/test_roles.py`
- `apps/api/tests/test_roles_integration.py`
- `database/migrations/versions/0007_role_templates.py`
- `docs/engineering/role-source-deviations.md`
- `docs/engineering/task-005.4.1-checkpoint.md`
- `docs/engineering/task-005.4.2-report.md`
- `tests/engineering/test_role_foundation.py`

## 6. Verification results

| Executed gate | Actual result |
| --- | --- |
| `pnpm.cmd run setup:dev` | Passed: frozen pnpm install and locked uv sync; no dependency changes |
| `pnpm.cmd run check:web` | Passed: ESLint, route types, TypeScript, production build and advisory audit; no known vulnerabilities |
| `uv run --locked --package lockin-api python -m scripts.quality backend` (`check:api` implementation) | Passed: locked environment, Ruff lint/format (77 files), mypy (76 source files), **354 unit/engineering passes**, zero failures/errors/skips, warnings as errors; final pytest 59.51s |
| Backend installed compatibility / OSV audit (included above) | All 80 installed packages compatible; 81 locked registry packages checked, zero packages with advisories |
| `uv run --locked --package lockin-api python -m scripts.integration isolated` (`test:integration` implementation) | Passed: **108 real PostgreSQL cases**, zero failures/errors/skips, all exact required identities present; final pytest 101.90s |
| `uv run --no-project --python 3.12.16 python -m scripts.ci_tools workflows` | Passed: actionlint YAML/expression checks; ShellCheck unavailable locally, not claimed executed |
| `uv run --no-project --python 3.12.16 python -m scripts.ci_tools secrets` | Passed: redacted working-tree/history scan; 338 current text inputs, 437 history text inputs across 37 commits |
| `python -m scripts.verify_specifications` through root `.venv` | Passed: all 17 originals, 10 archive entries, 61 tables, 103 API operations, 110 schemas, 116 traceability rows, 84 token values, 28 contrast pairs, 387 local links, zero credential-pattern hits |
| Docker Linux daemon / `compose config --quiet` | Passed: Linux 29.10.1; interpolated configuration was not printed |
| Tracked and untracked whitespace | Passed: git diff --check and no-index --check for all eight untracked files |

Pinned Node 26.13.0, pnpm 10.34.9, Python 3.12.16 and uv 0.13.6 were retained.
The existing pinned pnpm at `%APPDATA%/npm` was selected using process-local PATH,
avoiding the already-broken Corepack shim without global configuration changes.

Final unit collection contains 462 cases: 354 selected, 108 integration deselected.
The 354 passes preserve **all 293 previous cases**, plus **53 role unit cases** and
**eight engineering identity checks**. Integration selects 108 of 376 API cases;
268 non-integration cases are deliberately deselected by marker. AST and collection
comparison prove the previous 100 required identities remain a subset of the new 108.
No test identity was renamed or replaced. Existing integration assertions were
updated only for the new head/table inventory; prior behavioral assertions remain.

Migration evidence covers fresh upgrades through 0007, full base downgrade/re-upgrade,
0007 -> 0006 -> 0007, repeated head, and empty Alembic metadata comparison. The role
slice downgrade preserves preexisting graph rows and pgvector 0.8.7; previous graph,
identity, consent and campus migration regressions also pass. Metadata has exactly
13 domain models, seven linear revision files and one head, 0007. All 17 original
source files are byte-identical to HEAD and pass manifest hashes. All six previous
migrations have unchanged Git blob hashes after repository line-ending normalization.
Existing graph model definitions and graph implementation are preserved.

Both isolated runs used freshly generated credentials, UUID `lockin-ci-*` projects,
random loopback ports and tmpfs with pinned images. PostgreSQL 17.12, pgvector 0.8.7,
Valkey PING and readiness passed. Owned containers/network/generated state were
removed after both failure and success; developer data and named volumes were not
attached or deleted. No developer environment values were changed.

Local ignored evidence: `reports/unit.xml`, `reports/integration.xml`,
`reports/role-baseline.json`, `reports/task00542-preservation.json` and
`reports/task004-validation.json`.

### Earlier failures and limits of the result

- The first isolated run had 106 passes and two failures. The new infinity test
  expected IntegrityError, whereas PostgreSQL rejects fixed-precision numeric
  infinity earlier as DataError/SQLSTATE 22003. The assertion now accepts the exact
  expected constraint/overflow/not-null SQLSTATEs; rejection was never disabled.
- That first run also returned the existing CampusError `persistence_conflict` in
  institution retirement. Institution implementation and migrations were unchanged.
  The next complete isolated run passed that test and all other cases. Its original
  cause was not established; this is an unexplained non-reproduced baseline failure,
  **not a claimed institution fix**. Retain it as a review/CI observation.
- A newly added dirty-session unit test initially tried to commit its deliberately
  unbound pending ORM object during fixture exit. Explicit rollback fixes teardown;
  the clean-transaction rejection assertion remains and the full backend gate passes.
- Expected authorization pool-reset error logs are intentional fault-injection tests
  that pass. No warnings, skips or gate exceptions were suppressed.

Local final functional gates pass. ShellCheck is unavailable on Windows, and no
GitHub-hosted workflow execution is claimed. Developer review and remote CI, including
checking the baseline transient above, remain before merge. This is a local synthetic
foundation handoff, not a production publication approval.

## 7. Limitations and next task

No content tables/objectives, student enrollment, personalized roadmap generator,
mastery, recommendations, providers, endpoints, UI, live identity, operational grants,
real human-review provenance or durable audit/outbox is implemented. Trusted migration
owner access is for synthetic persistence tests only. Specialized cybersecurity work
remains separately delegated. No production publication readiness is implied.

Recommended next task: review exact 0008 per-kind content/objective draft contracts
under approved C7 direction, then separately authorize content draft persistence.
Keep publication blocked until 0009 governance and eventual audit/authorization review.
