# Career switching and skill gaps

**Implemented under Task 005.7B S1-S3 authorization.** FR-26, PRD-B040-R04,
FR-03/04/13/14/16 and NFR-01/03/04/06/08. The [report](../engineering/task-005.7B-report.md)
records acceptance evidence. This is a synthetic internal workflow.

## S1. Migration order and ownership

The [database source](../specifications/original/DATABASE.md) rule 4 requires
an expiring, stored, owner-bound preview. The [source schema](../specifications/original/schema.sql)
defines switch_previews. The approved [migration plan](../engineering/domain-migration-plan.json)
swaps the two unimplemented slots. 0016_career_switching follows 0015 and
depends physically on 0004 and 0007. Curriculum is reserved for 0017. The
[ownership inventory](../../database/schemas/domain-ownership.md) records
41 models and 42 tables including Alembic across the implemented chain.

Career owns exactly one new table. The migration uses the seven source fields with these
constraints and guards under DEC-004/005.

| Field | Implemented contract |
| --- | --- |
| id | Database-generated UUID primary key |
| user_id | Required UUID FK to app_users, NO ACTION pending retention approval |
| role_version_id | Required UUID FK to the exact target role_versions row, NO ACTION |
| input_hash | Required lowercase 64-character SHA-256 of canonical authoritative inputs |
| result | Required versioned JSONB object, immutable, at most 32 MiB as database text and canonical bytes |
| expires_at | Required database timestamp with time zone, assigned on insert |
| confirmed_at | Nullable timestamp with time zone, assigned once by the database on consumption |

The table has indexes on (user_id, expires_at, id) and role_version_id.
An invoker guard with a fixed search path blocks edits, deletes and truncate,
except for the single confirmation timestamp transition. RLS has no policies.
Runtime and PUBLIC privileges are denied.
Keep the source user deletion cascade deferred under the existing private-history
policy. Preserve the existing tables, migrations and enrollment transitions.

## S2. Preview lifetime and confirmation identity

The **15-minute** lifetime is synthetic product policy. The insert guard
samples clock_timestamp() once and sets expires_at to that instant plus
15 minutes. Preview.created_at is derived exactly as expires_at minus
15 minutes, preserving the seven-field schema. At equality the preview has
expired. The guard rechecks database time at the consumption write. Expiry
ends authority while retaining history. The 24-hour Operations replay window
is independent.

The internal entry points in application/workflows/career_switching.py are
preview_switch, get_switch_preview and confirm_switch. The synthetic student
scope supplies the actor. SwitchRequest carries the owned
current enrollment ID and expected revision, current and target role and graph
UUIDs, explicit target optional IDs and model UUID. Read current selections
from the immutable enrollment. Require an active baseline and a different
career role, rejecting paused, terminal and same-role requests. Confirm using
the stored preview ID, expected active plan ID or explicit absence, and an
idempotency key. Reject foreign IDs as unavailable. Bind both commands to the
student and canonical request through the existing [Operations contract](durable-operations.md).
Compatible confirmation retries within the window return the original
enrollment ID with replayed=True. The Operations record holds the result
reference and the typed career.switch.confirmed event links preview and
enrollment IDs. A different key for a consumed preview fails with
preview_consumed. Reusing a live key with different inputs fails with
idempotency_conflict.
After expiry of the key, a consumed preview still rejects another transition.
That guard applies to the preview ID alone. The workflow has no permanent
command replay guarantee. Expired and consumed records remain synthetic
history. The lifetime is independent of retention.

## S3. Plan handoff

On switch confirmation, Planning supersedes the matching old active plan **without activating a replacement**.
Require the active plan to belong to the baseline enrollment. A mismatched
relationship or changed active ID rejects the switch. With no active plan,
require explicit absence. Keep task states and prior drafts intact. Old drafts
fail the existing active-enrollment check.

Regenerate the target roadmap using the existing catalog engine. Return the
new enrollment ID for a separate create_plan_candidate command with explicit
planning inputs, followed by ordinary confirm_plan if the student accepts.
This defers the source's immediate replan to a separate student action. It
avoids making a switch depend on availability, a valid horizon or a feasible
schedule. The [Planning service](planning-engine.md) checks both owned enrollment states
and the expected active plan in supersede_for_career_switch. The 0015
active-to-superseded transition remains the database backstop.

## Comparison and provenance

