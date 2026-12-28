# Task 005.8C approved decisions

**Approved.** G1-G7 apply only to synthetic fixtures. Full G2 and no automatic mapping are binding.
The [architecture review](../architecture/github-integration.md) documents
source support. The [migration plan](domain-migration-plan.md) lists all four
tables for 0020. The final section records the approved DDL and superseding
conditions.

## G1. Account identity and lifecycle

Keep both source tables under Integrations. Preserve UUID keys and uniqueness
on `(user_id, provider)` and `(integration_id, provider_repo_id)`. Replace
source CASCADE with NO ACTION to protect historical references. Use invoker
guards with fixed search paths, no-policy RLS and zero PUBLIC or runtime grants.

Constrain `provider` to `github`, `source` to `synthetic_fixture_v1`,
`encrypted_token_ref` to NULL and `scopes` to a non-null empty array.
Production secret references and scopes require separate review.

Add a non-null opaque `provider_account_id`, globally unique per provider
including revoked rows. Compare byte-exactly. Store current login, observation
time, database creation/update times, positive revision, `consent_event_id`,
`consent_revision` and `consent_policy_version`. Bind the trusted fixture
subject to an existing student UUID under the current same-owner
`github_integration` grant. A login change preserves identity. Reject other
claims without revealing the owner. Email, login and display name convey no
authority. Keep authentication mappings separate.

An explicit connection command expresses intent. No row means unconnected.
A live row has null `revoked_at`. Disconnect is terminal and invalidates
pending work. Allow a narrow owner-only revocation path without current consent
even during suspension or deletion pending. A student may explicitly reauthorize
the same live subject against a new grant after returning to active status.
Increment revision, invalidate prior work and require fresh selection and
observation. No transfer, account swap or relink after disconnection.
Reconnection and erasure need separate review.

## G2. Persistence scope and command identity

The developer selected full scope. The original tables support current selected
repository
metadata but lack independent activity and attempt history.

The approved extensions are `github_commands` for permanent command receipts
and sync outcomes and `github_activities` for attributable activity. The
registry keeps them separate from the 61 original tables. The rejected
source-only alternative would have omitted durable history and activity.
Four new models yield 52 models and 53 tables including Alembic. G5 extends
an existing table.

Use unique `(user_id, command_id)` receipts with action,
canonical SHA-256 request fingerprint, connection reference, expected revision,
consent binding, result UUID, timestamps and outcome. Sync receipts pin the
Operations job UUID, selection revision, starting checkpoint and successful
ending checkpoint. Store bounded attempt summaries (generation, time and
normalized outcome only). Operations owns leases and attempt counts. Check
authorization before exact replay. Changed requests conflict. Replay cannot
restore access or repeat a transition. The 24-hour idempotency window serves
short retries only. The connection stores the current selection
revision and last successful checkpoint. Receipts preserve prior boundaries.
A new sync may start only after the prior job is terminal. Commands use
expected revisions and explicit operation IDs.

## G3. Selection, metadata and attribution

Require explicit selection and affirmative access. Default to public metadata.
Private metadata needs separate opt-in per repository. Deselect by disabling
the link, invalidating the checkpoint and fencing work. Suppress access after
a visibility change to private without opt-in, unknown visibility or confirmed
access loss. Incomplete pages cannot establish deletion. Recheck access before
new projections.

Keep `provider_repo_id` and `synced_at`. Add selection state, private opt-in,
positive revision, UTC observation time, source fingerprint and versioned
metadata limited to owner subject ID, name, validated HTTPS URL, visibility,
optional description, language labels, fork and archive flags and provider
creation/update timestamps. Separate observation and database sync times.
A confirmed loss of access invalidates eligibility even when an entire sync
cannot complete. Commit that denial as a separate fenced transition without
advancing the checkpoint or exposing additional metadata.
Renames preserve identity. Ownership requires exact subject equality. A fork
is an independent flag. A repository may be owned, contributed to, both or
merely observed.

Use unique `(repository_link_id, kind, provider_activity_id)`
with an owner-checked reference through the connection. Record subject, source,
occurrence and observation times, attribution, state, fingerprint and revision.

- **Commit** uses stable commit ID and distinct nullable author and committer
  IDs. Report authored and committed separately on exact matches. Missing IDs
  are unattributed. Ignore records solely attributable to others. Unattributed
  fixtures produce neither personal claims nor stored contributions.
- **Pull request** uses stable provider ID and exact submitter ID. State is
  open, closed unmerged or merged. A merged claim needs explicit merged state
  and valid merge time. This describes the submitted request's outcome. It
  conveys no merge actor. Reject contradictory states and merge regressions.

Reject changes to immutable attribution and occurrence time. Compare trusted
fixture observation times. Older is stale, equal time and identical canonical
content is a no-op, equal time with different content is a conflict. Accept
only strictly newer valid mutable data. Keep current records and chosen
portfolio snapshots. Exclude issues, reviews, creation events, code volume,
stars, forks and inferred impact as personal activity.

