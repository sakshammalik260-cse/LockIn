# Authoritative evidence and synthetic mastery

Task 005.5D, FR-09/13/19; NFR-01/03/06/08. D1-D5 and the implementation continuation
are approved. [Schema contract](../engineering/task-005.5D-schema-proposal.md),
[execution report](../engineering/task-005.5D-report.md). This is an internal synthetic
foundation; no provider, public API, authentication or production activation.

## Ownership and persistence

Exactly migration `0013_evidence_mastery`, down revision `0012`, creates three
intelligence-owned tables. Thirty-three models share named metadata. Learning owns
terminal grades; intelligence owns the only accepted-evidence ledger and rebuildable
estimates. Application composition validates learning's persisted records, then
passes a private frozen SourceProof. Intelligence imports no learning/coding/career/
operations implementation. Catalog and identity remain providers, not consumers.

| Table | Contract and source deviations |
| --- | --- |
| model_versions | Source UUID/family/version/config/creation identity retained; immutable strict synthetic BKT config, 8 KiB ceiling, canonical SHA-256 fingerprint and invoker mutation/truncate guards added |
| evidence_events | Source identity/outcome/independence/temporal ordering retained; mandatory owned assessment and item, exact content version, main question, recording time, schema version and strict 16 KiB provenance added; source UUID equals attempt UUID; owned composite FK; unique positive sequence; lifetime independent-item and source-delivery unique keys; append-only guards |
| skill_estimates | Source student/skill/model PK, probability/counts/sequence/time retained; NUMERIC(19,18), revision, same-subject last-evidence FK/checkpoint and canonical evidence-set fingerprint added; no-op reconstructions preserve revision |

All parent FKs use NO ACTION. The source account/attempt cascades are deliberately
not activated. No-policy RLS without FORCE, zero PUBLIC/runtime table/column/function/
sequence access and existing reprovisioning fences remain intact. Migration SQL is
frozen, does not import application models, and never runs at startup. Administrative
DDL/owner compromise is outside invoker-guard guarantees. Correction/revocation and
production erasure/retention workflows remain unimplemented.

## Source admission and eligibility

Only an owned terminal successfully graded quiz can supply an observation. A
successful grade may be incorrect. The exact persisted `main.is_correct` boolean
drives BKT, never a score threshold. The workflow obtains get_mastery_handoff and
checks the owned result, point totals, fingerprint/review pin, algorithm/version,
graded timestamp, mode/hints, objectives and exact content mappings. SQL independently
rechecks provenance against persisted source records. New admission requires current
synthetic content/license/reviewer eligibility. A compatible already-accepted source
replay bypasses current content eligibility and cannot reactivate retired material.

| Source | Accepted ledger | Estimation |
| --- | --- | --- |
| Independent exact singleton quiz, correct or incorrect | First committed eligible admission reserves stable item for that student/skill | One binary observation |
| Hint-assisted singleton quiz | Exact correctness/mode/hint provenance retained; no independent slot reserved | Excluded, reason hint_assisted |
| Practice/diagnostic/revision singleton quiz without hints | Existing non-independent semantics retained | Excluded, reason non_independent_mode |
| Same accepted source again, including after retirement | Same immutable event returned | No duplication or incidental model recomputation |
| Another independent attempt/version on same stable item | Ineligible; source attempt still valid | No second observation |
| Ambiguous multi-skill mapping | Ineligible; legitimate grade remains committed | No invented primary skill or fan-out |
| Self-report, lecture/lesson completion, video coverage | Existing owner retains activity | Disabled |
| Code, project, interview or integration results | No approved executed/verifier adapter | Disabled |
| Ungraded/failed/cancelled or ineligible source/account | Admission rejected | Disabled |

Attribution is bounded to exactly one persisted graded question named main, exactly
one content skill, and a nonempty objective set whose skill union equals that same
singleton. Every persisted mapping/handoff must agree. The current AnswerSpec does
not bind multiple questions to individual objectives/skills. Weight, UUID ordering
and prerequisites never manufacture a primary skill. No graph propagation.

The lifetime slot belongs to the first *committed eligible admission*, regardless of
correctness. It need not be the earliest observed attempt. Account serialization and
the unique index resolve races; rollback releases the slot. Assisted events do not
reserve it. A genuinely new stable item is required for new independent evidence.

## Versioned BKT and numeric semantics

Algorithm bkt, implementation bkt-decimal-v1, parameter schema 1; strict immutable
synthetic config. Prior p0=.30, transition t=.10, guess g=.20, slip s=.10 are
uncalibrated illustrative values. No training, accuracy or effectiveness claim.

For likelihoods `(a,b) = (1-s,g)` on correct and `(s,1-g)` on incorrect, Bayes' rule
gives `posterior = p*a / (p*a + (1-p)*b)`. Transition gives
`next = posterior + (1-posterior)*t`. A fresh independent opportunity is assumed to
have those fixed emission/learning probabilities; item correlation and changing
difficulty can violate that model. No reliability weights, forgetting or fractional
observation transformation is introduced.

Finite exact parameters in [0,1], at most 18 effective fractional places; no float,
bool, NaN or infinity. Equivalent decimal inputs normalize to the same minimal
non-exponent decimal strings (0.30 becomes 0.3, negative zero becomes 0). Config
keys are sorted, JSON compact/ASCII, numeric metadata canonical integers. PostgreSQL
and Python canonical functions agree for this allowlisted ASCII config/token schema;
the SQL function is not advertised as a general Unicode canonical JSON standard.

