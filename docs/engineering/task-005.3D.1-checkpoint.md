# Task 005.3D.1 — institution and membership architecture checkpoint

9 December 2026, Asia/Calcutta. **PROPOSED — awaiting explicit developer approval.**
This document approves nothing and implements nothing. Only this architecture checkpoint
is added. Application code, database models, Alembic migrations, database privileges,
RLS policies, original specifications, dependencies, developer databases, and Git state
remain unchanged.

## 1. Verified foundation and branch readiness

This checkpoint was prepared on `feature/institution-foundation` after verifying that the
merged authorization foundation and all prior persistence slices are present and intact.

| Check | Verified state |
| --- | --- |
| Repository / branch | `feature/institution-foundation`; `HEAD` `60a88cbd` (`Merge pull request #16 from sakshammalik260-cse/feature/authorization-foundation`) |
| Merged ancestry | Includes `fba10936` (synthetic authorization & transaction isolation), `2e56e6f3` / `f8993800` (consent foundation), `50979634` / `1915ebe3` (identity foundation), and `a0d1b303` (database foundation) |
| Alembic chain | Strictly linear `0001 -> 0002 -> 0003 -> 0004 -> 0005`, single head (`0005`); no `0006` exists yet |
| Registered models | Exactly 8 implemented domain tables in [db/models.py](../../apps/api/src/lockin_api/db/models.py): `skills`, `graph_versions`, `skill_edges`, `app_users`, `auth_identities`, `profiles`, `user_roles`, `consents` |
| Runtime privilege fence | [db/permissions.py](../../apps/api/src/lockin_api/db/permissions.py) and [db/provision.py](../../apps/api/src/lockin_api/db/provision.py) allow `SELECT` on the 3 catalog tables only; zero runtime/PUBLIC privileges and zero RLS policies on the 5 private identity/consent tables |
| Existing integration gate | [scripts/integration.py](../../scripts/integration.py) enforces `minimum=90` with 90 exact required test identities and isolated UUID `lockin-ci-<uuid>` tmpfs execution |
| Original sources | All 17 files under `docs/specifications/original/` remain byte-identical |

Sources inspected: [AGENTS.md](../../AGENTS.md), [canonical index](../README.md),
[traceability matrix](../specifications/TRACEABILITY.csv), [decision register](../decisions/decision-register.md),
[PRD](../product/PRD.md), [SDD](../architecture/SDD.md),
[original SQL](../specifications/original/schema.sql), [original DATABASE.md](../specifications/original/DATABASE.md),
[original OpenAPI](../specifications/original/openapi.yaml),
[domain ownership registry](../../database/schemas/domain-ownership.md),
[entity registry](../../database/schemas/entity-registry.json),
[approved extensions](../../database/schemas/approved-extensions.json),
[domain architecture](../architecture/domain-foundation/domain-architecture.md),
[dependency graph](../architecture/domain-foundation/dependency-graph.md),
[identity/privacy proposal](../architecture/domain-foundation/identity-privacy.md),
[SQLAlchemy conventions](../architecture/domain-foundation/sqlalchemy-conventions.md),
[authorization foundation](../architecture/authorization-foundation.md),
[domain migration plan](domain-migration-plan.md),
[migration plan JSON](domain-migration-plan.json),
[database testing strategy](database-testing-strategy.md),
[Task 005.3B report](task-005.3B-report.md), [identity deviations](identity-source-deviations.md),
[Task 005.3C.1 checkpoint](task-005.3C.1-checkpoint.md), [Task 005.3C.2 report](task-005.3C.2-report.md),
[consent deviations](consent-source-deviations.md), [Task 005.3C.3 report](task-005.3C.3-report.md),
[Task 005.3C.3.2 report](task-005.3C.3.2-report.md), existing models/services under `apps/api/src/lockin_api/`,
and revisions [0004](../../database/migrations/versions/0004_identity_foundation.py) and
[0005](../../database/migrations/versions/0005_consent_foundation.py).

## 2. Requirements and specification reconciliation

