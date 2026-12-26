# Career readiness

**Implemented under Task 005.7D. Overall career readiness is not available.** FR-19, using FR-03,
FR-04, FR-13, FR-14, FR-16 and FR-26 through their existing contracts; NFR-01/03/04. This is
an internal synthetic workflow with no public endpoint. The
[report](../engineering/task-005.7D-report.md) records test evidence.

## What it does

A student's observed mastery is compared with one exact career role version. The result
shows, for each required skill, whether the target is met, not met or unknown, and what to do
next. It also shows how much of the role has been assessed.

It returns three separate metrics, defined below. **None of them is overall career
readiness.** That stays null, which is different from zero, until a complete evidence contract
is approved. The [approval record](../engineering/task-005.7D-scoring-proposal.md) lists the
decisions.

## The three metrics

All use **mandatory requirements only**. For each skill: weight `w`, target `t`, and observed
mastery `p`. "Assessed" means `p` comes from accepted independent evidence.

| Metric | Formula | What it says |
| --- | --- | --- |
| Attainment on assessed skills | `100 * sum(w * min(p / t, 1) for assessed) / sum(w for assessed)` | How close the assessed skills are to their targets |
| Evidence coverage | `100 * sum(w for assessed) / sum(w for all)` | How much of the role has been observed; not proficiency |
| Verified target coverage | `100 * sum(w where p >= t) / sum(w for all)` | How much of the role is observed at target |

Attainment is available only when **both** hold:

- evidence coverage is at least 30%;
- at least 3 distinct mandatory skills are assessed.

Equality is enough, and both are checked on exact, unrounded values. Otherwise attainment is
null, never zero, with every reason that applies:

| Reason | Meaning |
| --- | --- |
| `role_below_minimum_mandatory_skills` | The role has fewer than 3 mandatory skills; the policy is not relaxed |
| `insufficient_assessed_skills` | Fewer than 3 are assessed |
| `insufficient_evidence_coverage` | Coverage is below 30% |
| `evidence_pending_reconstruction` | Some evidence is not yet processed under this model |

The two coverage metrics are always available.

### Worked examples

| Student | Attainment | Evidence coverage | Verified target coverage |
| --- | ---: | ---: | ---: |
| 3 of 10 equal skills at target, 7 unknown | 100.00 | 30.00 | 30.00 |
| Weights 4, 3, 2, 1 with `p / t` of 1, 0.5, unknown, 0.75 | 78.12 | 80.00 | 40.00 |
| All skills assessed at half their target | 50.00 | 100.00 | 0.00 |
| Nothing assessed | Unavailable | 0.00 | 0.00 |

The first student is **not** 100% career ready. Overall readiness is unavailable for all four.

### Arithmetic and policy version

Inputs and results are Decimals. Sums and quotients in between are exact fractions, so nothing
is rounded early. Each result is rounded once, half-even, to two places. Invalid values are
rejected, not clamped; `min(p / t, 1)` is part of the source formula.

Rounding can mislead at the edges: 99.996 reads 100.00, and coverage just below the threshold
can read 30.00. Use the counts, weights and reasons for decisions, not the rounded values.

The code is `intelligence/attainment.py`, algorithm `assessed-attainment-v1`. The thresholds
form the immutable policy `readiness-policy-synthetic-v1` with a fingerprint, like the other
engines' configurations. It is not stored in the database. A test fails if a threshold changes
without a new version.

### Presentation requirements for a future screen

- Label the value "Attainment on assessed skills". Never call it career readiness.
- Always show evidence coverage beside it, with the assessed and total skill counts.
- Show unknown and below-target skills separately.
- Show "not enough evidence" with its reason when attainment is null. Never show 0%.
- Say that results are guidance based on uncalibrated synthetic thresholds and estimates, not a
  prediction of employment.

## Location and ownership

`application/workflows/career_readiness.py` reads from Catalog, Career, Intelligence,
Learning and Planning. It writes nothing and owns no table. Intelligence remains the only
owner of evidence and estimates, and owns the metric calculation.

