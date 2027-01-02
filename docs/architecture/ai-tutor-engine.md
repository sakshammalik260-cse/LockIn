# AI Tutor Engine architecture

**Task 005.9A.2 · Internal synthetic text tutor for FR-11.** The
[decision register](../decisions/decision-register.md) records T1–T10.
The [proposal](../engineering/task-005.9A-proposal.md) maps the source
requirements. The [report](../engineering/task-005.9A.2-report.md) records
verification. The approved schema is a future design. The implemented
workflow stores synthetic fixture state only in process memory.
[Original AI/ML §§1, 5–7](../specifications/original/AI_ML_ARCHITECTURE.md)
distinguish generative teaching from authoritative learning decisions.

## Internal implementation

The [Mentor package](../../apps/api/src/lockin_api/mentor/engine.py) is an
internal library. A trusted test supplies a function from student UUID to a
frozen [OwnerSnapshot](../../apps/api/src/lockin_api/mentor/context.py).
Every operation checks the active student actor and the snapshot's exact
actor. Each snapshot contains only that owner's synthetic projections,
including the current grant events and public lessons. The fixture boundary
is responsible for exact ownership, graph membership, eligibility assertions
and coherent snapshot replacement. It cannot authenticate a real caller.

- **Contracts.** [Schema 1](../../apps/api/src/lockin_api/mentor/contracts.py)
  uses frozen, strict DTOs, UUIDs, UTC, exact decimal facts and bounded tuples.
  A turn carries a stable client ID, explicit selection, expected conversation
  revision and command key. The engine revalidates copied commands and provider
  results. The provider sees a reduced teaching view with labels, selected
  text and opaque request-local handles. The owner, grant IDs, priors and
  private assessment data stay outside the envelope.
- **Repository.** Create a conversation with a stable creation ID. Submit a
  turn to receive an accepted request. Call generation separately, then read
  status, ordered history or usage. A single repository lock serializes
  admission, claims, finalization, cancellation and closure. Provider calls
  and retry waits run outside the lock. One live turn per thread and two
  per student are allowed. Commands retain their replay identity for this
  repository's lifetime. A duplicate uses the existing result or current status.
- **Limits.** One instance holds at most 128 threads, 512 turns, 1,024
  messages, 1,024 command keys including alternate replay keys and 1,536
  attempt records. Closed threads still consume capacity. Rejection with
  `capacity_exceeded` preserves existing receipts. Paging uses the last owned
  conversation or message UUID as a cursor with 1–100 rows. Conversation
  order is descending creation time and UUID. Messages follow turn and position.
- **Freshness.** Before dispatch, each retry, finalization and delivery,
  recheck the exact synthetic grant tuple and selected facts. Recompute
  the eligible passages. Check the rights of earlier selected pairs and
  their source dependencies. Stale or inaccessible results are withheld.
  A changed selection can block the requested history page. No history
  enters an envelope without explicit pairs.
- **Grounding.** [Lesson matching](../../apps/api/src/lockin_api/mentor/retrieval.py)
  operates on bounded fixture metadata and typed public lesson sections.
  Each handle includes the request UUID and an ordinal. The adapter supplies
  references to these handles. The server constructs exact citation records
  from the captured passages. Source-dependent requests require a valid
  citation. General teaching without a match has an empty citation list.
- **Teaching.** The [offline provider](../../apps/api/src/lockin_api/mentor/provider.py)
  handles exact authored prompts and scripted failure cases. Its blocks and
  token counts are stable for equal semantic inputs. Each hint topic has
  three steps. Only a successful response advances the sequence. Practice
  stays ungraded. A declared assessment link fails validation.
- **Usage.** [MemoryUsage](../../apps/api/src/lockin_api/mentor/usage.py)
  records one claim per attempt and known token counts by operation UUID.
  Identical acknowledgements replay. A later known count can fill an absent
  value, including after cancellation. Conflicting facts fail. Costs stay null.
- **Limits of the boundary.** A cooperative stop signal cannot interrupt an
  uncooperative provider. A late result cannot change the winning terminal
  state. A synchronous provider can occupy its caller until it returns.
  The 60-second deadline fences success and redispatch. There is no background
  sweeper. An accepted turn needs a generate, cancel or close command.
  Process restart loses all state. The lock provides process-local exclusion
  only. External snapshot changes and repository actions have no shared
  database transaction.

## Ownership and data flow

The future service integration follows the existing FastAPI modular monolith. The application workflow composes owner
services and supplies immutable projections. Mentor owns private threads, turn state,
teaching policy and the provider port. Retrieval owns licensed passage selection.
Catalog owns publication, review, skills, graphs and content. Identity owns actor
and consent truth. Operations owns command receipts and usage. The
[domain graph](domain-foundation/dependency-graph.md) permits Mentor dependencies
on Identity, Retrieval, Intelligence and Planning. The workflow obtains Career,
Catalog, Learning and Operations projections directly. No reverse service imports.

1. Resolve the trusted synthetic student, validate the command and check ownership.
   Bind explicitly requested context to current consent. Reject invalid scope before
   reading optional data.
2. Capture bounded public candidates and owner projections. Recheck the identity,
   selection, provenance and expected thread revision under the appropriate locks.
   Commit the user message, request and command receipt together.
3. Claim a single attempt under a short transaction. Recheck consent and source
   eligibility before dispatch. Call the fixture outside the transaction with a
   deadline and cancellation signal. The provider receives only the selected text
   and opaque references, with no database, tools, network or mutation authority.
