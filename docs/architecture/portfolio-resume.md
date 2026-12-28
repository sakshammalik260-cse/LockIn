# Portfolio and resume engine

Task `005.8B` implements the approved internal foundation for `FR-23` (resume
builder) and `FR-27` (personal engineering portfolio) in `0019_portfolio_resume`
(`down_revision = "0018"`), under **`P1`–`P9`** approval with conditions and selective
**`P10`** approval. See the [proposal](../engineering/task-005.8B-proposal.md),
frozen [ResumeBody schema v1](resume-body-schema-v1.md), and
[verification report](../engineering/task-005.8B-report.md).

The original 005.8B scope excludes public endpoints, frontend screens, public portfolio hosting, PDF/DOCX export,
GitHub integration, external AI/LLM providers, mastery evidence admission, readiness
formula changes, production authentication or runtime grants are activated.

## 1. Domain ownership and persistence (`0019_portfolio_resume`)

Strictly three source-assigned tables (`48` registered domain models, `49` database
tables including `alembic_version`; zero new `portfolio` persistence domain):

- **`projects`-owned** (`projects/portfolio_models.py`, `portfolio_contracts.py`,
  `portfolio_service.py`):
  - `lockin.portfolio_artifacts`: `id`, `user_id`, `title`, `description`, disjoint
    optional source pointers (`evidence_id` OR `project_artifact_id` /
    `project_enrollment_id`), `pinned_content_version_id`, `pinned_content_fingerprint`,
    server-derived `provenance` & `verification_basis`, `visibility`,
    `publication_intent`, `state` (`active | archived`), `revision` CAS, permanent
    `(user_id, command_id)` + `command_fingerprint`, database-assigned timestamps.
  - `lockin.share_links`: `id`, composite FK `(artifact_id, user_id)`, unique
    SHA-256 `token_hash` (plaintext never persisted), exact consent binding
    (`consent_event_id`, `consent_revision`, `consent_policy_version`), `expires_at`,
    `revoked_at`, `created_at`, permanent `(user_id, command_id)` +
    `command_fingerprint`.
- **`career`-owned** (`career/resume_models.py`, `resume_contracts.py`,
  `resume_builder.py`, `resume_service.py`):
  - `lockin.resume_drafts`: `id`, `user_id`, `lineage_id`, `version`, `state`
    (`draft | finalized`), `title`, optional paired `(role_version_id, graph_version_id)`,
    optional `model_id`, `template_id = 'structured-factual-v1'`,
    `algorithm_version = 'resume-generate-factual-v1'`, frozen schema-1 `body` JSONB
    (`<= 131072` UTF-8 canonical bytes via `lockin.mastery_canonical`),
    `body_fingerprint`, `revision` CAS, permanent `(user_id, command_id)` +
    `command_fingerprint`, timestamps.
- **Database fences**: all `14` FKs `ON DELETE NO ACTION`; `SECURITY INVOKER` guards
  with fixed `search_path = pg_catalog, lockin`; `DELETE`/`TRUNCATE` blocked on all
  three tables; RLS enabled with zero policies (`relforcerowsecurity = false`); zero
  `PUBLIC`/`lockin_app` grants.

## 2. Server-derived provenance, lifecycle and five-way visibility

- **Provenance (`P3`)**: derived strictly server-side from actual source rows:
  - `evidence_id` (same `user_id`) -> `assessed` / `accepted_quiz_evidence`.
  - `project_artifact_id` (`review_state = 'approved'`) -> `reviewed` /
    `synthetic_rubric_approved` (never equated to independent external verification).
  - `project_artifact_id` (`pending`/`rejected`) -> `self_reported` /
    `synthetic_rubric_pending_or_rejected`.
  - `project_enrollment_id` only -> `self_reported` / `project_enrollment_unverified`.
  - Standalone -> `self_reported` / `self_reported_only`.
- **Portfolio lifecycle**: `active -> archived` (terminal immutable). Archiving
  invalidates new sharing and immediately renders existing share links effectively
  ineligible while preserving historical resume snapshots.
