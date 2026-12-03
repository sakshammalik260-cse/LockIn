# Task 005.3C.1 — consent and authorization architecture checkpoint

4 December 2026, Asia/Calcutta. **PROPOSED — awaiting explicit developer approval.**
This report approves nothing and implements nothing. Only this review document is
added. Application code, migrations, grants, policies, original specifications,
dependencies, developer databases and Git history are unchanged.

## 1. Recommendation and verified foundation

Proceed to a separately authorized **synthetic consent persistence** slice, 005.3C.2,
only after approving the schema deviations and ledger semantics below. Keep ordinary
runtime access denied. Make 005.3C.3 a separate authorization foundation slice; do
not activate operational RLS grants before trusted identity resolution is integrated.
Neither slice authorizes a provider, live authentication, downstream processing,
institution membership, privacy worker, audit workflow or real student data.

| Check | Evidence and outcome |
| --- | --- |
| Repository/branch | `feature/consent-foundation`; HEAD `50979634ac7fbb007965f664cf71e8dff3bc744d`; working tree initially clean |
| Integration ancestry | `1915ebe3` identity implementation is an ancestor; HEAD is merge PR #12 and equals local `develop` and cached `origin/develop`. Task 005.3B is present; no integration blocker |
| Remote synchronization | `git ls-remote origin refs/heads/develop` failed to connect to github.com:443. Current remote HEAD and remote workflow success are **not verified**; no fetch/branch change performed |
| Original sources | All 17 original files independently checked against manifest byte lengths and raw SHA-256; all match. PRD/SDD DOCX body extraction also matches canonical conversions |
| Alembic | Static AST inspection confirms exactly `0001 -> 0002 -> 0003 -> 0004`, one head; no 0005 exists. All four match the identity implementation commit after Git CRLF/LF normalization |
| Metadata | Explicit registration yields exactly `lockin.app_users`, `auth_identities`, `profiles`, `user_roles`, `skills`, `graph_versions`, `skill_edges`. Metadata registration is confirmed, not a claim about developer database contents |
| Runtime fence | `db/permissions.py`, `db/provision.py`, revision 0002 and 0004 retain no runtime table/column/function private grants, no PUBLIC grants, and catalog SELECT only. Four identity tables enable RLS, zero policies, no FORCE |
| Identity guards | Permanent UUID; exact issuer/subject mapping; five lifecycle states; epoch+1 guarded transitions; immutable mapping/owner/role mutations; no live authentication or erasure |
| Atomic provisioning | Caller transaction plus command savepoint inserts user/profile/student role/mapping; late conflicts unwind all four; clean active Session required; no helper commit. Parent `FOR NO KEY UPDATE` serializes lifecycle/epoch commands |
| Sessions/pools | Synchronous SQLAlchemy/Psycopg; lazy least-privilege checked pool; explicit transactions; request cleanup rollback/close; lifespan disposal. No actor-setting wrapper exists |
| Existing real-test gate | All 17 required names exist and remain in `scripts/integration.py`; minimum=17 and JUnit rejection of skips/failures/errors. Isolated UUID Compose runner and cleanup remain intact |
| Executed tests here | Python 3.12.16: `python -m pytest -c apps/api/pyproject.toml apps/api/tests tests/engineering -m 'not integration' -W error -p no:cacheprovider --tb=short`: **129 passed, 17 deliberately deselected, zero skips, 1.96s** |
| Historical real tests | Task 005.3B report records 17 real tests passing with zero skips and cleanup. **Not rerun in this documentation checkpoint**; no developer database connection or Docker action performed |

An initial inspection script omitted annotated assignments, then was corrected.
A raw worktree-versus-Git migration comparison detected CRLF/LF differences; the
normalized comparison passed. Original-source hashing always used raw bytes.
No failed inspection was counted as a successful test.

Sources inspected: [root instructions](../../AGENTS.md), [canonical index](../README.md),
[traceability](../specifications/TRACEABILITY.csv), [decision register](../decisions/decision-register.md),
[005.3B report](task-005.3B-report.md), [identity deviations](identity-source-deviations.md),
[PRD](../product/PRD.md), [SDD](../architecture/SDD.md),
[original SQL](../specifications/original/schema.sql),
[original OpenAPI](../specifications/original/openapi.yaml),
[ownership registry](../../database/schemas/domain-ownership.csv),
[extension inventory](../../database/schemas/approved-extensions.json),
[migration registry](domain-migration-plan.json),
[prior privacy proposal](../architecture/domain-foundation/identity-privacy.md),
[database access](database-access.md), [migration guide](database-migrations.md),
[CI guide](ci-cd.md), source models/services/migrations and integration tests.
Original sources are evidence, never executable implementation inputs.

Documentation drift to repair in a future authorized documentation update: the CI
guide's early lifecycle paragraph still says five tests, although the later identity
addition and actual runner require 17. The database access guide still has an older
“No domain models exist” sentence. Neither changes executable enforcement. The root
AGENTS historical infrastructure-only scope is superseded only by the narrow explicit
005.2B/005.3B authorizations, not by general source import.

## 2. Requirements and contract reconciliation

FR-01 and NFR-01/03 require private ownership, eligibility, consent and minimal data.
FR-11/NFR-04 require student-controlled AI context; FR-12 microphone and revoke
controls; FR-20 minimal-scope opt-in GitHub and disconnect; FR-24 opt-in peers;
FR-27 private portfolio and revocation; FR-28 governed tenant aggregates; FR-30
opt-in reminders and quiet hours. FR-29 governs role/support authority, not blanket
private-data access. PRD-B035-R01 through PRD-B035-R04, PRD-B084 and PRD-B086 supply role boundaries, event ownership and
idempotent writes; PRD block 90 supplies the adult-pilot restriction.

Original `consents` has UUID id, mandatory user FK with CASCADE, free-text purpose
and policy_version, granted boolean, timestamptz recorded_at. It explicitly says
append-only and latest event controls use. It lacks total per-purpose order,
idempotency and controlled policy semantics. Proposed additions below are deviations
requiring approval; the 61-source-table inventory stays intact.

