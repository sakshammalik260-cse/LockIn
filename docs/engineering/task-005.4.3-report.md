# Task 005.4.3 — learning resources and objectives foundation

16 December 2026, Asia/Calcutta. Local implementation for developer review.

## 1. Authorization and preflight

Started on `feature/learning-content-catalog` at `cbd66bfc` (merged PR #20).
Career role implementation `0116fe8e` is an ancestor. The working tree was clean,
Alembic head 0007 and shared metadata contained 13 domain models. Baseline collection
recorded all **354 unit/engineering cases and 108 required PostgreSQL identities** in
ignored `reports/content-baseline.json`; all 17 source specification hashes validated.

The developer authorized exactly the three-table draft catalog under C7 of the
[checkpoint](task-005.4.1-checkpoint.md), with no review/publication activation. No
new table outside the existing source inventory, ownership change or dependency was
needed. Original PRD blocks 46/52/59/62, SDD blocks 23/33/60, original SQL/OpenAPI,
the ownership registry and migration plan were reconciled before implementation.
Prior foundation evidence remains in [005.4.2](task-005.4.2-report.md).

## 2. Final schema and source deviations

`0008_learning_content` is revision 0008, predecessor 0007. It creates exactly
`content_items`, `content_versions`, `content_skills`; metadata now has **16 domain
models** (17 database tables including Alembic history). Previous migrations remain
unchanged. No objectives, reviews, assets, question keys or judge cases table is added.

| Entity | Implemented schema |
| --- | --- |
| ContentItem | UUID id default gen_random_uuid, immutable kind in the eight source values, unique canonical lowercase C-collated slug (1–100), immutable TIMESTAMPTZ created_at default now/server stamped |
| ContentVersion | UUID id, NO ACTION item FK, positive INTEGER semantic version, BIGINT revision >=1 default 1, bounded nonblank title (1–200), object-only JSONB body, nullable HTTPS source_url (<=2048), nonblank license (1–200), state default draft and CHECK draft-only, nullable author UUID FK to app_users ON DELETE SET NULL, immutable server creation time; unique(item_id,version) |
| ContentSkill | Composite version/skill UUID PK, NO ACTION FKs, NUMERIC(12,6) weight default 1 and finite bounds 0.000001–999999.999999 |

Source fields and relationships are retained. Approved implementation decisions add
canonical identity bounds, optimistic revision separate from semantic version,
object-only JSONB, numeric bounds/precision, draft-only CHECKs and invoker guards.
Source future lifecycle states are deliberately unavailable until a later reviewed
migration. Source indexes `content_lookup(item_id,state)` and `one_published_content`
are retained; the latter is empty while every row must be draft. Additional indexes
cover author provenance and reverse skill lookup without duplicating PK lookup.

The JSON `graph_id` is pinned per version; updates cannot rebind it, while cloning may
explicitly choose a different existing graph. This requires no new SQL graph column
or vertex table. JSON graph, objective and version-reference existence is validated
by services, not falsely represented as a JSON-path FK. Existing graph versions of
any lifecycle state can support internal drafts; retirement changes neither stored
drafts nor the existing graph contract. No draft is eligible for public selection.

Author identity is required and existence-checked on service creation/cloning; it is
provenance, not an authenticated author capability or access to student records. The
source nullable SET NULL FK is preserved for future lifecycle reconciliation. The
guard prohibits author retargeting; clearing provenance requires a revision increment.
Existing identity guards prohibit physical user deletion; no erasure workflow is added.

PostgreSQL NUMERIC rounds excessive fractional scale. Services require finite Python
Decimal weights and reject exponent < -6 before SQL, including excess trailing zeroes.
Raw SQL overflow/NaN constraints and service precision rejection are tested separately.
Trusted migration-owner SQL remains outside full educational service validation.

## 3. Exact typed educational contracts

`catalog/content_payloads.py` defines frozen, strict Pydantic models with unknown
fields forbidden at every level and immutable tuples throughout. JSON is validated
without coercing strings/booleans into integer fields. Canonical serialized UTF-8
body size is <=256 KiB both before parsing and after default/UUID normalization.
An iterative preflight enforces maximum depth **8** (root at 1), **10000 nodes** and
text-byte budget before serialization. Cyclic containers, invalid JSON/NUL strings,
nonfinite values, excessive depth/size and unsupported schema versions fail cleanly.

Shared envelope: `schema_version=1`, existing UUID `graph_id`, strict
`estimated_minutes` 1–10080, **1–32 objectives**, **0–256 prerequisites**. Every objective
has a unique local lowercase ASCII code (<=64), nonblank outcome (<=1000) and 1–256
distinct taught-skill UUIDs. Taught maps contain 1–256 distinct skills. All objective
IDs must occur in that map; prerequisite IDs are independently checked and never
silently added as taught skills. A skill may appear in both sets for reinforcement;
the fields retain separate meanings. No proficiency or mastery is inferred.

| Kind | Schema-version-1 fields beyond the envelope |
| --- | --- |
| lesson | explanation; 1–32 worked_examples (input_text/output_text/explanation); practice_refs |
| video | source_url, language tag, duration_seconds 1–604800, strict captions_available and transcript_available booleans |
| visualizer | configuration: iterate or linear_search over 1–100 bounded integers; search_target required exactly for linear_search. No script, expression, URL or executable configuration field |
| quiz / problem | public prompt, 1–32 public examples, assessment_refs; no private answer/solution/scoring/hidden-case fields |
| paper | title, 1–64 nonblank authors, publication_year 1000–2100, optional DOI/source_identifier, source_url, license, difficulty (beginner/intermediate/advanced), 1–128 section label/locator references |
| project | 1–32 uniquely coded milestones with outcomes/deliverables, expected_deliverables, rubric_refs |
| interview | topic, difficulty, question_refs, rubric_refs |

General short text is <=200 and explanatory/example text <=50000; arrays and string
fields are bounded. Reference arrays contain at most 32 distinct content-version UUIDs.
Practice links resolve to quiz/problem/project; assessment links to quiz/problem;
question links to quiz/problem/interview; rubric links to project/interview. These
are existing content-version links, not placeholders for absent question/rubric tables.
Empty linking arrays are valid **draft** slots to avoid circular bootstrap dependencies;
required educational fields/objectives must still be present and valid. Full curriculum
completeness and independent pedagogical review remain later governance work.

Video source URL must match version metadata. Paper title/license/source must agree
with version metadata. URLs use HTTPS, reject credentials/control/space characters and
are parsed without any fetch. License text records a claim, not a verified rights grant.
Paper sections record source locators, not fetched text or evidence of full-paper access.
Free-form educational prose is stored as data; structural validation cannot certify
the truth or measurability of every learning outcome. Human review remains deferred.

## 4. Service and transaction behavior

`catalog/content.py` implements create_content_item, create_content_draft,
clone_content_version, update_content_draft, replace_content_skills,
validate_content_draft, get_content_draft, list_content_items and list_content_versions.
All are internal synthetic services; frozen DTOs never expose live ORM objects or
mutable nested bodies. There is no publication, public catalog reader or recommender.

Create/clone allocate semantic versions under the content-item parent lock, starting
each draft at revision one. Updates require expected_revision, replace complete body
values rather than silently mutating nested JSON, and increment once per successful
command. `update_content_draft(..., skills=...)` replaces body/metadata and complete
taught map atomically. Map-only replacement validates the existing objectives against
the candidate map first. Missing entities, incorrect reference kinds, inconsistent
paper metadata or stale revisions leave the previous body/map/revision intact.

Lock order: author (creation only) -> sorted graphs -> item -> version. Version graph
IDs are read before locks and pinned by the guard; state/revision/body are re-read
after locking. Clone locks old and new graphs before the item. Version history holds
the item lock and does not subsequently acquire graph locks. Authoring never locks
referenced content parents after its own item; reference identity/kind are immutable,
and no content deletion service exists.

The existing catalog command wrapper supplies explicit clean caller transactions,
READ COMMITTED isolation, savepoints and <=1s lock / <=3s statement timeouts while
preserving tighter settings. SQL/validation errors roll back the command savepoint;
the caller alone commits or rolls back. Driver text and payloads are not returned in
error messages. All table/column/function runtime and PUBLIC grants remain denied;
new tables have no-policy RLS/no FORCE. Existing three graph SELECT grants remain.

Item listing uses stable UUID cursors, kind/taught-skill filters and limit 1–100;
EXISTS filtering prevents duplicate items across multiple versions. Version history
uses immutable increasing semantic-version cursors, also limit 1–100. These are
internal draft listings, with no public-ready or personalized recommendation claim.

## 5. Changed-file inventory

Modified tracked files (22):

- `apps/api/src/lockin_api/catalog/models.py`
- `apps/api/src/lockin_api/db/models.py`
- `apps/api/tests/test_authorization_integration.py`
- `apps/api/tests/test_campus_integration.py`
- `apps/api/tests/test_consent_integration.py`
- `apps/api/tests/test_graph_integration.py`
- `apps/api/tests/test_identity_integration.py`
- `apps/api/tests/test_integration.py`
- `apps/api/tests/test_roles_integration.py`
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

New files (8):

- `apps/api/src/lockin_api/catalog/content.py`
- `apps/api/src/lockin_api/catalog/content_payloads.py`
- `apps/api/tests/content_fixtures.py`
- `apps/api/tests/test_content.py`
- `apps/api/tests/test_content_integration.py`
- `database/migrations/versions/0008_learning_content.py`
- `docs/engineering/task-005.4.3-report.md`
- `tests/engineering/test_content_foundation.py`

## 6. Verification results

| Executed gate | Actual result |
| --- | --- |
| `pnpm.cmd run setup:dev` | Passed: frozen pnpm install and locked uv sync; no dependency changes |
| `pnpm.cmd run check:web` | Passed: ESLint, generated route types, TypeScript, production build and dependency audit; no known vulnerabilities |
| `uv run --locked --package lockin-api python -m scripts.quality backend` (`check:api` implementation) | Passed: lock/sync checks, Ruff lint/format (84 files), mypy (83 source files), **446 unit/engineering tests**, zero failures/errors/skips, warnings as errors; pytest 84.37s |
| Backend compatibility and OSV (included above) | 80 installed packages compatible; all 81 locked registry packages checked, zero packages with advisories |
| `uv run --locked --package lockin-api python -m scripts.integration isolated` (`test:integration` implementation) | Passed: **119 real PostgreSQL cases**, zero failures/errors/skips and all exact identities; pytest 109.93s |
| `uv run --no-project --python 3.12.16 python -m scripts.ci_tools workflows` | Passed actionlint YAML/expression checks; ShellCheck unavailable locally, not claimed executed |
| `uv run --no-project --python 3.12.16 python -m scripts.ci_tools secrets` | Passed: redacted current/history scans; 346 current text inputs, 466 history text inputs across 40 commits |
| Root `.venv` Python `-m scripts.verify_specifications` | Passed: all 17 originals, 10 archive entries, 61 source tables, 103 API operations, 110 schemas, 116 traceability rows, 84 token values, 28 contrast pairs, 403 local links; zero credential-pattern hits |
| Docker Linux daemon / `compose config --quiet` | Passed: Linux 29.10.1; interpolated configuration never printed |
| Tracked and untracked whitespace | Passed: git diff --check plus no-index --check for all eight new files; 22 modified files and eight new files total |

Pins remain Node 26.13.0, pnpm 10.34.9, Python 3.12.16 and uv 0.13.6. A process-local
PATH selected the existing `%APPDATA%/npm/pnpm.cmd` instead of the previously broken
Corepack shim. No global tool or execution-policy change occurred.

The unit collection contains 565 cases: 446 selected and 119 integration deselected.
All **354 prior unit/engineering cases** are preserved, plus **81 new content unit
cases and 11 engineering identity checks**. Integration selects 119 of 468 API cases,
deselecting 349 non-integration cases by marker. All **108 prior exact PostgreSQL
identities** remain in the executable allowlist, extended by 11 content identities.
Engineering tests prove unrelated passes cannot substitute for required content cases.
All prior unit/engineering source blobs are unchanged. One preexisting unit test
generates a UUID-valued parameter ID at import; preservation comparison normalizes
that generated label rather than misreporting a renamed/removed test.

The 11 content PostgreSQL cases cover schema, all eight kinds, objectives and distinct
taught/prerequisite semantics, draft lifecycle/cloning, atomic map/body changes and
reference existence, concurrency, paper licensing metadata, pagination/filtering,
transactions, runtime/PUBLIC permissions/reprovision and migration consistency.
No content publication state can be inserted or activated. Frozen DTO, precision,
payload size/depth, duplicate objectives and unknown/private fields have unit coverage.

Migration verification passed fresh upgrades through 0008, full base downgrade and
re-upgrade, 0008 -> 0007 -> 0008, repeated head and Alembic's empty metadata diff.
The slice downgrade preserves prior graph/account rows and pgvector 0.8.7. All prior
migration regression identities also pass with current head/table expectations.
Final metadata: **16 domain models, eight linear revisions, one head 0008**.
All **17 original specifications are byte-identical to HEAD** and manifest-verified;
all **seven previous migrations have unchanged Git blob hashes** after repository
line-ending normalization. Existing graph and role class definitions are AST-identical.

The isolated runner used generated credentials, a fresh owned UUID `lockin-ci-*`
project, random loopback ports, pinned images and tmpfs. PostgreSQL 17.12, vector
0.8.7, authenticated Valkey PING and readiness passed. Cleanup removed owned containers,
network and generated state; developer credentials, databases and volumes were untouched.

Ignored local evidence: `reports/unit.xml`, `reports/integration.xml`,
`reports/content-baseline.json`, `reports/task00543-preservation.json`,
`reports/task004-validation.json`.

### Resolved verification issues and remaining limits

An initial backend gate stopped at lint: the new immutability test used constant-name
setattr calls, while direct assignment intentionally violates the frozen model's static
type contract. The test now iterates explicit field mutations, preserving both runtime
immutability assertions without disabling lint/type rules. The entire backend gate
then passed. Initial migration SQL compilation needed the explicit registry loaded to
resolve the author FK; the finalized revision contains frozen SQL, not model imports.

The isolated PostgreSQL suite passed on its first execution for this task. The prior
report's intermittent institution retirement failure did not recur; no unrelated fix
or claim of root-cause resolution is made. Authorization pool-reset error logs are
expected fault-injection regression evidence, not failed tests. No skips, warnings,
quality gates or secret-scanner rules were suppressed. No network/audit failure remains.

There are no known final local functional blockers. ShellCheck is unavailable on this
Windows host, and GitHub-hosted workflows were not executed. Developer review and
remote CI remain before merge; real content publication is deliberately unavailable.

## 7. Limitations and next task

Draft-only persistence does not satisfy full FR-05/06/17/29 release acceptance or
NFR-09 independent content review. No reviewed corpus size, quality metric, accuracy,
rights verification or performance result is claimed. No content ingestion, external
fetch, executable asset, private scoring, learner enrollment/progress, planning,
recommendations, AI, embeddings, API, UI or production identity is introduced.
Specialized cybersecurity remains separately delegated. No paid service/dependency,
global configuration, developer database, staging/commit/push/merge or branch change.

Recommended next task: separately review/authorize the 0009 content-governance and
private scoring contracts, including independent reviewer provenance, immutable
approval fingerprints, safe publication/rollback and audit/authorization prerequisites.
Keep runtime activation blocked until those gates are satisfied.
