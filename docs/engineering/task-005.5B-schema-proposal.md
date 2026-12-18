# Task 005.5B — approved three-table contracts

18 December 2026. **D1-D4 explicitly APPROVED by the implementation continuation.**
This preserves the concrete checkpoint proposal and its source deviations; implementation
and measured verification are recorded in the [report](task-005.5B-report.md).
The canonical JSON input is stored as text in the approved JSONB envelope, as described
in the [architecture](../architecture/student-learning.md).

## Blocking source gap and recommended resolution

Original `enrollments` has only id, user_id, role_version_id, active and started_at
([schema](../specifications/original/schema.sql)). It cannot store optional selections,
an algorithm version, a fingerprint or retained roadmap inputs. Role/graph IDs and a
hash cannot recover a prior catalog candidate set, review eligibility or license policy.
The implemented [roadmap contract](../architecture/catalog-roadmap.md) explicitly requires
retaining complete original RoadmapInputs and algorithm code for exact replay.

**D1 — approved:** add a bounded immutable `roadmap_inputs JSONB` snapshot to
the existing enrollments table, together with explicit graph/selection/version/hash
fields below. Keep migration 0011 restricted to the three already planned tables.
Do not introduce a roadmap table, use a mutable catalog query as historical truth,
or repurpose operational payloads as a hidden snapshot store.

The snapshot is a versioned serialization of the safe catalog input DTOs, including
the complete pinned graph/template, explicit optional choices, exact candidate versions,
as-captured eligibility flags/material digests, license policy and algorithm/ranking
versions. No assessment answers, hidden cases, review notes, prompts or student text.
Its envelope has schema_version=1 and inputs; canonical UTF-8 JSON is capped at 32 MiB
before SQL. Existing graph/role/resource bounds still apply. SQL requires object shape,
envelope version and octet_length(snapshot::text)<=33554432. The codec must preserve
UUIDs, six-place Decimals and existing fingerprint semantics and reject overflow rather
than truncate. The serialized column is internal; student projections omit internal
material/review digests and provenance implementation fields.

Creation checks the snapshot fingerprint against the engine-generated fingerprint.
Pins, choices, algorithm and snapshot never change after insertion. Historical replay
uses retained inputs/code, while current consumption eligibility is checked separately.
A frozen published flag describes capture time and must never reactivate retired content.
This supplies application-level semantic replay, not recovery of unrecorded past catalog
states or educational/authorization guarantees.

## Table ownership and exact approved changes

The migration plan assigns only these three tables to 0011:

| Table | Owner | Proposed identity |
| --- | --- | --- |
| enrollments | career | UUID id PK |
| career_explorations | career | UUID id PK |
| lesson_progress | learning | Composite PK (user_id,version_id), retained from source |

Expected implementation would register **28 domain models**, eleven linear revisions,
one head 0011. The preflight checkpoint left 25 models/head 0010 unchanged; implementation adds exactly the three approved models. No new table is
proposed. All identity/content/role/graph FKs use NO ACTION; no retention/erasure policy
or cascading deletion is activated. Shared named metadata and frozen migration SQL
would follow existing conventions. Every new table would retain no-policy RLS/no FORCE
and zero runtime/PUBLIC privileges. No worker role, provider or public endpoint.

### enrollments (career)

| Field | Proposed contract |
| --- | --- |
| id | UUID PK, database gen_random_uuid |
| user_id | UUID NOT NULL FK app_users |
| role_version_id | UUID NOT NULL FK role_versions, immutable |
| graph_version_id | UUID NOT NULL FK graph_versions, immutable; guard verifies the exact role's pinned graph |
| status | Text active/paused/completed/discontinued; replaces the source active boolean |
| revision | BIGINT >=1, next-revision CAS on each lifecycle transition |
| selected_optional_skill_ids | JSONB array, <=256 unique canonical UUID strings; immutable and validated against the pinned role |
| algorithm_version | Bounded text <=100, exact supported roadmap implementation; immutable |
| ranking_version | Bounded text <=100, exact supported ranking baseline; immutable |
| input_fingerprint | Exactly 64 lowercase hex SHA-256 characters; immutable |
| snapshot_schema_version | SMALLINT, exactly 1 |
| roadmap_inputs | JSONB snapshot described in D1; immutable, <=32 MiB |
| started_at / updated_at | Database TIMESTAMPTZ; first creation and latest lifecycle update |
| completed_at / discontinued_at | Nullable database TIMESTAMPTZ, consistent with terminal status |

