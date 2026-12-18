# Task 005.5B implementation report

18 December 2026. D1-D4 explicitly approved in the implementation continuation.
Implementation and verification are complete locally on `feature/learning-progress`. No staging, commit, push, merge or branch change.

## Approval and scope

Preflight started clean at `72dadee5` (durable-operations PR #28 merged;
`4d70085b` in ancestry), with 25 models, ten revisions/head 0010. It collected
666 unit/engineering and 160 PostgreSQL identities, without executing those suites.
The original enrollment shape could not retain historical inputs, so the checkpoint
stopped before persistence. The continuation explicitly approves D1-D4 of the
[proposal](task-005.5B-schema-proposal.md); this report supersedes its paused status.
All 17 original specifications remain evidence. No reference SQL/Python was executed.

Exactly `0011_learning_progress`, down revision `0010`, adds three tables:
28 registered models, eleven linear revisions, one head 0011. Previous migrations
remain unchanged. All foreign keys use NO ACTION. All three tables have no-policy
RLS without FORCE and zero runtime/PUBLIC grants. Functions are SECURITY INVOKER
with fixed search_path and no runtime/PUBLIC EXECUTE. Reprovisioning removes table
and column grant contamination. No public API, frontend, provider, worker, production
content, real student record or dependency was added.

## Final schema and source deviations

The [approved schema](task-005.5B-schema-proposal.md) contains the column-by-column
review. Actual registered models and frozen migration are the implementation:

| Table / owner | Implemented fields and guarantees |
| --- | --- |
| enrollments / career | UUID id, user_id, role_version_id, graph_version_id; status active/paused/completed/discontinued; positive BIGINT revision; selected_optional_skill_ids JSONB; algorithm_version/ranking_version; SHA-256 input_fingerprint; snapshot_schema_version=1; immutable roadmap_inputs JSONB; started_at/updated_at/completed_at/discontinued_at. Partial unique user index covers active OR paused. Lifecycle, immutable pins, terminal history, timestamps, selected electives, fingerprint and 32 MiB envelope guards. |
| career_explorations / career | UUID id, user_id; schema-1 answers <=8 KiB containing chosen IDs only; schema-1 recommendations <=32 MiB containing safe snapshot, fingerprint, owned baseline ID and structural comparison; algorithm_version; server created_at. Append-only. No arbitrary student text, inferred aptitude or automatic enrollment. |
| lesson_progress / learning | Composite PK user_id/version_id; source statuses started/completed (DTO in_progress/completed; absent row means not started); positive BIGINT revision/activity_count; strict schema-1 progress_state <=64 KiB; first_activity_at/updated_at/completed_at. Exact version, monotone coverage/completion, server times, next-revision/count guards. |

The source active boolean becomes the approved lifecycle; the source uniqueness becomes
one open active-or-paused slot. Snapshot/pin/version columns, progress state/counters/
timestamps and lifecycle guards are approved extensions. Source CASCADE deletion becomes
NO ACTION; destructive reset/retention/erasure activation remains deferred. Career owns
enrollment/exploration while learning retains progress; the original source labels and
61-table definitions remain preserved in the registry. No fourth table was introduced.

## Transactions, ownership and replay

The [combined lock order](../architecture/student-learning.md) was written before
implementation. Capture remains a separate READ ONLY/REPEATABLE READ transaction.
A clean caller-owned READ COMMITTED mutation discovers bounded reference identities,
locks the sorted union of student and provenance reviewers, validates active persisted
student/epoch, binds the existing opt-in physical synthetic context before savepoints,
then locks graphs, career parents/versions and content parents/versions in order.
A rediscovery mismatch rejects the plan. Idempotency precedes owned enrollment/progress
row locks; outbox rows are last. Locks persist to outer transaction end; no hidden commit.
New enrollments revalidate exact current capture, role/graph/publication/provenance/
license/reference eligibility. Retirement/replacement between capture and write fails
rather than substituting newer versions. These two transactions are not atomic together.

Only the owner-operated synthetic factory mints the Session/root/lifetime-bound learning
scope. Passing an arbitrary ActorContext, copied capability or client UUID does not
confer learning authority. Existing pool hygiene is mandatory and context values clear
on exit. This trusted fixture composition is not production authentication or RLS.
Every owned query includes user_id; foreign rows remain unavailable.