| Source / ID | Relevant requirement or constraint | Reconciliation in this design |
| --- | --- | --- |
| `FR-01`, `FR-29`, `NFR-01`, `NFR-03` | Private student ownership, least-privilege roles, scoped authority, and consent separation | Institution membership is an additional tenant affiliation; it never transfers ownership of a student's account or private learning records |
| `FR-25` (P0/P2) | P0 manual student curriculum mapping; P2 configurable institutions, term templates, and versioned institutional mappings | `0006` provides `institutions` and `memberships` only; `curriculum_subjects` and `subject_skills` remain in planned `0016` (`curriculum`). P0 manual student mappings work without any institution membership |
| `FR-28` (P2), `PRD-B015-R05` | Tenant-isolated cohort aggregates (`/campus/{institution_id}/aggregate`), small-cell suppression, consent/governance, no student ranking or private-chat access | Coordinator membership scopes future aggregate queries to that `institution_id` only and still requires effective `institution_analytics` consent plus deferred suppression rules |
| `NFR-06`, `NFR-08` | Deterministic transactional state, clean error codes, no PII/secrets in logs or diagnostics | Commands use clean explicit transactions, savepoints, bounded timeouts, strict lock ordering, optimistic `version` CAS, and stable code-only errors |
| `schema.sql` & `domain-ownership.md` | Source defines `institutions` (`id`, `name`, `slug`) and `memberships` (`institution_id`, `user_id`, `cohort`, `membership_role`); review notes missing institution/membership lifecycle, version/revocation state, and typed cohort contract | Reconcile using **only these 2 existing tables** (`lockin.institutions` and `lockin.memberships`)—no extra tables (`cohorts`, `membership_history`, `institution_domains`, etc.) are introduced |
| `domain-migration-plan.md` | Slot `0006` (`institutions`) follows linear predecessor `0005` (`consents`) and physical parent `0004` (`app_users`) | Aligns cleanly: `0005` is the current head, so `0006_institution_foundation` requires zero renumbering |
| `domain-architecture.md` & `dependency-graph.md` | `campus` owns `institutions` and `memberships` and depends only on `identity` (and `catalog` later for curriculum) | New domain package `lockin_api.campus` depends only on `lockin_api.db` and `lockin_api.identity` (or clean SQL reads against `app_users`), keeping the dependency graph acyclic |
| `consent/models.py` (`0005`) | Defines `institution_analytics` consent purpose | Membership does **not** grant `institution_analytics` consent; both remain independent checks |

## 3. Proposed schema, constraints, and source deviations

The foundation uses **only** `lockin.institutions` and `lockin.memberships` from the
61-table inventory. No new tables outside the 61-table inventory are proposed.

### 3.1 `lockin.institutions`

Represents a university, college, or educational tenant referenced by memberships and
future institutional curriculum templates.

| Column | Type / Default | Nullability | Constraints & Notes |
| --- | --- | --- | --- |
| `id` | `UUID DEFAULT gen_random_uuid()` | `NOT NULL` | PK `pk_institutions`; immutable server-generated UUID |
| `name` | `TEXT` | `NOT NULL` | `ck_institutions_name_bounded`: `char_length(name) BETWEEN 1 AND 200 AND name ~ '[^[:space:]]'` |
| `slug` | `TEXT COLLATE "C"` | `NOT NULL` | `uq_institutions_slug` (`UNIQUE`); `ck_institutions_slug_canonical`: `char_length(slug) BETWEEN 1 AND 100 AND slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'` (matches `skills.slug`); immutable after creation |
| `status` | `TEXT DEFAULT 'active'` | `NOT NULL` | `ck_institutions_status_allowed`: `status IN ('active','suspended','retired')` |
| `version` | `BIGINT DEFAULT 1` | `NOT NULL` | `ck_institutions_version_positive`: `version >= 1`; incremented by 1 on every update |
| `created_at` | `TIMESTAMPTZ DEFAULT now()` | `NOT NULL` | Immutable creation timestamp |
| `updated_at` | `TIMESTAMPTZ DEFAULT now()` | `NOT NULL` | Stamped with `clock_timestamp()` on insert/update by trigger |
| `retired_at` | `TIMESTAMPTZ` | `NULL` | `ck_institutions_retired_timestamp`: `(status = 'retired') = (retired_at IS NOT NULL)`; `ck_institutions_retired_after_created`: `retired_at IS NULL OR retired_at >= created_at` |

### 3.2 `lockin.memberships`

Represents one user's scoped affiliation, cohort assignment, and institutional role
within a single institution.

| Column | Type / Default | Nullability | Constraints & Notes |
| --- | --- | --- | --- |
| `id` | `UUID DEFAULT gen_random_uuid()` | `NOT NULL` | PK `pk_memberships`; immutable server-generated UUID (see deviation D1 below) |
| `institution_id` | `UUID` | `NOT NULL` | FK `fk_memberships_institution_id_institutions` -> `lockin.institutions(id) ON DELETE NO ACTION`; immutable |
| `user_id` | `UUID` | `NOT NULL` | FK `fk_memberships_user_id_app_users` -> `lockin.app_users(id) ON DELETE NO ACTION` (see deviation D2 below); immutable |
| `cohort` | `TEXT COLLATE "C"` | `NOT NULL` | `ck_memberships_cohort_bounded`: `char_length(cohort) BETWEEN 1 AND 64 AND cohort ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$'` |
| `membership_role` | `TEXT` | `NOT NULL` | `ck_memberships_role_allowed`: `membership_role IN ('student','coordinator')` |
| `status` | `TEXT DEFAULT 'pending'` | `NOT NULL` | `ck_memberships_status_allowed`: `status IN ('pending','active','suspended','revoked')` |
| `version` | `BIGINT DEFAULT 1` | `NOT NULL` | `ck_memberships_version_positive`: `version >= 1`; incremented by 1 on every update |
| `created_at` | `TIMESTAMPTZ DEFAULT now()` | `NOT NULL` | Immutable creation timestamp |
| `updated_at` | `TIMESTAMPTZ DEFAULT now()` | `NOT NULL` | Stamped with `clock_timestamp()` on insert/update by trigger |
| `activated_at` | `TIMESTAMPTZ` | `NULL` | `ck_memberships_activated_after_created`: `activated_at IS NULL OR activated_at >= created_at`; `ck_memberships_active_has_activated_at`: `status <> 'active' OR activated_at IS NOT NULL` |
| `revoked_at` | `TIMESTAMPTZ` | `NULL` | `ck_memberships_revoked_timestamp`: `(status = 'revoked') = (revoked_at IS NOT NULL)`; `ck_memberships_revoked_after_created`: `revoked_at IS NULL OR revoked_at >= created_at` |