## Exact context

Every request names the role version, graph version, selected optional skills and mastery
model. Nothing is replaced with a newer version.

| Mode | Roadmap used | If something changed |
| --- | --- | --- |
| Role | The captured, currently published role | `target_unavailable`, `catalog_changed`, `target_changed` or `selection_changed` |
| Enrollment | The enrollment's immutable snapshot, plus its expected revision | `enrollment_revision_changed` or `enrollment_pins_changed` |

Enrollment mode also works for paused, completed and discontinued enrollments and for retired
roles, so an earlier career can still be evaluated after a switch.

## Skill outcomes

Outcomes and gaps come from the approved career comparison (`career.switching.compare`).

| Outcome | Meaning | Probability and gap |
| --- | --- | --- |
| `meets_target` | Observed mastery is at or above the target | Exact value, gap 0 |
| `below_target` | Observed mastery is below the target | Exact value, `target - probability` |
| `unknown` | No evidence | Both null |
| `excluded_only` | Only assisted or otherwise excluded attempts | Both null |
| `pending_reconstruction` | Evidence exists, but not yet under this model | Both null |

Unknown mastery is never replaced with zero or with the model's prior. Invalid values are
rejected.

**Evidence.** Only independent assessment evidence already accepted by Intelligence counts.
Curriculum mappings, completed resources, scheduled tasks and due reviews are not evidence.
Where shown, they are separate live facts that cannot change an outcome. Coding execution,
projects, mock interviews and GitHub are listed as unavailable sources. They remain on the
product roadmap, and no weight is moved from them to other components.

**Prerequisites.** Each skill lists its direct prerequisites that do not meet their own
targets, with the reason. Mastery is never inferred between related skills.

**Next actions.** Fixed rules per skill: `reconstruct`; or `prerequisites`, then `assess` or
`learn`, then `find_resource` if no eligible resource exists; plus `review` when a revision is
due. Skills keep the approved roadmap order. There is no new ranking, and no plan is changed.

## Skill counts

Mandatory and optional skills are counted separately, so an optional success cannot hide a
mandatory gap. Each group reports:

- total, observed, met, below, unknown, excluded and pending skills;
- accepted independent evidence;
- exact observed and total weights as Decimals;
- skills without an eligible resource, and skills with unmet prerequisites.

The mandatory total must equal the roadmap's own denominator, or the evaluation fails.

## Consistency

- The evaluation runs in the caller's READ COMMITTED transaction and holds the student's row
  lock. Mastery, enrollment, revision and plan changes for that student wait, so those values
  belong together.
- In role mode the role, graph and captured content are locked too.
- In enrollment mode the roadmap is immutable, but resource eligibility is a live read and is
  not locked.

- In role mode, resources are loaded and checked once under that lock. An earlier version
  repeated the same check, which is why the lock was held longer.
- The lock lasts until the caller's transaction ends. Another command for the same student
  waits up to the existing one-second timeout, then fails with `persistence_conflict` and can
  be retried. The report gives measured durations.

## Reproducibility

`mastery_fingerprint` covers the algorithm, policy, roadmap inputs, model configuration and
every estimate used. Two results with the same fingerprint used the same mastery inputs. It does not
cover time, resources, tasks or due reviews.

**Results are not stored**, and the source defines no readiness history. An earlier result
cannot be retrieved, and cannot be exactly reproduced unless its inputs were kept elsewhere. A
fingerprint can show that something changed, but cannot rebuild it.

## Before production use

The thresholds and the mastery model are synthetic. Production use needs real assessment
outcomes, held-out calibration, a review of the 30% and three-skill thresholds, subgroup error
checks where samples allow, and an approved contract for overall readiness.

## Limits

At most 256 requirements and 512 resources, as in the existing role and roadmap contracts.
Mastery is read in batches of 100 skills. No limit or timeout was changed.

Not included: endpoints, screens, runtime grants, production authentication, calibration,
stored history and any change to weekly report scores.