4. Validate the structured result and recheck authority, freshness and the attempt
   fence. Commit the final outcome, known usage and at most one assistant message
   atomically. Release a successful response only after commit. On rejection,
   return a stable status and, where permitted, separately offered reviewed links.

The initial workflow supports only synthetic subjects and approved fixture content.
[Authorization](authorization-foundation.md) currently grants two own-resource reads.
A synthetic student scope is a trusted fixture boundary, never a public resolver.
Production access needs a separately reviewed identity, capability and privacy policy.

## T1–T2 · Persistence inventory

The [original SQL](../specifications/original/schema.sql) and
[ownership registry](../../database/schemas/domain-ownership.md) assign private
threads and messages to Mentor. The registry separates Retrieval from the original
Mentor label for chunks. The [migration plan](../engineering/domain-migration-plan.md)
places the pair in 0023 and chunks in 0024. The approved 0023 design adds one
explicit extension, **mentor_requests**, to the pair. Under the planned order,
seven tables precede Mentor. The projected inventory after 0023 is 62 models
and 63 tables including Alembic. Recount at implementation.

### Existing owners and references

| Owner | Existing tables | Tutor boundary |
| --- | --- | --- |
| Identity | `app_users`, `user_roles`, `consents` | Active student and epoch, purpose, exact grant event, revision and policy. No profile dump. |
| Career and Catalog | `enrollments`, `career_roles`, `role_versions`, `role_requirements`, `graph_versions`, `skills`, `skill_edges` | One student's pinned enrollment and relevant prerequisite closure. |
| Catalog | `content_items`, `content_versions`, `content_skills`, `content_reviews`, `assets` | Exact approved public material, version-to-skill mapping, license and review proof. Paper metadata is a content kind. |
| Learning and Coding | `lesson_progress`, `attempts`, `question_keys`, `code_runs`, `judge_cases` | Optional selected lesson status only. Learning controls assessment hints, grades and feedback. Private scoring and execution records stay outside the prompt. |
| Intelligence | `model_versions`, `evidence_events`, `skill_estimates`, `revision_states`, `revision_history`, `weekly_reports` | Scoped skill summaries and due items. No raw evidence, weekly report, prior or score write. |
| Planning | `plan_versions`, `plan_tasks`, `availability`, `commitments` | Selected active tasks only. No calendar, commitments or planning mutations. |
| Operations | `idempotency_keys`, `usage_events`, `jobs`, `outbox`, `audit_events` | Use the first two. No new worker, event kind or unrestricted audit payload. |

The source stores generated text and citations in `messages`. There is no separate
tutor feedback, response, context, provider call or budget table. Assistant feedback
is teaching text. Assessment feedback belongs to Learning and interview feedback to
the future `interview_sessions` contract. Student ratings would need a separate
purpose, ownership and retention review. A model output cannot create a grade.

### Approved future 0023 design

Revalidate the exact schema before DDL. The current task adds no migration.

All three tables are in `lockin`, owned by Mentor. Fields are required unless marked
`?` (nullable). UUID primary keys are server-generated, nonzero and immutable.
Times are server UTC `timestamptz` using the database clock. All FKs use NO ACTION.
Preserve the original columns below, with additions identified separately. Replace
source cascades with explicit erasure ordering. Use named constraints, invoker
guards, no-policy RLS without FORCE and zero PUBLIC or runtime grants. Block
ordinary DELETE, TRUNCATE and changes to immutable fields. No new grants.

#### conversations

| Origin | Columns |
| --- | --- |
| Source | `id uuid PK`, `user_id uuid FK app_users.id`, `mode text`, `created_at timestamptz` |
| Extension | `creation_id uuid`, `creation_fingerprint text`, `state text`, `revision bigint`, `closed_at timestamptz?` |

Unique `(id,user_id)` supports composite owner FKs. Unique `(user_id,creation_id)`
makes creation replayable for the retained lifetime. Index
`(user_id,created_at DESC,id DESC)` for stable owner paging. Creation binds a
canonical payload fingerprint to the command. The same ID and payload return the
current owned thread. A different payload conflicts. The source mode enum is
`teacher, doubt, career, planning, project, research, code_review`. Enable
`teacher, doubt, code_review` for fixtures. Reject other modes as unavailable.

Start `open` at revision 1. The thread lock serializes admission and closure.
Each accepted turn increments revision once and uses that new value as its
`turn_no`. Completion and replay leave the thread revision alone. Closure requires
the expected revision, cancels live work in the same transaction, increments once
and sets `closed_at`. `closed` is terminal and excluded from normal reads. Closing
is a processing fence pending approved erasure, distinct from a completed deletion.

#### mentor_requests · approved design extension

The original schema has no durable state for a turn with a user message but no
answer. Operations receipts must complete in their transaction and expire after
24 hours. A request row preserves the original outcome beyond that window and
fences cancellation, late results and duplicate dispatch without putting status
or empty assistant bodies into the transcript.

| Purpose | Columns |
| --- | --- |
| Identity | `id uuid PK`, `conversation_id uuid`, `user_id uuid`, `turn_no bigint`, `client_message_id uuid`, `request_fingerprint text` |
| Lifecycle | `state text`, `revision bigint`, `created_at timestamptz`, `deadline_at timestamptz`, `finished_at timestamptz?`, `failure_code text?`, `retryable boolean` |
| Teaching | `intent text`, `level text`, `hint_topic_id uuid?`, `hint_step smallint?`, `retry_of_id uuid?` |
| Provenance | `auth_epoch bigint`, `context_manifest jsonb`, `provider text`, `model_version text`, `template_version text`, `retrieval_version text`, `attempts jsonb` |

