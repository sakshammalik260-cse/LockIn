# Source transcription: LockIn_PRD_v1.0.docx

Imported v1.0 reference; source block locators retained. Implementation status and precedence: [documentation index](../README.md).

![Original source figure, block 1](../specifications/converted/LockIn_PRD_v1.0/image1.png)

<!-- source block 2 -->
Product Requirements Document

<!-- source block 3 -->
LockIn / AI-powered Student Operating System

<!-- source block 4 -->
A living, evidence-driven learning and career companion for engineering students, from first semester to graduation. This PRD defines the full vision, 90-day release scope, acceptance criteria and safety gates.

<!-- source block 5 -->
Product: LockIn  •  PLAN · LEARN · BUILD · GROW

<!-- source block 6 -->
Team: 3 developers  |  Budget: ₹5,000 / 90 days

<!-- source block 7 -->
Status: Draft v1.0 — baseline for product and engineering review

<!-- source block 8 -->
Version 1.0  |  26 November 2026  |  Proposed for team approval

<!-- source block 10 -->
01 / PRODUCT

<!-- source block 11 -->
# Vision, users and success

<!-- source block 12 -->
## Problem and goal

<!-- source block 13 -->
Engineering students face fragmented content, uncertain role choices, poor feedback about actual skills, competing college obligations, and limited access to personalized mentorship. LockIn helps students choose, learn, demonstrate, revise, and act on a realistic plan rather than merely check off courses.

<!-- source block 14 -->
## Personas and jobs to be done

<!-- source table block 15 -->
| Persona | Need | Success experience |
| --- | --- | --- |
| First-year beginner (primary) | No programming background; unsure of role; 1 h/day. | Find a path, complete a first lesson and understand the next task. |
| Second-year builder | Knows basics; wants projects, internships and direction. | Discover gaps, build evidence, adapt career route. |
| Third/fourth-year candidate | Placement/research; limited time. | Prioritize role readiness and credible project/interview evidence. |
| Content reviewer/admin | Quality, versioning, user support. | Publish reviewed material and correct errors without damaging progress. |
| University coordinator (later) | Aggregate evidence, identify learning gaps. | Consent-based cohort trends, never private student chat. |

<!-- source block 17 -->
## Goals, non-goals, brand

<!-- source block 18 -->
Goal: deliver an operational closed learning loop for SDE, AI/ML and Data Science, anchored in shared foundational topics. Non-goals for the first 90 days: training an LLM, claiming official academic accreditation, guaranteeing jobs, mass surveillance/proctoring, public leaderboard of mastery, or covering every topic in four years.

<!-- source block 19 -->
Brand: approved black-background futuristic lock-L symbol, violet/magenta/lime/white palette, Gen-Z and supportive senior voice. Use high-contrast readable UI, reduced-motion setting, optional light theme later. Name/trademark availability and vector assets still pending.

<!-- source block 20 -->
## Release measures (proposed)

<!-- source block 21 -->
North star: weekly learners with at least one independently demonstrated or retained skill. Pilot targets: 30–50 students, 70% activation, 40% week-4 retention, 70% useful recommendations, 90% acceptable sampled AI responses. Compare matched pre/post tasks; these are hypotheses, not achieved results.

<!-- source block 23 -->
02 / SCOPE

<!-- source block 24 -->
# Release map and priorities

<!-- source block 25 -->
P0 = 90-day release gate; P1 = stretch/next release after P0; P2 = longer-term. P0 focuses on a complete working loop, not thousands of shallow lessons. All requested long-term features remain in scope.

<!-- source table block 26 -->
| System | P0 functional slice | P1 / P2 expansion |
| --- | --- | --- |
| Career & roadmaps | 3 tracks with 4-year milestones; shared skills, diagnostics and weekly plan | P1 more role paths and switching; P2 all tech specializations |
| Academy | 30 reviewed foundational lessons minimum; 50 stretch; 60 original questions; 10 videos stretch | P1 50–80 topics/100 problems; P2 full language/DSA/web/CS/AI catalog |
| Mentor & intelligence | Text mentor; source retrieval; mastery model; graph; feedback; weekly report | P1 voice, interview, advanced prediction; P2 multilingual expansion |
| Planning & revision | Manual timetable/exams, constrained study plan, revision queue | P1 calendar sync/FSRS tuning; P2 cross-institution curriculum mapping |
| Practice & projects | Python + one additional language if secure; visualizer for loops/arrays; guided mini projects | P1 Java/C++/JS coverage, more visualizations, GitHub; P2 larger judge fleet |
| Research & career | 10 curated open papers; source-cited walkthrough; role gap view | P1 30 papers, portfolio/resume, mock interview, opportunity radar |
| Community & campus | Private pilot; admin content editor and review workflow | P1 peer matching; P2 university dashboards, billing, native mobile |

