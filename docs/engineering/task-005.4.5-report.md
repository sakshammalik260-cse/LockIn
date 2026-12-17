# Task 005.4.5 — four-year roadmap generation engine

18 December 2026, Asia/Calcutta. Internal deterministic catalog projection using
synthetic data only. Implementation and local verification for developer review.

## Preflight and authority

Started clean on `feature/roadmap-engine` at `71739b6f`, the merge of content governance
PR #24; `d3d6906f` is in ancestry. No branch change, staging, commit, push or merge.
Verified 20 registered domain models, nine linear migrations, single head 0009,
495 existing unit/engineering cases and 131 existing PostgreSQL cases. All 17 original
specifications passed manifest/documentation validation before implementation.

Read repository instructions, canonical index, traceability, open decisions,
original PRD/SDD via integrity-checked transcriptions, original intelligence architecture,
relevant API guide/OpenAPI roadmap and content contracts, and reports for Tasks 005.2,
005.4.2, 005.4.3 and 005.4.4. Implementation follows the generic catalog projection in
[checkpoint section 6](task-005.4.1-checkpoint.md). FR-03/04 and the template portion
of FR-19 are implemented; FR-05/06/09/17/18/21/29 supply resource eligibility metadata.
Adaptive FR-10, personalized readiness and production activation remain deferred.

## Design and behavior

The [architecture contract](../architecture/catalog-roadmap.md) records input/output
fields, graph traversal, complexity, optional semantics, matching, bounds and canonical
serialization. Catalog owns immutable contracts and pure construction; application
composition owns read-only database projection and governance checks. Existing role,
graph, taught-map and public payload validators are reused. No schema, dependency,
provider, API, frontend, student data or production curriculum is added.

Mandatory closure is always included; optional closure requires explicit selections.
Shared prerequisite skills appear once, with original requirement classifications,
targets, weights, effort and semester assignments. Complete invalid templates are
rejected even if the invalid branch was not selected. UUID-priority Kahn ordering
preserves prerequisite precedence within the semester, with all eight buckets explicit.

Resource eligibility checks exact graph identity, lifecycle, independent active review,
matching material/review fingerprints, public metadata, mapping/objective validity,
prerequisite existence and content/asset licensing. Bounded recursive reference discovery
and batched metadata/maps/assets avoid per-resource client queries. Private answer keys,
judge cases and review notes never enter roadmap snapshots or output. Ranking baseline
`mapping-weight-1` uses mapping weight descending, prerequisite count ascending and
version UUID ascending. It has no educational effectiveness validation.

Effort is the exact integer sum of declared skill minutes, split by mandatory/elective
and semester. Resource durations remain independent. Coverage reports matched skill
count, unique resource-version count and missing-resource skill IDs. Neither effort nor
coverage estimates student mastery, readiness, calendar workload or actual completion.

Canonical SHA-256 input fingerprints use sorted compact JSON, canonical UUIDs, fixed
six-place Decimal strings and stable collection ordering. They include complete pinned
graph/template/candidate snapshots, effective states, policy and algorithm versions;
they omit timestamps, revision counters and unused role labels. Equivalent collection
permutations/Decimal scales yield equal structured outputs and fingerprints.

Historical mode never reactivates content, roles or graphs. The loader requires explicit
resource-version pins and marks retired resources unavailable for current consumption.
Pins cannot recover past reviewer/license/lifecycle eligibility or a past candidate set;
complete retained immutable inputs are needed for exact semantic replay. This limitation
is explicit in historical diagnostics and the architecture contract.

## Representative synthetic outputs

Fixtures labelled Software Engineer, Data Scientist and AI/ML Engineer exercise the same
synthetic diamond/shared-prerequisite, optional-branch and isolated-skill topology. They
use distinct pinned role/graph/skill identities and track-specific synthetic skill
labels (programming/APIs/testing; statistics/wrangling/modeling; algebra/ML/serving).
They are **not reviewed career curricula**. In track-local numbering each selects
optional skill 8, implicitly includes
optional prerequisite 7, retains mandatory skills 1–6 and omits unselected isolated skill
9. Every one of semesters 1–8 contains its corresponding included skill.