FK `(conversation_id,user_id) → conversations(id,user_id)`. Unique
`(conversation_id,client_message_id)`, `(conversation_id,turn_no)` and
`(id,conversation_id,user_id,turn_no)`. Also unique `(id,conversation_id,user_id)`
for the optional self-FK `(retry_of_id,conversation_id,user_id)` to that key.
Retry links point to an earlier terminal retryable turn. A partial unique index on
`retry_of_id` where present allows one successor per failed turn. Index
`(conversation_id,hint_topic_id,turn_no DESC)` for successful hints only.
A partial unique index on `conversation_id` for `accepted, generating` admits
one live turn. Index `(deadline_at,id)` and `(user_id,id)` for these same states
for bounded recovery and per-student concurrency checks.

`accepted → generating → succeeded | failed | cancelled`. Either live state
can fail or cancel. A transient failure may return `generating → accepted` within
the original deadline and attempt cap. Revision starts at 1 and advances on each
transition. A claim uses the new revision as its fence. Terminal state and
`finished_at` are immutable. Only failures carry an allowlisted failure code and
may be retryable. Identity, deadline, requested teaching settings and pinned inputs
are immutable. Require positive revisions, a valid actor epoch, `turn_no >= 2` and
`created_at < deadline_at`. Enforce `finished_at` iff terminal and require
completion before the deadline for success. Reject stale CAS, invalid state
transitions and terminal rewrites. The allowed intents are `explain`, `socratic`,
`hint`, `practice`, `code_explanation`, `misconception`, `roadmap` and `revision`.
Levels are `beginner`, `intermediate` and `advanced`. Require both hint fields
only for `hint`, with step 1–3. Validate the exercise and mode pairing before
admission. Require the same exercise and step on a linked retry.

`attempts` starts as an empty array. Each claim appends one entry with sequential
`number smallint`, server `operation_id uuid`, `claim_revision bigint`,
`started_at timestamptz`, optional `ended_at timestamptz`, `outcome` and optional
known `input_tokens`, `output_tokens` (nonnegative integers). One open entry at
most. Finalize it once under the claim fence. Outcomes are `started, succeeded,
transient, permanent, invalid, cancelled, timeout, unknown`. Unknown usage stays
absent. Enforce the closed schema, 3-entry cap and 4 KiB bound. A cancelled or
expired dispatch with unknown billing needs reconciliation before any paid use.

`context_manifest` is a closed schema-1 object, at most 16 KiB. Store only
selection flags, exact consent bindings, capture time, selected history IDs,
enrollment/role/graph and relevant projection IDs/revisions, lesson and passage
references, and a canonical input fingerprint. Omit unselected fields. No raw
prompt, profile, code copy, private assessment material or duplicate transcript.
Validate all referenced ownership, versions and purpose bindings in the workflow
under locks. JSON references are historical provenance, never authorization or
relational FKs. Store the actual effective selection, including explicit absences.
Fingerprints are 64 lowercase hex characters over versioned canonical UTF-8 input.
Identifiers for provider, model, template and retrieval are server-selected bounded
ASCII strings of 1–100 characters. The synthetic adapter pins its fixture version.

#### messages

| Origin | Columns |
| --- | --- |
| Source | `id uuid PK`, `conversation_id uuid`, `speaker text`, `body text`, `client_message_id uuid?`, `citations jsonb default []`, `model_id uuid? FK model_versions.id`, `created_at timestamptz` |
| Extension | `user_id uuid`, `request_id uuid`, `turn_no bigint`, `position smallint` |

FK `(conversation_id,user_id) → conversations(id,user_id)` and
`(request_id,conversation_id,user_id,turn_no) → mentor_requests(id,conversation_id,user_id,turn_no)`.
Unique `(conversation_id,turn_no,position)` supplies the canonical cursor index.
Keep source `messages_thread(conversation_id,created_at)` and partial unique
`mentor_client_message(conversation_id,client_message_id)` for non-null IDs.
Index `request_id` and nullable `model_id` for FK lookups. No timestamp tie
determines conversational order. The public timestamp/UUID cursor needs the
contract review in T8.

Only `user` at position 0 can carry the matching request client ID. Its citations
are empty. Only `assistant` at position 1 can carry validated citations, with no
client ID. The server sets role, position and provenance. Messages are insert-only,
with no independent edit revision. A deferred transaction guard requires exactly
one user message for each request and exactly one assistant iff successful.
A bounded body is nonblank plain text. The assistant body is the final validated
response, never a partial delta. Render blocks in order with explicit basis
labels and numbered references into the citation array. Preserve the mapping
in the stored text so historical reads can distinguish explanation from source.
The source nullable `model_id` stays null for fixtures.
[The installed registry](../../apps/api/src/lockin_api/intelligence/models.py)
allows only `family='bkt'`. A teaching model must never be identified as a mastery
model. Keep provider/model provenance on the joined request until a future
registry contract is approved.

### Deferred 0024 · document_chunks

