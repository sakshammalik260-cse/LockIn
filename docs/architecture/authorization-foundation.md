# Synthetic authorization foundation

Task 005.3C.3; FR-01/29, NFR-01/03/04/06. Explicit developer approval covers
synthetic decisions and disposable RLS verification only. The historical
[checkpoint](../engineering/task-005.3C.1-checkpoint.md) is preserved. This document
records the narrow implementation; it does not activate the checkpoint's conditional
operational grants, providers, sessions or processing.

## Actor and provenance

`authorization/service.py` defines a frozen, slotted ActorContext with an internal
nonzero UUID, exact persisted AccountStatus, bigint-range integer auth_epoch,
nonempty frozenset of Role values and derived immutable capabilities. Booleans as
epochs, strings in place of enums, unknown/empty roles, missing fields and caller
capabilities reject. It contains no tokens, email, provider claims or credentials.
Inactive states can be represented structurally, but cannot authorize protected work.

Structural validation and Python immutability do not authenticate the caller.
`load_synthetic_actor` accepts a UUID only at the trusted internal synthetic test
boundary, reads persisted account and role facts, and never resolves a real identity.
No HTTP handler imports this package. A future verified issuer/subject resolver and
session-to-epoch contract require separate approval; accepting this factory's UUID
from a client would be an authentication vulnerability. Python code with arbitrary
execution can forge objects or call this factory; this package does not resist that.

## Capability and resource matrix

| Persisted role | Derived synthetic capabilities | Other authority |
| --- | --- | --- |
| student | own_profile_read, own_consent_history_read | None |
| author | None | No publishing, private reads or role assignment |
| reviewer | None | No review or scoring authority approved here |
| admin | None | No wildcard, other-student or role mutation authority |
| campus | None | No institution membership or private/aggregate access |

Multiple roles union only these narrow student capabilities. Capability names are
distinct from roles. Administrative, writing and optional processing mappings remain
unresolved and denied, because the checkpoint does not approve a complete contract.

| Resource / operation | Authoritative ownership source | Decision |
| --- | --- | --- |
| profile / read | profiles.user_id selected by resource UUID | Active current student and same persisted owner |
| consent / read_history | consents.user_id selected by event UUID | Active current student and same persisted event owner |
| identity mapping / any | No supported request operation | Deny |
| role / any modification | No supported request operation | Deny |
| Other resource, mutation or processing | No approved capability mapping | Deny |

These calls return authorization decisions, not profile/history payloads or database
permissions. No history-list endpoint or new DTO contract is implied. A missing row
or different owner returns false; unavailable authority raises a stable error that
must deny, never fall back to client fields. Database/constraint diagnostics must
not be returned to future clients.

## Decision and consent boundaries

Every decision requires a clean explicit caller transaction. The service rereads
persisted status, epoch and roles with READ COMMITTED semantics and acquires the
same parent FOR NO KEY UPDATE lock used by identity and consent commands. It uses
the existing bounded command savepoint/timeouts, retaining stricter caller limits.
Missing accounts, every inactive status, mismatched epoch/status/roles/capabilities
and unavailable authority deny. No ORM identity-map snapshot authorizes a decision.
The lock remains until the outer commit/rollback, serializing lifecycle and consent
changes through that boundary. Lock upgrades are avoided by using the same lock
mode from the start. Multi-account orchestration is not supplied; future multi-owner
operations need sorted lock order and a complete reviewed command contract.

For a supported decision, `required_purposes` can add constraints using the existing
latest-event consent evaluator. Capability and persisted ownership checks run first.
Missing, withdrawn, obsolete, unknown or disabled consent denies the constrained
decision. Default catalogue remains DISABLED_CATALOGUE. An affirmative event never
grants a capability or cross-student authority. No optional processing operation is
supported: these synthetic extra constraints test composition only. They must not
be interpreted as permission to process AI, voice, GitHub or any other data.

The epoch does not revoke external tokens. Decisions expire with their transaction;
they are not reusable receipts for workers or later requests. MVCC/RLS reads alone
can observe older state; the owner-operated decision boundary uses a fresh read and
lock. Already read bytes cannot be revoked retrospectively. External transfer is
not atomic with PostgreSQL; no network call belongs under these locks.

## Transaction and connection contract

Task 005.3C.3.2 supersedes the initial helper's Session-only binding checks. The
historical implementation reports remain unchanged. The supported configuration is
a clean explicit outer Session.begin(), a single default Engine bind, synchronous
PostgreSQL/Psycopg and a dedicated QueuePool with hygiene installed before use.
Native create_session_factory sessions fit this contract. Connection-bound Sessions,
unbound/two-phase Sessions, StaticPool/SingletonThreadPool, custom/multiple routing,
shared connections and externally owned transactions are unsupported. The helper
rejects Connection-bound Sessions before actor reads or settings installation.
No engine in the production request path opts into this synthetic helper.

