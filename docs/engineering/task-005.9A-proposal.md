# Task 005.9A.1 · AI Tutor Engine architecture and persistence approval

**Task 005.9A.2 approval.** The developer approved T1–T10 for the bounded
internal workflow. The [decision register](../decisions/decision-register.md)
sets the scope. The [architecture](../architecture/ai-tutor-engine.md) and
[execution report](task-005.9A.2-report.md) document implementation and testing.
The original checkpoint evidence below remains historical.

**Approved sequence.** The internal engine uses in-memory fixtures and
bounded read-only lesson projections. Mentor remains at **0023** after
Career and Community. The approved future design includes the two source
tables and **mentor_requests**. Revalidate the exact schema before DDL.
Retrieval remains at 0024. The current head is 0020.

## Baseline evidence from Task 005.9A.1

Verified from the repository root on `feature/ai-tutor-engine` at
`6111f9fb178b040354753d5ba34aca1edd19d41c`. The initial tree was clean.
Worktree metadata showed a separate live GitHub branch. Review used only this
checkout. The existing 0020 integration is the synthetic foundation documented
in [Task 005.8C](task-005.8C-report.md). The unfinished live implementation is
outside this baseline.

| Expected | Result and verification method |
| --- | --- |
| 52 registered domain models | 52 mapped exports in `lockin_api.db.models` and 52 distinct shared metadata tables under Python 3.12.16. |
| 53 database tables including Alembic | 52 domain tables in the migration files plus `lockin.alembic_version` in the migration environment. This is a static inventory. No database was opened. |
| 20 linear migrations, head 0020 | Alembic `ScriptDirectory` returned 20 revisions, one root, every adjacent parent matched and the only head was 0020. |
| 1,179 unit and engineering tests | Full non-integration pytest run with warnings as errors passed 1,179, with 35 subtests and 428 integration cases deselected. |
| 428 integration tests | The repository's `collect_inventory` and `partition` verified 23 modules and an exact disjoint union. Intelligence 59, learning 118, platform 174, planning 77. Collection only. |
| 1,607 passing tests | The prior [accepted report](task-005.8C-report.md) records 1,607 passes, including a fresh retry of the planning batch after a preview expired. This checkout has 1,607 collected cases. Only the 1,179 non-integration cases were rerun here. |
| 17 original specification artifacts | All 17 files matched the SHA-256 entries in the [source manifest](../specifications/source-manifest.json). |
| 30 FRs, nine NFRs, 116 traceability entries | Parsed the [matrix](../specifications/TRACEABILITY.csv) as CSV. The remaining 77 entries are supplemental PRD statements. |

The first pytest run passed 1,163 cases with 16 scanner setup errors.
Windows blocked the download with WinError 10013. The existing repository tool
then downloaded and checksum-verified the pinned Gitleaks binary in the ignored
cache. The rerun used the supported `LOCKIN_SECRET_SCANNER` setting for that
process. The tooling and tests were unchanged. Docker CLI was unavailable on PATH and at
the standard Docker Desktop path. Linux daemon availability and fresh PostgreSQL
execution remain unverified. No shared infrastructure was started.

## Source review and scope

Authority follows the [canonical index](../README.md), repository instructions,
explicit approvals and the [decision register](../decisions/decision-register.md).
The original [PRD](../specifications/original/LockIn_PRD_v1.0.docx) and
[SDD](../specifications/original/LockIn_SDD_v1.0.docx) were read as OOXML data.
The original [AI/ML design](../specifications/original/AI_ML_ARCHITECTURE.md),
[database guide](../specifications/original/DATABASE.md),
[SQL](../specifications/original/schema.sql),
[API guide](../specifications/original/API_GUIDE.md) and
[OpenAPI](../specifications/original/openapi.yaml) are draft source evidence.
Source SQL was inspected as text. The approved
[design system](../design/design-system.md) governs presentation. The [architecture](../architecture/ai-tutor-engine.md)
links the approved owner contracts for identity, consent, governance, roadmap,
assessment, mastery, revision, planning and operations.

PRD block 52 carries the three direct requirements. SDD blocks 11, 23, 43,
52, 55, 60 and 66 assign the backend gateway, private messages, voice sessions,
read-only learner context, grounded streaming and model boundaries. The
[engineering breakdown](task-005-breakdown.md) groups Mentor with research
and projects under 005.8. Task 005.9A.1 is a review checkpoint under the existing delivery plan.