Retrieval owns the original global corpus table. Its source inventory is
`id uuid PK`, `version_id uuid FK content_versions.id`, `ordinal integer`,
`section_label text`, `body text`, `embedding_model text`, `embedding vector(768)?`.
Unique `(version_id,ordinal,embedding_model)` supplies the version lookup. No
additional index or vector search is proposed for the baseline. The source
dimension is tentative. No placeholder model or empty embedding configuration.

For future review, bind a complete immutable batch to the exact version, reviewed
checksum, parser configuration and approved embedding model. Require nonnegative
ordinals, nonblank bounded labels and bodies, and one ordered set per version/model.
Proposed lifecycle is staged outside the visible set, atomically activated with
publication, then ineligible when retired or withdrawn. Serialize against the
Catalog parent version. Repeat identical batches by unique key with byte-for-byte
comparison, conflict on drift, and use a new version or approved model identity
for changes. Publication state controls visibility. A separate activation manifest
would need approval if multiple configurations could be active concurrently.
Retain only licensed provenance needed for historical references and suppress
withdrawn material immediately. Physical purge and evidence dependencies require
a reviewed policy. No student uploads, private text or cross-student corpus.

### Retention and deletion

The [source lifecycle](../specifications/original/DATABASE.md) proposes mentor
history until user deletion, code for 30 days unless saved, logs for 30 days and
backups for 7–30 days. A code-bearing turn conflicts with indefinite retention.
Initially accept only synthetic examples. Before private use, approve explicit
code saving or a separate expiry/redaction strategy for both roles and all derived
copies. No silent long-term code retention. A request, its messages and manifest
share the thread's retention boundary. Suppress closed threads, cancel dispatches,
invalidate cached projections, revoke external access and erase provider artifacts
under approved terms. A privileged erasure workflow would remove messages, then
requests in reverse retry order, then the thread. Resolve Operations receipts,
usage identifiers, audit redaction, backups, restoration and export separately.
No automatic cascade, user-facing deletion completion claim or production TTL
until DEC-003 approves the policy, legal basis and completion SLA.

## T3 · Student context

Use a frozen, strict, versioned selection. The user chooses context on each turn.
A saved conversation does not imply permission to reuse it. Empty selections are
the default. Reject extra fields, duplicate IDs, invalid enum values, noncanonical
UUIDs and excessive sizes before any owner projection. The server derives owner
and effective permissions.

| Input | Minimal typed result | Source and restrictions |
| --- | --- | --- |
| `use_learning_context: bool`, `enrollment_id?: UUID` | `EnrollmentRef(id,revision,role_id,role_version_id,graph_id)` | [Student learning](student-learning.md) `get_enrollment` and pinned roadmap. Require the exact active selection. No substitution after a switch. |
| `skill_ids: UUID[]` | `SkillContext(skill_id,label,prerequisites,status,estimate?,count,as_of?,model_id?,revision?)` | [Catalog roadmap](catalog-roadmap.md) and [mastery](evidence-mastery.md) `get_student_skill_summaries`. Restrict to the resolved role universe and selected skills. |
| `lesson_version_id?: UUID` | `LessonContext(version_id,objectives,progress_status?)` | Catalog's eligible lesson and an exact owned Learning projection. Use only requested objectives and factual activity. No activity history scan. |
| `include_revision: bool` | `DueItem(skill_id,due_at,revision)` | [Revision](revision-engine.md) `list_revision_queue`, restricted to selected skills and the current schedule. No hidden quiz material. |
| `plan_id?: UUID`, `task_ids: UUID[]` | `PlanContext(id,version,tasks[task_id,skill_id,kind,start_at,status])` | [Planning](planning-engine.md) `get_active_plan`. Same enrollment and graph, selected current tasks only. |
| `history_ids: UUID[]` | `HistoryEntry(message_id,speaker,body)` | Mentor. Explicit committed pairs in this open conversation only, ordered by turn and position. Never automatically include a previous thread, failure or unselected text. |

The approved internal selection adds fields beyond the draft `MentorInput`.
A public change needs T8. A false learning flag forbids personal learning
selectors. A public lesson reference can still scope content retrieval without
reading progress. An absent enrollment permits a general lesson question. For a
personal request with no active enrollment, return `context_unavailable` and
offer a fresh unpersonalized request. Deny mismatched or foreign selectors
without distinguishing missing and inaccessible objects. Never silently widen
selection or retry with less consent. Require matching role and graph for
personal recommendations. If the graph is no longer eligible, retain historical
pins and withhold current recommendations.

The skill status is a tagged union. `observed` carries an estimate conditioned on
admitted independent evidence, with count, recency, confidence status and model
version. `unknown`, `excluded_only` and `pending_model` carry no numeric estimate.
The internal prior is a separate configuration value excluded from teaching
input. Unknown proficiency prompts a question or an explicit level choice.
Missing schedule, missing progress and no due item are distinct from zero
achievement. No inferred ability label, hiring forecast or readiness score.

Use the existing owner services within their supported transaction boundaries.
The workflow selects the approved mastery configuration. A client cannot select
a model. Use bounded exact selectors for skill, plan and revision facts, with
the server clock as the due-time reference. Revalidate the role requirements
and prerequisite closure against the pinned enrollment before use.
Catalog capture uses READ ONLY/REPEATABLE READ. The synthetic student scope uses
a separate READ COMMITTED unit of work. Current roadmap projections omit bodies.
Add a narrowly reviewed Catalog projection for authorized lesson sections and
bounded owner selectors where existing services only offer broad pages. Until
available, decline unsupported selection. Avoid hydrating an entire plan, all
progress or raw evidence into the prompt. Do not import private persistence helpers.