| Synthetic fixture | Mandatory skills/minutes | Optional skills/minutes | Total minutes | Mandatory weight sum |
| --- | --- | --- | --- | --- |
| Software Engineer | 6 / 210 | 2 / 150 | 360 | 9.000000 |
| Data Scientist | 6 / 210 | 2 / 150 | 360 | 9.000000 |
| AI/ML Engineer | 6 / 210 | 2 / 150 | 360 | 9.000000 |

These fixtures deliberately have no resource snapshots: all eight included skills emit
`resources_missing`. PostgreSQL fixtures separately exercise real publication and all
eight resource kinds, including private assessment material that remains excluded.

## Synthetic exact-limit measurement

The final local Python 3.12.16 build measured with `time.perf_counter()` took **0.677725 seconds**
for 5,000 vertices, 25,000 edges, 256 mandatory requirements and 512 resource snapshots.
Output: eight semesters, 256 covered skills, 512 unique resource versions and 328,960
declared minutes. Full synthetic graph and role validation are included; fixture
construction and database loading are excluded. Input fingerprint:
`f959dbd5f4c650d2002fa37b62a4dd8e3924e87440fd0806a48fab37754b7841`.
Ignored evidence: `reports/roadmap-benchmark.json`. Earlier builds measured 0.645063 and 0.711015 seconds before the final Decimal-context regression fix.
These are local synthetic observations, not a production latency, throughput or capacity guarantee.

## Changed-file inventory

- `apps/api/src/lockin_api/catalog/roadmap_contracts.py`
- `apps/api/src/lockin_api/catalog/roadmap.py`
- `apps/api/src/lockin_api/application/workflows/catalog_roadmap.py`
- `apps/api/tests/roadmap_fixtures.py`
- `apps/api/tests/test_roadmap.py`
- `apps/api/tests/test_roadmap_integration.py`
- `tests/engineering/test_roadmap_foundation.py`
- `scripts/integration.py`
- `docs/architecture/catalog-roadmap.md`
- `docs/architecture/domain-boundaries.md`
- `docs/intelligence/ai-ml-architecture.md`
- `docs/engineering/task-005-breakdown.md`
- `docs/engineering/task-005.4.5-report.md`
- `docs/specifications/TRACEABILITY.csv`
- `docs/README.md`

## Verification

| Gate | Actual local result |
| --- | --- |
| `pnpm.cmd run setup:dev` | Passed: frozen pnpm install and locked uv sync; no dependency changes |
| `pnpm.cmd run check:web` | Passed: ESLint, Next.js route types, TypeScript, production build and advisory audit; no known vulnerabilities |
| `pnpm.cmd run check:api` | Passed: lock/environment validation, Ruff lint/format (107 files), mypy (106 files), **584 unit/engineering passes**, zero failures/errors/skips; final pytest 42.60s |
| Installed dependency compatibility / OSV | Passed: 80 installed packages compatible; 81 locked packages checked, zero packages with advisories |
| `pnpm.cmd run test:integration` | Passed: **141 real PostgreSQL cases**, zero failures/errors/skips; every required identity present; final pytest 138.17s |
| `pnpm.cmd run check:workflows` | Passed actionlint YAML/expression checks; ShellCheck unavailable on this Windows host |
| `pnpm.cmd run check:secrets` | Passed existing redacted history/current-source scanner; no rules or exclusions changed |
| `.venv/Scripts/python.exe -m scripts.verify_specifications` | Passed: 17 originals, 10 archive entries, 61 source tables, 103 operations, 110 schemas, 116 traceability rows, 84 token values, 28 contrast pairs, 433 local links and zero credential-pattern hits |
| Docker Linux daemon / `compose config --quiet` | Passed; configuration/credentials were not printed |
| Preservation | 20 domain models, nine unchanged linear migrations, one head 0009; all 17 originals and all prior unit/integration/engineering test source files unchanged |
| Whitespace | Tracked `git diff --check` and per-untracked-file no-index whitespace checks passed |

