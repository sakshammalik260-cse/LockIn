# Knowledge tracing and derived algorithms

Task 005.5D implements the approved synthetic BKT/evidence subset in the
[architecture](../architecture/evidence-mastery.md) and
[report](../engineering/task-005.5D-report.md). It uses exact closed-interval Decimal
parameters, precision 50/half-even, 18-place per-observation quantization, singleton
skill admission and explicit unknown/excluded/pending states. Threshold classifiers,
confidence intervals, readiness, adaptation and revision algorithms below remain
proposals. Finite-precision absorption at p=1 is documented; no calibration claim.
Source AI_ML_ARCHITECTURE.md §§2–4; reference functions are illustrative and unexecuted.

BKT defaults p=.30, transition=.10, slip=.10, guess=.20 are uncalibrated. Correct posterior = p(1−s)/(p(1−s)+(1−p)g); incorrect posterior = ps/(ps+(1−p)(1−g)); next p = posterior+(1−posterior)t. Source worked example: correct ≈.6927, then incorrect ≈.2978. Do not claim these values estimate a real student accurately.

Candidate mastery ≥.80 requires ≥3 eligible events, ≥2 stable items and proposed 30-day recency; <.50 support; intermediate practice. First unassisted stable item only; repeat same item cannot inflate evidence. Multi-skill rubric handling needs review; P0 proposal uses a primary skill.

Adaptive priority proposal: .40 gap + .25 role importance + .20 urgency + .15 relevance, stable skill-ID ties. Unknown prerequisites trigger diagnostics, not confirmed deficit labels. Four-year roadmap is milestones; near-term plan 7–28 days in 15-minute slots with hard capacity/rest/precedence constraints. User compares/accepts, server rejects stale input hash/current plan with 409.

Revision baseline starts one day, doubles correct intervals to 30 days, resets incorrect to one day; FSRS later. Weekly weights 40/25/20/15 (assessment/plan/revision/project), omit unavailable dimensions and expose coverage, suppress if coverage <.60 or fewer than 3 independent attempts. Local Monday–Sunday, late-event revisions and comparable model versions required.

Task 005.7D implements this formula as "Attainment on assessed skills" with approved synthetic thresholds; it is not overall career readiness ([architecture](../architecture/career-readiness.md)). The rest of this paragraph is the original review.

Readiness = weighted assessed-only min(p/target,1) attainment, accompanied by assessed-weight/total-weight coverage. Suppress below .30 coverage or 3 skills. All thresholds are proposals, not validated standards. Reference readiness/weekly functions lack production validation of weights/ranges/zero targets and lack persistence, locks, provenance, deduplication and temporal eligibility; do not promote the reference directly.