<!-- source block 28 -->
## Release acceptance

<!-- source block 29 -->
Every P0 workflow works end-to-end on real accounts, with persisted data, tested access control, documented limits, error recovery and reviewed content. A demo-only feature must be clearly labeled and excluded from release claims. No public arbitrary-code execution unless sandbox gate passes.

<!-- source block 30 -->
## Four-year curriculum skeleton

<!-- source block 31 -->
Year 1: common programming, Git, math, DSA and web foundations. Year 2: role fundamentals and projects (SDE databases/backend; AI/ML math + modeling; DS stats/SQL/analysis). Year 3: advanced projects, research, internships and systems. Year 4: specialization, capstone, interviews and portfolio. These are milestones, not four years of finished content.

<!-- source block 33 -->
03 / EXPERIENCE

<!-- source block 34 -->
# User roles, navigation and journeys

<!-- source table block 35 -->
| Role | Allowed | Prohibited |
| --- | --- | --- |
| Student | Own profile, plans, work, AI, evidence, export/deletion; optional share links | Other student records, hidden tests, admin controls |
| Content author | Create drafts, propose skill edges, tests and lessons | Self-publish without reviewer approval; student private chats |
| Reviewer/admin | Review/publish versions, manage roles, inspect authorized support logs | Unnecessary access to private data; silent score manipulation |
| Campus coordinator (P2) | Aggregated cohort reporting with minimum group size | Individual private records, transcripts or grades by default |

<!-- source block 37 -->
## Pages and states

<!-- source block 38 -->
Public: landing, features, privacy/terms, signup/login. Onboarding: role exploration, diagnostic, availability, consent. Student: Today dashboard, roadmap graph, academy/catalog/lesson, coding arena, revision queue, schedule/calendar, AI mentor, weekly reports, research hub, role readiness, settings. P1: projects, portfolio, interview, opportunities, resume, team matching. Admin: content list/editor/review, skill graph editor, question bank, audit, operations.

<!-- source block 39 -->
## Critical journeys

<!-- source table block 40 -->
| Journey | Expected result |
| --- | --- |
| New beginner | Register → choose/explore role → baseline diagnostic → calendar → personalized roadmap → first task. Skipping diagnostic yields low-confidence estimates. |
| Learning recovery | Fail independent arrays task → inspect skill gap → suggested loops lesson → replan → retry new task → mastery updates and explanation. |
| Exam interruption | Add exam dates/time limits → compare old/new plan → confirm → optional tasks shift; fixed classes and rest preserved. |
| Career switch (P1) | Choose target → compare shared skills/gaps → confirm → keep evidence and regenerate only relevant tasks. |
| Research | Complete prerequisites → get curated paper → view source and explanation → small exercise → store evidence. |
| Content lifecycle | Author draft → reviewer validates and approves → versioned publish → students see revision; rollback retained. |

<!-- source block 42 -->
Every page needs loading, empty, permission-denied, offline/error and retry states. Use autosave where meaningful; never silently discard work.

<!-- source block 44 -->
04 / REQUIREMENTS

<!-- source block 45 -->
# Core learning and roadmap requirements

