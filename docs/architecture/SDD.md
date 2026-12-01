# Source transcription: LockIn_SDD_v1.0.docx

Imported v1.0 reference; source block locators retained. Implementation status and precedence: [documentation index](../README.md).

![Original source figure, block 1](../specifications/converted/LockIn_SDD_v1.0/image1.png)

<!-- source block 2 -->
System Design Document

<!-- source block 3 -->
LockIn / AI-powered Student Operating System

<!-- source block 4 -->
Engineering baseline • v1.0 draft • 26 November 2026

<!-- source block 5 -->
Four coordinated deliverables: system architecture, relational data architecture, machine-readable API contracts, and AI/ML implementation design. Based on LockIn PRD v1.0 and approved full product vision. No feature removed.

<!-- source table block 6 -->
| Decision | Status |
| --- | --- |
| Product vision, brand, 3 developers, ₹5,000 / 90 days | Approved |
| Architecture and implementation choices in this package | Proposed for team review |
| Production implementation and runtime validation | Not started |

<!-- source block 7 -->
## Package map

<!-- source block 8 -->
SDD (this document) • schema.sql • DATABASE.md • openapi.yaml • API_GUIDE.md • AI_ML_ARCHITECTURE.md • intelligence_reference.py • editable DOT/SVG diagrams. Use the machine-readable files as reviewable implementation baselines, not as deployment-ready software.

<!-- source block 10 -->
# 01 / Architecture decisions

<!-- source block 11 -->
Build a modular monolith first. Separate process boundaries only for background work and untrusted code; AI gateway is a backend module. Keep the student intelligence loop authoritative and independent from the LLM.

<!-- source table block 12 -->
| Layer | V1 decision / rationale |
| --- | --- |
| Web/PWA | Next.js + React + TypeScript, Tailwind, shadcn/ui, TanStack Query, CodeMirror, React Flow. Native React Native/Expo later. |
| API | FastAPI, Pydantic, SQLAlchemy, Alembic. Modules with explicit service/repository interfaces; one versioned public API. |
| Identity | Managed OIDC/JWT (Supabase Auth candidate). Server maps subject to UUID. Browser never gets privileged database credentials. |
| Data | PostgreSQL + pgvector. Graph tables + NetworkX. Private object storage (R2 candidate). No separate graph DB initially. |
| Jobs | Postgres transactional outbox and leased jobs first. Valkey/Celery if throughput requires; idempotent consumers. |
| AI/ML | Provider adapter + reviewed RAG; BKT and deterministic recommendation/scheduling, CPU-based. OR-Tools optional; DKT later. |
| Execution | Dedicated isolated Judge0-compatible runner; restricted broker; browser/local controlled fallback until security gate passes. |
| DevOps | Docker Compose local; GitHub Actions; staging and prod separate. Managed hosting/credits conditional on terms and quotas. |

<!-- source block 13 -->
## Boundary rules

<!-- source block 14 -->
Modules own tables and write through services. Cross-module work uses explicit function calls or outbox events. Do not share ORM entities with browser clients. External calls occur outside database transactions. No microservices/Kubernetes until measured scaling need.

<!-- source block 16 -->
# 02 / System context and trust

![Original source figure, block 17](../specifications/converted/LockIn_SDD_v1.0/image2.png)

<!-- source block 18 -->
Figure 1. Logical deployment, not physical cloud provisioning. API validates all requests; workers claim database jobs; untrusted code executes beyond the application trust boundary. LLM sees only approved contextual excerpts. Object storage remains private.

<!-- source block 19 -->
## Failure behavior

<!-- source block 20 -->
If the model is unavailable, lessons, assessments and planning continue. If judge capacity is exhausted, queue or disable server runs; never execute code on the API host. If a job fails, expose status, capped retries and safe manual recovery.

<!-- source block 22 -->
# 03 / Modules and responsibility

<!-- source table block 23 -->
| Module | Ownership and interfaces |
| --- | --- |
| Identity & consent | Auth mapping, profile, permissions, export and deletion; all other modules depend on actor context. |
| Catalog & curriculum | Stable skill IDs, DAG, career role versions, lessons/videos, quizzes, papers, content reviews, curriculum mapping. |
| Learning & judge | Lesson progress, independent assessment, isolated code runs, sanitized results; emit evidence. |
| Intelligence | Evidence log, model registry, BKT projections, revisions, weekly reports, readiness. Read role/graph metadata. |
| Planning | Availability, commitments, schedule constraints, plan preview/confirm, task state. Consume mastery updates. |
| Mentor & research | Private messages, chunk ingestion, retrieval, citations, voice sessions. Read-only authorized learner context. |
| Career & projects | Role discovery/switching, project studio, GitHub, interviews, opportunities, resume, portfolio. |
| Community & campus | Peer consent/matching/block/report, institution membership, aggregate reporting. |
| Operations | Jobs/outbox, audit, notifications, entitlements, quotas, billing, monitoring. |

