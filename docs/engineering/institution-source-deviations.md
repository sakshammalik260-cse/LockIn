# Task 005.3D.2 approved institution and membership source deviations

The developer explicitly approved decisions D1–D6 in
[Task 005.3D.1 checkpoint](task-005.3D.1-checkpoint.md), subject to the Task 005.3D.2
implementation clarifications. Original `schema.sql`, `DATABASE.md`, `openapi.yaml`,
and all 17 original specification files remain byte-preserved, and the 61-table source
inventory remains intact.

- **Reconciliation without extra tables**: Only the two source tables
  `lockin.institutions` and `lockin.memberships` are implemented in linear revision
  `0006_institution_membership` (down revision `0005`), without introducing separate
  cohort, history, or domain tables.
- **`memberships` primary key and rejoin history (D1)**: Source composite
  `PRIMARY KEY (institution_id, user_id)` is replaced by surrogate `id UUID PRIMARY KEY`
  (`gen_random_uuid()`) plus partial unique index
  `uq_memberships_nonterminal_pair ON lockin.memberships (institution_id, user_id) WHERE status IN ('pending','active','suspended')`.
  This preserves immutable `revoked` history across rejoins while enforcing at most one
  non-terminal membership per `(institution_id, user_id)` and supporting multiple
  institutions per user.
- **`memberships.user_id` foreign key (D2)**: Source `ON DELETE CASCADE` becomes
  `ON DELETE NO ACTION` (matching `consents` in `0005`), preventing silent cascade
  loss of affiliation history (`guard_account()` already blocks physical account
  deletion).
- **Institution lifecycle and attributes (D3)**: `institutions` adds `status`
  (`active | suspended | retired`, starting `active`), `version` (`BIGINT >= 1`),
  `created_at`, `updated_at`, and `retired_at` (`(status = 'retired') = (retired_at IS NOT NULL)`),
  bounded `name` (`1..200` nonblank), and canonical `COLLATE "C"` immutable `slug`
  (`1..100`, `^[a-z0-9]+(-[a-z0-9]+)*$`).
- **Membership lifecycle, role vocabulary, cohort syntax, and timestamps (D4–D6)**:
  `memberships` retains source `membership_role IN ('student','coordinator')` and adds
  `status` (`pending | active | suspended | revoked`, starting `pending`), `version`
  (`BIGINT >= 1`), `created_at`, `updated_at`, `activated_at`, and `revoked_at`.
  `cohort` uses `TEXT COLLATE "C"` bounded by `1..64` ASCII pattern
  `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`. Suspension and reinstatement preserve the original
  `activated_at` timestamp; `revoked` and `retired` are terminal and immutable.
- **Database guards and fence**: Two `SECURITY INVOKER` trigger functions
  (`lockin.guard_institution()` and `lockin.guard_membership()`) with fixed
  `search_path=pg_catalog,lockin` block physical `DELETE`, enforce canonical parent
  locking (`app_users -> institutions -> memberships`), validate transitions, and stamp
  timestamps/versions. Both tables enable RLS with zero policies and no `FORCE`, and
  retain zero `lockin_app` / `PUBLIC` privileges.
- **Deferred scope**: `curriculum_subjects` and `subject_skills` (`0017`), institution
  analytics (`FR-28`), dashboards, operational RLS policies, runtime grants, live auth
  providers, and public API endpoints remain deferred. See [report](task-005.3D.2-report.md).
