# Task 005.3C.3.1 — targeted minimatch remediation

5 December 2026, Asia/Calcutta. NFR-01/03/06. Developer-authorized implementation
of the lockfile-only remedy in the [security checkpoint](task-005.3C.3.1-checkpoint.md).
Only pnpm-lock.yaml and this new report belong to this remediation. The checkpoint
and preceding authorization implementation remain unchanged.

## Starting state and approved boundary

Branch `feature/authorization-foundation`; HEAD
`2e56e6f37afb0abed50acbad35fdc4ec91a0f609`. The index was empty. Existing
authorization edits/untracked files were preserved; no branch change, staging,
commit, push, merge, deployment or institution-membership work was performed.

The retained investigation baseline covered 224 versionable files. Before any
dependency mutation, all 224 SHA-256 values matched. The investigation's added
checkpoint was separately hashed and remains unchanged. Reconfirmation read the
installed typescript-estree 8.74.0 manifest and public registry metadata:
minimatch `^11.0.1` permits 11.0.10. Pinned pnpm 10.34.9, Node 26.13.0,
Python 3.12.16 and uv 0.13.6 were retained.

## Advisory and affected paths

GHSA-3924-r96c-gp9w / CVE-2026-141514 is the low-severity shared matcher-cache
integrity issue analyzed in the checkpoint. Affected range: >=11.0.6 <=11.0.9;
approved patched version: 11.0.10. The vulnerable node was a transitive development
dependency, not a LockIn runtime identity or authorization dependency.

Representative original paths:

```text
web (dev) -> eslint-config-next@16.4.6 -> eslint-plugin-import@2.32.0
  -> @typescript-eslint/parser@8.74.0
  -> @typescript-eslint/typescript-estree@8.74.0 -> minimatch@11.0.9

web (dev) -> eslint-config-next@16.4.6 -> typescript-eslint@8.74.0
  -> @typescript-eslint/typescript-estree@8.74.0 -> minimatch@11.0.9
```

The checkpoint enumerates all 11 cycle-free resolved routes, including plugin,
utility and peer-resolver branches. They share one final estree-to-minimatch edge.
Post-install pnpm why confirms these routes now terminate at 11.0.10.
Production-only pnpm why returns no minimatch path.

| Package / edge | Before | After |
| --- | --- | --- |
| Affected minimatch node | 11.0.9 | 11.0.10 |
| typescript-estree 8.74.0 minimatch reference | 11.0.9 | 11.0.10 |
| Other minimatch major | 3.1.5 | 3.1.5, unchanged |
| typescript-eslint family | 8.74.0 | 8.74.0, unchanged |
| eslint-config-next / Next | 16.4.6 | 16.4.6, unchanged |

## Exact remediation and complete lockfile analysis

All workspace commands ran from the repository root. To bypass the pre-existing
broken global Corepack shim, each shell selected the already-installed pinned pnpm
through **process-only PATH**; no global configuration or tool upgrade occurred:

```powershell
$env:PATH="$env:APPDATA\npm;$env:PATH"
pnpm.cmd --version
pnpm.cmd view minimatch@11.0.10 version dependencies engines dist.integrity --json
pnpm.cmd view @typescript-eslint/typescript-estree@8.74.0 dependencies.minimatch --json
pnpm.cmd --filter web update minimatch --depth 100 --lockfile-only --no-save
git diff -- pnpm-lock.yaml
pnpm.cmd run setup:dev
```

The targeted resolution completed successfully using pnpm 10.34.9. Complete diff:
**three hunks, four removed and four added lines**, changing only:

1. The minimatch package-record key 11.0.9 -> 11.0.10 and its registry integrity.
2. One typescript-estree snapshot dependency value 11.0.9 -> 11.0.10.
3. The minimatch snapshot key 11.0.9 -> 11.0.10, retaining both existing children.