OpenAPI `POST /consents` takes only purpose/policy_version/granted, actor student,
returns Ack, and defines 409. It cannot carry the proposed concurrency and replay
contract by itself. Propose a separately reviewed derived contract with required
Idempotency-Key UUID header, expected revision for grants, and event/revision receipt.
Do not change the original OpenAPI or implement an endpoint in C.2. No history-read
endpoint is approved by this report. User UUID and server timestamps never enter a
student write DTO. Contract freeze must precede future endpoint integration.

## 3. Consent ledger and proposed revision 0005

Recommend `0005_consent_foundation`, `down_revision='0004'`, introducing **only
lockin.consents** and narrowly scoped invoker trigger functions. No policy registry,
current-state table, outbox, job, institution, privacy-request or audit table is needed
for synthetic persistence. A reviewed immutable in-process policy catalogue supplies
test policies; production policy governance is a later activation dependency.

All columns below are NOT NULL except expected_revision:

| Column | Exact proposed type/default and constraints |
| --- | --- |
| id | UUID PK, server `gen_random_uuid()`; internal event identifier, never ordering authority |
| user_id | UUID FK `lockin.app_users(id) ON DELETE NO ACTION`; indexed through the revision key |
| purpose | TEXT COLLATE C; CHECK IN the eight candidate codes in section 4, conditional on their approval |
| policy_version | TEXT COLLATE C; 1..64 characters, ASCII `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`; immutable version identifying one archived policy artifact |
| granted | BOOLEAN, no default: caller must make an explicit choice |
| revision | BIGINT; CHECK >0; assigned by BEFORE INSERT guard, never client-selected |
| recorded_at | TIMESTAMPTZ, server default `clock_timestamp()` and overwritten by insert guard with database clock; no client timestamp authority |
| request_id | UUID; mandatory opaque idempotency key, not an authentication token |
| expected_revision | BIGINT nullable; CHECK NULL or >=0; CHECK granted implies nonnull; records the grant precondition for exact duplicate comparison |

Named unique constraints `uq_consents_user_purpose_revision(user_id,purpose,revision)`
and `uq_consents_user_request(user_id,request_id)`; named FK/PK/CHECK constraints use
the existing metadata conventions. The revision B-tree can scan backward for latest;
no duplicate descending index is needed without plan evidence. No global serial
sequence or timestamp tie-breaking is needed. Account lock and unique keys cover
first-event races. No free-form JSON, IP address, user-agent, raw claims or provider
token is stored. UUIDs remain person-linked data, not anonymization.

The NO ACTION FK deliberately replaces source CASCADE: ordinary parent removal must
not silently erase the ledger. This is **not** a lawful-retention determination.
The existing account guard already blocks physical deletion. Future erasure needs an
approved retention exception and separately reviewed privilege/guard change; permanent
immutable personal-data retention is not approved. Retain prior revisions unchanged.

### Write and retry algorithm

1. Require a clean active caller-owned synchronous Session and explicit outer
   transaction. Use a command savepoint and bounded lock/statement timeouts following
   identity service conventions. Never commit inside the primitive or make network
   calls under its locks.
2. Lock the owning `app_users` row `FOR NO KEY UPDATE`. All consent writes and lifecycle
   transitions use this same parent lock first; multi-user work, if ever needed, locks
   UUIDs in sorted order. For new events require persisted active state. No row or any
   other state denies. No service accepts a client-supplied actor in production.
3. Look up `(user_id,request_id)` **before current-policy or expected-revision checks**.
   Exact same purpose, policy_version, granted and expected_revision returns the
   original receipt, with no write. Different payload is `idempotency_conflict`.
   Reusing the key across purposes also conflicts. A replay after withdrawal or policy
   retirement does not regrant or imply current effectiveness. Lifecycle-denied users
   receive no normal request access, including replay receipts.
4. Validate controlled purpose and policy against the pinned catalogue snapshot.
   Grant requires its currently active version and expected_revision equal to latest
   purpose revision (zero when empty). Withdrawal accepts a known historical or
   current policy version, ignores a stale concurrency precondition, and always
   revokes the entire purpose; unknown purposes/versions fail validation. Withdrawal
   must remain available when a policy is retired. A recovery/rights route for
   suspended/deletion-pending users is a release dependency, not an exception granting
   them ordinary app access.
5. The BEFORE INSERT invoker guard also locks the parent, verifies active state,
   reads latest revision, validates the grant's expected_revision, assigns latest+1,
   rejects bigint overflow and stamps database time. The service validates policy
   artifacts; a text CHECK alone cannot authenticate a notice. Trusted owner SQL is
   still outside the ordinary application security boundary.
6. Append even when a new request repeats the same boolean; distinct explicit actions
   have distinct events. Same-key replay never appends. The unique constraints are
   backstops. Trigger guard rejects UPDATE and DELETE; no mutable “current” row.
7. Return a stable receipt, not driver text or other-user identifiers. Outer rollback
   removes the event and frees the revision for reuse; revisions are increasing in
   committed purpose history, not an irreversible globally allocated counter.

Two grants based on revision n produce one n+1 and one stale rejection. A grant and
withdrawal from the same baseline end denied: if grant wins, withdrawal appends next;
if withdrawal wins, stale grant rejects. Regrant after withdrawal needs a fresh read,
new key and new affirmative action. First withdrawal may create revision 1 even if
there was no grant, so a delayed grant with expected_revision=0 cannot revive it.

Use READ COMMITTED with the lock obtained before the latest-event statement, so the
second writer reads the first commit. Do not use a pre-lock cached/latest snapshot.
At higher isolation, abort/retry serialization conflicts with the same request ID
and original precondition; never silently refresh a grant's precondition. A lost
response followed by retry resolves through the committed request key. No automatic
retry converts stale consent into acceptance.

### Effective consent and policy replacement

The defining query shape, **design only**, is:

```sql
SELECT id, policy_version, granted, revision
FROM lockin.consents
WHERE user_id = :owner AND purpose = :purpose
ORDER BY revision DESC LIMIT 1;
```

Choose the latest event across the whole purpose **before** examining its policy.
Effective = latest exists AND latest.granted AND latest.policy_version equals the
currently active approved version AND purpose is enabled AND persisted account is
active AND operation's necessary capability/scope checks pass. Missing/unknown policy
or unavailable authority denies. Never filter to an older policy before taking latest.
An exact older replay receipt is historical evidence only.

