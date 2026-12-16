# Task 005.4.4 — content governance, assessment foundation and publication

16 December 2026, Asia/Calcutta. Bounded internal synthetic implementation; production
activation remains deferred. No stage, commit, push, merge or branch change.

## 1. Authorization and preserved baseline

Started clean on `feature/content-governance` at `b62efe0c` (merged PR #22), with
learning-content commit `c44791b7` in ancestry. Head was 0008, metadata registered
16 domain models, and collection confirmed **446 unit/engineering cases and 119
required PostgreSQL identities**. Ignored `reports/governance-baseline.json` records
that inventory. All 17 original specifications validated.

The developer explicitly authorized four-table migration 0009 and the internal C8
workflow. Sources reconciled: [checkpoint §5/C8](task-005.4.1-checkpoint.md),
[005.4.3 report](task-005.4.3-report.md), original PRD blocks 35/40/59/62/90,
SDD blocks 23/27/33/60, original schema and OpenAPI admin review/publish/rollback
operations, [ownership registry](../../database/schemas/domain-ownership.md),
[dependency graph](../architecture/domain-foundation/dependency-graph.md),
[migration inventory](domain-migration-plan.json) and requirement traceability.
Original sources are reference evidence and were not executed or edited.

## 2. Schema, ownership and approved source deviations

`0009_content_governance`, revision 0009 from 0008, creates exactly four domain
tables. Metadata now registers **20 domain models**, with 21 lockin tables including
Alembic history. Revisions 0001–0008 remain unchanged.

| Owner / model | Implemented columns and constraints |
| --- | --- |
| catalog / ContentReview | UUID id PK default gen_random_uuid, NO ACTION version_id FK, nullable reviewer_id FK to app_users SET NULL, positive BIGINT content_revision, 64-character lowercase fingerprint, approve/reject decision, notes <=10000, server created_at default now(); UNIQUE(version_id,content_revision), reviewer lookup index |
| catalog / Asset | UUID id PK default gen_random_uuid, NO ACTION version_id FK, bounded kind/object_key/mime_type/sha256/license, nullable source_url/source_identifier; unique object_key, version lookup index |
| learning / QuestionKey | Source version_id UUID PK/FK NO ACTION, object-only JSONB scoring_spec; typed answer/rubric specification validated by owner/workflow contracts |
| coding / JudgeCase | UUID id PK default gen_random_uuid, NO ACTION version_id FK, ordinal 0–63, is_public default false, input/expected_output each <=32768 UTF-8 bytes, NUMERIC(12,6) positive finite weight default 1; UNIQUE(version_id,ordinal) |

The source `question_keys` identity is already its content-version UUID; no unnecessary
surrogate or question table is added. Source relationships, private separation and
existing indexes are retained. Added review revision/fingerprint fields bind exact
submissions; added asset source metadata and case weight supply the requested bounded
provenance/scoring metadata. Numeric validation rejects excess precision before SQL;
PostgreSQL's fixed-scale rounding is not misrepresented as a service guarantee.

Existing ContentVersion gains nullable `review_revision BIGINT` and
`review_fingerprint TEXT`. Draft requires both null. Other lifecycle states require
a positive submission revision <= current revision and a valid hash. The former
draft-only CHECK becomes the five-state CHECK in this new migration only. Existing
`one_published_content` enforces at most one published version per item.

Ownership remains exactly as the registry assigns it: reviews/assets are catalog;
answer keys are learning; judge cases are coding. Models and narrow private write
ports live in those owning modules. `application/workflows/content_governance.py`
coordinates them; catalog does not import learning/coding/application implementations.
The checkpoint grouped the governance inventory broadly, but no registry ownership
change was needed. An engineering regression checks owners and forbidden reverse imports.

New tables have RLS enabled, no policies/no FORCE, and zero runtime/PUBLIC table,
column or function privileges. Three original graph-table SELECT grants remain.
New/updated guards are SECURITY INVOKER with fixed pg_catalog,lockin search paths.
No new database role, definer function, operational grant or authentication is added.

## 3. Lifecycle and review contract

| Command / transition | Required behavior |
| --- | --- |
| Submit: draft -> review | Revalidate complete educational/assessment material, graph, references and synthetic license policy; increment revision and bind the new submission revision/hash |
| Approve: review -> approved | Active independent persisted reviewer/admin; exact expected revision and fingerprint; append immutable decision; increment parent revision |
| Reject: review -> draft | Same reviewer independence/eligibility and exact submission binding; preserve rejection history, clear active binding and increment revision |
| Edit: draft/review/approved -> draft | Validate candidate body/map first; atomically clear binding and advance once, then apply material changes. Failed edits preserve the previous valid state. Old decisions remain history |
| Publish: approved -> published | Current material still matches approved fingerprint; eligibility/graph/licenses/references pass; explicit expected current version and optimistic revision |
| Retire: published -> retired | Preserve reviewed material and history; allowed even when graph/license eligibility is lost |
| Restore: retired -> published | Explicit content-specific restoration with fresh approval/material, reviewer, license, graph and expected-current checks; no role-version lifecycle change |

Synthetic reviewer eligibility means an existing active `app_users` row with persisted
`reviewer` or `admin` in existing `user_roles`, distinct from the recorded non-null
author. No client assertion grants that capability. Eligibility is checked again at
publication/restoration. Suspension makes a reviewer ineligible. The existing denial
of role mutation remains; no global-role administration workflow is introduced.

Review records are append-only, one decision per version/submission revision.
Revision counters advance through lifecycle commands while the submitted revision
remains the reviewed material's identifier. Review notes never become public content.
Published/retired payload, maps, assets, keys and cases cannot be changed. Editing
reviewed material through draft services invalidates approval before child writes.

## 4. Deterministic fingerprint and publication eligibility

PostgreSQL `content_fingerprint(uuid)` builds canonical JSONB and hashes UTF-8 text
with built-in SHA-256. No extension, provider or dependency is added. It covers:
content/item identities and semantic version, kind/slug/author, title/body/source/license,
ordered taught-skill mappings, complete asset rows including checksums/licenses/source
metadata, private scoring specification, and ordinal-ordered judge cases with sample
flags, weights, input and expected output. Ordered aggregation makes results stable.

State/current revision and review notes are excluded from the material hash so lawful
publication/retirement/restoration do not invalidate an unchanged submission. The
separate stored submission revision and immutable decision bind its exact review cycle.
Every approval/publication checks stored hash against current material; stale decisions
cannot activate edited material. SQL guards independently enforce binding/lifecycle.

Synthetic license policy is an immutable injected allowlist. Its default admits
CC0-1.0, CC-BY-4.0, CC-BY-SA-4.0 and LicenseRef-LockIn-Original. It evaluates declared
metadata only; it is not proof of rights or production legal approval. Assets must
also satisfy that policy. Source URL/body consistency and all prior payload/objective/
taught-map checks are rerun. The pinned graph must currently be published.

Reference closure is bounded to 64 other content versions. Every linked resource must
have eligible reviewed published/retired material, valid approval, published graph and
license metadata. Retired version-pinned references can remain usable; no implicit
switch to another version occurs. A self-reference is rejected. Lessons need practice
references; videos need declared captions or transcript availability. Missing quiz keys,
project/interview rubrics or interview questions prevent submission/publication.

Replacement retires the current publication and activates its approved replacement in
one transaction. Both graphs are locked first, including replacements across different
graphs. Restoration retires any current version atomically and reactivates the eligible
historical content version. Career role retirement remains terminal and unchanged.

## 5. Asset and assessment contracts

Assets are metadata only: image, diagram, document, video_reference or attachment;
at most 64 per version. Keys must be owned by `content/<version UUID>/<safe path>`,
<=512 characters with no traversal segments; MIME types are a bounded per-kind allowlist.
Checksums are lowercase 64-hex format, not a claim of verified object bytes. License is
nonblank <=200, source URL HTTPS <=2048, optional source identifier <=200. Video
references require URL and identifier. No upload, download, storage/CDN or processing.

Private `scoring_spec` is strict, frozen schema version 1, <=64 KiB and existing
depth/node limits. Answer specifications apply to the single public prompt in quiz/
problem content, identified by version-local **main**: 1–16 correct answers, 0–16
distinct alternatives, finite positive six-place Decimal weight, bounded explanation,
exact/alternatives metadata and existing version-bound rubric references. Unknown or
duplicate identifiers/answers are rejected. No new question entity is invented.

Project/interview rubric specifications bind typed positive-weight criteria to every
declared milestone code or question-version UUID, respectively, with bounded explanation.
This permits a self-contained reviewed rubric without requiring a circular chain of
already-published rubric resources. Optional external rubric references still resolve
to existing content. This is authoring metadata, not actual grading or student evidence.

Problems require 1–64 contiguous ordered cases, at least one public sample and one
hidden case. Inputs are unique; case weights are finite positive bounded Decimals.
Public sample input/output must exactly match declared public examples. Empty input
or expected output is allowed; NUL/excessive UTF-8 bytes and duplicate/gapped ordinals
are rejected. No code is executed and no judge container or runner is launched.

## 6. Services, transactions and projection boundary

Workflow interfaces: submit_content_for_review, record_content_review,
list_content_reviews, publish_content, retire_content, restore_content_version,
replace_assets, set_assessment_spec, replace_judge_cases, get_private_assessment,
content_fingerprint and get_published_snapshot. Existing body/map draft services now
support approval invalidation. Cloning retains its prior body/map behavior; private
asset/assessment metadata must be explicitly supplied for a new draft/version.

Catalog write primitives remain in catalog/governance.py; learning/specifications.py
and coding/cases.py own private writes/typed reads. Composition has no reverse root
dependency. Workflow read queries own the cross-table validation projection; owner
ports never create Sessions or commit, and public workflow results are immutable DTOs.

All workflows require clean explicit caller-owned READ COMMITTED transactions, command
savepoints, bounded SQL and inherited <=1s lock/<=3s statement timeouts, preserving
tighter caller settings. Canonical locks: sorted reviewer users -> sorted graphs ->
sorted item parents -> sorted versions. The workflow discovers old/new/reference graph
and reviewer IDs before content locks, re-reads after locking, and rejects a changed
closure/reviewer set rather than acquiring new locks out of order. Child edits serialize
on the version parent. Caller rollback restores both prior publication and replacement.

Learner-facing immutable PublishedSnapshot is built from an explicit allowlist:
educational body/metadata, taught tags, safe asset descriptors and public sample
input/output only. No answer key, hidden case, scoring weight, author/reviewer ID,
private review note, storage key or fingerprint appears in that projection. Private
assessment/history DTOs are internal and retain the existing database denial fence.
There are no public API routes or external distribution services.

Downgrade refuses any non-draft content to avoid silently reclassifying reviewed or
published history. In fresh owned synthetic databases it drops the four child tables,
review fields and new functions, restores the frozen 0008 version guard/draft CHECK,
and preserves prior content/graph/user data, vector and permissions. Populated history
loss outside disposable infrastructure would require separate approval.

## 7. Changed-file inventory

Modified tracked files (26):

- `apps/api/src/lockin_api/catalog/content.py`
- `apps/api/src/lockin_api/catalog/models.py`
- `apps/api/src/lockin_api/db/models.py`
- `apps/api/tests/test_authorization_integration.py`
- `apps/api/tests/test_campus_integration.py`
- `apps/api/tests/test_consent_integration.py`
- `apps/api/tests/test_content_integration.py`
- `apps/api/tests/test_graph_integration.py`
- `apps/api/tests/test_identity_integration.py`
- `apps/api/tests/test_integration.py`
- `apps/api/tests/test_roles_integration.py`
- `database/schemas/README.md`
- `database/schemas/domain-ownership.md`
- `docs/README.md`
- `docs/architecture/domain-foundation/dependency-graph.md`
- `docs/architecture/domain-foundation/domain-architecture.md`
- `docs/architecture/domain-foundation/domain-map.json`
- `docs/decisions/decision-register.md`
- `docs/engineering/ci-cd.md`
- `docs/engineering/database-access.md`
- `docs/engineering/database-migrations.md`
- `docs/engineering/domain-migration-plan.json`
- `docs/engineering/domain-migration-plan.md`
- `docs/engineering/task-005-breakdown.md`
- `docs/specifications/TRACEABILITY.csv`
- `scripts/integration.py`

New files (17):

- `apps/api/src/lockin_api/application/__init__.py`
- `apps/api/src/lockin_api/application/workflows/__init__.py`
- `apps/api/src/lockin_api/application/workflows/content_governance.py`
- `apps/api/src/lockin_api/catalog/governance.py`
- `apps/api/src/lockin_api/catalog/governance_contracts.py`
- `apps/api/src/lockin_api/coding/__init__.py`
- `apps/api/src/lockin_api/coding/cases.py`
- `apps/api/src/lockin_api/coding/models.py`
- `apps/api/src/lockin_api/learning/__init__.py`
- `apps/api/src/lockin_api/learning/models.py`
- `apps/api/src/lockin_api/learning/specifications.py`
- `apps/api/tests/governance_fixtures.py`
- `apps/api/tests/test_governance.py`
- `apps/api/tests/test_governance_integration.py`
- `database/migrations/versions/0009_content_governance.py`
- `docs/engineering/task-005.4.4-report.md`
- `tests/engineering/test_governance_foundation.py`

## 8. Verification results

| Executed gate | Actual result |
| --- | --- |
| `pnpm.cmd run setup:dev` | Passed: frozen pnpm install, locked uv sync, no dependency changes |
| `pnpm.cmd run check:web` | Passed: ESLint, route type generation, TypeScript, production build and dependency audit; no known vulnerabilities |
| `uv run --locked --package lockin-api python -m scripts.quality backend` (`check:api` implementation) | Passed: lock/sync checks, Ruff lint/format (100 files), mypy (99 source files), **495 unit/engineering tests**, zero failures/errors/skips, warnings as errors; final pytest 53.43s |
| Backend compatibility/OSV (included above) | All 80 installed packages compatible; 81 locked registry packages checked, zero packages with advisories |
| `uv run --locked --package lockin-api python -m scripts.integration isolated` (`test:integration` implementation) | Passed: **131 real PostgreSQL cases**, zero failures/errors/skips, every exact required identity; final pytest 125.05s |
| `uv run --no-project --python 3.12.16 python -m scripts.ci_tools workflows` | Passed actionlint YAML/expression checks; ShellCheck unavailable locally, not claimed executed |
| `uv run --no-project --python 3.12.16 python -m scripts.ci_tools secrets` | Passed: 363 current text inputs and 496 historical text inputs across 43 commits; existing exclusions verified (24 binary and one configuration current; 24 binary and three configuration historical) |
| Whitespace validation | Passed: `git diff --check` plus individual checks of all 17 new files; 26 modified tracked files checked |
| Root `.venv` Python `-m scripts.verify_specifications` | Passed: all 17 originals, 10 archive entries, 61 source tables, 103 API operations, 110 schemas, 116 traceability rows, 84 token values, 28 contrast pairs, 422 local links; zero credential-pattern hits |
| Docker Linux daemon / `compose config --quiet` | Passed: Linux 29.10.1; interpolated configuration was not printed |

Pins remain Node 26.13.0, pnpm 10.34.9, Python 3.12.16 and uv 0.13.6. The existing
pinned pnpm was selected with a process-local PATH to avoid the previously broken
Corepack shim; no global tool or execution-policy changes occurred.

Final collection: 626 total cases; the unit gate selects 495 and deselects 131 real
integration cases. Those 495 preserve **all 446 previous unit/engineering cases**,
plus **36 new governance unit cases and 13 engineering cases** (12 required-identity
substitution checks and one ownership/import-boundary regression). Integration selects
131 of 516 API cases and deselects 385 non-integration cases by marker. Every prior
119 required PostgreSQL identity remains verbatim in the extended 131-name allowlist.

Preservation comparison normalizes generated UUID parameter labels from preexisting
unit tests; all prior unit/engineering source blobs remain unchanged. Existing
integration assertions changed only for the current head/table/model/column inventory.
No prior identity, behavior assertion, skip policy or quality gate was removed.

Real PostgreSQL evidence covers nine-revision fresh/base round trips, 0009 -> 0008 ->
0009 on an additional fresh database in the same owned tmpfs server, repeated head,
empty Alembic metadata diff, and explicit refusal to downgrade non-draft history.
Prior graph/user/content data and vector survive the slice cycle; previous migration
regression identities also pass. Final metadata has **20 models, nine linear revision
files and one head 0009**. All **17 original specifications are byte-identical to HEAD**
and manifest-verified; all **eight prior migrations have identical Git blob hashes**
after repository line-ending normalization. Graph, role and unchanged content model
definitions are preserved; role retirement remains terminal.

Both full isolated runs used newly generated credentials, UUID `lockin-ci-*` projects,
random loopback ports, pinned images and tmpfs. PostgreSQL 17.12, pgvector 0.8.7,
authenticated Valkey PING and readiness passed. Owned containers/network/state were
cleaned after failure and success. Developer credentials, databases, named volumes
and environment values were not changed, attached or deleted.

Ignored local evidence: `reports/unit.xml`, `reports/integration.xml`,
`reports/governance-baseline.json`, `reports/task00544-preservation.json` and
`reports/task004-validation.json`.

### Corrections during verification and limits

The first PostgreSQL run had **129 passes and two test failures**. A test's inline
JSON colon was interpreted by SQLAlchemy as a bind parameter; it now uses
jsonb_build_object. A reviewer eligibility test tried deleting a persisted role, which
the existing role-mutation guard correctly denied. The corrected test asserts that
denial and then suspends the reviewer through the existing account lifecycle before
checking publication denial. No role guard or security gate was weakened.

Source reconciliation also corrected an initial module-layout mismatch: answer keys
and cases were moved to their original learning/coding owners, with owner write ports
and application workflow orchestration. No ownership change, extra table or dependency
was required. Final full backend and integration gates passed on that layout.

Expected authorization pool-reset error logs came from passing fault-injection
regressions. The prior institution transient did not recur; no unrelated root-cause
fix is claimed. No skip, warning or gate rule was suppressed. There are no known
final local functional blockers. ShellCheck is unavailable on Windows and hosted CI
was not executed; developer review and remote gates remain before merge. Production
publication and actual student grading/execution remain deliberately unavailable.

## 9. Limitations and recommended next task

This is internal synthetic governance and assessment metadata only. No student attempt,
submission, grading, code execution, evidence, mastery, recommendation, roadmap, provider,
embedding, UI, live identity, upload, production publication or operational runtime grant.
No durable audit/outbox/jobs are added. Human pedagogy/accuracy and rights verification
remain external review responsibilities. Specialized cybersecurity remains delegated.

Recommended next task: separately review the 0010 durable audit/outbox/idempotency and
synthetic governance integration contracts. Production authentication, per-command
authorization and publication activation still require their own reviewed gates.