## G4. Synchronization and limits

Use a typed fixture adapter for account, repository and activity responses.
Bind each page to the subject, scope, observation time and a single snapshot.
Include items, continuation, completeness marker and optional final checkpoint.
Return typed rate-limited, transient or permanent errors with bounded retry
hints. No credentials, network transport, unrestricted response or worker.

Reserve one live sync per connection under the student lock. Start without a
checkpoint. Incremental work uses the last successful checkpoint for the exact
connection and selection revision. Selection changes and reauthorization reset
it. Keep page continuations in memory. Deduplicate exact repeated records.
Reject cursor loops, scope mismatch, conflicts, missing completion markers and
stale results. Only a complete bounded window can advance the checkpoint.
Retry from the last committed checkpoint. Reject oversized windows explicitly
and require smaller windows. Never truncate or persist a partial page.

Use caller-owned READ COMMITTED transactions and savepoints. Lock student,
sorted idempotency scopes, connection, selected rows in stable order, job and
outbox, then append-only records. Commit claim before fixture fetch. Recheck
student role, status, epoch, grant ID/revision/policy, connection and selection
revisions, starting checkpoint and fresh worker/generation/lease fence before
bulk writes. Apply reconciliation, receipt, checkpoint, completion and event
atomically. Rollback, expired lease, withdrawal, suspension or disconnect
prevents new data and success emission. Resolve cancellation or retry in a
separate fenced transaction. External delivery can repeat.

| Boundary | Proposed value or reused rule |
| --- | --- |
| Accounts | One per student under source uniqueness. Disconnection reserves the subject. |
| Pages | Reuse 1–100 records per page, default 20. Allow 10 pages total per operation, up to 1,000 combined repository and activity items including duplicates. |
| Input | Allow 256 KiB decoded UTF-8 per page and 2.5 MiB per operation including envelopes. Reject unknown fields, malformed timestamps, NUL and oversized input before writes. |
| Metadata | Allow 128 ASCII bytes per opaque ID, 100 characters for login, 200 for name, 2,000 for description, 2,048 for URL, 32 unique language labels of 64 characters each and 16 KiB canonical metadata per repository. |
| Cursors | Allow 512 ASCII bytes per non-secret fixture continuation or checkpoint. Local lists use owner-scoped keyset pagination by immutable `(created_at, id)`, 1–100 rows, default 20. |
| Retry | Reuse Operations default 3 attempts, maximum 10, lease 60s (1–300s), delay in seconds of `min(300, 5 * 2**(attempt - 1))`. Use the later of that delay and fixture retry hint. Require manual retry for hints over 24 hours. No assumed vendor quota. |
| History | One receipt per command, at most 10 attempt summaries per sync. The three-attempt job uses at most three. No total cap or deletion schedule. Reuse 1s lock and 3s statement ceilings and 8 KiB Operations payload limit. |

The original DATABASE.md recommends three attempts. For this job use three
as the fixed maximum within Operations' existing ceiling. The current
`fail_job` uses only its own delay. To honor a valid retry hint, approve an
optional bounded minimum delay for this job in the Operations owner service,
using the same fenced update and existing defaults for other callers.
Map rate limits and temporary errors to transient. Treat malformed, excessive
or permanent failures as terminal. Recovery must preserve any accepted delay.

## G5. Portfolio and resume

Add one optional immutable, typed GitHub snapshot to `portfolio_artifacts`
in 0020, exclusive of existing source pointers. Projects validates the
same-student Integrations projection and pins connection, subject, repository
ID, optional activity ID and kind, observation time, source revision,
fingerprint, attribution, selected facts and fixture origin. Limit to 16 KiB
canonical bytes. Add server-derived `external_metadata` provenance and
`synthetic_github_observation` verification basis. Update guards through
0020 only. The original API enum needs future review.

Require explicit selection. Keep linked artifacts private and block sharing
even for public repositories. Preserve the pinned reference after rename or
disconnect. Deny fresh projections after consent, access or connection loss.
Retention remains open under DEC-003.

Use a separate read-only factual preview with at most 64 selected owned artifacts
and 128 KiB canonical output. Recheck eligibility and exact source revision under
the student lock. Reject stale sources and require explicit reselection. Describe
ownership, authored commits, submitted or merged requests, language labels and
selected showcases only when pinned facts support them. Label every item synthetic.
Exclude employment, experience duration, expertise, users, revenue, impact,
performance gains and independent verification. Preserve `ResumeBody` v1,
`resume-generate-factual-v1`, exports and finalized versions. Persisting
GitHub facts in a resume would need a separate schema and algorithm version,
explicit opt-in conversion, old-body validation and unchanged historical hashes.

## G6. Skill associations

No automatic mapping is approved. Future mapping would require a reviewed immutable
fixture mapping exact language labels to stable Catalog skill UUIDs in a pinned
graph. Report the mapping version, label and skill UUID as a descriptive
association. Leave unknown and ambiguous labels unmapped. No aliases, fuzzy
matching, percentage thresholds, classifier, mastery, readiness or score changes.

