# Fail-closed secret scanning contract

Task 005.3C.2.1; NFR-01/03. The entry point remains
`uv run --no-project --python 3.12.16 python -m scripts.ci_tools secrets`.
Security CI already calls this entry point on Ubuntu; no workflow permissions,
triggers, dependencies or scanner pin is changed. The developer separately approved
one exact archive-path extension to the existing public-label exception; its rule,
AND condition and exact match regex are retained. All other exceptions are unchanged.

## Why exit status is insufficient

Gitleaks v8.30.1 logs and discards some source errors in DetectSource; its Git source
also logs a failed child wait at debug level. Invalid Git options or a failing Git
textconv can therefore yield exit 0 and a clean-looking summary after zero/partial
coverage. The Python `check=True` wrapper alone could not detect that. The Windows
DOCX stdout encoding failure was one trigger; the error propagation is cross-platform.

The new wrapper does not use Gitleaks' Git reader or external document converters.
It checks Git commands itself, builds validated text snapshots, and requires a
random end-of-input detection probe for every required text input. Gitleaks remains
the exact pinned 8.30.1 rule engine, downloaded through the existing manifest/digest
verification. Original data and source programs are never executed.

## History and current-source scope

- History is exactly the commits reachable from all local refs and HEAD, enumerated
  by fixed `git rev-list --all --reverse`; no arbitrary range string is accepted.
  A separate count must agree. Shallow repositories are rejected. Every commit tree
  is enumerated, including merge trees and historical files absent from current HEAD.
  Every unique (path, blob) version is read with checked cat-file calls; object length
  and Git SHA-1/SHA-256 object digest are independently verified. Repeated identical
  versions need one content scan, not another scan for every referencing commit.
  Gitlinks/unknown modes fail. Symlink target strings are scanned, never followed.
- An unborn repository with no reachable commits is a legitimately empty history;
  it is independently established by successful Git enumeration/count, not inferred
  from a scanner summary. Nonempty required inputs always need completion evidence.
- Current inputs are tracked plus versionable untracked names from ls-files with
  --cached --others --exclude-standard. Ignored local environments, caches, credentials
  and binaries remain outside this current-source scope. Tracked content is included
  even if a matching ignore rule exists. Missing paths are accepted only when Git
  independently lists that tracked path as deleted. Other unreadable/missing/unsupported
  required inputs fail. Symlinks are inspected as link text, not external target data.
- The history revision list is rechecked after scanning. Current input names and
  content hashes are recomputed; changes during a stage fail rather than certify a
  stale snapshot. This is a local stable-input check, not a filesystem security boundary
  against an attacker controlling the same process/account or the scanner executable.

## Bounded Git object reads

