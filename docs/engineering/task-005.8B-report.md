# Task 005.8B — Portfolio and Resume Engine Final Report

Date: 27 December 2026 (Asia/Calcutta).
Branch: `feature/portfolio-resume`.
Baseline commit: `2e488d7b` (Merge PR #46; Task `005.8A` `696175b2` and Task `005.8A.1` `81e0728c` confirmed in branch ancestry).
Approval basis: **`P1`–`P9` and final `P10` approved and implemented** in [task-005.8B-proposal.md](task-005.8B-proposal.md).

No staging, commits, pushes, merges, branch switches, developer database migrations, or production activations were performed.

## 1. Delivered scope (`P1`–`P10` reconciliation)

| Decision | Status | Summary of implementation |
| --- | --- | --- |
| `P1` | Implemented | Preserved canonical ownership registry (`projects` owns `portfolio_artifacts` and `share_links`; `career` owns `resume_drafts`; no `lockin_api.portfolio` package). Migration `0019_portfolio_resume` (`down_revision = "0018"`) adds strictly three tables (`48` models, `49` tables including `alembic_version`, `19` linear migrations, single head `0019`). |
| `P2` | Implemented | `NO ACTION` on all `14` foreign keys, composite `UNIQUE (id, user_id)` on `portfolio_artifacts`, pinned `content_version_id` and `content_fingerprint`, permanent `(user_id, command_id)` + `command_fingerprint`, `SECURITY INVOKER` guards (`search_path = pg_catalog, lockin`), `DELETE`/`TRUNCATE` blocked, no-policy RLS (`relforcerowsecurity = false`), zero `PUBLIC`/`lockin_app` table or function privileges. |
| `P3` | Implemented | Server-derived `provenance` and `verification_basis` (`assessed`/`accepted_quiz_evidence`; `reviewed`/`synthetic_rubric_approved` — never equated to independent external verification; `self_reported`/`synthetic_rubric_pending_or_rejected`, `project_enrollment_unverified`, `self_reported_only`). Lifecycle `active -> archived` (terminal immutable). |
| `P4` | Implemented | Hash-only SHA-256 `token_hash` (plaintext returned once on initial creation; exact replay returns `raw_token = None`, `replayed = True`, `token_recoverable = False` without regenerating or consuming an active slot). No public routes, URL resolver, or hosting. |
| `P5` | Implemented | Five-way separation between private content, explicit `publication_intent`, `public_portfolio` consent availability (`DISABLED_CATALOGUE` in production), read-time effective eligibility bound to exact `(consent_event_id, consent_revision, consent_policy_version)` (re-granting consent never reactivates older links), and `actual_public_publication = False` (`disabled_in_milestone`). |
| `P6` | Implemented | `resume_drafts` lineage versioning (`lineage_id`, `version`, `UNIQUE (lineage_id, version)`, `(version = 1) = (lineage_id = id)`), `draft -> finalized` immutable snapshots (`finalize_resume` revalidates schema-1 limits before transition), `body_fingerprint`, CAS `revision`, permanent `(user_id, command_id)` + `command_fingerprint`. |
| `P7` | Implemented | Frozen `ResumeBody` schema v1 documented in [resume-body-schema-v1.md](../architecture/resume-body-schema-v1.md); strict UTF-8 canonical JSON (`sort_keys=True`, `separators=(",", ":")`, `ensure_ascii=False`, `allow_nan=False`) matching PostgreSQL `lockin.mastery_canonical(jsonb)`; `extra="forbid"`; student-entered sections tagged `self_reported`; no invented facts, proficiency tiers, or `P(L0)` priors. |
| `P8` | Implemented | Pure lexicographic `resume-generate-factual-v1` tailoring (skills: `(role_tier, evidence_tier, -role_weight, skill_id.bytes)`; projects: `(-mandatory_overlap, -optional_overlap, state_review_tier, enrollment_id.bytes)`). Omits zero-evidence missing role skills; no aggregate weights, ATS scores, or LLM calls. |
| `P9` | Implemented | Structured JSON export (`resume-export-json-v1`, `actual_pdf_available = False`) only. No PDF/DOCX libraries, GitHub (`0020`), `0013` evidence/mastery writes, `005.7D` readiness changes, `0018` project mutations, or `0015` plan edits. |
| `P10` | Implemented | Enforced `5` active share links/artifact, TTL `60s`–`30 days`, `128 KiB` (`131072` bytes) canonical UTF-8 `ResumeBody`, all per-snapshot section/contact limits (Section 3), all eight schema-1 `SyntheticEvent` Operations outbox events (Section 4), and `test_portfolio_resume_integration.py` in `BATCHES["learning"]`. Rejected global retention caps (`200`/`50`/`20`) remain omitted. |

## 2. Migration `0019_portfolio_resume` and schema extensions

- File: [0019_portfolio_resume.py](../../database/migrations/versions/0019_portfolio_resume.py) (`down_revision = "0018"`). No migration `0020` introduced.
- Tables added (`3`): `lockin.portfolio_artifacts` (`5` FKs), `lockin.share_links` (`4` FKs), `lockin.resume_drafts` (`5` FKs) — `14` total FKs, all `ON DELETE NO ACTION` (approved deviation from source `CASCADE`/`SET NULL` to protect historical provenance).
- `SECURITY INVOKER` triggers (`search_path = pg_catalog, lockin`):
  - `lockin.guard_portfolio_artifact()`: enforces active student role, same-owner binding to `evidence_events` (`0013`) and `project_artifacts`/`project_enrollments` (`0018`), exact content version/fingerprint pins, server-derived provenance and `verification_basis`, immutable identity/source fields, `active -> archived` transition, and blocks `DELETE`/`TRUNCATE`.
  - `lockin.guard_share_link()`: enforces active student role, share-eligible active parent artifact, exact active `public_portfolio` consent binding (`consent_event_id`, `consent_revision`, `consent_policy_version`), exact `60s`–`30d` TTL against `statement_timestamp()` (keeping revocation on `clock_timestamp()`), atomic cap of `5` active links, immutable hash/consent fields, single-shot revocation, and blocks `DELETE`/`TRUNCATE`.
  - `lockin.guard_resume_draft()`: enforces root lineage identity, paired `(role_version_id, graph_version_id)`, canonical SHA-256 `body_fingerprint` parity with `lockin.mastery_canonical(body)`, `<= 131072` UTF-8 bytes, `draft -> finalized` immutability (finalization cannot alter title or body), owner continuity within a lineage, and blocks `DELETE`/`TRUNCATE`.
- Runtime fence: RLS enabled with zero policies (`relforcerowsecurity = false`) and zero `PUBLIC`/`lockin_app` grants; verified against `provision_database` double-run idempotency.
- Prior migrations `0001`–`0018` and `scripts/secret_scan.py`: zero modifications (`git diff` empty).

## 3. Enforced `ResumeBody` v1 per-snapshot limits (`P10`)

Updated in [resume-body-schema-v1.md](../architecture/resume-body-schema-v1.md) prior to implementation. All caps apply strictly per individual snapshot — never as lifetime limits on retained portfolio artifacts, resumes, lineage versions, projects, learning records, or evidence. No silent truncation occurs anywhere:

| Field / section | Limit | Error code on violation |
| --- | --- | --- |
| `ResumeBody.education` | `<= 16` | `resume_section_limit` (or `ValidationError` on `StudentResumeSections`) |
| `ResumeBody.experience` | `<= 32` | `resume_section_limit` (or `ValidationError` on `StudentResumeSections`) |
| `ResumeBody.certifications` | `<= 32` | `resume_section_limit` (or `ValidationError` on `StudentResumeSections`) |
| `ResumeBody.awards` | `<= 32` | `resume_section_limit` (or `ValidationError` on `StudentResumeSections`) |
| `ResumeBody.achievements` | `<= 64` | `resume_section_limit` (or `ValidationError` on `StudentResumeSections`) |
| `ResumeBody.projects` | `<= 64` | `project_selection_required` (auto-gather `> 64` owned projects); `project_section_limit` (explicit `> 64`) |
| `ResumeBody.skills` | `<= 256` (reused) | `skill_section_limit` |
| `ResumeHeader.contact_fields` | `<= 16` entries; value `<= 200` Unicode chars | `resume_section_limit` (entries) / `contact_value_limit` (value length) |
| Canonical UTF-8 `ResumeBody` | `<= 131072` bytes (`128 KiB`) | `resume_body_limit` |

`finalize_resume` revalidates `current.body` before transitioning `draft -> finalized`, rejecting legacy oversized drafts without mutating state.

## 4. Registered schema-version-1 `SyntheticEvent` lifecycle events (`P10`)

Registered in [contracts.py](../../apps/api/src/lockin_api/operations/contracts.py) and emitted atomically inside the mutating caller-owned savepoint in [portfolio_resume.py](../../apps/api/src/lockin_api/application/workflows/portfolio_resume.py). Existing `lockin.outbox` database `CHECK` constraints enforce `payload` contains strictly `{"schema_version": 1, "operation_id": "<uuid>", "outcome": "succeeded"|"cancelled"}` (with `aggregate_id` and `user_id` columns on `lockin.outbox`; revisions remain authoritative on the domain row rather than widening `SyntheticEvent`).

| Event type | Triggering transition | `aggregate_id` | `operation_id` | `outcome` |
| --- | --- | --- | --- | --- |
| `portfolio.artifact.created` | `portfolio_artifacts` insert (`state = active`, `rev = 1`) | `artifact.id` | `operation.operation_token` | `succeeded` |
| `portfolio.artifact.updated` | `portfolio_artifacts` update while `active` (`rev -> rev + 1`) | `artifact.id` | `operation.operation_token` | `succeeded` |
| `portfolio.artifact.archived` | `portfolio_artifacts` `active -> archived` (`rev -> rev + 1`) | `artifact.id` | `operation.operation_token` | `succeeded` |
| `portfolio.share.created` | `share_links` insert (consent-gated) | `share.id` | `operation.operation_token` | `succeeded` |
| `portfolio.share.revoked` | `share_links` active -> revoked (`revoked_at` set) | `share.id` | `operation.operation_token` | `cancelled` |
| `resume.draft.created` | `resume_drafts` insert (`state = draft`, `rev = 1`) | `resume.id` | `operation.operation_token` | `succeeded` |
| `resume.draft.updated` | `resume_drafts` update while `draft` (`rev -> rev + 1`) | `resume.id` | `operation.operation_token` | `succeeded` |
| `resume.draft.finalized` | `resume_drafts` `draft -> finalized` (`rev -> rev + 1`) | `resume.id` | `operation.operation_token` | `succeeded` |

- **Atomicity & deduplication**: outbox insert runs inside the same `session.begin_nested()` savepoint as the domain write and `complete_idempotent_operation`. Exact idempotency replays and permanent post-expiry `command_id` replays return before `_emit_event`, emitting zero duplicate events. Caller outer rollback and fault-injected outbox failures roll back the domain row, idempotency row, and outbox row atomically. Every non-replayed `update_*` command increments `revision` via CAS, so update event emission matches revision increments consistently.
- **Zero emission on**: reads (`get_*`, `list_*`, `export_resume_json`), passive eligibility checks (`evaluate_share_eligibility`), passive share-link expiration, stale-revision rejections, and failed validations.
- **Excluded data**: zero raw share tokens, token hashes, resume bodies, contact fields, student names, private descriptions, external URLs, object keys, raw evidence, rubric notes, or credentials.
- **No side effects**: no workers, brokers, notifications, mastery evidence admission, readiness changes, project auto-completion, learning progress edits, study plan mutations, GitHub sync, PDF/DOCX export, or public publication.

## 5. Actual PostgreSQL performance measurements (baseline vs final `P10`)

Measured in isolated `pgvector/pgvector:0.8.7-pg17-trixie` (`PostgreSQL 17.12`, `vector 0.8.7`, Windows Docker host; local synthetic timings, not production scalability claims):

| Operation / metric | Pre-event baseline | Final `P10` (with atomic outbox) | Delta / notes |
| --- | --- | --- | --- |
| `artifact_create_ms` (`queries`) | `65.24 ms` (`35`) | `77.03 ms` (`45`) | `+11.79 ms` / `+10` SQL queries |
| `list_ms` (read-only) | `21.23 ms` | `19.05 ms` | Zero outbox event |
| `share_create_ms` (`queries`) | `101.29 ms` (n/a) | `110.14 ms` (`59`) | `+8.85 ms` |
| `share_elig_ms` (read-only) | `41.09 ms` | `28.67 ms` | Zero outbox event |
| `resume_generate_ms` representative (`queries`) | `99.43 ms` (`50`) | `117.54 ms` (`60`) | `+18.11 ms` / `+10` SQL queries |
| `resume_max_sections_generate_ms` (`queries`, `bytes`) | — | `146.03 ms` (`60`, `29,378` bytes) | Max `16/32/32/32/64` sections + `16` 200-char `'₹'` contacts |
| `validate_max_sections_ms` | — | `2.93 ms` | Pure schema-1 validation + canonical SHA-256 |
| `resume_64_projects_ms` | — | `320.42 ms` | Max `64` explicitly selected owned projects (of `65` retained) |
| `resume_finalize_ms` (`queries`) | `84.52 ms` (n/a) | `101.06 ms` (`46`) | `+16.54 ms` |

(Reference regression printed in the same run: `projects measured` `recommend_ms`, `512` candidates, `94` queries.)

## 6. Verification results, failures, and fixes

| Check / command | Result | Notes |
| --- | --- | --- |
| `pnpm.cmd run setup:dev` | Passed (exit `0`) | Frozen pnpm install (`1.1s`); `80` uv packages checked. |
| `docker compose config --quiet` (base + `-f compose.yaml -f compose.ci.yaml`) | Passed (exit `0`) | Validated without printing interpolated secrets. |
| `pnpm.cmd run check:web` | Passed (exit `0`, `22s`) | ESLint, `next typegen && tsc --noEmit`, Next.js `16.4.6` production build, `pnpm audit` (`No known vulnerabilities found`). |
| `pnpm.cmd run check:workflows` | Passed (exit `0`) | `actionlint` YAML/expression checks passed; **unavailable tool:** `ShellCheck is unavailable`. |
| `pnpm.cmd run check:api` | Passed (exit `0`, `2m39s`) | `uv lock/sync --check`, Ruff + format (`210` files), mypy (`0` issues across `209` source files after clearing stale `.mypy_cache`), **`1,171` unit/engineering tests passed (`0` skips, `401` deselected)**, `uv pip check` (`80` compatible), OSV (`81` locked packages, `0` advisories). |
| `pnpm.cmd run test:integration` | Passed (exit `0`, `18m53s`) | Partition verified: **`intelligence=59` (`248.54s` pytest / `277.4s` wall), `learning=112` (`346.42s` / `375.3s`), `platform=153` (`184.69s` / `210.8s`), `planning=77` (`238.00s` / `262.0s`)** — **`401` passed, `0` skips**, merged `401` identities, migration `0019 -> 0018 -> 0019` verified, owned CI containers/network cleaned. |
| `pnpm.cmd run check:secrets` | Passed (exit `0`, `1m13s`) | `current_text_inputs: 507`, `history_commits: 80`, `history_text_inputs: 970`. |
| `.venv\Scripts\python.exe -m scripts.verify_specifications` | Passed (exit `0`) | `17` originals, `10` archive entries, `61` tables, `103` operations, `110` schemas, `116` traceability rows, `84` token values, `28` contrast pairs, `734` local links, `0` credential pattern hits. |
| `git diff --check` + untracked whitespace | Passed (exit `0`) | `0` errors across `39` modified and `16` untracked files; zero staged changes. |

### Failures encountered and resolved during Task `005.8B` (incl. final `P10`)

- **Initial `P1`–`P9` implementation**: Ruff `TRY004`/`SIM117`, `3` mypy errors (`Skill.name -> Skill.title`, shadowed `obs`, header narrowing), `ResumeBody` `strict=True` JSON-list-to-tuple validation (`model_validate_json`), Python-to-SQL `clock_timestamp()` drift on exact `ttl_seconds = 60` (`statement_timestamp()` on INSERT), `_run_pair` barrier submission ordering, and `expected_epoch=0 -> 1` on student suspension.
- **Final `P10` pass**:
  1. `resume_service.py` first edit accidentally inserted `validate_and_fingerprint_body(current.body)` into both `update_draft` and `finalize_resume`; reverted `update_draft` so drafts can be repaired before finalization.
  2. Ruff `RUF100` unused `# noqa: E731` comments removed in `test_portfolio_resume.py`.
  3. `test_portfolio_resume.py:365` header narrowing fixed for mypy; cleared stale `.mypy_cache` from an earlier single-file mypy invocation (fresh full mypy passed `0` issues in `209` source files).
  4. Integration run 1 (`learning`: `111/112`): `lockin.outbox` queries in `test_portfolio_resume_p10_outbox_events_atomicity_and_replay` lacked `WHERE user_id = :u`, seeing `48` events from earlier tests' students (`56` vs `8`). Scoped all four queries to `db[2]` and added exact replays for all eight event-emitting commands (caught and removed one duplicated edit block in `test_portfolio_resume_share_links_consent_ttl_and_replay` via Ruff `F821` before re-running).

## 7. Changed-file inventory (`39` modified, `16` untracked)

### Modified (`39`)

- `apps/api/src/lockin_api/db/models.py`, `apps/api/src/lockin_api/operations/contracts.py`
- `scripts/integration.py`
- `apps/api/tests/test_graph_integration.py` and the `16` prior integration suites updated to `0019`/`48`/`49` (`assessment`, `authorization`, `campus`, `consent`, `content`, `curriculum`, `governance`, `identity`, `integration`, `mastery`, `operations`, `planning`, `projects`, `revision`, `roles`, `student_learning`)
- `tests/engineering/test_career_switching_foundation.py`, `test_curriculum_foundation.py`, `test_integration_batches.py`, `test_mastery_foundation.py`, `test_planning_foundation.py`, `test_projects_foundation.py`, `test_readiness_foundation.py`, `test_revision_foundation.py`
- `database/schemas/README.md`, `domain-ownership.csv`, `domain-ownership.json`, `domain-ownership.md`
- `docs/README.md`, `docs/architecture/durable-operations.md`, `docs/decisions/decision-register.md`, `docs/engineering/domain-migration-plan.json`, `docs/engineering/domain-migration-plan.md`, `docs/engineering/task-005-breakdown.md`, `docs/specifications/TRACEABILITY.csv`

### Added (`16`)

- `database/migrations/versions/0019_portfolio_resume.py`
- `apps/api/src/lockin_api/projects/portfolio_models.py`, `portfolio_contracts.py`, `portfolio_service.py`
- `apps/api/src/lockin_api/career/resume_models.py`, `resume_contracts.py`, `resume_builder.py`, `resume_service.py`
- `apps/api/src/lockin_api/application/workflows/portfolio_resume.py`
- `apps/api/tests/test_portfolio_resume.py`, `test_portfolio_resume_integration.py`
- `tests/engineering/test_portfolio_resume_foundation.py`
- `docs/architecture/portfolio-resume.md`, `docs/architecture/resume-body-schema-v1.md`
- `docs/engineering/task-005.8B-proposal.md`, `docs/engineering/task-005.8B-report.md`

## 8. Remaining limitations, deferred scope, and publication readiness

- **Deferred outside Task `005.8B`**: PDF/DOCX document rendering, public `/portfolio` and `/shared/{token}` routes/hosting, production `public_portfolio` consent enablement, GitHub integration (`0020`, `FR-20`), external AI/LLM drafting, frontend screens, production authentication, runtime database grants, background workers/brokers, and `DEC-003` historical retention/deletion policy.
- **Unavailable tool**: `ShellCheck` was unavailable during `check:workflows`.
- **Publication readiness**: **YES — Task `005.8B` is complete and ready for publication / merge review** on `feature/portfolio-resume` (all `P1`–`P10` contracts implemented, zero open `P10` holds, all `1,572` tests and all automated repository gates passing with `0` skips and `0` advisories; only `ShellCheck` was unavailable in the Windows host environment).
