# Task 005.3C.2 approved consent source deviations

The developer explicitly approved checkpoint C1, C2, C3, C4 and persistence C10,
subject to the Task 005.3C.2 safeguards. The [checkpoint](task-005.3C.1-checkpoint.md)
remains unchanged historical evidence. C5-C9 and operational activation are not approved.
Original SQL/OpenAPI/PRD/SDD and all 17 originals remain unchanged.

- Only the source consents table is implemented, in revision 0005 from 0004; the
  original 61-table inventory and separate auth_identities extension remain intact.
- Source user FK CASCADE becomes explicit NO ACTION. This prevents accidental loss
  of proof; it approves neither indefinite retention nor an erasure exception.
- Add positive bigint revision, mandatory UUID request_id and nullable nonnegative
  bigint expected_revision. Grants require a precondition. Unique owner/purpose/revision
  and owner/request keys establish committed ordering and exact replay identity.
- Purpose is restricted to exactly ai_personalization, ai_learning_history,
  github_integration, voice_processing, peer_discovery, public_portfolio,
  institution_analytics and optional_communications. These are engineering codes,
  not legal classifications, notices or implemented downstream features.
- Purpose and policy version use COLLATE C. Versions are ASCII 1..64 characters
  matching the approved syntax. Database syntax bounds do not validate notice contents.
- recorded_at is timestamptz with clock_timestamp default, overwritten by the insert
  guard; revision is assigned under the owning active account's FOR NO KEY UPDATE lock.
  UUID event IDs use gen_random_uuid by default and do not define order.
- Two narrow SECURITY INVOKER functions with fixed search_path enforce active account,
  READ COMMITTED isolation, grant precondition, revision exhaustion and append-only
  UPDATE/DELETE denial. Ordinary owner INSERT cannot spoof revision/time. Trusted
  owner DDL/TRUNCATE or superuser compromise is outside these guarantees.
- Policy contents and current/retired status are validated by immutable explicitly
  injected synthetic catalogues. Default authority is empty/disabled. Successors
  retain immutable historical contents and reject retired-version reactivation.
  Independent catalogues are trusted independent fixture universes, not distributed
  production policy authority. Production transition coordination remains deferred.
- RLS is enabled with zero policies and no FORCE; lockin_app/PUBLIC have no private
  table, column or guard-function privileges. No new identity, definer interface or
  runtime migration credentials are introduced.
- Original POST /consents remains unimplemented. Its DTO does not define the approved
  request key/precondition/receipt contract; a derived contract needs separate review.

Downgrading a populated ledger destroys history and needs separate explicit approval.
Migration cycles here are authorized only in fresh owned tmpfs test infrastructure.
No developer database was migrated. See the [implementation report](task-005.3C.2-report.md).