<!-- source block 24 -->
## Core event vocabulary

<!-- source block 25 -->
assessment.graded → evidence.accepted → mastery.updated → plan.preview_requested; review.completed → revision.updated; content.published → indexing.requested; week.closed → report.requested. Payloads: event ID, type, actor/subject, version, UTC timestamp, aggregate ID; no private raw content. At-least-once delivery; deduplicate.

<!-- source block 26 -->
## Critical consistency

<!-- source block 27 -->
Grading + evidence + outbox atomic; duplicate event cannot change mastery twice. Plan activation compares current plan and input hash. Published content immutable; private test cases never present in public DTO.

<!-- source block 29 -->
# 04 / Relational architecture

![Original source figure, block 30](../specifications/converted/LockIn_SDD_v1.0/image3.png)

<!-- source block 31 -->
Figure 2. Core ER diagram. Solid arrows represent parent-to-child references; dashed arrow means derived projection. See schema.sql for complete keys, constraints and indexes; not every relationship is drawn.

<!-- source block 32 -->
## Versioning and isolation

<!-- source block 33 -->
UUIDs for stable entities; immutable role/content/graph/model versions; UTC timestamps. Mastery tied to skill, not chosen career. Keep historic attempts across content updates. Tenant access via server checks, membership and scoped aggregates. No direct browser SQL.

<!-- source block 35 -->
# 05 / Extended data model

![Original source figure, block 36](../specifications/converted/LockIn_SDD_v1.0/image4.png)

<!-- source block 37 -->
Figure 3. Mentor, research, portfolio, projects, integration and campus relationships. Additional tables cover peer matching, opportunities, notifications, jobs, billing, audit, usage and consent.

<!-- source block 38 -->
## Physical schema

<!-- source block 39 -->
61 proposed tables across identity, catalog, learning, planning, intelligence, mentor, career, community, campus and operations. Private answer/test tables, indexes on evidence replay and due jobs. Review migration roles, ownership FKs, RLS, retention and embedding dimension before deployment. Full data dictionary: DATABASE.md.

<!-- source block 41 -->
# 06 / API contract

<!-- source block 42 -->
OpenAPI 3.1 draft contains 92 path templates and 103 operations, including phase-labeled future features. FastAPI implementation should conform to this contract and generate typed frontend client after review.

<!-- source table block 43 -->
| Route examples | Semantics |
| --- | --- |
| GET /v1/skills/graph | Published skill graph; stable IDs and dependency edges. |
| POST /v1/attempts | Score server-side; independent evidence only; return attempt. |
| POST /v1/runs | 202 accepted, owner status polling; never hidden test detail. |
| GET /v1/mastery | Skill probabilities or null, evidence count, recency, version. |
| POST /v1/plans | 202 job → draft plan → explicit confirmation with stale-state check. |
| POST /v1/mentor/conversations/{id}/stream | SSE meta/delta/citation/done/error; persisted final answer. |
| POST /v1/career/switch/preview | Explain transferable skills and gaps; user confirms later. |
| POST /v1/admin/content/{id}/publish | Reviewer-only, approved version, audit and ingest job. |

<!-- source block 44 -->
## Contract policy

<!-- source block 45 -->
HTTPS, bearer token, server-derived actor; UUIDs and UTC RFC3339 timestamps; cursor pagination; idempotency key on mutations; standardized errors 400/401/403/404/409/422/429/503; async jobs with retry. Public share, OAuth callback and signed billing webhook have separate trust boundaries.

<!-- source block 46 -->
Example conflict: {"code":"PLAN_STALE","message":"Availability changed. Generate a new preview.","request_id":"req-123"}. API_GUIDE.md specifies stream and judge protocol, endpoint index and extension points.

<!-- source block 48 -->
# 07 / AI/ML intelligence loop

![Original source figure, block 49](../specifications/converted/LockIn_SDD_v1.0/image5.png)

<!-- source block 50 -->
Figure 4. Evidence, not AI confidence, drives adaptation. A failed item triggers a suspected gap and targeted diagnostic; a fresh independent assessment confirms improvement. Preserve user agency and versioned provenance.

