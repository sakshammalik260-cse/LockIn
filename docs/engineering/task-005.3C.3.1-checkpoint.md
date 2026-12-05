# Task 005.3C.3.1 — minimatch security checkpoint

5 December 2026, Asia/Calcutta. **Read-only investigation; remediation awaits developer approval.**
Requirements: NFR-01/03/06. Only this checkpoint is created. No application,
authorization, dependency, migration, original specification or Git history change
is authorized or performed.

## 1. Finding and recommendation

**Verified:** the exact frontend audit step fails with one low-severity
minimatch advisory. The affected locked version is 11.0.9, reached only through
the frontend's development lint tooling. A patched 11.0.10 release satisfies the
existing immediate parent's `^11.0.1` constraint. Recommend a targeted transitive
**pnpm-lock.yaml-only** update from 11.0.9 to 11.0.10, preserving minimatch 3.1.5,
all direct dependencies, manifests and authorization files. No override or parent
upgrade is currently justified.

**Not yet verified:** the actual resolver diff, patched-package behavior and
post-remediation repository gates. No update, install, audit fix, temporary
dependency installation or lockfile simulation was executed during this investigation.

## 2. Starting Git state and preservation inventory

Read [AGENTS.md](../../AGENTS.md) and the
[Task 005.3C.3 report](task-005.3C.3-report.md).
Branch: `feature/authorization-foundation`.
HEAD: `2e56e6f37afb0abed50acbad35fdc4ec91a0f609`.
The index has no staged changes. The preceding authorization implementation is
still uncommitted; its existing changes must be preserved.

Exact initial `git status --short`:

```text
 M docs/README.md
 M docs/architecture/security-architecture.md
 M docs/decisions/decision-register.md
 M docs/engineering/ci-cd.md
 M docs/engineering/database-access.md
 M docs/engineering/task-005-breakdown.md
 M docs/specifications/TRACEABILITY.csv
 M scripts/integration.py
 M tests/engineering/test_consent_foundation.py
?? apps/api/src/lockin_api/authorization/
?? apps/api/tests/test_authorization.py
?? apps/api/tests/test_authorization_integration.py
?? docs/architecture/authorization-foundation.md
?? docs/engineering/task-005.3C.3-report.md
```

All 16 files listed in that report were read and hashed as raw bytes before
investigation. These hashes include implementation, tests, gate inventory and
derived documentation, rather than only the three authorization source files.

| Existing authorization slice file | Initial SHA-256 |
| --- | --- |
| apps/api/src/lockin_api/authorization/__init__.py | `538cd17f32e1af5b798a2274753461c795d705255b66de82ca4cbafd01cff5ee` |
| apps/api/src/lockin_api/authorization/service.py | `24be6a22ff52f1bb2e4cd6cffb6c56f5b95e351bb8ecb974dae2abefee094458` |
| apps/api/src/lockin_api/authorization/context.py | `70d6a13a4616c30dfe523cedc14c8d50877912a90b18fd52a82c8360f2592257` |
| apps/api/tests/test_authorization.py | `b995868feaea6a70de03964c9ec9b43878af539ed7a0cc2949aab5542b295230` |
| apps/api/tests/test_authorization_integration.py | `e38176324d231a491270b03838a7c9a7415697fc4971020f9583b568081541ea` |
| tests/engineering/test_consent_foundation.py | `4fbfe3d4d53aa34395cccf0db0e45e5a69ca5d29c71e61cdb22b83c7ed7dbc7f` |
| scripts/integration.py | `3f620719b14b973e4a2597fcaefbdd47668798f334f61048bf4260f37fa97194` |
| docs/README.md | `02a55abde18bd3eead43da87a86444c30d64145bd42a30583a47ac9545c3dd75` |
| docs/architecture/authorization-foundation.md | `14811e9eeb5c74061769674ec7bb3cce4f7bafdef0042d31d0f7334c8cb77487` |
| docs/architecture/security-architecture.md | `f20f251f88ea0dd184cbb2857ee4f334a9ec8eba093d11ddfd42b4fe2f8eda8e` |
| docs/decisions/decision-register.md | `50cd2deae4e34f77c8cf7eba4a41038107bd6c177bb766909e50d0c196c5819e` |
| docs/engineering/database-access.md | `cb54c60c2744ea7b0e1d9a5e0832da5704f3b2cd500be52875bc4d6141b62f36` |
| docs/engineering/ci-cd.md | `e0501da88c20aa71630492ae4a0126b628a11f2d5cb8efd33f4d2ae53edb36d9` |
| docs/engineering/task-005-breakdown.md | `2269d3c8aa3a6b2cfbcdd43c3a8e1a0b58f6425e6ca23120c56784c1ce432324` |
| docs/specifications/TRACEABILITY.csv | `db2a4d0b819db860f453d586ab532ba57631beaa25866edc6b9fcba1eb02b995` |
| docs/engineering/task-005.3C.3-report.md | `0d31526db8e0e224152f99cfdd0302735058efa68f5f97643836e1f7061963da` |