### 3.3 Unique constraints, foreign keys, and required indexes

| Table | Constraint / Index Name | Definition & Purpose |
| --- | --- | --- |
| `institutions` | `pk_institutions` | `PRIMARY KEY (id)` |
| `institutions` | `uq_institutions_slug` | `UNIQUE (slug)` (`COLLATE "C"`): prevents duplicate or case-confusable institutional slugs |
| `memberships` | `pk_memberships` | `PRIMARY KEY (id)` |
| `memberships` | `fk_memberships_institution_id_institutions` | `FOREIGN KEY (institution_id) REFERENCES lockin.institutions(id) ON DELETE NO ACTION` |
| `memberships` | `fk_memberships_user_id_app_users` | `FOREIGN KEY (user_id) REFERENCES lockin.app_users(id) ON DELETE NO ACTION` |
| `memberships` | `uq_memberships_nonterminal_pair` | `CREATE UNIQUE INDEX uq_memberships_nonterminal_pair ON lockin.memberships (institution_id, user_id) WHERE status IN ('pending','active','suspended')`: guarantees at most one non-terminal membership per `(institution_id, user_id)` while preserving historical `revoked` rows and permitting memberships across multiple institutions |
| `memberships` | `ix_memberships_user_id` | `CREATE INDEX ix_memberships_user_id ON lockin.memberships (user_id, status)`: supports user-scoped membership lookups (`WHERE user_id = :u` and `WHERE user_id = :u AND status = 'active'`) and FK existence checks |
| `memberships` | `ix_memberships_institution_cohort` | `CREATE INDEX ix_memberships_institution_cohort ON lockin.memberships (institution_id, cohort, status)`: supports institution/cohort filtering for future `FR-28` aggregate queries (`WHERE institution_id = :i AND cohort = :c AND status = 'active'`) and `institution_id` FK lookups |

### 3.4 Documented deviations from original `schema.sql`

Consistent with [identity-source-deviations.md](identity-source-deviations.md) and
[consent-source-deviations.md](consent-source-deviations.md), `schema.sql` and all 17
original files remain untouched; the proposed deltas below require explicit developer
signoff before `0006` implementation:

1. **Surrogate `id UUID` PK + partial unique index on `memberships`** (vs. source composite `PRIMARY KEY (institution_id, user_id)`): preserves immutable `revoked` history if a student leaves and later rejoins in a new cohort or role, provides a single UUID target for `audit_events.target_id` and `authorize_synthetic(..., resource_id: UUID)`, and keeps the exact 1-non-terminal-row-per-`(institution_id, user_id)` invariant via `uq_memberships_nonterminal_pair`.
2. **`ON DELETE NO ACTION` on `memberships.user_id`** (vs. source `ON DELETE CASCADE`): matches `consents` in `0005` so physical deletion cannot silently discard affiliation history or race with erasure/analytics workflows (`guard_account()` already blocks `DELETE` on `app_users`).
3. **Lifecycle, optimistic `version`, and timestamp columns** on both `institutions` (`status`, `version`, `created_at`, `updated_at`, `retired_at`) and `memberships` (`status`, `version`, `created_at`, `updated_at`, `activated_at`, `revoked_at`): directly resolves the `domain-ownership.md` review findings (*"No tenant-admin governance or institution lifecycle is defined"*, *"No active/revoked/version state"*).
4. **Canonical `COLLATE "C"` bounds** on `institutions.slug` and `memberships.cohort` plus bounded `institutions.name`: eliminates whitespace, case, and locale-collation ambiguity.

## 4. Relationships, multi-institution support, and business rules

### 4.1 Student-to-institution relationships and multi-institution support