Replacing a policy disables old grants immediately at the approved activation point;
no automatic carry-forward, backfill grant or policy-name fallback. Archive old notice
artifacts immutably; a version's contents cannot change. C.2 supports fixed synthetic
policies only. For future production, a static catalogue is safe only with an explicit
stop/drain of old request and worker processes and coordinated deployment/activation;
mixed deployments must fail closed, not independently choose their “current” version.
Dynamic policy changes require a separately approved authoritative mechanism. No
extra registry table is silently introduced to solve that problem.

### Permissions, immutability and migration lifecycle

0005 retains the existing fence; REVOKE all consent table/column and guard-function
privileges from PUBLIC and lockin_app. ENABLE RLS with **zero policies, no FORCE**
for this synthetic owner-operated persistence slice. Functions are SECURITY INVOKER,
schema-qualified, fixed safe search_path, no arbitrary dynamic SQL and no PUBLIC EXECUTE.
No new identity, membership, runtime pool, definer function or default grant.
The migration owner can run synthetic persistence tests by design; ordinary handlers
cannot. Triggers/ACLs do not resist table owner, superuser, TRUNCATE or DDL compromise.
Runtime must never receive TRUNCATE, REFERENCES, TRIGGER, ownership or schema CREATE.

Downgrade 0005 drops only consents then its guard functions, after dependency review;
it never touches 0001–0004, catalog, vector or the fence, and never restores broad
grants. This loses consent history; execute cycles only in disposable synthetic
instances. A populated real environment requires separate explicit destructive
approval and recovery planning, not routine rollback. No backfill or real data here.

## 4. Candidate purpose catalogue — not production notices or legal approval

All eight are proposed **optional** boundaries. Each needs its own immutable policy
version; the version identifiers below are proposed namespaces, not existing approved
documents. The policy must specify exact information, recipients, controls and retention.
For C.2, only explicitly synthetic versions are enabled in isolated tests. “Required
policy” means a prerequisite for future activation, not a claim a notice exists.

| Proposed code / source | Information and objective | Recipient/service boundary | Withdrawal and retention dependencies | Required policy / prerequisites |
| --- | --- | --- | --- | --- |
| ai_personalization — FR-10/11/13, NFR-03/04 | Minimized preference/goal/context projection for optional AI-tailored assistance; no blanket learning archive or model training | Backend AI gateway then specifically reviewed provider | Stop personalized AI access/jobs; remove or isolate optional derived context under approved schedule; provider copies/backups need terms | `ai-personalization.<version>`; gateway, provider review, notice, non-AI fallback; determine whether separate provider disclosure choice is needed |
| ai_learning_history — FR-11/13/15, NFR-04 | Selected attempt/mastery/activity summaries to ground mentor answers; excludes raw private chats/code by default | Owner-scoped projection -> AI gateway -> disclosed provider | Stop future history reads/transfers; invalidate retrieval/context caches; dependent artifacts need lineage and erasure rules | `ai-history.<version>`; granular context selection, data minimization and provenance; both this grant and personalization grant when both purposes apply |
| github_integration — FR-20 | Selected repository metadata/artifacts for project assistance, no private repository ingestion by default | GitHub OAuth/API and backend integration worker; AI transfer needs separate relevant grant | Cancel new syncs, disconnect/revoke tokens via future workflow; remove cached artifacts per schedule; retained verified evidence needs reviewed provenance treatment | `github.<version>`; OAuth scope/repository allowlist, secret storage, revoke/retry design, vendor terms; OAuth scope alone is not ledger consent |
| voice_processing — FR-12/21 | Microphone audio/transcript for requested voice mentor or interview | Browser capture -> backend -> disclosed STT/voice/model processors | Stop capture/streaming and queued transcription; seek processor deletion where possible; audio/transcript TTL and interview deletion independent dependencies | `voice.<version>`; browser permission plus explicit purpose grant, accessible stop control, processor contract and tested deletion |
| peer_discovery — FR-24 | Approved skills/interests and coarse availability projection to find willing peers | Matching service -> other opted-in peers; no contact details by default | Remove discovery projection/match eligibility; invalidate caches; existing contact cannot be recalled; block/report retention separately reviewed | `peer.<version>`; field allowlist, two-party/block/report rules, anti-scraping and visibility lifecycle |
| public_portfolio — FR-27 | User-selected evidence-linked achievements/artifacts for sharing | Revocable capability/projection service -> intended link recipients, potentially wider public redistribution | Revoke serving and links, invalidate controlled caches; downloads/screenshots/search caches not instantly reversible; originals remain private under their own basis | `portfolio.<version>`; approved projection, expiry/revoke, indexing rules, evidence labels; per-share scope still required beyond purpose opt-in |
| institution_analytics — FR-28, NFR-03 | Minimized governed cohort aggregates, no individual private records or ranking | Scoped aggregate service -> authorized institution/cohort recipient | Exclude from new builds and revoke dependent cached outputs under policy; irreversible aggregates and re-identification risk require review | `institution-analytics.<version>`; future memberships, governance, recipient-specific scope, suppression/differencing tests and retention approval; no institutions now |
| optional_communications — FR-30 | Minimal destination, scheduling and preference data for opt-in reminders | Notification scheduler -> disclosed delivery processor -> student | Stop unsent reminders/retries; bounded delivery log and provider retention; separately justified security/service notices unaffected | `communications.<version>`; channel/topic choices, quiet hours, unsubscribe, vendor terms; split purposes if channels/objectives require independent choice |

FR-10/13 adaptive planning and mastery do **not** imply that all deterministic learning
operations require optional AI consent. Authentication, private profile use, student-
requested core learning, necessary security controls and legally required recordkeeping
need a documented applicable processing basis; they must not be indiscriminately
bundled into optional consent. Necessary for the product is not synonymous with
legally required. Only a specific reviewed legal obligation can justify that label;
none has been identified here as requiring all learning processing. Withdrawal does
not itself erase all data or authorize keeping it forever. Training/research reuse
is not included in either AI purpose and would need separate review and approval.

## 5. ActorContext and trust boundaries

Recommend an immutable internal ActorContext: `user_id: UUID`, persisted lifecycle
state, nonnegative `auth_epoch`, bounded set of application capabilities, and later
explicit institution scope only after membership governance. No raw bearer token,
email, full claims, DB credentials, self-declared role or arbitrary tenant list.
Purpose and requested operation are separate server-validated inputs, not permanent
actor powers. A campus role alone confers no membership or private-data authority.

