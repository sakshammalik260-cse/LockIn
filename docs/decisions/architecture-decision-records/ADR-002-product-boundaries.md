# ADR-002: Product modules, background work and sandbox
Status: source-proposed; not approved or implemented.

SDD proposes logical modules, PostgreSQL jobs/outbox, isolated runner, managed OIDC, private storage and backend AI adapter. Alternatives: retain simple in-process deterministic work where bounded; adopt a queue only with measured need; keep server execution disabled until sandbox review. No microservices or new frameworks are required by import.

Pending: DEC-003–009, evidence ownership, per-table grants, provider contracts, code isolation and deployment budget. Consequence if later approved: explicit service boundaries, atomic evidence/outbox, network calls outside transactions, independent job units of work and authenticated scorer results. Current broad runtime DML is unsuitable for private scoring tables without revision. No table/worker/API is created here.
