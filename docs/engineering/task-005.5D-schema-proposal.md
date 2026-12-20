# Task 005.5D evidence and mastery schema checkpoint

21 December 2026. **D1-D5 explicitly APPROVED by the implementation continuation.** The approved
clarifications and implementation are recorded in the report and architecture. FR-09/13/19; NFR-01/03/06/08.
The [implementation report](task-005.5D-report.md) records actual verification.

## Historical reason for the approval checkpoint

Task 005.5D section 2 explicitly requires a concrete proposal and a stop if the source
schema cannot preserve authoritative evidence, deterministic replay, immutable model
parameters, deduplication or reproducible estimates. The original
[schema.sql](../specifications/original/schema.sql), lines 278-317, has these gaps:

| Contract | Existing source | Required correction |
| --- | --- | --- |
| Evidence provenance | Nullable attempt/item, polymorphic source UUID, boolean outcome and occurrence time | Mandatory owned assessment/version/item binding; retained question/objective, scorer, assistance, point and recording provenance |
| Evidence integrity | Source-delivery unique key; partial independent-item unique index | Enforce source ownership and source equality; prevent null-item bypass; append-only guards; disable unsupported sources |
| Model registry | `family`, `version`, unconstrained `config`, `created_at` | Typed immutable configuration, exact implementation/schema versions, fingerprint, explicit synthetic lifecycle |
| Projection | Unbounded numeric probability, counts and sequence watermark | Defined precision, revision CAS, same-user/skill checkpoint, evidence-set identity and late-event reconstruction semantics |

Some model metadata can fit inside the source `config` JSONB. That does not supply
missing evidence provenance or projection revisions. Referencing immutable attempts
helps validate admission, but does not authorize new ledger fields or define replay
and statistical eligibility. Operational payloads must not become a hidden evidence
or configuration store. The existing [evidence architecture](../architecture/domain-foundation/evidence-integrity.md)
and [ownership review](../../database/schemas/domain-ownership.md) already identify
these source gaps. Earlier tasks' schema extensions do not approve these changes.

## D1: exactly three tables, one owner, preserved permission fences

Approve only `model_versions`, `evidence_events`, `skill_estimates`, owned by
`intelligence`, in `0013_evidence_mastery`, `down_revision = "0012"`. This follows the
existing ownership registry rather than the original SQL's `learning` comment on
evidence. Learning retains authoritative grades; intelligence alone owns accepted
evidence and estimates. An application workflow validates learning's persisted source
contract before invoking intelligence; intelligence does not import learning/career
implementations. Catalog remains a provider of immutable graph/content DTOs.

No fourth table, dependency, public API or assessment-content schema change. Register
33 domain models and retain a single head `0013` after approval/implementation.
Preserve migrations 0001-0012 byte-for-byte. All FKs below use `NO ACTION`, replacing
source account/attempt cascades; erasure/retention activation remains a separate task.
Retain no-policy RLS without FORCE and zero runtime/PUBLIC table, column and guard
function privileges. Guards use SECURITY INVOKER and a fixed search path; no new
worker role, SECURITY DEFINER, broad grant or production model activation.

## D2: assessment evidence contract

Retain source `id UUID` PK, `user_id UUID`, `skill_id UUID`, `attempt_id UUID`,
`source_type TEXT`, `source_id UUID`, `item_id UUID`, `correct BOOLEAN`,
`independent BOOLEAN`, `occurred_at TIMESTAMPTZ`, and identity `event_seq BIGINT`.
Make attempt/item mandatory for this slice; restrict `source_type = 'assessment'`
and `source_id = attempt_id`. Require all listed fields to be NOT NULL. Add:

| Field | Proposed exact contract |
| --- | --- |
| `content_version_id` | Required UUID FK to content_versions; composite `(attempt_id,user_id,content_version_id)` FK to existing `attempts(id,user_id,version_id)` unique key |
| `question_id` | Required TEXT, exactly `main` for evidence schema 1 |
| `recorded_at` | Required TIMESTAMPTZ, assigned from database clock_timestamp on admission |
| `evidence_schema_version` | Required SMALLINT, exactly 1 |
| `provenance` | Required strict schema-1 JSONB object, at most 16 KiB in canonical UTF-8 and PostgreSQL text representation; fields listed below only |

