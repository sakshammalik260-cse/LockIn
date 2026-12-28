# Durable operations foundation

Task 005.5A, FR-29/NFR-01/03/06/08. Operations is a root module with five source tables
in 0010: jobs, outbox, idempotency_keys, audit_events and usage_events. Shared metadata
registers 25 models. Operations imports no product-domain implementation; future typed
handlers are wired by composition. No worker, provider, API or product workflow starts.
[Source reconciliation](../engineering/durable-operations-source-deviations.md) records
schema decisions made before implementation; [report](../engineering/task-005.5A-report.md)
records actual checks and limitations.

## Transactions and locks

Every service requires a clean explicit caller-owned READ COMMITTED Session transaction.
Flush pending ORM business changes first. Each command uses a savepoint, preserves
tighter caller settings and bounds lock waits/SQL statements to 1s/3s. No hidden
connection or commit occurs. Caller rollback includes all queue/ledger writes.

Composition acquires required actor/identity lifecycle locks first, then sorted
idempotency scopes (caller UUID, operation, key), approved business-parent locks,
job/outbox UUID locks and append-only ledgers. Existing domain lock orders remain
authoritative. Queue claim/recovery transactions touch one queue only in scheduling
order; do not combine them with unrelated parent locks. Future product integration
must review its combined lock order before activation.

Commit a claim before running a handler/delivery outside the transaction, then fence
acknowledgement in a new short transaction. Never dispatch an uncommitted claim:
rollback can undo its generation. No worker starts at import, migration or lifespan.

## Work, leases and retries

Jobs are pending/running/succeeded/failed/cancelled; outbox is pending/running/delivered/
failed. Payloads, identities, attribution and maximum attempts are immutable. UUID
result references replace unrestricted job result JSON. Outbox retains optional aggregate
UUID and delivered_at, equal to successful completed_at. Terminal rows reject edits/deletes.

Claim due pending rows atomically in `(run_after,created_at,id)` order using FOR UPDATE
SKIP LOCKED. Batch <=100, max attempts 1–10 (default 3), lease 1–300s (default 60).
Attempts increment on every claim and form the lease generation; renewal preserves it
and recovery never resets it. The fence is work UUID + worker UUID + generation.
UPDATE predicates require running state and a strictly fresh matching lease; guards
also reject expired completion/renewal. Reclaim by the same worker still fences old work.
Fencing protects database acknowledgements; it cannot stop an old process or revoke an
external effect. Idempotent handlers/consumers remain necessary after lease expiry.
PostgreSQL clock_timestamp decides all scheduling/lease eligibility and lifecycle times.

Retryable failure before exhaustion returns to pending at database time plus
`min(300,5*2**(attempt-1))` seconds. Exhausted/non-retryable work fails. Recovery locks
expired rows with SKIP LOCKED, applies the same delay or terminal failure, and consumes
abandoned attempts. Only transient/permanent/lease_expired codes persist. Cancellation
clears a pending/running job lease but cannot undo effects already in flight. These
are synthetic engineering bounds, not production reliability/capacity measurements.

## Outbox and idempotency guarantees

Outbox append shares the caller's business transaction. Delivery is **at-least-once**:
a crash after effect but before acknowledgement can duplicate delivery. Consumers must
durably deduplicate stable event UUIDs and make effects idempotent. The synthetic adapter
uses a memory-only receipt set for tests; it is not a production guarantee or broker.

Idempotency PK is (caller UUID, operation, key), supporting actors/system callers;
optional user attribution must match and conveys no authorization. Operation <=100
and key <=128 are canonical lowercase ASCII identifiers. Never embed credentials or
personal data in keys. The only registered request contains schema version, operation
UUID and bounded integer quantity. SHA-256 hashes sorted compact UTF-8 JSON with
canonical UUIDs; no float, private request or unrestricted result body is stored.
Copied/constructed DTOs are revalidated in Python mode before serialization to avoid
boolean-to-integer coercion. Payloads and audit metadata also undergo this validation.

Begin inserts/locks the scope/key; compatible completed requests replay a UUID result,
different hashes conflict. Concurrent callers wait or receive a bounded database_conflict
and may retry. Completion compares token/hash. A deferred constraint trigger rejects
commit with an unfinished reservation, rolling back protected database changes too.
Interruption leaves no separately committed stuck reservation. After 24h, completed
keys can be atomically reused with a fresh UUID token; stale completion is fenced.
That window is a synthetic API-draft baseline, not retention approval. Logical expiry
does not purge rows. Database idempotency cannot roll back external effects.

## Ledgers, permissions and future ports

Audit has UUID/actor/category/action/target/correlation/time plus strict allowlisted
metadata. Only operations/synthetic.recorded and target_type synthetic are registered;
metadata contains schema version, operation UUID, outcome and count 0–1,000,000. Unknown
fields, passwords, tokens, prompts, request bodies and provider responses are rejected.
Ordinary updates/deletes are blocked; privileged admins can disable guards. No
cryptographic tamper resistance, retention, deletion or export is claimed.

Usage categories/units are ai_request/request, input_tokens/token, output_tokens/token,
embedding/operation, code_execution/run and background_processing/millisecond. Finite
nonnegative quantity uses NUMERIC(20,6), integral for discrete units. Separate nullable
estimated/actual INR costs use NUMERIC(18,6) and attach only to ai_request to avoid
counting request cost again on token rows. Excess scale is rejected before SQL coercion.
Unique (operation UUID,category) rejects duplicate accounting. Events/provider are
synthetic; no pricing or actual expenditure claim is introduced.

All five tables have NO ACTION identity FKs, no-policy RLS/no FORCE and zero runtime/
PUBLIC table, column and function privileges. No worker role or new grant is added.
Privacy retention/erasure remains for the delegated privacy workstream. Task 005.8B
registers eight additional schema-version-1 `SyntheticEvent` portfolio/resume
lifecycle events (`portfolio.artifact.created`, `portfolio.artifact.updated`,
`portfolio.artifact.archived`, `portfolio.share.created`, `portfolio.share.revoked`,
`resume.draft.created`, `resume.draft.updated`, `resume.draft.finalized`); all carry
only `{schema_version: 1, operation_id, outcome}` with `aggregate_id` and `user_id`
on `lockin.outbox` and zero PII, tokens, hashes, bodies, URLs or keys. No worker,
broker or external notification provider starts. The existing Operations ports remain the shared boundary.

## Task 005.8C GitHub work

[GitHub integration](github-integration.md) registers `github.sync` with
schema-1 SyntheticJob. The operation UUID references a permanent integration
receipt. Only the scoped handler claims it. Generic job claims exclude this
kind. The default lease is 60 seconds and the permitted range is 1 to 300.
Attempts are fixed at three. An optional minimum retry delay applies only
to this job. The greater of exponential backoff and an accepted hint controls
the database due time. The 0020 guard allows up to 86,400 seconds for this
kind and retains 300 seconds elsewhere. Hints beyond 24 hours cause terminal
failure with a manual_retry summary. A new explicit command is required.
Recovery only processes expired running leases, preserving any prior due
time until the next claim. It can end a job independently. The integration
workflow reconciles that terminal outcome under the owning student lock.

The [approved events](../engineering/task-005.8C-proposal.md) use only
schema version 1, command UUID as operation_id and outcome. The envelope
contains owner and internal connection UUID. No event is emitted on a read,
identical selection, replay, intermediate page or retry. Outbox writes
are atomic with the committed transition. There is no consumer or scheduler.
