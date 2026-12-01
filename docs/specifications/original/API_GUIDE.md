# LockIn | API contract implementation guide
Draft v1.0 • `openapi.yaml` is the machine-readable source of truth for the proposed public interface.

## Protocol
HTTPS only; base `/v1`; JWT bearer from managed auth. Verify issuer, audience, expiry and signature; derive actor internally; never accept user_id as authority. Public share, OAuth callback and billing webhook have separate token/signature boundaries. UUID path parameters and UTC RFC3339 timestamps; cursor pagination stable sort by timestamp + UUID. `limit` 1–100. Mutations require Idempotency-Key scoped to actor + method/path; compare normalized payload hash, return same result for same request, 409 for different payload, concurrent request serialized; store 24h (proposed). Do not replay SSE tokens; repeated mentor client_message_id returns existing persisted response or status. Use 401 for invalid identity, 403 for role violation, 404 for inaccessible object, 409 stale state, 422 validation, 429 quota (Retry-After), 503 provider outage. No raw exception details. For async jobs return 202 + ID; poll job/status with backoff; cancelled/failed jobs show retry action. Access control on every object and signed URL.

## Streaming contract
POST /mentor/conversations/{id}/stream with Authorization and idempotency key via fetch (not browser EventSource for POST). SSE events: `meta` (request_id, message_id); `delta` (text); `citation` (version_id, section, source_url); `done` (message_id, usage); `error` (code, retryable). JSON per data line, blank line delimiter. Heartbeat comments every 15s (proposed), bounded generation time 60s, abort on disconnect where supported. Final stored message has server-validated citations only. If interrupted, fetch messages; no duplicate final record. Escape/render markdown safely, never execute model output. Model tools read approved context only; plan proposals require explicit confirm API.

## Judge contract
custom uses provided stdin and no evidence; sample only public tests; submit uses all authorized tests. Language allowlist is deployment feature flag (initial Python + one other if safety gate passes). Do not disclose hidden inputs, outputs, expected values, exact case details or raw runner errors. Apply source size/time/memory/output/rate limits; queue backpressure and cancel. Worker receives job ID, source blob reference, immutable test version and limits; sends signed authenticated callback or broker result; server verifies job ownership, attempt/version and terminal transition. Only server-scored independent submissions can emit mastery evidence. Hidden test access is limited to scorer/broker.

## Contract examples (illustrative)
`POST /attempts` body: {"version_id":"00000000-0000-4000-8000-000000000001","mode":"independent","answer":{"choice":"B"}}. Response: {"id":"00000000-0000-4000-8000-000000000002","version_id":"00000000-0000-4000-8000-000000000001","state":"graded","score":1,"independent":true}. Server verifies independence; client mode alone is insufficient.

`GET /mastery` response: {"items":[{"skill_id":"00000000-0000-4000-8000-000000000003","probability":null,"evidence_count":0,"distinct_items":0,"status":"unknown","model_version":"bkt-1"}],"next_cursor":null}.

`POST /plans` body: {"horizon_days":7,"reason":"exam_week"}. Response 202: {"job_id":"00000000-0000-4000-8000-000000000004","state":"queued"}. Poll /jobs/{job_id}; result_url points to candidate plan. Confirm with expected prior plan ID; if input changed, 409 and regenerate.

`409` example: {"code":"PLAN_STALE","message":"Availability changed. Generate a new preview.","request_id":"req-123"}.