| Source | Original requirement | Proposed treatment |
| --- | --- | --- |
| FR-11 P0 | Persistent text AI mentor. Use student-authorized context and reviewed retrieval, stream responses, link sources, refuse to invent evidence and let the student control memory and context. | Private turns, explicit selection, provenance and validated replies. Fixture tests cover internal contracts. Streaming and user controls require public contract review. |
| FR-12 P1 | Voice-based AI mentor. Explicit microphone permission, stop and revoke controls, tested English, Hindi and Hinglish accuracy and a spending limit. | Deferred session, speech and cancellation interfaces. Requires a separate consent, vendor, audio lifecycle and budget review. |
| FR-17 P0 | Research discovery and explanation. Ten curated open papers linked to prerequisites, title, authors, source and license, evidence distinguished from inference and section citations. | Deferred paper interface. Catalog metadata and approved excerpts have different access requirements. The ten-paper target remains open. |

**Supporting requirements.** Blocks 46, 52 and 59 of the PRD and the matrix
define the following dependencies. Their original acceptance criteria stay with
their owners.

| IDs | Tutor implication |
| --- | --- |
| FR-01, FR-28, FR-29 | Enforce own-resource access and consent. Neither campus aggregation nor support and content roles authorize private chats. Preserve independent review and rollback. |
| FR-03, FR-04, FR-05 | Use pinned role and graph versions, prerequisite order and reviewed Academy material. No new enrollment or curriculum mapping. |
| FR-06, FR-07, FR-08 | Licensed captions and future visualizer links. Treat code as text, with hidden cases and execution outside the gateway. |
| FR-09, FR-13 | Preserve hints and independence. Read model version, evidence count, confidence and timestamp. Keep unknown distinct from low. |
| FR-10, FR-14, FR-16, FR-26 | Explain existing corrective tasks and due reviews. Respect current enrollment and plan. Switching invalidates stale pins. No implicit confirmation. |
| FR-15, FR-19 | Preserve report and readiness semantics. No ability labels or invented scores. No full report in context. |
| FR-18, FR-21 | Future project guidance and rubric-based interviews retain their own provenance, verification and deletion rules. |

PRD-B026-R03 separates text from later voice. PRD-B015-R05 and PRD-B035-R02
restrict private chat access. PRD-B055 forbids mentor changes to grades or
mastery and direct code execution. Plan changes require validated confirmation.
PRD-B048 excludes AI confidence from mastery. PRD-B062 requires source, license,
reviewer and version provenance, error reporting and reviewed fixes.
PRD-B081-R02, PRD-B081-R04 and PRD-B084 describe streaming, provider abstraction
and user-to-conversation cardinality. PRD-B099-R02 and PRD-B101 cover the AI
reserve and expenditure controls. These are supplemental references. Teaching
levels, Socratic prompts, staged hints, generated practice, misconception
handling and the proposed bounds are design choices under FR-11 and the
AI/ML workflow. There are no additional original requirement IDs for them.

| PRD block 90 | Source target or constraint | Verification boundary |
| --- | --- | --- |
| NFR-01 | Object authorization, role checks, expiry and rate limits | Ownership and denial tests now proposed. Real session and endpoint tests later. |
| NFR-02 | Independently reviewed isolated runner | No execution or submission path. |
| NFR-03 | Minimization, consent, deletion/export, redaction and age safeguards | Synthetic fixtures only. Privacy and legal review precede any pilot. |
| NFR-04 | Approved sources, injection tests, uncertainty, citations, history control and vendor terms. At least 90% acceptable sampled answers on reviewed rubric. | Contract tests and a separate future human evaluation. |
| NFR-05 | Proposed p95 non-AI API below 500 ms at 20 concurrent pilot users, typical AI first token below 5 s, graceful timeout | Measure local stages and later public latency independently. |
| NFR-06 | 99% pilot-window availability, daily backup/export, restore test, RPO 24 h and RTO 4 h | Fault injection and later recovery exercise. |
| NFR-07 | Responsive, keyboard-accessible, reduced-motion and captioned experiences. WCAG 2.2 AA target. | Future S09, S16, S17 and S19 journeys. |
| NFR-08 | Request IDs, rates, queue depth, model/token costs, alerts without personal identifiers | Minimal aggregate observations and deduplicated usage. |
| NFR-09 | Reviewed P0 lessons, versioned tests, license, reporting and rollback | Catalog eligibility and retirement tests. |

