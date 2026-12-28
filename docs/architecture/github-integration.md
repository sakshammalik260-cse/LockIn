# GitHub integration

Task 005.8C implements internal synthetic GitHub integration under
[approved G1-G7](../engineering/task-005.8C-proposal.md). The
[verification report](../engineering/task-005.8C-report.md) documents
the baseline, tests and measurements. Production processing is disabled.

## Product and source boundaries

| Source | Requirement and scope |
| --- | --- |
| [PRD, block 52](../product/PRD.md) and [SDD](SDD.md) | FR-20 P1 requires minimum-scope OAuth, repository opt-in, revocation and disconnection, metadata distinct from verified work, and private ingestion off by default. The SDD groups this under Career and projects and maps FR-20 to Integration / repositories. PRD block 26 places GitHub in P1 practice and projects. Block 81 describes development tooling. |
| [PRD, blocks 52 and 59](../product/PRD.md) | FR-01 governs account and consent. FR-18 covers guided projects, FR-19 role-specific readiness, FR-23 P1 editable resumes from approved profile/project evidence with factual claims and eventual PDF export, and FR-27 P1 private portfolios with source-linked achievements, user-controlled sharing, revocation, export and self-report labels. |
| [AI/ML architecture, section 6](../specifications/original/AI_ML_ARCHITECTURE.md) | Opt-in repository metadata, student-selected evidence, optional artifact review and no automatic authorship. The [reference functions](../specifications/original/intelligence_reference.py) illustrate assessment, readiness and weekly calculations. They supply no GitHub attribution or scoring rule. |
| [API guide](../specifications/original/API_GUIDE.md) and [OpenAPI](../specifications/original/openapi.yaml) | Student POST connect initiates OAuth with state and PKCE. GET repos lists opted-in accessible repositories. PUT repos selects IDs. DELETE revokes and unlinks. The separate GET callback checks state, exchanges a code server-side and binds the initiating account. These are future API contracts. |
| [OpenAPI components](../specifications/original/openapi.yaml) | `Repo` requires only `provider_repo_id`, `name`, `url` and `selected`. `RepoSelect` supplies `provider_repo_ids`. `RepoPage` returns items and nullable `next_cursor`. That cursor pages a list. Neither its format nor a durable provider checkpoint is specified. |

The original [traceability matrix](../specifications/TRACEABILITY.csv) maps FR-20 to
NFR-01 (object authorization and security), NFR-03 (minimization, consent, export,
deletion and redaction) and NFR-04 (AI safety, including controlled sources and
factual output). The ownership registry also maps NFR-06 (recovery and provider
outages) and NFR-08 (operational signals without personal identifiers). NFR-05
motivates local measurement. Its proposed staging API target is a separate release
test. NFR-02 applies to any future untrusted execution. NFR-07 and NFR-09 retain
their accessibility and content-review scope.

The original requirements specify no contribution feed, commit or pull request
attribution, language percentages, repository showcase format, sync schedule or
history. These are requests for this milestone. Issues, reviews and creation events
have no approved activity contract. The source does not assign a skill to a language.

## Ownership and persistence

[DATABASE.md](../specifications/original/DATABASE.md) and [SQL](../specifications/original/schema.sql)
label both tables `career`. The [ownership registry](../../database/schemas/domain-ownership.md)
and [dependency graph](domain-foundation/dependency-graph.md) refine that grouping.
The proposed inventory originally called this slice external_integrations.
Approval names it `0020_github_integration` after `0019`. The original pair and
two approved extensions belong to Integrations. The table below describes source
coverage before the approved changes.

| Source table | Supported | Missing or conflicting |
| --- | --- | --- |
| `integrations` | UUID, student FK, provider, unique student/provider, scopes and nullable revocation time | Mandatory `encrypted_token_ref` conflicts with credential-free fixtures. No provider subject, global subject uniqueness, login, connection timestamps, revision, consent binding or command identity. |
| `repository_links` | UUID, integration FK, stable provider repository key unique within connection, JSON metadata and nullable sync time | No typed owner, visibility, provenance, selection lifecycle, freshness ordering, snapshot, cursor or contribution identity. |
| Both | Source FKs cascade from user to connection to repository | Cascades can remove history. Historical references need explicit deletion rules under DEC-003. |

