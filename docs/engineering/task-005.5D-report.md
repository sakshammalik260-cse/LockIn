# Task 005.5D implementation report

21 December 2026, Asia/Calcutta. D1-D5 and the implementation continuation are
explicitly approved. Internal synthetic evidence/mastery implementation completed
locally on feature/mastery-engine; all required local gates completed as recorded below.
FR-09/13/19; NFR-01/03/06/08. No public API, provider or production activation.

## Approval, preflight and source scope

The earlier checkpoint paused under original task section 2 because source evidence
provenance, configuration guards and estimate revisions were insufficient. The
continuation explicitly approved [D1-D5](task-005.5D-schema-proposal.md), with compatible
replay after retirement, first committed admission semantics, no-op revisions,
quantization boundaries, historical time axes and transactional grading clarified.
No architecture checkpoint or branch was restarted.

Preflight remains HEAD 2c16a814, assessment c4c97493 in ancestry; 30 original registered
models, twelve revisions/head 0012, 813 unit/engineering identities and 207 exact
PostgreSQL identities. All 17 original specifications passed integrity validation.
The only initial working changes were the eight authorized checkpoint documents.
Original PRD/SDD, schema/DATABASE, AI architecture and reference algorithms, API
contracts, ownership/migration plans and source handoff were reviewed at checkpoint;
reference code was never executed as application code.

Exactly **0013_evidence_mastery**, down revision 0012, adds **three intelligence-owned
tables**: model_versions, evidence_events, skill_estimates. Metadata now has **33
models**, thirteen linear revisions and one head 0013. Migrations 0001-0012 and the
17 original specifications are preserved. No dependency, infrastructure image/pin,
runtime permission fence, public route or frontend component change.

## Final contracts and implementation

The [architecture](../architecture/evidence-mastery.md) records the full eligibility
matrix, schema deviations, equations, interfaces, precision, ordering, history and
transaction contracts. The approved [schema contract](task-005.5D-schema-proposal.md)
retains the concrete field-by-field review. Implemented models and frozen SQL are
in intelligence/models.py and 0013; schema SQL was generated from only those new
models during development, never from the original reference SQL.

- model_versions: immutable strict synthetic BKT config, exact implementation/schema/
  policies/parameters/numeric semantics and 8 KiB ceiling; canonical SHA-256 fingerprint.
- evidence_events: authoritative append-only accepted observations, exact owned source,
  stable item/content version/main question, strict 16 KiB grader/assistance/objective/
  point provenance, recording time and immutable total order. SQL checks persisted
  source records independently of the internal SourceProof.
- skill_estimates: per student/skill/model nullable NUMERIC(19,18), counts, distinct
  items, last evidence identity/time/sequence, revision CAS and evidence-set fingerprint.
  Unknown is null. All FKs NO ACTION; no-policy RLS/no FORCE; no runtime/PUBLIC access.

Only successfully graded singleton quizzes are admitted, using the exact persisted
main question correctness boolean. Incorrect independent grades count too. Exactly
one mapped skill and consistent objective union are required. No score threshold,
primary-skill invention or graph propagation. The single-main-question persisted
AnswerSpec limitation is retained without extending content/key schemas.

Hint-assisted and other non-independent observations retain their exact outcomes;
only independent ones enter BKT. Practice/diagnostic/revision flags keep existing
semantics. Completion, playback, self-report, unexecuted judge/code, project and
interview sources are disabled. First committed independent admission reserves the
stable-item slot even when incorrect; it need not be earliest observed. A compatible
accepted-source replay stays idempotent after retirement; new admissions recheck
current eligibility. Previously ineligible operation retries remain side-effect-free.

## Statistical and numerical verification

BKT uses posterior = p*a/(p*a+(1-p)*b), with (a,b)=(1-slip,guess) for correct and
(slip,1-guess) for incorrect; next=posterior+(1-posterior)*transition. Synthetic
parameters p0=.30, t=.10, g=.20, s=.10 are **uncalibrated**. Finite exact parameters
in [0,1], at most 18 effective fractional places; no floats/bools/NaN/infinity.
A fresh local Decimal Context fixes precision 50, ROUND_HALF_EVEN and trap behavior;
quantization to 18 places occurs after every observation. Impossible observations
raise a typed error and roll back the applicable command, without clamping/skipping.

