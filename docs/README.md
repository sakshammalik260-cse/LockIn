# LockIn documentation index and precedence

Task 005.8C implements [synthetic GitHub integration](architecture/github-integration.md)
(FR-20, FR-23, FR-27) under [G1-G7](engineering/task-005.8C-proposal.md).
Head is 0020 with 52 models and 53 tables including Alembic. The
[report](engineering/task-005.8C-report.md) records verification. Production
access, public sharing, resume persistence and skill mapping remain deferred.

Task 005.8B implements the [portfolio and resume engine](architecture/portfolio-resume.md)
(`FR-23`, `FR-27`) in `0019_portfolio_resume` under `P1`–`P9` approval and selective
`P10` approval of the [proposal](engineering/task-005.8B-proposal.md). `projects` owns
`portfolio_artifacts` and `share_links`; `career` owns `resume_drafts`. Current
inventory has `48` registered models, `49` tables including Alembic and single head
`0019`. See frozen [ResumeBody schema v1](architecture/resume-body-schema-v1.md) and
the [report](engineering/task-005.8B-report.md).

Task 005.8A implements the [project recommendation and guided project engine](architecture/project-recommendation.md)
(FR-18 internal deterministic subset) in `0018_projects` under J1–J8 approval and final J9
approval of the [proposal](engineering/task-005.8A-proposal.md). `projects`
owns `project_enrollments` and `project_artifacts`; current inventory has `45`
registered models, `46` tables including Alembic and single head `0018`. Uploads,
storage, GitHub, execution, mastery evidence, public endpoints and portfolio publication remain
deferred. J9 limits submissions and records five lifecycle events. See the [report](engineering/task-005.8A-report.md).

Task 005.7D implements [career readiness diagnostics](architecture/career-readiness.md)
(FR-19): attainment on assessed skills, evidence coverage, verified target coverage and
per-skill diagnostics for one exact role version. It adds no table or migration. Overall career
readiness stays unavailable. See the [scoring approval](engineering/task-005.7D-scoring-proposal.md). The
[report](engineering/task-005.7D-report.md) records verification.

Task 005.7C implements [curriculum integration](architecture/curriculum-integration.md)
(FR-25 manual mapping and FR-04 alignment) in 0017 under conditional C1-C5 approval of the
[schema proposal](engineering/task-005.7C-schema-proposal.md). Campus owns
curriculum_subjects and subject_skills. The current inventory has 43 registered models,
44 tables including Alembic and single head 0017. LockIn does not yet persist a student's
curriculum selection. The [report](engineering/task-005.7C-report.md) records verification.

Task 005.7B implements [career switching and skill-gap analysis](architecture/career-switching.md)
under S1-S3. Career owns switch_previews in 0016. The [report](engineering/task-005.7B-report.md)
records synthetic verification and the remaining production boundaries.

Task 005.7A implements the approved [planning engine](architecture/planning-engine.md)
(FR-16 and FR-10 corrective tasks) in 0015 under explicit P1-P8/A1-A8 approval of the
[schema proposal](engineering/task-005.7A-schema-proposal.md). Planning owns exactly four
tables (availability, commitments, plan_versions, plan_tasks); 40 models, 41 tables and
single head 0015. CI integration now runs as four deterministic batches behind a stable
aggregate check ([CI/CD](engineering/ci-cd.md)). The [report](engineering/task-005.7A-report.md)
records actual verification and measurements. Public endpoints, recurrence,
notifications, calibrated priorities and production activation
remain deferred.

Task 005.6A implements the approved [revision engine and factual weekly reports](architecture/revision-engine.md)
in 0014 under explicit R1-R6 approval of the [schema proposal](engineering/task-005.6A-schema-proposal.md).
Intelligence owns exactly three new tables (revision_states, revision_history,
weekly_reports); 36 models and single head 0014. The [report](engineering/task-005.6A-report.md)
records actual verification, benchmarks and the agent handover checkpoint.
Repeated-recall outcomes, retention modelling, full performance scoring, adaptive
planning and production activation remain deferred.