### Consent and freshness

[Consent](../engineering/consent-source-deviations.md) provides purpose-specific
events. The approved synthetic mapping requires an explicit active
`ai_personalization` grant for learner adaptation and `ai_learning_history` for
historical activity, evidence-derived estimates or selected past turns. Require
both where those uses overlap. Plain current-turn teaching uses no optional
learning or history data. Its processing and storage basis still requires review.
Production policy is disabled. Future external processing requires separate
authorization, approved terms and explicit notice.

For each required purpose bind `(purpose,event_id,revision,policy_version)`
from the current affirmative event of this student. Re-evaluate before capture,
dispatch, retry, commit and private delivery. Deny disabled, withdrawn, obsolete,
missing or changed grants. Re-grant never revives an old request. Recheck active
status, student role, epoch, enrollment, selected task and schedule revisions,
skill projection and lesson eligibility. A changed pin fails the turn with
`context_stale`. A historical read and reuse in a new generation are separate
permissions. Reuse requires fresh selection and current eligibility, including
the original source rights of the selected messages. A withdrawn source blocks
reuse. A revocation after dispatch fences further use and delivery. An external
call already made would need vendor cancellation and deletion controls.

## T4 · Grounding and citations

Use the [governance contract](../engineering/task-005.4.4-report.md) for
review, publication and restoration. The deterministic baseline is versioned `lesson-match-v1`. Its corpus consists
of published, reviewed lesson fields. No external collection, embedding model,
vector index or paid retrieval service. The [source AI/ML workflow](../specifications/original/AI_ML_ARCHITECTURE.md)
proposes hybrid retrieval and chunking for a later corpus. The baseline uses
Catalog's typed objectives, explanation and worked examples. It excludes practice
references, scoring keys, grader rubrics, hidden tests, notes, drafts, storage
keys, private submissions and unapproved assets.

1. Scope to the explicit lesson version when supplied. Otherwise use exact
   selected skill IDs and normalized topic terms from the current question.
   Normalize using Unicode NFKC, case folding and letter/digit word boundaries.
   Deduplicate, sort and bound the terms. Match whole terms in approved titles
   and objective text. Never use a model to decide access or infer a content ID.
2. Ask Catalog for eligible public metadata only. Enforce the current published
   version and graph, exact approved revision and material fingerprint, active
   independent reviewer, valid typed payload and references, source rights and
   allowed content and asset licenses. Enforce any prerequisite restrictions via
   Catalog. A permitted retired linked reference never qualifies as a top-level
   passage. Fail closed on unavailable authority. Fetch at most 129 candidate
   IDs to detect a 128-candidate overflow. Ask for narrower scope on overflow.
3. Admit only an exact lesson pin, a matching skill or a positive topic overlap.
   Rank by exact pin first, then number of distinct skill matches descending,
   matched topic count descending, sum of matched Catalog weights descending
   using exact decimals, then version UUID ascending. Rank sections within a
   version by matched terms descending and stable field path ascending. Select
   up to six passages in that order, skipping oversize sections without slicing
   text. Recheck authorization before materializing each bounded excerpt.
4. Assign request-local handles to the selected passages. A passage binds
   `(version_id,review_revision,review_fingerprint,section,excerpt_digest,license,source_url?)`.
   Use a stable objective code, explanation field or example ordinal for the
   section. The server derives links from approved metadata and uses an internal
   version/section link if an external URL is absent. A provider only returns
   handles. For example, `s2` can map to an exact lesson's second worked example.
   A model-supplied URL or a handle from a previous turn is invalid.
5. Reject unknown, duplicate, malformed or out-of-scope citations and unsupported
   claims of source access. Revalidate each handle against the request manifest
   and live Catalog at finalization. Persist only server-built citation objects
   with the provenance above, maximum six and 8 KiB total. Expose only the source
   `Citation` fields `version_id, section, source_url?`. Grounded passages and
   generated explanation, inference and uncertainty are visibly distinct. A valid
   citation establishes provenance. Human review must assess factual support.
6. For no eligible match, label the gap and seek clarification or present a
   separately validated lesson link. A general explanation may be explicitly
   ungrounded with an empty citation list. A source-dependent question returns
   `source_unavailable` without generation. Never substitute a replacement
   version inside a request. Retirement, rollback or rights loss invalidates
   live work. Preserve historical identifiers, label unavailable citations and
   suppress restricted excerpts, links and dependent text on subsequent reads.
   A fresh request can explicitly select the replacement.

## T5 · Provider and teaching contracts

A single replaceable backend port accepts `generate(TutorRequest, Cancellation)`
and returns `TutorResponse` or a typed failure. A future stream adapter may
produce provisional chunks under the same final validation contract. The first
adapter is deterministic and offline. The workflow owns all writes and policy.
No provider gets an actor token, account ID, unrestricted history, raw policy
records, answer keys, executable tools or direct service access.

