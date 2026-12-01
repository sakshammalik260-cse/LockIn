# Task 004 engineering report

Review snapshot: 1 December 2026, Asia/Kolkata. Authorized boundary: local documentation integration and validation only. No application feature, existing developer database content, migration source, frontend design, dependency manifest/lockfile, branch, staging, commit, push or deployment change. Integration exercises migrations only in its fresh disposable CI instance.

## Repository inspection

Branch is `docs/engineering-specifications` as requested. Initial status contained only untracked `docs/specifications/` with the supplied originals. Root/frontend AGENTS, root/app READMEs, all five existing engineering guides, four workflows, CI helpers, application operational routes and database foundation were inspected.

Observed implementation: Next.js starter; FastAPI root/liveness/readiness; validated settings; synchronous SQLAlchemy/Psycopg sessions; least-privilege local roles; pooled Valkey; Alembic infrastructure revision 0001; isolated integration helper and CI gates. Reserved packages/intelligence/workers directories are not implemented product modules. No product authentication, domain table, product endpoint, trained model, sandbox or production deployment exists.

## Source inventory, integrity and conversion

The complete 17-file inventory, exact byte sizes, versions, purposes, SHA-256 and validation statuses are in [SOURCE_INVENTORY.md](../specifications/SOURCE_INVENTORY.md) and [source-manifest.json](../specifications/source-manifest.json). All originals remain unchanged. Design ZIP has nine entries, safely extracted with CRC/path/type/collision checks and differing-file overwrite refusal; [archive manifest](../specifications/archive-manifest.json) retains hashes. Logos are byte-identical; light/dark previews differ in both theme and task state. No duplicate was removed.

Three DOCX sources became readable Markdown: [PRD](../product/PRD.md), [SDD](../architecture/SDD.md), [competitor research](../research/competitor-analysis.md). Body text/tables and original FR identifiers are retained with source-block locators; embedded diagrams/logos and header/footer text are preserved. [Conversion notes](../specifications/conversion-notes.md) disclose pagination, field/formatting and layout limits. Source diagrams remain authoritative; no Word rendering or prototype execution is claimed.

## Calculated counts and traceability

| Artifact | Actual count and counting rule |
|---|---|
| Original functional requirements | 30 original FR-01–FR-30 rows; compound requirements retain all clauses |
| Original non-functional requirements | 9 NFR-table rows, assigned NFR-01–NFR-09 in source order |
| Supplemental PRD source statements | 77 unnumbered prose/table statements; includes journeys, constraints, targets, budget and non-goals; not extra original FRs |
| Traceability | 116 unique nonempty rows; all 30 FRs, all 9 NFRs and substantive unnumbered blocks represented; unresolved mappings explicit |
| Proposed tables | 61 CREATE TABLE statements; same 61 names in DATABASE.md |
| Planned API | 92 paths, 103 operations, 110 component schemas; 972 internal $ref occurrences resolve |
| Current explicit application operations | 4 GET routes: /, /health, /health/live, /health/ready; framework schema/docs routes counted separately |
| Product API operations implemented | 0 |
| UI | 40 screen families, 20 component contract groups; counts are source table rows, not routes/React exports |
| Intelligence | 21 classified responsibility rows; 0 trained models or functioning product intelligence systems |

[TRACEABILITY.csv](../specifications/TRACEABILITY.csv) contains every requested field, original acceptance text and proposed supplemental review acceptance. FR screen linkage is 30/30. Source statements are preserved rather than inventing atomic requirements; supplemental mapping/classification still needs review. Product functionality remains planned. Foundation tests are not product acceptance evidence.

## Review results and approval decisions

[Reconciliation](specification-reconciliation.md) and [decision register](../decisions/decision-register.md) capture eleven decision topics with severity, affected requirements, alternatives and recommendations. Major unresolved items:

- Approval of draft release labels, metrics, priors and thresholds; complete product vision remains preserved.
- Managed auth, actor/role matrix, retention/deletion SLA, consent/provider governance and student ownership.
- Private scorer/evidence permissions versus current broad future runtime DML; cross-owner FKs, nullable stable item, polymorphic source provenance and evidence-owning module.
- Assessment lifecycle, typed JSON DTOs, missing screen reload/list/admin workflows and runtime/DTO contract conformance.
- Embedding dimension/Gemini/provider terms, sandbox review, staging/restore/deployment and budget capacity.
- Primary logo versus experimental compact mark, missing vector/DOT/font assets and historical prototype/accessibility limitations.

User-approved Digital Campus × Midnight Studio governs future visual work; older PRD wording is retained. No other significant disagreement was silently resolved. ADRs distinguish implemented foundation, approved direction and unresolved proposals.

## Roadmap and Task 005

[90-day roadmap](implementation-roadmap.md) defines dependency gates across days 1–10, 11–25, 26–40, 41–55, 56–65, 66–75, 76–85 and 86–90, with three unassigned capacity lanes, integration, content, security, evaluation, restore and demo criteria. Source P0/P1/P2 labels remain proposals; all P1/P2 scope remains visible. Content production, safe code execution, end-to-end P0 and a four-week pilot are high risk. Safe pilot must begin about day 60–62 or evaluation extends beyond the showcase. Original ₹5,000 allocation is preserved; no prices/credits/paid service introduced.

Recommended Task 005: approve identity/privacy/owner/grant/evidence decisions and corrected API/JSON lifecycle contracts, with synthetic acceptance fixtures and reviewed schema/DTO fixtures (document validation already passes); only after signoff implement a small identity/catalog vertical slice. Do not bulk-apply 61 tables or enable AI/sandbox functionality from this import.

## Security and privacy

Reference SQL/Python/HTML/SVG was never executed. Static review covers source text, all DOCX XML/relationships and design archive text; source HTML has scripts/inline handlers/innerHTML/localStorage, SVG external DTD declarations are not fetched, SQL DDL is reference-only, Python __main__ assertions are not run. External domains are recorded without query strings. Original author metadata and demo identity remain in historical sources; no real student evidence is inferred. Pattern scanning does not establish complete data-loss prevention or malware absence. Source research claims/prices are historical and not refreshed.

No credentials or environment files are printed or copied into docs. Ignore rules and local data remain preserved. Exact verification evidence and remaining environmental limitations are recorded below after final validation.

## Verification and Git handoff

The existing gates were run through an isolated **pnpm 10.34.9** tool cache using `npm exec --package=pnpm@10.34.9 -- pnpm run <gate>`, with `UV_CACHE_DIR` under ignored reports/. This bypasses the broken system Corepack shim without repairing global configuration. Only locked editable package metadata was refreshed by setup; authoritative manifests/lockfiles are unchanged. No GitHub-hosted CI execution is claimed.

| Check | Actual local result |
|---|---|
| setup:dev | PASS: frozen pnpm install, locked uv sync |
| check:web | PASS: ESLint, route types/TypeScript, production build and pnpm advisory audit; no known vulnerabilities |
| check:api | PASS: locked consistency, Ruff lint/format, mypy (33 source files), 81 selected tests passed, zero selected skips, JUnit and 80 installed-package compatibility; OSV 81 locked packages, zero advisories |
| check:workflows | PASS actionlint YAML/expressions; ShellCheck unavailable and shell lint was not performed |
| check:secrets | PASS redacted history (4 commits) and pending source; public editor-action false positive has exact rule/match/two-path exception |
| test:integration | PASS on follow-up: all 5 required real tests passed in 8.17s, zero failures/errors/skips; exact JUnit test-name coverage verified and owned CI resources cleaned |
| Compose configuration | PASS `docker compose config --quiet`; no interpolated output printed |
| OpenAPI | PASS isolated openapi-spec-validator 0.7.2 plus installed FastAPI model and structural/ref checks |
| Source integrity | PASS all 17 original byte hashes; 9 extracted files/1 directory; DOCX text/rows and embedded images preserved; PNG signatures/dimensions/chunk CRCs |
| Traceability/data | PASS 116 unique complete-field rows; every substantive PRD block represented; 30/30 FR screen links; 61 dictionary/table names and referenced parents match |
| Tokens/accessibility sample | PASS 84 CSS/JSON values and 28 selected contrast pairs; full WCAG/browser review not performed |
| Documentation links | PASS local links; reference external domains inventoried but not fetched |
| Static source scan | 69 decompressed/source text parts, zero credential-pattern hits; active HTML/DTD/SQL/Python content flagged, never executed |
| Ignore/whitespace | PASS ignored .env/.venv/reports/.ci-tools behavior and git diff --check |