Independent Fraction-based Bayes calculations and integer half-even rounding verify
known examples, sequences, boundary combinations, zero denominators, precision and
long histories. Tests verify each rounded result differs from its exact rational
step by at most half of 10^-18. Repeated correct observations can quantize to exactly
1; this is absorbing with nonzero slip, while an incorrect event at p=1/slip=0 is
impossible. The approved recurrence is preserved and this limitation is explicit.

Five pure synthetic journeys (C=correct, I=incorrect), computed under those parameters:

| Subject | Fresh-item outcomes | Final model estimate |
| --- | --- | --- |
| Python programming | I C C C | 0.961200923787528869 |
| Data structures and algorithms | I I C C C | 0.953042262998524806 |
| Java programming | C I C C | 0.918505210204814948 |
| Full-stack web development | C C I C | 0.895507947477539738 |
| Mathematics/ML fundamentals | I C I C C | 0.871674092934436665 |

Real persisted grading/evidence journeys also cover all five subjects using distinct
skills, fresh stable items and exact answer types. These synthetic checks demonstrate
recurrence/provenance behavior, not predictive accuracy or educational effectiveness.
No calibrated confidence classes, arbitrary intervals or readiness score are produced.

## Replay, revisions, transactions and projections

Order is (occurred_at,event_seq), never sequence as an observation-time watermark.
The canonical fingerprint covers ordered eligible identities, observations, exact
times, sequence and provenance. Incremental processing verifies the prior ordered
prefix before using its probability; late events rebuild. Identical evidence sets
preserve revision/time; no replay emits extra admission/update events. A different
model writes separate estimates, never reinterprets older output. Unrefreshed model
rows are explicitly pending_reconstruction; direct reads reject stale estimates.

Read-only historical reconstruction independently filters observation and recording
cutoffs, labels hindsight, and never overwrites the current row. It does not recreate
unretained historical transaction visibility. Exact compatible algorithm retention
is required. update_skill_estimate explicitly persists a current reconstruction.

Caller-owned READ COMMITTED/savepoints preserve the existing account/catalog lock
order, then one mastery idempotency scope, owned source, model, evidence, estimate,
new mastery outbox. No extra operation locks follow estimate mutation. The shared
grading core preserves standalone commands; the new composed workflow keeps actual
failures atomic across grade/progress/evidence/estimate/outbox. An ineligible skill
observation is a successful legitimate grade with a reason. Backfill is atomic for
its own writes, not retroactively part of an earlier committed grade. Whole-transaction
retry is needed for deadlock/serialization conflicts; stale/invalid inputs need repair.

Only two minimal typed mastery events are registered. They use the existing schema-1 operation-ID/outcome payload and aggregate model UUID,
never raw answers, keys, hidden cases, notes or unrestricted metadata.
No new broker, worker or operational table. Frozen diagnostics expose model outputs,
prior separately, count/diversity/time and factual assisted/other exclusions. Roadmap
composition reads pinned enrollment snapshots and preserves mandatory/optional
membership/targets; no snapshot, schedule or career change and no overall score.

## Bounds and performance

Pages/batches are 1-100. Computations load at most 1,001 rows to detect the approved
1,000-retained-event ceiling, counting excluded observations toward resources only.
Overflow rolls back admission/composed grading; no truncation or timeout increase.
The existing 1s lock/3s statement ceilings remain. Long-term histories will require a
separately approved checkpoint/archive/retention design; this is not an educational
policy. Maximum fixtures use the actual scorer on persisted answer keys with normal guarded
draft/review/publication and assessment/evidence lifecycle writes batched in groups
of 50. No trigger, constraint, runtime fence, identity gate, dataset bound or timeout
was disabled. The measured final boundary observation uses ordinary composition;
fixture setup is excluded from the timings. Histories contain 1,000 independent
observations, and separately 1,000 retained observations with only two eligible.

Measured on AMD Ryzen 7 7445HS (6 cores/12 logical processors), Windows 11 build
26300, Python 3.12.16, Docker Linux 29.10.1 / PostgreSQL 17.12 on loopback. Docker VM
allocation, host background load and cache warmth were not controlled. Each value is
one sample, including the stated service boundary and Python work. Counts are client
SQLAlchemy statements, including savepoints/settings; they exclude internal trigger
SQL. Batched reads contain mostly unknown skills, not 100 fully populated histories.
These are not HTTP p95, concurrency/throughput or production performance claims.

