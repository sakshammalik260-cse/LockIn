# Proposed dependency graph and interfaces

Status: **pending approval**. Arrows mean **consumer service → provider service/read contract**. This graph excludes database FK relationships and event subscriptions; confusing those graphs would create false cycles. Machine authority: [domain-map.json](domain-map.json). All nodes also use existing platform/session/configuration and immutable shared contracts.

```mermaid
flowchart TD
  campus --> identity
  campus --> catalog
  learning --> identity
  learning --> catalog
  coding --> identity
  coding --> catalog
  coding --> learning
  intelligence --> identity
  intelligence --> catalog
  integrations --> identity
  career --> identity
  career --> catalog
  career --> intelligence
  planning --> identity
  planning --> catalog
  planning --> career
  planning --> intelligence
  projects --> identity
  projects --> catalog
  projects --> intelligence
  projects --> integrations
  retrieval --> identity
  retrieval --> catalog
  mentor --> identity
  mentor --> retrieval
  mentor --> intelligence
  mentor --> planning
  community --> identity
  operations[operations: dispatcher, audit, quota ports]
  workflows[application workflows] --> learning
  workflows --> catalog
  workflows --> coding
  workflows --> intelligence
  workflows --> projects
  workflows --> career
  workflows --> planning
  workflows --> campus
  workflows --> operations
```

Root domains `identity`, `catalog` and `operations` do not import dependent domain implementations. Operations workers dispatch through handlers registered in composition, not reverse imports into every feature. Audit/outbox writes can use a shared typed port supplied by a workflow; this does not add identity→operations→identity coupling. Schema FKs to users do not require ORM/service imports. No reverse `career → planning` edge is allowed: switching is an application workflow over both. No intelligence→learning/projects dependency is allowed: source validation is delegated to owner contracts by the workflow before evidence admission.

| Provider | Proposed interface and invariants |
|---|---|
| identity | ActorContext/account-status and consent snapshots from verified identity; clients never provide trusted role/user claims |
| catalog | PublishedContentVersion, SkillGraphSnapshot, RoleRequirements; explicit version, licensing/publication filter, no private scoring payload |
| learning | PersistedAssessmentResult/verified source read with user/item/content/rubric/assistance; grade fields server-only |
| coding | Authenticated RunResult bound to run/attempt/test/source version and terminal transition; sanitized public DTO |
| intelligence | Internal AdmitEvidence command plus MasterySnapshot/RevisionDue/ReadinessProjection; no public score mutation endpoint |
| career | ActiveEnrollment snapshot and locked enrollment/switch commands; no planner imports |
| planning | CandidatePlan and ConfirmPlan(expected_active_id,input_hash,revision); no unconfirmed state mutation |
| projects | Owned ArtifactSubmission/immutable ReviewedArtifact proof and ApprovedPortfolioFacts; public sharing projection separate |
| integrations | AuthorizedSelectedRepository metadata with opt-in/revoke/freshness provenance, not authorship proof |
| retrieval | LicensedAuthorizedChunks scoped to published version/actor; explicit embedding identity/dimension |
| operations | AppendAudit/AppendOutbox/ClaimJob/ReserveUsage ports with typed minimal data; no arbitrary SQL or callable names from clients |

## Transactions versus runtime calls

1. Assessment workflow validates actor/content/attempt via owners, then the restricted grader unit of work locks the source, grades, admits evidence through intelligence and appends outbox atomically. Only deterministic bounded grading occurs inside this transaction; no AI/network/judge work.
2. Separate database-role connections cannot share one PostgreSQL transaction. Therefore a proposed worker/scorer role must own the **entire grading/review transaction**, with explicit minimal source/evidence/outbox grants. Do not commit an app-role result and then promise an atomic second scorer connection. Async acceptance/polling semantics need DEC-005 approval. Definer functions are an alternative requiring separate threat review, not the recommended initial shortcut.
3. Mastery projections can update later via replayable idempotent jobs. A pending projection is shown as stale/pending, not fabricated synchronous mastery.
4. Career-switch confirmation compares owner/expiry/input hash/current enrollment and plan under one unit of work. Its workflow orders stable user/enrollment/plan locks consistently; role service never calls planner back.
5. Erasure orchestrates revoke/cancel/purge/vendor work across stores with durable retries; it is not a single distributed transaction or blind account CASCADE.

Implementation tests should reject forbidden domain imports and cycles as modules arrive. The present graph was statically checked; no empty module tree was created merely to satisfy the diagram.

Task 005.4.4 implements only the internal content_governance workflow composition across catalog review/state, learning key metadata and coding case metadata. These consumer edges preserve existing table ownership and add no reverse catalog import. See [report](../../engineering/task-005.4.4-report.md).