<!-- source block 51 -->
## Separation of intelligence

<!-- source block 52 -->
LLM: teaching, grounded research, explanations and draft feedback. Statistical/algorithmic engines: mastery, ranking, plan, revision, readiness and weekly score. LLM has no direct mutation or score authority. Initial BKT, deterministic scheduling and simple review intervals are proposed baselines; DKT, IRT and collaborative filtering require real data.

<!-- source block 54 -->
# 08 / Algorithm specifications

<!-- source table block 55 -->
| Algorithm | Proposed design / gate |
| --- | --- |
| BKT | Prior .30, slip .10, guess .20, transition .10. Eligible independent item evidence only. Unknown if no evidence; candidate mastery ≥.80 plus evidence count and recency gate. |
| Skill graph | DAG; reverse traversal for missing prerequisites, diagnostic for unknown skills, cycle check before publishing. |
| Adaptive planning | Rank gap/role importance/urgency/relevance; greedy fit into free 15-min slots, hard constraints. CP-SAT optional, never violate capacity. |
| Spaced revision | Correct fresh review doubles interval up to 30 days; incorrect resets to day 1; tune FSRS later. |
| Weekly score | 40% assessment, 25% feasible task completion, 20% reviews, 15% reviewed projects. Normalize observed dimensions, report coverage; suppress sparse scores. |
| Readiness | Weighted assessed-only attainment relative to skill targets plus separate weighted coverage; suppress sparse score; no hiring prediction. |
| RAG | Reviewed/versioned sources; hybrid retrieval, provenance, source-bound citations; evaluate relevance and correctness before release. |
| Other recommenders | Transparent project/role/peer/paper/opportunity ranking; consent and eligibility filters, explain recommendation. |

<!-- source block 56 -->
## Worked mastery example

<!-- source block 57 -->
Correct posterior = p(1−s)/(p(1−s)+(1−p)g). Then p′ = posterior + (1−posterior)t. With p=.30, s=.10, g=.20, t=.10, a correct event gives ≈.693. An incorrect fresh event gives ≈.298. Illustrative, not a validated estimate. Full algorithm and evaluation details in AI_ML_ARCHITECTURE.md; pure Python reference functions included.

<!-- source block 59 -->
# 09 / Security, operations and release gates

<!-- source table block 60 -->
| Risk / NFR | Required engineering control |
| --- | --- |
| Identity & privacy | RBAC + object ownership; adult pilot; consent; export/delete; tenant aggregate suppression; encryption in transit and at rest; no raw private telemetry. |
| Code execution | Isolated separate worker, deny network, non-root, ephemeral filesystem, resource/time/output limits, no app credentials; abuse and leakage tests before enable. |
| AI safety | Approved retrieval, injection tests, read-only model tools, citations validated, user control, provider data terms reviewed. |
| Content | Reviewer differs from author; licensed sources/captions; versioned tests, rollback; protect hidden keys. |
| Reliability | Daily backup/export; staging restore; RPO 24h/RTO 4h target, lease/retry jobs, graceful outage fallback. |
| Performance | p95 non-AI <500ms at 20 concurrent pilot users; AI first token <5s typical, bounded queue. Targets, not measured. |
| Cost | ₹1,500 AI and ₹1,500 hosting/judge reserves; budget alerts 50/80/100%, hard app quotas; no unapproved spend. |
| Testing | Unit, migration, contract, role/IDOR, Playwright journeys, model eval, load, accessibility and adversarial sandbox tests. |

<!-- source block 61 -->
## Release policy

<!-- source block 62 -->
Private pilot only until safety gates pass. If code execution is unsafe, disable public server execution and disclose. No dummy feature claims. Maintain development/staging/production separation, secret scans, structured logs, CI and recovery runbook.

<!-- source block 64 -->
# 10 / PRD traceability

<!-- source block 65 -->
All requirements remain in scope. P0/P1/P2 describe the PRD release sequence, not removal. The API and SQL designs include extension domains even if implementation is phased.