The original DATABASE.md consistency rules 1, 5 and 6 recommend three
attempts, encrypted secret-store references and revocation before deletion.
They do not define a GitHub retry schedule, consent withdrawal purge or
retention duration. The source's generic jobs and provider events do not define contribution storage.
[Operations](durable-operations.md) implements leased jobs, outbox, idempotency,
audit and usage. Its short replay window cannot serve as permanent source identity.
The internal `github.sync` job and seven events are registered for synthetic use.

Identity owns accounts, roles and consent. Integrations exposes student-scoped
projections. Projects owns portfolio artifacts and shares. Career owns resumes.
Application workflows pass authorized facts between owners, with no new
Career-to-Integrations dependency. Intelligence remains the sole owner of evidence,
mastery and readiness.

## Eligibility and data flow

The [consent ledger](../engineering/consent-source-deviations.md) supports
`github_integration` as an engineering purpose. The [authorization contract](authorization-foundation.md)
limits current optional decisions to synthetic checks. The default catalogue denies
processing. An injected synthetic policy can establish an effective grant only for
an active account with the latest affirmative event at the active version.

Synchronization requires explicit connection intent, a live connection,
active student role and account, matching epoch and exact latest grant ID, revision
and policy version, plus explicit repository selection. Intent, consent, connection,
eligibility and actual provider access have separate meanings. A grant alone cannot
link an account. Withdrawal, suspension, deletion pending or disconnection blocks new
work and stale results. Regrant requires explicit authorization. A disconnected
connection stays disconnected. Withdrawal does not erase history.

The workflow uses a short transaction to validate and claim work, then a deterministic
fixture adapter outside the transaction. A second transaction checks ownership,
consent, selection, connection revision, job lease and generation before applying
a complete bounded result. Retryable errors, rate limits, incomplete pages and
permanent failures leave the last successful checkpoint intact. The [proposal](../engineering/task-005.8C-proposal.md)
defines the requested ordering, limits, replay and failure rules.

## Portfolio, resume and skill boundaries

[Portfolio and resume](portfolio-resume.md) permits links to assessment evidence and
project sources or a standalone self-report. The frozen [ResumeBody v1](resume-body-schema-v1.md)
requires project enrollment for project claims and explicitly lists GitHub as
unavailable. A free-text URL or student-entered achievement cannot provide server
attribution. The private showcase pins a selected observation. A separate
read-only factual projection can describe that source without altering the frozen
builder, JSON export or finalized versions.

[Evidence admission](evidence-mastery.md) requires an authorized assessment source.
Repository ownership, language, counts, visibility, stars, forks and fixture activity
cannot create evidence or estimates. [Career readiness](career-readiness.md) retains
assessed attainment, evidence coverage and verified target coverage. Overall readiness
remains unavailable. Weekly scoring and [project recommendations](project-recommendation.md)
retain their existing inputs. An unknown skill stays unknown.

## Implementation contract

The [migration](../../database/migrations/versions/0020_github_integration.py)
contains the exact DDL. The [approved inventory](../engineering/task-005.8C-proposal.md)
lists fields, foreign keys and indexes. Original tables use NO ACTION. The
additional relations are in the [extension registry](../../database/schemas/approved-extensions.json).
The four tables use invoker guards, fixed search paths, no-policy RLS, no FORCE
and zero runtime or PUBLIC grants. A revoked subject remains reserved. The
credential reference is always NULL and scopes are empty.

Use [workflow commands](../../apps/api/src/lockin_api/application/workflows/github.py)
with a clean explicit READ COMMITTED transaction and a synthetic policy
catalogue. The trusted internal user UUID is a fixture input. The workflow reads
current status, student role and epoch under the student lock, then checks the
latest grant. Command identity is permanent by student and UUID. The SHA-256
request fingerprint includes the action, expected revision and canonical input.
The short Operations reservation points at the receipt. Replays recheck access,
never repeat writes or emit events, and reject changed payloads. Disconnect
alone permits owner revocation during suspension or deletion pending without
current consent. Reauthorization needs a newer effective grant and the same
subject, clears selection and checkpoint, and fences earlier work.