- **Multi-institution cardinality**: `app_users (1) <---> (0..N) memberships (0..N) <--- (1) institutions`. Because uniqueness is keyed on `(institution_id, user_id)` (for non-terminal states) rather than `user_id` alone, a single student or coordinator can simultaneously hold memberships across multiple institutions (e.g., dual-degree programs, inter-college coursework, visiting programs, or holding `student` at Institution A and `coordinator` at Institution B).
- **One active affiliation per `(institution_id, user_id)`**: At most one `pending`, `active`, or `suspended` membership may exist for a given `(institution_id, user_id)` pair. Changing cohort or role within the same institution updates that row with `version + 1` (or revokes and re-creates). Multiple historical `revoked` rows for the same `(institution_id, user_id)` are permitted as an immutable audit trail of prior affiliations.
- **Account sovereignty**: Institution membership is strictly an additive tenant affiliation. Private student data (`profiles`, `consents`, `attempts`, `evidence_events`, `plan_versions`, `conversations`, `portfolio_artifacts`, `resume_drafts`) remains student-owned; revoking a membership or retiring an institution never deletes or blocks a student's personal LockIn account.

### 4.2 Institution lifecycle and valid transitions

```text
  [create] ---> active <---> suspended
                  |              |
                  +---> retired <+   (terminal; immutable)
```

| From | Allowed To | Preconditions & Invariants |
| --- | --- | --- |
| `(new)` | `active` | `version = 1`, canonical unique `slug`, nonblank `name`, `retired_at IS NULL` |
| `active` | `suspended` | `expected_version` matches; `version := version + 1`; blocks new memberships and active tenant operations |
| `suspended` | `active` | `expected_version` matches; `version := version + 1` |
| `active`, `suspended` | `retired` | `expected_version` matches; `version := version + 1`; stamps `retired_at = clock_timestamp()`; permanently terminal |
| `retired` | `(none)` | Terminal: no updates to status, name, slug, or timestamps permitted |

### 4.3 Membership lifecycle and valid transitions

```text
  [create] ---> pending ---> active <---> suspended
                   |            |             |
                   +----------->+---> revoked <+   (terminal; immutable)
```

Note: Trusted internal provisioning/tests may also insert directly in `active` (`status IN ('pending', 'active')`) when both `app_users.status = 'active'` and `institutions.status = 'active'` hold.

| From | Allowed To | Parent Requirements | Invariants & Side Effects |
| --- | --- | --- | --- |
| `(new)` | `pending` | `app_users.status = 'active'` AND `institutions.status = 'active'` | `version = 1`, `activated_at IS NULL`, `revoked_at IS NULL` |
| `(new)` | `active` | `app_users.status = 'active'` AND `institutions.status = 'active'` | `version = 1`, `activated_at = clock_timestamp()`, `revoked_at IS NULL` |
| `pending` | `active` | `app_users.status = 'active'` AND `institutions.status = 'active'` | `expected_version` matches; `version := version + 1`; stamps `activated_at = clock_timestamp()` |
| `suspended` | `active` | `app_users.status = 'active'` AND `institutions.status = 'active'` | `expected_version` matches; `version := version + 1`; stamps `activated_at = COALESCE(activated_at, clock_timestamp())` (or updates `activated_at` to latest activation—see decision D6) |
| `active` | `suspended` | Parent rows exist; allowed even if user/institution is `suspended` | `expected_version` matches; `version := version + 1`; denies active institution operations |
| `pending`, `active`, `suspended` | `revoked` | Parent rows exist; **always allowed** even if user is `suspended`/`deletion_pending`/`deleted` or institution is `suspended`/`retired` | `expected_version` matches; `version := version + 1`; stamps `revoked_at = clock_timestamp()`; permanently terminal |
| `revoked` | `(none)` | Terminal | No updates permitted; physical `DELETE` rejected by trigger |

Allowing `-> revoked` regardless of user or institution state is essential so account
erasure, user withdrawal, and institution retirement workflows are never deadlocked by a
suspended or `deletion_pending` parent (matching the consent withdrawal invariant in
[Task 005.3C.1 checkpoint](task-005.3C.1-checkpoint.md)).

### 4.4 Institution-scoped roles and authorization boundaries

- **Vocabulary**: `membership_role IN ('student', 'coordinator')`, matching `schema.sql`.
  - `student`: Cohort member affiliated with the institution. Grants **no** access to other students' records, institution-wide aggregates, or institutional curriculum authoring.
  - `coordinator`: Institution-scoped aggregate/curriculum role for that single `institution_id` only. Grants **no** access to any other institution and **no** access to individual student chats, code, attempts, profiles, or scores.
