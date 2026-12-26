# Task 005.8B — Portfolio and Resume Engine Proposal

Status: **`P1`–`P9` AND FINAL `P10` APPROVED AND IMPLEMENTED (`5` active shares/artifact, `60s`–`30d` TTL, `128 KiB` `ResumeBody`, per-section limits, eight `SyntheticEvent` outbox types, `BATCHES["learning"]`; `200`/`50`/`20` global retention caps remain rejected).**
Original proposal text preserved verbatim below. See [architecture](../architecture/portfolio-resume.md), [ResumeBody schema v1](../architecture/resume-body-schema-v1.md) and [verification report](task-005.8B-report.md).
26 December 2026 (Asia/Calcutta). Branch: `feature/portfolio-resume`.
Baseline commit: `2e488d7b` (Merge PR #46; Task `005.8A` `696175b2` and Task `005.8A.1` `81e0728c` are in branch ancestry).

No migration, model, service, registry edit, dependency or test file was modified. Only this proposal checkpoint was created.

## 1. Why implementation stopped

Task `005.8B` sections 3, 8, 10, 17, 18 and 23 require stopping when genuinely new material persistence, lifecycle, publication or mathematical contracts are required. [API_GUIDE.md](../specifications/original/API_GUIDE.md) (line 126) also explicitly requires freezing `object` DTO JSON Schemas (including `resume`) before implementation. Preflight inspection of all 17 original specifications and the merged codebase confirmed six blocking gaps:

1. **Source `0019` schema cannot enforce ownership, provenance, immutability, versioning or consent semantics.**
   [schema.sql](../specifications/original/schema.sql) lines 551–579 define:
   - `portfolio_artifacts` with `ON DELETE CASCADE` / `SET NULL`, no timestamps, no `revision` CAS, no `command_id`/`command_fingerprint`, no `project_enrollment_id`, no version/content pins, no server-enforced coupling between `provenance` and linked sources, and no distinction between `publication_intent` and effective consent-gated visibility.
   - `share_links` with `ON DELETE CASCADE`, no `user_id`, no `created_at`, no hash-format CHECK, no TTL ceiling, no `command_id`, and no `public_portfolio` consent binding.
   - `resume_drafts` with only four columns (`id`, `user_id`, `body jsonb`, `updated_at`) — no lineage/versioning, no immutable snapshot state, no target role/graph/model context, no template/algorithm version, no `revision` CAS, and no `command_id`.
   - Parent tables `evidence_events` (`0013`) and `project_artifacts` (`0018`) lack `UNIQUE (id, user_id)`, so same-owner enforcement must run inside `SECURITY INVOKER` triggers in `0019` without modifying `0013` or `0018`.
2. **Domain ownership conflict between existing registry and task wording.**
   [domain-ownership.md](../../database/schemas/domain-ownership.md) assigns `portfolio_artifacts` and `share_links` to **`projects`** and `resume_drafts` to **`career`**, while Task `005.8B` §4 refers to a **`Portfolio`** domain owner.
3. **No typed `ResumeBody` JSON schema or profile fact fields exist.**
   [openapi.yaml](../specifications/original/openapi.yaml) leaves `ResumeInput.profile_fields` and `Resume.body` as untyped `{type: object}`. `lockin.profiles` (`0004`) stores only `display_name`, `timezone`, `locale`, `education_year` (`1..4`), `adult_confirmed`, `preferences='{}'` and `availability_revision` — no email, phone, institution name, GPA, employment history, certifications or awards.
4. **Mutable draft vs immutable historical resume snapshots conflict.**
   `openapi.yaml` (`PATCH /resumes/{resume_id}`) edits a resume in place, whereas Task `005.8B` §8 requires immutable historical resume snapshots that are never silently rewritten when underlying project or mastery records change.
5. **No deterministic career-tailoring formula or ordering exists.**
   [AI_ML_ARCHITECTURE.md](../specifications/original/AI_ML_ARCHITECTURE.md) §6 states only: *"Resume: use only approved facts and provenance, let student edit, no invented accomplishments."* No weights, ranking criteria or tie-breakers exist.
6. **No resource limits, share TTL rules or outbox event types exist for `0019`.**
   Artifact count, resume version count, section counts, payload byte limits, text lengths, active share-link cap/TTL, and event registrations (`operations/contracts.py`) are unspecified.

## 2. Verified preflight baseline

All expected counts matched verbatim on clean branch `feature/portfolio-resume` at `2e488d7b`:

| Item | Verified baseline |
| --- | --- |
| Registered domain models / DB tables | `45` models / `46` tables including `alembic_version` |
| Linear Alembic migrations / head | `18` (`0001`–`0018`) / single head `0018` |
| `0001`–`0018` SHA-256 | Raw `48a9d0a641c9c785984c4a885431385ed9bb5ed6201d8df554feecc949293bcd` / LF `c8ff785fcf7fbb6eb58394b7ea8d3fbcdc291d9ea07ecc0e291cc95acab982a0` |
| Unit & engineering tests collected | `1,159` (`PYTHONPATH=.`, `0` errors) |
| PostgreSQL integration tests collected | `391` (`1,550` total identities) |
| Deterministic integration batches | `4` (`intelligence=59`, `learning=102`, `platform=153`, `planning=77`) |
| Original specifications | `17` (`61` tables, `103` operations, `110` schemas, `116` trace rows) |
| Requirements | `30` FR / `9` NFR / `116` traceability rows |
| `scripts.verify_specifications` | Passed (`696` local links, `0` credential pattern hits) |

Note: both `696175b2` (Task `005.8A`, incl. J9 submission limits `10`/`100`, 5 outbox events, global cap of `64` rejected) and `81e0728c` (Task `005.8A.1`, batched Git history scanner) are confirmed in `HEAD` ancestry.

## 3. Source requirements reconciliation

| Requirement / source | Priority & scope | Current state |
| --- | --- | --- |
| `FR-27` (`portfolio_artifacts`, `share_links`) | P1; private by default, user-controlled share/revoke, source-linked achievements, self-reported labeling | Not implemented (`public_portfolio` consent purpose exists inactive in `0005` `consent/policy.py`) |
| `FR-23` (`resume_drafts`, `portfolio_artifacts`) | P1; generate from approved profile/project evidence, editable draft, no invented claims, export PDF | Not implemented (PDF export library/worker excluded in `005.8B`) |
| `FR-20` (GitHub integration, `0020`) | P1; OAuth/selected repos/revoke/metadata | Deferred to `0020`; no tables, OAuth or API calls in `005.8B` |
| `FR-13` / `FR-19` | `evidence_events` (`0013`) and `career_readiness` (`005.7D`) | Unchanged; portfolio/resume never emit evidence or alter readiness |
| `NFR-01/03/04/06/08` | Least privilege, zero `PUBLIC`/`lockin_app` grants, no-policy RLS, `SECURITY INVOKER`, `NO ACTION` FKs, bounded idempotency/outbox | Preserved in `0019` |

## 4. Narrow decisions requested (`P1`–`P10`)

### P1. Migration `0019_portfolio_resume` domain ownership & package placement

Create strictly **three** source-assigned tables (`portfolio_artifacts`, `share_links`, `resume_drafts`) -> **`48` registered models**, **`49` tables including `alembic_version`**, **`19` linear migrations**, single head `0019` (`down_revision = "0018"`). Preserve `0001`–`0018` byte-for-byte.

- **Option A (Recommended):** preserve existing `domain-ownership.{md,json,csv}` assignments — `portfolio_artifacts` and `share_links` owned by **`projects`** (new `projects/portfolio_models.py`, `portfolio_contracts.py`, `portfolio_service.py`), `resume_drafts` owned by **`career`** (new `career/resume_models.py`, `resume_contracts.py`, `resume_service.py`, pure `career/resume_builder.py`), composed in `application/workflows/portfolio_resume.py`. Zero registry ownership churn and preserves the acyclic dependency graph.
- **Option B:** introduce a new `lockin_api.portfolio` package owning all three tables and update `domain-ownership.{md,json,csv}` and `domain-migration-plan.json`.

### P2. `lockin.portfolio_artifacts` schema extensions & server-derived provenance

| Column | Proposed contract |
| --- | --- |
| `id` | UUID PK, `gen_random_uuid()` |
| `user_id` | UUID NOT NULL FK `app_users(id) ON DELETE NO ACTION` |
| `title` | TEXT NOT NULL (`1..200` nonblank, no NUL) |
| `description` | TEXT NOT NULL (`1..2000` nonblank, no NUL) |
| `evidence_id` | UUID NULL FK `evidence_events(id) ON DELETE NO ACTION` (trigger enforces same `user_id`) |
| `project_artifact_id` | UUID NULL FK `project_artifacts(id) ON DELETE NO ACTION` (trigger enforces same `user_id` and matches `project_enrollment_id` if both set) |
| `project_enrollment_id` | UUID NULL FK `project_enrollments(id) ON DELETE NO ACTION` (trigger enforces same `user_id`) |
| `pinned_content_version_id` | UUID NULL FK `content_versions(id) ON DELETE NO ACTION` (populated & verified from linked project enrollment/artifact) |
| `pinned_content_fingerprint` | TEXT NULL `^[0-9a-f]{64}$` (matched from linked project or evidence row) |
| `provenance` | TEXT NOT NULL `IN ('self_reported','reviewed','assessed')` (server-derived; never client-trusted) |
| `verification_basis` | TEXT NOT NULL `IN ('self_reported_only','project_enrollment_unverified','synthetic_rubric_approved','synthetic_rubric_pending_or_rejected','accepted_quiz_evidence')` (prevents equating synthetic rubric review with real-world independent verification) |
| `visibility` | TEXT NOT NULL DEFAULT `'private'` `IN ('private','shared')` |
| `publication_intent` | TEXT NOT NULL DEFAULT `'private'` `IN ('private','share_requested')` |
| `state` | TEXT NOT NULL DEFAULT `'active'` `IN ('active','archived')` (per `P3`) |
| `revision` | BIGINT NOT NULL DEFAULT `1` (`>= 1` CAS) |
| `command_id` / `command_fingerprint` | UUID / `^[0-9a-f]{64}$`, `UNIQUE (user_id, command_id)` |
| `created_at` / `updated_at` / `archived_at` | `TIMESTAMPTZ` database-assigned via `clock_timestamp()` |

Unique composite `uq_portfolio_artifacts_id_user (id, user_id)` for composite FK from `share_links`. Indexes: `(user_id, created_at, id)`, `(evidence_id)`, `(project_artifact_id)`, `(project_enrollment_id)`, `(pinned_content_version_id)`.

- **Option A (Recommended):** derive `provenance` strictly server-side: `assessed` only when `evidence_id IS NOT NULL`; `reviewed` only when `evidence_id IS NULL` and `project_artifact_id` has `review_state = 'approved'` (always paired with `verification_basis = 'synthetic_rubric_approved'`, explicitly not independent real-world verification); otherwise `self_reported` (including standalone descriptions, incomplete `project_enrollment_id` showcases, or unapproved `project_artifact_id` rows). Never auto-create portfolio artifacts when projects finish.
- **Option B:** forbid linking `project_enrollment_id` without a `project_artifact_id`.

### P3. `portfolio_artifacts` lifecycle & mutability

- **Option A (Recommended):** `active -> archived` (terminal immutable; no `DELETE`/`TRUNCATE`). While `active`, student may update `title`, `description`, `visibility` and `publication_intent` via `revision` CAS; source pointers (`evidence_id`, `project_artifact_id`, `project_enrollment_id`, `pinned_content_*`), `provenance` and `verification_basis` remain immutable after creation.
- **Option B:** no `state` column; editable indefinitely without archival.
- **Option C:** immutable rows only (every edit creates a new row).

### P4. `lockin.share_links` schema & capability contract

Proposed columns: `id` (UUID PK), `artifact_id` (UUID NOT NULL), `user_id` (UUID NOT NULL, composite FK `(artifact_id, user_id) -> portfolio_artifacts(id, user_id) ON DELETE NO ACTION`), `token_hash` (TEXT NOT NULL UNIQUE `^[0-9a-f]{64}$`, SHA-256 hex of high-entropy random token; plaintext never stored), `expires_at` (`TIMESTAMPTZ NOT NULL > created_at`), `revoked_at` (`TIMESTAMPTZ NULL >= created_at`), `created_at` (`TIMESTAMPTZ NOT NULL clock_timestamp()`), `command_id` / `command_fingerprint` (`UNIQUE (user_id, command_id)`). Indexes: `(artifact_id, created_at, id)`, `(user_id)`, `(expires_at)`. No `DELETE`/`TRUNCATE`.

- **Option A (Recommended):** implement `share_links` persistence and **internal** create/revoke/evaluate-capability primitives (no public `/shared/{token}` route!). Creating or evaluating an effective share capability requires **both** `publication_intent = 'share_requested'` AND active `public_portfolio` synthetic consent (`DISABLED_CATALOGUE` in production always denies!). Fails closed on expiry, revocation, account suspension, archived artifact, `visibility = 'private'`, or missing/withdrawn consent.
- **Option B:** create the `share_links` table schema only; defer share service primitives until public sharing design is approved.

### P5. Portfolio visibility & `public_portfolio` consent semantics

Confirm explicit five-way separation:
1. Private portfolio content (`visibility = 'private'`, `publication_intent = 'private'`).
2. Student publication intent (`publication_intent = 'share_requested'`).
3. Consent availability (`public_portfolio` via `consent.service`, synthetic catalogue only; production stays disabled).
4. Effective publication eligibility (computed read-time only, never stored as a cached boolean: `state == 'active' AND visibility == 'shared' AND publication_intent == 'share_requested' AND account.status == 'active' AND consent_effective('public_portfolio')`).
5. Actual public publication (always `False` / `"disabled_in_milestone"` in `005.8B`).

Granting consent alone never publishes or changes `visibility`; setting `share_requested` alone never overrides missing/withdrawn consent; revoking consent immediately flips effective eligibility to `False`.

### P6. `lockin.resume_drafts` schema, versioning & immutable snapshots

| Column | Proposed contract |
| --- | --- |
| `id` | UUID PK, `gen_random_uuid()` |
| `user_id` | UUID NOT NULL FK `app_users(id) ON DELETE NO ACTION` |
| `lineage_id` | UUID NOT NULL FK `resume_drafts(id) ON DELETE NO ACTION` (`version = 1` iff `lineage_id = id`) |
| `version` | INTEGER NOT NULL `>= 1`, `UNIQUE (lineage_id, version)` |
| `state` | TEXT NOT NULL `IN ('draft','finalized')` |
| `title` | TEXT NOT NULL (`1..200` nonblank, no NUL) |
| `role_version_id` | UUID NULL FK `role_versions(id) ON DELETE NO ACTION` |
| `graph_version_id` | UUID NULL FK `graph_versions(id) ON DELETE NO ACTION` (paired with `role_version_id` if present) |
| `model_id` | UUID NULL FK `model_versions(id) ON DELETE NO ACTION` |
| `template_id` | TEXT NOT NULL (`'structured-factual-v1'`, bounded slug) |
| `algorithm_version` | TEXT NOT NULL (`'resume-generate-factual-v1'`, bounded slug) |
| `body` | JSONB NOT NULL (strict schema-1 per `P7`, `<= 131072` bytes) |
| `body_fingerprint` | TEXT NOT NULL `^[0-9a-f]{64}$` (canonical SHA-256 of `body`) |
| `revision` | BIGINT NOT NULL DEFAULT `1` (`>= 1` CAS) |
| `command_id` / `command_fingerprint` | UUID / `^[0-9a-f]{64}$`, `UNIQUE (user_id, command_id)` |
| `created_at` / `updated_at` / `finalized_at` | `TIMESTAMPTZ` database-assigned via `clock_timestamp()` |

- **Option A (Recommended):** `draft` rows are editable via `revision` CAS (supporting `PATCH /resumes/{resume_id}` semantics); `draft -> finalized` permanently freezes the snapshot (`DELETE`/`TRUNCATE` blocked). Subsequent edits or re-targeting a new career after a switch create `version + 1` on the same `lineage_id` (or a new lineage). Historical snapshots are never silently rewritten when projects or mastery change.
- **Option B:** strictly immutable append-only versions on every generate/edit (no mutable `'draft'` state).
- **Option C:** single mutable row only (matches bare `openapi.yaml`; loses immutable historical snapshots).

### P7. Frozen typed `ResumeBody` JSON schema (`schema_version = 1`)

Strict Pydantic/DB-bounded JSON object (`extra="forbid"`):
- `schema_version: 1`, `template_id: "structured-factual-v1"`, `algorithm_version: "resume-generate-factual-v1"`
- `header`: `display_name` (from `profiles`), `education_year` (`1..4 | null` from `profiles`), `contact_fields` (optional student-entered plain-text map, never invented)
- `target_context`: `career_enrollment_id | null`, `role_version_id | null`, `role_title | null`, `graph_version_id | null`, `model_id | null`, `model_version | null`
- `education` (`0..16`), `experience` (`0..32`), `certifications` (`0..32`), `awards` (`0..32`), `achievements` (`0..64`): explicit **student-entered** entries tagged `provenance: "self_reported"` (optional `portfolio_artifact_id` for linked achievements). Zero fabricated jobs, internships, GPA, impact metrics, users, revenue or GitHub stars.
- `skills` (`0..256`): canonical skill IDs with strict `evidence_status` (`observed_meets_target`, `observed_below_target`, `pending_reconstruction`, `unknown`, `excluded_only`, `project_associated_only`, `learning_resource_only`), `source_ids`, `is_required`, `independent_evidence_count`. **No** proficiency labels (`beginner`/`intermediate`/`advanced`/`expert`), **no** exposed `P(L0)` priors, **no** claiming a roadmap skill is possessed.
- `projects` (`0..64`): pinned `enrollment_id`, optional `portfolio_artifact_id`, `content_version_id`, `title`, `milestone_counts`, `project_state`, `rubric_review_basis`, `associated_skill_ids`, `student_summary`, `external_url` tagged `"unverified_external_reference"`, `object_key` tagged `"placeholder_metadata_only"`.
- `unavailable_capabilities`: `["pdf_export", "docx_export", "github_integration", "ats_score", "employability_score", "hiring_probability", "proficiency_labels", "public_portfolio_hosting"]`.

### P8. Deterministic career-tailoring ordering (`resume-generate-factual-v1`)

- **Option A (Recommended — lexicographic baseline, zero magic weights or ATS scores):**
  - **Skills:** (1) role tier (`mandatory=0`, `selected_optional=1`, `non_role=2`), (2) evidence tier (`observed_meets_target=0`, `observed_below_target=1`, `pending_reconstruction=2`, `unknown`/`excluded_only=3`, `project_associated_only=4`, `learning_resource_only=5`), (3) `role_requirements.weight` descending (`0` for non-role), (4) canonical `skill_id` UUID bytes ascending. Missing role skills are never silently added as possessed.
  - **Projects:** (1) overlapping `mandatory` role skill count descending, (2) overlapping `selected_optional` role skill count descending, (3) state/review tier (`completed_approved=0`, `active_approved=1`, `active_submitted=2`, `active_no_submissions=3`, `cancelled=4`), (4) canonical `enrollment_id` UUID bytes ascending.
- **Option B:** composite weighted relevance formula (requires explicit approved weights).
- **Option C:** canonical UUID/chronological ordering only.

### P9. Export, GitHub, readiness & mastery boundaries (confirmation)

- **Export (`FR-23`):** internal structured JSON export projection (`resume-export-json-v1`) only; no PDF/DOCX dependency, no headless browser, no rendering `Job`, no object storage. Mark `pdf_export`/`docx_export` unavailable.
- **GitHub (`FR-20`, `0020`):** deferred completely; no GitHub tables, OAuth, API calls, webhooks or fake stats.
- **Mastery (`0013`) & Readiness (`005.7D`):** zero writes, zero evidence admission, zero readiness formula changes; overall readiness remains unavailable.

### P10. Proposed resource limits, outbox event types & batch placement

All existing approved limits remain unchanged. Proposed new `0019` bounds:

| Limit / item | Proposed value |
| --- | --- |
| `portfolio_artifacts` per student | Max `200` retained rows (checked under student lock) |
| Active (unrevoked, unexpired) `share_links` per artifact | Max `5`; TTL `60s` to `30 days` |
| `resume_drafts` per student / per lineage | Max `50` retained rows / max `20` versions per lineage |
| `ResumeBody` JSONB ceiling | Max `131072` bytes (`128 KiB`) |
| Section caps | `education<=16`, `experience<=32`, `certifications<=32`, `awards<=32`, `skills<=256`, `projects<=64`, `achievements<=64` |
| Text lengths | `title<=200`, `description<=2000`, `student_summary<=2000`, `contact_fields` `<=16` entries (value `<=200`) |
| Pagination & timeouts | `limit` `1..100` (default `20`), tuple cursors `(created_at, id)` / `(updated_at, id)`; `lock_timeout<=1000ms`, `statement_timeout<=3000ms` |
| Outbox event types (`SyntheticEvent`, schema `1`, zero PII/body/URL/token) | `portfolio.artifact.created` (`succeeded`), `portfolio.artifact.updated` (`succeeded`), `portfolio.artifact.archived` (`succeeded`), `portfolio.share.created` (`succeeded`, if `P4` Option A), `portfolio.share.revoked` (`cancelled`, if `P4` Option A), `resume.draft.created` (`succeeded`), `resume.draft.updated` (`succeeded`), `resume.draft.finalized` (`succeeded`, if `P6` Option A) |
| Integration batch | Add `test_portfolio_resume_integration.py` to `BATCHES["learning"]` (keeps CI matrix, `test_integration_batches.py` and `test_planning_foundation.py` untouched) |

## 5. Planned implementation & test scope after approval

Once `P1`–`P10` are approved:
- Migration `0019_portfolio_resume` (`down_revision = "0018"`, strictly `portfolio_artifacts`, `share_links`, `resume_drafts`, `NO ACTION` FKs, `SECURITY INVOKER` guards, no-policy RLS, zero `PUBLIC`/`lockin_app` grants; `0001`–`0018` untouched).
- Domain modules per `P1`, pure `resume_builder.py` (no ORM/DB/I/O/LLM), and `application/workflows/portfolio_resume.py` (caller-owned `READ COMMITTED`, canonical lock order, permanent `command_id` replay vs 24h `idempotency_keys`, atomic outbox events).
- Documentation: `docs/architecture/portfolio-resume.md`, `docs/engineering/task-005.8B-report.md`, and updates to registries, decision register, breakdown, traceability and `docs/README.md`.
- Tests: unit, engineering foundation, and isolated PostgreSQL integration tests covering all 20 synthetic journeys (Section 19), concurrency races (Section 16), performance measurements (Section 20), migration downgrade/re-upgrade (`0019 -> 0018 -> 0019`), and preservation of all `1,159` unit/engineering and `391` integration identities (`1,550` baseline).