<!-- source table block 46 -->
| ID / priority | Requirement | Acceptance criteria |
| --- | --- | --- |
| FR-01 P0 | Account, onboarding, preferences, age eligibility, consent | Student can edit profile, role, availability; another account cannot read it. No sensitive data required for basic setup. |
| FR-02 P0 | Career discovery with exploration exercises | Recommend 3 paths with reasons; user may override or defer; no deterministic aptitude labeling. |
| FR-03 P0 | Four-year roadmap templates and versions | Each path has year/semester milestones, skills, prerequisites and planned effort. Updates preserve past evidence. |
| FR-04 P0 | Skill dependency graph and curriculum alignment | Reject cycles, show missing prerequisites; admin maps college subject to stable skills; graph query returns valid sequence. |
| FR-05 P0 | Structured learning academy (languages, DSA, web, CS, math, AI/ML) | Lesson includes objectives, prerequisites, explanation, examples, practice and quiz; 30 reviewed lessons available. |
| FR-06 P1 | Topic-wise video library | Captioned and reviewed videos link to skill and lesson version; license metadata recorded. P0 stretch: 10 videos. |
| FR-07 P0 | Coding visualizer | Step/pause/reset on loop/array example; show current state and correct outputs. Expand to sorting, recursion, trees, graphs P1. |
| FR-08 P0 | Code playground and judge | Run/submit with time/memory limits; visible tests and verdict; hidden cases protected; no secrets or network in sandbox. |
| FR-09 P0 | Assessment and feedback | Independent attempts mapped to skills; record hint usage and retries; provide feedback; repeated same item cannot inflate mastery. |
| FR-10 P0 | Adaptive roadmap engine | On new evidence, choose corrective or next task from graph, explain reason and offer override; no invalid prerequisite sequence. |

<!-- source block 48 -->
FR = functional requirement. Use independently scored evidence for mastery, not lesson clicks or AI-generated confidence alone. Content version changes must preserve historical attempts.

<!-- source block 50 -->
05 / REQUIREMENTS

<!-- source block 51 -->
# AI, mastery, planning and research

<!-- source table block 52 -->
| ID / priority | Requirement | Acceptance criteria |
| --- | --- | --- |
| FR-11 P0 | Persistent text AI mentor | Use student-authorized context and reviewed retrieval; stream response; link sources; refuse to invent evidence; student controls memory/context. |
| FR-12 P1 | Voice-based AI mentor | Explicit microphone permission; stop/revoke controls; accurate English/Hindi/Hinglish tested; spending limit. |
| FR-13 P0 | Student Digital Twin / knowledge tracing | Skill estimate, evidence count, confidence status, timestamp, model version; unknown distinguished from low mastery; recalculation idempotent. |
| FR-14 P0 | Spaced repetition | Schedule review by prior independent outcome and due date; after review update interval; student can reschedule. |
| FR-15 P0 | Weekly performance report | Show verified activity, mastery changes, review adherence, score breakdown and next actions; sparse evidence marked. |
| FR-16 P0 | Time management / timetable | Respect availability, classes, exams, rest; missed tasks replan without exceeding capacity; explain infeasibility and user override. |
| FR-17 P0 | Research discovery & explanation | 10 curated open papers linked to prerequisites; display title/authors/source/license; explanations distinguish evidence and inference; cite sections. |
| FR-18 P0 | Project recommendations and studio | Suggest at least one scoped project per track with prerequisites, rubric, milestones; record evidence only from reviewed artifacts/tests. |
| FR-19 P0 | Career readiness | Show role-specific skill gaps, weights, coverage and confidence; never use as hiring prediction or guarantee. |
| FR-20 P1 | GitHub integration | OAuth with minimum scopes; opt-in repositories, revoke/disconnect; distinguish repository metadata from verified work; no private repo ingestion by default. |

<!-- source block 54 -->
## AI control rules

<!-- source block 55 -->
Mentor cannot change grades/mastery or execute code directly. It may propose a plan change through a validated backend endpoint with confirmation. Retrieved text and student code are untrusted inputs; use scoped tools and output validation.

<!-- source block 57 -->
06 / REQUIREMENTS

<!-- source block 58 -->
# Career ecosystem and operations