<!-- source table block 66 -->
| FR / priority | Requirement | Design owner / data |
| --- | --- | --- |
| FR-01 P0 | Account, onboarding, preferences, age eligibility, consent | Identity / profile + consents |
| FR-02 P0 | Career discovery with exploration exercises | Career / explorations |
| FR-03 P0 | Four-year roadmap templates and versions | Catalog / role versions |
| FR-04 P0 | Skill dependency graph and curriculum alignment | Catalog / graph + subject skills |
| FR-05 P0 | Structured learning academy (languages, DSA, web, CS, math, AI/ML) | Catalog / content versions |
| FR-06 P1 | Topic-wise video library | Catalog / assets |
| FR-07 P0 | Coding visualizer | Catalog / visualizers |
| FR-08 P0 | Code playground and judge | Judge / code runs |
| FR-09 P0 | Assessment and feedback | Learning / attempts + evidence |
| FR-10 P0 | Adaptive roadmap engine | Planning / plan versions |
| FR-11 P0 | Persistent text AI mentor | Mentor / conversations + messages |
| FR-12 P1 | Voice-based AI mentor | Mentor / voice session |
| FR-13 P0 | Student Digital Twin / knowledge tracing | Intelligence / estimates |
| FR-14 P0 | Spaced repetition | Intelligence / revision states |
| FR-15 P0 | Weekly performance report | Intelligence / reports |

<!-- source block 68 -->
# 11 / PRD traceability (continued)

<!-- source block 69 -->
All requirements remain in scope. P0/P1/P2 describe the PRD release sequence, not removal. The API and SQL designs include extension domains even if implementation is phased.

<!-- source table block 70 -->
| FR / priority | Requirement | Design owner / data |
| --- | --- | --- |
| FR-16 P0 | Time management / timetable | Planning / commitments + tasks |
| FR-17 P0 | Research discovery & explanation | Research / papers + chunks |
| FR-18 P0 | Project recommendations and studio | Projects / artifacts |
| FR-19 P0 | Career readiness | Intelligence / readiness |
| FR-20 P1 | GitHub integration | Integration / repositories |
| FR-21 P1 | AI mock interviews (technical and HR) | Career / interview sessions |
| FR-22 P1 | Opportunity radar | Career / opportunities |
| FR-23 P1 | Resume builder | Career / resume drafts |
| FR-24 P1 | Peer matching | Community / peer tables |
| FR-25 P0/P2 | University curriculum integration | Campus / subjects |
| FR-26 P1 | Career switching engine | Career / switch preview |
| FR-27 P1 | Personal engineering portfolio | Career / portfolio + shares |
| FR-28 P2 | University dashboard | Campus / membership aggregates |
| FR-29 P0 | Admin content and operations | Admin / review + audit |
| FR-30 P1/P2 | Notifications, mobile, subscriptions | Ops / notifications + billing |

<!-- source block 72 -->
# 12 / Implementation handoff

<!-- source table block 73 -->
| Workstream | Engineering milestones |
| --- | --- |
| Frontend | Typed API client, authentication, route guards, onboarding, lesson/editor, dashboard/graph, planner, mentor, career/research views; UI/UX design is next. |
| Backend / DevOps | Alembic migrations, grants and ownership checks; APIs, content review, outbox, jobs, storage and safe judge; CI/staging/backups. |
| AI / ML | Evidence rules and tests; BKT projection, graph and schedule baseline, RAG ingestion/eval; reports/readiness; pilot evaluation. |
| Shared | Reviewed curriculum, security test gate, contract fixtures, e2e, cost limits and pilot feedback. |

<!-- source block 74 -->
## Design review checklist

<!-- source block 75 -->
Approve per-kind DTO schemas, final auth/storage/hosting and model choices, embedding dimension, database grants/RLS, runner threat model, retention/consent policies, role ownership, availability revision and plan/switch preview transaction tests. Freeze API contracts before frontend implementation; create database migrations and integration tests. Verify vendor terms and credit eligibility. Student market validation remains pending.

<!-- source block 76 -->
## Next: UI/UX and design system

<!-- source block 77 -->
Design against the documented user journeys, permissions and page states: onboarding, Today dashboard, four-year graph, academy, coding, revision, calendar, mentor, research, weekly reports, readiness, projects, portfolio, opportunity radar, campus/admin. Include loading, empty, error, stale, quota, pending-job, uncertainty, consent, and accessibility states. Use approved black/violet/magenta/lime brand; validate contrast rather than neon everywhere.

<!-- source block 78 -->
## Verification status

<!-- source block 79 -->
This package is a draft engineering specification. Static checks cover table-name uniqueness, referenced table names, API schema references and unique operation IDs; reference functions have six assertions. No PostgreSQL migration, full OpenAPI validator, actual service, sandbox, cloud or student pilot was executed. All thresholds and specific technologies are design proposals until tested and approved.
