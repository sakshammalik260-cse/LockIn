# LockIn | Data architecture and migration notes
Draft 1.0 • aligned to PRD 1.0 • all P0/P1/P2 domains retained

The SQL is a proposed baseline, not an executed migration. PostgreSQL with pgvector is the working choice. Keep a private `lockin` schema; the browser uses FastAPI only. Managed auth subject is mapped to an internal UUID after signature/issuer/audience/expiry validation. Do not expose service credentials or private schema to Supabase browser SDK. Migration role owns DDL; API, scorer, job worker and analytics receive explicit least-privilege grants, with no public table permissions. Direct RLS policies and role grants are deployment-specific follow-up; do not deploy until tenant/object-access tests pass. Use UTC timestamps and IANA time zones; local weekly time uses Monday=0. UUIDs are stable; content, model, role and graph versions remain immutable after publication. All ownership FKs must be verified by service transactions, including plan/enrollment and artifact/evidence relationships. Consider composite ownership FKs/RLS as defense in depth during migration review.

## ER diagrams
- `diagrams/erd_learning.svg` — identity, curriculum, skill graph, evidence, plans.
- `diagrams/erd_extensions.svg` — research, mentor, projects, portfolio, integrations and campus.
- Arrows indicate parent-to-child references; dashed lines indicate derived projections; full keys are in schema.sql.

## Data dictionary
| Table | Domain | Purpose / constraint |
|---|---|---|
| app_users | identity | Map verified external auth subject; never store passwords. |
| profiles | identity | Pilot limited to confirmed adults; preferences are private. |
| user_roles | identity | Fields and keys defined in schema.sql. |
| consents | identity | Append-only grant/revocation history; latest event controls use. |
| institutions | campus | Fields and keys defined in schema.sql. |
| memberships | campus | Fields and keys defined in schema.sql. |
| skills | catalog | Fields and keys defined in schema.sql. |
| graph_versions | catalog | Fields and keys defined in schema.sql. |
| skill_edges | catalog | Validate DAG transactionally before publish. |
| career_roles | catalog | Fields and keys defined in schema.sql. |
| role_versions | catalog | Fields and keys defined in schema.sql. |
| role_requirements | catalog | Fields and keys defined in schema.sql. |
| enrollments | learning | Fields and keys defined in schema.sql. |
| career_explorations | learning | Fields and keys defined in schema.sql. |
| content_items | catalog | Fields and keys defined in schema.sql. |
| content_versions | catalog | Published payload immutable; retire and publish a new version atomically. |
| content_skills | catalog | Fields and keys defined in schema.sql. |
| content_reviews | catalog | Fields and keys defined in schema.sql. |
| assets | catalog | Fields and keys defined in schema.sql. |
| question_keys | private | Only scorer/content reviewers; never catalog API. |
| judge_cases | private | Fields and keys defined in schema.sql. |
| lesson_progress | learning | Fields and keys defined in schema.sql. |
| attempts | learning | Fields and keys defined in schema.sql. |
| code_runs | learning | Fields and keys defined in schema.sql. |
| evidence_events | learning | Server-authoritative evidence only; no client/LLM writes. |
| model_versions | intelligence | Fields and keys defined in schema.sql. |
| skill_estimates | intelligence | Fields and keys defined in schema.sql. |
| revision_states | intelligence | Fields and keys defined in schema.sql. |
| availability | planning | Fields and keys defined in schema.sql. |
| commitments | planning | Fields and keys defined in schema.sql. |
| plan_versions | planning | Fields and keys defined in schema.sql. |
| plan_tasks | planning | Fields and keys defined in schema.sql. |
| weekly_reports | intelligence | Fields and keys defined in schema.sql. |
| curriculum_subjects | campus | Fields and keys defined in schema.sql. |
| subject_skills | campus | Fields and keys defined in schema.sql. |
| conversations | mentor | Fields and keys defined in schema.sql. |
| messages | mentor | Fields and keys defined in schema.sql. |
| switch_previews | career | Fields and keys defined in schema.sql. |
| document_chunks | mentor | 768 dimensions proposed; select compatible embedding configuration before migration. |
| project_enrollments | career | Fields and keys defined in schema.sql. |
| project_artifacts | career | Fields and keys defined in schema.sql. |
| integrations | career | Fields and keys defined in schema.sql. |
| repository_links | career | Fields and keys defined in schema.sql. |
| interview_sessions | career | Fields and keys defined in schema.sql. |
| opportunities | career | Fields and keys defined in schema.sql. |
| saved_opportunities | career | Fields and keys defined in schema.sql. |
| portfolio_artifacts | career | Fields and keys defined in schema.sql. |
| share_links | career | Fields and keys defined in schema.sql. |
| resume_drafts | career | Fields and keys defined in schema.sql. |
| peer_profiles | community | Fields and keys defined in schema.sql. |
| peer_requests | community | Fields and keys defined in schema.sql. |
| peer_blocks | community | Fields and keys defined in schema.sql. |
| peer_reports | community | Fields and keys defined in schema.sql. |
| notifications | ops | Fields and keys defined in schema.sql. |
| subscriptions | ops | Fields and keys defined in schema.sql. |
| jobs | ops | Fields and keys defined in schema.sql. |
| outbox | ops | Fields and keys defined in schema.sql. |
| idempotency_keys | ops | Fields and keys defined in schema.sql. |
| audit_events | ops | Fields and keys defined in schema.sql. |
| provider_events | ops | Fields and keys defined in schema.sql. |
| usage_events | ops | Fields and keys defined in schema.sql. |

