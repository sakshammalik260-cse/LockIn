# Security and student-data architecture
Source requirements: NFR-01–NFR-04; FR-01,08,09,11,12,20,24,27,28,29. This is a review specification, not a claim of production controls or legal advice.

Existing: validated/masked configuration, restricted application and migration roles, SQL parameter hiding, request-scoped sessions, bounded transport pools, explicit CORS, sanitized readiness, immutable CI action pins and secret gates. No product auth, object ownership, RLS, sandbox, encrypted object storage, retention worker or production monitoring is implemented.

Before private data: select managed OIDC; validate issuer/audience/signature/expiry; map external subject internally; implement role and object checks on every read/write/job/download. UUID knowledge never confers access. Student bundles exclude answer keys and hidden judge cases. Authors cannot self-publish. Campus reports require scoped membership, consent and small-cell/differencing protection (minimum 10 is an unapproved proposal).

Keep reviewer/scorer/worker permissions explicit: current migration-role default grants give lockin_app DML on future tables and conflict with private scoring/evidence separation. Review per-table revokes/grants before any domain table. RLS/composite owner FKs are defense proposals; an application role without policies is not tenant isolation.

Code runner: non-root, ephemeral filesystem, deny network, hard CPU/memory/time/output/source limits, no host/app secrets, authenticated result binding and cancellation/abuse tests. Disable execution until independently reviewed. Never evaluate reference source or student code in the API process.

AI: consent checked at request time; minimum authorized context; access-filter retrieval before ranking; untrusted chunks/code/papers; read-only tools, validated citations, no model mutation authority. Reserve/reconcile budgets, bound retries/time/tokens, degrade to reviewed lessons/search. Provider privacy/model/price terms remain unverified; no real student input before review. Voice explicit opt-in, revoke/stop and no stored raw audio by default.

Lifecycle proposal: source code 30 days unless saved, temporary uploads 24h, logs 30 days, mentor history until deletion, backups 7–30 days. These values are DATABASE.md proposals, not approved retention. Resolve deletion SLA and legal obligations before pilot; revoke tokens, delete vendor objects, purge projections, redact audit metadata and verify backup expiry. Never log raw prompts/code/credentials. Source documents contain document-author metadata and synthetic examples; originals remain local review artifacts pending dissemination review.

Threat gates: expired/forged JWT, cross-user/tenant IDs, confused deputy artifact evidence, hidden-test leakage, stale confirmation/replay, idempotency races, prompt injection, malicious uploads/URLs, revoked share links, OAuth state/PKCE and webhook signature/replay. Each needs positive/negative integration evidence. No student data or privacy certification is introduced by Task 004.