- **Role transitions**: Changing `cohort` or `membership_role` on a non-revoked membership (`pending`, `active`, `suspended`) requires an explicit privileged/governance command with `expected_version`, increments `version := version + 1`, and is forbidden for self-service students.
- **Relationship to global `user_roles` (`0004`)**:
  - `user_roles.role = 'campus'` alone confers **zero** institutional authority (`authorization-foundation.md` keeps `Role.CAMPUS` capabilities empty).
  - Any future `FR-28` coordinator operation must verify **all four** conditions inside the transaction: (1) `app_users.status = 'active'` and matching `auth_epoch`, (2) `institutions.status = 'active'`, (3) `memberships.status = 'active'` and `membership_role = 'coordinator'` for that exact `institution_id`, and (4) any required global `user_roles` policy resolved in product decisions.
- **Relationship to `ActorContext`**:
  - `ActorContext` (`authorization/service.py`) must **not** carry an unbounded list of tenant IDs or client-supplied institution claims. Future institution-scoped authorization methods resolve the single target `institution_id` membership directly from PostgreSQL within the caller's bounded transaction.
- **Relationship to `consents` (`0005`)**:
  - Membership is **not** consent. Inclusion of a student's aggregate signals in `FR-28` requires an active `student` membership at that institution **plus** an effective `institution_analytics` consent grant in `lockin.consents` (plus small-cell/differencing suppression).

## 5. SQLAlchemy model structure and transactional services

### 5.1 Package layout and dependency boundaries

- New domain package: `apps/api/src/lockin_api/campus/`
  - `__init__.py`
  - `models.py`: defines `Institution` and `Membership` subclassing `lockin_api.db.base.Base` (`schema="lockin"` and existing `naming_convention`).
  - `service.py`: defines `CampusError`, frozen dataclass projections (`InstitutionRecord`, `MembershipRecord`), validation helpers, and transactional synthetic commands.
- Explicit metadata registration: import `Institution` and `Membership` in [db/models.py](../../apps/api/src/lockin_api/db/models.py), increasing registered domain models from 8 to 10.
- Acyclic dependency preservation: `campus` imports only `lockin_api.db.base` (and optionally read/lock constants from `lockin_api.identity`, without `identity` or `catalog` ever importing `campus`). `authorization` is not coupled to `campus` in this slice.

### 5.2 Model structure conventions

Following [sqlalchemy-conventions.md](../architecture/domain-foundation/sqlalchemy-conventions.md),
[identity/models.py](../../apps/api/src/lockin_api/identity/models.py), and
[consent/models.py](../../apps/api/src/lockin_api/consent/models.py):

- Use `Mapped[T]` and `mapped_column(...)` with explicit PostgreSQL types (`DateTime(timezone=True)`, `BigInteger`, `Text(collation="C")`, `func.gen_random_uuid()`, `func.now()`).
- Use schema-qualified FK targets (`"lockin.institutions.id"`, `"lockin.app_users.id"`) with `ondelete="NO ACTION"`.
- Mirror every `CheckConstraint` and `Index` (including `Index("uq_memberships_nonterminal_pair", "institution_id", "user_id", unique=True, postgresql_where=text("status IN ('pending', 'active', 'suspended')"))`) so `alembic check` passes with an empty diff against `0006`.
- Omit cross-domain lazy ORM relationships; service functions return immutable frozen dataclasses (`InstitutionRecord`, `MembershipRecord`) and never expose ORM entities.

### 5.3 Transactional service design and deadlock prevention

Mirroring [identity/service.py](../../apps/api/src/lockin_api/identity/service.py) and
[consent/service.py](../../apps/api/src/lockin_api/consent/service.py):

1. **Transaction & savepoint wrapper (`command(session)`)**:
   - Require `SessionTransactionOrigin.BEGIN`, `session.is_active`, and empty `session.new`/`dirty`/`deleted` (`clean_transaction_required`).
   - Open `session.begin_nested()` savepoint, verify `transaction_isolation = 'read committed'`, apply bounded `lock_timeout` (`<= 1000ms`) and `statement_timeout` (`<= 3000ms`) via `bounded_timeout(...)` and restore previous settings on exit.
   - Catch `SQLAlchemyError`, unwind cleanly to the savepoint, and raise `CampusError` with a stable public-safe code (`institution_conflict`, `membership_conflict`, `persistence_conflict`) without leaking SQL parameters or driver diagnostics.
2. **Global canonical lock ordering (`app_users` -> `institutions` -> `memberships`)**:
   - Existing `identity`, `consent`, and `authorization` services acquire `app_users FOR NO KEY UPDATE` first.
   - To eliminate lock-order inversion deadlocks, every membership write locks in strict parent-to-child order: **`app_users(user_id) FOR NO KEY UPDATE` -> `institutions(institution_id) FOR NO KEY UPDATE` -> `memberships(id) FOR NO KEY UPDATE`**.
   - For updates/transitions keyed only by `membership_id`, first perform an unlocked `READ COMMITTED` lookup of `(user_id, institution_id)` (both immutable), then acquire `app_users` -> `institutions` -> `memberships` `FOR NO KEY UPDATE`, re-verifying existence and `version == expected_version` before writing.
   - Institution-only lifecycle commands (`transition_institution`) lock `institutions(id) FOR NO KEY UPDATE` and never acquire `app_users` locks afterward, keeping the lock graph strictly acyclic.