<!-- source table block 59 -->
| ID / priority | Requirement | Acceptance criteria |
| --- | --- | --- |
| FR-21 P1 | AI mock interviews (technical and HR) | Rubric-based feedback; transcript deletion; no fabricated company-specific guarantees; show improvement points. |
| FR-22 P1 | Opportunity radar | Curated or permitted APIs; filter deadlines/eligibility by role; show source and last checked; remove expired listings. |
| FR-23 P1 | Resume builder | Generate from approved profile/project evidence; editable draft; no invented claims; export PDF. |
| FR-24 P1 | Peer matching | Opt-in skill/interest/availability matches; report/block; no public contact details by default. |
| FR-25 P0/P2 | University curriculum integration | P0 manual mapping for pilot; P2 configurable institutions, term templates and import validation; preserve versions. |
| FR-26 P1 | Career switching engine | Preview transferable skills, new gaps and time estimate; confirmation required; evidence remains intact. |
| FR-27 P1 | Personal engineering portfolio | Private by default, user-controlled share/revoke, source-linked achievements, export; label self-reported evidence. |
| FR-28 P2 | University dashboard | Tenant-isolated aggregate reporting; suppress small cohorts; clear consent/governance; no hidden student ranking. |
| FR-29 P0 | Admin content and operations | Draft/review/publish/rollback; roles; question/test separation; audit and support workflow; versioned content. |
| FR-30 P1/P2 | Notifications, mobile, subscriptions | P1 opt-in reminders, quiet hours, responsive PWA; P2 native app/payments; cancellation and entitlement tests. |

<!-- source block 61 -->
## Content governance

<!-- source block 62 -->
Use original or appropriately licensed content; record source, license, reviewer and version. Do not copy third-party problem banks or republish full papers without permission. AI video tools require review of commercial terms and human accuracy checks. Pilot users can report errors; reviewers triage and publish fixes.

<!-- source block 64 -->
07 / INTELLIGENCE

<!-- source block 65 -->
# Digital Twin and decision algorithms

<!-- source block 66 -->
## Evidence pipeline

<!-- source block 67 -->
Attempt event → validate and deduplicate → map item to skill(s) → update estimate → check prerequisites → select intervention → schedule → retest with independent item. Maintain immutable event history and versioned projections. Separate observed facts, self-reports and model estimates.

<!-- source block 68 -->
## BKT baseline (per skill)

<!-- source block 69 -->
Use p = current probability of mastery, s = slip, g = guess, t = learning transition. Correct response posterior: p(1−s) / [p(1−s)+(1−p)g]. Incorrect: ps / [ps+(1−p)(1−g)]. Next estimate = posterior + (1−posterior)t. Initialize with conservative documented priors; tune only with sufficient real evidence. Validate calibration on held-out students; multi-skill items require explicit tags and conservative handling.

<!-- source block 70 -->
Proposed thresholds: <0.50 learning support; 0.50–0.79 practice; ≥0.80 candidate mastery only with at least 3 independent attempts across at least 2 items. These are design defaults, not scientifically validated cutoffs. Show “not assessed” when evidence is absent; count/recency communicate uncertainty.

<!-- source block 71 -->
## Recommendation and scheduling

<!-- source block 72 -->
Traverse DAG to identify unmet prerequisites; prioritize due revision, high-impact gaps and role milestones. Constrain plan by user availability and fixed commitments. Use deterministic greedy baseline; introduce OR-Tools CP-SAT after tests. Objective: maximize weighted learning value minus overload and task-switch cost. If infeasible, return fewer tasks and explain why.

<!-- source block 73 -->
## Weekly score and career readiness

<!-- source block 74 -->
Weekly score proposal: 40% independent assessment performance, 25% completion of feasible planned work, 20% due revision adherence, 15% verified project/learning deliverables. Normalize only available dimensions and show coverage; if evidence sparse, report provisional/no score. Career readiness = weighted assessed skill mastery across role requirements, with coverage and gaps shown separately; unknown skills must not be described as mastered. Scores are guidance, not student ability labels.

<!-- source block 75 -->
## Evaluation

<!-- source block 76 -->
Track Brier score/calibration, pre/post independent accuracy, remediation success, override rate, plan feasibility, groundedness and citation validity. Compare to static plan baseline; log model/graph versions. No deep ML training until representative consented data and sufficient validation.

<!-- source block 78 -->
08 / ARCHITECTURE

<!-- source block 79 -->
# Engineering blueprint and data

<!-- source block 80 -->
## Working stack — subject to cost and compatibility checks