| Boundary | Responsibility and denial rule |
| --- | --- |
| External authentication | Future selected adapter verifies allowlisted issuer, algorithm/signature/key, audience, time validity and provider-specific session/replay/revocation rules. Validate authorization-code state/PKCE where relevant. No provider configured here |
| Internal identity resolution | Exact verified issuer+subject -> immutable auth_identities -> app_users. No email merge, client UUID fallback or automatic privileged provisioning. Missing mapping/account denies; pending, suspended, deletion_pending and deleted deny normal protected access |
| Application authorization | Resolve persisted active status/current epoch and capabilities, then enforce same-owner and operation scope. No student role mutation; admin is not a universal private-data reader. Never construct ActorContext from JSON/headers asserting identity |
| Database authorization | Independent least-privilege connection identity plus ACL/column grants and future RLS. Request context is application-trusted data, not cryptographic evidence to PostgreSQL |
| Background authorization | Authenticate service identity separately; load persisted owner/job references; validate active account, current epoch, capability/job type, consent and policy at execution and each transfer boundary. Queue data is a reference, not authority |

Future tokens may lack a LockIn epoch: the adapter must bind a server session to the
epoch or re-resolve current authority with reviewed revocation semantics. Merely
reading the newest epoch into a fresh actor from an otherwise still-valid stolen
token does not revoke that token. Epoch persistence alone cannot establish logout,
session ownership or provider revocation. These are authentication release blockers.
Lifecycle/role changes must invalidate or re-resolve capability snapshots; role
mutation is currently blocked, and any future role workflow must advance authority
version/epoch atomically. Avoid long-lived cached account status.

Denied accounts still need a separately authenticated rights/recovery mechanism to
withdraw optional processing or request deletion without resuming normal app access.
This is a future dependency, not an implemented privacy workflow. Synthetic ActorContext
fixtures test internal authorization only; they never demonstrate authenticated security.

## 6. Exact proposed database permission matrices

Notation: S/I/U/D mean SELECT/INSERT/UPDATE/DELETE. `none` means no table **or column**
grant, not a permissive grant hidden by DTOs. All five tables are owned by
lockin_migrator; no runtime identity owns them. Current consents entry describes the
recommended C.2 state because the table does not exist yet.

### Recommended C.2 boundary, including every existing database principal

| Table | lockin_app S/I/U/D | PUBLIC S/I/U/D | lockin_migrator S/I/U/D | Bootstrap administrator S/I/U/D | RLS visibility/write and administrative limits |
| --- | --- | --- | --- | --- | --- |
| app_users | none/none/none/none | none/none/none/none | all/all/all/all as owner | all/all/all/all as superuser | ENABLE, zero policies, no FORCE: nonowner sees/writes nothing even under incidental DML grants; owner/admin bypass. Account triggers block illegal lifecycle/physical deletion for ordinary owner DML |
| auth_identities | none/none/none/none | none/none/none/none | all/all/all/all as owner | all/all/all/all | Same RLS; UPDATE/DELETE guard still rejects ordinary owner DML |
| profiles | none/none/none/none | none/none/none/none | all/all/all/all as owner | all/all/all/all | Same RLS; owner FK immutable; bounds/empty preferences retained |
| user_roles | none/none/none/none | none/none/none/none | all/all/all/all as owner | all/all/all/all | Same RLS; UPDATE/DELETE guard; trusted owner INSERT can assign source vocabulary, not an operational role workflow |
| consents (C.2 proposed) | none/none/none/none | none/none/none/none | all/all/all/all as owner | all/all/all/all | Same RLS; append trigger denies UPDATE/DELETE; INSERT guard assigns revision/time and checks lifecycle; owner can alter/drop protections |

No column exceptions for app or PUBLIC. Owner/admin privileges cover all columns,
but constraints/triggers still execute on ordinary DML. Admin can bypass/disable
protections and is restricted operationally to explicit tooling, never request handling.
Neither owner nor admin is a production user capability. Anonymous clients get no DB
login and no policies; PUBLIC is a PostgreSQL grant group, not a safe anonymous role.

### Conditional later request-runtime target — **not activation approval**

| Table | lockin_app SELECT columns | INSERT columns | UPDATE columns | DELETE | RLS rule |
| --- | --- | --- | --- | --- | --- |
| app_users | id,status,auth_epoch | none | none | none | Self active row with matching current epoch; no recursive lookup |
| auth_identities | none | none | none | none | No request policies; identity resolution belongs to separate reviewed boundary |
| profiles | user_id,display_name,timezone,locale,education_year,adult_confirmed | none | display_name,timezone,locale,education_year | none | Self owner, live active/epoch check in USING and WITH CHECK. No owner/adult/preferences/availability_revision write grant; their workflows remain deferred |
| user_roles | user_id,role | none | none | none | Self owner plus active/epoch; no administrative mutation policy |
| consents | id,user_id,purpose,policy_version,granted,revision,recorded_at,request_id,expected_revision | user_id,purpose,policy_version,granted,request_id,expected_revision | none | none | Same active self scope plus student role; revision/id/time server-assigned. Production INSERT also requires approved policy validation boundary; until then withhold INSERT grant |