3. **Proposed service primitives (synthetic persistence only)**:
   - `create_synthetic_institution(session, *, name, slug) -> InstitutionRecord`
   - `transition_institution(session, institution_id, target_status, *, expected_version) -> InstitutionRecord`
   - `get_institution(session, institution_id) -> InstitutionRecord | None`
   - `create_synthetic_membership(session, *, institution_id, user_id, cohort, membership_role="student", status="pending") -> MembershipRecord`
   - `transition_membership(session, membership_id, target_status, *, expected_version) -> MembershipRecord`
   - `update_membership_assignment(session, membership_id, *, expected_version, cohort=None, membership_role=None) -> MembershipRecord`
   - `get_membership(session, membership_id) -> MembershipRecord | None`
   - `list_user_memberships(session, user_id, *, active_only=False) -> tuple[MembershipRecord, ...]`

## 6. Alembic migration strategy (`0006_institution_foundation`)

- **Revision metadata**: `revision = "0006"`, `down_revision = "0005"`, linear single head.
- **Upgrade steps** (executed as `lockin_migrator` in one transaction):
  1. Create `lockin.institutions` with PK, `uq_institutions_slug`, and all named `CHECK` constraints.
  2. Create `lockin.memberships` with PK, both `ON DELETE NO ACTION` FKs, and all named `CHECK` constraints.
  3. Create `uq_memberships_nonterminal_pair`, `ix_memberships_user_id`, and `ix_memberships_institution_cohort`.
  4. Create `SECURITY INVOKER` trigger functions `lockin.guard_institution()` and `lockin.guard_membership()` with `SET search_path = pg_catalog, lockin`:
     - `guard_institution()`: blocks `DELETE` (`ERRCODE = '23514'`); validates initial `active` / `version = 1` / `retired_at IS NULL` on `INSERT`; enforces immutable `id`/`slug`/`created_at`, valid transitions, `version = OLD.version + 1`, `MAX_BIGINT` overflow guard, `updated_at = clock_timestamp()`, and `retired_at = clock_timestamp()` on transition to `retired`.
     - `guard_membership()`: blocks `DELETE` (`ERRCODE = '23514'`); locks `app_users` then `institutions` `FOR NO KEY UPDATE` on `INSERT` and `-> active` transitions (requiring both `'active'`), validates `version = 1` on `INSERT` and `version = OLD.version + 1` on `UPDATE`, enforces immutable `id`/`institution_id`/`user_id`/`created_at` and terminal `revoked` immutability, stamps `updated_at`, `activated_at`, and `revoked_at`.
  5. Attach `BEFORE INSERT OR UPDATE OR DELETE` triggers `institution_lifecycle` and `membership_lifecycle`.
  6. Enable RLS with **zero policies and no `FORCE`** on both `lockin.institutions` and `lockin.memberships`.
  7. `REVOKE ALL` on both tables and both guard functions from `PUBLIC` and `lockin_app`.
- **Downgrade steps**:
  - Explicitly documented as destructive for populated data (disposable test infrastructure only unless separately approved).
  - Drop `lockin.memberships`, `lockin.institutions`, `lockin.guard_membership()`, `lockin.guard_institution()` in reverse dependency order.
  - Never alter `0001`–`0005`, never drop `vector`, and never weaken the `0002` permission fence.
- **Database fence preservation**:
  - `db/permissions.py` (`CATALOG_READ_TABLES`) stays `("skills", "graph_versions", "skill_edges")`.
  - No `lockin_app` grants, no `PUBLIC` grants, and no `SECURITY DEFINER` functions are added.

## 7. Future curriculum integration boundaries (`FR-04`, `FR-25`, planned `0016`)

`institutions` and `memberships` (`0006`) establish the tenant root without prematurely
implementing `curriculum_subjects` or `subject_skills` (`0016`):

1. **Dual-ownership XOR preservation (`curriculum_subjects`)**:
   - `schema.sql` enforces `CHECK ((institution_id IS NULL) <> (user_id IS NULL))`.
   - **Student-owned manual subjects (`user_id IS NOT NULL`)**: P0 `FR-25` (`GET/POST /curriculum/subjects`) remains completely usable by students with **zero** institution memberships.
   - **Institution-owned curriculum templates (`institution_id IS NOT NULL`)**: P2 `FR-25` references `lockin.institutions(id) ON DELETE NO ACTION`. New template versions require `institutions.status = 'active'`, while retired institutions retain read-only historical references.
2. **Role separation on curriculum**:
   - A `coordinator` membership at Institution A scopes management/import of Institution A's templates only—never Institution B and never any student's private `user_id`-owned `curriculum_subjects`.
   - A `student` membership at Institution A allows viewing/linking Institution A's published curriculum templates in future workflows without write access or visibility into other students' mappings.