**D2 — approved enrollment policy:** one open enrollment per student, where open means
active OR paused. Replace source one_active_enrollment with a unique partial index on
user_id WHERE status IN ('active','paused'). This preserves the single-primary-path
intent and prevents pausing from becoming an implicit career switch. Multiple terminal
historical enrollments remain possible. Exploration never mutates enrollment.

Transitions: active->paused/completed/discontinued; paused->active/discontinued.
Terminal completed/discontinued is immutable. Resume requires the same retained pins,
active eligible account and no conflicting open enrollment; never choose a newer role.
Resume may retain a historical retired template as history, but cannot authorize
consumption of retired resources. Completion is an explicit learner activity declaration,
not verified proficiency, automatic career readiness or a switching workflow.

### career_explorations (career)

Retain source id/user_id/answers/recommendations/algorithm_version/created_at. Require
strict schema-1 object JSON, bounded before SQL, with append-only rows and database time.
`answers` is a minimal selection envelope: exact target role version, optional skill IDs
and optional owned baseline enrollment ID. Do not collect free-text interests or claim
to implement the source's full fit-scoring recommendation engine.

`recommendations` stores exact target/baseline role and graph identities, pinned preview
inputs/algorithm/fingerprint and the deterministic mandatory/optional/shared/additional
requirement comparison. Its total canonical JSON cap is 32 MiB, with existing engine
bounds; reject overflow. Validate ownership and referenced IDs before insertion. Reuse
existing JSON columns for history, without inventing a fourth table. No aptitude labels,
mastery transfer, automatic enrollment or active-path mutation. An exploration preview
does not confer current content eligibility or authorization.

### lesson_progress (learning)

Retain user_id/version_id composite PK and exact content-version FK. No enrollment FK:
the same content can be studied independently in Academy and attributed read-only to
an enrolled roadmap. No language, subject or career hardcoding.

| Field | Proposed contract |
| --- | --- |
| user_id / version_id | UUID composite PK, NOT NULL FKs app_users/content_versions, NO ACTION |
| status | Keep source started/completed; project absence as not_started and started as in_progress |
| revision | BIGINT >=1, optimistic CAS; overflow rejected |
| progress_state | Strict schema-1 per-kind JSONB object, <=65536 canonical bytes, no raw answers/code/notes |
| first_activity_at | Database TIMESTAMPTZ, immutable first accepted activity |
| updated_at | Database TIMESTAMPTZ of latest accepted distinct activity |
| completed_at | Nullable database TIMESTAMPTZ; set once and never cleared by stale/repeated activity |
| activity_count | Nonnegative BIGINT; accepted distinct logical activity commands, not mastery or verified time |

Completion remains monotone. Repeated activity can move a resume marker while retaining
completion. Source has no reset history, so destructive progress reset is deferred;
rewinding playback is permitted and retains prior coverage/completion. No new history
table or fabricated past activity log. Current per-version progress plus first/latest/
completion timestamps is a summary, not a complete event-sourced learning history.

For non-video kinds, use bounded kind-specific ordinal/identifier resume markers
validated against the exact published payload; explicit completion is self-reported
activity. Quiz/problem/interview participation never creates grading or mastery evidence.
All eight kinds use the same ownership/version/lifecycle rules.

## Video semantics approved for this slice

Video progress schema contains kind=video, declared duration_ms, playback_position_ms
and normalized watched intervals. Convert the existing integer duration_seconds to
milliseconds exactly. Reject booleans/floats, negative or reversed intervals, positions
past duration and duration mismatches. Allow forward/backward seeks independently of
coverage. Normalize half-open intervals [start,end), sorted, merging overlap/touching
segments; watched_ms is the exact integer length of their union. Repeated intervals
add no coverage. Return coverage numerator/denominator, avoiding floating-point claims.