- **Five-way visibility (`P5`)**: separates (1) private portfolio content,
  (2) explicit `publication_intent = 'share_requested'`, (3) `public_portfolio`
  consent availability (`DISABLED_CATALOGUE` in production), (4) read-time effective
  eligibility checking account status, artifact state/visibility/intent, link
  revocation/expiry, consent effectiveness AND exact `(consent_event_id,
  consent_revision, consent_policy_version)` match (so re-granting consent **never**
  reactivates an older link!), and (5) actual public publication (always `False` /
  `"disabled_in_milestone"`).
- **Share-link replay (`P4`)**: initial creation returns `raw_token` once; exact
  replay returns `raw_token = None, replayed = True, token_recoverable = False` and
  consumes zero extra active slots.

## 3. Resume generation (`resume-generate-factual-v1`) and export (`P6`–`P9`)

- **Versioning**: `draft -> finalized` (finalized immutable; edits/re-targeting
  create `version + 1` in the same lineage under `app_users` lock). Historical
  snapshots survive career switching, project retirement and evidence updates.
- **Lexicographic tailoring (`P8`)** (no aggregate weights, ATS scores or LLM):
  - Skills: `(role_tier, evidence_tier, -role_weight, skill_id.bytes)` — never adds
    missing role skills as possessed; never converts probabilities to proficiency tiers.
  - Projects: `(-mandatory_overlap, -optional_overlap, state_review_tier,
    enrollment_id.bytes)`.
- **Export (`P9`)**: structured JSON projection (`resume-export-json-v1`) only;
  `actual_pdf_available = False`.

## 4. Operational limits and approved `P10` lifecycle events

- **Approved & enforced limits (per snapshot, zero global lifetime caps)**:
  - `5` active (unrevoked, unexpired) share links per artifact; TTL `60s`–`30 days`.
  - Canonical UTF-8 `ResumeBody <= 131072` bytes (`128 KiB`).
  - Per-section limits: `education <= 16`, `experience <= 32`, `certifications <= 32`,
    `awards <= 32`, `achievements <= 64`, `projects <= 64`, `skills <= 256`,
    `contact_fields <= 16` entries (`<= 200` Unicode chars per value). Oversized
    inputs fail explicitly (zero silent truncation; auto-gathering `> 64` projects
    raises `project_selection_required`).
  - Reused bounds: `title <= 200`, `description`/`summary <= 2000`, pagination
    `1..100` (default `20`), timeouts `1000ms`/`3000ms`.
- **Rejected**: permanent global caps (`200` artifacts, `50` resumes, `20` versions/lineage).
- **Approved schema-version-1 `SyntheticEvent` outbox events** (persisted atomically
  inside the mutating caller-owned savepoint; zero emission on replays, reads,
  passive expiration or failures; payload strictly `{schema_version: 1, operation_id,
  outcome}` with `aggregate_id` and `user_id` on `lockin.outbox`):
  - `portfolio.artifact.created` (`succeeded`)
  - `portfolio.artifact.updated` (`succeeded`)
  - `portfolio.artifact.archived` (`succeeded`)
  - `portfolio.share.created` (`succeeded`)
  - `portfolio.share.revoked` (`cancelled`)
  - `resume.draft.created` (`succeeded`)
  - `resume.draft.updated` (`succeeded`)
  - `resume.draft.finalized` (`succeeded`)

## Task 005.8C private extension

[0020](github-integration.md) adds one immutable `github_snapshot` JSONB
column under Projects. Only the selected owned source can supply
`external_metadata` and `synthetic_github_observation`. The pin is exclusive
of evidence, project and content pointers. Database and service guards keep it
private, including when the underlying repository is public. Sharing and
public eligibility fail closed. The artifact survives later source changes
and disconnection. Generic portfolio records disclose the linked flag.
A separate preview revalidates the exact current source and affirmative
fixture access. Historical pins do not confer current access.

GitHub-backed artifacts are excluded from ResumeBody v1 generation and edits,
including linked achievements. The read-only preview is separate from
`resume-generate-factual-v1` and `resume-export-json-v1`. Drafts, finalized
versions and historical fingerprints remain under the original contract.
