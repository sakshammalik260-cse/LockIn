# Acceptance criteria

Original acceptance text below is transcribed, including proposed targets as proposed. No target is an achieved metric. Supplemental PRD source statements are fully retained in [TRACEABILITY.csv](../specifications/TRACEABILITY.csv); AC-SUP is newly proposed review acceptance, not original product behavior.

## FR-01: Account, onboarding, preferences, age eligibility, consent

ORIGINAL: Student can edit profile, role, availability; another account cannot read it. No sensitive data required for basic setup.


PROPOSED AC-FR-01: With two synthetic accounts, profile edits persist for the owner and the other account cannot read/update them; grant/revoke consent is recorded without requiring sensitive optional fields.

## FR-02: Career discovery with exploration exercises

ORIGINAL: Recommend 3 paths with reasons; user may override or defer; no deterministic aptitude labeling.


PROPOSED AC-FR-02: A fixture returns three reasoned paths; override selects another published path and defer leaves no forced enrollment.

## FR-03: Four-year roadmap templates and versions

ORIGINAL: Each path has year/semester milestones, skills, prerequisites and planned effort. Updates preserve past evidence.


PROPOSED AC-FR-03: For each of three source target tracks, verify four years/eight semesters of milestones with prerequisites/effort; updating a role version preserves existing attempt/evidence identifiers.

## FR-04: Skill dependency graph and curriculum alignment

ORIGINAL: Reject cycles, show missing prerequisites; admin maps college subject to stable skills; graph query returns valid sequence.


PROPOSED AC-FR-04: Publishing a cyclic fixture fails without changing the active graph; an acyclic fixture returns a topological sequence and valid subject-to-stable-skill mappings.

## FR-05: Structured learning academy (languages, DSA, web, CS, math, AI/ML)

ORIGINAL: Lesson includes objectives, prerequisites, explanation, examples, practice and quiz; 30 reviewed lessons available.


PROPOSED AC-FR-05: Count at least 30 reviewed published lessons; each has objectives, prerequisites, explanation, examples, practice and quiz; draft/private answer data is absent from student responses.

## FR-06: Topic-wise video library

ORIGINAL: Captioned and reviewed videos link to skill and lesson version; license metadata recorded. P0 stretch: 10 videos.


PROPOSED AC-FR-06: A reviewed video exposes captions, source/license and exact skill/lesson version; an unlicensed/unreviewed fixture cannot publish. Ten P0 videos remains source stretch, not a new gate.

## FR-07: Coding visualizer

ORIGINAL: Step/pause/reset on loop/array example; show current state and correct outputs. Expand to sorting, recursion, trees, graphs P1.


PROPOSED AC-FR-07: Loop and array fixtures produce the expected state/output at every step; pause freezes advancement and reset restores initial state; equivalent keyboard controls exist.

## FR-08: Code playground and judge

ORIGINAL: Run/submit with time/memory limits; visible tests and verdict; hidden cases protected; no secrets or network in sandbox.


PROPOSED AC-FR-08: Before server enablement, adversarial tests prove denied outbound network/host secrets and configured CPU/memory/time/output/source limits; cancellation and verdicts expose no hidden cases.

## FR-09: Assessment and feedback

ORIGINAL: Independent attempts mapped to skills; record hint usage and retries; provide feedback; repeated same item cannot inflate mastery.


PROPOSED AC-FR-09: Duplicate request/event fixtures produce one accepted result/evidence update; hints and retries are persisted, assisted work excluded, and repeating a stable item does not inflate mastery.

## FR-10: Adaptive roadmap engine

ORIGINAL: On new evidence, choose corrective or next task from graph, explain reason and offer override; no invalid prerequisite sequence.


PROPOSED AC-FR-10: A failed-prerequisite fixture proposes a corrective task with evidence/graph reason; the plan remains unchanged until confirmation and accepted tasks obey prerequisite order.

## FR-11: Persistent text AI mentor

ORIGINAL: Use student-authorized context and reviewed retrieval; stream response; link sources; refuse to invent evidence; student controls memory/context.


PROPOSED AC-FR-11: Two-account retrieval tests prevent context/citation leakage; stream stops/retries without duplicate final persistence, validates citation IDs and cannot alter grades/mastery or active plans.

## FR-12: Voice-based AI mentor

ORIGINAL: Explicit microphone permission; stop/revoke controls; accurate English/Hindi/Hinglish tested; spending limit.