Dependency/configuration preservation baselines:

| File | Initial SHA-256 |
| --- | --- |
| pnpm-lock.yaml | `fc876e52c0dc998f06bad7d83639f6d57315e89a6413b63c1c0d51bb1aa3385e` |
| package.json | `a38e3ea1ea61c2b4fcef94760ad9728ad1e8121b9ab555570c0c30b24ec89287` |
| apps/web/package.json | `e94fc5fb7e0f8b0a42c0aca3ea25659c31f9456ae7d01a2bc931773e1f0e0a39` |
| pnpm-workspace.yaml | `8aea342248a0d0a2c3a03f11e4a39e93af4c1db6fccaed23743d2e983713433a` |

A broader baseline covered all 224 existing versionable files returned by
`git ls-files --cached --others --exclude-standard`, including migrations and all
original specifications. Final byte comparison must preserve every baseline file;
the sole intended added versionable path is this checkpoint. Ignored credentials,
environments, caches and generated output are not inventory inputs.

## 3. Exact reproduced audit failure

Repository `check:web` ends with `pnpm audit`; Frontend CI likewise runs
`pnpm audit` with no severity suppression. On this Windows computer the global
pnpm shim points to missing Corepack files. The existing pinned installation was
selected through **process-only** PATH, as in the preceding task:

```powershell
$env:PATH="$env:APPDATA\npm;$env:PATH"
pnpm.cmd audit
```

This invokes pnpm 10.34.9 on Node 26.13.0 from the repository root.
The audit command returned **exit 1**. Reported stdout:

```text
┌─────────────────────┬────────────────────────────────────────────────────────┐
│ low                 │ minimatch: Proto Key Bypasses Cache-Key Weighting in   │
│                     │ minimatch's Shared Matcher Cache                       │
├─────────────────────┼────────────────────────────────────────────────────────┤
│ Package             │ minimatch                                              │
├─────────────────────┼────────────────────────────────────────────────────────┤
│ Vulnerable versions │ >=11.0.6 <=11.0.9                                      │
├─────────────────────┼────────────────────────────────────────────────────────┤
│ Patched versions    │ >=11.0.10                                              │
├─────────────────────┼────────────────────────────────────────────────────────┤
│ Paths               │ apps__web>eslint-config-next>eslint-plugin-            │
│                     │ import>@typescript-eslint/parser>@typescript-eslint/   │
│                     │ typescript-estree>minimatch                            │
├─────────────────────┼────────────────────────────────────────────────────────┤
│ More info           │ https://github.com/advisories/GHSA-3924-r96c-gp9w      │
└─────────────────────┴────────────────────────────────────────────────────────┘
1 vulnerabilities found
Severity: 1 low
```

The earlier 212 unit/engineering and 60 PostgreSQL passes are historical evidence
from Task 005.3C.3; they were not rerun for this read-only checkpoint. Frontend lint,
type generation and build were also not rerun: the failing audit step itself was
reproduced directly, without generating new application build output.

## 4. Advisory and mechanism

| Field | Verified value |
| --- | --- |
| GitHub identifier | GHSA-3924-r96c-gp9w |
| CVE | CVE-2026-141514 |
| Registry advisory numeric ID | 1251593 |
| Severity / CVSS | Low; 3.7; CVSS:3.1/AV:N/AC:H/PR:N/UI:N/S:U/C:N/I:L/A:N |
| Weakness | CWE-1321 |
| Affected versions | >=11.0.6 <=11.0.9 |
| First patched version | 11.0.10; registry recommendation >=11.0.10 |