<!-- source table block 81 -->
| Layer | Proposed V1 choice |
| --- | --- |
| Client | Next.js / React / TypeScript / Tailwind, shadcn/ui, TanStack Query, React Flow, CodeMirror, KaTeX |
| API & workers | FastAPI / Python, Pydantic, SQLAlchemy, Alembic, HTTPX; SSE for chat; worker for reports and ingestion; Valkey/Celery if needed |
| Storage | PostgreSQL + pgvector (managed Supabase candidate), graph edges in SQL + NetworkX; object storage R2 candidate |
| AI/ML | Gemini provider abstraction, reviewed RAG, embeddings, NumPy/scikit-learn/BKT; OR-Tools; model versions; no custom LLM training |
| Execution | Separate Judge0-compatible isolated runner or browser-side limited Python for pilot; private tests, quotas, no production secrets |
| DevOps | GitHub, Docker/Compose, Actions, staging/production isolation, TLS, cloud credits subject to eligibility; Sentry/structured logs |
| Scale later | Managed AWS services, Redis/Valkey, LangGraph, PyTorch, React Native; introduce only with measured need |

<!-- source block 83 -->
## Logical data model

<!-- source block 84 -->
User 1:N Enrollment/RoleChoice, Availability, Consent, PlanVersion, Attempt, EvidenceEvent, SkillEstimate and Conversation. Skill N:M Skill via PrerequisiteEdge (DAG); Role N:M Skill via RoleRequirement; Lesson N:M Skill; AssessmentItem N:M Skill. Attempt → EvidenceEvent → SkillEstimate; PlanVersion 1:N Task; Paper N:M Skill; Project 1:N Milestone; ContentVersion → ReviewRecord. PortfolioArtifact links evidence; AuditEvent tracks privileged changes. Stable UUIDs, tenant/user ownership, UTC timestamps, model/content versions and soft-delete policy.

<!-- source block 85 -->
## API boundaries

<!-- source block 86 -->
/v1/profile, /roles, /skills, /lessons, /attempts, /runs, /mastery, /plans, /reviews, /reports, /mentor/stream, /papers, /projects, /admin/content. Validate schemas, check ownership server-side, use pagination and idempotency keys on writes. Async jobs return status IDs; failed jobs retry with limits; protect hidden tests and internal scoring logic.

<!-- source block 88 -->
09 / QUALITY

<!-- source block 89 -->
# Security, privacy and reliability

<!-- source table block 90 -->
| NFR | Release target / acceptance |
| --- | --- |
| Security | RBAC and object-level authorization for every protected endpoint; test cross-user ID access, token expiry, rate limits, secret scans, dependency and container scans. No unresolved critical/high-risk exploitable findings. |
| Untrusted code | Separate restricted runner, no outbound network or host credentials, CPU/memory/time/output limits, ephemeral files, non-root isolation, adversarial tests. Disable server execution until independently reviewed. |
| Privacy | Collect minimal data; clear notice and consent; export/deletion workflow; no raw chat or code in telemetry; redact logs. Pilot 18+ unless appropriate minor-consent process is verified. Review applicable Indian privacy law before public launch. |
| AI safety | Approved retrieval sources; prompt-injection testing; no direct data writes by LLM; uncertainty and citations; user controls history; vendor data terms reviewed. ≥90% acceptable sampled answers on reviewed rubric. |
| Performance | Proposed staging target: p95 non-AI API <500 ms with 20 concurrent pilot users; AI first token <5 s typical, graceful timeout; judge bounded queue. Measure, do not claim until tested. |
| Availability & recovery | Pilot target 99% during active testing window; daily database backup or export; test restore; document recovery target RPO 24 h/RTO 4 h. Graceful degradation on provider outage. |
| Accessibility | Responsive 360px+, keyboard navigation, labeled forms, focus states, sufficient contrast, reduced motion, captioned video; target WCAG 2.2 AA, test key journeys. |
| Observability | Structured request IDs, error rates, queue depth, model/token costs, job failure alerts; avoid personal identifiers. Admin usage dashboard with spending thresholds. |
| Content integrity | All published P0 lessons reviewed; tests correct and versioned; source/license metadata required; report and rollback mechanism. |

<!-- source block 92 -->
Production-readiness claims are conditional on tests, legal review and operating capacity. These requirements are targets, not a certification.

<!-- source block 94 -->
10 / DELIVERY

<!-- source block 95 -->
# 90-day execution and approved budget