Each update uses a fresh Decimal Context, precision 50, ROUND_HALF_EVEN, independent
of ambient precision/rounding/traps. Quantize to 18 places after *each* observation;
persist that exact value. Integer half-even rounding of independent Fraction-based
calculations verifies the recurrence and rounding error. A zero likelihood denominator
raises typed impossible_observation and the enclosing command rolls back. No clamp,
skipped observation or replacement parameter set.

Repeated correct observations can quantize to exactly 1. Under the approved recurrence
this is absorbing even after an incorrect observation when slip>0; with slip=0 an
incorrect observation is impossible and raises. This finite-precision limitation is
retained and documented rather than silently altering the approved model. A future
numerical/model policy change requires a new configuration/implementation review.

## Ordering, replay, revision and history

Immutable total order `(occurred_at,event_seq)`. Sequence gaps are normal. The sequence
is an admission tie breaker, not an observation-time watermark or commit timestamp.
Equal-time order is deterministic within the retained ledger; another independently
created concurrent ledger can assign a different sequence order.

Every calculation loads at most 1,001 rows and fails if more than 1,000 retained
events exist for a student/skill. Assisted rows count against this engineering bound,
but never BKT count/diversity. Admission rejects overflow before evidence/estimate
insertion; composed grading rolls back with it. No successful partial projection,
truncation, silent timeout increase, implicit asynchronous pending state or hidden
archival policy. Long histories will eventually require an explicitly approved
retention/checkpoint/archival design; 1,000 is not an educational sufficiency threshold.

The evidence fingerprint covers ordered eligible IDs, binary observations, exact
observation times, sequence and retained provenance. Incremental calculation verifies
the prior prefix fingerprint, count and last evidence identity. Late eligible input
forces full replay; no event is applied twice. Identical full-history fingerprints
return the existing row without changing revision/time or emitting another update
event. Changes use expected-revision CAS and database checkpoint/count/fingerprint
guards. Model changes use separate rows, never reinterpret the previous probability.

reconstruct_skill_estimate is read-only even for current_full_history. Observation
cutoff alone is labelled hindsight; a recording cutoff is independently explicit.
Historical calls never overwrite current estimates and cannot reconstruct an old
transaction's unretained MVCC visibility. Compatible retained implementation code
is required. update_skill_estimate explicitly persists a full-current reconstruction.
Other model rows can become pending_reconstruction after admission under a different
model: summaries label that state and direct estimate reads reject estimate_stale.

## Transactions and operations

Caller-owned READ COMMITTED transaction and savepoints; no hidden commit/connection.
Existing StudentScope locks sorted student/provenance accounts, then pinned catalog
parents/versions. The mastery workflow acquires its single typed idempotency key
before source rows, then reads/locks the selected model, inserts evidence, updates
the skill/model estimate and appends minimal mastery outbox events. There are no
additional operation-key acquisitions after estimate mutation. Student account
FOR NO KEY UPDATE serializes admissions, including absent projection rows. Existing
1s lock and 3s statement ceilings are preserved.

Shared grading core preserves standalone grading behavior. The composed command owns
one operation key for submission, grade, progress, evidence and estimate; an outer
savepoint makes actual failures atomic. Existing grading code inserts its own newly
created progress/outbox rows during grading, before mastery; those inserts never
lock an existing delivery row or expose data before commit. No reverse model-to-
progress lock path is added. New mastery events append last. Ineligible attribution
is a successful grade with a factual reason, not a grading failure.

Backfill processes an already committed grade idempotently; it does not claim to
have joined that earlier grade transaction. Retry of a previously ineligible completed
operation remains side-effect-free (reason previously_ineligible); use a new command
key to request new admission. Accepted-source replay has durable source identity even
after operational key expiry. Events use the unchanged schema-1 operation-ID/outcome envelope and aggregate model UUID;
no answers, keys, private notes or unrestricted JSON. Reuse existing operations,
without a broker/worker/new table. Deadlock/serialization conflicts require retrying
the whole caller transaction; validation/stale-revision errors require corrected input.

## Read boundaries

Frozen internal DTOs expose exact skill/model identity, nullable estimate, separately
labelled prior, eligible count/distinct items, recency and assisted/other exclusions.
Unknown and excluded-only are distinct; no missing evidence becomes zero proficiency.
No high/medium/low confidence class, confidence interval or psychological label.
Deterministic per-observation explanations contain actual evidence IDs and before/after
model values, without LLMs or answer-key leakage.

Evidence pagination uses observation-time/sequence cursors; skill pages use UUID
cursors, explicit model IDs and limits 1-100. Summaries batch 1-100 skills using
constant-count model/estimate/grouped-evidence queries. Roadmap composition reads
immutable enrollment snapshots, preserves mandatory/optional membership and targets,
and pages results. No snapshot, career or schedule mutation and no overall readiness
score. Unknown/excluded-only skills require assessment; pending model rows require
reconstruction. Evidence quantity/diversity/recency are descriptive, not calibrated
confidence. Query/latency measurements and their limits are in the report.

The further-assessment flag identifies missing eligible evidence only; an observed
estimate does not certify sufficient assessment or attainment of a role target.