Task 005.5D implements the approved [evidence and synthetic mastery foundation](architecture/evidence-mastery.md)
in exactly three intelligence-owned 0013 tables. The [approved D1-D5 contract](engineering/task-005.5D-schema-proposal.md)
and [execution report](engineering/task-005.5D-report.md) distinguish authoritative
observations, model estimates and uncalibrated synthetic parameters. Runtime fences
remain closed; no public API, provider, readiness score or scheduling is activated.

Task 005.5C implements the deterministic assessment engine and deferred code-run metadata
boundary in `0012` (`attempts`, `code_runs`) across `learning`, `coding` and the internal
application workflow. Runtime permission fences remain closed, untrusted code execution
remains explicitly unavailable (`DEC-007`), and 0013 consumes its persisted mastery handoff through application composition.
See the [Task 005.5C report](engineering/task-005.5C-report.md).

Task 005.5B implements the approved [student learning foundation](architecture/student-learning.md)
in 0011: immutable enrollment/preview snapshots and exact content-version activity.
The [approved schema](engineering/task-005.5B-schema-proposal.md) and
[report](engineering/task-005.5B-report.md) record D1-D4, source deviations and actual
verification. Runtime permission fences remain closed; activity is never mastery.

Task 005.5A adds the [durable operations foundation](architecture/durable-operations.md)
in 0010: five operations tables and internal synthetic lease/outbox/idempotency/audit/
usage ports. [Source decisions](engineering/durable-operations-source-deviations.md)
and [verification](engineering/task-005.5A-report.md) delimit scope; runtime remains denied.
Task 004 integration, 1 December 2026. Documentation is reviewable; planned product behavior is not implemented. Maintainer responsibilities below identify document stewardship, not assignments to individual developers.

## Authority
1. Explicit user approvals and repository engineering instructions constrain implementation.
2. Immutable [original sources](specifications/SOURCE_INVENTORY.md) preserve evidence. PRD/SDD label many details **draft/proposed**; import does not approve those choices.
3. Canonical navigation and review documents below own interpretation. Significant contradictions stay in the [decision register](decisions/decision-register.md). The user's approved Digital Campus × Midnight Studio direction supersedes the PRD's older optional-light UI statement; preserve the original text.
4. SQL/OpenAPI/token files remain source contracts under original/ or hash-verified archive reference/. Registries are derived indexes, not replacement schemas. Fix proposals belong in reconciliation until approved; never silently edit a source.
5. Existing application/configuration and tests establish implemented behavior. Product API coverage remains zero. Reserved directories are not features.

## Canonical navigation and stewardship
| Area | Read first | Maintainer responsibility |
|---|---|---|
| Sources and conversion | [Inventory](specifications/SOURCE_INVENTORY.md), [traceability](specifications/TRACEABILITY.csv), [conversion notes](specifications/conversion-notes.md) | Engineering documentation |
| Product | [PRD](product/PRD.md), [vision](product/product-vision.md), [features](product/feature-registry.md), [personas](product/user-personas.md), [acceptance](product/acceptance-criteria.md) | Product review |
| Architecture | [SDD](architecture/SDD.md), [system](architecture/system-architecture.md), [domains](architecture/domain-boundaries.md), [security](architecture/security-architecture.md) | Engineering review |
| Data | [Entity registry/review](../database/schemas/README.md), [diagrams](../database/diagrams/README.md) | Data review |
| API | [Contract review and domain inventory](../contracts/README.md) | API review |
| Intelligence | [Architecture](intelligence/ai-ml-architecture.md), [twin](intelligence/student-digital-twin.md), [knowledge tracing](intelligence/knowledge-tracing.md), [evaluation](intelligence/evaluation-strategy.md) | Intelligence review |
| Design | [System](design/design-system.md), [screens](design/screen-registry.md), [components](design/component-registry.md), [tokens](design/tokens/README.md) | Design review |
| Brand | [Asset provenance](../assets/branding/README.md) | Brand review |
| Research | [Competitors](research/competitor-analysis.md), [USP](research/unique-selling-proposition.md) | Product research |
| Decisions | [Register](decisions/decision-register.md), [ADRs](decisions/architecture-decision-records/README.md) | Team approval |
| Delivery | [Roadmap](engineering/implementation-roadmap.md), [reconciliation](engineering/specification-reconciliation.md), [Task 004 report](engineering/task-004-report.md) | Engineering lead |