<!-- source table block 96 -->
| Days | Deliverable / owner | Gate |
| --- | --- | --- |
| 1–10 | All: discovery, UX, graph schema, API contracts, security plan | Validate problem interviews; approve PRD and data model. |
| 11–25 | A frontend/onboarding; B auth/API/db; C graph/diagnostic | Onboard real test account; generate 3 path skeletons. |
| 26–40 | A academy/editor; B assessments/judge; C mastery baseline | Reviewed lessons, safe practice or restricted fallback; event updates. |
| 41–55 | A dashboard/planner; B plan/jobs; C adaptive model | Failed prerequisite changes plan and retest updates evidence. |
| 56–65 | A mentor/research UI; B retrieval/API; C evaluation/grounding | Cited answers, curated papers, role gap reports. |
| 66–75 | All: reports, content, QA, accessibility, load and security | End-to-end P0, restore and privacy tests; start pilot as early as day 60 if safe. |
| 76–85 | All: pilot fixes and assessment | Pilot data, defect resolution, measured results. |
| 86–90 | All: release freeze, demo, documentation | No critical blockers; disclose incomplete work; showcase and continue. |

<!-- source block 98 -->
Suggested owners A/B/C represent frontend, backend/DevOps and AI/ML; assign names together. Four-week evaluation requires safe pilot access by about day 60–62; otherwise report a shorter pilot and continue evaluation after the showcase.

<!-- source table block 99 -->
| Approved 90-day allocation | INR |
| --- | --- |
| Domain registration | 1,000 |
| AI API reserve | 1,500 |
| Cloud and code execution reserve | 1,500 |
| Emergency infrastructure | 1,000 |
| TOTAL (3 developers, ~₹1,667 each) | 5,000 |

<!-- source block 101 -->
Track actuals, set provider quotas and hard limits where available; alerts at 50/80/100% allocation. If credits unavailable or spend exceeds forecast, cap AI and judge traffic, use safe local/internal testing, and prioritize the P0 loop. No automatic spend approval.

<!-- source block 103 -->
11 / RELEASE

<!-- source block 104 -->
# Testing, pilot and open decisions

<!-- source block 105 -->
## Definition of done and go/no-go

<!-- source block 106 -->
Feature has acceptance tests, reviewed code, migrations/rollback, error states, documentation, accessibility checks and owner. CI runs lint/type checks, pytest/Vitest, integration tests and Playwright journeys; verify backup restore and security gates. Test model citations, plan constraints, score reproducibility and duplicate-event handling. Launch only if critical workflows and safety requirements pass; otherwise private restricted pilot.

<!-- source block 107 -->
## Pilot evaluation

<!-- source block 108 -->
Recruit 30–50 consenting students; baseline diagnostic, matched independent post-test, fixed-plan comparison if feasible, weekly use, feedback and cost. Track denominator, dropout and missing data; no causal or placement claims from small uncontrolled samples. Survey 50–100 and interview 15–20 before expanding. Success targets in section 01.

<!-- source table block 109 -->
| Risk / unresolved decision | Mitigation / owner |
| --- | --- |
| Too much scope for 3 people | P0 release gates; postpone P1/P2 without dropping vision. Team lead reviews weekly. |
| Content authoring time | Original curated lessons; reusable skill templates; human technical review; target 30 minimum. |
| AI inaccuracy / spend | Grounded retrieval, evaluated responses, fallback, quotas; AI owner. |
| Unsafe judge | Isolated runner test gate; browser/local controlled fallback; backend owner. |
| Model validity / cold start | Conservative priors; no mastery without independent evidence; calibration; AI owner. |
| Vendor terms, licensing, privacy | Verify cloud commercial use, video/paper rights, age and consent requirements; all owners. |
| Brand and product-market fit | Trademark/domain check; hands-on competitor testing and campus interviews; team lead. |
| Final implementation choices | Confirm model/version, hosting, DB quotas, language coverage, calendar solver and feature owners before freeze. |

<!-- source block 111 -->
## Decision record

<!-- source block 112 -->
Approved by user: name, logo direction, broad product vision, ₹5,000 budget. Proposed by this PRD: P0/P1/P2 scope, metrics, specific priors/thresholds, stack choices and team allocation. Review and sign off before implementation. Companion market report contains public competitor sources and validation plan.