## Endpoint inventory
| Method | Route | Purpose | Phase | Actor |
|---|---|---|---|---|
| GET | `/profile` | Read own profile | P0 | student |
| PATCH | `/profile` | Update own profile | P0 | student |
| POST | `/consents` | Record grant/revoke | P0 | student |
| POST | `/account/export` | Request own data export | P0 | student |
| DELETE | `/account` | Request deletion and revoke access | P0 | student |
| GET | `/roles` | List published career tracks | P0 | student |
| POST | `/career/explorations` | Score exploration with explainable recommendations | P0 | student |
| PUT | `/career/enrollment` | Select initial role (switch via preview later) | P0 | student |
| GET | `/roles/{role_version_id}/roadmap` | Four-year milestones | P0 | student |
| GET | `/skills/graph` | Read published dependency graph | P0 | student |
| GET | `/lessons` | Browse published lessons | P0 | student |
| GET | `/content/{version_id}` | Read public content only | P0 | student |
| POST | `/lesson-progress` | Record completion without mastery credit | P0 | student |
| GET | `/videos` | Reviewed videos with captions | P1 | student |
| GET | `/visualizers` | List interactive visualizer configurations | P0 | student |
| GET | `/assessments` | List available question stems only | P0 | student |
| POST | `/attempts` | Submit assessment; server scores | P0 | student |
| GET | `/attempts/{attempt_id}` | Read own scored attempt | P0 | student |
| POST | `/runs` | Enqueue code run; submit may emit evidence | P0 | student |
| GET | `/runs/{run_id}` | Get owned run status and sanitized result | P0 | student |
| DELETE | `/runs/{run_id}` | Cancel queued or running job | P0 | student |
| GET | `/mastery` | Read mastery estimates and uncertainty | P0 | student |
| GET | `/reviews` | Get due revision queue | P0 | student |
| PATCH | `/reviews/{skill_id}` | Reschedule due review; no mastery change | P0 | student |
| GET | `/reports` | Read weekly reports | P0 | student |
| GET | `/career/readiness/{role_version_id}` | Compute role readiness and evidence coverage | P0 | student |
| GET | `/availability` | Read weekly availability | P0 | student |
| PUT | `/availability` | Replace availability with optimistic check | P0 | student |
| GET | `/commitments` | Read fixed commitments | P0 | student |
| POST | `/commitments` | Add class, exam or rest block | P0 | student |
| DELETE | `/commitments/{commitment_id}` | Remove own commitment | P0 | student |
| GET | `/plans/current` | Read active plan | P0 | student |
| POST | `/plans` | Queue candidate plan generation | P0 | student |
| GET | `/plans/{plan_id}` | Read candidate or historical plan | P0 | student |
| POST | `/plans/{plan_id}/confirm` | Activate plan with compare-and-swap | P0 | student |
| PATCH | `/tasks/{task_id}` | Record task status without awarding mastery | P0 | student |
| GET | `/mentor/conversations` | List private conversations | P0 | student |
| POST | `/mentor/conversations` | Create conversation | P0 | student |
| GET | `/mentor/conversations/{conversation_id}/messages` | Read thread | P0 | student |
| POST | `/mentor/conversations/{conversation_id}/stream` | Stream grounded response | P0 | student |
| DELETE | `/mentor/conversations/{conversation_id}` | Delete thread | P0 | student |
| POST | `/mentor/voice/session` | Mint short-lived voice session credential | P1 | student |
| GET | `/papers` | Curated licensed paper catalog | P0 | student |
| GET | `/papers/{version_id}` | Read paper metadata and approved excerpts | P0 | student |
| GET | `/projects/recommended` | Rank feasible project templates | P0 | student |
| POST | `/projects` | Enroll in a project | P0 | student |
| GET | `/projects` | List own projects | P0 | student |
| POST | `/projects/{project_id}/artifacts` | Submit owned artifact for review | P0 | student |
| POST | `/uploads` | Presign restricted upload | P0 | student |
| POST | `/career/switch/preview` | Preview transferable mastery and new gaps | P1 | student |
| POST | `/career/switch/confirm` | Confirm stored preview and replan | P1 | student |
| POST | `/integrations/github/connect` | Start OAuth with state and PKCE | P1 | student |
| GET | `/integrations/github/repos` | List opted-in accessible repos | P1 | student |
| PUT | `/integrations/github/repos` | Select repositories | P1 | student |
| DELETE | `/integrations/github` | Revoke tokens and unlink | P1 | student |
| POST | `/interviews` | Start mock interview | P1 | student |
| POST | `/interviews/{interview_id}/answers` | Evaluate answer against rubric | P1 | student |
| DELETE | `/interviews/{interview_id}` | Delete transcript | P1 | student |
| GET | `/opportunities` | Browse current opportunities | P1 | student |
| PUT | `/opportunities/{opportunity_id}/saved` | Bookmark opportunity | P1 | student |
| DELETE | `/opportunities/{opportunity_id}/saved` | Remove bookmark | P1 | student |
| GET | `/portfolio` | List own portfolio | P1 | student |
| POST | `/portfolio` | Create evidence-linked item | P1 | student |
| POST | `/portfolio/{artifact_id}/share` | Create revocable expiring share | P1 | student |
| DELETE | `/portfolio/shares/{share_id}` | Revoke share | P1 | student |
| POST | `/resumes` | Create editable factual resume | P1 | student |
| PATCH | `/resumes/{resume_id}` | Update selected facts and profile fields | P1 | student |
| POST | `/resumes/{resume_id}/export` | Render owned PDF export | P1 | student |
| PUT | `/peers/profile` | Opt in/out and edit matching profile | P1 | student |
| GET | `/peers/matches` | Find opted-in peers; exclude blocks | P1 | student |
| POST | `/peers/requests` | Send connection request | P1 | student |
| PATCH | `/peers/requests/{request_id}` | Accept, decline, or cancel according to actor | P1 | student |
| PUT | `/peers/{user_id}/block` | Block peer | P1 | student |
| POST | `/peers/{user_id}/report` | Report peer | P1 | student |
| GET | `/curriculum/subjects` | List own mapped subjects | P0 | student |
| POST | `/curriculum/subjects` | Create manual mapping | P0 | student |
| GET | `/campus/{institution_id}/aggregate` | Authorized cohort aggregate; suppress small cells | P2 | campus |
| POST | `/admin/content` | Create draft content | P0 | author/admin |
| PATCH | `/admin/content/{version_id}` | Edit draft only | P0 | author/admin |
| POST | `/admin/content/{version_id}/review` | Independent review | P0 | reviewer/admin |
| POST | `/admin/content/{version_id}/publish` | Publish approved immutable version | P0 | reviewer/admin |
| POST | `/admin/content/{version_id}/rollback` | Republish reviewed prior version atomically | P0 | reviewer/admin |
| PUT | `/admin/questions/{version_id}/key` | Set private scoring key for draft | P0 | author/admin |
| PUT | `/admin/problems/{version_id}/cases` | Set private/public cases for draft | P0 | author/admin |
| POST | `/admin/graphs` | Create graph draft and reject cycles | P0 | author/admin |
| POST | `/admin/graphs/{graph_id}/publish` | Publish reviewed acyclic graph | P0 | reviewer/admin |
| GET | `/notifications` | Read own reminders | P1 | student |
| PUT | `/notifications/settings` | Set opt-in and quiet hours | P1 | student |
| PATCH | `/notifications/{notification_id}/read` | Mark reminder read | P1 | student |
| GET | `/jobs/{job_id}` | Read owned job status | P0 | student |
| GET | `/billing/subscription` | Read entitlement | P2 | student |
| POST | `/billing/checkout` | Create provider checkout | P2 | student |
| POST | `/billing/cancel` | Request cancellation | P2 | student |
| GET | `/admin/content` | List own drafts or authorized review queue | P0 | author/reviewer/admin |
| POST | `/admin/content/{version_id}/submit-review` | Submit complete draft to review | P0 | author/admin |
| POST | `/admin/roles` | Create draft role version with milestone requirements | P0 | author/admin |
| POST | `/admin/roles/{role_version_id}/publish` | Approve reviewed role version | P0 | reviewer/admin |
| PUT | `/admin/users/{user_id}/roles` | Grant or revoke authorized application role | P0 | admin |
| POST | `/admin/project-artifacts/{artifact_id}/review` | Review artifact rubric and emit eligible evidence | P0 | reviewer/admin |
| POST | `/attempts/{attempt_id}/hint` | Unlock reviewed hint only before grading; mark attempt assisted | P0 | student |

Additional public routes: GET /integrations/github/callback (P1, signed state + PKCE); GET /shared/{token} (P1, hash/expiry/revoke); POST /webhooks/billing (P2, provider signature + deduplication). OAuth/checkout vendor choice still pending. `object` DTO fields (lesson payload, answer, rubric, preferences, report breakdown, resume) are extension points: freeze per-kind JSON Schemas and contract fixtures before implementation. Explicit role matrix and route/field-level validation must be implemented and tested. No internal worker API exposed. Freeze an assessment-start/hint/submit lifecycle before enabling interactive hints (current attempt contract is submit-oriented). Actual API implementation, generated client, full contract validator, provider SDK compatibility and runtime security testing are pending.