PROPOSED AC-FR-12: Before permission no recording/session starts; stop/revoke releases capture and quota failure shows a fallback. English/Hindi/Hinglish are each evaluated on a reviewed rubric with actual results recorded.

## FR-13: Student Digital Twin / knowledge tracing

ORIGINAL: Skill estimate, evidence count, confidence status, timestamp, model version; unknown distinguished from low mastery; recalculation idempotent.


PROPOSED AC-FR-13: No evidence returns unknown/null; duplicate/reordered replay produces the same versioned projection; count, distinct items, recency and model version are visible and lesson completion has no mastery effect.

## FR-14: Spaced repetition

ORIGINAL: Schedule review by prior independent outcome and due date; after review update interval; student can reschedule.


PROPOSED AC-FR-14: An eligible independent review changes the due date and rescheduling does not change mastery; if the proposed baseline is approved, correct doubles the interval up to 30 days and incorrect resets to one day.

## FR-15: Weekly performance report

ORIGINAL: Show verified activity, mastery changes, review adherence, score breakdown and next actions; sparse evidence marked.


PROPOSED AC-FR-15: Recompute a stored weekly report from its versioned eligible evidence and match each component/coverage; sparse data withholds a numeric score and late evidence creates a report revision.

## FR-16: Time management / timetable

ORIGINAL: Respect availability, classes, exams, rest; missed tasks replan without exceeding capacity; explain infeasibility and user override.


PROPOSED AC-FR-16: Exam/rest/zero-availability fixtures never overbook or overlap fixed blocks; infeasible work has a backlog reason; stale confirmation returns 409 while preserving the prior active plan.

## FR-17: Research discovery & explanation

ORIGINAL: 10 curated open papers linked to prerequisites; display title/authors/source/license; explanations distinguish evidence and inference; cite sections.


PROPOSED AC-FR-17: Count ten curated open-paper entries with title/authors/source/license/prerequisites; sampled explanation citations resolve to authorized sections and unsupported/paywalled text is not presented as read.

## FR-18: Project recommendations and studio

ORIGINAL: Suggest at least one scoped project per track with prerequisites, rubric, milestones; record evidence only from reviewed artifacts/tests.


PROPOSED AC-FR-18: Each of three tracks has at least one scoped project with prerequisites/rubric/milestones; unreviewed or foreign-owned artifacts produce no evidence, authorized review does.

## FR-19: Career readiness

ORIGINAL: Show role-specific skill gaps, weights, coverage and confidence; never use as hiring prediction or guarantee.


PROPOSED AC-FR-19: Fixture score and coverage reproduce from stored role/model versions; unknown skills appear separately, sparse input suppresses a score and output contains no hiring probability/guarantee.

## FR-20: GitHub integration

ORIGINAL: OAuth with minimum scopes; opt-in repositories, revoke/disconnect; distinguish repository metadata from verified work; no private repo ingestion by default.


PROPOSED AC-FR-20: Only selected opted-in repositories are available; disconnect revokes future access and removes token linkage; metadata is labeled separately from reviewed work and private ingestion is off by default.

## FR-21: AI mock interviews (technical and HR)

ORIGINAL: Rubric-based feedback; transcript deletion; no fabricated company-specific guarantees; show improvement points.


PROPOSED AC-FR-21: Reviewed technical and HR fixtures return rubric-specific improvement feedback; another user cannot read the session and transcript deletion makes it inaccessible; feedback does not become mastery without verification.

## FR-22: Opportunity radar

ORIGINAL: Curated or permitted APIs; filter deadlines/eligibility by role; show source and last checked; remove expired listings.


PROPOSED AC-FR-22: An expired/ineligible fixture is excluded from active results; displayed items include source, eligibility, deadline and last-checked state; prohibited-source ingestion is rejected.

## FR-23: Resume builder

ORIGINAL: Generate from approved profile/project evidence; editable draft; no invented claims; export PDF.


PROPOSED AC-FR-23: Select approved profile/project facts, edit and export the owned draft to PDF; unsupported accomplishment fixtures are excluded and another account cannot read/export it.

## FR-24: Peer matching

ORIGINAL: Opt-in skill/interest/availability matches; report/block; no public contact details by default.


PROPOSED AC-FR-24: Opted-out/blocked users never appear in match results; request accept/decline/cancel respects actor; report/block work without exposing default private contact data.

## FR-25: University curriculum integration

ORIGINAL: P0 manual mapping for pilot; P2 configurable institutions, term templates and import validation; preserve versions.