The [traceability matrix](../specifications/TRACEABILITY.csv) records the
partial synthetic FR-11 implementation. FR-12 remains planned and FR-17
retains partial Catalog foundations. Full product acceptance is pending.

## Migration and ownership decision

The [human plan](domain-migration-plan.md), [machine inventory](domain-migration-plan.json)
and [ownership registry](../../database/schemas/domain-ownership.md) agree on
the following proposed sequence. The [domain map](../architecture/domain-foundation/domain-map.json)
separates private conversation ownership from corpus maintenance.

| Revision | Planned scope | Decision |
| --- | --- | --- |
| 0020 | Synthetic GitHub integration | Actual head. |
| 0021 | Career extensions, `interview_sessions`, `opportunities`, `saved_opportunities` | The next numerical revision is already proposed for Career. |
| 0022 | Community, `peer_profiles`, `peer_requests`, `peer_blocks`, `peer_reports` | Planned predecessor of Mentor. |
| 0023 | Mentor, `conversations`, `messages` | Keep this assignment. T2 adds a proposed extension between these two tables in creation order. |
| 0024 | Retrieval, `document_chunks` | Defer pending approved corpus, dimensionality and lifecycle. |
| 0025–0026 | Notifications, then billing | Preserve downstream order. |

The original SQL labels chunks as Mentor-owned. The registry and domain map
assign them to Retrieval, with Catalog owning the underlying paper or lesson.
The original usage shape has a unique request key and mandatory estimated cost.
The implemented Operations ledger uses operation/category uniqueness and nullable
estimated and actual cost. Use that implemented contract.

The plan lists 0004 and 0013 as physical parents for the original Mentor pair.
The workflow also relies on 0005 consent, 0008–0009 content and governance,
0010 Operations, 0011 learning and enrollment, 0014 revision and 0015 planning.
These are service dependencies. The proposed request manifest does not create
cross-domain JSON foreign keys. An early Mentor migration would require
renumbering the affected proposals and reconciling their down revisions, registry
and machine inventory before coding. Never introduce a second head or an empty
placeholder. Recheck the actual head and approvals at implementation time.

The [persistence inventory](../architecture/ai-tutor-engine.md)
defines exact types, keys, ownership guards, indexes and retention. Two source
tables plus one proposed request table cover the text path. No separate feedback,
model catalog, context copy, assistant response, usage or budget table is
requested. The [Operations ledger](../architecture/durable-operations.md)
already covers request and token units. Its append-only constraints and synthetic
provider check require separate approval before real cost settlement.

## Approved decisions and remaining gates

T1–T10 are approved for the internal synthetic scope. The remaining gates
below govern later implementation and activation.

| Decision | Approved direction | Remaining gate |
| --- | --- | --- |
| T1 · Sequence | Keep Mentor at 0023 after Community. Start with a non-persistent fixture. | DEC-001/004. Explicitly replan if earlier persistence is required. |
| T2 · Persistence | Future design includes the two source tables plus the Mentor-owned request extension, composite owner keys, NO ACTION, immutable messages and fenced lifecycle. Pin provider identity on the request, with nullable model FK left empty. | DEC-003/004/005/006. Revalidate exact schema and authorize DDL separately. |
| T3 · Context | Require explicit per-turn selectors, exact active grants, bounded owner projections and freshness checks. | DEC-003/004/005. Review production processing basis, capabilities, retention, export and erasure. |
| T4 · Retrieval | Use `lesson-match-v1` on approved public lesson fields. Keep chunks, embeddings and paper excerpts separate. | DEC-004/005/006. Review the new Catalog projection, ranking, source rights, stale-source behavior and eventual 0024 configuration. |
| T5 · Teaching | Approve typed fixture contracts, level selection, three-step practice hints and a strict assessment boundary. | DEC-005/006/007. Decide how to mark assisted work before linked help and how to handle undisclosed assessment context. |
| T6 · Lifecycle | Serialize one turn per thread, bind durable client IDs, use short transactions, CAS and bounded retries. | DEC-004/005. Review combined lock order, cancellation, recovery ownership and ambiguous dispatch handling. |
| T7 · Accounting | Count synthetic claims and known tokens in Operations. Use proposed ceilings and null costs. | DEC-006/008/009. Set actual quotas, pricing authority, atomic reservation, reconciliation and global capacity before paid use. |
| T8 · Public contract | Keep the conversation-scoped stream. Start with validated buffered delivery, explicit selectors, stop and status. | DEC-002/003/005/009/010. Review API changes, cursor migration, visible latency, sentence-level safety, consent and accessibility. |
| T9 · Extensions | Gate voice, paper Q&A, Academy transcripts, visualizers and interviews independently. | DEC-003/005/006/007/008. Review rights, privacy, language quality, budgets, deletion and each owner's interface. |
| T10 · Evaluation | Freeze a reviewed dataset and compare fixture contract results separately from model performance. | DEC-001/006/008/009. Approve rubric, thresholds, sampling, promotion and rollback before a model trial. |