| Type | Required fields and rules |
| --- | --- |
| `TutorRequest` | Opaque request and attempt UUIDs, pinned provider/model/template versions, mode, intent, level, current question, reduced typed context, selected passages with handles, optional hint step, absolute deadline, input/output budgets. Use local aliases for student and content IDs. |
| `TutorResponse` | Echo request and attempt IDs, provider/model version, bounded ordered blocks, usage and finish status. Blocks are typed as explanation, question, hint, practice, recommendation or uncertainty. Each has plain text, a basis of source, inference or general knowledge, and allowed handles. |
| `Usage` | Optional known input/output token counts, estimated and actual INR amounts with separate provenance. Fixture costs absent. Validate finite scale, units and ceilings before recording. |
| `Failure` | Stable code, retry classification and any known usage. Transient pre-dispatch unavailability can retry. Invalid response, policy failure, unsupported request or permanent refusal terminates. Deadline and cancellation are distinct. Unknown dispatch outcome requires reconciliation. |
| `Cancellation` | Cooperative stop signal plus authoritative persisted state and revision fence. Check before dispatch and at each chunk, retry and return. |

Strict validation rejects unexpected IDs, version drift, extra fields, unbounded
text, incomplete output, invalid citations and tool or mutation instructions.
Render student code, sources, history and output as untrusted data. Keep teaching
instructions separate from content. Escape text and validate links server-side.
No code execution, remote fetch, automatic action, raw HTML or model-issued
authority. A valid response can suggest a next step. Confirmation belongs to
the action's owner.

Use a versioned fixture keyed by a canonical semantic input and explicit scenario.
Freeze the clock for deadline tests. Keep attempt IDs and timing outside the
teaching-content key. For the same fixture and semantic inputs expect byte-identical
blocks, handles and synthetic usage. Unknown scenarios return a typed unsupported
result. Include explicit failure, cancellation, delay, malformed output and
invalid-citation cases. Fixture text tests the protocol and UI states only.

| Capability | Deterministic fixture | Future model evaluation |
| --- | --- | --- |
| General questions, programming, DSA, mathematics, engineering | Reviewed examples for definitions, loop traces, data structures, worked calculations and concepts. | Novel questions, reasoning, code comprehension and factual accuracy. |
| Beginner, intermediate, advanced | Use selected level. Beginner defines terms and shows one step. Intermediate explains a worked choice. Advanced compares assumptions and trade-offs. | Adapt depth to the learner and evaluate whether the explanation helps. |
| Socratic questions and progressive hints | Scripted follow-ups and ordered clues for a known exercise. | Diagnose misunderstanding and choose the next useful question. |
| Code explanations and practice | Read bounded synthetic snippets as text. Select reviewed practice templates with no grade or evidence path. | Explain novel snippets, generate valid exercises and detect misconceptions. |
| Roadmap, mastery and revision | Explain a selected prerequisite, an observed estimate or due date using owner facts. Unknown prompts assessment. | Explain connections without inventing skill evidence or changing a plan. |
| History and research | Test explicit prior-turn selection. Paper mode returns unavailable until an approved excerpt interface exists. | Maintain coherence and cite authorized sections, separating results from inference. |

Explicit level wins. Otherwise default to beginner with an invitation to adjust.
Observed proficiency can guide examples only within the chosen level. For
`hint`, require a thread-local exercise UUID bound to a reviewed practice
scenario. Step 1 asks a guiding question, step 2 identifies the relevant
concept, step 3 offers a partial worked step. Derive the next step from the
last successful matching request under the thread lock. Failure, retries and
replays cannot skip a step. After step 3 return `hints_exhausted`. A new
exercise starts a fresh sequence. Never expose an independent solution.

### Assessment boundary

The [assessment workflow](../engineering/task-005.5C-report.md) owns independence.
The baseline excludes assessment-linked tutoring and rejects declared active
assessment requests. It never consumes a private key or grades generated practice.
A future linked hint must call Learning's `record_assessment_hint` with exact
owned attempt, expected revision and stable command **before** any help is
visible. The current mechanism increments `hints_used` and sets
`independent=false`. If that transaction fails, withhold help. A later provider
failure cannot silently restore independence. A production policy must resolve
this conservative marking and the race with submission. Ordinary explanations
do not mutate activity, grading, evidence, mastery, revision, readiness or plans.
Unlinked chat cannot establish whether a student used external help. Never
claim independence from the absence of a chat link.

## T6 · Turn lifecycle and concurrency

The persistent workflow requires a trusted student scope and explicit short transactions. For mutations,
discover bounded candidate identities first. Follow the existing
[student lock order](student-learning.md) and
[Operations rules](durable-operations.md). Lock the union of student and reviewer
accounts in UUID order, then applicable graph, role and content parents and
versions in their documented order. Acquire the scoped Operations command
receipt, then the required enrollment and learning projections in their owner
order, then conversation, request and append-only usage. Recheck discovered
identities under locks. Reject drift and restart capture outside the transaction.
Review this combined order against switching, plan confirmation, publication,
consent withdrawal and assessment before coding. Never wait on a provider with
locks or a session open.

- **Create.** Check actor, scope, enabled mode and stable creation UUID. Record
  the Operations command and the new conversation together. The UUID preserves
  replay semantics after Operations expiry.
- **Submit.** Validate the message and normalized selection. Hash the versioned
  command including conversation, client UUID, body, requested mode, explicit
  context and teaching inputs, expected revision and retry link. Exclude
  server time, generated IDs and live projection values from the replay hash.
  Check same-owner replay before testing stale revision or busy state.
  Deduplicate by both the actor/operation/key receipt and the durable thread
  client UUID. A different payload under either identity conflicts. An exact
  repeat returns current stored status or final owned result with no dispatch,
  duplicate usage or stream replay. Revoked access overrides replay.
