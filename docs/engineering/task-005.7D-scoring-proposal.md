# Task 005.7D career readiness scoring proposal

Status: **APPROVED WITH CONDITIONS and IMPLEMENTED.** 26 December 2026. FR-19. The outcome
below is final. The text after "Original proposal" is kept as reviewed, and the outcome wins
wherever they differ. The [architecture](../architecture/career-readiness.md) is the contract
and the [report](task-005.7D-report.md) records verification.

## Approved outcome

The source formula is unchanged. What it is called changed: it is **"Attainment on assessed
skills", which is not overall career readiness**. Overall career readiness stays unavailable.

| Decision | Outcome |
| --- | --- |
| S1 denominator | Source formula approved, always returned with its coverage |
| S2 thresholds | At least 30% weighted coverage and at least 3 assessed mandatory skills, inclusive, compared unrounded. Synthetic and versioned, not validated |
| S3 scope | Mandatory requirements only. Optional skills are reported separately |
| S4 evidence | Accepted independent observations only. The recommended rule to withhold attainment while evidence awaits reconstruction was not changed by the approval, so it applies |
| S5 arithmetic | Decimal inputs and results, rounded once, half-even |
| S6 confidence | No confidence number |
| Added by approval | Evidence coverage and verified target coverage as separate metrics |

**Implementation differences from S5**

- Intermediate values are exact fractions rather than 50-digit Decimals. `p / t` can be a
  repeating decimal, so Decimal division would itself round. A test vector shows it changing a
  result from 40.14 to 40.13.
- All three metrics are percentages with 2 decimal places.

No condition conflicts with the source formula. The PRD and source API call this value career
readiness or `score`; the approval replaces that label. The API contract needs a reviewed
change before an endpoint is built.

## Original proposal

### Why approval is needed

The sources agree on a formula, but no decision has approved it:

| Source | What it says |
| --- | --- |
| [PRD](../product/PRD.md) block 74 | Readiness is "weighted assessed skill mastery across role requirements", with coverage and gaps shown separately |
| [AI/ML architecture](../specifications/original/AI_ML_ARCHITECTURE.md) section 3 | Coverage and assessed-only attainment formulas; no score below 0.30 coverage or 3 skills, marked "(proposed)" |
| [Reference Python](../specifications/original/intelligence_reference.py) | The same formula in floating point, headed "Illustrative pure functions. Not production model" |
| [Knowledge tracing](../intelligence/knowledge-tracing.md) | "All thresholds are proposals"; "do not promote the reference directly" |
| [Decision register](../decisions/decision-register.md), 005.5D and 005.6A | Readiness is deferred and unapproved |

There is also a direct tension with the Task 005.7D brief. Section 7 says not to silently
exclude unknown skills from the denominator. The source formula does exclude them.

### Formula proposed for approval

For each **mandatory** requirement: weight `w`, target `t`, observed mastery `p`.
"Assessed" means the skill has an observed estimate under the requested model.

```text
coverage   = sum(w for assessed) / sum(w for all mandatory)
attainment = sum(w * min(p / t, 1) for assessed) / sum(w for assessed)
score      = 100 * attainment, only when every availability condition holds
```

### Decisions requested

#### S1. Assessed-only denominator (the main decision)

**Recommended: approve the source formula, with the exclusion made explicit.** Coverage and
the unknown count are mandatory parts of the result, and the value is labelled "attainment on
assessed skills". It is never shown alone.

The consequence should be accepted knowingly: a student who meets the target on 30% of the
weight, with the other 70% unknown, scores **100** with coverage 0.30.

| Option | Same student | Assessment |
| --- | ---: | --- |
| A. Source formula plus coverage (recommended) | 100, coverage 0.30 | Matches the PRD and API |
| B. Unknown skills count as zero | 30 | Rejected: treats missing evidence as failure, which the brief prohibits |
| C. Source formula with a higher coverage threshold | No score | Safer reading, but any other threshold is a new product choice |

#### S2. Availability thresholds

**Recommended: coverage at least 0.30 and at least 3 assessed mandatory skills**, as in the
source. Both are inclusive and compared exactly, before rounding. They would be recorded as
uncalibrated synthetic policy. A role with fewer than three mandatory skills can never have
a score.

#### S3. Which requirements count

**Recommended: mandatory requirements only**, which already include their prerequisites. The
[roadmap contract](../architecture/catalog-roadmap.md) defines the mandatory weight sum as the
future readiness denominator. The AI/ML text says only "all weights". Selected optional skills
would keep their separate coverage and never raise the score.

#### S4. Evidence needed per skill

**Recommended: one accepted independent observation**, as in the source formula, with counts
shown. The separate candidate rule (0.80 mastery, 3 events, 2 items, 30 days) is an unapproved
"mastered" label and would not be used here.

If any mandatory skill is awaiting reconstruction, **withhold the score**. Leaving out known
evidence would misstate it.

#### S5. Arithmetic

**Recommended:** Decimal at precision 50, no intermediate rounding. Round once, half-even:
score to 2 places, coverage to 4. Store or display neither as a float. Because 99.996 rounds
to 100.00, "all targets met" must come from the counts, never from the score.

#### S6. "Confidence" in FR-19

FR-19 asks for confidence. The approved mastery contract (005.5D) prohibits calibrated
confidence, and the source API response has no confidence field. **Recommended:** meet this
with the evidence counts and coverage already returned, and publish no confidence number.

### Test vectors

Worked out by hand; targets are 0.8 throughout.

| Weights | Mastery | Coverage | Result |
| --- | --- | ---: | --- |
| 1, 1, 1 | 0.8, 0.8, 0.8 | 1.0000 | 100.00 |
| 4, 3, 2, 1 | 0.8, 0.4, unknown, 0.6 | 0.8000 | (4 + 1.5 + 0.75) / 8 = 78.125, rounds to 78.12 |
| 1, 1, 1, 7 | 0.8, 0.8, 0.8, unknown | 0.3000 | 100.00, exactly at the threshold |
| 1, 1, 1, 7.1 | 0.8, 0.8, 0.8, unknown | 0.2970 | Unavailable: coverage |
| 4, 3, 1 | 0.8, 0.4, unknown | 0.8750 | Unavailable: two assessed skills |
| 1, 1, 1 | unknown | 0.0000 | Unavailable, not zero |
| 1, 1, 1 | 0, 0, 0 | 1.0000 | 0.00, a real observed zero |

### Points that need no decision

- **Component weights:** none. The 40/25/20/15 weights belong to the weekly report and the
  0.40/0.25/0.20/0.15 weights to planning.
- **Projects, interviews, coding and GitHub:** not terms in the source formula. They could
  affect readiness only later, through approved accepted evidence.
- **Persistence:** the source defines no readiness table, and 0018 belongs to projects.
- **Weekly reports:** their `score` stays null. It has a different source formula.
