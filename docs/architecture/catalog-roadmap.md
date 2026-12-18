# Generic catalog roadmap engine

Task 005.4.5 implements FR-03/04 and the template portion of FR-19, following
[checkpoint section 6](../engineering/task-005.4.1-checkpoint.md). This is a generic
career milestone projection. Student readiness, mastery, adaptive plans,
calendar schedules and public endpoints remain outside this engine. Task 005.5B adds
[owned enrollment/activity composition](student-learning.md) with retained semantic
inputs; it grants no mastery or current consumption authority.

## Ownership and interfaces

Catalog owns frozen contracts in `catalog/roadmap_contracts.py` and pure construction
in `catalog/roadmap.py`. The core accepts no Session, request, provider or student
state. It reuses catalog Requirement, RoleSnapshot, TaughtSkill, ValidationIssue,
bounded graph topology and role validation. Application composition lives in
`application/workflows/catalog_roadmap.py`; catalog has no reverse dependency on it.

Pure interfaces: `build_roadmap`, `validate_roadmap`, `resolve_required_skills`,
`resolve_optional_skills`, `order_roadmap_skills`, `match_learning_resources`,
`calculate_roadmap_effort` and `input_fingerprint`. Build validates the complete
template and resource snapshots before construction. Other pure helpers consume
validated contracts. Database ports are `load_roadmap_inputs` and
`generate_catalog_roadmap`. The loader validates role structure/selections before
fetching candidates. It never discovers a newer role or substitutes version IDs.

Inputs contain the exact role/graph snapshot, all explicit requirement targets,
weights, semesters, minutes and mandatory flags, selected optional IDs, resource
snapshots, algorithm/ranking versions, mode and injected license allowlist.
Frozen records contain tuples and frozen catalog records; mutable collection inputs
are rejected at validation. Resource snapshots are trusted catalog projections:
provenance/reference flags attest to database checks, rather than client authority.
No public API accepts these attestations.

## Dependencies and optional semantics

Iterative reverse traversal resolves prerequisite closure, with set deduplication.
Existing UUID-priority Kahn topology rejects duplicate/self edges, cycles and graph
overflow. Role validation rejects missing explicit prerequisite requirements,
optional prerequisites of mandatory rows and later-semester prerequisites. Every
requirement, including an unselected optional branch, must form a valid template.
Isolated registered skills are valid; edge membership does not establish existence.

Default inclusion is mandatory closure. Explicit optional selections add their
closure minus the mandatory set. Original classification is preserved; selecting a
dependent does not promote its elective prerequisites. The mandatory weight sum
excludes electives and is only a future readiness denominator, never a student score.
No targets, effort or prerequisites are invented. Requirements sort by approved
semester then topological rank. All eight semester buckets are returned, including
empty buckets; there is no silent rescheduling.

## Resource eligibility and ranking

All eight existing kinds use their content-to-skill weights. Eligibility precedes
ranking: published candidate, published exact pinned graph, matching approved
fingerprints, independent active reviewer/admin, valid public payload/objectives,
existing prerequisite IDs, allowed content/asset licenses and eligible transitive
version-pinned references. Immutable published material and its private assessment
requirements were validated by the existing governance publication workflow; the
reader rechecks its material fingerprint without loading private assessments.
Reference kinds, metadata, provenance, graph and license eligibility are rechecked
in batches. Existing governance permits eligible retired **linked references**;
retired resources are excluded from current top-level candidates.

Graph compatibility deliberately means exact graph UUID equality, including linked
material. Equal edge sets do not establish compatibility between different versions.
Resource prerequisites remain visible gates; matching never asserts that a student
has met them. Valid isolated prerequisite IDs are checked against stable skills by
the database loader, without inventing graph membership.

`mapping-weight-1` orders mapping weight descending, declared prerequisite count
ascending, then exact content version UUID ascending. There are no kind preferences,
personalization, mastery filters or effectiveness scores. These lexicographic
criteria are an explicit versioned engineering baseline awaiting educational
evaluation. Return every eligible candidate within the bound; do not select a hidden
top-N. Resource duration is reported separately from declared skill learning effort.

## Read consistency and limits