## Transaction and consistency rules
1. Score assessment and insert immutable evidence + outbox in one transaction. Worker claims jobs via `FOR UPDATE SKIP LOCKED`; set lease and retry with exponential backoff, cap 3, dead-letter by failed state. Never call LLM inside a DB transaction. Consumers use stable source IDs and unique evidence keys. Use transaction lock per user/skill when rebuilding projection; replay ordered by occurred_at,event_seq from accepted evidence. A new model writes new rows; activate only after evaluation.
2. Publish approved content under lock; reviewer must differ from author; all required keys/cases/assets reviewed. Graph publish uses DAG check, versioned requirements and audit. All catalogue API projections exclude answer keys/hidden tests. Do not store secrets in content JSON.
3. Plan preview is bound to input hash (availability, commitments, model, graph, enrollment, prior plan). Confirm compares active version and current hash, else 409; atomically supersede and activate. Never edit historical plan versions except operational task status; track revisions in audit. Persist availability revision in profiles.availability_revision and update under lock.
4. Career switch preview expires; store in switch_previews with expiry and input hash. Confirm verifies owner, input hash and expiry; deactivate old enrollment, create new one, regenerate plan; mastery is skill-scoped, not role-scoped.
5. OAuth tokens are encrypted through a secret store; store references only. Signed object URLs short-lived, owner namespace, MIME/size/hash verify after upload; quarantine unreviewed files. Use separate storage prefixes for source code, artifacts, exports and content. Never return private keys via API.
6. Data lifecycle: private data deleted by user request after token revocation; worker deletes object-store items, vendor tokens and DB rows, with backup expiry and legal retention review. Redact audit metadata and usage IDs; no raw prompts/code in telemetry. Draft retention proposal: code source 30 days unless explicitly saved; mentor history until user deletes; temporary uploads 24h; operational logs 30 days; backups 7–30 days. Confirm policy and deletion SLA with team/legal before pilot.
7. Capacity: add indexes after query analysis; no vector HNSW until needed; choose embedding dimensionality and migration version before first ingest. Archive old jobs/outbox and remove expired share/idempotency records. Restore backup in staging before release.
8. Staging seed: 3 role versions, common foundational skills, 30 reviewed lessons and 60 original assessments; use synthetic accounts only. Production seed has no fake student evidence. Migration order: identity/catalog → learning/ops → intelligence/planning → mentor/research → career/community/campus/billing. SQL currently creates all domains; split into Alembic revisions during implementation.