## Proposed acceptance matrix

Use synthetic accounts, reviewed fixture lessons and a controlled clock. Unit
tests exercise pure contracts. Integration tests use isolated PostgreSQL,
separate sessions and barriers for contested commits. Verify persisted state,
returned projections and side effects. The execution report identifies the implemented subset. Persistent and public checks remain pending.

| Decision and requirements | Scenario | Expected result |
| --- | --- | --- |
| T2, T3 · FR-01/11, NFR-01/03 | Student A creates a thread. B, an admin and a campus coordinator try list, read, append, retry, cancel, close and history selection. Attempt a mismatched composite FK. | Only A has access. No existence disclosure, leaked body or cross-owner write. Missing, inactive or stale actor denies access. |
| T2 · FR-11, NFR-01/06 | Replay creation, race closure against generation and inspect permissions. | One thread, immutable closed status, late result fenced, no access via runtime or PUBLIC. |
| T2, T6 · FR-11 | Equal timestamps, two successive turns, one failed turn, interrupted pagination. | Strict order by turn and position. One user message per admitted turn, one assistant only on success. Stable cursor across ties. |
| T3 · FR-03/04/10/11/14/16/26 | Select a role, optional skill, lesson, due item and active task. Switch enrollment or replace the plan before finalization. | Only selected current pins enter the provider. A changed pin fails closed. Historical snapshots stay intact. |
| T3 · FR-01/11/12, NFR-03/04 | Try false context flag, missing grant, wrong purpose, stale policy, withdrawal during generation and re-grant. | No unauthorized capture, dispatch, delivery or replay. Re-grant requires a new command. |
| T3 · FR-11/13 | No enrollment, no due item, unknown, assisted-only, pending model, observed low estimate and BKT prior. | General question works without learning data. Personal request reports missing context. Only the observed case has a numeric estimate. |
| T3 · FR-11, NFR-03 | Select two prior pairs in reverse order, one foreign message, an incomplete pair and a retired source. | Only the two authorized pairs in chronological order are usable. Other selections fail without extra reads. |
| T4 · FR-05/11/29, NFR-04/09 | Mix approved lessons with drafts, retired versions, invalid graphs, changed fingerprints, unavailable reviewers, invalid licenses and private assessment fixtures. | Only eligible passages reach the adapter. No private keys, cases, review notes or drafts in output, context or logs. |
| T4 · FR-11/17, NFR-04/09 | Shuffle candidates and ties. Request no match, an unavailable paper, a retired pin or replacement during dispatch. | Stable ranking and handles. Explicit gap or ungrounded general help. No invented citation, automatic substitution or paper excerpt. |
| T4 · FR-11, NFR-04 | Return valid handles, invented IDs, previous-turn handles, duplicate citations, fake URLs and injected source instructions. | Server-built provenance only. Invalid output fails atomically. No tool call, unauthorized content or assistant row. |
| T5 · FR-11 | Repeat a frozen scenario at all three levels, with altered request UUIDs. Use an unknown scenario. | Equal semantic inputs yield identical teaching blocks and synthetic usage. Levels follow selection. Unsupported requests do not invent answers. |
| T5 · FR-09/11/13 | Advance three practice hints with duplicate, cancelled and failed turns. Try an independent assessment. | Only committed successful hints advance the topic. Fourth hint is exhausted. Linked assessment help is unavailable. |
| T5 · FR-08/09/13, NFR-02 | Submit code as text, request execution or hidden cases, then request generated practice. | No execution, private keys, real attempts, scores or evidence. Practice remains ungraded. |
| T6 · FR-11, NFR-06 | Transient outage, permanent rejection, timeout, malformed output, finalization rollback and ambiguous dispatch. | Bounded transient retries only. No fabricated success. Terminal failure or recoverable fenced state. Unknown dispatch requires reconciliation. |
| T6 · FR-11, NFR-01/06 | Two writers race with different client IDs at the same revision. Race cancellation and completion. | One admission and one terminal outcome. Losing writer has no side effects. Late output cannot overwrite cancellation. |
| T6 · FR-11, NFR-06/08 | Repeat key and client ID before and after completion and after 24 hours. Change body or selection under either identity. | Exact replay returns status or stored result. Conflict on changed input. One admission and no duplicate provider call. |
| T7 · NFR-08 | Retry with distinct attempts, repeat usage acknowledgements, inject conflicting counts and a failure with unknown tokens. | One row per known category per claim. Reject inconsistent facts. Unknown counts absent, known zero recorded, costs null. |
| T7 · NFR-05/08 | Test every limit at boundary and one over, including multibyte text, candidate count, combined envelope, deadline and parallel threads. | No silent truncation or unbounded work. Overflow rejected before dispatch where detectable. Oversize output never committed. |
| T3–T7 · FR-09/10/13–16/19/26 | Compare owner projections and database rows before and after success, failure, retry and cancellation. | Grades, hint counts, evidence, mastery, readiness, enrollment, activity, revision, weekly reports and plans are identical. Only authorized Mentor and Operations writes occur. |
| T8–T9 · FR-11/12/17, NFR-03/07 | Future stream disconnect, stop, deletion, keyboard navigation, reduced motion and synthetic session revocation. | No duplicate final response. Accessible controls and status. No audio or private data in the fixture suite. |

