# Student enrollment and learning progress

Task 005.5B continuation explicitly approves D1–D4 and the three-table 0011 slice.
This document records the combined transaction/lock contract before implementation.
Only synthetic owner-operated fixtures can mint a learning scope. No provider,
production request resolver, runtime grant, operational RLS policy or worker is enabled.

## Exact combined lock and transaction order

1. Capture catalog inputs in a separate caller-owned READ ONLY/REPEATABLE READ
   transaction, using the unchanged catalog capture isolation requirement. Capture
   does not create an enrollment or authorize later consumption.
2. In a clean caller-owned READ COMMITTED transaction, discover the bounded public
   and private-rubric **reference identities only**, current reviewers, graph IDs,
   role parents/versions and content parents/versions. No assessment answers/cases
   or private notes enter the learning scope or persisted snapshot.
3. Lock the union of student and provenance-reviewer app_users in UUID order,
   FOR NO KEY UPDATE. Load the persisted synthetic actor under its already-held
   lock, require active/student/current epoch, then bind the existing physical
   synthetic transaction context before creating any command savepoint.
4. Inside the context and bounded command savepoint, lock graph UUIDs, career-role
   parent UUIDs and role-version UUIDs, content-item UUIDs and content-version UUIDs,
   in that order, sorting within each class. Existing graph->role and
   reviewer->graph->content orders are preserved. Re-discover the identities and
   reject changed plans instead of acquiring a new reviewer/parent out of order.
5. Lock/insert the scoped idempotency record. Compatible completed replays skip
   eligibility-dependent mutation and return the current owned projection marked
   replayed. They do not fabricate an exact original response or authorize media.
6. For a new operation, revalidate current role/graph/publication/provenance/license/
   reference eligibility under the held locks. Enrollment additionally re-enumerates
   current candidate IDs and checks the exact canonical capture fingerprint; reject
   retirement/replacement/changed capture instead of substituting another version.
7. Lock the owned enrollment row, or the student/content-version progress row, then
   apply revision CAS. The held student lock serializes creation of an absent row
   and one-open enrollment. Append minimal registered outbox rows last, complete
   idempotency in the same savepoint, and leave commit/rollback to the caller.

One synthetic learning scope is bound per physical root transaction. It covers a
declared bounded catalog set (up to 512 versions including references); methods cannot
write undeclared content. Its opaque capability is tied to the Session, root and
context lifetime. An arbitrary ActorContext/UUID passed to a learning method conveys
no authority. Trusted Python/DB owners can bypass synthetic boundaries; no production
authentication claim is made. The existing pool-hygiene opt-in remains mandatory.

Reads of owned historical progress do not require current consumption eligibility.
Eligibility in read projections is an as-of-query catalog status, not permission to
resume unavailable media. New consumption must use the protected write scope.
Actor locks persist until the outer transaction ends, even after the context exits.
No separate capture/write transactions are represented as a single atomic operation.

## Approved persistence and semantics

Exactly enrollments/career_explorations (career) and lesson_progress (learning) are
added; expected model count 28/head 0011. Source deviations and D1–D4 are detailed in
the [approved proposal](../engineering/task-005.5B-schema-proposal.md). Original sources
and previous migrations remain unchanged. Runtime/PUBLIC fences remain closed.

Enrollment inputs are immutable version-pinned safe catalog data with a 32 MiB ceiling.
The JSONB envelope stores schema_version=1 and the canonical input JSON as UTF-8 text
in `inputs`. This avoids duplicating the snapshot while allowing PostgreSQL to verify
SHA-256 against the exact canonical text. The codec restores UUID/Decimal types and
rejects noncanonical or extra data. Unused role labels/timestamps are omitted from
canonical algorithm inputs. Compatible algorithm code is required for semantic replay;
capture-time published flags never confer current consumption rights.

One active-or-paused enrollment reserves the student's open slot. Terminal history
is immutable; resume keeps the exact pins. Exploration is append-only preview history,
not a fit model or automatic switch. Standalone Academy progress retains the source
user/content-version composite identity and is independent of enrollment.

Progress uses strict per-kind state <=64 KiB, revision CAS, first/latest/completion
times and distinct-command count. Completion is monotone and self-reported activity.
Video position is separate from exact integer-ms half-open interval union coverage;
updates contain <=128 intervals, stored normalized state <=1024. Explicit completion
requires full reported coverage. Rewinding is allowed; destructive reset is deferred.
No activity proves attention, assessment performance, mastery or career readiness.

Read-only application aggregation composes career snapshots with learning records;
learning never imports career. Resource IDs are deduplicated globally and within
semesters/mandatory/elective subtotals. Empty/missing-resource paths are not fully
completed. Declared effort, resource completion, resource coverage and reported video
coverage remain separate. All metadata is synthetic; no external media is fetched.

Final interfaces, measurements, exact schema and actual verification appear in the
[implementation report](../engineering/task-005.5B-report.md).