PROPOSED AC-FR-25: Create a pilot manual subject mapping to stable skills, reject invalid skill IDs and retain prior mapping versions; institutional imports remain unimplemented until their separate P2 contract is approved.

## FR-26: Career switching engine

ORIGINAL: Preview transferable skills, new gaps and time estimate; confirmation required; evidence remains intact.


PROPOSED AC-FR-26: Preview exposes transferable skills/gaps/time; expired or stale preview fails, confirmation requires owner action, and the accepted switch preserves the exact preexisting skill-evidence identifiers.

## FR-27: Personal engineering portfolio

ORIGINAL: Private by default, user-controlled share/revoke, source-linked achievements, export; label self-reported evidence.


PROPOSED AC-FR-27: New artifact is private; explicit share reveals only selected approved fields; expired/revoked token fails and self-reported evidence remains labeled.

## FR-28: University dashboard

ORIGINAL: Tenant-isolated aggregate reporting; suppress small cohorts; clear consent/governance; no hidden student ranking.


PROPOSED AC-FR-28: Two-tenant synthetic fixtures cannot query another tenant; consent withdrawal and below-threshold cells suppress outputs. The minimum cohort threshold/differencing policy must be approved before this test can become a release claim.

## FR-29: Admin content and operations

ORIGINAL: Draft/review/publish/rollback; roles; question/test separation; audit and support workflow; versioned content.


PROPOSED AC-FR-29: Author self-publish fails; independent review enables immutable publish/rollback with audit; students cannot read keys/cases/admin data, and unauthorized role changes fail.

## FR-30: Notifications, mobile, subscriptions

ORIGINAL: P1 opt-in reminders, quiet hours, responsive PWA; P2 native app/payments; cancellation and entitlement tests.


PROPOSED AC-FR-30: Verify opt-in/out and quiet hours for reminders; test responsive/PWA behavior only under approved caching/logout policy; future checkout/cancel/entitlement flows use real provider state and never fake payment success.

## NFR-01: Security

ORIGINAL: RBAC and object-level authorization for every protected endpoint; test cross-user ID access, token expiry, rate limits, secret scans, dependency and container scans. No unresolved critical/high-risk exploitable findings.

## NFR-02: Untrusted code

ORIGINAL: Separate restricted runner, no outbound network or host credentials, CPU/memory/time/output limits, ephemeral files, non-root isolation, adversarial tests. Disable server execution until independently reviewed.

## NFR-03: Privacy

ORIGINAL: Collect minimal data; clear notice and consent; export/deletion workflow; no raw chat or code in telemetry; redact logs. Pilot 18+ unless appropriate minor-consent process is verified. Review applicable Indian privacy law before public launch.

## NFR-04: AI safety

ORIGINAL: Approved retrieval sources; prompt-injection testing; no direct data writes by LLM; uncertainty and citations; user controls history; vendor data terms reviewed. ≥90% acceptable sampled answers on reviewed rubric.

## NFR-05: Performance

ORIGINAL: Proposed staging target: p95 non-AI API <500 ms with 20 concurrent pilot users; AI first token <5 s typical, graceful timeout; judge bounded queue. Measure, do not claim until tested.

## NFR-06: Availability & recovery

ORIGINAL: Pilot target 99% during active testing window; daily database backup or export; test restore; document recovery target RPO 24 h/RTO 4 h. Graceful degradation on provider outage.

## NFR-07: Accessibility

ORIGINAL: Responsive 360px+, keyboard navigation, labeled forms, focus states, sufficient contrast, reduced motion, captioned video; target WCAG 2.2 AA, test key journeys.

## NFR-08: Observability

ORIGINAL: Structured request IDs, error rates, queue depth, model/token costs, job failure alerts; avoid personal identifiers. Admin usage dashboard with spending thresholds.

## NFR-09: Content integrity

ORIGINAL: All published P0 lessons reviewed; tests correct and versioned; source/license metadata required; report and rollback mechanism.

## Newly proposed verification protocol (AC-VERIFY)
For each implemented FR, record requirement IDs in tests, exercise one persisted success, one invalid input, one dependency failure and cross-account access where relevant. Prove original quantitative targets with fixture counts or measured runs. For P1/P2 retain a planned status until acceptance executes. Associate evidence with commit/run, environment, denominator and source/model version. Unknown evidence remains unknown. This protocol supplements original acceptance; it does not change it.
