# Planned API contracts and review

Authority: [original OpenAPI](../docs/specifications/original/openapi.yaml) (3.1.0, info version 1.0.0-draft) and [API guide](../docs/specifications/original/API_GUIDE.md). Originals remain unchanged; no corrected contract is silently substituted. [Machine operation registry](operation-registry.json) groups 103 operations on 92 paths by tags; 110 component schemas. All product operations are planned.

Implemented application operations: GET /, /health, /health/live, /health/ready. FastAPI also exposes /openapi.json, /docs, /docs/oauth2-redirect and /redoc infrastructure routes; these are not product contract operations. Readiness checks real PostgreSQL SELECT 1 and Valkey PING; liveness does not. No /v1 product endpoint is implemented.

## Domain inventory

| Domain | Operations |
|---|---:|
| Admin | 15 |
| Campus | 3 |
| Career | 20 |
| Community | 6 |
| Identity | 5 |
| Integrations | 5 |
| Intelligence | 5 |
| Judge | 3 |
| Learning | 10 |
| Mentor | 6 |
| Operations | 8 |
| Planning | 10 |
| Projects | 5 |
| Research | 2 |

## Planned operation index

| Method | /v1 path | Domain | Phase | Actor | Status |
|---|---|---|---|---|---|
| GET | /profile | Identity | P0 | student | planned |
| PATCH | /profile | Identity | P0 | student | planned |
| POST | /consents | Identity | P0 | student | planned |
| POST | /account/export | Identity | P0 | student | planned |
| DELETE | /account | Identity | P0 | student | planned |
| GET | /roles | Career | P0 | student | planned |
| POST | /career/explorations | Career | P0 | student | planned |
| PUT | /career/enrollment | Career | P0 | student | planned |
| GET | /roles/{role_version_id}/roadmap | Career | P0 | student | planned |
| GET | /skills/graph | Learning | P0 | student | planned |
| GET | /lessons | Learning | P0 | student | planned |
| GET | /content/{version_id} | Learning | P0 | student | planned |
| POST | /lesson-progress | Learning | P0 | student | planned |
| GET | /videos | Learning | P1 | student | planned |
| GET | /visualizers | Learning | P0 | student | planned |
| GET | /assessments | Learning | P0 | student | planned |
| POST | /attempts | Learning | P0 | student | planned |
| GET | /attempts/{attempt_id} | Learning | P0 | student | planned |
| POST | /runs | Judge | P0 | student | planned |
| GET | /runs/{run_id} | Judge | P0 | student | planned |
| DELETE | /runs/{run_id} | Judge | P0 | student | planned |
| GET | /mastery | Intelligence | P0 | student | planned |
| GET | /reviews | Intelligence | P0 | student | planned |
| PATCH | /reviews/{skill_id} | Intelligence | P0 | student | planned |
| GET | /reports | Intelligence | P0 | student | planned |
| GET | /career/readiness/{role_version_id} | Intelligence | P0 | student | planned |
| GET | /availability | Planning | P0 | student | planned |
| PUT | /availability | Planning | P0 | student | planned |
| GET | /commitments | Planning | P0 | student | planned |
| POST | /commitments | Planning | P0 | student | planned |
| DELETE | /commitments/{commitment_id} | Planning | P0 | student | planned |
| GET | /plans/current | Planning | P0 | student | planned |
| POST | /plans | Planning | P0 | student | planned |
| GET | /plans/{plan_id} | Planning | P0 | student | planned |
| POST | /plans/{plan_id}/confirm | Planning | P0 | student | planned |
| PATCH | /tasks/{task_id} | Planning | P0 | student | planned |
| GET | /mentor/conversations | Mentor | P0 | student | planned |
| POST | /mentor/conversations | Mentor | P0 | student | planned |
| GET | /mentor/conversations/{conversation_id}/messages | Mentor | P0 | student | planned |
| POST | /mentor/conversations/{conversation_id}/stream | Mentor | P0 | student | planned |
| DELETE | /mentor/conversations/{conversation_id} | Mentor | P0 | student | planned |
| POST | /mentor/voice/session | Mentor | P1 | student | planned |
| GET | /papers | Research | P0 | student | planned |
| GET | /papers/{version_id} | Research | P0 | student | planned |
| GET | /projects/recommended | Projects | P0 | student | planned |
| POST | /projects | Projects | P0 | student | planned |
| GET | /projects | Projects | P0 | student | planned |
| POST | /projects/{project_id}/artifacts | Projects | P0 | student | planned |
| POST | /uploads | Projects | P0 | student | planned |
| POST | /career/switch/preview | Career | P1 | student | planned |
| POST | /career/switch/confirm | Career | P1 | student | planned |
| POST | /integrations/github/connect | Integrations | P1 | student | planned |
| GET | /integrations/github/repos | Integrations | P1 | student | planned |
| PUT | /integrations/github/repos | Integrations | P1 | student | planned |
| DELETE | /integrations/github | Integrations | P1 | student | planned |
| POST | /interviews | Career | P1 | student | planned |
| POST | /interviews/{interview_id}/answers | Career | P1 | student | planned |
| DELETE | /interviews/{interview_id} | Career | P1 | student | planned |
| GET | /opportunities | Career | P1 | student | planned |
| PUT | /opportunities/{opportunity_id}/saved | Career | P1 | student | planned |
| DELETE | /opportunities/{opportunity_id}/saved | Career | P1 | student | planned |
| GET | /portfolio | Career | P1 | student | planned |
| POST | /portfolio | Career | P1 | student | planned |
| POST | /portfolio/{artifact_id}/share | Career | P1 | student | planned |
| DELETE | /portfolio/shares/{share_id} | Career | P1 | student | planned |
| POST | /resumes | Career | P1 | student | planned |
| PATCH | /resumes/{resume_id} | Career | P1 | student | planned |
| POST | /resumes/{resume_id}/export | Career | P1 | student | planned |
| PUT | /peers/profile | Community | P1 | student | planned |
| GET | /peers/matches | Community | P1 | student | planned |
| POST | /peers/requests | Community | P1 | student | planned |
| PATCH | /peers/requests/{request_id} | Community | P1 | student | planned |
| PUT | /peers/{user_id}/block | Community | P1 | student | planned |
| POST | /peers/{user_id}/report | Community | P1 | student | planned |
| GET | /curriculum/subjects | Campus | P0 | student | planned |
| POST | /curriculum/subjects | Campus | P0 | student | planned |
| GET | /campus/{institution_id}/aggregate | Campus | P2 | campus | planned |
| POST | /admin/content | Admin | P0 | author/admin | planned |
| GET | /admin/content | Admin | P0 | author/reviewer/admin | planned |
| PATCH | /admin/content/{version_id} | Admin | P0 | author/admin | planned |
| POST | /admin/content/{version_id}/review | Admin | P0 | reviewer/admin | planned |
| POST | /admin/content/{version_id}/publish | Admin | P0 | reviewer/admin | planned |
| POST | /admin/content/{version_id}/rollback | Admin | P0 | reviewer/admin | planned |
| PUT | /admin/questions/{version_id}/key | Admin | P0 | author/admin | planned |
| PUT | /admin/problems/{version_id}/cases | Admin | P0 | author/admin | planned |
| POST | /admin/graphs | Admin | P0 | author/admin | planned |
| POST | /admin/graphs/{graph_id}/publish | Admin | P0 | reviewer/admin | planned |
| GET | /notifications | Operations | P1 | student | planned |
| PUT | /notifications/settings | Operations | P1 | student | planned |
| PATCH | /notifications/{notification_id}/read | Operations | P1 | student | planned |
| GET | /jobs/{job_id} | Operations | P0 | student | planned |
| GET | /billing/subscription | Operations | P2 | student | planned |
| POST | /billing/checkout | Operations | P2 | student | planned |
| POST | /billing/cancel | Operations | P2 | student | planned |
| POST | /admin/content/{version_id}/submit-review | Admin | P0 | author/admin | planned |
| POST | /admin/roles | Admin | P0 | author/admin | planned |
| POST | /admin/roles/{role_version_id}/publish | Admin | P0 | reviewer/admin | planned |
| PUT | /admin/users/{user_id}/roles | Admin | P0 | admin | planned |
| POST | /admin/project-artifacts/{artifact_id}/review | Admin | P0 | reviewer/admin | planned |
| POST | /attempts/{attempt_id}/hint | Learning | P0 | student | planned |
| GET | /integrations/github/callback | Integrations | P1 | None | planned |
| POST | /webhooks/billing | Operations | P2 | None | planned |
| GET | /shared/{token} | Career | P1 | None | planned |