Call with a clean explicit caller-owned transaction configured through SQLAlchemy
`isolation_level="REPEATABLE READ", postgresql_readonly=True`. The loader verifies
both server settings, uses a savepoint and restores the inherited statement timeout
after applying at most three seconds (preserving a tighter timeout). It neither
commits nor acquires row locks. Read-only database enforcement and snapshot isolation
prevent incidental writes and mixed lifecycle views. Existing runtime denial remains;
the internal port does not grant runtime access to catalog or private provenance.

Bounds: existing 5,000 graph vertices, 25,000 edges, 256 requirements/roots;
512 candidate versions and 512 total versions including transitive linked material;
256 skill mappings, 64 assets and the existing 256 KiB body cap per version.
Each candidate retains governance's maximum 64 other linked versions. Preliminary
discovery includes matching published versions for the **whole** role template, so
an unselected optional branch or incompatible candidate can cause an explicit
catalog-limit failure. It cannot cause silent truncation or altered ranking.

Queries fetch limit+1 identities before material. A recursive UNION CTE resolves
linked versions with deduplication and a sentinel. Maps/assets are batch queries
with aggregate and per-version checks. There are 14 client statements for nonempty
candidate sets (including settings/savepoint control), independent of candidate/skill
counts, and no per-skill/resource query loop. Database fingerprint evaluation does
bounded work per version internally. The three-second SQL limit also bounds recursive
database work. Maximum bodies alone can occupy about 128 MiB before projection;
this is a defensive input bound, not a production sizing guarantee. Larger catalogs
need a separately reviewed streaming/pagination design, rather than cap increases.

## Output, effort and determinism

Roadmap schema 1 / `catalog-roadmap-1` returns role/version/graph IDs, mode/current
selectability, explicit optional IDs, ordered skills, dependency edges, eight immutable
semester milestones, exact version references, effort/coverage and diagnostics.
All counts/minute sums are integers; shared skills and resource-version coverage are
deduplicated. Coverage counts skills with eligible catalog resources, not completion,
learning quality or learner readiness. No workload threshold or completion forecast
is introduced. The output contains no body, answers, hidden cases, author/reviewer
identity, review notes or storage keys.

SHA-256 fingerprints canonical compact JSON encoded as UTF-8 with sorted object keys,
ASCII escapes and no insignificant whitespace. UUIDs use canonical lowercase strings.
Finite bounded Decimals use fixed six-place strings, never floats or exponent notation.
Ranking copies Decimal signs without caller-context rounding; mandatory weight summation
uses a fixed local precision above the maximum exact sum bound.
Requirements/maps sort by skill UUID, edges by UUID pair, resource snapshots by version
UUID, optional/prerequisite IDs and license collections lexically. The entire graph,
template (including unselected optional rows), candidates (including ineligible rows),
effective states, policy and algorithm/ranking versions are included. Role label text,
wall-clock lifecycle timestamps and revision counters do not affect semantic output
and are excluded. Construction introduces no random IDs or timestamps.

Historical mode accepts immutable supplied snapshots, including retired role/graph/
resource versions. Retired resources have `currently_eligible=False`; no lifecycle
write occurs. The database loader requires explicit historical resource-version pins
(an empty tuple explicitly chooses none). It never guesses an earlier candidate set.
It revalidates **current** provenance/license metadata, not eligibility at an old date.
Persistence has no as-of publication/reviewer/license/candidate-set history, so pins
alone cannot reconstruct an earlier resource selection/fingerprint. Exact replay
requires retaining the complete original RoadmapInputs and algorithm implementation.

## Complexity

Let V/E be graph vertices/edges, R requirements, C candidates, M taught mappings and
L linked versions. Existing template validation is worst-case O(R(V+E)); topology
is O(E+V log V); each closure is O(V+E). Matching is O(M + sum(k log k)) for per-skill
candidate counts k. Canonical sorting adds O(E log E + R log R + C log C + M log R).
Pure memory is O(V+E+R+C+M), including worst-case output references. Batched catalog
projection is bounded by L<=512; validating each candidate's reference closure is
O(C(L+reference edges)). Existing graph/role cooperative time budgets remain in place.
No recursive Python traversal, graph package or other dependency is introduced.

Actual tests, measurements, file inventory and remaining limits are in the
[implementation report](../engineering/task-005.4.5-report.md).