`provenance` retains `content_fingerprint` (64 lowercase hex), positive BIGINT
`content_review_revision`, sorted unique `objective_codes` (1-32, existing catalog
code bounds), `scoring_algorithm_version` (supported `deterministic-v1`),
`grading_provenance` (the exact handoff value, at most 200 characters),
`earned_points`/`max_points` (canonical six-place decimal strings within existing
assessment NUMERIC(12,6) bounds, max > 0 and 0 <= earned <= max), `assessment_mode`
(existing four-value enum), nonnegative integer `hints_used` (existing INTEGER
bound), `attribution_policy_version = 'single-skill-main-v1'`, and
`eligibility_policy_version = 'independent-stable-item-v1'`. No answers, answer-key
material, reviewer notes or arbitrary additional keys. Reliability is represented
by validated grading provenance and eligibility reasons, never an invented weight.

An invoker admission guard verifies active persisted student, graded terminal
attempt, owner/version, source equality, exact item/version relationship, content
fingerprint/review revision, grading algorithm, `main` outcome, objective/skill
relationships, points, independent flag, mode, hint count and graded timestamp.
The workflow obtains `get_mastery_handoff` itself and validates against the owned
persisted grading envelope and content mappings in the same transaction. New
admission also rechecks current content eligibility through the existing synthetic
license/publication policy; a handoff alone does not attest to current eligibility.
Previously accepted evidence remains replayable after content retirement, without
conferring access to retired content. That DTO alone is insufficient: it exposes
aggregate skills/objectives and points, but omits hint count, mode and per-question
correctness. Callers supply identifiers, never
authoritative scores, mappings, provenance or a fabricated handoff.

Preserve UNIQUE `(user_id,skill_id,source_type,source_id)` and the partial UNIQUE
`(user_id,skill_id,item_id) WHERE independent`. Require unique positive `event_seq`
and retain `(user_id,skill_id,occurred_at,event_seq)` replay index. The source-level
unique key is sufficient only for this single-question, single-skill policy; future
multi-question admission requires separate review. Reject UPDATE/DELETE/TRUNCATE
through ordinary application operations; administrative DDL/owner compromise is
outside this guarantee. Source/account deletion cannot silently cascade the ledger.

## D3: immutable configurations and reproducible estimates

### model_versions

Retain `id UUID` PK, bounded canonical `family TEXT` (`bkt` in this slice), bounded
`version TEXT` (1-100 characters), UNIQUE `(family,version)`, `config JSONB` and
database `created_at TIMESTAMPTZ`. Use a strict schema-1 config, maximum 8 KiB in
canonical UTF-8 and PostgreSQL text representation. Its exact required fields are:

- `algorithm_id = 'bkt'`, `implementation_version = 'bkt-decimal-v1'`,
  `parameter_schema_version = 1`;
- `parameters`: decimal strings `initial_mastery`, `transition`, `guess`, `slip`;
- `numeric_policy`: precision 50, ROUND_HALF_EVEN, probability scale 18;
- `eligibility_policy_version` and `attribution_policy_version` from D2;
- `lifecycle_state = 'synthetic'`, `provenance = 'explicit-synthetic-configuration'`.

Add required `config_fingerprint TEXT` (64 lowercase hex SHA-256 of the versioned
canonical config bytes). Canonical JSON uses sorted keys, compact separators, ASCII
escaping and canonical decimal strings; SQL verifies the same bytes reconstructed
from the allowlisted fields. No floats or user-controlled arbitrary metadata.
Registration returns an identical existing version or a conflict for different
configuration. Database guards reject any UPDATE/DELETE/TRUNCATE of model rows.
Changing parameters or policies requires a new version. No mutable active pointer
or promotion workflow: callers explicitly select a synthetic version. Future
evaluated/production/retired transitions need separate approval; historical versions
remain usable only with their retained compatible implementation.

### skill_estimates

Retain composite PK `(user_id,skill_id,model_id)`, parent FKs, nullable `probability`,
`evidence_count INTEGER`, `distinct_items INTEGER`, `last_event_seq BIGINT`,
`last_evidence_at TIMESTAMPTZ`, database `updated_at TIMESTAMPTZ`. Counts represent
only model-eligible independent observations. Use nullable NUMERIC(19,18) probability,
finite and between 0 and 1, and `0 <= distinct_items <= evidence_count`. Add:

| Field | Proposed exact contract |
| --- | --- |
| `revision` | Required BIGINT >= 1; inserts start at 1, changes increment exactly once with expected-revision CAS; overflow fails |
| `last_evidence_id` | Nullable UUID FK to evidence_events; guard enforces same student/skill, independent eligibility, timestamp and sequence |
| `evidence_fingerprint` | Required 64-character lowercase SHA-256 of canonical ordered model-eligible evidence identities and retained observation/provenance fields |

