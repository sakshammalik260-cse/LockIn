# Identity, privacy and database isolation proposal

Status: **DEC-003/004 pending**. No authentication, private-data storage, role, RLS policy or deletion worker is implemented here. Existing infrastructure roles are not application identities. Relevant requirements: FR-01,11,12,20,24,25,27,28,29,30; NFR-01–04,06,08.

## Identity and authority

Recommended mapping: internal stable UUID plus verified **issuer + subject** uniqueness. Alternative: the source's globally unique auth_subject, acceptable only under an explicit single-issuer namespace invariant and migration plan for future issuers. Recommend the pair because subjects are issuer-scoped, with issuer allowlisting, signature/algorithm/key selection, audience/expiry validation and anti-replay requirements governed by the selected OIDC provider. Never map accounts from unverified email or merge same-email identities automatically. Vendor selection, recovery, token/session revocation and personal-data terms require approval before auth implementation.

ActorContext contains server-derived internal user ID, validated capabilities and explicit institution scope; it is not constructed from request user_id/role fields. deleted_at/soft deletion must deny new access and token refresh, not merely hide UI. Protect role assignments from self-service; require authorized elevation/revocation and independent review for sensitive operations. Authors cannot self-publish; a support administrator is not an unrestricted reader of chats/code. Campus coordinators are scoped to verified memberships, never global admin by virtue of affiliation.

| Resource class | Required authorization |
|---|---|
| Profile, availability, attempts, plan, report, conversation, resume | Verified active actor and same student owner; allowlisted mutable fields |
| Child messages/tasks/artifacts/repositories/shares | Resolve parent owner and validate any second referenced owner; never authorize by child UUID alone |
| Roles, scoring keys, hidden judge cases, accepted evidence | Specific trusted administrator/reviewer/scorer capability and database grants; student actor cannot self-grant or write generated values |
| Curriculum | Student self mapping or explicit institution-scoped management right; source XOR ownership remains |
| Campus aggregate | Scoped institution/cohort permission AND permitted consent/purpose AND approved cell/differencing suppression; no raw joins to chats/code or private individual scores |
| Peer data | Explicit opt-in projection, approved fields and two-party transition rules; exclude blocks both directions; reported subject cannot read report contents by default |
| Public portfolio share | Hashed capability lookup, approved field projection, expiry/revocation checks, no indexing; no generic public student/profile access |
| GitHub callback / billing webhook | Provider-specific state/PKCE or signature/issuer/deduplication boundary; no blanket bearer exemption for internal routes |

Return standardized inaccessible-object responses and sanitize FK/unique failures so another student's object existence is not disclosed. Read, mutation, job polling, export/download and queued worker execution each recheck scope. Consent is purpose/policy-specific, append-only with deterministic event order; a membership, previous model call or checkbox absence is not consent. Recheck current authorization/consent before materialization and external calls, not just enqueue time.

## RLS evaluation

Alternatives: application-only enforcement (simpler, vulnerable to a missed filter); application plus RLS (more policy/pool/worker complexity, stronger defense against many query mistakes); tenant-only RLS (insufficient for private student resources). Recommend application authorization **plus RLS for private/person-linked tables** when the identity/grant/transaction context design is approved, with simple owner policies first. Global public reference tables use reviewed publication projections and grants; do not invent tenant_id on every table. Root source has no RLS, and this proposal must not be treated as an existing protection.

Proposed context: set validated actor/purpose/institution identifiers **transaction-locally** inside an explicit unit of work; missing/invalid context denies access. Pool reuse must not inherit actor state. Policies need both visible-row and new-row conditions; child tables verify scope through constrained owner links or approved denormalized owner columns. Index ownership predicates and test plans before rollout. Runtime is a non-owner, NOBYPASSRLS role; consider FORCE ROW LEVEL SECURITY for owner-operated maintenance paths with explicit review. Superusers/BYPASSRLS and integrity-check behavior require separate tests; RLS does not replace GRANT, secure credentials or SQL-injection prevention.