The selection command replaces the explicit set. New links await an affirmative
observation. Private metadata requires per-link opt-in. Deselecting a link
disables reads and retains history. Selection changes increment the selection
and connection revisions, clear the checkpoint and cancel unfinished jobs.
Identical selection produces a receipt without a change event. A confirmed
denial suppresses the link without advancing the successful checkpoint.
Incomplete pages never imply access loss.

### Transaction protocol

1. Start sync with expected revision. The student lock serializes commands.
   Lock idempotency scopes before connection, selected links, job and outbox.
   A partial unique index protects the one unfinished sync invariant.
2. Claim by command UUID and worker UUID. The job pins the receipt UUID and
   generation. Commit the caller transaction. The claim gate rejects open and
   rolled-back claims. Retrieve through the [fixture adapter](../../apps/api/src/lockin_api/integrations/provider.py)
   outside the transaction. Provider responses carry subject, scope digest,
   observation time, snapshot and start cursor. Continuations stay in memory.
3. Reconcile a complete result under the student lock in a new transaction.
   Recheck role, status, epoch, exact grant, connection and selection revisions,
   checkpoint, worker, generation and lease. Bulk-read keys, reconcile by
   source time and fingerprint, then complete the job, receipt and event in
   the same savepoint. The caller controls the outer commit. Any failure rolls
   back the entire window. External delivery can repeat.
4. Resolve a failed result in a separate transaction. Cancel invalidated work.
   Retry transient failures from the last successful checkpoint. A permanent
   error, exhausted attempts or a hint exceeding 24 hours ends the job as
   failed. Manual retry requires a fresh command and current authorization.
   Recovery can terminate a job independently. Reconcile its receipt before
   admitting more work. Terminal reconciliation is idempotent.

### Observations and limits

The [typed contracts](../../apps/api/src/lockin_api/integrations/contracts.py)
enforce strict fields, UTC-aware timestamps and exact account attribution.
Provider keys are printable non-space ASCII, up to 128 bytes. Cursors use the
same alphabet up to 512 bytes. The metadata and snapshot ceilings are 16 KiB
each, using compact sorted JSON, Unicode preserved and UTF-8 bytes counted.
Text lengths count Unicode code points. Login, repository name, description
and URL allow 100, 200, 2,000 and 2,048 characters respectively. Language
labels allow 32 unique entries of 64 characters each. No truncation occurs.

A page carries up to 100 items, default 20. Ten pages and 1,000 input items
include duplicates and access decisions. Each decoded page is at most 256 KiB
and each operation at most 2.5 MiB including envelopes. Repeated exact records
collapse, equal-time conflicts and older observations fail, and strictly newer
mutable observations advance revisions. Immutable attribution and occurrence
times cannot change. A merged pull request cannot regress. The merge describes
the outcome of a submitted request and identifies no merge actor.

Repository listings expose ownership, contribution, fork and visibility
independently. Commit author and committer are checked separately. Missing or
other-person identities establish no personal activity. Listings use
(created_at, id) with owner filtering and limits of 1 through 100, default 20.
There is no lifetime repository or activity cap.

### Private snapshot and preview

[Application composition](../../apps/api/src/lockin_api/application/workflows/github_portfolio.py)
requires an explicit owned link, optional owned activity and affirmative
fixture access. Projects validates and persists the immutable source, including
subject, connection, repository, activity, timestamps, revisions, fingerprints,
attribution and selected facts. The database independently compares the pin
against the owned rows. Generic artifact reads expose the linked flag.
Sharing and visibility changes to shared are blocked. A historical pin survives
rename or disconnection. Preview rechecks access and exact source versions.
Stale references require a fresh explicit selection. Each item is labelled
synthetic. Preview accepts 1 through 64 owned active artifacts and at most
128 KiB canonical output. GitHub artifacts are excluded from v1 resume assembly.
No language mapping, mastery admission or readiness change occurs.

## Production dependencies

Terminal disconnection is limited to this milestone. Production reconnection and privacy erasure require separate review. A future authorization review must resolve the PRD OAuth requirement against the
chosen mechanism, including any GitHub App alternative, minimal scopes, state and
PKCE, initiating-session binding, secret-store references, revocation, access
changes, failure recovery and deletion. Production credentials, provider calls,
workers, webhooks, public routes, publication and runtime grants remain deferred.
No repository content, cloning, execution or scraping is needed for this design.