Reports/tool caches are ignored. [Persistent validation summary](../specifications/validation-results.json) records outcomes and [file index](../specifications/FILE_INDEX.md) lists every task output and unchanged supplied original.

Earlier attempts failed on the system pnpm shim, inaccessible default uv cache, outdated editable install metadata, incorrect direct ESLint scope, initial importer test behavior and scanner UI-label false positives. These were corrected or safely bypassed with the pinned tool/cache and meaningful regression coverage; gates were not disabled. The initial Docker execution blocker was cleared by the follow-up below after the user started Docker Desktop. Initial Python advisory network restrictions were resolved for the final verified public-package query. Advisory results do not guarantee dependency safety.

## Changed files and final handoff

Modified tracked files: `.gitleaks.toml`, `AGENTS.md`, `README.md`. There are 65 new task outputs/extracted reference assets and 17 unchanged supplied originals, for 82 untracked files overall. The file index is exhaustive. Tracked diff is documentation instructions/index plus one narrowly justified scanner exception; application code, manifests/locks, Compose, workflows and migration revision 0001 are unchanged. No files were staged, committed, pushed, merged or branches changed.

No Task 004 infrastructure execution blocker remains after the successful follow-up below. Pending product/architecture/privacy/provider/sandbox decisions remain explicit in DEC-001–011. These integration tests validate the existing foundation, not unimplemented product authorization, AI or sandbox behavior. Task 004 stops at documentation and review; Task 005 is a recommendation, not executed work.


## Follow-up: outstanding infrastructure verification completed

1 December 2026 (Asia/Kolkata), after the user started Docker Desktop. No dependencies were introduced. The existing cached pnpm 10.34.9 tool was invoked offline, with the existing writable uv cache:

```text
npm.cmd exec --offline --yes --cache reports/task004-npm-cache --package=pnpm@10.34.9 -- pnpm run test:integration
```

- Docker Engine **29.8.2**, Linux daemon, Compose **5.6.0**: connected. `docker compose config --quiet` passed without exposing interpolated configuration.
- Existing `lockin-local` PostgreSQL and Valkey services were running/healthy before and after testing. Read-only queries confirmed PostgreSQL **17.12**, pgvector **0.8.7**, Valkey **9.0.8** and **PONG**. No developer role provisioning, migration or restart was performed.
- The established runner used fresh project `lockin-ci-0b29e9b66d1849058cb1d9ea63609e9a`, fresh generated credentials, random loopback ports and tmpfs. Its smoke check confirmed authenticated runtime access, PostgreSQL/vector, Valkey and application readiness; Alembic reported no new upgrade operations after baseline setup.
- Pytest selected **5 integration tests**, all passed in **8.17s**; **0 failures, 0 errors, 0 skips**. The 51 deselected cases are unit tests outside the integration selection, not skipped integration tests. The repository JUnit no-skip gate passed, and an additional AST-to-JUnit name-set comparison confirmed every required integration test executed exactly once.

| Required integration test | Verified behavior | Result |
|---|---|---|
| test_migration_upgrade_downgrade_repeated_upgrade | Baseline upgrade/downgrade/re-upgrade/repeat, extension preservation and Alembic consistency | PASS |
| test_authenticated_runtime_and_vector | Runtime authentication, vector query, restricted role flags, denied DDL/role/database/TEMP/migration-history privileges | PASS |
| test_migration_owner_and_default_dml_privileges | Migrator ownership/default grants, runtime DML and unit-of-work commit/rollback | PASS |
| test_real_cache_ping_and_unique_key_cleanup | Real PING, namespaced TTL write/read/delete and cleanup | PASS |
| test_real_readiness_and_unavailable_dependencies | Real 200 readiness, closed-port 503 failure, independent liveness and sanitized response | PASS |