Operational engineering guides remain authoritative for existing configuration, infrastructure, migration lifecycle and CI: [backend](engineering/backend-configuration.md), [database access](engineering/database-access.md), [migrations](engineering/database-migrations.md), [local infrastructure](engineering/local-infrastructure.md), [CI/CD](engineering/ci-cd.md).

Task 005.1 adds the [domain/database implementation planning package](architecture/domain-foundation/README.md), including complete 61-table ownership, an acyclic service graph, privacy/evidence proposals, incremental migrations and the exact recommended Task 005.2 scope. These remain **pending developer approval**; no domain implementation or decision signoff is implied. See the [Task 005.1 report](engineering/task-005.1-report.md).

## Traceability method
Original FR IDs are unchanged. Nine unnamed NFR table rows receive NFR-01–NFR-09 in original order. Supplemental IDs PRD-Bnnn[-Rnn] point to source body blocks/table rows and preserve unnumbered requirements, journeys, constraints, targets, budgets and non-goals. They are **not** additional original FRs or NFRs; classification and atomic decomposition remain review work. CSV cells explicitly mark unresolved mappings. New acceptance text starts PROPOSED; original acceptance starts ORIGINAL. Track implementation and test evidence separately.

Task 005.3B implements only the approved [private identity persistence subset](engineering/task-005.3B-report.md).
The [source deviations](engineering/identity-source-deviations.md) and separate
[approved extension inventory](../database/schemas/approved-extensions.json) distinguish
auth_identities from the unchanged original 61-table inventory. No live authentication
or student-facing functionality follows from this storage foundation.

Task 005.3C.2 implements the explicitly approved [synthetic consent persistence subset](engineering/task-005.3C.2-report.md).
The [historical checkpoint](engineering/task-005.3C.1-checkpoint.md) is retained;
[consent deviations](engineering/consent-source-deviations.md) record source differences.
Operational authorization, policy activation, providers and legal retention remain deferred.

Task 005.3C.3 adds the [synthetic authorization foundation](architecture/authorization-foundation.md). Only internal decisions and disposable RLS fixtures are implemented; deployed private grants/policies remain denied. See the [report](engineering/task-005.3C.3-report.md).

Task 005.3D.2 implements the explicitly approved [institution and membership persistence foundation](engineering/task-005.3D.2-report.md)
in revision `0006` under decisions D1–D6 of the [institution checkpoint](engineering/task-005.3D.1-checkpoint.md).
[Institution deviations](engineering/institution-source-deviations.md) record source deltas;
curriculum subjects, analytics, dashboards, live auth, and operational RLS remain deferred.

Task 005.4.2 implements the approved [career role template foundation](engineering/task-005.4.2-report.md) in 0007, following C1-C6 of the [catalog checkpoint](engineering/task-005.4.1-checkpoint.md). Catalog owns three reusable role tables; no enrollment, content, personalized roadmap, runtime grants or AI provider is activated. [Role source deviations](engineering/role-source-deviations.md) preserve the distinction from original SQL.

Task 005.4.3 adds the [draft learning content foundation](engineering/task-005.4.3-report.md) in 0008: exactly three catalog tables, eight strict payload contracts and internal atomic draft services. Objectives remain version-local JSON. Review, publication, learners, recommendations, providers and public APIs remain deferred.

Task 005.4.4 implements the [internal synthetic governance foundation](engineering/task-005.4.4-report.md) in 0009: version-bound review fingerprints, asset metadata, private assessment/case contracts and atomic publication/restoration. Catalog owns reviews/assets, learning owns keys and coding owns cases; an application workflow composes them. Production activation, grading, execution, uploads and durable audit/outbox remain deferred.

Task 005.4.5 implements the [generic catalog roadmap engine](architecture/catalog-roadmap.md):
immutable pinned inputs, deterministic eight-semester milestones, explicit optional
closure, eligible resource matching, effort/coverage and read-only catalog loading.
No migration, student readiness or adaptive scheduling is added. The
[report](engineering/task-005.4.5-report.md) records actual verification and historical
resource reconstruction limits.