The [student-learning workflow](student-learning.md) delegates enrollment
and exploration to Career. Use the existing snapshot readers
for the baseline and [catalog roadmap](catalog-roadmap.md) for the target.
The preview supplies the comparison without creating a second exploration
record. The existing exploration history remains independent of confirmation.

- Compare included skill UUID sets after prerequisite closure. Report shared
  and added skills by target mandatory or optional status, removed baseline
  skills, changed classifications and exact old/new targets. Distinguish
  selected optional roots from dependencies. Additional prerequisites are
  target prerequisite UUIDs absent from the baseline. Track newly required
  edges separately so a shared skill can acquire a new dependency.
- Preserve all eight semesters, ordered edges, explicit metadata, eligible
  content versions and missing-resource diagnostics. Match only identical
  canonical skill UUIDs. Resource eligibility requires the exact target graph.
- Read [Intelligence summaries](evidence-mastery.md) in sorted batches of at
  most 100 over the included union. For observed estimates, compare the
  persisted probability with the target and return the nonnegative Decimal
  difference at full stored precision. Report meeting or below target as a
  model comparison. Unknown and excluded-only observations have null gaps
  and require assessment. Pending reconstruction has a null gap and requires
  reconstruction. SkillComparison.next_action exposes assess, learn,
  reconstruct or none for the recorded outcome. D1–D5 supply no additional sufficiency threshold for observed
  estimates. Prerequisites use the same distinctions.
- Sum declared target minutes once per UUID. Shared plus added equals total.
  Optional, additional prerequisite, unknown and below-target totals are
  overlapping views of that total. Report declared effort separately from
  actual study time. A remaining-time estimate requires a separately reviewed
  model. Keep revision relevance a read-only skill intersection under
  [revision-doubling-v1](revision-engine.md).

The versioned result contains a frozen, strictly decoded comparison and
a canonical input manifest. The manifest uses catalog fingerprints for
the full pinned inputs and Intelligence canonical JSON and SHA-256 for
composition. It includes owner,
enrollment identity, revision, status and pins, both selections, target
capture fingerprint, model and configuration fingerprint, exact estimate
revisions, observation fingerprints and counts, projected revision identities,
active plan identity or null, and algorithm versions. The catalog fingerprint
uses fixed six-place decimals. The manifest orders UUIDs and uses exact
Intelligence decimal text. The output includes only safe projections and
explicit limitations. Oversized results fail with preview_limit. The 32 MiB
ceiling applies even when individual catalog counts fit. The approved roadmap
contains both the ordered skill list and semester views, so dense resource
mappings can exceed this bound.
Keep existing ceilings of 256 requirements per role, 512 total target content
versions including references, 5,000 vertices, 25,000 edges, 1-second lock
and 3-second statement timeouts.

## Confirmation and verification

Capture the target in a separate caller-owned read-only repeatable-read
transaction. In the read-committed command use the existing ordered student
and reviewer locks, then graph, role and content locks. Reserve Operations
idempotency, lock the owned preview, baseline enrollment and active plan,
and revalidate the exact target and authoritative inputs. Re-enumerate
catalog candidates and reject membership, eligibility or fingerprint changes.
The student lock serializes participating mastery, revision and planning
writers. Catalog membership is an as-of-read check. A newly published
candidate outside the locked set can appear after that read.

The workflow returns typed reasons including preview_unavailable,
preview_expired, preview_consumed, enrollment_inactive,
enrollment_revision_changed, target_unavailable, target_changed,
selection_changed, catalog_changed, observations_changed and plan_changed.
Revalidation checks both the recomputed input hash and the full analysis.

The outer command savepoint encloses Operations reservation, the existing
student-learning discontinuation and enrollment insert, the Planning handoff,
the guarded consumption update, two typed outbox events and Operations
completion. The update sets confirmed_at once under the preview row lock.
That write is the single-consumption decision point. The caller's commit
makes the transition visible. A rollback removes every change, including a
successful write followed by an event failure. Lock timeouts can fail a
competing transaction. A new transaction must revalidate the switch.

The old enrollment is discontinued and retains its exact pins. Activity,
attempts, evidence, estimates, revision history, weekly reports, historical
plans and task states remain intact. Confirming a switch awards no evidence.

The [verification report](../engineering/task-005.7B-report.md) covers the
synthetic transitions, stale inputs, rollback, races and measured bounds.
Public DTOs, endpoints and production activation require separate review.
