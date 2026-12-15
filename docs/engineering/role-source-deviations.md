# Task 005.4.2 approved career role source deviations

15 December 2026. The developer approved C1-C6 in the
[architecture checkpoint](task-005.4.1-checkpoint.md). Original SQL, API and all
17 specifications remain preserved. Only the three existing source tables are used.

- **Identity bounds and immutability (C4):** `career_roles.slug` is unique canonical
  lowercase ASCII, COLLATE C, length 1–100. Title is nonblank, length 1–200;
  description is at most 10000 characters with an empty default. Identity and labels
  cannot be updated or physically deleted; corrections use explicit new identities
  or future reviewed label-versioning, not silent historical edits.
- **Version/revision separation (C4):** positive INTEGER semantic version is allocated
  under the role-parent lock and is unique per role. BIGINT revision starts at one
  and advances once per successful edit/lifecycle command. IDs, role/graph/version
  and creation time are pinned. New TIMESTAMPTZ creation/publication/retirement fields
  are server assigned; state-dependent CHECKs and invoker triggers enforce chronology.
- **Publication (C4/C6):** source draft/published/retired states gain transition and
  immutable-history guards plus partial unique `uq_role_versions_published(role_id)`.
  Only draft maps are editable. Retired versions are terminal; cloning creates a
  fresh draft semantic version. Structural publication does not certify independent
  human review, actor authorization or production activation.
- **Skill selection (C2):** `role_requirements.is_required BOOLEAN NOT NULL DEFAULT true`
  distinguishes mandatory and optional skills without a new table. Existing mandatory
  requirements remain the default. Optional skills are absent from the DTO's
  `mandatory_skill_ids`, the input for a future default readiness denominator; no
  readiness score is computed here.
- **Finite bounded numeric types (C3):** weight becomes NUMERIC(12,6), checked between
  0.000001 and 999999.999999; target becomes NUMERIC(7,6), checked between 0.000001
  and 1. Explicit upper checks exclude PostgreSQL NaN; typmods reject infinity and
  overflow. Semester remains SMALLINT 1–8 and effort a positive INTEGER.
  **PostgreSQL rounds excess fractional precision on assignment.** Internal services
  additionally require finite Python Decimal values with exponent >= -6 before SQL,
  rejecting even excess trailing fractional zeroes. This is a service guarantee,
  not a claim that the database rejects every over-precise literal. Tests demonstrate
  both raw database rounding and service rejection.
- **Relationships/indexes:** preserve composite requirement PK and NO ACTION FKs;
  add graph/skill reverse indexes and the published-role unique partial index.
  No additional FK-support index duplicates the role/version unique or requirement PK.
- **Completeness and graph semantics (C3/C5):** publication validates 1–256 explicit
  requirements, at least one mandatory skill, transitive closure, mandatory ancestors,
  and prerequisite semester order. No missing effort/target/weight is synthesized.
  Isolated stable skills are valid. Role creation does not copy the graph. Published
  graph retirement filters new selection, leaving historical role/edge snapshots
  readable and stored role states unchanged. Existing graph services/migration remain
  unchanged. Structural cross-row validation is performed by internal services;
  trusted owner SQL is not a production authorization boundary.
- **Permissions (C1/C6):** three role tables use RLS with zero policies/no FORCE and
  zero runtime/PUBLIC table, column or invoker-function privileges. Existing SELECT
  privileges on the three original graph tables remain intact. No new database role,
  SECURITY DEFINER or runtime activation is introduced.

C7/C8 remain architectural direction only: content, objectives, human review/audit,
enrollment, personalized roadmaps, mastery, APIs and providers are not implemented.
See the [implementation report](task-005.4.2-report.md).
