# Intelligence architecture and system inventory
Authority: [AI/ML draft v1.0](../specifications/original/AI_ML_ARCHITECTURE.md), [reference Python](../specifications/original/intelligence_reference.py), PRD blocks 65–76 and SDD blocks 48–57. Source Python was AST-parsed and statically reviewed, never imported or executed. No trained model, provider call or measured predictive accuracy exists. Task 005.5D implements internal synthetic source-validated evidence and BKT mastery; the generic catalog roadmap is also implemented. See [evidence/mastery architecture](../architecture/evidence-mastery.md) and [actual verification](../engineering/task-005.5D-report.md).

| System | Classification | Data and cold start | Proposed evaluation | Privacy/cost boundary |
|---|---|---|---|---|
| LLM provider adapter / Gemini | LLM-powered; exact model unselected | Authorized context, versioned prompts; reviewed fallback with no history | Groundedness, latency, cost, timeout and cancellation | Verify model/retention terms; quota before call |
| Voice mentor (FR-12, P1) | LLM-powered voice/speech interface; provider unselected | Explicit mic/voice consent and authorized context; text fallback on cold start/outage | Reviewed English/Hindi/Hinglish rubric, stop/revoke, latency and usage limits | Ephemeral credentials, no default raw audio storage, no silent recording |
| RAG / research Q&A | ML-based embeddings + deterministic hybrid retrieval + LLM | Licensed versioned chunks, metadata and explicit dimension; no corpus initially | recall@6, citation precision, human rubric | Filter authorization before retrieval; injection tests |
| Student Digital Twin | Statistical projections + deterministic evidence store | Independent events and skill/model versions; unknown without evidence | Replay, calibration, evidence coverage | Minimal consented profile; no ability labels |
| Bayesian Knowledge Tracing | Statistical; approved synthetic baseline implemented in 005.5D | Per-skill evidence; shared priors illustrative | Brier score, calibration, held-out students | No synthetic training or confidence interval claims |
| Skill dependency graph | Graph-based deterministic | Published reviewed DAG, immutable skill IDs | Cycle rejection, traversal and version tests | No new graph DB required |
| Roadmaps | Graph-based deterministic; generic catalog projection implemented in Task 005.4.5; adaptation planned | Generic engine uses pinned catalog templates/resources only; future adaptation needs evidence/preferences | Generic topology/closure, eight semesters, optional selections, ranking and fingerprints tested; adaptation outcomes pending | Read-only catalog snapshots; no mastery or personalized schedule |
| Career discovery | Deterministic transparent fit | Interests/diagnostic; defer/override allowed | Usefulness and reason accuracy | Avoid aptitude stereotypes |
| Scheduling | Deterministic greedy; CP-SAT optional | Timezone, free slots, commitments, durations; backlog if infeasible | 100% hard-constraint validity in edge cases | Rest/exams preserved; no LLM writes |
| Spaced repetition | Deterministic intervals; FSRS later | Independent fresh outcomes; initial 1 day | Retention and workload | Completion alone gives no mastery |
| Weekly report | Deterministic score | Eligible weekly evidence; withhold sparse score | Score reproduction, comparable periods | Private, no public ranking |
| Career readiness | Deterministic weighted attainment on assessed skills implemented in 005.7D; overall readiness unavailable | Assessed mandatory skills and versioned targets; unknowns excluded and shown through coverage | Coverage and subgroup error when sufficient data | Not hiring prediction |
| Project recommendations | Deterministic filtering/ranking | Skills, available time, reviewed templates | Feasibility and reviewed milestone outcome | Verify artifacts before evidence |
| Career switching | Graph-based transfer + deterministic estimate | Stable skills/new role graph; no reset of evidence | Preservation, expiry/stale-input tests | Preview + confirmation |
| Research discovery/explanation | Deterministic prerequisite ranking + LLM | Licensed open metadata/excerpts; 10 curated papers target | Source fidelity, prerequisite fit | Do not pretend to read paywalled text |
| GitHub evidence | Deterministic opt-in integration | Selected repo metadata; no authorship inference | Revoke, scope and provenance tests | Minimum OAuth scopes, no default private ingest |
| AI interviews | LLM-powered + reviewed rubric | Reviewed role questions and answer; no historical data required | Rubric agreement and transcript deletion | Feedback separated from mastery |
| Resume drafting | Deterministic approved facts + optional LLM | Student-approved provenance; editable | No unsupported accomplishment | Private exports and deletion |
| Peer matching | Deterministic overlap/ranking | Opted-in interests/availability; no matches with sparse pool | Consent/block/report invariants | No sensitive traits/contact disclosure |
| Opportunity ranking | Deterministic freshness/eligibility ranking | Permitted source, expiry, role | Expiry correctness/usefulness | No unauthorized scraping |
| Campus aggregates | Deterministic privacy projection | Consenting cohort; suppress small cells | Suppression/differencing tests | Proposed min 10, no ranking/raw chats |

These 21 inventory rows group systems by responsibility; they are not 21 trained models. Future DKT/IRT, collaborative filtering, CP-SAT and FSRS require data/need/evaluation approval. NumPy, NetworkX, scikit-learn, OR-Tools and ML frameworks mentioned in sources were not installed. No model downloads or external AI APIs were used.

Task 005.1 accounting correction: this table previously claimed 21 rows but contained 20. Voice mentorship, already specified in original PRD FR-12 and AI_ML_ARCHITECTURE.md §5, is now explicit as the missing interface responsibility. This corrects the derived inventory count; it neither adds a requirement nor approves a voice provider or implementation.

RAG design: reviewed 400–800-token chunks with approximately 80 overlap; provenance/version/license/checksum; hybrid full-text/vector candidate retrieval, reciprocal rank fusion, optional rerank top six. These are tuning proposals, not validated settings. pgvector(768) must match chosen embedding output and stored model version. Atomic publish/activation, scoped context, validated citation IDs, stop/cancel, usage reserve/reconciliation and static fallback are release prerequisites. Exact Gemini model, embedding model, free/paid quotas and provider SDK compatibility remain DEC-006.

Task 005.4.5: the [generic engine contract](../architecture/catalog-roadmap.md) and
[implementation report](../engineering/task-005.4.5-report.md) distinguish implemented
catalog milestones from future evidence-dependent adaptation. No new model, training,
provider, enrollment, readiness score or scheduling system is activated.
