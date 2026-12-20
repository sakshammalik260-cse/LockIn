# Authoritative evidence and mastery proposal

Task 005.5D now implements the explicitly approved D1-D5 subset in
[the evidence/mastery architecture](../evidence-mastery.md): exactly three tables,
source-validated singleton quiz admission, immutable synthetic BKT configurations,
bounded replay and learner-safe projections. The [approved schema](../../engineering/task-005.5D-schema-proposal.md)
and [report](../../engineering/task-005.5D-report.md) delimit the implementation.
The historical proposals below remain future directions for other source adapters,
production grants, corrections, retention and model promotion. Assessment lifecycle
and grade provenance arrived in 0012; evidence/mastery persistence arrived in 0013.

Status: **historical broader proposal; Task 005.5D subset explicitly approved and implemented**. FR-08â€“19,20,21,26,27; NFR-01,03,04,08. Source learning labels for evidence_events conflict with the SDD intelligence owner; recommend **intelligence** as sole canonical evidence/projection owner. Source owners retain raw activity/grade/review records; application workflows validate and coordinate admission. This is not a new implementation or score calibration result.

| Information | Authoritative owner / permitted meaning |
|---|---|
| Lesson/task/timer completion | learning/planning activity only; user may record permitted status, never mastery |
| Assessment result | learning's deterministic server grader; scorer verifies immutable item/content/key version, mode and assistance |
| Code verdict | coding broker verifies authenticated sandbox result against run/source/attempt/test version and terminal state; sample/custom runs do not award evidence |
| Project completion | projects' authorized independent reviewer/test outcome; freeze each reviewed submission, resubmission creates a new artifact row |
| GitHub record | integrations verifies authorized repository metadata; no automatic authorship, originality or skill claim |
| Accepted skill evidence | intelligence admits a validated source proof, stable item, user/skill, provenance and eligibility exactly once |
| Skill mastery / Digital Twin | intelligence's reproducible model-versioned projections over accepted evidence; unknown remains null, counts/recency shown |
| Readiness/weekly scores | intelligence derived projection, role/model/week/version and coverage; sparse scores withheld and no hiring prediction |
| AI recommendation/interview feedback | advisory LLM/rule output with provenance; cannot alter scores, roles, accepted evidence or active schedules |
| Portfolio/resume | projects/career factual presentation, clearly label self-reported/external/reviewed/assessed sources and revoke invalid badges |

## Source proof and admission

Trusted source records must bind actor/user, source type/ID, stable item, exact content/rubric/test/scorer version, primary skill or approved multi-skill rubric, result/score, assistance/independence, occurrence time and immutable provenance. Public request DTOs cannot accept trusted probability, grade, independence, reviewer or model-version authority from clients. No public AdmitEvidence endpoint is proposed.

The owner service validates persisted ownership/content/source state in the caller's unit of work; workflow supplies a narrow internal SourceProof to intelligence. Intelligence validates evidence-shape, eligible source, same subject/skill/version, deduplication and model policy. This is a trusted internal boundary, not protection against malicious arbitrary Python code in the server; database grants and approved worker identity constrain who can actually write. Do not resolve the source by letting intelligence import every learning/project repository; that would reverse the dependency graph.

Source corrections requiring approval: mandatory stable item for independent admission, source-specific reference checks/composite ownership FKs, exact content/scorer/rubric provenance columns, event correction/revocation model and ordered event cursor guarantees. Polymorphic source_id currently has no FK; alternatives are validated source-specific references on the same table, an explicit source registry, or service-only provenance checks. Recommend source-specific constraints for the initial supported source with a typed adapter per later source; do not silently add a 62nd table or enable all source types without equivalent enforcement.

## Atomicity and concurrency

The restricted grader/reviewer worker owns one transaction: lock accepted source state, recheck active actor/consent, bind user/item/version, calculate bounded deterministic result or validate already-returned sandbox result, persist terminal source result, admit eligible evidence and append outbox. A committed source grade without its required evidence/outbox is a failure of this workflow. Separate connections/roles cannot provide that atomicity; explicit worker grants and queued/polling API semantics are approval prerequisites. No external model/runner call occurs inside the transaction.

Duplicate request/source delivery returns the same result or a defined conflict; no second score/evidence. Source unique(user,skill,type,source) is necessary but insufficient: nullable item_id bypasses the independent-item index. Define a genuinely new stable variant for a fresh counted assessment; do not grant credit by changing version labels or repeating the same item. The source rule of one eligible independent item per skill lifetime and a revision-window alternative must be resolved explicitly; recommend the source P0 lifetime stable-item rule until a reviewed variant/window policy is approved. Three eligible events with unique stable items implies at least three distinct items; the stated two-item threshold is then redundant, not fabricated support for repeated credit.

Lock per user/skill when rebuilding; order by trusted occurred_at/event_seq with unique tie handling, replay late events and record projection version/cursor. Sequence gaps are normal and must not be treated as missed evidence. Model activation requires reproducible evaluation and rollback; statistical priors/thresholds remain proposals. A delayed projection is labelled pending/stale. If accepted evidence is invalidated, append an authorized correction/revocation and rebuild; do not mutate historical grades or silently retain portfolio verified labels.

Plans consume immutable graph/role/mastery snapshots and availability revision; compare input hash/current plan before confirmation. Career switching preserves stable skill evidence. Revision rescheduling and task completion may change operational scheduling, never evidence. Imported external/self-reported work can guide diagnostics but is not eligible independent mastery until an approved verifier supplies provenance.

## Missing persistence/contracts

- attempts lacks an explicit start/hint lifecycle and robust grade provenance; code_runs lacks job/result and owner/version composite binding.
- project_artifacts has mutable review JSON but no reviewed_at/rubric version; recommend terminal review-once plus immutable resubmission rows and approved provenance columns. Project milestone progress/reload API is incomplete.
- evidence_events lacks immutable content/model/score provenance and source-specific owner enforcement. skill_estimates/revision_states can link unrelated rows without additional same-user/skill checks.
- weekly report/model activation/version comparison, usage reservation states and notification preferences need typed schemas. Do not claim trained models, enforced quotas or calibrated accuracy from illustrative Python functions.

The [testing strategy](../../engineering/database-testing-strategy.md) requires duplicate/reordered delivery, cross-owner source, concurrent grading, hint-versus-submit, stale model and projection rollback tests on real PostgreSQL before these behaviors can be claimed.
