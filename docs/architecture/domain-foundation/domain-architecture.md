# Proposed domain architecture

Status: **pending approval**, based on PRD FR-01–30, NFR-01–09, SDD module/boundary rules, the 61-table source and 103-operation draft. Retain one FastAPI modular monolith, synchronous SQLAlchemy/Psycopg, PostgreSQL/pgvector and Valkey. Fourteen logical modules are ownership boundaries, not fourteen deployables or a request to scaffold empty services. Existing `core/`, `db/`, `cache/`, `api/v1/` and native development remain intact.

The [machine domain map](domain-map.json) is the table/module inventory and source of dependency edges; the [complete registry](../../../database/schemas/domain-ownership.md) assigns one owner to every source table. The old SDD's nine broad groups are refined rather than replaced as historical evidence. SQL comments such as `learning` are not proof of implementation ownership.

## Evaluation of requested domains

| Requested area | Proposed boundary and justification |
|---|---|
| Identity/access | `identity`: verified external subject mapping, account state, roles and consent; foundational actor contracts |
| Student profiles | Subdomain of `identity`, not a separate service; preferences/eligibility live with account lifecycle |
| Universities/curriculum | `campus`: institution membership and student/institution subject mappings; no access escalation by affiliation |
| Career intelligence | `career` owns exploration/enrollment/switching; `catalog` owns role definitions; `intelligence` alone computes evidence-based readiness |
| Skills/knowledge graph | `catalog` subdomain: stable skills, DAG versions/edges and role requirements; no separate graph database |
| Learning content | `catalog` owns immutable lesson/video/quiz/problem/paper/project/interview definitions and reviews; `learning` owns student progress |
| Personalized roadmaps | `catalog` four-year milestone definitions, `career` enrollment and `planning` near-term schedule; switching coordinated above these modules |
| Assessments/mastery | `learning` owns attempts/private keys and trusted grader outcomes; `intelligence` admits evidence and owns projections; do not merge click progress into mastery |
| Student Digital Twin | Versioned evidence and projection subdomain of `intelligence`; not a duplicate student/profile table or trained agent |
| Scheduling/spaced repetition | `planning` owns availability/commitments/plan status; `intelligence` owns outcome-based review intervals and due state; planner consumes due items |
| Projects/portfolio | `projects`: enrollment, submissions/reviews, portfolio and sharing; recommended-project definitions remain content versions |
| Research intelligence | `catalog` stores typed paper metadata; `retrieval` owns reviewed licensed chunks; `mentor` provides scoped explanation; no invented papers table |
| AI mentorship | `mentor` owns conversations and provider abstraction; reads DTO snapshots, no domain write authority; voice is a later consent/budget-gated interface |
| Coding playground | `coding` owns hidden cases/run broker; runner is an isolated trust/process boundary, never API-host execution; only independently graded submissions can feed evidence |
| Interviews | Career subdomain with private transcript/rubric lifecycle; feedback is separate from verified mastery |
| Opportunities | Career subdomain, curated metadata/freshness and private bookmarks; no unauthorised scraping or paid integration |
| Resume management | Career subdomain, approved facts/editable drafts/owned export; portfolio facts consumed through an authorized workflow |
| Peer collaboration | `community` owns opt-in profiles, requests, blocks/reports; no automatic sharing of mastery, private contacts or institutional records |
| Administration | Explicit owner-module commands composed by admin application workflows; no god-service with universal table/reviewer access |
| Notifications | Operations subdomain with consent/quiet-hour delivery; future storage/API gaps must be resolved |
| Analytics/auditing | `intelligence` owns private weekly/readiness projections; `operations` owns sanitized audit/usage; `campus` exposes scoped suppressed aggregates, not raw student analytics |

`integrations` isolates OAuth/secret-reference/repository lifecycle from career/project evidence. `operations` also owns jobs/outbox/idempotency, quotas and later billing; these are separate bounded subdomains within one module until real complexity warrants separation. `retrieval` is explicit because corpus authorization, licensing and embedding lifecycle differ from private conversations.

## Contracts and writes

Each module owns its repositories and writes its tables through services. Repositories accept a caller-owned Session, explicit actor/scope and bounded query parameters; they neither commit nor invoke another domain's ORM. DTOs expose allowed fields, never ORM entities/answer keys/secret references. Direct SQL joins may be justified for authorized read projections through a documented query owner; they do not confer cross-domain write ownership.

Proposed `application/workflows/` composes existing/future module contracts for grading/evidence, project review/evidence, career-switch/plan and account erasure. This is a location proposal, not a created directory. Model registration/composition imports are separate from service dependencies. Shared contracts contain immutable ActorContext, identifiers, projection DTOs and versioned event envelopes; avoid a generic shared repository or universal student model.

Events: `assessment.graded`, `evidence.accepted`, `mastery.updated`, `plan.preview_requested`, `content.published`, `indexing.requested`, `week.closed`, `account.erasure_requested`. Use stable event ID, aggregate/version, trusted subject ID and time; no raw answers, chats, code or provider credentials. At-least-once delivery requires per-handler idempotency; an event notification cannot silently activate a plan. Job payload types and per-consumer delivery state remain DEC-005 corrections.

## Boundaries that must stay explicit

- Public content and private scoring tables share source schema `lockin` but require distinct grants/projections; the source comment `private` is not an implemented separate schema.
- Shared foundational skills support programming languages, DSA, web, CS, mathematics, AI/ML/data science and career transfers. These are catalog kinds/tracks, not separate databases or a reduction to a few features.
- University tenancy is an additional scoped relationship, not ownership of a student's entire account. A student may have multiple memberships; private resources remain student-owned unless an explicitly approved disclosure exists.
- Evidence remains skill-scoped across career changes. Interview/GitHub/AI output and self-reports carry provenance labels but cannot award mastery by assertion.
- Frontend public/student/admin/campus shells consume reviewed API contracts. No backend module split mandates a frontend redesign, package addition or microservice.
- No product module, worker, provider, trained model, auth, vector client or sandbox is implemented by Task 005.1. Private-data implementation is blocked pending relevant decisions.

## Task 005.4.2 implemented catalog slice

Catalog now owns CareerRole/RoleVersion/RoleRequirement and internal role services; career remains a future consumer. Catalog does not import career, intelligence or planning. Immutable role/graph snapshots contain catalog data only; optional skills are excluded from mandatory_skill_ids. See [report](../../engineering/task-005.4.2-report.md).

## Task 005.4.3 implemented draft content slice

Catalog owns ContentItem/ContentVersion/ContentSkill plus strict eight-kind payload models and internal draft services. Learning objectives remain typed version-local JSON rather than new entities. Taught skills, prerequisites and later student estimates stay distinct; existing identity references supply provenance only. No catalog dependency on learner, planning, intelligence or provider implementations is introduced. See [report](../../engineering/task-005.4.3-report.md).

## Task 005.4.4 implemented governance composition

Catalog owns reviews/assets and content state; learning owns private question_keys and coding owns judge_cases. Their narrow write ports are composed by application/workflows/content_governance.py under one transaction. Root catalog imports no dependent-domain implementation. Shared frozen contracts contain metadata only; learner snapshots exclude keys, hidden cases, storage keys and review notes. This adds no grading, execution or evidence source. See [report](../../engineering/task-005.4.4-report.md).
