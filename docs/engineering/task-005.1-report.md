# Task 005.1 engineering report

1 December 2026, Asia/Kolkata. Scope: architecture/database implementation **planning only**. Every new design is a proposal, not developer approval. No model, domain table, Alembic revision, authentication, feature, dependency, lockfile, CI workflow or developer database content was changed.

## 1. Repository and branch verification

Initial working tree clean; branch **feature/domain-foundation** at **4aaebc8d44fcf50f44236bbc54ecb5b09e3861be**, the merge of the engineering-specifications branch into develop. Local develop/origin/develop refs point to the same commit. Git ancestry checks verified foundation **76b49737**, CI **dc6bafd8**, specifications **de967750** and cross-spawn remediation **b67662cc** are ancestors. No branch change/fetch/push or GitHub-hosted CI execution was performed; local refs/history do not prove current remote execution status.

Inspected root/frontend agent guidance, README/canonical index, source PRD/SDD/SQL/database/API/intelligence documentation and ERs, Task 004 report, decisions/traceability, FastAPI source, SQLAlchemy base/engine/session/provisioner, Alembic environment/config/history, Compose and current installed versions. Current application has operational routes/settings/connectivity only; shared Base.metadata has **zero mapped domain tables**. SQLAlchemy 2.1.9/Alembic 1.20.1 and synchronous request/unit-of-work conventions remain.

Read-only Docker/PostgreSQL catalog inspection confirmed Linux engine connectivity, quiet Compose configuration validation, **only lockin.alembic_version**, revision **0001**, pgvector **0.8.7**. Both managed roles lack superuser/CREATEDB/CREATEROLE/BYPASSRLS flags. No provisioning or migration was run. An initial PowerShell probe split its SQL and executed only BEGIN before connection closure; an argument-safe Python/stdin probe then ran BEGIN READ ONLY/catalog SELECT/ROLLBACK successfully. Neither performed data writes or executed reference schema.sql.

## 2–3. Proposed boundaries and graph

[Domain architecture](../architecture/domain-foundation/domain-architecture.md) evaluates every one of the 21 requested areas within **14 proposed logical modules**: identity, catalog, operations, campus, learning, coding, intelligence, integrations, career, planning, projects, retrieval, mentor and community. Profiles, interviews, opportunities, resumes, notifications and billing are explicit subdomains rather than premature services. Administration invokes owner commands; analytics uses authorized projections. Student Digital Twin is the intelligence evidence/projection model, not another user table.

[Dependency graph](../architecture/domain-foundation/dependency-graph.md) and [machine map](../architecture/domain-foundation/domain-map.json) separate acyclic consumer→provider service dependencies from schema FKs/event subscriptions. Cross-domain grade/review, career-switch/plan and erasure orchestration belongs above the modules. Model registration imports are composition, not permission to share ORM entities or create cycles. No code/module scaffold was generated.

## 4. Complete database ownership

All **61** original tables retain one proposed owning module in the [ownership registry](../../database/schemas/domain-ownership.md), [JSON](../../database/schemas/domain-ownership.json) and [CSV](../../database/schemas/domain-ownership.csv). Every record identifies purpose, source PK/FKs/cardinality/nullability/UNIQUE/CHECK/indexes, proposed access-path indexes, classification, student/tenant scope, deletion/retention, migration parents, FR/NFR IDs, valid API operation IDs and table-specific gaps. Source labels are retained separately from proposed ownership. No redundant/orphan table was deleted or assumed unnecessary; internal model/outbox/audit/chunk/scoring entities have workflow responsibilities despite no standalone endpoint.

The planning baseline retains **30 FRs, 9 NFRs, 116 trace entries, 61 tables, 103 API operations, 110 schemas, 40 screen families and 20 component groups**. The derived intelligence inventory now has **21 responsibility rows after the explicit count correction below**. These are plans, not implemented features. Original traceability/acceptance status is preserved; no FR was marked implemented. Candidate API/storage association does not establish permission, a live route or full query conformance.