Custom actor settings are **not cryptographically trusted by PostgreSQL**: a connection allowed arbitrary SQL can change them. RLS limits accidental omitted filters, but does not cure a compromised privileged connection. Limit SQL to parameterized server code, narrow capabilities and separately authenticated worker roles. FK/unique enforcement may reveal existence through errors despite RLS; sanitize responses. Exclude TRUNCATE/DDL and broad SECURITY DEFINER functions from runtime authority. Any necessary definer function requires fixed safe search_path, explicit caller/actor checks and revoked PUBLIC execution.

See [PostgreSQL 17 RLS](https://www.postgresql.org/docs/17/ddl-rowsecurity.html) for default-deny policies, owner/BYPASSRLS limitations and integrity-check caveats; [constraints](https://www.postgresql.org/docs/17/ddl-constraints.html) for owner-composite/FK semantics. No benchmark or policy execution occurred in this task.

## Least-privilege proposal and provisioner conflict

- Keep bootstrap administrator only in explicit local operator tooling; application uses lockin_app and Alembic uses lockin_migrator. Migrator remains non-superuser/no CREATEROLE; create any new login roles via separately approved administrator provisioning, never by an ordinary Alembic revision.
- Recommend replacing blanket migration-owned future-table DML with reviewed per-table/column grants. Ordinary app role may create pending submissions/update allowed preferences; it must not write score, independence, accepted evidence, model activation, role elevation or ledger reconciliation by arbitrary CRUD. Public DTO hiding alone is not grant isolation.
- Proposed scorer/reviewer worker roles receive only the source/key/evidence/outbox permissions needed for **one complete atomic grade/review transaction**. Avoid splitting that transaction across app/scorer pools; ownership and consent are revalidated from persisted source. Each privileged handler has explicit capabilities, limits and audit.
- Existing provision_database() both grants DML on **all current tables** and sets future defaults. A fence migration alone is insufficient: rerunning this tool would reopen permissions. Approve a corresponding idempotent per-table provisioning/grant-policy change and stronger allowlisted/unlisted-table tests before the first domain migration. This is a future change, not performed here.
- Keep runtime migration-history denial, private scorer tables, PUBLIC revocation and no inherited migration-role membership. Do not restore broad insecure defaults on downgrade. Review privileges after upgrade, provisioning rerun and rollback.

## Consent, deletion, exports and audit

Approve a retention/deletion matrix for every table and object/vendor store; per-table proposals are in the ownership registry. Source values (code blobs 30 days unless saved, temporary uploads 24h, logs 30 days, backups 7–30 days, mentor history until deleted) remain **unapproved proposals**, not legal conclusions or universal row TTLs. Define erasure completion SLA, backup expiry, lawful minimal retention, export scope, incident/support access and a minor-consent process before private launch. Adult confirmation alone is not a complete privacy design.

Proposed erasure flow: authenticate request and record durable state; revoke sessions/tokens/shares and stop new processing; cancel/reassign in-flight jobs; remove external objects/provider tokens and derived retrieval/projections; redact retained audit/accounting metadata; remove dependent rows in reviewed order; hard-delete/pseudonymize identity according to approved retention; confirm completion only when policy obligations and backup schedule are recorded. If vendor work fails, retain minimal inaccessible retry state, not a false success. Do not CASCADE-delete the very job that must finish revocation. Source ON DELETE NO ACTION chains must be handled explicitly; SET NULL does not sanitize JSON, transcripts or source URLs.

Audit role changes, sensitive reads, review/publish decisions and erasure transitions with request/capability/version references. Do not log raw prompts, answers, code, bearer tokens, subject identifiers or arbitrary exception data. Aggregate campus access needs small-cell/differencing review; minimum ten is a source proposal, not approval. No private data implementation proceeds before the applicable decisions are signed off.

## Task 005.3B persistence status

The developer approved only four private identity tables and synthetic primitives.
RLS has no policies and runtime has no grants; authenticated actor authorization,
provider choice, sessions, consent and retention remain pending. The initial
provisioner conflict described above was resolved by Task 005.2 and remains fenced.
See [deviations](../../engineering/identity-source-deviations.md) and
[report](../../engineering/task-005.3B-report.md). These updates do not approve the
broader identity/privacy proposals in this historical planning document.