| Workload | Milliseconds | Client statements |
| --- | ---: | ---: |
| Representative start + atomic grade/admit/update, including new session/scope | 989.547 | 352 |
| Incremental backfill, including new session/scope | 450.263 | 184 |
| Ambiguous multi-skill grade/rejection, including start/session/scope | 926.858 | 326 |
| Atomic grade/update at 1,000 independent events, prepared scope/start excluded | 1169.602 | 234 |
| Full read-only replay, 1,000 independent | 243.181 | 12 |
| Admission at 1,000 retained / two eligible, including session/scope | 551.638 | 172 |
| Full read-only replay, 1,000 retained / two eligible | 98.183 | 12 |
| Batched summary, one skill | 36.179 | 13 |
| Batched summary, 100 skills | 38.006 | 13 |
| Pure BKT, 1,000 alternating independent observations | 23.679 | 0 |

The constant 13 statements for one versus 100 skills verifies no per-skill query
fan-out in that read path. The composed write path has substantial existing
scope/validation/savepoint query overhead; no sub-500ms or production SLA claim is
made. Consider measured query consolidation before activation. The raw local artifact
is reports/mastery-benchmarks.json (ignored); all measurements are retained above.

## Verification results

- Frozen setup passed with pnpm 10.34.9 / Node 26.13.0 / Python 3.12.16 / uv 0.13.6;
  lockfiles and manifests unchanged. Existing pinned cached pnpm selected through
  process-local PATH because the default Corepack launcher is broken.
- Frontend lint, types, production build and pnpm audit passed; no known advisories.
- Ruff lint/format passed (148 files); mypy passed (147 source files).
- Collection: 899 unit/engineering and 233 integration identities, retaining all prior
  identities and extending the exact required inventory by 26 mastery identities.
  Identity comparison retains 811 literal unit IDs plus two existing cursor cases
  whose UUID labels regenerate on each collection; those two source tests are
  unchanged. All 207 original PostgreSQL names remain exact members of the inventory.
- Final full unit/engineering gate: **899 passed**, zero failures/errors/skips,
  **68.92s**; JUnit passed. Earlier full passes took 71.95s and 69.00s.
  Installed Python compatibility passed;
  OSV checked 81 locked packages and reported zero packages with advisories.
- Final full isolated PostgreSQL gate: **233 passed**, zero failures/errors/skips,
  **486.77s**, preserving the exact required inventory. Source/permissions, deterministic
  races, history/model/no-op revisions, rollback, migration cycles and both 1,000-event
  workloads passed. The unchanged 600s command and 1s lock/3s statement limits held.
  Every owned run cleaned its containers/network/state; developer volumes untouched.
- Workflow actionlint passed; ShellCheck unavailable on this Windows host.
- Specifications/documentation validation passed during implementation: all 17
  originals, 61 source tables, 103 operations, 110 schemas and 519 links at that point.
- Full pinned secret scan passed: **423 current text inputs**, **670 history text
  inputs / 58 commits**, zero findings; existing exclusions unchanged (24 binary
  exclusions per stage, one current and three history configuration exclusions).
  After recording this result, the unchanged current-input scanner stage verifies
  the final report snapshot; no source/history/scanner configuration changes.
- Final specifications/documentation validation passed: all **17 originals** and
  **519 local links**; tracked plus all new/untracked text whitespace, UTF-8/LF and
  exact 43-file report inventory checks passed. All twelve earlier migrations match
  HEAD; 33 models/thirteen linear revisions/head 0013 verified. Staging is empty and
  branch/HEAD remain feature/mastery-engine / 2c16a814.
- Independent cleanup verification found zero containers/networks for the final
  owned CI project and no runner state. Docker Linux 29.10.1 and quiet Compose
  validation passed without interpolated configuration output. Expected sanitation
  error logs in passing fault-injection tests are not JUnit errors.

Initial development corrections: type checks caught explicit DTO decode typing,
polymorphic event registry annotations, SQLAlchemy result typing and fixture API
names; corrected without suppressing checks. Independent pure tests passed after
fixing a test syntax typo. A Windows default-encoding rewrite affected unchanged
Unicode documentation lines; diff review caught it, original lines were restored and
explicit UTF-8/LF writing adopted. No original source was altered.