- **Admit.** For a new command require an open thread, matching revision and
  no live turn. A competitor receives `conversation_busy` or `stale_revision`
  with no message. The winning transaction inserts the accepted request and
  its user message, advances the thread and completes the Operations receipt
  with the request UUID. No unfinished receipt survives commit.
  The Operations command carries only typed IDs and the request fingerprint.
  Review the command schema before use. Raw text stays in the user message.
- **Dispatch.** Claim with revision CAS, append the attempt, record its request
  count and commit. Recheck the grant and source fence at handoff. The attempt
  UUID is the sole correlation for usage. A crash after claim leaves an
  ambiguous outcome. Do not dispatch that attempt again.
- **Finish.** Match the live request, claim revision and operation UUID. Recheck
  the database deadline, authorization and selected versions. Success persists
  only complete validated text with its provenance. Failure preserves the user
  message and terminal status. No partial assistant body or fabricated answer.
  A finalization rollback leaves a recoverable live request. A repeated
  acknowledgement reads the committed outcome.
- **Retry.** At most two automatic retries after a confirmed transient failure
  with no ambiguous external effect. Revalidate the same pinned input before
  each claim. Use 250 ms then 500 ms delay only if time remains. Each claim
  has a new operation UUID. Reuse the same user message and deadline. An
  explicit retry of a terminal retryable failure creates a new turn with a new
  key, client UUID and current selection. Link it to the failed request. Never
  automatically retry cancellation, unsupported input or uncertain billing.
- **Cancel and recover.** An owner command identifies the request and expected
  revision. Commit the terminal fence, signal the adapter and discard late
  output. If success committed first, return that outcome. Closing a thread
  cancels live work under the same locks. Expired live requests are reconciled
  in bounded batches by a future authorized internal recovery command using
  database time and CAS. A never-claimed request can fail as timed out.
  An abandoned claim is marked unknown and awaits reconciliation.
  No automatic worker or scheduled dispatch in the first slice.

Defined failure codes are `context_stale`, `consent_changed`, `source_unavailable`,
`provider_unavailable`, `provider_rejected`, `unsupported`, `invalid_output`,
`invalid_citation`, `resource_limit`, `deadline_exceeded` and `dispatch_unknown`.
Pre-admission errors use the same stable vocabulary where applicable and create
no turn. Only a confirmed transient outage or a timeout before dispatch can
produce a retryable terminal state. Cancelled requests have no failure code.
Use sanitized errors and an opaque correlation ID.

## T7 · Resource limits and usage

These approved bounds are engineering inputs for synthetic tests. They are not
measured capacity, an authorization to spend or a provider's advertised limits.

| Boundary | Proposed limit and overflow behavior |
| --- | --- |
| Message | Source input 1–8,000 characters, at most 32 KiB UTF-8, reject blank. Code is part of that total, at most 4,000 characters. |
| History | At most six explicitly selected complete pairs, 12 messages, 16 KiB combined. Reject over-limit sets, including repeated IDs. |
| Personal context | One enrollment, one lesson, eight skills, 16 prerequisite IDs total, eight objectives, five due items, one active plan and five tasks. At most 8 KiB of personal projections excluding history. Require a narrower selection on overflow. |
| Retrieval | At most 32 unique terms, 128 candidate versions, six excerpts, 2 KiB per excerpt and 12 KiB total. Bound referenced material and query work under Catalog limits. No unrestricted scan or silent candidate truncation. |
| Provider envelope | At most 64 KiB serialized, 8,192 input tokens and 1,024 output tokens per attempt. Require a verified tokenizer or a conservative provider-specific bound before live use. Fixture counts are explicit synthetic values. |
| Response | At most eight blocks, 4,000 characters and 16 KiB of rendered body, up to five practice questions and six citations. Reject incomplete or oversize output. No partial success. |
| Concurrency | One live turn per conversation, two per student under the account lock, no unbounded queue. Reject overload before dispatch. Future global capacity requires load testing. |
| Time | Inherit stricter parent settings and bound lock waits to 1 s and SQL statements to 3 s. Use a 60 s end-to-end deadline across all attempts and delays. Enforce the remaining budget at each stage. |
| Reads and recovery | Owner pages of 1–100, default 20. Use the last ordered key and never offset paging. Recover at most 100 expired requests per pass. |

Serialize the exact envelope before dispatch. Validate the total independently
of per-field bounds. Ask for smaller input when the combined size exceeds a
limit. A request can consume at most three attempts, totaling at most 24,576
input and 3,072 output tokens under the proposed ceilings.

[Operations](durable-operations.md) already provides `record_usage_event` and
[usage constraints](../../apps/api/src/lockin_api/operations/models.py). Use
`usage_events` only in a future persistent implementation. The in-memory port
uses the same categories and units. Each admitted attempt reserves one request unit at claim,
including failed calls. A pre-admission rejection incurs none. On completion
record known input/output counts even on failure. A request with several
attempts counts once in Mentor and once per claimed attempt in Operations.
Report those measures separately. The claim counts dispatch intent, so a
crash can leave a counted attempt with unknown external execution.

- Use the same operation UUID across `ai_request/request`,
  `input_tokens/token` and `output_tokens/token`. The unique
  `(operation_id,category)` key is the deduplication boundary. Under the
  request lock compare owner, provider, unit, quantity and cost for an existing
  row. Exact matches replay, conflicting facts fail closed. The existing port
  inserts and rejects duplicates. A reviewed Operations read/compare contract
  is needed for compatible replay. Never catch a uniqueness error as success.
