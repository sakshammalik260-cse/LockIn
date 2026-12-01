# Specification reconciliation and implementation risks
Snapshot: 1 December 2026. Sources are draft v1.0 from 26 November; table/API counts agree with the actual parsed files. This review creates no domain behavior.

| Finding | Evidence | Impact / action |
|---|---|---|
| Source approval boundary | PRD block 112 and SDD block 6 label choices proposed | DEC-001; broad vision/budget does not approve thresholds/providers/dependencies |
| Internal project phase conflict | PRD block 38 lists projects under P1 pages; FR-18 explicitly requires project studio in P0 | DEC-001/008; approve the minimal P0 project flow before committing screen delivery |
| Design conflict | PRD block 19 vs design system §1–3 and user approval | DEC-002; approved dual-theme direction governs; compact logo unresolved |
| Data authority mismatch | schema comments label evidence_events learning; SDD assigns intelligence log | DEC-004; define sole writer and owning module |
| Private data permissions | source private keys/cases; current provisioner future runtime DML | DEC-003/004; per-table grants before domain migration |
| Cross-owner references | plan/enrollment, portfolio/evidence/artifact, run/attempt, revision/event | DEC-004; source FKs ensure existence, not matching owners |
| Evidence constraints | polymorphic source_id, nullable stable item, missing full version provenance | DEC-004; freeze eligible evidence contract, replay and immutability |
| API incomplete for UI | page-spec contract gaps and API-guide object extension points | DEC-005; no implementation by inventing routes/DTOs |
| Contract validation vs implementation | OpenAPI validator/model/ref/path validation passes; runtime absent | DEC-005; freeze per-kind schemas and example/runtime conformance before implementation |
| Model and storage compatibility | vector(768), unselected embedding/Gemini | DEC-006; verify output dimensions, terms, retention and price before ingestion |
| Model validity | illustrative priors, sparse evidence, no trained/calibrated models | DEC-006; unknown/null and evaluation, no accuracy claims |
| Code execution | source fallback proposal vs public arbitrary-code gate | DEC-007; public runs disabled until independent security review |
| Operational targets unimplemented | RPO/RTO/backup/availability and staging in PRD | DEC-009; restore proof and service runbooks before release |
| Schedule risk | 30 lessons, 60 assessments, 10 papers + all P0 paths for 3 people | DEC-008; content/governance/security dominate; P1/P2 timing at risk |
| Four-week pilot timing | PRD block 98 | Safe pilot by day 60–62 or evaluation extends beyond day 90 |
| Archive vs prototype | copied prototype identical; CSS tokens/data-theme differ from body.dark prototype | DEC-010; do not blindly copy CSS or treat sample scores as evidence |
| Missing assets | no DOT/vector master or supplied licensed font files | DEC-002/010; preserve source diagrams/fallbacks, obtain assets separately |
| Historical research | report states vendor-advertised features and limited page access | No current market/price/novelty claims; hands-on validation pending |

## Static content and dependency inspection
Original SQL/Python/HTML/SVG are reference-only. SQL has BEGIN/DDL/REVOKE/COMMIT and no app role grant policy; never execute it. Python contains pure illustrative functions and a __main__ assertion block; AST read only, no production input validation/evidence persistence.

Prototype/gallery contain executable JavaScript, inline handlers, DOM HTML rendering and localStorage demo state. They were inspected as text, not run; these patterns are not a safe production rendering strategy. No remote scripts/models/fonts were installed or loaded. HTML/source links and DOCX hyperlink relationships are inventoried by static validation; external URLs are not fetched. SVG includes an external W3C DTD declaration; it was not resolved. CSS Tailwind import is a proposal, not a compiled artifact. Suggested SDK/frameworks/providers remain unauthorized dependencies until reviewed against existing stack/locks.

Sources contain generic illustrative UUIDs, placeholder API host, synthetic UI identity and document-author metadata; do not confuse them with real student evidence. Secret scans must include decompressed DOCX/archive text in addition to Git candidates. No raw sensitive values should be included in reports. Pattern/entropy scans are limited and do not prove absence of all sensitive data. No legal compliance determination is made; applicable privacy/vendor/license review remains pre-pilot work.

## Cost and feasibility
Original allocation: ₹1,000 domain, ₹1,500 AI, ₹1,500 cloud/judge, ₹1,000 emergency = ₹5,000. No current vendor prices, free credits or paid services were verified/introduced. Maintain ledger and alerts at 50/80/100%, hard quotas, static fallback and disabled judge on exhausted capacity. Billing/subscriptions stay P2 and do not authorize checkout provisioning. Roadmap estimates preserve the complete vision without committing all features to 90 days.