## Validation and corrections requiring approval

Safe YAML parsing and installed FastAPI OpenAPI Pydantic model validation pass. All 972 internal $ref occurrences resolve; operationIds unique; path placeholders have required path parameters; response maps exist. An isolated openapi-spec-validator 0.7.2 run also passed the complete OpenAPI document. The validator tool environment is outside the project environment; manifests and lockfiles are unchanged. Schema validity does not establish example/behavior conformance, complete per-kind validation or runtime authorization.

- Authentication: global bearer security; callback/share/webhook must retain their distinct public signature/token boundaries. Validate issuer/audience/signature/expiry; derive actor server-side. Route x-actor text is documentation, not enforcement.
- Ownership: object/job/export/download authorization and field projections need executable role matrix and IDOR tests. DTOs must never expose question keys, private tests, encrypted token references or private campus records.
- Validation: generic object fields for lesson bodies, answers, rubrics, preferences, reports and resumes are extension points, not sufficiently specified per-kind DTOs. Freeze limits/enums/allowed keys and source SQL mappings before generating clients.
- Pagination: guide specifies cursor timestamp+UUID and limit 1–100; audit each collection contract for stable sort/filter/next_cursor semantics and test boundary cases.
- Errors/rates: 401/403/404/409/422/429/503 and generic errors are documented; quotas, Retry-After behavior, method-specific statuses and retryability require fixtures. A repeated generic response list is not evidence of actual rate limiting.
- Idempotency: actor+method/path+payload hash with proposed 24h retention, concurrency locking and 409 mismatch. SSE repeats use persisted client_message_id, never replay deltas. Public billing webhook deduplicates provider event separately.
- Versioning: /v1 server prefix; source example.invalid host is a placeholder. Do not move operational health routes or change current API version on import.
- Known gaps: assessment start/hint/submit lifecycle; published coding problem discovery; project detail/milestone/read review results; resume/interview reload; share/request lists; admin graph/role editing/listing; moderation/audit; campus import/versioning; account export/delete status. Full screen gap descriptions remain in PAGE_SPECIFICATIONS.md.
- Jobs: define typed result schemas, ownership, terminal transitions, lease/cancel races and retry behavior; result_ref must not leak storage internals. Streaming citations need validated authorized reference mapping.

Propose separate reviewed OpenAPI patch + DTO fixtures after DEC-003/004/005. Preserve original contracts until approved; no new route is introduced by this review.