3. **Catalog & mastery isolation**:
   - Future `subject_skills` links `curriculum_subjects` to `lockin.skills(id)` via the `campus -> catalog` read dependency (`dependency-graph.md`). Curriculum mappings never mutate `skills`/`graph_versions` and never award skill mastery (`FR-13`: mastery derives solely from `evidence_events`).
4. **Cohort analytics (`FR-28`) boundary**:
   - `GET /campus/{institution_id}/aggregate` remains unimplemented until `0016`+/P2 approval, requiring: active `coordinator` membership for `institution_id`, effective `institution_analytics` consent per included student, and approved minimum cohort suppression / anti-differencing rules.

## 8. Planned implementation file inventory (for future `005.3D.2`)

No files below are created or edited by this checkpoint.

| File | Planned change in future `005.3D.2` slice |
| --- | --- |
| `apps/api/src/lockin_api/campus/__init__.py` | New module exports |
| `apps/api/src/lockin_api/campus/models.py` | `Institution` and `Membership` SQLAlchemy models |
| `apps/api/src/lockin_api/campus/service.py` | Validation, state machine transitions, lock-ordered transactional primitives, and `CampusError` |
| `apps/api/src/lockin_api/db/models.py` | Register `Institution` and `Membership` (10 total domain models) |
| `database/migrations/versions/0006_institution_foundation.py` | Linear Alembic revision `0006` (`down_revision = "0005"`) with DDL, triggers, RLS, and revokes |
| `apps/api/tests/test_campus.py` | Unit tests for validation, state transitions, and clean-transaction preconditions |
| `apps/api/tests/test_campus_integration.py` | Real PostgreSQL tests for schema, multi-institution rules, races, RLS/fence, provisioner, and migration cycle |
| `scripts/integration.py` | Add new required integration test names and raise `minimum` above 90 (preserving all 90 existing names) |
| `tests/engineering/test_campus_foundation.py` (or extend existing check) | Guard against accidental removal of required campus integration test names |
| `docs/engineering/institution-source-deviations.md` | Record approved `0006` deviations from `schema.sql` |
| `docs/engineering/task-005.3D.2-report.md` | Verification report for the implemented slice |
| `database/schemas/domain-ownership.md`, `docs/engineering/domain-migration-plan.md`, `domain-migration-plan.json`, `docs/decisions/decision-register.md`, `docs/specifications/TRACEABILITY.csv`, `docs/README.md` | Update implementation/test evidence and `0006` status after execution |

## 9. Unit and PostgreSQL integration test plan

When `005.3D.2` is authorized, run all repository quality gates (`setup:dev`, `check:web`,
`check:api`, `test:integration` in isolated `lockin-ci-<uuid>` tmpfs infrastructure,
`check:workflows`, `check:secrets`, `verify_specifications`, `git diff --check`). Preserve
all **90 existing required integration identities** verbatim with zero skips.

### 9.1 Unit tests (`apps/api/tests/test_campus.py`)

- Reject invalid institution names (empty, whitespace-only, `>200` chars, `\x00`) and non-canonical slugs (uppercase, underscores, leading/trailing/double hyphens, `>100` chars).
- Reject invalid cohorts (empty, whitespace, `>64` chars, leading punctuation, non-ASCII), invalid `membership_role`, invalid `status`, and boolean/non-positive/overflow `expected_version`.
- Verify all valid and invalid state transitions for both `institutions` and `memberships` (including terminal immutability of `retired` and `revoked`).
- Verify `clean_transaction_required` rejection when no explicit transaction is active or dirty ORM state exists.

### 9.2 Real PostgreSQL integration tests (`apps/api/tests/test_campus_integration.py`)