One active-or-paused enrollment reserves the open slot; pause never permits implicit
switching. Resume preserves pins. Active can pause/complete/discontinue; paused can
resume/discontinue. Terminal history cannot change. Completion is an explicit activity
declaration, independent of proficiency. Exploration generates a preview and compares
mandatory, selected optional, shared, additional and removed requirement closures without
changing the baseline enrollment. The returned immutable preview includes the generated
eight-semester roadmap; get_exploration reads an owned historical preview. Available
careers are a bounded joined projection.

The operations layer accepts an explicit immutable typed request catalogue; it imports
no learning/career module. Request hashes include target, action, expected revision and
all relevant capture/video/marker fields; equivalent normalized interval reports hash
equally. Compatible replays return the current owned DTO marked replayed, rather than
claiming the original response. Counts, timestamps, events and coverage do not change.
The existing operations replay lifetime/expiry contract still applies; no indefinite
replay retention is promised. Only enrollment-created and first resource-completed
outbox events are registered, carrying schema version, typed operation UUID and outcome,
plus existing typed user/aggregate references. No heartbeat, raw code, prompts or notes.
Caller failure rolls enrollment/progress, idempotency and events back together.

## Learning activity and summaries

All eight content kinds work standalone without enrollment and without language/career
branches. Lesson resume markers count worked examples; quiz/problem markers count public
examples; visualizer markers count declared values; paper markers count sections; project
markers count milestones; interview markers count question references. Markers are bounded
positions, not scores. Non-video completion is an explicit declaration. Repeated new
commands increment activity once; stale revisions and out-of-order writes fail. Reset
is deferred. DTOs omit private keys/cases/reviewer notes and all inferred mastery fields.

Video duration is immutable published seconds converted to integer milliseconds (maximum
604800000 ms). Position is independent of coverage and may move backward/forward.
Reports contain at most 128 half-open [start,end) intervals, with integer endpoints,
0 <= start < end <= duration. Sort and merge overlapping or touching ranges; union
length is sum(end-start), without double-counting replay or overlap. Stored canonical
state has at most 1024 intervals and <=64 KiB; excess fragmentation fails with no
truncation. Seeking to the end reports zero watched time unless intervals are supplied.
Completion requires an explicit request and full reported coverage; it remains monotone.
Reports are unverified activity, never proof of attention or understanding.

Roadmap summaries replay owned retained inputs with the compatible algorithm, then batch
owned activity and current availability. They expose eight semesters, per-skill resource
counts, mandatory/selected-optional activity, global completed/unfinished resources,
resume IDs, declared effort and reported video milliseconds. Shared resource IDs are
sets globally and within each semester/subtotal. Mandatory/optional sets may overlap;
the shared count exposes that overlap and their totals must not be added. Empty paths
and any skill missing pinned resources prevent a misleading fully-completed indicator.
Current coverage is separate from capture-time curriculum coverage and historical
completion; declared effort is separate from activity counts and video union time.
No assessment performance, mastery, readiness score or adaptive schedule is inferred.

History uses bounded keyset pages (up to 100) and batched eligibility, without per-resource
queries. Resume pages scan a bounded set before current-eligibility filtering; a sparse
page can have a continuation cursor. Reference closure is bounded at 512 versions;
overflow rejects rather than silently dropping dependencies. Current read eligibility
is an as-of-query projection. Protected writes always revalidate consumption.

Retired/replaced content remains exact-version history and never transfers completion
to a replacement. It is excluded from new consumption/resume. Compatible old-key replay
can read an owned historical DTO marked currently ineligible without authorizing media.
Retained published flags are capture-time facts. Semantic replay requires retaining the
compatible roadmap/ranking implementations; unavailable algorithm versions reject.

## Snapshot measurements

The JSONB schema-1 envelope contains canonical input JSON as text in `inputs`, enabling
PostgreSQL SHA-256 verification against exact bytes without a duplicate snapshot column.
The codec validates strict shape, semantic bounds and canonical re-encoding; UUIDs stay
canonical and Decimals retain exact six-place semantics. Unused role labels/timestamps/
revision counters are omitted consistently with existing input fingerprints. Both the
canonical bytes and escaped envelope must fit 33554432 bytes before SQL; the database
CHECK also measures the JSONB text envelope. No private bodies or answer keys are retained.

Single-run local synthetic measurements, not throughput guarantees:

| Fixture | Canonical bytes | Escaped envelope bytes | Encode ms | Decode ms | Roadmap replay ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Representative pure template (9 requirements, 8 edges, 0 resources) | 2477 | 2762 | 0.93 | 1.63 | 2.27 |
| Maximum structural port bounds | 24301681 | 25808800 | 3998.08 | 3853.60 | 11437.53 |

The maximum fixture has 5000 graph vertices, 25000 edges, 256 requirements (255 selected
optional), 512 resources, 256 taught mappings and prerequisites per resource, 64 asset
licenses per resource, maximum numeric metadata and 32 allowed 200-character license
identifiers. It is a codec/engine upper-bound fixture; protected enrollment retains the
existing narrower four-license synthetic governance policy. It is not production content
or a fully populated maximum PostgreSQL catalog benchmark. Python allocations, canonical
text, escaped JSONB text, parsed objects, decoded DTOs and replay output can coexist;
32 MiB is a persisted-envelope bound, not a process-memory bound or a latency SLA.
The maximum envelope adds about 1.51 MB escaping overhead over canonical text; repeated
exploration snapshots add storage per preview. No snapshot compression ratio is promised.
A real synthetic catalog snapshot measured 1844 bytes as JSONB text and 1692 bytes
for pg_column_size in PostgreSQL (one run; physical index/tuple/TOAST overhead excluded).
The database rejected a >32 MiB insert at ck_enrollments_snapshot_bound. Compression
and physical size vary; these fixture values are not storage capacity estimates.

## Representative synthetic journeys

The Python programming, data structures/algorithms and full-stack web development
parameter cases each publish synthetic lesson/video fixtures, start a lesson, persist
an example marker, explicitly complete it, report the first 60000 of 120000 video ms,
and return that exact video as a resume candidate with two owned history rows. They
exercise the same subject-independent mechanism; their labels are test scenarios,
not reviewed curricula, educational outcomes or production lessons. Eight-kind cases
also exercise independent quiz/problem/paper/project/interview/visualizer declarations.

## Verification

| Gate | Actual result |
| --- | --- |
| Frozen development setup | Passed pnpm frozen install and locked uv sync using pinned toolchain |
| Frontend | Passed lint, generated route types, TypeScript, production build; audit: no known vulnerabilities |
| Backend | Passed Ruff lint/format, mypy (127 sources), 775 unit/engineering tests in 79.77 s, JUnit zero skips, installed package compatibility; OSV checked 81 locked packages with zero advisories |
| Isolated PostgreSQL | Passed 196/196 in 288.56 s; zero failures/errors/skips; exact identity gate passed; migrations, vector, roles/cache/readiness and owned cleanup verified |
| Workflows | Passed actionlint; ShellCheck unavailable (reported by existing tool) |
| Secrets | Passed frozen source/history scan: 399 current and 589 historical text inputs across 52 commits; no scanner exceptions added |
| Specifications/docs | Passed all 17 original hashes, 116 traceability rows, 477 local links, zero credential-pattern hits; final documentation rerun also passed |
| Whitespace, identities and immutable inputs | Passed tracked and all 15 untracked source whitespace checks; all 666 prior unit/engineering and 160 PostgreSQL identities preserved; 28 models, eleven revisions/head 0011; no owned CI state remains |

Initial failures and corrections: the first isolated run produced 154 passes, six
outdated final table-count assertions and 31 setup errors after the 512 MiB tmpfs filled
(the first setup error was translated persistence_conflict; later errors were DiskFull).
The runner removed all its owned containers/network/state. Final schema assertions were
updated to 29 total tables without changing test identities or relaxing behavior checks.
The second full PostgreSQL run passed 193/196, with three test-fixture/assertion
failures: deleted-account setup incorrectly called the deliberately non-deleting identity
port; the ad-hoc history statement ceiling excluded existing actor/savepoint overhead;
and the duration error-code expectation was wrong. The terminal account fixture now uses
existing owner-only synthetic SQL, and history checks require exactly 15 statements per
page for either one or two resources, testing constant batch behavior. The expected
stable video error code is corrected. No application guard was weakened. The third run
passed all 196 cases in 294.69 seconds and cleaned its owned state. Final contract review
then added the generated immutable roadmap to exploration results and an owned historical
preview reader; the fresh final suite passed all 196 in 288.56 seconds. The final
backend repeat passed 775 unit/engineering cases in 79.77 seconds, including the
strengthened oversized-serialization check, with zero failures/errors/skips. The
secret scan ran with sources frozen; only verification metadata in this report was
finalized afterward.
The CI-only tmpfs ceiling increased to 2 GiB; no image pin, developer storage, grants or
gate was weakened. An initial maximal codec fixture used a 201-character license and
correctly failed; it was corrected to the documented 200-character bound. One ad-hoc
pytest invocation encountered an unwritable pre-existing cache with warnings-as-errors;
rerun used the required no-cache mode. Early lint/type findings were corrected. On this
Windows host, the default Corepack shim was unavailable; process-local PATH selected
pinned pnpm.cmd. Shared uv cache access required execution outside the workspace sandbox.
No tooling restriction was hidden or counted as a pass. Audits are advisory database
checks, not guarantees of safety. No remote workflow success is claimed.

