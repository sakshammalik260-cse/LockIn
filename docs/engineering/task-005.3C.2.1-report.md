# Task 005.3C.2.1 - fail-closed secret-scanning remediation

4 December 2026, Asia/Calcutta. Developer review report. The initially blocked archive finding was resolved only
after explicit developer approval of one exact path extension to an existing
public-label exception. No scanner detection rule, pin, dependency, workflow permission
or original source has been changed. No staging, commit, push, merge, branch change or deployment occurs.

## Scope and preservation

Starting branch: feature/consent-foundation. Starting HEAD:
50979634ac7fbb007965f664cf71e8dff3bc744d; index initially empty. All 30 existing
versionable changed/new consent files were inventoried and SHA-256 recorded before
implementation. They are to remain byte-identical, including the historical checkpoint
and consent report. This report supplies new verification evidence without rewriting
that history. Baseline raw hashes follow below; the final comparison is recorded
after execution. No application, migration, identity, consent, provider, frontend or
developer database behavior is changed.

Task additions/modifications are limited to:

- scripts/ci_tools.py: hardened secrets entry point and safe failure summary.
- scripts/secret_scan.py: independent inputs, bounded conversion/subprocesses and
  per-input structured completion verification.
- tests/engineering/test_secret_scanning.py: mocked failure paths and real pinned
  Windows/Linux scanner regression fixtures.
- docs/engineering/secret-scanning.md: exact coverage, resource and failure contract.
- .gitleaks.toml: one explicitly approved exact archive path added to the existing
  public-label exception, with its rule/AND/exact match unchanged.
- This report. No workflow change is needed: Security CI invokes the existing
  scripts.ci_tools secrets entry point; Backend CI includes the engineering tests.

## Root cause and before/after evidence