## 5–6. Conflicts, recommendations and rationale

[Decision proposals](../architecture/domain-foundation/decision-proposals.md) cover alternatives, trade-offs, security and dependencies for DEC-001/003/004/005/006 and subquestions DF-01–10. Principal findings:

- PRD P1 project-page wording conflicts with FR-18 P0 studio. Approve a minimal P0 project/reviewer workflow explicitly; preserve full later scope and provisional metrics.
- Global auth_subject uniqueness lacks a multi-issuer invariant. Recommend verified issuer+subject mapping, internal UUID and explicit active actor/capabilities; vendor and privacy policies remain unselected.
- Broad future/current runtime DML plus provisioner reruns can reopen private scorer/evidence access. Recommend approved allowlisted table/column grants and provisioning behavior before domains, with RLS complementing application ownership for private tables.
- Source evidence label/ownership conflicts; same-user/content/skill FKs, stable item/provenance and correction rules are incomplete. Recommend intelligence owns canonical evidence/projections, source services own grading/review records, and a workflow validates admission.
- Separate app/scorer database connections cannot deliver one atomic grade+evidence+outbox transaction. Recommend a restricted worker owning the complete transaction and explicit queued/polling API semantics; this requires grant/API approval, not a hidden second commit.
- Consent timestamp ties, review immutability, arbitrary JSON/state fields, plan array references, reciprocal peer requests and nullable internal job ownership need corrections. CHECK-only validation does not make NULL/state transitions safe.
- Source lifecycles do not define erasure progress, provider cleanup/SLA, opt-in skill-sharing, notification preferences or durable quota reservation. Approve typed extensions or explicitly counted extra entities before these features; do not invent a hidden 62nd source table.
- OpenAPI document validity does not settle assessment start/hint/submit, project milestone/read/review, resume/interview reload, admin list/edit or account-job semantics. Freeze reviewed DTO/state fixtures first.
- vector(768), adapter/provider terms, uncalibrated BKT priors and evaluation gates remain proposals. Choose embedding model/dimension/privacy/cost before ingest; no dependency or model installed.
- The canonical Task 004 intelligence inventory claimed 21 rows but contained 20. Task 005.1 makes the already specified FR-12 voice interface explicit as the missing row, with a visible correction note. It now has 21 responsibility rows; no original requirement, model or system implementation was invented.

No significant conflict was marked approved. Existing modular monolith and approved visual direction remain constraints. Primary technical references are linked within the SQLAlchemy/privacy proposals; no current legal/provider compliance or measured model performance is asserted.

## 7. Migration sequence

[Migration plan](domain-migration-plan.md) and [machine cards](domain-migration-plan.json): **24 proposed slices**, illustrative IDs 0002–0025, comprising one zero-table permission fence and **23 table slices** covering all 61 exactly once. Maximum five tables in a slice. The only real migration stays 0001.

Sequence: grant fence → skill graph → identity → institution membership → role templates → content versions → content review/assets/private scoring → jobs/outbox/idempotency/audit/usage → enrollment/progress → attempts/runs → evidence/model/projections → revision/reports → planning → curriculum → switch previews → projects → portfolio/resume → GitHub → career extensions → community → mentor → licensed chunks → notifications → billing. Each card includes actual FK parent revisions, linear predecessor, constraints/security, activation approvals, upgrade, downgrade limitations, tests and data-loss risks. Independent schema/model preparation is identified without introducing Alembic branches. Privileges are not silently loosened on downgrade; vector always survives.

## 8. Identity/privacy and evidence authority

[Identity/privacy](../architecture/domain-foundation/identity-privacy.md) recommends server-derived actor/object/field checks, scoped university membership, purpose consent, deletion/export/audit policy and private-table fail-closed RLS after approval. Custom DB context is not cryptographic identity; pool leakage, owner/BYPASSRLS behavior, integrity-error leakage and privileged workers need explicit tests. University membership never permits private student reads by itself.