The final collection has 725 unit/engineering/integration cases: 584 selected by the
non-integration gate and 141 selected by the PostgreSQL gate. All **495 prior
unit/engineering cases** remain, with 79 new roadmap unit cases and ten engineering
identity regressions. The exact required PostgreSQL inventory preserves all **131
prior identities** and adds ten roadmap identities. The minimum is now 141, with
fail-closed exact-identity enforcement; unrelated passing cases cannot replace them.
The ten new identities cover all eight kinds, optional/effort semantics, lifecycle and
license exclusions, historical pins, graph compatibility, transitive review provenance,
private projection exclusions, query bounds, repeatable-read consistency and no writes.

The first complete runs passed 571 unit cases / 141 PostgreSQL cases. Final validation
and test-strengthening added thirteen unit cases; the complete suites were rerun and
passed with the totals above. New lint/type feedback was resolved without suppressions
before gates passed. The public composition signature was made explicit and rechecked
with final lint, format, full-tree mypy and the complete unit suite. A final regression
also verifies that caller Decimal precision cannot change resource ordering or round
the mandatory denominator; ranking uses context-free sign copying and exact bounded
weight summation fixes its local precision. No application test failed in either full
PostgreSQL run. Existing authorization pool-reset ERROR logs are intentional passing
fault-injection cases, not failed tests or unhandled production observations.

Both isolated runs used fresh owned UUID `lockin-ci-*` projects, generated credentials,
random loopback ports, pinned PostgreSQL 17.12/pgvector 0.8.7 and Valkey images, and tmpfs.
Readiness, permissions, migration cycles and empty metadata comparison passed through
the preserved suite. Cleanup removed owned containers/network/generated state after
each run. Developer environments, containers, databases and named volumes were preserved.
The new reader regression measured **14 client statements** for a nonempty current
projection; read-only mode, unchanged transaction-ID allocation, timeout restoration
and a stable snapshot during concurrent retirement were verified against PostgreSQL.

The default Corepack pnpm shim failed because its referenced module is missing. The
existing pinned pnpm at `%APPDATA%/npm` was selected with process-local PATH; setup
then passed. Initial sandboxed uv calls could not access the shared cache; required
gates subsequently ran with tool-approved cache access. An initial Alembic invocation
without its configuration failed; `-c database/alembic.ini heads` verified 0009. A
preservation/cleanup assertion was initially issued while the second isolated project
was still running; it correctly observed active owned state, then passed after cleanup.
A final `check:secrets` attempt returned its generic noncompletion failure after an
earlier successful scan. The unchanged scanner was rerun with only its fixed diagnostic
code exposed on errors; no raw scanner output or finding was exposed. No system
configuration, execution policy, scanner rule, timeout or approval gate was weakened.

Ignored evidence: `reports/unit.xml`, `reports/integration.xml`,
`reports/roadmap-benchmark.json`, `reports/roadmap-preservation.json` and the existing
specification-validation report. Node 26.13.0, pnpm 10.34.9, Python 3.12.16 and uv
0.13.6 were preserved. GitHub-hosted workflows were not executed or claimed successful.

## Limitations and next task

Resource and prerequisite eligibility are catalog assertions, not learner readiness.
License allowlists evaluate declared metadata, not rights ownership. Current publication
and private assessment validity rely on immutable governed material and the existing
publication workflow; no independent educational quality result is claimed. Large
catalogs over the explicit limits fail rather than silently change ranking. Historical
as-of resource availability cannot be reconstructed from current persistence alone.

No enrollment, student progress/evidence, mastery model, adaptive schedule, AI, provider,
embedding, public endpoint, UI, catalog seeding, ingestion, dependency, new table/migration,
runtime grant or remote configuration change is included. Specialized cybersecurity
remains separate. Recommended next implementation task: separately authorize/review the
0010 durable audit/outbox/idempotency foundation before production governance activation;
retain generic roadmaps as catalog projections while personalization remains a separate
contract and approval boundary.
