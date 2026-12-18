# Task 005.5A source reconciliation before implementation

18 December 2026. The developer explicitly authorizes implementation of migration
0010 and exactly jobs, outbox, idempotency_keys, audit_events and usage_events.
Original SQL/API/PRD/SDD remain immutable reference evidence. This document records
the necessary design decisions before application or migration code is added.
Ownership is `operations`, matching the domain registry; source `ops` is its older label.
No material architecture conflict was found within this authorized synthetic scope.

## Common boundaries

All five tables use shared named lockin metadata. New functions are SECURITY INVOKER
with a fixed search_path. Every table has RLS enabled, no policies/no FORCE and zero
runtime/PUBLIC privileges; no worker role or production activation is introduced.
Nullable user/actor FKs use NO ACTION, replacing source CASCADE/SET NULL. This avoids
implicit mutation/deletion of durable or append-only records before the delegated
privacy workstream approves retention/erasure. It does not define a retention policy.
UUIDs and timestamps are database assigned; services own no commits.

## Jobs and outbox

Preserve UUID identity, optional user linkage, kind/event_type, JSON payload, attempts,
run_after/lease_until, created_at, sanitized error classification, and job result
reference. Source jobs `queued` becomes internal `pending` to match the requested
lifecycle; no public Job API contract is activated or changed. Add max_attempts,
lease_owner, completed_at and updated_at. **Attempts are the monotonically increasing
lease generation**, so a separate redundant fence column is unnecessary. Every claim
increments attempts; no retry/recovery resets it. Job result_ref is a UUID reference,
replacing unrestricted source JSON. Payloads are versioned strict frozen contracts.

Outbox gains the same bounded delivery/lease machinery, with pending/running/delivered/
failed states. Preserve delivered_at, which is non-null only for successful delivery.
Aggregate UUID may be null for events without an aggregate. Stable event UUIDs are
also deduplication keys at consumers; sender acknowledgement cannot eliminate duplicate
external delivery after a crash. No new receipt/delivery table is introduced.

Engineering baseline: batches 1–100, leases 1–300 seconds, max attempts 1–10 (default 3),
retry delay min(300, 5 * 2**(attempt-1)) seconds. These are bounded synthetic policy,
not production throughput or reliability targets. PostgreSQL clock_timestamp controls
eligibility, renewal, fencing, retry/recovery and completion. Claim order is
run_after, created_at, UUID, with FOR UPDATE SKIP LOCKED. Terminal rows are immutable.

Only registered `synthetic.noop` jobs and `synthetic.recorded` events (schema 1) are
implemented. Composition registers future handlers/contracts explicitly; operations
never imports student domain services. No persistent worker process starts. Synthetic
handler/delivery functions execute outside transactions and demonstrate stable-ID
deduplication; durable external consumer idempotency remains the consumer's obligation.

## Idempotency

Replace source user-only (user_id,route,key) PK with (caller_id,operation,key), allowing
explicit stable system caller UUIDs as well as actors. Optional user_id is attribution,
not authorization; if present it must equal caller_id. Scope/key are bounded canonical
ASCII. Preserve request_hash and expires_at. Replace unrestricted response_status/body
with a UUID result_ref. Add state, operation_token, created_at and completed_at.
Only the registered synthetic operation is enabled. No HTTP middleware is implemented.

Begin takes a unique-key/row lock in the caller's transaction. Completed compatible
requests replay; different hashes conflict until expiry. An in-flight competitor waits
within the inherited <=1s lock timeout, then receives a bounded conflict if still busy.
Insert/reuse and protected database changes are one transaction. A deferred constraint
trigger rejects a commit that leaves a running idempotency row. Interrupted transactions
roll back both reservation and operation; no separately committed stuck reservation is
created. Expired completed keys can be reused atomically with a new operation token.
The fixed 24-hour replay window follows the API draft's proposal as a synthetic baseline,
not production retention approval. External side effects cannot be rolled back or
made exactly once by this database mechanism.

Request fingerprints hash compact sorted UTF-8 JSON of a strict allowlisted synthetic
request (schema version, operation UUID and integer quantity). UUIDs are canonical;
no float, raw private request, authorization header or response body is persisted.

## Audit and usage

Audit preserves id/actor/action/target_type/target_id/metadata/created_at and adds
category and correlation_id. Only registered operations/synthetic.recorded metadata
schema 1 is accepted: operation UUID, bounded count and enumerated outcome. No free-text
request, prompt, provider response, token or student content is accepted. A row guard
rejects updates/deletes, including by the ordinary migration owner. Privileged admins
can disable guards; this is not cryptographic tamper resistance.

Usage replaces source coupled input_tokens/output_tokens counters and mandatory
estimated cost with one registered category/unit/quantity per operation UUID. Unique
(operation_id,category) prevents duplicate accounting while allowing separate token
categories for the same operation. Source request_key is replaced by that explicit
identity pair. Provider is synthetic only. Categories: ai_request/request,
input_tokens/token, output_tokens/token, embedding/operation, code_execution/run,
background_processing/millisecond. New categories need explicit reviewed registration.
Discrete units require integral quantities; milliseconds may have six decimal places.
Quantity NUMERIC(20,6), estimated/actual INR cost NUMERIC(18,6), finite and nonnegative;
services reject excess precision before PostgreSQL numeric coercion. Nullable estimated
and actual costs stay separate, and may only attach to ai_request to prevent counting
the same request cost again in token rows. These are synthetic metadata, not invented
provider pricing or measured expenditure. Usage rows are append-only.

No notifications, provider_events, quotas/reservations, pricing, product workflow,
student progress, real accounting, privacy purge or audit export is implemented.