Zero observations mean null probability/time/checkpoint ID, zero sequence/counts
and the defined empty-set fingerprint. An absent row also projects unknown. Keep
model prior separate in DTOs. Positive observations require non-null consistent
probability/checkpoint/time. `last_event_seq` identifies the last event in *temporal
order*, not the maximum arrival sequence; never use it alone to discover late input.
Revision/fingerprint/checkpoint immutability checks are part of the database guard.
No historical-estimate table: historical reconstruction returns an immutable DTO
without overwriting the current full-history projection. This preserves evidence
and model history, not an archive of every former projection row. Historical reads
must state their observation-time and recording-time filters explicitly; replaying
today's retained events through an earlier observation cutoff is a hindsight view
when late evidence exists. No claim is made to recover an old transaction's MVCC
visibility or an unretained historical projection solely from a timestamp.

## D4: conservative attribution and eligibility policy

Approve fan-out **one** only when the persisted quiz has exactly one graded question
`main`, exactly one content_skills mapping and a nonempty objective set whose union
of skill IDs is that same singleton. All persisted mappings, objectives and the
handoff must agree for the exact content version. This is an explicit restricted
whole-item attribution policy; existing taught-skill tags do not generally prove
per-question assessment attribution. Ambiguous mappings return a typed ineligible
reason without creating skill observations. Never choose a primary skill by UUID,
weight, prerequisite graph or caller assertion. Richer mappings remain deferred.

| Source/performance | Ledger admission under proposal | BKT update |
| --- | --- | --- |
| Successful independently graded singleton quiz | First independent attempt per student/skill/stable item; both correct and incorrect outcomes | One binary persisted `main` observation |
| Hint-assisted or other non-independent graded singleton quiz | Retain exact outcome/provenance, including mode and hint count | Excluded; never flip correctness or apply a fractional weight |
| Practice, diagnostic, revision modes | Persisted non-independent flag is preserved, even with zero hints | Excluded under current assessment contract |
| Reprocessing the same source | Return existing matching evidence/projection; conflicting provenance fails | No duplicate update |
| Later independent attempt on the same stable item, including a new content version | Return `independent_item_already_recorded`; source attempt remains available | Excluded; no fake variant/window |
| Multi-skill quiz or missing/inconsistent objective mapping | Explicitly ineligible; no invented per-question evidence | Disabled |
| Self-report, lecture/lesson completion, playback coverage | Activity stays with its existing owner | Disabled |
| Code/judge results, including unexecuted or fabricated verdicts | No eligible executed verifier exists | Disabled |
| Project/interview evaluations and other integrations | No approved persisted verifier/rubric adapter in this slice | Disabled |
| Ungraded, failed, cancelled, ineligible-account or currently ineligible-content source | Reject new admission | Disabled |

The source lifetime independent-item policy is deliberately retained rather than
inventing a revision-window duration. Assisted events do not reserve the independent
item slot. First eligible incorrect evidence reserves it just as correct evidence
does. No automatic prerequisite/dependent-skill propagation. No mastery threshold,
readiness score or calibrated confidence classification is introduced.

## D5: numerical, replay and transaction contract

Implement standard two-state BKT only. With current probability p, slip s, guess g
and transition t, likelihoods are `(1-s,g)` for correct and `(s,1-g)` for incorrect.
Bayes' rule normalizes the mastered-state likelihood: posterior = p*a /
`(p*a + (1-p)*b)`. Then `next = posterior + (1-posterior)*t`. These are the
source equations; no decay, weighting or fractional-outcome transformation.

Accept finite exact decimal parameters in [0,1], reject float/bool/NaN/infinity and
out-of-range inputs. This intentionally extends the illustrative reference's open
interval validation to test well-defined boundary cases. No additional empirical
parameter-combination constraint is asserted. A zero likelihood denominator raises
`impossible_observation` and rolls back the command; it never produces NaN, clamps
or skips an observation. Synthetic configurations with degenerate parameters can
therefore fail on impossible data. Do not silently activate a substitute model.

Use a local Decimal context of precision 50/ROUND_HALF_EVEN for *every* update;
quantize after each observation to 18 places, and store exactly that value. Batch,
incremental and full replay share this recurrence, context and rounding stage.
Model parameters have at most 18 fractional places. Synthetic source defaults are
p0=.30, t=.10, g=.20, s=.10, expressly uncalibrated. Independent rational reference
calculations in tests must establish rounding/error behavior; no measurements or
scientific test results are claimed at this checkpoint.

