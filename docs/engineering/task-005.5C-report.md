# Task 005.5C implementation report

18 December 2026, Asia/Calcutta. Internal synthetic deterministic assessment engine and
deferred code-run boundary on `feature/assessment-engine`. No staging, commit, push,
merge or branch change.

## Preflight and source-derived schema scope

Started clean on `feature/assessment-engine` at `c163fd16` (merge of learning-progress
PR #30; `46683ceb` in ancestry), with **28 registered domain models**, 11 linear
migrations, single head `0011`, **775 collected unit/engineering tests**, **196
required PostgreSQL integration identities**, and all **17 original specifications**
validated.

Exactly one linear Alembic migration is added: `0012_assessment_engine` (`down_revision
= "0011"`), implementing strictly the two planned assessment tables from
[domain-migration-plan.json](domain-migration-plan.json) and reusing existing `0009`
`question_keys` and `judge_cases`:

| Table / owner | Implemented columns, constraints and indexes |
| --- | --- |
| `attempts` / `learning` | UUID `id` PK; `user_id` (`app_users`) and `version_id` (`content_versions`) FKs (`NO ACTION`); `mode` (`practice`, `diagnostic`, `independent`, `revision`); `status` (`in_progress`, `submitted`, `graded`, `failed`, `cancelled`); positive BIGINT `revision`; pinned `content_fingerprint` (SHA-256 hex) and `content_review_revision`; schema-1 `answer` JSONB (`<=65536` bytes); nonnegative `hints_used`; server-derived `independent` (`NOT independent OR (mode='independent' AND hints_used=0)`); `NUMERIC(12,6)` `earned_points`, `max_points`, normalized `score` (`0..1`); `scoring_algorithm_version`; schema-1 `grading_result` JSONB (`<=65536` bytes); `created_at`, `updated_at`, `submitted_at`, `graded_at`, `cancelled_at`; `uq_attempts_id_user_version` UNIQUE `(id, user_id, version_id)`; partial unique `uq_attempts_user_version_in_progress` on `(user_id, version_id) WHERE status='in_progress'`; `ix_attempts_user_time`, `ix_attempts_version_id`. |
| `code_runs` / `coding` | UUID `id` PK; `user_id`, `version_id`, nullable unique `attempt_id`, nullable unique `job_id` FKs (`NO ACTION`); composite FK `fk_code_runs_attempt_owner` on `(attempt_id, user_id, version_id)` referencing `attempts(id, user_id, version_id)`; `mode` (`custom`, `sample`, `submit`, enforcing `(mode='submit') = (attempt_id IS NOT NULL)`); `language` (`python`, `java`, `cpp`, `javascript`); bounded non-whitespace `source_key`, SHA-256 `source_sha256`, `source_bytes` (`1..65536`); pinned `content_fingerprint`; `state` (`queued`, `running`, `succeeded`, `failed`, `cancelled`); positive BIGINT `revision`; bounded `verdict`; schema-1 `public_result` JSONB (`<=65536` bytes); `created_at`, `updated_at`, `completed_at`; `ix_code_runs_user_time`, `ix_code_runs_version_id`. |

Shared metadata now registers **30 domain models** (**31 tables** including
`alembic_version`). Migrations `0001`–`0011` and all 17 original specifications remain
unchanged. Both new tables retain RLS enabled without policies (`relforcerowsecurity =
false`), zero `PUBLIC`/`lockin_app` privileges, and `SECURITY INVOKER` trigger guards
with fixed `search_path = pg_catalog, lockin`.

## Source deviations and open contract gaps

- **Lifecycle and provenance extensions**: Source `attempts` (`queued`/`graded`/`failed`
  without `revision`, pins, points or breakdown) is extended to
  `in_progress`/`submitted`/`graded`/`failed`/`cancelled` with `revision` CAS, pinned
  `content_fingerprint`/`content_review_revision`, `earned_points`/`max_points`,
  `scoring_algorithm_version`, `grading_result` JSONB and lifecycle timestamps.
- **Composite ownership and metadata on `code_runs`**: Source `code_runs` lacked
  composite user/version/attempt binding, `job_id`, source size/digest metadata and
  `revision` CAS. Foreign keys use `ON DELETE NO ACTION` (consistent with `0005`–`0011`).
- **Persisted `question_keys.AnswerSpec` boundaries (no silent expansion)**: Existing
  `0009` `AnswerSpec` supports `question_id = "main"`, finite positive `Decimal` `weight`
  (`0.000001..999999.999999`), `correct_answers` (1..16), `accepted_alternatives`
  (0..16), `grading_mode` (`"exact"` or `"alternatives"`) and `explanation`. Persisted
  schemas do **not** declare multi-question arrays, MCQ option definitions, numerical
  tolerances, partial-credit schedules, negative marking or feedback-release policies.
  Persisted `AnswerSpec` validation rejects unapproved fields rather than inventing rules;
  those richer persisted authoring contracts remain open items requiring future developer
  approval before expanding `question_keys` or `AssessmentPayload`.

## Assessment lifecycle and typed answer contracts

- Allowed `attempts` transitions enforced in both services and `guard_attempt()`:
  - Creation (`INSERT`): active student, eligible published `quiz` or `problem`,
    pinned `review_fingerprint == content_fingerprint(version_id)` and `review_revision`,
    at most one `in_progress` attempt per `(user_id, version_id)`, `revision = 1`,
    `hints_used = 0`, `independent = (mode == 'independent')`.
  - `in_progress -> in_progress`: `save_assessment_answers` and `record_assessment_hint`
    (monotone `hints_used`, immediately sets `independent = false`), preserving exact
    content pin and rejecting stale `expected_revision` or retired/replaced content.
  - `in_progress -> cancelled`: leaves submission immutable and stamps `cancelled_at`.
    Explicit retakes create a fresh `Attempt` row.
  - `in_progress -> submitted`: freezes `answer` and `hints_used`, stamps `submitted_at`,
    appends `assessment.attempt.submitted`.
  - `submitted -> graded`: atomic deterministic quiz grading re-verifying
    `content_fingerprint(version_id) == attempt.content_fingerprint`, freezing
    `earned_points`, `max_points`, `score`, `scoring_algorithm_version`,
    `grading_result` and `graded_at`, appending `assessment.attempt.graded`. Terminal
    `graded`/`failed`/`cancelled` rows reject all SQL `UPDATE` and `DELETE` operations.
- Supported student `AnswerInput` shapes (`SubmissionEnvelope` schema v1, canonical JSON
  `<= 65536` bytes): `unanswered`, `single_choice`, `multiple_choice` (non-empty unique
  option identifiers), `true_false` (strict `bool`), `numerical` (strict finite
  `Decimal`/`int`/decimal-string, rejecting `float`/`bool`/`NaN`/`Infinity`),
  `short_answer`, and `structured_objective`.

## Deterministic scoring algorithms, precision and rounding

`apps/api/src/lockin_api/learning/scoring.py` implements `SCORING_ALGORITHM_VERSION =
"deterministic-v1"` with pure Python `Decimal` arithmetic (`SCORE_QUANTUM =
Decimal("0.000001")`, `ROUNDING_MODE = ROUND_HALF_EVEN`) and zero LLM or I/O calls:

- Question score: exact match awards `weight` (`0` otherwise); `ShortAnswerRule`
  matches `accepted_alternatives` only when `allow_alternatives=True` (from persisted
  `grading_mode == "alternatives"`).
- Multiple-choice partial credit applies **only** when a caller explicitly configures a
  validated `partial_credit_table` (persisted `AnswerSpec` always sets it to `None`,
  requiring exact subset match).
- Numerical tolerance applies **only** when `abs_tolerance` or `rel_tolerance` is
  explicitly configured (`|submitted - target| <= max(abs_tolerance, rel_tolerance *
  |target|)`); persisted `AnswerSpec` enforces exact `Decimal` equality (`None`).
- Totals & normalization:
  `earned_points = min(sum(earned_i), max_points).quantize(0.000001, ROUND_HALF_EVEN)`,
  `max_points = sum(weight_i).quantize(0.000001, ROUND_HALF_EVEN)`,
  `normalized_score = (earned_points / max_points).quantize(0.000001, ROUND_HALF_EVEN)`
  when `max_points > 0`, and `None` when `max_points == 0` (empty or zero-point).

## Transaction boundaries, idempotency, concurrency and privacy

- **Locking and atomicity**: Reuses `StudentScope` (`student_learning.synthetic_student_scope`)
  on caller-owned `READ COMMITTED` transactions (`app_users` sorted -> catalog locks ->
  `ops.begin_idempotent_operation` -> locked `attempts` -> optional locked `code_runs` ->
  locked `lesson_progress` -> `outbox` last, no internal commits).
  `submit_and_grade_assessment` performs final validation, submission, deterministic
  grading, `lesson_progress` sync and outbox recording inside one savepoint; any failure
  rolls back all state together.
- **Idempotency**: `AssessmentCommand` hashes semantic parameters including canonical
  answer SHA-256 (`answer_sha256`), never placing raw student answers, private keys or
  hidden cases in `idempotency_keys` or `outbox`. Replays return current owned DTOs
  with `replayed=True` and skip re-grading and `lesson_progress` counter updates;
  conflicting payloads with the same key raise `AssessmentError("idempotency_conflict")`.
- **Private boundaries and conservative feedback**: Private `AnswerSpec.correct_answers`,
  `accepted_alternatives`, `QuestionKey.scoring_spec`, hidden `JudgeCase.expected_output`,
  and review `notes` never enter `grading_result`, `AttemptRecord`, `AttemptResultRecord`,
  `FeedbackRecord`, `MasteryHandoffRecord` or `CodeRunRecord`. `get_assessment_feedback`
  rejects ungraded attempts (`attempt_not_graded`) and, because no separate
  feedback-release policy is configured, keeps `answers_released=False` while exposing
  earned/max/normalized scores, per-question outcomes, unanswered count, objectives,
  skill IDs and post-grading `approved_explanation`.
- **Learning progress and Task 005.5D handoff**: Successful quiz grading atomically marks
  `lesson_progress` as `'completed'` via `learning.progress._apply(..., action="complete")`,
  preserving `first_activity_at` and earlier `completed_at`, emitting
  `learning.resource.completed` only on first completion, and writing zero
  `evidence_events` or `skill_estimates`. `get_mastery_handoff` exports an immutable
  `MasteryHandoffRecord` with student, attempt, item/version, `content_fingerprint`,
  `content_review_revision`, question IDs, objectives, skills, points, normalized score,
  independence, `scoring_algorithm_version` and completion time.
- **Deferred coding execution boundary (`DEC-007`)**: `create_code_run`, `get_code_run`,
  `cancel_code_run` and `public_problem_samples` handle validated metadata and public
  samples only. `evaluate_code_run` and grading a `problem` attempt always raise
  `AssessmentError("code_execution_unavailable")` with zero subprocess/`eval`/`exec`/Docker
  execution and zero fabricated verdicts.

## Changed-file inventory

New and modified files for Task 005.5C (no unrelated files altered):

- `database/migrations/versions/0012_assessment_engine.py`
- `apps/api/src/lockin_api/learning/assessment_contracts.py`
- `apps/api/src/lockin_api/learning/scoring.py`
- `apps/api/src/lockin_api/learning/assessments.py`
- `apps/api/src/lockin_api/learning/models.py`
- `apps/api/src/lockin_api/coding/models.py`
- `apps/api/src/lockin_api/coding/runs.py`
- `apps/api/src/lockin_api/db/models.py`
- `apps/api/src/lockin_api/operations/contracts.py`
- `apps/api/src/lockin_api/application/workflows/assessment_engine.py`
- `apps/api/tests/assessment_fixtures.py`
- `apps/api/tests/test_assessment_scoring.py`
- `apps/api/tests/test_assessment_integration.py`
- `apps/api/tests/test_authorization_integration.py`
- `apps/api/tests/test_campus_integration.py`
- `apps/api/tests/test_consent_integration.py`
- `apps/api/tests/test_content_integration.py`
- `apps/api/tests/test_governance_integration.py`
- `apps/api/tests/test_graph_integration.py`
- `apps/api/tests/test_identity_integration.py`
- `apps/api/tests/test_integration.py`
- `apps/api/tests/test_operations_integration.py`
- `apps/api/tests/test_roles_integration.py`
- `apps/api/tests/test_student_learning_integration.py`
- `scripts/integration.py`
- `tests/engineering/test_assessment_foundation.py`
- `database/schemas/README.md`
- `database/schemas/domain-ownership.md`
- `docs/README.md`
- `docs/decisions/decision-register.md`
- `docs/engineering/domain-migration-plan.json`
- `docs/engineering/domain-migration-plan.md`
- `docs/engineering/task-005-breakdown.md`
- `docs/engineering/task-005.5C-report.md`
- `docs/specifications/TRACEABILITY.csv`

## Verification results

All repository gates ran cleanly after implementation fixes (zero skipped tests, zero
weakened assertions):

- **Frozen setup (`pnpm run setup:dev`)**: passed (`pnpm install --frozen-lockfile`,
  `uv sync --locked --package lockin-api`; 83 packages resolved, 80 checked).
- **Frontend & dependency audit (`pnpm run check:web`)**: passed (`eslint`, Next.js
  `typegen` + `tsc --noEmit`, `next build`, `pnpm audit` with 0 vulnerabilities).
- **Backend & engineering (`pnpm run check:api`)**: passed (`uv lock --check`, `uv sync
  --check`, `ruff check`, `ruff format --check` across 138 files, `mypy` across 137
  source files, **813 unit/engineering tests passed** with **0 skips/failures** in 78.85s
  preserving all 775 prior cases, `uv pip check`, and `audit_python` OSV check across 81
  locked packages with 0 advisories). Notice: in-sandbox non-network pytest initially
  errored on the 13 `RealPinnedScannerTests` due to blocked outbound `gitleaks` download
  and `%TEMP%`; full `check:api` outside the network sandbox downloaded pinned `gitleaks`
  and passed all 813 cases.
- **Isolated PostgreSQL integration (`pnpm run test:integration`)**: passed **207 / 207**
  cases (0 skips) in 307.34s across the pinned PostgreSQL 17.12 (`vector 0.8.7`) and
  Valkey 9.0.8 containers, preserving all 196 prior required identities alongside 11 new `test_assessment_integration.py`
  cases, including atomic rollback, barrier-synchronized start/grading races, all 5
  synthetic domain assessments, `guard_attempt()`/`guard_code_run()` DB invariants,
  reprovisioning and `0012 -> 0011 -> head (0012)` migration cycles, with full container/network
  cleanup. Initial integration runs caught and fixed: five existing schema-count tests
  expecting `28` ORM models instead of `30`, workflow `_mutation` converting
  `OperationsError` into `LearningError` instead of `AssessmentError`, barrier placement
  outside `synthetic_student_scope`, the owner-only SQL update for synthetic `"deleted"`
  user setup, and `make_url(...).database` in the permission test.
- **Workflows & secrets (`pnpm run check:workflows`, `pnpm run check:secrets`)**:
  `actionlint` YAML/expression checks passed (`ShellCheck` is unavailable on this Windows
  host); `gitleaks` verified 410 current text inputs across 55 history commits and 635
  history text inputs with 0 findings.
- **Specification integrity & whitespace**: `scripts.verify_specifications` validated all
  17 original specifications, registries and documentation links; `git diff --check`
  verified clean line endings/whitespace.

## Remaining limitations and next task

This remains an internal synthetic foundation with closed runtime access (`PUBLIC` and
`lockin_app` denied). Public API endpoints, frontend screens, AI-generated feedback or
questions, untrusted code sandbox execution (`DEC-007`), Bayesian mastery estimation and
evidence ledger writes remain deferred. Persisted multi-question keys, MCQ option lists,
numerical tolerances, partial credit rules and feedback-release timing policies require
explicit schema contract approval before modifying `0008`/`0009` catalogs.

Recommended next implementation task: **Task 005.5D — Evidence Admission and Mastery
Projections** (`0013`: `model_versions`, `evidence_events`, `skill_estimates`), consuming
`MasteryHandoffRecord` with explicit source-proof admission and replay locking.