- Use exact integral quantities in `NUMERIC(20,6)`. Record a known zero as
  zero, missing counts as absent. Only the request row can hold nullable
  estimated and actual INR in `NUMERIC(18,6)`. The current provider check
  permits only `synthetic`. Fixtures leave costs null. No price inference,
  token-to-cost conversion or charge on replay.
- Keep failure classification in the attempt summary. If cancellation wins,
  retain known consumption and ignore late content. A later authoritative
  usage report may fill absent token rows under the same operation ID after
  validation. Never rewrite a terminal request or ledger entry. Unknown
  consumption is a reconciliation issue, not free usage.
- Before any live provider, approve a durable Operations reservation and
  settlement contract. The append-only ledger cannot update a claim with
  later actual cost. Require atomic per-user and global window checks,
  a verified rate schedule and hard provider caps, conservative reservation
  across retries, settlement of actuals, unused release and an unresolved
  hold for ambiguous calls. Define window, currency, rounding, late charges,
  expiry and reconciliation before activation. No duplicate usage table.
  The source ₹1,500 AI reserve and 50/80/100% alerts are planning inputs.
  No approved student allowance or vendor price exists. Exhaustion denies
  dispatch and offers static eligible material.

## T8 · Future API and accessible presentation

Approval covers design direction only. Public routes and SSE remain deferred.

The [API guide](../specifications/original/API_GUIDE.md) and
[OpenAPI](../specifications/original/openapi.yaml) define student-only
`GET/POST /v1/mentor/conversations`, `GET .../{conversation_id}/messages`,
`POST .../{conversation_id}/stream` and `DELETE .../{conversation_id}`.
Use server-derived actor, scoped idempotency key of 8–128 characters, UUID
path IDs, UTC timestamps and bounded cursors. Map the exact method, resource
path and opaque key to a stable lowercase digest for the Operations key. This
preserves case and path scope without storing untrusted key text. The draft
`MentorInput` requires
`message`, `client_message_id`, `use_learning_context` and optionally accepts
`paper_version_id`. Its closed schema lacks granular selection, hint controls,
turn revision and retry identity. There is no dedicated stop/status operation.
Approve an explicit contract revision before any route or generated client.
Prefer the conversation-scoped stream over the PRD's abbreviated path.

For a future authorized POST stream, send SSE `meta` with request and message
IDs, provisional `delta` text, server-built `citation`, then committed `done`
with usage or terminal `error` with code and retryability. Use JSON data lines,
blank separators and the proposed 15 s heartbeat. Mark tentative text clearly.
For the first public version, buffer until validated and committed, then emit
bounded deltas. Evaluate time to first visible text separately from provider
latency. True live partial delivery needs a separate safety and revocation
review. Disconnect requests cancellation where supported. Reconnect by
reading owned messages and status. Never replay a token stream. Use 401 for
invalid identity, 403 for role denial, 404 for inaccessible objects, 409 for
conflict, 422 for invalid input, 429 with retry guidance for quota and 503
for provider unavailability. A thread deletion response must reflect actual
erasure state.

[Design](../design/design-system.md) and [screens](../design/screen-registry.md)
place private threads and opt-in context chips in S16, with lesson and paper
entry points S09 and S19. Show exact selections, sources, missing context,
uncertainty, quota, stop, retry and deletion state. Use the approved Digital
Campus × Midnight Studio themes, keyboard and focus support, 44 px targets,
320 px reflow, reduced motion and accessible status announcements. Avoid
announcing every token or using color alone. No UI work is in scope.

## T9 · Future interfaces

| Boundary | Dependency and release condition |
| --- | --- |
| FR-12 voice, S17 | A separate session broker would check explicit mic permission, active `voice_processing` consent, any applicable context grants, budget and short-lived session authority. The draft `POST /v1/mentor/voice/session` returns session ID, expiry and ephemeral credential. Require visible recording state, mute, stop, revoke, expiry, text fallback and no autoplay. |
| Speech and voice conversation | Speech-to-text would yield a reviewable text turn with language and uncertainty. Text-to-speech would consume only validated response text. Cancel capture, transcription, generation and playback together. No raw audio retention by default. Review transcript consent and retention separately. Evaluate English, Hindi and Hinglish accuracy, latency, code-switching, stop behavior and spending limits before approval. |
| FR-17 paper assistant | Catalog owns paper metadata and prerequisites. Retrieval needs reviewed, licensed, versioned excerpts with sections, locators and checksums. Existing `PaperPayload` has metadata and section locators. A locator does not establish excerpt rights. Restrict Q&A to the selected version. Distinguish findings, methods, caveats and inference. |
| FR-07/08 visualizer | Pass a reviewed example and bounded display state to the visualizer owner. Only approved declarative operations may render. No arbitrary execution, tool access or hidden test data. DEC-007 gates any runner. |
| FR-05/06 Academy | Receive exact approved lesson, video and transcript references with caption and license checks. Link to a verified time range only when licensed metadata supports it. Availability flags alone do not provide transcript text. |
| FR-21 mock interviews | Career owns interview sessions, reviewed questions, rubric, feedback and transcript deletion. Supply selected roles and questions through a separate port. Keep feedback outside assessment, mastery and hiring predictions. |

These extensions require separate implementation approval. No audio, private upload, provider credential,
live API, scraping, voice session or student-data processing is authorized.