Inspected exact upstream v8.30.1 sources: sources/git.go, detect/detect.go,
sources/file.go, sources/files.go, cmd/root.go and config/gitleaks.toml. Git source
errors are passed to a callback that logs and returns nil; a failed Git child wait
is only debug-logged. The CLI's final nonzero-on-error handling can therefore receive
nil after source failure. See the pinned [detector callback](https://github.com/gitleaks/gitleaks/blob/v8.30.1/detect/detect.go#L211)
and [Git child handling](https://github.com/gitleaks/gitleaks/blob/v8.30.1/sources/git.go#L281).
Directory/file traversal also contains skip/error paths
that do not propagate a fatal result. Default archive depth is zero; DOCX and other
paths are additionally covered by upstream global path exclusions.

The earlier wrapper used only subprocess.run(check=True). That detects process
nonzero failures and verified tool downloads, but not a scanner that logs a source
failure and exits zero. Current-source scanning cannot recover missing historical
content. A UTF-8 environment repairs one Windows converter trigger, not the shared
failure propagation defect. GitHub Actions uses the same vulnerable pinned engine
and wrapper; a successful prior run is not proof that failures would be rejected.

Before modifying source, disposable synthetic Git fixtures reproduced:

| Probe | Pinned old Git mode |
| --- | --- |
| Invalid Git history option | exit 0, error diagnostic, clean-looking summary |
| Failing textconv with working-tree attributes present | exit 0, error diagnostic, clean-looking summary |

An initial converter fixture omitted working-tree attributes and did not exercise
textconv. It was corrected before counting the converter reproduction. No raw
scanner finding, matched value or real credential was printed. Synthetic object/ref
creation occurred only inside TemporaryDirectory fixture repositories, not main Git.

After remediation, invalid scope is rejected independently before a scanner call;
Git child failures are checked directly; external Git textconv is never invoked.
Malformed/unconvertible DOCX, corrupt/unsupported ZIP data, unreadable source,
nonzero/terminated/timed-out scanner, error/partial/skip diagnostics, malformed JSON
and missing/duplicate probes all fail. Real synthetic secrets in current text,
non-HEAD history, DOCX, split DOCX runs, nested ZIP and ZIP comments fail without
printing the secret. A clean complete fixture and legitimate unborn empty history
succeed.

## Exact remediation and coverage

See [coverage contract](secret-scanning.md). History is independently enumerated
with fixed rev-list --all --reverse plus an independent count, rejecting shallow
history and arbitrary revision strings. Every reachable commit tree is inspected;
every unique (path, blob) version is checked for length and Git object hash before
conversion. This includes deleted/changed files, branch-only commits and merge trees,
not merely HEAD or current files. Revisions are checked again after scanning.

Current scope is tracked plus versionable untracked files. Ignored environments,
credentials, caches and downloaded tools remain outside current scope. Tracked
content is not dropped merely because it matches an ignore rule. Only independently
Git-listed tracked deletions may be absent; other missing/unreadable inputs fail.
Names and content hashes are re-read to detect mid-stage changes. Symlink target
strings are scanned without following external targets. No developer .env is read.

Validated UTF-8/BOM UTF-16 text is placed into owned temporary snapshots. ZIP/DOCX
members, names and comments are bounded/checked; DOCX XML is scanned both raw and
as concatenated visible text. DTD/entities, malformed XML, unsafe paths, encryption,
unsupported extra fields/content and CRC failures fail. Known Unix timestamp/UID/GID
extra fields are structurally checked. Originals are never modified or executed.

Each required text file gets a random runtime-only trailing synthetic detection
probe. The exact filename/line/rule redacted JSON records must cover the whole set.
Only those generated records are consumed; every other finding fails. A delimiter
prevents a source's trailing empty assignment from absorbing the probe. The engine
uses --exit-code=0 for detection findings because it must detect these probes; this
is not the gate verdict. Every nonzero child status fails, zero without the complete
probe set fails, and every non-probe finding fails the wrapper. This protocol is
tested with the actual pinned binary, not justified by log substrings alone.

The pinned default self-configuration exclusion for root .gitleaks.toml is preserved
and separately counted. Existing raster/font binary scope is signature-checked and
counted. Supported SVG and lockfile text otherwise skipped by upstream path rules is
scanned under opaque .txt aliases. No new rule exception is inferred from a filename
or scan failure. Existing exact document/Valkey exceptions remain unchanged.

Limits: 512 commits; 10,000 versions/expanded entries; 32 MiB raw blob/member;
256 MiB total stage input including expanded material; 8 MiB text/batch; 1 MiB line;
three archive levels; 1000:1 expansion; 100,000 XML elements; 240-character portable
paths; 60s child and 300s stage time; 32 MiB stdout/stderr capture. Violations fail.
Child execution uses arrays/no shell; time/output limits terminate and reap children.
Temporary snapshots/output are cleaned on success and failure. Failure output is a
fixed message, never raw diagnostics/secret-bearing paths. Success exposes counts.

## Repository finding and explicit developer approval

New ZIP coverage flags generic-api-key at the public CodeEditor action label in:
docs/specifications/original/LockIn_Design_System_v1.0.zip.contents/lockin_design_v1/DESIGN_SYSTEM.md.
The existing scanner configuration already documents and excepts that public phrase
in its two derived text documents. The original archive entry is outside those exact
paths. Neither the label's matched value nor any potential secret is reproduced here.

The hardened gate did not consume that finding as a probe, silently alias it to an
allowed document or suppress the rule. Both Windows and Linux repository invocations
returned nonzero while it was unresolved. The developer then explicitly answered
"Approve this exact path exception" to the approval question identifying this one
archive path and the existing exact phrase/rule. Only that path was added to the
existing AND-scoped public-label exception. A regression verifies that an unrelated
synthetic secret at the same path still fails. No other exception is inferred from
that approval. The subsequent complete Windows gate passed; final record below.

## Actual verification and CI

- Frozen setup passed using Node 26.13.0 and existing pnpm 10.34.9 through its cached
  Node entry point; process-only PATH works around the pre-existing global shim issue.
  uv sync --locked passed; manifests/lockfiles are unchanged.
- Frontend lint/type generation/TypeScript/production build/audit passed; no JS
  advisories reported. No frontend source was edited.
- An initial complete backend run passed 186 unit/engineering tests, zero skips,
  41 integration deselections, in 56.95s; Ruff/mypy/compatibility/OSV passed.
- Scanner-only initial Windows/Ubuntu runs passed 32 cases on Python 3.12.16 and
  exact Gitleaks 8.30.1. Expanded archive-comment coverage then caught a filename
  heuristic skip: a generated basename containing .zip was interpreted as an archive
  and its completion probe was absent. The gate failed correctly; the generated
  metadata filename was corrected. The intervening failed 34-case and backend runs
  are not counted as successful checks. Final rerun results follow below.
- All 41 unchanged real PostgreSQL cases passed, zero skips, in 38.56s. Docker's Linux
  mode, PostgreSQL 17.12, vector 0.8.7, cache and readiness were checked by the isolated
  runner. Owned UUID containers/network/state were removed. No named developer volume
  was attached or modified.
- Workflow validation passed actionlint with the existing ShellCheck-unavailable
  warning. Security Actions still invokes the hardened entry point; no remote CI
  execution or repository protection change is claimed.
- Windows and Ubuntu tests use standard-library unittest and the same exact scanner
  pin. Ubuntu's system Python was 3.12.3; it was not substituted for the required pin.
  uv placed Python 3.12.16 for Linux in ignored .ci-tools/linux-python with --no-bin,
  without system/global installation. Windows extraction skipped auxiliary symlinks;
  the actual Linux interpreter reports 3.12.16 and runs through existing Ubuntu WSL.
  Its scanner asset is verified using the unchanged Linux manifest SHA-256.

## Risks and disposition

This is detection/coverage assurance for the declared bounded text scope, not proof
that regex rules detect every secret. Raster/font OCR, steganography and arbitrary
binary payloads are not claimed. Unknown required binary/archive inputs fail rather
than inherit an implicit clean result. Supported binary metadata and intentional
existing exclusions are documented. No trusted-scanner/host compromise resistance,
crash-dump/swap secrecy or regulatory compliance is claimed. Raw snapshots exist
transiently on the local host and are not uploaded.

No dependency or scanner version upgrade was made. The consent subset is untouched.
Completed results below supersede the initial blocked state; no failed intermediate
run or unexecuted remote CI run is presented as successful.

## Original 30-file raw SHA-256 baseline

| Path | SHA-256 |
| --- | --- |
| apps/api/src/lockin_api/consent/__init__.py | ead6952346f471775cc653d08489dc951c6d8f3d21ca3e00c90502f4e6b1bde5 |
| apps/api/src/lockin_api/consent/models.py | 471530aa1a9084b983e25cc8dece56c8465336c2440a8307016ea796260d9f17 |
| apps/api/src/lockin_api/consent/policy.py | 926d3f9ff5861ba8c56a73011a4833fc72fec289417e41084efc6ffa59a777c1 |
| apps/api/src/lockin_api/consent/service.py | 6cf1d91729edb69819f2079976d1fbf42fb618da652df67b4d74b2a5af6a0403 |
| apps/api/src/lockin_api/db/models.py | b62d761071858c0e5064501597e072d0afebad9803977db45bcdbca288a7a072 |
| apps/api/tests/test_consent.py | 85165a32b96047f8425579d8d661de3ca5b1dc3808e1f8220a5192f4920c0386 |
| apps/api/tests/test_consent_integration.py | c42fa0fd7bcb4e3209e69e03976d493d72c53a6d327d0d79bfbe093d9db091dd |
| apps/api/tests/test_graph_integration.py | 0fc80e643cd790dcb874005de1495c13857ad082ebd1f024a0bdbdd856618404 |
| apps/api/tests/test_identity_integration.py | e9e95c59799ad855eb5717e0726d5bd8c78cdfb1dcc12f4c394de530a4950933 |
| apps/api/tests/test_integration.py | 4f460969ffc6e720f680aea63101c9a68b93d82ba0d37a74b0dc5d9c691e7c3d |
| database/migrations/versions/0005_consent_foundation.py | 0049afa37952ce31ff885e4417d82abb57a63ffd730e646071f1d5540dc45723 |
| database/schemas/README.md | 18a3336ce292181aafbd3f551938705a4eeaa939050877cbb7bee39a8489d3b5 |
| database/schemas/domain-ownership.csv | e1215223974d95f477f6a25070fd4d0349b2dc3d19cbe16fe47e76aa34457e4e |
| database/schemas/domain-ownership.json | 8de2fa5fb86a0e5f2a618790c82167731a77c783b7ed96f7bcaf035981a0e11d |
| database/schemas/domain-ownership.md | 260d2dc0d7d0a9f086641e026080485ae59466ad23ab785348afa10d222d1979 |
| database/schemas/entity-registry.json | e763d785339f9034ee6308ec5eeb93e93ef017a9cda27cf1ff34171aaa1a1e4e |
| docs/README.md | 9d2bb475c8999e2a17a2f5fed528e9b7e5d18d7a18fa3885e270108189a9a313 |
| docs/decisions/decision-register.md | 45592b9a3903610d2f17e9212693a8159a1bd502c16f3413664903f189547cbe |
| docs/engineering/ci-cd.md | 72937c38936980eb13929b2a1131a72b1e12bc5fe3ad50bd8b92ae063ca06700 |
| docs/engineering/consent-source-deviations.md | a8febaa7307dcf98b14f9762f48e13ddec9a0f74a02a3bf9bb360c92e517dc83 |
| docs/engineering/database-access.md | d049b6dc3127e01b7305ca8361aa2a9c16dc1f98acd169c40d0b3e239c16d8d2 |
| docs/engineering/database-migrations.md | 9ce3e7ca96a9bb1b97a68fff5f47dc1a3d6aaf247c6046c6cbe37e53ff0c6594 |
| docs/engineering/domain-migration-plan.json | 3dacfbe0dff19924a1ced23567d857e5e4e9c5d57bb732a8e82581c116bdb487 |
| docs/engineering/domain-migration-plan.md | 80c301ad70beeebb984dc0aa085743f245d81e331e2092b07090715f02bc108a |
| docs/engineering/task-005-breakdown.md | fa56cdb7ac616907b819643e129407748e757f2a39104cad00c2e948acb257dd |
| docs/engineering/task-005.3C.1-checkpoint.md | 3bef0aa706e72fc3ffe5cec3c8f9ea0088365599ffe308b083159dc93a791198 |
| docs/engineering/task-005.3C.2-report.md | 7220c4400b106ad92f7e07512edb684b96b30b22acef6ae88ff8ec58e7a62190 |
| docs/specifications/TRACEABILITY.csv | ff3b1cafc9675949e6f62bad05065634a27ec9616a92b2fad4d6ce9d492a26ef |
| scripts/integration.py | 9fbbcb9fa3fc6c2fb17ac3df65e04924948c1494238acad257d23a97bb90bbe9 |
| tests/engineering/test_consent_foundation.py | 46c5bfb21f1b01bbf5af4cd4fc2b3f317686b9321e57f71b5b65b948741259f9 |

## Pre-approval executed verification record

- Final Windows scanner-only suite: 34 tests passed in 35.171s, zero skips.
- Final Ubuntu scanner-only suite: 34 tests passed in 22.456s, zero skips.
  Both used Python 3.12.16 and exact Gitleaks 8.30.1. No remote CI run is claimed.
- Final complete backend gate: Ruff lint/format (60 files), mypy (59 files),
  188 unit/engineering tests passed, zero skips, 41 integration deselections,
  in 58.47s; installed compatibility and OSV checked 81 packages with no advisories.
- All 41 required PostgreSQL cases passed in 38.56s, zero skips/errors/failures;
  owned cleanup succeeded and exact project-label inspection found no containers or
  network remaining. Generated CI context is absent.
- Frozen setup, frontend lint/types/build/audit and workflow validation passed.
  ShellCheck remains unavailable; actionlint ran successfully.
- Documentation validation passed: 17 originals, 61 source tables, 103 operations,
  110 schemas, 116 trace rows, 249 local-link checks and zero credential-pattern hits.
  Git whitespace validation passed.
- Hardened repository gate through the exact CI entry point returned nonzero on
  Windows with a fixed failure message. It has not been converted into a clean
  result through log suppression, a new allowlist or original-source changes.
  Linux returned the same nonzero gate verdict before approval. A controlled diagnostic
  run classified it as secrets_found_or_unknown_finding, not a success or suppressed
  failure. Those results precede the explicit approval and successful rerun below.
- Independent preservation comparison found all 30 baseline raw hashes unchanged.
  Original 17 raw hashes/sizes, revisions 0001-0004, rules/exceptions/scanner pins,
  workflows, manifests, lockfiles and Compose are unchanged. Main index is empty;
  branch and HEAD remain at their recorded starting state.

The failed intermediate unit/backend runs are retained as failures, followed by
successful corrected runs. No test was skipped, assertion relaxed or failure masked.
The initially blocked runs were not successful security scans. The explicitly
approved exception and complete rerun below resolve that finding; other matches
remain failures. No prior incomplete scan was promoted to a pass.

## Exact approved exception

After explicit developer approval, only the following path was added to the existing
public CodeEditor-label exception, retaining its existing rule, AND condition and
exact match regex:

```toml
'^docs/specifications/original/LockIn_Design_System_v1\.0\.zip\.contents/lockin_design_v1/DESIGN_SYSTEM\.md$'
```

This is the sole approved exception delta. Parsed TOML comparison verifies that all
other rule/exception semantics remain identical to HEAD. Approval of this one path
does not authorize other exceptions. No original source was edited to avoid a finding.

## Completed post-approval results

- Final complete backend gate: **189 passed**, zero skips, 41 integration
  deselections, 42.99s; Ruff (60 files), mypy (59 files), locked compatibility and
  OSV (81 packages, no advisories) pass.
- Final scanner regressions: **35 passed on Linux**, 26.430s, exact Python/scanner
  pins; the same 35 scanner cases pass within the Windows backend gate. The new
  case checks both the approved label and a synthetic secret at the same path.
- Windows hardened gate: **PASS**, 25 reachable commits, 353 historical text inputs,
  310 current text inputs, 24 binary exclusions per stage, two historical root
  configuration versions and one current configuration exclusion. These are explicit
  scope counts, not an inference from a clean-looking scanner summary.
- All 41 original PostgreSQL integration identities remain enforced and passed;
  Docker cleanup and developer resource preservation are unchanged.
- Frozen setup, frontend quality/build/audit, workflow validation and original-source/
  documentation/whitespace checks passed as recorded above. ShellCheck is unavailable;
  no remote Actions success is claimed.

The final Linux repository gate also passed through the actual CI entry point:
25 reachable commits, 353 historical text inputs, 310 current text inputs, 24 binary
exclusions in each stage, two historical root configuration versions and one current
configuration exclusion. These match Windows. The first attempt was not executed
because automatic approval review hit a usage limit (not an unsafe-action finding);
after the user instructed continuation, retry through the same approval path succeeded.
No approval check was bypassed.

Final independent checks verify all 30 original consent-file raw hashes, all 17
original sizes/raw SHA-256 and 16 protected toolchain/dependency/workflow/Compose/
0001-0004 paths. Parsed TOML differs from HEAD only by the one explicitly approved
archive path. All 41 integration identities are unchanged because scripts/integration.py
is one of the 30 byte-preserved files. Branch/HEAD and empty index are preserved.

### Commands executed

All commands run from the repository root. The pnpm scripts used the existing
AppData pnpm 10.34.9 Node entry point and process-only PATH, not a global shim repair.

```text
node <existing-pnpm-10.34.9-entry> run setup:dev
node <existing-pnpm-10.34.9-entry> run check:web
uv run --locked --package lockin-api python -m scripts.quality backend
uv run --locked --package lockin-api python -m scripts.integration isolated
uv run --no-project --python 3.12.16 python -m scripts.ci_tools workflows
uv run --no-project --python 3.12.16 python -m scripts.ci_tools secrets
.venv/Scripts/python.exe -m scripts.verify_specifications
.venv/Scripts/python.exe -m unittest discover -s tests/engineering -p test_secret_scanning.py
wsl -d Ubuntu-24.04 --cd <workspace> --exec <cached-linux-python-3.12.16> -m unittest discover -s tests/engineering -p test_secret_scanning.py
wsl -d Ubuntu-24.04 --cd <workspace> --exec <cached-linux-python-3.12.16> -m scripts.ci_tools secrets
git diff --check
```

The final Windows backend suite used LOCKIN_SECRET_SCANNER pointing to the already
manifest-verified Windows cache to avoid rewriting a concurrently executing asset;
the standalone production gates use tool()'s immutable-manifest verification. Linux
regressions used the corresponding verified Linux binary. No version or checksum pin
was changed. Code/configuration are unchanged after those final tests; this report
records their completed evidence.

### Final verdicts

| Area | Verdict |
| --- | --- |
| Consent implementation preservation | PASS - all 30 raw hashes unchanged |
| Secret-scanner failure propagation | PASS - process, input and completion errors reject |
| History coverage | PASS - independently enumerated full reachable scope |
| Current-source coverage | PASS - stable declared tracked/untracked scope |
| Archive coverage | PASS - bounded ZIP/DOCX, XML text and metadata tests |
| Regression testing | PASS - 189 backend, 41 PostgreSQL, 35 scanner cases per OS |
| Security review | PASS within the documented trust/resource/text scope |
| Merge readiness | APPROVED for developer review; remote CI/publication not performed |

No staging, commit, push, merge, branch change or deployment was performed. ShellCheck
remains unavailable; actionlint passed. Host/scanner trust, existing configuration and
binary exclusions, regex false negatives and lack of remote workflow evidence remain
explicit limitations. No compliance or production-authentication claim is made.