Identifiers, ranges and severity agree between registry JSON and the
[reviewed GitHub advisory](https://github.com/advisories/GHSA-3924-r96c-gp9w).

The affected implementation gives an options object's own `__proto__` key no
cache-key weight, yet copies it through assignment to a plain object. Crafted
options can therefore alter the cached matcher's inherited options, including
case sensitivity, while occupying an ordinary caller's cache slot. An unrelated
later caller using the same pattern/options key may get an incorrect match result.
The [upstream fix](https://github.com/isaacs/minimatch/commit/1c11986) copies into a
null-prototype object and normalizes how omitted options are keyed. This is a
shared matcher-cache integrity issue; it does not establish global
Object.prototype pollution, code execution or student-data disclosure.

**Controlled local probe:** a standalone Node process loaded the already-installed
11.0.9 package, used synthetic pattern strings and JSON-created options, and made
no filesystem writes or external calls. With a fresh pattern, crafted options
produced true, and a later ordinary case-sensitive call incorrectly remained true.
An untouched control pattern remained false; Object.prototype was unmodified.
A second probe using a `dot:true` cache key also reproduced the mismatch.

The first probe populated the ordinary cache entry before attempting injection:
all comparisons then stayed false, and its expected-reproduction assertion exited
1. Repeating with a cold pattern reproduced the issue and exited 0. This supports
the narrower precondition that the attacker must populate a suitable cache entry,
rather than demonstrating that every warm entry is overwriteable. No LockIn
exploit or patched-version execution is claimed.

## 5. Every locked minimatch version and consumer

Lockfile package records are at lines 1701/1705; snapshots at 3799/3804.
The sole 11.x dependency edge is typescript-estree's snapshot at line 2724.

| Locked version | Advisory applicability | Immediate lockfile consumers |
| --- | --- | --- |
| 11.0.9 | Affected | @typescript-eslint/typescript-estree@8.74.0 |
| 3.1.5 | Outside this advisory's affected range | @eslint/config-array@0.21.2; @eslint/eslintrc@3.3.7; eslint@9.39.5; eslint-plugin-import@2.32.0; eslint-plugin-jsx-a11y@6.10.2; eslint-plugin-react@7.37.5 |

No other minimatch versions were found in either package records or snapshots.
Do not replace the 3.x consumers with 11.x: their major-version contracts differ.

Executed:

```text
pnpm.cmd why minimatch --recursive --depth 20
pnpm.cmd why minimatch --recursive --prod --depth 20
```

The first returned both versions and their reverse dependency graph. The second
returned no minimatch dependency paths. Lockfile snapshots were independently
parsed using the already-installed js-yaml package, without adding a dependency.
Peer-context suffixes were retained for traversal and removed only from display.
The only frontend importer root reaching 11.0.9 is the
`eslint-config-next@16.4.6` **devDependency**.

All 11 cycle-free lockfile routes from that importer root to the affected package
are listed below. Resolved peer edges count as edges here; resolver/import/module
peer cycles do not create extra independent vulnerable versions.

```text
1. web (devDependency) -> eslint-config-next@16.4.6 -> eslint-import-resolver-typescript@3.10.1 -> eslint-plugin-import@2.32.0 -> eslint-module-utils@2.14.0 -> @typescript-eslint/parser@8.74.0 -> @typescript-eslint/typescript-estree@8.74.0 -> minimatch@11.0.9
2. web (devDependency) -> eslint-config-next@16.4.6 -> eslint-import-resolver-typescript@3.10.1 -> eslint-plugin-import@2.32.0 -> @typescript-eslint/parser@8.74.0 -> @typescript-eslint/typescript-estree@8.74.0 -> minimatch@11.0.9
3. web (devDependency) -> eslint-config-next@16.4.6 -> eslint-plugin-import@2.32.0 -> eslint-module-utils@2.14.0 -> @typescript-eslint/parser@8.74.0 -> @typescript-eslint/typescript-estree@8.74.0 -> minimatch@11.0.9
4. web (devDependency) -> eslint-config-next@16.4.6 -> eslint-plugin-import@2.32.0 -> @typescript-eslint/parser@8.74.0 -> @typescript-eslint/typescript-estree@8.74.0 -> minimatch@11.0.9
5. web (devDependency) -> eslint-config-next@16.4.6 -> typescript-eslint@8.74.0 -> @typescript-eslint/eslint-plugin@8.74.0 -> @typescript-eslint/parser@8.74.0 -> @typescript-eslint/typescript-estree@8.74.0 -> minimatch@11.0.9
6. web (devDependency) -> eslint-config-next@16.4.6 -> typescript-eslint@8.74.0 -> @typescript-eslint/eslint-plugin@8.74.0 -> @typescript-eslint/type-utils@8.74.0 -> @typescript-eslint/typescript-estree@8.74.0 -> minimatch@11.0.9
7. web (devDependency) -> eslint-config-next@16.4.6 -> typescript-eslint@8.74.0 -> @typescript-eslint/eslint-plugin@8.74.0 -> @typescript-eslint/type-utils@8.74.0 -> @typescript-eslint/utils@8.74.0 -> @typescript-eslint/typescript-estree@8.74.0 -> minimatch@11.0.9
8. web (devDependency) -> eslint-config-next@16.4.6 -> typescript-eslint@8.74.0 -> @typescript-eslint/eslint-plugin@8.74.0 -> @typescript-eslint/utils@8.74.0 -> @typescript-eslint/typescript-estree@8.74.0 -> minimatch@11.0.9
9. web (devDependency) -> eslint-config-next@16.4.6 -> typescript-eslint@8.74.0 -> @typescript-eslint/parser@8.74.0 -> @typescript-eslint/typescript-estree@8.74.0 -> minimatch@11.0.9
10. web (devDependency) -> eslint-config-next@16.4.6 -> typescript-eslint@8.74.0 -> @typescript-eslint/typescript-estree@8.74.0 -> minimatch@11.0.9
11. web (devDependency) -> eslint-config-next@16.4.6 -> typescript-eslint@8.74.0 -> @typescript-eslint/utils@8.74.0 -> @typescript-eslint/typescript-estree@8.74.0 -> minimatch@11.0.9
```

In particular, the human audit's single displayed path is not the whole graph.
Its JSON development-only invocation selected the shorter
eslint-config-next -> typescript-eslint -> typescript-estree -> minimatch route;
these are alternative routes to the same locked 11.0.9 node.

Relevant declared constraints were checked against installed manifests and registry
metadata: eslint-config-next 16.4.6 requests typescript-eslint `^8.56.0`;
typescript-eslint 8.74.0 pins its parser/plugin/estree/utils family to 8.74.0;
typescript-estree 8.74.0 requests minimatch `^11.0.1`.

## 6. Introduction chronology

**Verified repository history:** `git log --all -S 'minimatch@11.0.9' -- pnpm-lock.yaml`
locates the vulnerable selection in foundation commit `76b49737`,
28 November 2026, 23:47:22 +05:30. The latest lockfile commit is
`b67662cc2da82840997cfc3f2bad2f416add920f`, 1 December 2026, 16:12:14 +05:30,
for the earlier cross-spawn remediation. That diff did not change minimatch.
The current lockfile matches the checkpoint-start hash and Task 005.3C.3 changed
no dependency manifest or lockfile.

**Verified publication evidence:** the GitHub advisory distinguishes vendor
publication on 30 November, NVD publication on 1 December and reviewed database
publication on 4 December. Registry audit JSON records creation at
`2026-12-04T21:52:16.000Z` and update three seconds later
(5 December, 03:22:16/19 Asia/Calcutta).
The [advisory timeline](https://github.com/advisories/GHSA-3924-r96c-gp9w)
supports this distinction; the header's 30 November date is not the feed-entry date.
Public registry metadata obtained through `pnpm view` dates minimatch 11.0.9 to
16 November and patched 11.0.10 to `2026-11-30T19:39:15.988Z`.

**Conclusion:** vulnerable code was selected in the original foundation; the
authorization task did not introduce it. Newly available advisory-feed evidence
explains the new gate failure. **Limitation:** historical registry responses were
not captured here, so the precise first moment a particular preceding audit could
have reported this finding is not independently proven by older clean reports.

## 7. Actual LockIn applicability and exposure

**Verified development exposure:** ESLint configuration imports
eslint-config-next/core-web-vitals and /typescript. Linting runs on developer
machines and Frontend CI, including untrusted PR source. The vulnerable package
is installed and its cache behavior is reproducible in isolation.

**Verified current caller:** inspection of typescript-estree's distributed code
found its minimatch invocation in `useProgramFromProjectService.js`,
`filePathMatchedBy`, with a fixed `{ dot: true }` options literal. The repository
does not configure projectService/allowDefaultProject or pass request JSON into
minimatch options. Untrusted filenames, source text or pattern strings alone do
not demonstrate the required attacker-controlled options object.

**Verified dependency classification:** minimatch is transitive, not directly
declared by LockIn. Its 11.0.9 dependency graph is development-only; production-only
`pnpm why` has no path and the production audit is clean. It is not imported by
the inspected application source or Next configuration, and no route into the
Python synthetic authorization system was found.

**Assessment/inference:** direct exploitation through LockIn's current application
or normal ESLint configuration is not demonstrated and appears low exposure.
Development-only does not make a vulnerability harmless: full development installs,
lint plugins, future configuration and CI remain relevant. A compromised executable
PR/plugin can execute code beyond this matcher flaw, which is a separate threat.
The proposed patch removes the known vulnerable implementation and restores the
required audit gate without relying on non-applicability as a suppression.

**Unverified:** actual deployment image contents and exhaustive runtime reachability.
A development-only graph does not prove that an operator's eventual deployment
omits devDependencies. No production artifact was rebuilt or deployed here.

## 8. Advisory completeness checks

Executed unmodified audit behavior, plus diagnostic scope comparisons:

| Command | Captured audit exit | Registry-reported dependency count | Findings |
| --- | --- | --- | --- |
| pnpm.cmd audit | 1 | Human summary | 1 low |
| pnpm.cmd audit --json | 1 | 443 | This one GHSA; 0 info/moderate/high/critical |
| pnpm.cmd audit --prod --json | 0 | 111 | Zero advisories at every severity |
| pnpm.cmd audit --dev --json | 1 | 337 | This same GHSA; 0 other severities |

All JSON responses contained an empty muted list and no automatic action entries.
Effective `auditConfig.ignoreGhsas`, `auditConfig.ignoreCves` and `audit-level`
queries returned undefined; repository scripts/workflows contain no audited advisory
suppression. Scope counts overlap and must not be added to infer unique packages.
The JSON reporter's devDependencies counter is not a substitute for importer and
dependency-path classification.

**Verified:** no second advisory was returned for the current JavaScript dependency
graph by the queried registry. **Not a guarantee:** audit databases are incomplete;
this does not certify dependencies, Python packages, container images or all future
advisories. Production-only auditing is diagnostic here, not a replacement for the
existing all-dependency gate.

## 9. Remediation alternatives and expected changes

### A. Recommended: compatible targeted transitive lockfile refresh

Current parent requirement `^11.0.1` admits 11.0.10. Existing semver tooling
independently evaluated that constraint as true. Both old/new registry manifests
declare Node `20 || >=22`, which admits pinned Node 26.13.0. Both use
brace-expansion `^5.0.12` and @isaacs/nonrecursive-glob-match `^1.1.0`; existing
locked children 5.1.0/1.1.0 satisfy those unchanged requirements. Registry metadata
for [11.0.10](https://registry.npmjs.org/minimatch/11.0.10) was retrieved successfully
through pnpm view; the web reader could not open that registry URL, so CLI metadata
is the verified evidence.

Proposed command **after approval only**, from the repository root using pnpm 10.34.9:

```text
pnpm --filter web update minimatch --depth 100 --lockfile-only --no-save
```

This deliberately selects the package name without a forced version or --latest.
The [pinned pnpm 10.34.9 implementation](https://raw.githubusercontent.com/pnpm/pnpm/v10.34.9/pkg-manager/plugin-commands-installation/src/update/index.ts)
supports named transitive matching, positive traversal depth, lockfile-only mode
and save=false. It preserves manifest declarations and resolves within existing
constraints. Name matching may inspect both minimatch majors; each must retain its
own parent's range. Version 3.1.5 must remain unchanged. The command has **not**
been run, even in a scratch workspace; the actual diff is an approval-stage check.

Expected dependency change: **pnpm-lock.yaml only**, in three logical areas:

1. Replace the minimatch@11.0.9 package record/integrity with 11.0.10.
2. Change typescript-estree 8.74.0's minimatch reference to 11.0.10.
3. Replace the 11.0.9 snapshot key with 11.0.10, preserving its two existing children.

Published 11.0.10 integrity:
`sha512-L3/cjhQ5E6lft0VCp/2mO3Ic74RnutKy3rz7iGwp/6w1hKcO262g2rbfacFyw6eBig5OdI0nu5PpuA0/WQs9Tw==`.
Verify registry integrity through the package manager rather than manually editing
a hash or version into the lockfile. Importer specifiers, direct versions,
typescript-eslint 8.74.0 family, Next 16.4.6 and all 3.x edges should stay unchanged.
Inspect the generated diff and stop if it upgrades other packages, adds a direct
minimatch dependency or alters manifests; do not accept unrelated resolver churn.

**Risk assessment/inference:** low expected compatibility risk because this is a
same-major patch inside the existing range, with unchanged engine/dependency
requirements. Cache semantics intentionally change, so functional compatibility is
not established until lint/type/build and the synthetic cache probe pass. Package
integrity and upstream tests are evidence, not a supply-chain safety guarantee.

### B. Conditional fallback: targeted compatible parent-family upgrade

Not required by the verified minimatch constraint. If the lockfile-only operation
cannot produce a valid bounded diff, first diagnose the actual resolver failure.
eslint-config-next permits a newer compatible typescript-eslint 8.x family, but
that family internally pins multiple siblings to identical versions. A targeted
family refresh could therefore change parser/plugin/estree/utils, peer snapshots
and other transitives, with greater lint-rule, TypeScript and peer compatibility
risk. No specific later family release was validated or selected here. Upgrading
direct eslint-config-next would additionally change apps/web/package.json and the
root lockfile and must keep Next/tooling compatibility under review. Both require
separate developer approval; neither is a justified first step.

### C. Conditional fallback: narrowly scoped override

Also unnecessary under current constraints. If independently justified and
approved, a root pnpm-workspace.yaml override could target only:

```yaml
overrides:
  "@typescript-eslint/typescript-estree@8.74.0>minimatch": "11.0.10"
```

[Official pnpm 10 override documentation](https://pnpm.io/10.x/settings#overrides)
supports a parent-qualified selector. Expected changes: pnpm-workspace.yaml and
pnpm-lock.yaml, including override metadata. It creates ongoing maintenance and
must be reconsidered when that parent changes. Never use an unqualified override
forcing all minimatch majors to 11.x. No override was applied.

## 10. Required validation after an approved remediation

Review the exact dependency diff and repeat the preservation hashes above first.
Then use the pinned tools from the repository root:

```text
pnpm run setup:dev
pnpm run check:web
pnpm run check:api
pnpm run test:integration
pnpm run check:workflows
pnpm run check:secrets
.venv/Scripts/python.exe -m scripts.verify_specifications
git diff --check
```

The frozen install must accept the newly resolved lockfile. check:web must pass
lint, route type generation, TypeScript, production build and the full unfiltered
audit. Repeat JSON all/prod/dev audits to confirm no additional findings, and pnpm
why to confirm only 11.0.10 plus unchanged 3.1.5. Check the resolved
typescript-estree-to-minimatch edge and do not rely on a clean audit alone to prove
the correct graph was installed.

Repeat the isolated cache probe against installed 11.0.10: cold crafted options,
later default calls, untouched control and dot:true callers must remain correctly
case-sensitive. Keep the warm-cache control distinct. This is a short standalone
behavior probe, not a request to modify vendor code or add application features.

For repository-required dependency-change verification, preserve at least the
existing 212 unit/engineering and all 60 exact PostgreSQL identities, zero skips,
with UUID-owned isolated infrastructure and cleanup. Do not touch developer
databases/volumes. Record actual gates; never infer remote CI success from local
execution. ShellCheck was unavailable in the preceding task; report its actual
availability on the remediation run rather than asserting shell analysis passed.

## 11. Checkpoint verification and approval boundary

This investigation ran audits, dependency graph/history inspection, registry
metadata queries, a controlled installed-package cache probe and preservation
checks. It did not run dependency updates or the full foundation gates, which are
required for the later approved remediation. Preliminary inspection helpers were
corrected to use the installed js-yaml parser and resolve pnpm peer-context package
paths correctly; those exploratory failures are not represented as passing checks.

Final executed checks passed: all 224 baseline versionable files and all 16
authorization-slice hashes are unchanged; the sole added versionable file is this
checkpoint. All 17 original specification byte lengths/SHA-256 values match their
manifest. Checkpoint local links and trailing whitespace checks passed;
git diff --check and the empty-index check passed. Branch and HEAD are unchanged.
No full regression, patched-package or post-remediation audit success is claimed.

**Approval requested:** only the targeted transitive 11.0.9 -> 11.0.10 lockfile
update, preserving all manifests, 3.1.5, authorization implementation, migrations
and original specifications, followed by the required verification. A resolver
blocker or unexpected churn is a reason to stop and present evidence, not permission
to upgrade parents or apply an override. This explicit user approval boundary is
the reason remediation has not been applied.