The first real PostgreSQL run had 210 passes / 23 failures in 452.78s. It exposed
six remaining tuple-form table-count assertions
and the graph table-set expectation (head now has 34 tables including history). The
other sixteen failures shared the existing outbox JSON constraint: an initially
introduced wider event payload was incompatible with its approved envelope. The fix
reused SyntheticEvent operation-ID/outcome fields and the existing aggregate UUID,
with no outbox schema or permission change. All failed-run containers/network/state
were cleaned. The second run hit the existing 600s command deadline while seeding
1,000 events through repeated full operation envelopes; no assertion summary was
available. Fixture setup was batched with real scoring and all guards enabled,
keeping every resource limit unchanged. The third run passed 232/233 in 445.86s;
the arithmetic benchmark had inherited the short-answer alternatives mode. Its
persisted numerical keys were corrected to exact/no alternatives, and all 1,000 keys
were checked on both correct/incorrect paths before the final 233/233 run. A first
standalone key-check invocation lacked pytest's tests package path; a process-local
path correction resolved it. The initial sandbox CPU query was denied; an approved
read-only retry provided the hardware facts above. No failing check was skipped or
weakened and no exception/limit was relaxed.

## Changed-file inventory

- `README.md`
- `apps/api/src/lockin_api/application/workflows/assessment_engine.py`
- `apps/api/src/lockin_api/application/workflows/evidence_mastery.py`
- `apps/api/src/lockin_api/db/models.py`
- `apps/api/src/lockin_api/intelligence/__init__.py`
- `apps/api/src/lockin_api/intelligence/bkt.py`
- `apps/api/src/lockin_api/intelligence/contracts.py`
- `apps/api/src/lockin_api/intelligence/models.py`
- `apps/api/src/lockin_api/intelligence/service.py`
- `apps/api/src/lockin_api/operations/contracts.py`
- `apps/api/tests/test_assessment_integration.py`
- `apps/api/tests/test_authorization_integration.py`
- `apps/api/tests/test_campus_integration.py`
- `apps/api/tests/test_consent_integration.py`
- `apps/api/tests/test_content_integration.py`
- `apps/api/tests/test_governance_integration.py`
- `apps/api/tests/test_graph_integration.py`
- `apps/api/tests/test_identity_integration.py`
- `apps/api/tests/test_integration.py`
- `apps/api/tests/test_mastery.py`
- `apps/api/tests/test_mastery_integration.py`
- `apps/api/tests/test_operations_integration.py`
- `apps/api/tests/test_roles_integration.py`
- `apps/api/tests/test_student_learning_integration.py`
- `database/migrations/versions/0013_evidence_mastery.py`
- `database/schemas/README.md`
- `database/schemas/domain-ownership.csv`
- `database/schemas/domain-ownership.json`
- `database/schemas/domain-ownership.md`
- `docs/README.md`
- `docs/architecture/domain-foundation/evidence-integrity.md`
- `docs/architecture/evidence-mastery.md`
- `docs/decisions/decision-register.md`
- `docs/engineering/domain-migration-plan.json`
- `docs/engineering/domain-migration-plan.md`
- `docs/engineering/task-005-breakdown.md`
- `docs/engineering/task-005.5D-report.md`
- `docs/engineering/task-005.5D-schema-proposal.md`
- `docs/intelligence/ai-ml-architecture.md`
- `docs/intelligence/knowledge-tracing.md`
- `docs/specifications/TRACEABILITY.csv`
- `scripts/integration.py`
- `tests/engineering/test_mastery_foundation.py`

## Remaining limitations and recommended next task

This remains synthetic and internal with closed runtime grants. No production
calibration/model promotion, richer multi-question/skill authoring, correction/
revocation/erasure activation, provider, code execution, public API, scheduling,
spaced repetition or career readiness scoring. Historical reproducibility depends
on retained code and evidence; finite precision and the engineering history ceiling
have the stated limits. Advisory audits are not security guarantees.

Recommended next task: review evidence lifecycle/correction and long-history policy,
then design the separately approved 0014 revision/report contracts before implementation.
Production calibration requires representative consented data, held-out chronological
student evaluation, calibration/subgroup analysis and explicit model promotion review.
No staging, commit, push, merge, branch change, deployment or external message.