| Proposed required test identity | Verified behavior on real PostgreSQL 17.12 |
| --- | --- |
| `test_institution_schema_constraints` | PK/unique canonical slug (`COLLATE "C"`), name/slug/status/version/`retired_at` CHECKs, `guard_institution()` insert/update/delete rejections, immutable `id`/`slug`/`created_at`, terminal `retired` lock |
| `test_institution_lifecycle_and_concurrency` | `active <-> suspended -> retired` transitions, `stale_version` rejection, barrier-synchronized concurrent updates serialized via `FOR NO KEY UPDATE` |
| `test_membership_schema_constraints` | PK/FKs (`NO ACTION` blocks parent delete), cohort/role/status/version/timestamp CHECKs, `guard_membership()` insert/update/delete rejections, `uq_memberships_nonterminal_pair` partial index |
| `test_membership_multi_institution_and_history` | One user simultaneously `active` in Institution A (`student`) and Institution B (`coordinator`); revoking A preserves B; rejoining A creates a new row while preserving prior `revoked` row; duplicate concurrent non-terminal pair in same institution rejected |
| `test_membership_lifecycle_and_parent_guards` | All valid/invalid transitions; creation/activation fails when `app_users` or `institutions` is inactive/suspended/retired/deleted; `-> revoked` succeeds even when `app_users` is `suspended`/`deletion_pending` or `institutions` is `suspended`/`retired`; cohort/role update increments `version` |
| `test_membership_concurrent_races_and_lock_order` | Barrier-synchronized duplicate membership creation yields 1 success + 1 conflict; concurrent membership activation vs. account suspension/epoch advance vs. institution suspension serialize cleanly without deadlock under `app_users -> institutions -> memberships` ordering |
| `test_campus_runtime_denial_and_rls` | `lockin_app` and `PUBLIC` have zero table/column/function privileges on `institutions`, `memberships`, `guard_institution()`, and `guard_membership()`; RLS enabled with zero policies; 3 catalog `SELECT` grants intact |
| `test_campus_provisioner_rerun` | Injecting stray grants on `institutions`/`memberships` and running `provision_database()` twice revokes them cleanly while retaining catalog `SELECT` |
| `test_campus_migration_cycle` | Fresh `0001 -> 0006`, `0006 -> 0005 -> 0006`, repeated head, `alembic check` empty diff, exact 10 registered domain tables, prior `0001–0005` rows and `vector` extension preserved |

## 10. Decision cards, unresolved product decisions, and security deferrals

### 10.1 Schema & lifecycle decisions requiring developer approval before `005.3D.2`

| Decision ID | Choice & Alternatives | Recommendation & Rationale |
| --- | --- | --- |
| **D1** `memberships` PK & history | (a) Source composite PK `(institution_id, user_id)` vs. (b) Surrogate `id UUID PK` + partial unique `(institution_id, user_id) WHERE status IN ('pending','active','suspended')` | Recommend **(b)**: preserves immutable `revoked` affiliation history across rejoins, provides a UUID `target_id` for future audit/authz APIs, and enforces at most 1 active affiliation per pair |
| **D2** `memberships.user_id` FK | (a) Source `ON DELETE CASCADE` vs. (b) `ON DELETE NO ACTION` | Recommend **(b)**: matches `0005 consents` so physical deletion cannot silently destroy affiliation proof |
| **D3** `institutions` lifecycle | (a) 3-state `active`/`suspended`/`retired` vs. (b) 4-state adding `pending` | Recommend **(a)** for foundation simplicity; add `pending` only if self-serve institution onboarding is introduced before `0006` |
| **D4** `membership_role` set | (a) Source `('student','coordinator')` vs. (b) add `'institution_admin'` now | Recommend **(a)** to avoid unapproved role proliferation; delegated institution admin can be evaluated separately in P2 |
| **D5** `cohort` syntax | (a) Canonical ASCII code `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$` vs. (b) free-text label | Recommend **(a)** (`COLLATE "C"`): prevents whitespace/case splits in `GROUP BY cohort` aggregates |
| **D6** `activated_at` on reinstate | (a) Stamp first activation only vs. (b) stamp latest `suspended -> active` time | Recommend **(a)** (`COALESCE(activated_at, clock_timestamp())`) to preserve initial join activation time while `updated_at` tracks latest change |

### 10.2 Unresolved product decisions (deferred beyond `005.3D.2`)

- **Affiliation verification workflow**: How students join an institution in production (invite codes, institutional SSO/email domain verification, coordinator roster upload, or manual review).
- **Same-institution dual role**: Whether one user may ever hold both `student` and `coordinator` capabilities at the same institution simultaneously (current `uq_memberships_nonterminal_pair` permits one role per institution).
- **Global `campus` role reconciliation**: Whether future `FR-28` endpoints require both `user_roles.role = 'campus'` and `memberships.membership_role = 'coordinator'`, or whether `memberships` alone governs institution-scoped capability.
- **Cohort & curriculum templates (`FR-25` P2)**: Exact format, term template structure, and import validation rules for institution-owned `curriculum_subjects`.
- **Analytics threshold & retention (`FR-28`, `NFR-03`)**: Approved minimum cohort size (source proposes 10, unapproved) and retention/erasure SLA when an institution retires or a student deletes their account.

### 10.3 Specialized cybersecurity hardening (deferred to cybersecurity teammate)

- Operational RLS policies for `institutions` and `memberships` (including preventing self-referential `memberships` RLS recursion and defining `lockin.institution_id` transaction-context binding if used).
- Operational `lockin_app`, coordinator, and privacy-worker PostgreSQL role grants and parent-lock command boundaries.
- Live institutional OIDC/domain-verification provenance, anti-spoofing, and session-to-epoch revocation.
- `FR-28` small-cell suppression, differencing attack prevention, and multi-tenant penetration testing.

**Checkpoint disposition:** architecture review complete; all recommendations pending
developer approval. No models, migrations, grants, or endpoints are implemented by this
document.