Preservation evidence: before/after comparison matched **2 existing container identities, running/start/restart state and mounts**, all **4 existing named volumes**, network identities and the developer PostgreSQL database catalog (8 databases, matching names/OIDs/owners). **57 protected repository files** and **2 environment/example files** matched byte hashes; hashes/contents of environment files were not exposed. Application source, migration source, dependency manifests and lockfiles also have no Git diff against HEAD. The runner never attached developer named volumes, and only its temporary instance received test writes. Database-catalog equality establishes preserved database identities; it is not a claim of a full row-by-row data audit.

Cleanup: runner exited **0**, removed its two CI containers and network, and removed its owned credential/context files. `.ci-state/context.json` is absent; preexisting Docker resource sets match the baseline. No pruning, volume deletion or developer database reset was used.

Source integrity repeated: **17/17 original specification files** match retained byte sizes/SHA-256; extracted sources/prototype and all documentation validations still pass. The repeated repository secret gate exited **0**: **4 commits** and current versionable source scanned, **no leaks found**. `git diff --check` passed; the index remains empty and branch remains `docs/engineering-specifications`. No scanner exception, source file, migration, dependency or application feature was changed in this follow-up.

Only this report, the persistent validation summary and DEC-011's factual verification note are updated in the versionable documentation. Earlier frontend/backend/workflow/OpenAPI passes remain their original recorded runs; they were not represented as newly rerun here. GitHub-hosted CI remains **not run**. ShellCheck/full WCAG/product runtime conformance remain outside these infrastructure results.

## Unresolved decisions: recommendations and rationale

All recommendations below require developer approval; none was implemented or newly approved by this verification. Existing modular-monolith direction and the user-approved Digital Campus × Midnight Studio visual direction remain established constraints.