Independent YAML comparison constructed the expected semantic transformation in
memory from the original lockfile and deep-compared the entire new document.
It matched exactly. No other package record, snapshot, importer, peer-context
suffix, override, direct dependency, manifest setting or resolution changed.
The lockfile contains no remaining 11.0.9 resolution/reference. Every dependency
and optional-dependency snapshot reference resolves to an existing snapshot.
All 3.1.5 records, integrity metadata and consumer edges are unchanged.

No manual package-version or integrity editing was used. No parent upgrade,
override, automatic audit fix, severity change or advisory exception was introduced.

## Compatibility and integrity evidence

Both minimatch versions declare Node `20 || >=22`, compatible with Node 26.13.0.
Existing semver tooling verified 11.0.10 satisfies the only affected immediate
parent constraint, `^11.0.1`. Both versions retain brace-expansion `^5.0.12`
and @isaacs/nonrecursive-glob-match `^1.1.0`; locked children remain 5.1.0/1.1.0.
Frozen installation accepted the new lockfile without another resolution.

An independent in-memory registry/tarball verification downloaded the approved
123,772-byte package archive, calculated SHA-512, and matched both registry metadata
and the generated lockfile:

```text
sha512-L3/cjhQ5E6lft0VCp/2mO3Ic74RnutKy3rz7iGwp/6w1hKcO262g2rbfacFyw6eBig5OdI0nu5PpuA0/WQs9Tw==
```

The archive was not executed or written as an application file. Package-manager
installation supplied the installed package. Resolution from typescript-estree's
actual package context returned 11.0.10. Standalone synthetic probes then passed
against both installed CommonJS and ESM exports: cold crafted options, subsequent
default calls, dot:true callers, warm-cache controls and untouched patterns all
retained correct case sensitivity. Object.prototype remained unmodified.
These probes modified no repository/vendor files.

## Executed regression results

All commands below were executed against the final application/dependency source.
No gate, warning policy, assertion or test selection was weakened.

| Actual command / component | Result |
| --- | --- |
| pnpm.cmd run setup:dev | PASS: frozen pnpm install; locked uv sync, 83 resolved / 80 installed Python packages |
| pnpm.cmd run check:web | PASS: ESLint, Next route type generation, TypeScript, production build and full pnpm audit |
| pnpm.cmd audit --json | PASS, exit 0: 443 registry-reported dependencies, zero advisories at every severity, empty muted list |
| pnpm.cmd audit --prod --json | PASS, exit 0: 111 dependencies, zero advisories, empty muted list |
| pnpm.cmd audit --dev --json | PASS, exit 0: 337 dependencies, zero advisories, empty muted list |
| pnpm.cmd run check:api — lock/environment | PASS: uv lock --check; uv sync --check --locked |
| Backend Ruff | PASS: lint; all 65 Python files already formatted |
| Backend mypy | PASS: all 64 source files |
| Unit/engineering tests | PASS: 212, zero skips/errors/failures; 60 intentional integration deselections; 76.92s |
| Python compatibility / OSV | PASS: 80 installed packages compatible; 81 locked packages checked, zero advisory packages |
| pnpm.cmd run test:integration | PASS: all 60 required identities, zero skips/errors/failures; 144 intentional non-integration deselections; 53.72s |
| pnpm.cmd run check:workflows | PASS: actionlint YAML/expression checks; ShellCheck unavailable locally |
| pnpm.cmd run check:secrets | PASS: 29 history commits, 388 history / 318 current text inputs; 24 binary exclusions per stage; 3 history / 1 current existing configuration exclusions |
| .venv/Scripts/python.exe -m scripts.verify_specifications | PASS: 17 originals, 61 source tables, 103 operations, 110 schemas, 116 traceability rows, 264 local links before this report; zero credential-pattern hits |
| git diff --check | PASS |
| git diff --cached --quiet | PASS: index remains empty |

JUnit was independently parsed: exactly 212 unit/engineering testcase records and
60 integration records, each without skipped/failure/error elements. Integration
names exactly equal the unchanged 60-name required set, not merely a minimum count.

