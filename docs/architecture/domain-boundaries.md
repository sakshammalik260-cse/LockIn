# Domain boundaries

Task 005.5A: the root operations module owns the five-table
[durable foundation](durable-operations.md). Typed ports compose with caller-owned
transactions. Future handlers belong in composition; no production worker, provider
or student workflow is activated.

Task 005.4.5: catalog owns the pure [generic roadmap projection](catalog-roadmap.md)
and immutable contracts; application/workflows owns bounded read-only composition
with governance provenance. Career/planning/intelligence consume snapshots without
reverse imports into catalog. This creates no student state, schedule or persistence.

Detailed follow-up: [Task 005.1 domain foundation proposal](domain-foundation/README.md) refines the source groups below into 14 proposed ownership modules, evaluates all 21 requested domain areas and separates FK dependencies from service imports. The [61-table ownership registry](../../database/schemas/domain-ownership.md) and [decision proposals](domain-foundation/decision-proposals.md) remain pending approval; the source summary below is preserved.

SDD block 23 defines proposed logical ownership. No product modules exist yet. One modular monolith; workers and sandbox are process/trust boundaries, not a mandate for microservices. Ownership of the evidence log differs between SQL learning labels and SDD intelligence ownership; DEC-004 must settle the owning service before migrations.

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

Tables and FK dependencies: [entity registry](../../database/schemas/README.md). Use server-derived actor context across boundaries, avoid exposing ORM entities as browser DTOs, and use atomic transactions/outbox for state changes. External integration clients belong behind scoped backend adapters. Frontend shells share reviewed primitives; hidden tests/provider credentials stay outside the browser bundle.


Task 005.5B implements career-owned enrollments and exploration history, learning-owned
exact-version activity, and application composition for roadmap summaries. Learning has
no import dependency on career; operations accepts an explicit typed request catalogue.
The [student learning contract](student-learning.md) defines synthetic ownership, lock
ordering and current eligibility. This adds no grading, evidence/mastery, public ingress
or runtime activation.

Task 005.7B implements [career switching](career-switching.md). Career owns
previews and enrollments, Intelligence supplies model observations and revision
state, Planning owns plan supersession, and the application workflow coordinates
one caller-owned transaction through student learning and Operations.