Task 005.8A.1 uses the [Git batch protocol](https://git-scm.com/docs/git-cat-file#_batch_output)
for the existing history inventory. See the [verification report](task-005.8A.1-report.md)
for the measurements and regression evidence.

- Send sorted distinct full object IDs as ASCII lines to `git cat-file --batch-check`.
  Require one ordered response per ID, an exact blob type, canonical decimal size
  within the original ceiling and a final line feed. Missing, extra or malformed
  records fail the gate.
- Read the original sorted path-and-object pairs with `git cat-file --batch`. Each
  request group fits the existing 32 MiB output ceiling including headers and separators.
  A single permitted blob whose framing exceeds that ceiling uses the existing raw
  blob command. Each path still receives its own archive, exclusion and probe handling.
- Check each header against the requested ID and metadata size. Read exactly that
  many bytes, require the trailing line feed, verify the Git object digest and reject
  any unconsumed output. The raw body remains binary on Windows and Linux.
- Binary temporary streams carry requests and captured output. The existing process
  checks enforce the 60-second subprocess and 300-second stage budgets. Timeout
  handling kills and reaps the child. Context managers close the temporary streams.
  Only one bounded raw response is processed at a time. The existing expanded text
  inventory remains subject to its cumulative budget.

## Archives, text and limits

ZIP and DOCX are recursively inspected with standard-library zipfile. Members are
read and CRC checked, not extracted to their supplied paths. Encrypted, unsafe,
duplicate, symlink/special, corrupt or unsupported entries fail. UTF-8 (optional BOM)
and BOM-marked UTF-16 are supported; NUL/unknown encodings fail. Line endings are
normalized without discarding text. DOCX XML is scanned both raw and as concatenated
visible text to detect tokens split across XML runs. XML DTD/entities are rejected;
no external entity, script, SQL, SVG, Python or macro is executed.

Bounds are deliberately explicit. Exceeding one fails the gate; it does not create
an allowlist or a clean result:

| Resource | Limit |
| --- | --- |
| Reachable commits | 512 |
| Unique history versions / expanded entries | 10,000 |
| Raw blob or archive member | 32 MiB |
| Total input/decompressed bytes per stage | 256 MiB, counting nested material |
| Text input / snapshot batch | 8 MiB |
| UTF-8 line | 1 MiB |
| Archive nesting | 3 archive levels |
| Member expansion ratio | 1,000:1 |
| XML elements per member | 100,000 |
| Portable relative input path | 240 characters |
| Child time / complete stage | 60s / 300s |
| Captured stdout or stderr | 32 MiB, monitored with child termination |

Raster/font inputs already outside the prior text-scanner scope are explicitly
signature checked and counted: PNG, JPG/JPEG, ICO, TTF/OpenType and WOFF2. This is
not OCR, steganography or full binary-format validation. Other unsupported binary
members fail. The root .gitleaks.toml retains the pinned scanner's existing self-
configuration exclusion, counted separately; this task does not certify credentials
inside scanner configuration. Rules/configuration still require independent review.
Supported SVG/lockfile text that the pinned default path rules otherwise skip is
scanned under opaque .txt aliases; this strengthens coverage without changing rules.

ZIP member names and archive/member comments are also scanned as text. Only bounded
Unix timestamp and UID/GID extra-field layouts are supported as binary metadata;
unknown or malformed extra fields fail. OCR and steganography are not claimed.

## Completion evidence and failure handling

Each required text snapshot receives an isolated trailing random synthetic GitHub-PAT
shaped probe, generated at runtime and never printed. A delimiter prevents an empty
assignment at the end of a source from absorbing the probe. A structured redacted
JSON finding for the exact file, final line and rule must occur exactly once. The
wrapper verifies the complete expected set; absent, duplicate, malformed or extra
findings fail. Only those exact generated probe records are consumed as completion
evidence. Any other finding fails, including a public-source false positive unless
an existing approved rule exception applies. No user line is exempted as a probe.

Every nonzero scanner exit status fails. The engine is invoked with --exit-code=0
for detector findings because it must find the generated probes; this is not the gate
verdict. The wrapper independently rejects every non-probe finding and requires the
complete probe set, so real secrets still fail the gate. Zero status without that
evidence fails. Source-error/partial/coverage-skip diagnostics also fail. Diagnostics supplement independent enumeration, checked input
reads and per-input JSON evidence; they are not the sole assurance mechanism.

Commands use explicit argument arrays, no shell and bounded execution/output. Child
processes are terminated/reaped on resource/timeout failure. Temporary snapshots and
captured output files are context-owned and removed on success or failure. The
wrapper never prints raw findings, matching values, input-derived paths or scanner
stderr: failure output is a fixed message; success output contains aggregate counts.
Redaction protects command output, not against privileged host access to transient
memory/files, swap, antivirus or crash dumps. No credential guarantee follows from
an advisory scan, and these checks are not regulatory compliance certification.

## Regression execution

`python -m unittest discover -s tests/engineering -p test_secret_scanning.py` runs
mocked failure paths plus real pinned-scanner synthetic fixtures. It also runs in
the ordinary backend pytest gate; there are no optional/skipped scanner tests.
The real fixture downloads/verifies the existing pinned tool (or uses an explicitly
supplied LOCKIN_SECRET_SCANNER for isolated platform verification). The gate itself
always uses the verified manifest downloader. Synthetic Git commit objects and refs
are created only in disposable fixture repositories, without staging/committing or
changing branches in the application repository.

## Explicit archive exception approval

The developer explicitly authorized adding only
`^docs/specifications/original/LockIn_Design_System_v1\.0\.zip\.contents/lockin_design_v1/DESIGN_SYSTEM\.md$`
to the existing public CodeEditor-label exception. No other original archive entry,
rule or match is excepted. A real pinned-scanner regression proves that the documented
label passes while an unrelated synthetic secret at that exact path still fails.