[Evidence integrity](../architecture/domain-foundation/evidence-integrity.md) distinguishes self-report, external metadata, independently verified source result and statistical projection. Progress/timers/GitHub/LLM confidence cannot award mastery. Lock source/user-skill units, deduplicate fresh stable items, preserve content/scorer provenance, replay late events and handle invalidation by authorized correction rather than rewriting history. Grade/review+evidence+outbox atomicity, private scorer grants and confirmation-based plans are release gates, not present behaviors.

## 9. Testing strategy and actual verification

[Testing strategy](database-testing-strategy.md) defines T-01–12 for real PostgreSQL schema/migration cycles, FK/unique/check/JSON rejection, rollback, permissions/provisioning reruns, cross-user/tenant authorization, pooled RLS, concurrency, evidence and vector/lifecycle compatibility. New required test selections must be explicit with zero selected skips; five existing infrastructure tests cannot substantiate a new domain. These proposed domain tests were **not run**, because there are no approved domain implementations/revisions.

Actual Task 005.1 validation is recorded after checks below. Previous Task 004 frontend/backend/integration/audit results were read as historical evidence, not claimed as new runs. This documentation-only task does not run migration/DDL integration fixtures, setup, builds or dependency installs. No existing developer data was modified.

## 10–11. Deliverables and approval

Start at the [planning package index](../architecture/domain-foundation/README.md). New documents comprise domain architecture, dependency diagram/machine map, 61-table Markdown/JSON/CSV registry, SQLAlchemy conventions, identity/privacy, evidence, decision proposals, migration Markdown/JSON, PostgreSQL test strategy, Task 005 breakdown and this report. Existing canonical index/domain/source-registry/decision index links are updated, and the derived intelligence inventory receives the explicit FR-12 count correction above. Original sources and historical implementation facts are preserved.

Required approval: DEC-001/003/004/005/006 and DF-01–10 where relevant to the chosen slice. DEC-007 sandbox, DEC-008 feasibility, DEC-009 operations and DEC-002/010 assets remain later gates, with DEC-011 tooling warnings unchanged. All remain recommendations for developers; no signatures/statuses were manufactured.

## 12–13. Blockers and exact next scope

No blocker to completing this planning package. Implementation blockers are approvals for scope/owner/constraints/grants/provisioning; private slices additionally require identity/privacy/RLS/retention and API provenance/worker atomicity decisions. Embeddings/providers, code sandbox and production operations have their own later blockers. Missing storage/contracts require design decisions, not fake functionality.

Recommended **Task 005.2**, only after explicit authorization: privilege/provisioner fence and exactly **skills, graph_versions, skill_edges** models/registration and a small linear migration; bounded internal draft DAG validation/serialization; real PostgreSQL migration/constraint/permission/concurrency regressions; truthful partial FR traceability. No other 58 tables, auth/private student data, endpoints/UI, AI/providers/vectors, judge execution, new dependencies or paid resources. This deliberately narrows the next slice compared with a possible identity-first path until private-data decisions are approved. [Exact breakdown and exclusions](task-005-breakdown.md) is the approval contract, not executed work.

Stop for developer review. No staging, commits, pushes, merges, branch changes, dependencies, lockfiles or workflows changed.


## Actual validation record and exhaustive changed-file list