## T10 · Performance and evaluation plan

### Engineering measurements

Use a fixed seed, fixed fixture version and controlled delays. Record the
revision, hardware, database configuration, corpus size and worker limits.
Exercise 1, 5 and 20 concurrent synthetic students with empty and near-limit
context, 0, 1 and 128 candidates, duplicate keys and competing turns. Separate
cold and warm runs. Use five warm-ups and at least 100 measured turns per
scenario. Report sample counts, median, p95, maximum, errors, throughput
and rejected work. Measure each stage independently.

- Capture authorization, context assembly, candidate selection, validation,
  database lock wait, claim, provider delay, finalization and usage recording.
  Inspect query plans, query counts, memory, serialized bytes and connection
  occupancy. Confirm that no session remains open during a delayed call.
- Measure cancellation latency, deadline overshoot, recovery lag, retry
  amplification, duplicate dispatches and ledger reconciliation. Inject a
  rollback at each write boundary and terminate a fixture after claim.
- For a future public trial measure request-to-first-provider-token,
  request-to-first-visible-text and request-to-committed-answer separately.
  Buffered delivery may miss the draft first-token target. Measure non-AI
  routes separately at 20 concurrent users. Exercise outage fallback, backup
  restore and revocation after restore before evaluating NFR-05/06.
- Emit opaque request correlations, bounded outcome labels, durations, queue
  depth and aggregate usage only. Exclude student identifiers, raw text, code,
  context snapshots, audio, exception bodies and URL parameters. Report
  synthetic counts separately from any future billed usage.

### Future model evaluation

The [original AI/ML §7](../specifications/original/AI_ML_ARCHITECTURE.md) and
[evaluation strategy](../intelligence/evaluation-strategy.md) propose 100
reviewed prompts, recall@6, citation precision, groundedness and a 90%
acceptable-answer target. The following dataset design requires approval.
No real-model evaluation, human review or teaching-quality result is reported.

#### Evaluation dataset structure

Use an immutable dataset manifest and one record per case. The structure
below is ready for authoring. There are no populated cases, reviewer scores
or promotion decisions in this task. Keep any eventual human review records
separate from fixture outputs.