The helper captures the actual Connection, its physical RootTransaction and the
Session's logical root. Session.info alone is not proof of ownership: a separate
connection-info marker binds that physical root once. Repeated/nested/competing
bindings reject. Checkout/reset clears obsolete markers only after verified pool
sanitation. The actor is revalidated against persisted facts before installation;
both settings are then parameterized transaction-local values and verified. None
explicitly installs empty anonymous values. The helper never commits.

While bound, Connection begin/commit/rollback guards reject premature physical
completion before driver commit. Root identity/activity and owned nested state are
checked before SQL and before cleanup. Session.commit/rollback and externally
invoked Connection methods cannot silently replace the unit of work. Context
cleanup never queries through an ended binding or starts a replacement transaction.
The driver is invalidated/closed immediately on a forbidden boundary; logical
Session teardown waits until the Connection callback unwinds, avoiding recursive
transaction deassociation. Uncommitted writes are rolled back on physical closure.
The legitimate outer commit/rollback occurs only after leaving the context scope.

Session.begin_nested() command savepoints remain supported, including lazily
materialized nested parents, successful RELEASE and rollback after SQL errors.
Session after_begin events associate their real physical savepoints parent-first.
Connection.begin_nested() and direct manipulation of Session-owned physical
savepoints are unsupported. External creation rejects; external release/rollback
is detected before subsequent SQL or scope cleanup and discards the connection.
Never bind inside an existing logical or physical savepoint. The wrapper does not
attempt to restore lost authority or automatically reinstall an actor.

Normal scope exit clears and verifies both local settings. Any installation,
verification or cleanup failure, including unexpected ValueError/TypeError/OSError
and interruption/cancellation, triggers physical invalidation, an independent close
of the captured Psycopg driver, and Session invalidation. ExitStack ensures remaining
cleanup attempts run if another attempt fails. Ordinary errors use stable
AuthorizationError codes with the original cause; KeyboardInterrupt and cancellation
retain their original type/object. If the protected operation already failed, its
original exception remains primary, with secondary cleanup/invalidation failures
retained in the cause chain. No helper logs raw diagnostics. Exception chains are
internal evidence and must never be serialized to clients or logged without review.

Checkout and reset rollback, clear/verify both session-level values in autocommit,
restore connection mode and discard on any sanitation error. Their close fallback
also runs if record invalidation fails. SET LOCAL alone would restore contaminated
session values on transaction end, so both boundary binding and pool hygiene are
necessary. Clean backend reuse and replacement after faults are independently tested.

After a failed binding, discard the Session and leave its outer scope; catching the
error does not authorize continued SQL in that transaction. If an invalidation API
itself fails, physical-driver closure still prevents its SQL from succeeding, but
recovery of that Session's interrupted Python bookkeeping is not promised. If every
invalidation/driver-close mechanism fails simultaneously, physical termination cannot
be proven: failed connection guards remain, and the affected engine must be retired
for operator investigation. This is not a defense against arbitrary trusted Python,
raw driver calls, arbitrary SQL transaction control or deliberate guard removal.
Do not share sessions across threads, requests, streaming responses or workers.

## RLS and permission ceiling

Disposable PostgreSQL fixtures evaluate the exact checkpoint text-comparison
predicates, dependency graph and column matrix. They never cast untrusted settings
to UUID/bigint. Missing, empty, malformed, stale and inactive context denies. Profile
SELECT/UPDATE and consent SELECT/INSERT predicates apply persisted owner/lifecycle/
epoch checks; consent also checks persisted student role. Fixtures use only existing
roles in UUID-owned isolated infrastructure. They restore policies/FORCE and rerun
the original provisioner; developer databases are never targeted.

Custom PostgreSQL settings remain forgeable with arbitrary SQL: a fixture deliberately
sets another valid student's UUID/epoch and observes that student's rows. RLS protects
against omitted filters, not SQL injection or compromised application credentials.
Nonowners obey RLS; owners bypass unless FORCE applies; FORCE without an owner policy
denies owner rows. Owners can remove FORCE/policies, and superusers/BYPASSRLS bypass
them. ACL/column permissions, integrity checks and RLS are separate boundaries.

The exact conditional matrix still cannot execute consent INSERT: the parent-row
lock requires parent UPDATE privilege. Tests retain that denial; broad account
UPDATE is not granted. The same blocker applies to an operational authorizer using
this parent lock. A separately authenticated narrow command/resolver boundary needs
review before activation; no definer interface or permanent role is added here.

Deployed 0001–0005, eight domain models, three catalog SELECT grants, zero private
runtime/PUBLIC grants and zero operational private policies remain unchanged. There
is no new migration reservation. Authentication provenance, session revocation,
resolver/lock permissions, operational pool integration, role governance, policy
activation, notices/retention/rights and provider controls remain release blockers.
See [database access](../engineering/database-access.md) and the
[engineering report](../engineering/task-005.3C.3-report.md).