| Decision | Outstanding conflict / approval | Recommended resolution | Rationale |
|---|---|---|---|
| DEC-001 — scope and acceptance | Draft P0/P1/P2 labels, priors/thresholds/metrics, supplemental requirement mapping; PRD page list calls projects P1 while FR-18 requires P0 | Sign off a versioned requirement/acceptance baseline; explicitly settle a minimal P0 project studio/reviewer flow while retaining the complete vision; keep numerical model defaults provisional until evaluated | Prevents implementation from silently selecting contradictory scope or presenting proposed targets as results |
| DEC-002 — brand authority | Older futuristic/light-later wording versus approved two-theme direction; experimental compact mark and missing vector/rights evidence | Continue the already-approved editorial light/technical dark system and original primary logo; separately approve a compact accessible variant and provenance | Respects existing approval while avoiding an unapproved logo replacement |
| DEC-003 — identity/privacy | Auth vendor, actor/role matrix, student/tenant authorization, age/consent, deletion/retention SLA and vendor governance | Review a managed OIDC choice, server-derived actor mapping, endpoint/object/field permissions, adult-pilot consent and a per-store deletion policy before private data; assess RLS as defense in depth | Existing infrastructure-role tests do not prove product identity, tenant isolation or data lifecycle compliance |
| DEC-004 — domain data/evidence | Cross-owner FKs, polymorphic evidence sources/null stable items, private scorer grants, JSON lifecycles and learning/intelligence ownership mismatch | Recommend intelligence as sole owner of accepted evidence/projections; learning/judge/reviewers submit validated results through a narrow interface. Approve composite ownership constraints/service checks, explicit scorer/private-table grants, stable-item/version provenance and immutable replay rules before small domain migrations | Prevents cross-student linkage, unauthorized mastery changes, duplicate credit and private-key exposure; current broad future DML is insufficient for domain separation |
| DEC-005 — API/UI completeness | Structurally valid OpenAPI omits typed per-kind payloads and complete assessment/reload/list/admin workflows | Approve a separate contract correction with actor/state/error/idempotency schemas, screen dependencies and synthetic success/failure fixtures before generated clients or endpoints | Passing document validation establishes syntax/structure, not complete product behavior or authorization |
| DEC-006 — intelligence/providers | Exact Gemini/embedding model and 768-dimension compatibility, privacy/cost terms, uncalibrated priors and sparse data | Approve provider/embedding/dimension/privacy/budget configuration before ingest; start with versioned BKT/deterministic/graph baselines and reviewed retrieval; keep null for unknown evidence and require evaluation before promotion | Avoids incompatible vectors, privacy/spend surprises and unsupported accuracy claims; no new ML framework or model training justified yet |
| DEC-007 — code execution | Public arbitrary code needs a stronger trust boundary than local Compose/API | Keep public execution disabled until a dedicated restricted runner/broker passes independent no-network/no-secret/resource/hidden-test abuse review; any controlled fallback must be labeled and approved | Foundation integration success does not certify a code sandbox |
| DEC-008 — delivery feasibility | Three developers/90 days/₹5,000, content workload, complete feature vision and four-week pilot timing | Approve dependency-based P0 stage gates and weekly capacity/budget review; retain P1/P2 with explicit estimated dates and risk labels, without removing features or assigning people; extend evaluation if safe pilot misses day 60–62 | Preserves scope while avoiding an unsupported promise to ship all features or fabricate week-4 outcomes |
| DEC-009 — production operations | Hosting/storage/TLS/secret management, monitoring, backups/restore, recovery targets and later billing not selected | Compare deployment candidates against verified terms/quotas and the existing budget; approve staging/production separation, quotas, sanitized observability and a real restore drill before launch; no paid provisioning now | Local connectivity and isolated migration tests do not establish production availability, disaster recovery or economic capacity |
| DEC-010 — implementation design assets | Missing licensed font/vector/DOT assets, body.dark versus semantic data-theme tokens, historical demo-only QA | Preserve source tokens/current app until approved implementation; obtain provenance, use reviewed fallbacks and test both themes, keyboard, reflow and contrast on real screens | Maintains design fidelity, reproducibility and accessibility without treating prototype/demo state as product evidence |
| DEC-011 — tooling verification | Docker blocker is now cleared; system pnpm shim/global repair remains outside scope and ShellCheck unavailable | Retain the documented pinned cached invocation for verification; review any global shim repair or shell-lint tooling separately without weakening gates | Completes the requested verification without unauthorized environment changes or dependency additions |

Recommended approval sequence: settle DEC-001/003/004/005 first, then provider and sandbox/deployment gates as relevant to their slices; design asset and delivery reviews proceed alongside. No further Task 004 infrastructure blocker remains. Stop for developer review.

## Supply-chain remediation: GHSA-ghv9-86vm-4v8m

1 December 2026 (Asia/Kolkata). This separately authorized remediation supersedes the earlier snapshot's unchanged-JavaScript-lockfile statement: `pnpm-lock.yaml` is now deliberately updated. Application features, migration source, manifests, workspace settings, toolchain pins and workflows are unchanged.

### Root cause and verified release

The supplied GitHub Actions findings reported Frontend CI and Security CI exiting 1 at their unfiltered `pnpm audit` steps. Inspection confirmed a single resolved **cross-spawn 7.0.6**, introduced by **ESLint 9.39.5**, a web development dependency. ESLint's published dependency constraint is **^7.0.6**. Earlier clean audits were point-in-time advisory queries; they did not guarantee future audit results.