The isolated runner verified Docker Linux mode, PostgreSQL 17.12, pgvector 0.8.7,
Valkey PING, migration consistency and API readiness. It used only
`lockin-ci-f5e1ca73343d45c6bbc87facf67d8f8d`, generated credentials, fresh fixture
databases, loopback ports and tmpfs storage. Owned containers/network/state were
removed; .ci-state/context.json is absent. No developer database reset, named-volume
attachment/deletion or pruning command was issued. The temporary database names
printed by individual fixture tests were inside that disposable instance.

Existing runtime-denial, provisioner-rerun and permission-fence tests passed,
including authorization_permission_fence_and_reprovision. Private runtime/PUBLIC
grants remain zero, operational private policies remain zero, and catalog SELECT
remains limited to the three existing catalog tables. Static metadata registration
still yields eight domain tables. AST inspection confirms exactly the unchanged
linear 0001 -> 0002 -> 0003 -> 0004 -> 0005 chain, with head 0005.
No operational student authentication/private-data access was activated.

## Preservation results

| Inventory | Actual comparison |
| --- | --- |
| Original 224-file checkpoint baseline | Exactly pnpm-lock.yaml changed |
| Other 223 original versionable files | Raw-byte SHA-256 unchanged |
| All 16 authorization-slice files | Raw-byte SHA-256 unchanged, including tests/gate inventory/docs |
| Security checkpoint, separately added by investigation | Unchanged |
| All 17 original specifications | Exact manifest byte lengths and SHA-256 unchanged |
| All five migrations, identity/consent services, scanner and CI | Unchanged; included in baseline comparisons |
| Manifests, pnpm workspace settings and uv.lock | Unchanged |
| Added implementation artifact | This report only |

| File | Before SHA-256 | After SHA-256 |
| --- | --- | --- |
| pnpm-lock.yaml | `fc876e52c0dc998f06bad7d83639f6d57315e89a6413b63c1c0d51bb1aa3385e` | `51be6ff0155d8533d61c199bcdfd731c6af2a83cf2cfd414e7a252c1d048a926` |
| task-005.3C.3.1-checkpoint.md | `e57391d608f20d3a9e070f15160e03acee056b259d4daa959d540c8b701fe8d1` | Same |

The checkpoint retains its historical request-for-approval wording unchanged;
the subsequent explicit developer approval authorized this implementation.
Generated/ignored dependency directories, test reports and build output are not
versionable source additions.

## Warnings, residual risks and publication readiness

The resolver warned that the existing eslint 9.39.5 is deprecated. It was not
upgraded because that would exceed scope. Its current audit returned no advisory.
The integration reset-failure test intentionally logged a sanitized
AuthorizationError while proving connection invalidation; the case passed.
ShellCheck was not available, so local actionlint success does not claim shell
analysis. A supplementary sandboxed Docker-path lookup was denied; the approved
normal-permission isolated runner itself executed successfully and verified cleanup.
An initial hash-inspection response was too large when it included the full
lockfile text; it was corrected to compare hashes and structured lock semantics.
None of these observations was suppressed or counted as an unexecuted pass.

The advisory is remediated in the resolved dependency graph. Audit results are
point-in-time database checks, not proof of universal dependency or supply-chain
safety. The cache probes establish the tested fix behavior, not operational
authentication, token revocation, student authorization activation or legal
compliance. Existing synthetic authorization activation blockers remain unchanged.

This report records completed checks before its creation. As explicitly required,
the same hardened full-history/current-tree scanner and specification/link validator
are rerun **after this report is written**, followed by final byte-preservation and
whitespace checks; their latest results are supplied in the developer-review handoff.
A failure in those final reruns blocks publication readiness.

The bounded dependency change is suitable for developer review once those final
report checks pass. No remote CI run, commit, push, merge or deployment is claimed.
Publication remains a separate developer-authorized action. Stop at this review
boundary; no institution membership work begins.