This target intentionally cannot yet execute the consent insert guard: PostgreSQL
`SELECT ... FOR NO KEY UPDATE` requires UPDATE privilege on at least one parent
column, and the request role has none, as specified in PostgreSQL's
[SELECT privilege rules](https://www.postgresql.org/docs/17/sql-select.html).
Do not grant account UPDATE merely to obtain
the lock. Before any operational consent INSERT grant, approve a narrow complete
append-command boundary that can acquire the parent lock without exposing lifecycle
mutation or arbitrary role insertion. Evaluate a separately authenticated command
executor or a narrowly scoped definer operation with fixed search_path, revoked
PUBLIC execution and explicit caller/actor validation. Either needs its own exact
permission and trust review; a definer function trusting forgeable settings alone
does not establish independent identity. C.2 uses only the trusted synthetic owner
and does not need that operational interface. The later runtime matrix is therefore
a conditional ceiling on direct request grants, not a claim of executable signup,
identity resolution or consent writes under those grants alone.

Other existing principals retain the first matrix; PUBLIC has no grants/policies.
No broad ALL/UPDATE/INSERT shortcuts, no runtime sequence privilege, no private
function execution except an explicitly reviewed policy helper if later necessary.
Catalog SELECT on exactly skills/graph_versions/skill_edges and migration-history
denial remain unchanged. Reprovisioning must revoke then reapply the **same reviewed
allowlist**, including any later approved column grants; otherwise it will intentionally
remove those grants. Never weaken the fence/default privileges to solve that conflict.

### Separate identities: evaluate now, provision only after approval

| Candidate boundary | Exact proposed authority if later approved | Decision |
| --- | --- | --- |
| Identity resolver | Exact-key resolver operation returning only user_id,status,auth_epoch and own role facts; no full-table request SELECT, no write/delete, no profiles/consents | Separate credential/process or narrowly reviewed definer interface is preferable to granting mappings to every handler. No new role/function now; review exact ACL/function contract before integration |
| Account provisioner | Only one atomic pending-account/student-profile/student-role/mapping operation; no arbitrary role INSERT, lifecycle completion or linking | Do not use migrator credentials in runtime. Separate narrowly exposed command boundary needed before live signup; a broad second role alone would still permit privilege escalation |
| Privacy worker | No present grants on any of the five tables. Later exact rights depend on erasure/retention design and controlled guard exceptions | Dedicated identity likely necessary, but no role name, BYPASSRLS or delete authority approved here |

These are logical future boundaries, **not existing database identities**. Giving
them unrestricted owner-like rights would defeat separation. Any new PostgreSQL
login is explicit administrator provisioning, not Alembic role creation. Separate
credentials help only when handlers cannot retrieve them or assume their role.

## 7. RLS expressions and transaction context — future design only

Retain zero-policy denial now. The following expressions define a reviewable future
request target without parsing untrusted settings as UUID/bigint. Parameters are bound
through `set_config(name,value,true)` after beginning the outer transaction, before
any private query or nested transaction. Canonical UUID text and decimal epoch come
only from server-resolved ActorContext; never interpolate them into SQL.

```sql
-- app_users SELECT USING; no INSERT/UPDATE/DELETE request policy:
id::text = current_setting('lockin.actor_id', true)
AND status = 'active'
AND auth_epoch::text = current_setting('lockin.actor_epoch', true)
```

Missing setting produces NULL (not true); empty/malformed/noncanonical UUID or epoch
text cannot match stored canonical values and denies without a cast error. Avoid
`current_setting(...)::uuid`, which throws on malformed input. The policy consults
only its row, preventing recursion and trusting persisted status/epoch rather than
a setting named actor_status. Parameterized SELECT should still constrain UUID PK
for query performance; textual comparisons need representative query-plan tests.

Define E(owner) as the following **inline expression**, not a new SQL function:

```sql
owner::text = current_setting('lockin.actor_id', true)
AND EXISTS (
  SELECT 1 FROM lockin.app_users AS u
  WHERE u.id = owner AND u.status = 'active'
    AND u.auth_epoch::text = current_setting('lockin.actor_epoch', true)
)
```

Replace `owner` with the fully qualified outer table's user_id. app_users self policy
also applies to that subquery. profiles SELECT and UPDATE USING = E(profiles.user_id),
UPDATE WITH CHECK = the same expression. user_roles SELECT = E(user_roles.user_id).
No other commands get policies on these tables. Column grants and immutable-owner
guard prevent owner reassignment. Student-specific consent S/I conditions are:

```sql
-- SELECT USING and INSERT WITH CHECK (if separately authorized):
E(consents.user_id)
AND EXISTS (
  SELECT 1 FROM lockin.user_roles AS r
  WHERE r.user_id = consents.user_id AND r.role = 'student'
)
```

E must be expanded inline during any eventual migration; the notation above is not
executable SQL. All policies target only lockin_app, explicit FOR SELECT/INSERT/UPDATE
as stated; none target PUBLIC or FOR ALL. INSERT has WITH CHECK, not USING. No consent
UPDATE/DELETE, account mutation, mapping or role mutation policy. Dependencies form
consents -> user_roles -> app_users and profiles -> app_users, with no back edge.
Check all policy subquery privileges against the column matrix; no hidden definer
bypass or recursive lookup of the identity mapping is needed.

Propose FORCE RLS on these four operational request tables at eventual activation,
not in C.2 and not on inaccessible auth_identities by accident. If existing owner
maintenance must still work, explicitly scoped `TO lockin_migrator` maintenance policies
with `USING (true)` / `WITH CHECK (true)` are a separately reviewed owner allowance,
not a security guarantee. Without such allowance, FORCE denies owner DML; test and
document that behavior rather than disabling FORCE silently. Owners can remove FORCE
or change policies; superusers/BYPASSRLS bypass regardless. PostgreSQL documents
default denial, grant composition, owner bypass and the TRUNCATE/FK caveats in
[Row Security Policies](https://www.postgresql.org/docs/17/ddl-rowsecurity.html).

### Transactions, pools and privilege limits

- Every unit of work explicitly overwrites **all** actor settings with transaction-local
  values, even on reused connections. Public/anonymous work gets no private grants
  and no actor. Never use session-level SET for actors or SET ROLE from client input.
- Bind once before command savepoints. Rollback to a savepoint made after binding
  preserves the actor. Binding after a savepoint then rolling back past it removes
  that local setting. RELEASE preserves changes. Treat lost binding as denial; never
  reconstruct it from request fields in an exception path. Disallow actor switching
  within a transaction or nested session; use a new outer transaction.
- Commit/rollback ends SET LOCAL but restores any previous **session-level** value.
  Ordinary pool rollback is therefore insufficient if session-level contamination
  occurred. A reviewed checkout/reset hook must rollback, clear/verify every actor
  setting under correct autocommit semantics, and discard connections on reset failure.
  Until implemented/tested, do not activate runtime grants. Always overwrite and verify
  context at transaction start as well. No streaming response or external call holds
  this transaction; workers create their own context and Session.
- Parent-row locking and fresh authorization statements bound protected writes;
  MVCC reads in long transactions can observe old lifecycle state. Keep units short,
  lock/recheck before sensitive actions, and define revocation at the authorization
  boundary, not as retroactive cancellation of already read bytes.
- Do not install an “admin=true” setting, blanket worker policy or app-owned table.
  Privileged service paths need distinct authority and separately reviewed complete
  transactions. No migration/admin credentials in API process settings.

These transaction/savepoint properties follow PostgreSQL's
[SET documentation](https://www.postgresql.org/docs/17/sql-set.html); the cleanup hook
is a proposed engineering mitigation and does not exist in the inspected engine.

**Residual trust:** PostgreSQL custom settings are forgeable by a connection with
arbitrary SQL execution. A compromised lockin_app connection could set a victim's
UUID and epoch; same-row predicates would then accept them. Settings are application-
trusted context, **not cryptographically authenticated identity**, and RLS here
primarily limits missing-filter mistakes. Parameterized allowlisted queries, no raw
SQL interfaces, non-owner/NOBYPASSRLS, minimal grants, distinct privileged pools,
short transactions and negative tests reduce risk but do not cure SQL injection or
full application compromise. Independent database identity proof would need a
separately designed cryptographic verifier or separately authenticated DB identities;
neither is silently added. Return generic inaccessible-object/conflict errors because
FK/unique integrity checks can leak existence even with RLS. Do not claim FORCE makes
the owner untrusted. Retain runtime denial until these activation dependencies close.

## 8. Consent enforcement and revocation boundaries

The future service authorizer takes actor, operation, actual owner/resource scope,
required purpose set and currently active policy catalogue. It reads latest events
from authoritative storage, returns a bounded decision containing event revisions,
policy generation and epoch, and denies unavailable/stale authority. It is not a
global `has_consent` checkbox. Only optional information access/processing needs the
relevant purposes; all operations still need ordinary authorization.

Recheck before optional reads, projection materialization, enqueue, worker execution,
retry, each external transfer and publication. AI history to a provider may require
both AI purposes; GitHub-derived data to AI also requires GitHub scope and relevant
AI consent. Consent cannot substitute for repository selection, ownership, institution
membership, public share scope or provider credentials.

Queued work stores owner/resource references and expected consent revisions/policy
generation, not raw claims or an authoritative boolean. Withdrawal prevents queued
work and retries from starting; a later regrant does not revive old jobs automatically.
Any revision/policy mismatch cancels or requires newly authorized work. Workers
re-resolve identity state and current consent with their own service authorization;
never reuse a web transaction, Session or serialized ActorContext as authority.

Active workers check at bounded stages and before each further disclosure. On
withdrawal, stop new processing, cancel controllable work, suppress stale outputs,
invalidate controlled caches/public projections and invoke future reviewed processor
revocation/cleanup where applicable. A consent receipt does not provide a deletion
workflow. Derived outputs need owner/purpose/revision lineage before activation;
no audit/outbox/job tables are created now.

A check and an external send are not one atomic PostgreSQL transaction. Do not hold
account locks across network calls. Define the last authoritative pre-send check as
the internal authorization point; withdrawal racing after it may not prevent already
authorized in-flight transfer. Cancel best-effort, recheck before storing/publishing
results and retry nothing without renewed authority. If a feature requires zero
post-withdrawal transfer, it stays disabled until a reviewed cancellable dispatch
protocol meets that requirement. No legal cease-processing SLA is inferred from this
engineering boundary. Processor training/copies, delivered notifications, downloads
and screenshots may be irreversible; notices/contracts must explain verified limits.

Policy activation drains/stops old workers; snapshots/caches cannot independently
authorize. Production requires measured invalidation/cancellation bounds and an
approved authoritative policy transition protocol. Unknown vendor deletion behavior
or stale mixed-version workers are blockers, not grounds to claim immediate revocation.

## 9. Privacy/legal dependency reassessment

Reviewed official sources on 4 December 2026; this is a technical checkpoint, not
a compliance finding. The following statements distinguish legal text from LockIn's
unresolved applicability and proposed safeguards.

| Classification | Finding |
| --- | --- |
| Verified enacted text | DPDP Act sections 4–6 distinguish consent and certain legitimate uses, require purpose-specific affirmative consent/notices and address withdrawal; section 8 concerns fiduciary obligations/erasure, section 9 children. The Act defines a child as under 18. These are text observations, not a finding that every provision is currently effective for LockIn. [Official Act](https://www.meity.gov.in/static/uploads/2024/02/Digital-Personal-Data-Protection-Act-2023.pdf) |
| Verified phased commencement | G.S.R. 843(E) phases provisions: specified machinery initially, section 6(9)/27(1)(d) after one year, most substantive processing provisions after eighteen months. Thus on this checkpoint date, treating all substantive DPDP duties as already commenced would be incorrect. Rule 1 separately phases Rules: 1/2/17–21 initially, 4 after one year, 3/5–16/22/23 after eighteen months. [Official commencement](https://www.meity.gov.in/static/uploads/2025/11/c56ceae6c383460ca69577428d36828b.pdf), [Official Rules](https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf) |
| Proposed safeguards | Adult-only private pilot, minimal fields, no raw private telemetry, inactive optional purposes by default, immutable notice references, short transactions, no real data in C.2/C.3. Adult declaration is neither reliable age assurance nor general legal permission |
| Unresolved legal questions | Controller/fiduciary and processor roles; applicable jurisdictions and other current laws; basis for each necessary operation; exact commencement/applicability at launch; age assurance/minor exclusion and accommodations; lawful retained proof versus erasure; vendor transfers/training/subprocessors; institution/public-sharing disclosure; rights/recovery access; incident duties and communications rules |
| Production release blockers | Reviewed notices/terms and policy artifacts, table/object/provider/backup retention schedule, functioning rights and erasure paths, adult-pilot eligibility controls, vendor agreements/limits, authentication/security verification, scoped institution/public workflows and tested revocation/cleanup. Recheck law at release rather than infer a compliance grace period |

Do not call LockIn's internal consent ledger a registered statutory Consent Manager.
Do not import GDPR terminology as an approved Indian-law basis or call core processing
legally mandatory without a specific applicable obligation. No regulatory compliance
is claimed. This report adds no retention duration: earlier 24h/30d/7–30d suggestions
remain unapproved, as does any cohort-size threshold.

Safe pre-policy work after developer approval: synthetic-only table/model/guards,
ordering, exact retry handling, policy-version rejection, disabled-purpose catalogue,
effective-consent calculation and disposable database tests. Synthetic grant records
must never be seeded as real student consent. Operational collection, processor calls,
real notices, retention execution, erasure or privacy/audit workflows remain outside
both implementation prompts.

## 10. Required acceptance and testing strategy

Tests below are proposals, not newly executed tests. Add new names to the existing
required gate without replacing any old identity. Use bounded barriers/events and
independent real connections, no timing sleeps or SQLite substitution for PostgreSQL.

| Area | Unit/contract acceptance | Real PostgreSQL acceptance |
| --- | --- | --- |
| Grants/withdrawal | First grant, withdrawal without grant, repeated distinct actions, no event denied; owner derived from actor | Aware timestamps, UUID IDs, FK/constraints, revision 1..n, latest across purpose |
| Policies | Unknown/retired version rejects grant; old withdrawal allowed; replace v1 with v2 denies v1; receipt is not current state | v1 grant/v2 grant/v1 withdrawal remains denied even if queried for v1 or v2; equal/reversed clocks never change revision order |
| Replay | Same key/exact payload returns old receipt before current-policy check; changed purpose/boolean/version/precondition conflicts | Lost-response retry, concurrent same key one row; concurrent changed payload conflict; rollback then retry creates one committed event |
| Concurrent writes | Grants require explicit expected revision; withdrawal cannot be blocked by stale precondition | Two grants one wins; grant/withdrawal either order ends denied; lifecycle transition versus append serializes on parent; overflow bounded |
| Append-only | No edit/delete service; sanitize persistence errors | UPDATE/DELETE fail even via ordinary owner DML; runtime lacks TRUNCATE/DDL/trigger/sequence/function authority; document owner/admin bypass |
| Authorization | Capability and same-owner checks; no client role/status/UUID trust; every denied state; epoch mismatch | Cross-student S/I/U denial; role mutation denied; missing/empty/malformed/noncanonical UUID/epoch and anonymous context deny; forged victim context explicitly demonstrates residual trust rather than a false security claim |
| Pool/transactions | Bind once, no actor switching, cleanup on all exits | Same physical backend PID reused A -> B -> anonymous; commit/rollback and exceptions; seeded session-level contamination reset; reset failure discards connection; no context leakage |
| Savepoints | Context bound before nested commands; rollback of failed append leaves outer work usable | Savepoint before/after binding, rollback past binding, release behavior, nested mutation failures; context loss denies; rolled-back revision not persisted |
| Lifecycle | pending/suspended/deletion_pending/deleted deny; no normal rights bypass | Fresh persisted state/epoch check after transition; concurrent lock serialization; stale worker/actor denies; no resurrection |
| Fence/provisioner | Same allowlist on migration and reprovision | Inject private table/column/function grants, rerun provisioner twice, verify revocation and catalog reads; future authorized column allowlist survives only deliberate provisioner update |
| Migration/metadata | Only consent model registered; original hashes retained; no unrelated dependencies | Fresh 0001->0005; 0005->0004->0005; repeated head; metadata diff empty; exactly eight domain tables plus Alembic metadata after C.2; old identity/catalog/vector data survive cycle |
| Workers | Cancel stale queued jobs; no retry refresh of grant precondition; fail closed on policy mismatch | Synthetic authorization decisions use fresh transactions and persisted revisions; live provider cancellation, token revocation and authenticated IDOR remain separate release tests |

Preserve these **17 existing required integration names verbatim**:

```text
test_migration_upgrade_downgrade_repeated_upgrade
test_authenticated_runtime_and_vector
test_migration_owner_and_default_dml_privileges
test_real_cache_ping_and_unique_key_cleanup
test_real_readiness_and_unavailable_dependencies
test_graph_integrity_and_atomicity
test_graph_permissions_and_reprovision
test_graph_opposing_edges
test_graph_publication_mutation_retirement_races
test_graph_database_exact_limits
test_identity_atomic_provisioning
test_identity_lifecycle_and_epochs
test_identity_database_constraints
test_identity_runtime_denial_and_rls
test_identity_provisioner_rerun
test_identity_concurrent_provisioning_and_epoch
test_identity_migration_cycle
```

The “authenticated runtime” test authenticates PostgreSQL credentials, not a student
token. C.2 retains the runtime-denial tests unchanged in meaning. C.3 can test proposed
policies with tightly scoped synthetic role/grant fixtures inside disposable instances;
do not activate production grants or weaken denial assertions to make tests green.
Any later activation must replace current-denial expectations only under separate
approval, while preserving identities and meaningful equivalent coverage.

Run the repository's full required gates for later foundation implementation, with
Docker Linux daemon check first and only isolated `lockin-ci-<uuid>` projects/tmpfs;
zero real-test skips, owned cleanup on success/failure and no developer volume access.
Record actual command outcomes and warnings. The present documentation checkpoint
ran the unit/engineering suite and static checks only; setup, frontend build, full
backend quality/audits, isolated PostgreSQL, workflow and secret gates were not rerun.

## 11. Decision cards for developer approval

Every recommendation below is pending. Acceptance refers to section 10 as applicable;
performance/cost observations are design expectations, not measured results.

| Decision / canonical basis | Alternatives and recommendation / technical rationale | Security and privacy implications | Performance/cost | Acceptance, residual risks, dependencies/blockers |
| --- | --- | --- | --- | --- |
| C1 Ledger, FR-01/NFR-03, SQL consents comment | Mutable latest row; timestamp-only events; revisioned append ledger. Recommend ledger with server UUID/time, per-purpose bigint revision and same-user lock: deterministic history without another state table | No silent overwrite; bounded non-content proof still person-linked; owner remains trusted | One indexed latest lookup plus parent lock/event; same-user purposes serialize, no provider cost | Ordering/concurrency/append tests; contention and retained-data risk; approve columns, guards and FK deviation before C.2 |
| C2 Retries, PRD-B086/NFR-06 | Ignore duplicates; unique boolean; request-key receipt. Recommend user-wide UUID key plus exact stored payload and grant precondition | Stops retry resurrection/conflicting replay; keys must not encode PII; historic receipt must not claim active permission | One unique index and lookup per write; storage grows by events | Duplicate/race/lost-response tests; cannot prove an affirmative UI action by storage alone; derived API contract approval required |
| C3 Policy/purposes, FR-11/12/20/24/27/28/30, NFR-03/04 | Single broad checkbox; dynamic DB registry; controlled catalogue. Recommend eight candidate boundaries and latest-before-version evaluation, fixed synthetic catalogue first | No obsolete policy revival or hidden training scope; legal classification/notices remain unresolved | Small static lookups; deployment drain cost for replacement; no extra table now | Retired-policy/withdrawal tests; mixed deployments and catalogue authority block production; approve purpose names and granularity |
| C4 Retention, NFR-03, source CASCADE | CASCADE; NO ACTION; immediate anonymization. Recommend NO ACTION until explicit erasure design | Prevents accidental loss of proof but is not indefinite retention authority; future erasure may require controlled guard changes | FK/index storage and future cleanup cost | FK/downgrade tests; legal basis/schedule/rights workflow release blockers; explicit source deviation approval |
| C5 Actor, FR-01/29, NFR-01, SDD identity boundary | Client IDs/roles; provider-specific actor; minimal server-resolved context. Recommend exact issuer/subject resolution and live lifecycle/epoch/capabilities | Stops client authority claims; adult declaration and epoch alone do not verify eligibility or revoke provider tokens | DB lookup per unit unless reviewed invalidation; no paid provider chosen | Synthetic owner/lifecycle tests then live token/IDOR/session tests; trusted resolver and revocation contract unresolved |
| C6 Roles/grants, NFR-01, original SQL separate-role note | Migrator in handlers; broad runtime CRUD; narrow command/resolver boundaries. Recommend current fence, later minimal columns and separately reviewed privileged identities/interfaces | Shrinks blast radius; no role self-elevation; separates mapping/privacy authority; owner/admin compromise persists | Extra pools only if approved, connection capacity and credential operations cost | ACL/reprovision tests; exact new-role/function contracts and operator approval required; no identity created now |
| C7 RLS, FR-01/NFR-01/03 | App-only; immediate custom-setting policies; deferred app+RLS. Recommend zero-policy denial now, conditional nonrecursive expressions plus FORCE/reset tests later | Mitigates query mistakes; GUC forgery, FK leaks, MVCC and owner bypass explicitly remain | Policy PK lookups and pool reset overhead need measurement, no claimed percentile | Cross-owner/context/pool/savepoint tests; trusted authentication and reset protocol block runtime activation |
| C8 Worker enforcement, FR-11/20/27/28, NFR-03/04/06 | Enqueue checkbox; cached snapshot; fresh decisions at boundaries. Recommend revision/policy/epoch reauthorization and cancellation on stale work | Limits withdrawn processing, no revival on retry; in-flight disclosures cannot be rolled back atomically | More authoritative reads/cancellation work; no worker/provider implemented | Synthetic race/retry tests; actual worker/projection lineage, vendor terms and cancellation bounds remain blockers |
| C9 Adult pilot/legal, FR-01/NFR-03, PRD block 90 | Collect minors now; declaration as compliance; adult-only restricted pilot after review. Recommend synthetic data until notices/eligibility/rights/vendor gates close | Avoids claiming legal basis or compliance; declaration insufficient, other current laws still require review | Legal/operational review cost unestimated and not authorized spend | No real data in fixtures; prelaunch legal revalidation and operational rights controls required |
| C10 Delivery split, DEC-003/004, migration registry | Combine persistence+auth+workers; separate slices. Recommend 0005 persistence only and independently authorized C.3 synthetic authorization foundation | Avoids opening private access just to exercise consent; no extra tables/identities silently added | Two focused reviews/test suites, less coupled rollback | Full foundation gates later; no code until explicit approval; later RLS migration number must be reconciled with illustrative 0006 institutions before reservation |

## 12. Narrow implementation prompts to approve separately

### Task 005.3C.2 — synthetic consent persistence

“On the explicitly selected branch, verify 005.3B ancestry and read this checkpoint,
canonical sources, traceability and current decisions. Implement only the developer-
approved C1–C4/C10 subset: one private consents model and linear revision 0005 from
0004; the exact approved columns, constraints, NO ACTION deviation, locking/invoker
guards, idempotent command and effective-consent helper described here. Enable only
synthetic policy artifacts in tests; leave optional production processing disabled.
Keep request-runtime private grants at zero and RLS enabled with zero policies/no
FORCE. Commands are internal synthetic primitives under caller transactions, not
authorization or public endpoints. Preserve 0001–0004, all original hashes, catalog
behavior and the 17 required real-test identities; add required consent integration
identities and meaningful tests, update deviation/ownership/migration/traceability
evidence and implementation report. Run full required foundation gates in isolated
tmpfs infrastructure with cleanup. No new roles, dependencies, live auth, real data,
policy registry table, provider calls, API/frontend, privacy/audit/worker/institution
features, developer database mutation or Git publishing. Stop and report contradictions
instead of widening scope.”

Approval must explicitly freeze eight purpose codes versus any requested narrower
subset, synthetic policy registry contract, expected-revision/replay semantics,
source FK deviation, guard limits and no-runtime-activation boundary. If a developer
changes these recommendations, reconcile the report before implementation.

### Task 005.3C.3 — synthetic authorization and RLS foundation

“After separately approved C.2 and a new explicit developer authorization, implement
only the approved provider-independent ActorContext validation, authorization predicates
and transaction/pool context wrapper. Use server-derived synthetic actors in tests.
Test the proposed self-row/active/epoch policies and exact column matrix only through
disposable PostgreSQL fixtures; preserve deployed runtime denial until a separately
approved live identity-resolution/session contract satisfies the activation gates.
Cover malformed/missing/forged context, all account states, cross-student operations,
role denial, owner/FORCE behavior, same-backend connection reuse, session contamination,
commit/rollback/savepoint/nested behavior and cleanup failure. Keep all existing
integration identities and add required authorization cases without weakening gates.
Do not introduce a new identity/definer interface without its exact separate approved
contract. No provider/library setup, external calls, live protected endpoint, privacy
worker, institution scope, role assignment workflow or frontend. If activation is
requested, stop until authentication trust and resolver privileges are reviewed;
GUC settings alone are insufficient. Reconcile illustrative migration numbering
before proposing any later operational policy migration. Run required gates and record
actual evidence, residual risks and disabled functionality.”

Approval of synthetic C.3 does not approve operational policy/grant installation.
Any operational authorization migration and provisioner allowlist update need their
own exact review and explicit activation authorization; do not edit 0005 retrospectively.

**Checkpoint disposition:** architecture review complete; all recommendations pending
developer approval. No implementation is authorized by this report.