## Changed-file inventory

46 source/documentation files changed (including this report). Existing test files
only update expected current schema/head/counts and the new exact table names; all prior
non-integration source text and test function signatures/decorators remain unchanged.
Ignored reports/build output are not source deliverables.

- `README.md`
- `apps/api/src/lockin_api/application/workflows/catalog_roadmap.py`
- `apps/api/src/lockin_api/application/workflows/roadmap_progress.py`
- `apps/api/src/lockin_api/application/workflows/student_learning.py`
- `apps/api/src/lockin_api/career/__init__.py`
- `apps/api/src/lockin_api/career/models.py`
- `apps/api/src/lockin_api/career/service.py`
- `apps/api/src/lockin_api/catalog/roadmap.py`
- `apps/api/src/lockin_api/catalog/roadmap_snapshot.py`
- `apps/api/src/lockin_api/db/models.py`
- `apps/api/src/lockin_api/learning/models.py`
- `apps/api/src/lockin_api/learning/progress.py`
- `apps/api/src/lockin_api/learning/progress_contracts.py`
- `apps/api/src/lockin_api/operations/contracts.py`
- `apps/api/src/lockin_api/operations/service.py`
- `apps/api/tests/test_authorization_integration.py`
- `apps/api/tests/test_campus_integration.py`
- `apps/api/tests/test_consent_integration.py`
- `apps/api/tests/test_content_integration.py`
- `apps/api/tests/test_governance_integration.py`
- `apps/api/tests/test_graph_integration.py`
- `apps/api/tests/test_identity_integration.py`
- `apps/api/tests/test_integration.py`
- `apps/api/tests/test_learning_progress.py`
- `apps/api/tests/test_operations_integration.py`
- `apps/api/tests/test_roles_integration.py`
- `apps/api/tests/test_student_learning_integration.py`
- `compose.ci.yaml`
- `database/migrations/versions/0011_learning_progress.py`
- `database/schemas/README.md`
- `database/schemas/domain-ownership.csv`
- `database/schemas/domain-ownership.json`
- `database/schemas/domain-ownership.md`
- `docs/README.md`
- `docs/architecture/catalog-roadmap.md`
- `docs/architecture/domain-boundaries.md`
- `docs/architecture/student-learning.md`
- `docs/decisions/decision-register.md`
- `docs/engineering/ci-cd.md`
- `docs/engineering/domain-migration-plan.json`
- `docs/engineering/domain-migration-plan.md`
- `docs/engineering/task-005.5B-report.md`
- `docs/engineering/task-005.5B-schema-proposal.md`
- `docs/specifications/TRACEABILITY.csv`
- `scripts/integration.py`
- `tests/engineering/test_learning_foundation.py`

Existing migrations 0001-0010, original specifications, manifests, lockfiles, image
versions/digests, runtime routes and global configuration are unchanged. The sole
infrastructure change is the isolated PostgreSQL tmpfs size ceiling described above.

## Remaining limits and next task

This is an internal synthetic foundation with closed runtime access. Production identity,
request provenance, privacy/consent activation, purpose-specific retention/erasure,
authenticated public APIs, RLS/grants, workers and delivery need separate reviewed scope.
No grading, actual code execution, mastery/evidence, readiness, reset/switching, external
media ingestion or student interface is implemented. Huge snapshots have measured CPU/
memory costs; no production capacity or indefinite algorithm retention is promised.
Recommended next domain implementation: the planned 0012 assessment-run foundation,
preceded by review of original attempt/code-run contracts and grading trust boundaries.
It should consume exact versions and keep activity separate from verified assessment.