| Check performed in Task 005.1 | Actual result |
|---|---|
| Branch/history ancestry and initial state | PASS: clean start, expected branch and merge HEAD; all four foundation/CI/specification/security commits verified ancestors |
| Read-only live catalog | PASS: only lockin.alembic_version at 0001, vector 0.8.7, both managed roles without elevated flags; transaction rolled back, no DDL/data writes |
| Original source integrity | PASS: 17 source byte sizes/SHA-256 preserved; source/archive/prototype/PNG and converted-text integrity checks passed |
| Ownership/source consistency | PASS: 61 distinct source tables, 61 JSON/CSV records, exactly one proposed owner each; source PK/UNIQUE FK targets/cardinality/delete fields present |
| Domain graph | PASS: 14 modules, 28 consumer/provider edges, acyclic; Mermaid edges equal machine map |
| Migration planning | PASS: 24 review slices, 23 table slices, all 61 tables once, max five per slice; physical and within-slice FK parents precede children, linear predecessor sequence valid |
| Requirements/contracts | PASS: all 30 FR IDs and 103 original operation IDs associated; original 116 trace entries/acceptance statuses preserved, schemas remain 110 |
| Intelligence inventory | Initial static check found 20 rows despite label 21; explicit source-backed FR-12 voice row added, correction note retained; repeat count PASS at 21 |
| Documentation validation | PASS: 207 local link targets; no new documentation whitespace errors; 84 existing token values/28 selected contrast checks unchanged |
| Secret scan | PASS established redacted gate: 6 history commits and current versionable source, no leaks; existing process-local DOCX converter used to avoid system converter gap, no global/CI/scanner-policy changes |
| Protected files/environment | PASS: 161 of 166 previously tracked files byte-identical; only the five intentionally updated documentation files differ. Environment bytes unchanged; no protected code/schema/manifest/lock/workflow change |
| Git | PASS git diff --check, empty index, same HEAD/branch; new files restricted to documentation/registry formats |
| Domain/app regression/DDL tests | NOT RUN in this planning-only task. No new implementation exists; schema/migration/RLS/concurrency/vector tests in the strategy are future acceptance, not claimed passes |

Commands: existing `.venv/Scripts/python.exe -m scripts.verify_specifications`, task-local static ownership/graph/migration validation, the established `pnpm run check:secrets` via cached pinned pnpm 10.34.9, and Git ancestry/status/diff checks. The secret tool's checksum-verified download is an existing validation tool, not a new application dependency. Reports and local validators remain ignored; no environment contents or secret hashes are exposed.

These checks do not approve policies, execute proposed DDL, validate real student ownership behavior, certify WCAG/privacy compliance, train/evaluate a model or claim a new GitHub-hosted CI run. The live query establishes the foundation state only. The first incomplete PowerShell probe and initial inventory-count failure were corrected and disclosed; no failing check was suppressed.

Five modified tracked documents:

- `database/schemas/README.md`
- `docs/README.md`
- `docs/architecture/domain-boundaries.md`
- `docs/decisions/decision-register.md`
- `docs/intelligence/ai-ml-architecture.md`

Sixteen new documentation/registry files:

- `database/schemas/domain-ownership.csv`
- `database/schemas/domain-ownership.json`
- `database/schemas/domain-ownership.md`
- `docs/architecture/domain-foundation/README.md`
- `docs/architecture/domain-foundation/decision-proposals.md`
- `docs/architecture/domain-foundation/dependency-graph.md`
- `docs/architecture/domain-foundation/domain-architecture.md`
- `docs/architecture/domain-foundation/domain-map.json`
- `docs/architecture/domain-foundation/evidence-integrity.md`
- `docs/architecture/domain-foundation/identity-privacy.md`
- `docs/architecture/domain-foundation/sqlalchemy-conventions.md`
- `docs/engineering/database-testing-strategy.md`
- `docs/engineering/domain-migration-plan.json`
- `docs/engineering/domain-migration-plan.md`
- `docs/engineering/task-005-breakdown.md`
- `docs/engineering/task-005.1-report.md`

All originals, SQL/OpenAPI source contracts, existing source entity registry JSON, application files, migrations, dependencies, lockfiles, workflows and credentials remain preserved. No architectural decision was approved. Task 005.1 is complete as planning work; implementation remains subject to the approval gates and exact Task 005.2 proposal above.