Bound each update to 128 intervals and stored normalized state to 1024 intervals, within
the 64 KiB state cap; reject overflow, never silently discard coverage. These are
engineering input bounds, not educational thresholds. Client reports are unverified;
only structural impossibilities and conflicts with declared duration can be established
without an approved playback-clock/speed attestation protocol.

**D3 — approved completion rule:** an explicit completion request plus complete reported
union coverage of the declared video duration. Position alone cannot complete a video.
No invented 90%/95% threshold, playback-speed heuristic, proof of attention or assessment
result. Do not fetch, download, stream or host any external media.

## Operations, authorization and concurrency plan

Keep domain ownership: pure interval/progress logic in learning, enrollment/exploration
in career, catalog snapshots in catalog, and cross-domain composition/aggregation in
application workflows. Do not introduce learning->career or catalog reverse imports.

Reuse the existing transaction-bound synthetic actor foundation from trusted internal
owner-operated fixtures, with persisted student role, active status/epoch checks and
owner comparisons. A UUID or constructible ActorContext alone is not identity proof.
Do not activate production resolvers, RLS policies, private grants or providers.

Register narrowly typed learning idempotency requests with the existing operations
mechanism; hash all semantic fields, including target content version, expected revision,
position/intervals or completion intent. Keep the original synthetic operation valid.
On compatible replay, skip mutation and counters; return an explicitly replayed current
owned projection using the stored UUID reference, not an invented original response body.
Different payloads with the same key conflict. Revision CAS rejects out-of-order writes;
coverage union and completion remain monotone. A backward seek with a current revision
is valid. All mutations and idempotency completion share a caller-owned transaction.

Register only justified lifecycle outbox kinds, such as enrollment-created and first
resource-completed, using the existing minimal versioned reference envelope. No playback
heartbeat events, arbitrary operational JSON, private notes or extra operational table.
Emit completion only on its first transition. No persistent worker or external delivery.

The existing catalog loader requires READ ONLY/REPEATABLE READ, while mutation ports
require READ COMMITTED. Keep catalog capture explicit, then revalidate exact pins and
current learning eligibility in the protected write workflow; do not weaken either
existing transaction contract. Before implementation, finalize the combined actor,
catalog/provenance, idempotency and resource lock order against existing module orders.
Capture/read and write transactions must not be represented as one atomic transaction.

## Historical content and roadmap aggregation

Retired/replaced content remains an exact historical reference. New learning commands
require current governed eligibility; a prior completion is not copied to replacement
versions. Read history without exposing answers, hidden cases or reviewer notes, and
label unavailable versions. Paused/terminal enrollment does not prohibit independent
eligible Academy learning by the owning eligible student.

Use retained roadmap inputs for eight-semester membership and declared skill effort.
Load progress for the bounded exact resource-version set in batches; deduplicate shared
resources globally and within each subtotal. Report completed/unfinished resources,
mandatory/elective attribution, per-skill resource coverage, resume candidates, unique
activity counts and reported video coverage. Non-video observed study time remains
unknown; declared effort is not actual learning duration.

**D4 — approved indicator semantics:** provide factual all-pinned-resources-completed
and resource-coverage counts, explicitly labelled as catalog activity. Catalog candidates
are not a reviewed mandatory lesson sequence. Do not infer that completing one candidate
masters a skill or that all candidates form a validated curriculum. Missing-resource
skills stay uncovered; with missing coverage, do not mark the path fully covered.
Enrollment completion is explicit, not an automatic mastery/readiness score.

## Verification scope (approved)

Preserve all 666 unit/engineering and 160 exact PostgreSQL identities, extend the exact
inventory, and run every requested quality gate. Add real PostgreSQL ownership, lifecycle,
CAS/idempotency races, retired/replaced version, rollback, permission/provisioning and
migration-cycle cases. Add interval/seek/deduplication and domain-independent Python,
DSA and full-stack synthetic journeys; these are not production curricula. No skips,
threshold shortcuts, arbitrary race-test sleeps, source edits or new dependencies.

The implementation continuation explicitly approved D1-D4. The 0011 revision and
internal workflows now implement this bounded slice. See the implementation
report for actual verification; no production activation follows from this approval.