The [GitHub-reviewed advisory](https://github.com/advisories/GHSA-ghv9-86vm-4v8m) identifies critical Windows batch-file command injection, affecting `>=7.0.0 <7.1.0` (and older 6.x before 6.0.7). First patched 7.x is **7.1.0**. Crafted untrusted arguments can be reinterpreted by cmd.exe when a batch file forwards them. Ubuntu-hosted audit failure detects a vulnerable dependency; it is not evidence that Windows exploitation occurred on the Ubuntu runner or that LockIn was compromised.

Selected release: **7.1.2**, independently verified from the [official npm registry manifest](https://registry.npmjs.org/cross-spawn/7.1.2) and [upstream release](https://github.com/moxystudio/node-cross-spawn/releases/tag/v7.1.2). It includes the security fix and an upstream batch-file path compatibility correction following 7.1.0. Its `gitHead` matches the upstream release commit beginning `9bfd202`. The downloaded official-registry tarball matched its SHA-512 integrity, and its registry ECDSA signature verified against the npm registry's published signing key. Repository identity is `moxystudio/node-cross-spawn`, license MIT. No Sigstore/build attestation was returned; registry signature/integrity verification is not a claim of reproducible-build provenance or universal package safety.

Compatibility: old and new packages both declare Node `>=8`, compatible with the unchanged **Node 26.13.0** pin. Runtime dependency ranges (`which`, `path-key`, `shebang-command`) and their resolved helper versions are unchanged. ESLint's existing `^7.0.6` permits 7.1.2, so neither a parent upgrade nor a root override is required. The new major 8.x release was not selected. No patch availability was inferred from an audit message alone.

### Selected remediation and complete tree inspection

Used the existing cached **pnpm 10.34.9** executable and root workspace. The complete recursive tree was inspected before and after with:

```text
pnpm -r why --depth Infinity cross-spawn
```

Both runs reported exactly one resolved version. The unique introducing edge is:

```text
Before: apps/web (dev) -> eslint@9.39.5 -> cross-spawn@7.0.6
After:  apps/web (dev) -> eslint@9.39.5 -> cross-spawn@7.1.2
```

The full tree also traversed ESLint's shared peer consumers through eslint-config-next, @next/eslint-plugin-next, @eslint-community/eslint-utils, @typescript-eslint packages, typescript-eslint, eslint-plugin-import and its resolvers/module-utils, eslint-plugin-jsx-a11y, eslint-plugin-react and eslint-plugin-react-hooks. These branches converge on the same ESLint/cross-spawn edge; none introduces another cross-spawn version.

The accepted lockfile was generated by pnpm, using its package-name-only transitive matcher and existing semver constraints:

```text
pnpm -r update cross-spawn --depth Infinity --lockfile-only --no-save --config.cache-dir=reports/task004-pnpm-metadata-fresh
pnpm install --frozen-lockfile
pnpm run setup:dev
```

No lockfile entries were manually edited. Preliminary generated lockfiles were restored from the exact pre-command snapshot before retrying, with repository line-ending normalization checked against HEAD. A temporary range-scoped override was evaluated but removed; it does not remain in any manifest or workspace setting.

### Lockfile diff review

- **441 package records before and after**, **441 snapshot records before and after**. The sole package identity/version/integrity replacement is **cross-spawn 7.0.6 → 7.1.2**. All other package records, including versions and integrity hashes, are identical.
- ESLint's dependency snapshot now references 7.1.2. The cross-spawn helper dependency snapshot is otherwise unchanged. All declared manifest specifiers and lockfile settings remain unchanged.
- pnpm also regenerated seven peer-context snapshot keys and six importer peer qualifiers, recording six already-existing optional peer bindings: @types/react 19.3.3 for react-query, lucide-react, react-hook-form and zustand; react-dom 19.3.0 for motion and framer-motion. This generated metadata is explicitly disclosed, not presented as a three-line-only lockfile change.
- Before/after Node resolution probes for all six bindings returned **the exact same existing package paths and versions**. No unrelated package version or effective peer target was introduced. The final command uses standard peer settings; trial command-local deduplication settings were not retained.
- Final lockfile diff: **28 insertions, 19 deletions**. No override, direct dependency, parent version, package manifest, pnpm workspace setting or Node/pnpm pin change remains. Frozen installation and repeated frozen/locked setup succeeded without further lockfile changes.

Preliminary tooling failures were not accepted as remediation: the version-qualified update did not match the transitive package; the offline npm wrapper inherited offline resolution and exposed stale registry metadata; a `prefer-online` flag is unsupported in this pinned pnpm. The final invocation uses the already-cached pinned executable with online resolution and a fresh task-local metadata cache, without clearing user caches or changing global configuration. ESLint 9.39.5 emitted its existing deprecation warning; no unrelated parent upgrade was performed.

### Actual local verification results

| Check | Result |
|---|---|
| Frozen workspace installation and setup:dev | PASS; frozen pnpm lock and locked uv workspace, no additional version churn |
| Frontend CI audit command | Exact `pnpm audit`, run by check:web; exit 0, no known vulnerabilities |
| Security CI audit command | Exact `pnpm audit`, executed separately without severity/dev-dependency exclusions; exit 0, no known vulnerabilities |
| Skipped Python audit | Exact workflow command `uv run --no-project --python 3.12.16 python -m scripts.audit_python`; PASS, 81 locked registry packages checked, zero packages with advisories |
| Frontend regression | check:web PASS: ESLint, Next route type generation, TypeScript, production build and audit |
| Backend regression | check:api PASS: locked consistency, Ruff, mypy, 81 tests passed in 4.54s, JUnit zero selected skips, 80 installed-package compatibility, OSV audit |
| Infrastructure regression | Established test:integration PASS: all 5 required real tests passed in 8.23s, zero failures/errors/skips; JUnit gate passed |
| Infrastructure scope/cleanup | Fresh project lockin-ci-c4b7988d1f0a4fe6baf7f6989e9fd4c7, tmpfs and generated credentials; owned containers/network/state cleaned |
| Developer preservation | PASS before/after: existing 2 containers, 4 named volumes, networks, database catalog, environment files and 56 protected repository files matched; only the authorized lockfile excluded from protected-file comparison |
| Original specifications | PASS: all 17 original byte sizes/SHA-256 unchanged; extracted source/traceability/token/link validation also passes |
| Workflow checks | PASS actionlint; ShellCheck unavailable, unchanged limitation |
| Secret scanning | PASS: complete history (5 commits), current versionable source and expanded current DOCX XML, no leaks found; process-local converter described below, no scanner exception/audit policy change |
| Git validation | git diff --check passed; application source, migrations, all manifests, workspace settings and toolchain pins have no diff; index empty, branch unchanged |

The five integration tests again covered migration upgrade/downgrade/repeat and vector preservation, authenticated runtime/vector and denied privileged actions, migrator ownership/default DML and transaction rollback, real cache operations/cleanup, and real readiness availability/failure responses. Tests used the isolated runner, never the legacy developer-database pytest mode. No reference SQL/Python was executed.

### Files, limits and handoff

Only **pnpm-lock.yaml** and **this engineering report** are modified by this remediation. Provenance checks, tarball verification, dependency/peer comparisons and preservation baselines are retained under ignored reports/. No application feature, migration, workflow, security threshold or scanner exception changed. No staging, commit, push, merge, branch change or deployment was performed.

No vulnerable cross-spawn version remains in the resolved workspace graph. Existing content-addressable caches may retain unused historical artifacts; they are not resolved dependencies and were not destructively pruned. Clean audits remain time-sensitive checks, not a security guarantee. Upstream notes that unsafe batch-file implementations and explicit shell execution still require careful input handling. Existing architectural decisions remain pending; none was resolved by this dependency change.

These are local results. GitHub-hosted CI has **not been rerun by this agent**; the user-reported failures remain historical remote runs until a separately authorized commit/push triggers new CI. Stop for developer review.

Secret-scan coverage note: the first scanner invocation exited 0 but Git's system `astextplain` driver emitted missing `docx2txt.exe` errors and only reported 4 commits. That run was not accepted as complete history coverage. A temporary ignored helper used the existing archive-safety reader and Python standard library to expose every DOCX XML/relationship part as UTF-8, without executing embedded content or fetching external resources. The repeated established gate used a **process-only** `diff.astextplain.textconv` override; it scanned **5 commits**, current versionable source, and then all three expanded current DOCX packages, with **no converter errors and no leaks**. No global Git setting, repository attribute, scanner exception or dependency was changed. This Windows host needs the same temporary override for future complete local history scans until its converter setup is separately repaired. ShellCheck remains unavailable. Git also emitted its CRLF-to-LF normalization warning for workspace YAML; that file has no Git content diff. All final gates described above passed, and the index remains empty.
