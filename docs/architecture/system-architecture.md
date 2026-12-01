# System architecture: observed foundation and planned product
Source: [SDD](SDD.md), blocks 11–27, 60–68. Implemented evidence: apps/api/src/lockin_api/{main.py,core,db,cache,api/v1}, apps/web/src/app, compose.yaml, database/migrations/versions/0001_vector_prerequisite.py and four .github/workflows.

| Boundary | Observed implemented state | Source-proposed evolution |
|---|---|---|
| Frontend | Next.js App Router starter; no API integration | Public/student/admin/campus shells; typed reviewed API client; PWA later |
| API | FastAPI modular monolith foundation; config, operational routes | Domain modules and explicit service calls, one /v1 product API |
| Shared packages | Reserved; no shared product implementation | api-client, design-tokens, shared-types, ui after approved need |
| Intelligence | Reserved; reference algorithms only | Backend provider module; BKT/graph/ranking/scheduler independent from LLM |
| Background jobs | No product worker or queue | PostgreSQL jobs + transactional outbox, leases, bounded retries and idempotency |
| Code execution | None | Isolated runner process/host beyond API trust boundary; private scorer/broker |
| Storage | PostgreSQL/pgvector Compose, SQLAlchemy named metadata, only revision 0001 | Domain tables after review; private object storage candidate |
| Cache | Valkey pooled client with namespace and TTL support | Query-derived caching/invalidation and quotas require explicit design |
| Integrations | None | Managed auth, Gemini/embeddings, GitHub, licensed paper/video sources, storage, billing later |
| Authentication | No identity, JWT verification or product authorization | Managed OIDC; server maps subject to UUID; scoped actor and ownership |
| Observability | Logging configuration and safe readiness responses | Request IDs, sanitized metrics, latency, queue/cost/failure alerts |
| Deployment | Native apps + local Linux Compose; CI verification | Isolated staging/production, TLS, secrets and restore runbook; hosting unapproved |

Module writes go through owning services; events carry references/provenance rather than raw student text. Grading + evidence + outbox is atomic; network/LLM calls occur outside transactions. Sync SQLAlchemy/Psycopg and Valkey calls remain sync routes or worker-thread units of work. Never move blocking I/O into async streaming handlers without deliberate offloading.

Scale based on measured pool/queue/query pressure; no microservices, Kubernetes or new graph database is approved. Pool sizes multiply per API process. Proposed jobs claim with SKIP LOCKED, use leases/backoff and dead-letter failed state; recovery must be idempotent. Lessons/planning should survive LLM outage, judge should queue/disable on exhaustion, user data should remain private. Database and cache readiness are real connectivity checks, not migration currency or complete authorization checks.

Availability targets (99%, RPO 24h/RTO 4h, daily backup/export) are PRD proposals. Backups, staging restore, recovery drills and production deployment are unimplemented. Paid services and vendor quota assumptions are unresolved; ₹5,000 is a cap, not proof of capacity. See ADRs and roadmap before coding.