Order all retained observations by `(occurred_at,event_seq)` ascending, both immutable,
with unique event_seq as the equal-time tie breaker. This guarantees repeatability
for a retained ledger; simultaneous first admission may assign different sequence
ties in another independently created ledger. Duplicate processing must reuse the
persisted tie breaker. Late eligible observations require full bounded reconstruction;
new models start separate projection rows. Do not feed an old estimate through a
new parameter version. An incremental fast path is allowed only after verifying
the prior ordered evidence prefix/fingerprint; otherwise rebuild.

Proposed engineering bounds: evidence pages 1-100, skill batches 1-100, replay at
most 1,000 retained events per student/skill/model computation (query limit 1,001
to detect overflow). These are proposed resource ceilings, not calibrated evidence
sufficiency. Count assisted rows toward admission/replay resource bounds, but never
toward BKT evidence_count. Reject/defer before any writes when the bound is exceeded;
never retain a prefix as if complete, truncate history, increase SQL timeouts or
silently leave a successful admission with a stale estimate. A future asynchronous
pending-update policy would require an explicit persisted state contract.

Retain caller-owned READ COMMITTED transactions and savepoints. Canonical composition
order: sorted account/provenance actors -> existing sorted catalog locks -> sorted
idempotency scopes -> owned assessment source rows -> selected model rows -> evidence
insertion -> sorted skill/model estimate rows -> outbox. Acquire all needed operation
keys before source locks; never acquire a second idempotency lock after estimates.
The existing student account lock serializes same-student admission, including absent
estimate rows; revision CAS still rejects stale callers. Reconstruction uses the
same ordering. Preserve existing 1s lock/3s statement limits and fail atomically if
the supported bound cannot fit; measure rather than raise established limits.

A new application workflow can compose the existing grading command and admission
inside an outer savepoint, keeping grade, evidence, estimates and minimal typed outbox
events atomic. Keep the existing standalone assessment commands working; already
committed grades are explicitly backfillable through an idempotent processing
command, without claiming their earlier transaction contained evidence. Event payloads
carry identifiers/revisions only. Reuse existing idempotency/outbox infrastructure;
no new dispatcher, persistent worker or broker. Retry the entire caller transaction
after a serialization/deadlock failure; validation, provenance and stale-revision
errors require corrected input. No hidden commit or external call.

## Read projections after approval

Immutable internal DTOs expose skill ID, nullable estimate, explicit model version,
eligible count, distinct items, last observation and separately counted assisted/
other excluded records with factual exclusion reasons. No evidence means unknown;
the configured prior is a separately labelled model input. Quantity, item diversity
and observation time describe evidence, not a confidence probability. The baseline
provides no calibrated uncertainty interval or psychological/aptitude classification.
Explain changes with actual before/after model probabilities and ordered evidence
IDs/outcomes, using fixed deterministic templates without an LLM or private keys.

Read-only roadmap composition consumes the existing immutable enrollment snapshot
and the explicitly selected model's batched mastery DTOs. Preserve mandatory versus
optional membership, approved role targets and exact skill identities. Unknown or
excluded-only skills require further assessment, not a zero score. Show observed
probability beside its role target without assigning a career readiness score,
changing the snapshot, propagating prerequisite mastery or altering a schedule.
No automatic switch or inferred proficiency.

Evidence pages use a model-independent `(occurred_at,event_seq)` cursor; estimate
pages filter an explicit model ID and use skill UUID ordering. Validate limit/cursor
types and ownership. Batch source and skill reads, then compute bounded diagnostics
with grouped queries rather than one query per skill. Actual query ceilings and
latencies must be measured during implementation; these are contracts, not results.

## Approved continuation and verification scope

The developer approved **D1-D5** and the conservative attribution/numeric policies.
The implementation adds exactly migration 0013,
immutable DTOs and focused intelligence/application interfaces; safe diagnostics and
read-only roadmap composition; synthetic BKT journeys in the five requested subject
areas; independent scientific checks; and real PostgreSQL constraints, permissions,
atomicity, concurrency, migration-cycle and bounded-replay tests. Preserve all 813
unit and 207 integration identities and extend the exact inventory. Benchmark
representative/max supported insertion, incremental update, multi-skill rejection,
replay and batched reads with actual query counts and environment details.

No production calibration, predictive accuracy, confidence interval, performance
result or completed FR-13 behavior follows from approving this design. Deployment,
privacy activation, rich assessment attribution and model promotion remain deferred.