## G7. Operations registration

Register a `github.sync` job with schema-1 `SyntheticJob` referencing the
receipt UUID. Register typed idempotent requests for connect, reauthorize,
selection, disconnect and sync with schema version, command UUID, action and
canonical fingerprint. Keep provider fields out of Operations.

Each proposed event uses schema-1 `SyntheticEvent` with operation UUID and
outcome. The envelope carries the internal connection UUID and existing owner
attribution. Emit once per committed transition, never on reads, replay,
unchanged selection or rollback.

| Event | Transition | Outcome |
| --- | --- | --- |
| `github.connection.created` | First link | `succeeded` |
| `github.connection.reauthorized` | Explicit new grant binding | `succeeded` |
| `github.selection.changed` | Effective selection change | `succeeded` |
| `github.connection.disconnected` | First revocation | `cancelled` |
| `github.sync.completed` | Complete result and checkpoint committed | `succeeded` |
| `github.sync.failed` | Permanent failure or attempts exhausted | `failed` |
| `github.sync.cancelled` | Invalidated work reaches terminal cancellation | `cancelled` |

No page or retry events, consumers or automatic downstream effects. Use the same command UUID
for the receipt and event operation ID. Emit a terminal result once under the
receipt lock. When Operations recovery exhausts the lease, reconcile the
terminal job before admitting another sync. Only the registered handler may
claim GitHub work.

## Verification requirements

Add required integration identities to platform for connection, consent,
synchronization and Operations, and learning for cross-domain projection.
Preserve the exact existing inventory and four-batch partition. Exercise the
[acceptance matrix](task-005.8C-report.md), owner guards, permissions, rollback,
concurrency and isolated migration cycles. Measure database-only timings,
SQL counts and lock duration through outer transaction completion separately
from fixture fetch, comparing small and maximum batches for query growth.

## Approved full-scope DDL contract

The developer approved G1-G7 with full G2, the no-mapping G6 option and
the explicit 005.8C conditions. This approval supersedes the alternatives
above. Revision `0020_github_integration` follows `0019`. Integrations owns
exactly four tables in `lockin`. The two extensions are recorded separately.
Projects owns the nullable `portfolio_artifacts.github_snapshot` JSONB
extension. The physical parents are 0004, 0005, 0010 and 0019.

All four tables use UUID primary keys, database creation time, NO ACTION
references, immutable ownership, invoker guards, no-policy RLS and zero
runtime or PUBLIC grants. Stable external keys use C collation. All times
are timestamptz. Revision counters are positive bigint. Source hashes are
lowercase 64-hex SHA-256 of compact sorted UTF-8 JSON.

- `integrations` references app_users and consents. Preserve unique
  (user_id, provider), add (provider, provider_account_id) and (id, user_id).
  Store provider, source, provider_account_id, login, observed_at, created_at,
  updated_at, revoked_at, revision, selection_revision, checkpoint and exact
  consent_event_id, consent_revision and consent_policy_version. Provider is
  github, origin synthetic_fixture_v1, encrypted_token_ref always NULL and
  scopes an empty non-null text array. Revocation is terminal.
- `repository_links` references integrations. Preserve unique
  (integration_id, provider_repo_id), add (integration_id, created_at, id)
  for keyset reads. Store selected, private_opt_in, accessible, metadata,
  observed_at, synced_at, source_fingerprint, created_at and revision.
  An empty object denotes selection awaiting observation. Deselect or deny
  without deleting history. Only a selected, accessible, current observation
  can be projected.
- `github_commands` references the owned connection (integration_id, user_id),
  consents and jobs. Unique (user_id, command_id) and job_id, with a partial
  unique index on integration_id for unfinished syncs. Store action,
  request_fingerprint, expected_revision, auth_epoch, consent binding, result_id,
  created_at, completed_at, outcome, job_id, selection_revision, start_checkpoint,
  end_checkpoint and bounded attempts. A sync starts unfinished. Terminal
  outcomes are succeeded, failed or cancelled. Only a successful sync has an
  ending checkpoint. The job owns all lease and retry state.
- `github_activities` references repository_links. Unique
  (repository_link_id, kind, provider_activity_id) and indexed
  (repository_link_id, created_at, id). Store author_account_id,
  committer_account_id, submitter_account_id, state, merged_at, occurred_at,
  observed_at, source_fingerprint, revision and created_at. Guard stable
  attribution, exact owner matches, merge consistency and source freshness.
- Projects pins a single exclusive JSONB snapshot under a 16 KiB canonical
  ceiling. Validate against the owned repository and optional activity.
  Require private visibility and intent, external_metadata provenance and
  synthetic_github_observation verification. Prevent mutation and sharing.
  Keep existing source checks and frozen resume semantics.

Use the existing Operations claim, lease and outbox contracts. Only the
registered handler claims github.sync. Three attempts are fixed. A hint beyond
24 hours ends the job as failed for explicit manual retry with a fresh command
and current authorization. No additional scheduler or automatic reactivation.