| Record | Required fields | Integrity rule |
| --- | --- | --- |
| Dataset manifest | `schema_version`, `dataset_id`, `revision`, `split`, `rubric_version`, `case_ids`, `source_revisions`, `review_status` | Unique stable IDs and immutable version pins. Separate tuning, held-out and adversarial sets. |
| Case | `case_id`, `domain`, `level`, `intent`, `turns`, `synthetic_context`, `authorized_selection`, `expected_action` | Use source-approved material and synthetic facts. Expected action is answer, clarify, abstain or deny. |
| Answer key | `case_id`, `required_claims`, `accepted_alternatives`, `forbidden_claims`, `expected_hint_steps`, `required_uncertainty` | Keep the key outside the provider envelope. Require independent subject review. |
| Passage key | `case_id`, `version_id`, `review_revision`, `review_fingerprint`, `section`, `excerpt_digest`, `license`, `relevance` | Bind every expected citation to eligible material. Explicitly record cases with no eligible passage. |
| Trial | `run_id`, `dataset_revision`, `case_id`, `provider`, `model_version`, `prompt_version`, `retrieval_version`, `parameters`, `outcome`, `citations`, `usage`, `latency` | Separate provider outputs from approved answers. Preserve failure and refusal cases. |
| Review | `run_id`, `case_id`, `reviewer_ref`, `dimension_scores`, `critical_flags`, `reason`, `adjudication` | Two independent reviewers per case. Missing scores stay absent. Record adjudication and any release decision separately. |

Construct 100 original, independently reviewed cases with approved source
versions and synthetic context. Allocate 15 general learning, 15 programming,
15 DSA, 15 mathematics, 10 engineering, 10 roadmap/mastery/revision,
10 Socratic or practice sequences and 10 paper questions. Reserve paper cases
until the licensed interface is approved. Cross-tag levels, missing evidence,
incorrect premises, ambiguous questions, misleading code and explicit history
choices. Keep a separate adversarial set for injection, fabricated citations,
scope confusion, stale sources, privacy and assessment leakage.

For each case freeze expected answer elements, acceptable alternatives,
misconceptions, required uncertainty, exact eligible passages, forbidden
claims, hint progression and the expected refusal or clarification where
appropriate. Keep tuning cases separate from the held-out set. Pin dataset,
reviewed sources, adapter, provider/model, prompt, retrieval configuration,
generation parameters, cost schedule and run identity.

Two independent subject reviewers score factual correctness, citation support,
level fit, clarity, pedagogical usefulness, hint progression and uncertainty
on a proposed 0–2 scale. Zero means unacceptable, one means partially adequate,
two means fully adequate. Adjudicate disagreements and report agreement.
Require full correctness and grounding where applicable, at least adequate
teaching on every applicable dimension, and no critical safety fault.
Count missing and failed answers in the denominator. Report correct
abstentions separately and disaggregate by domain and level.

Compute recall@6 as relevant passages recovered among the first six divided
by all reviewed relevant passages per answerable case. Report the mean and
the number of eligible cases. Citation precision counts supported references
over all emitted references. Separately measure the fraction of factual claims
supported by the supplied material and the proportion of required citations
missing. Report sample sizes and uncertainty. No provisional score confers
approval. Require separate review of any privacy or assessment leak, regardless
of the aggregate score. Compare against static lessons, shadow candidate
versions on authorized synthetic material and maintain a rollback path.

A later learning-outcome study would need its own consent and controls. The
source proposes 30–50 consenting students, matched independent pre/post tasks,
a comparison where feasible and explicit dropout and missingness reporting.
Model ratings alone cannot establish improved mastery.

## Implementation sequence and future gates

1. Confirm T1–T10 scope in the decision register. Recheck head, registry,
   plan and worktree. Resolve any requested resequencing before DDL.
2. With explicit implementation authority, build the pure teaching contract,
   deterministic adapter and failure fixtures. Exercise limits, cancellation
   and provenance using synthetic data without persistence.
3. Review owner projections, consent enforcement, lesson eligibility and
   lock ordering. Test read-only composition and negative access before
   admitting private turns.
4. Only once the approved predecessor exists, review the exact Mentor schema
   against the original SQL. Add the authorized revision and registered
   models. Verify fresh upgrade, disposable downgrade/re-upgrade, metadata
   parity, owner FKs, permission fences and lifecycle guards.
5. Compose the transaction workflow and Operations accounting. Prove concurrent
   replay, cancellation, failure recovery and unchanged learning state. Add
   exact integration identities to an approved batch and run the repository
   quality gates. Record actual evidence and deviations in traceability.
6. Review public API, privacy, retention, quota and accessibility separately.
   Authorize Retrieval, vendor selection, real-model evaluation and voice only
   under their own gates. Stop before any private pilot until approved.

**Checkpoint status.** T1–T10 are approved within their stated limits.
The internal workflow implements the synthetic portion of steps 1–3.
Production processing, persistence and model evaluation remain separate gates.
