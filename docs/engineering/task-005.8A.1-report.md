# Task 005.8A.1 Git history scanner performance

Branch `feature/project-recommendation`. NFR-01 and NFR-03. This follow-up covers the
[scanner contract](secret-scanning.md) and the [original publication blocker](task-005.8A-report.md).
The project engine, migrations, dependency pins, scanner rules, exclusions and CI
settings were outside the tooling change.

## Root cause and measurement

The previous full gate failed after 306.66 seconds. The diagnostic run exhausted
the 300-second history stage during a raw blob read at the former line 339.
The original reader rejected shallow repositories, enumerated all reachable commits
in reverse order, checked the independent count and visited each complete recursive
tree. It sorted the unique path and blob pairs, then ran `git cat-file -s` and
`git cat-file blob` separately for each pair. It checked length and object digest,
expanded the file under its original path and rechecked the revision list.

The local history contained 76 commits and 1,377 reachable Git objects, counted
with `git rev-list --all --objects --no-object-names`. There were 823 distinct
path and object pairs covering 814 unique blobs. The old full history path required
1,646 size and content subprocesses plus 81 enumeration and reference checks.
The old reader was sampled across 48 evenly spaced pairs after the full tree walk.
The sample took 9.53 seconds for metadata and 8.93 seconds for bodies. The 79 initial
enumeration calls took 16.79 seconds. Extrapolating those sample means to 823 pairs
gives roughly 317 seconds for object commands alone. This is an estimate. The
measured 306.66-second gate failure and the improvement with batching support
repeated process startup as the dominant cost. Both kinds of calls needed batching.

## Implementation

The [Git batch protocol](https://git-scm.com/docs/git-cat-file#_batch_output)
supplies checked metadata for sorted distinct IDs in one request. Content requests
retain each sorted path and blob pair, including shared objects with different names.
The scanner budgets the complete response including header and separator bytes
against the existing 32 MiB output ceiling. A near-limit blob uses the original
single raw read when its framing would exceed that ceiling.

The scanner checks every returned ID, type and size against the request, reads raw
bytes by length, verifies the separator and recomputes the SHA-1 or SHA-256 Git
object digest. Missing, malformed, reordered, truncated or extra responses fail.
Binary temporary streams avoid pipe deadlocks and Windows newline conversion.
The existing subprocess and stage deadlines, output limits, archive handling,
revision checks, current-source checks, pinned Gitleaks and redacted probes apply.

## Equivalence and regression tests

The synthetic fixture creates three commits on two branches, with a deleted path,
a shared blob at two paths, an empty version, a binary PNG, a Unicode name and
a 1.5 MB text blob. The original single-object commands and the new reader produced
the same ordered expanded inputs, revisions, commit count and budget totals.
The eight added tests also cover missing objects, invalid headers and sizes,
digest corruption, truncation, extra bytes, bounded splitting, near-limit fallback,
subprocess errors and stderr, timeout cleanup and a reference change during reading.
A Windows read-only loose object caused the initial missing-object fixture to fail.
The fixture now builds a tree with a missing reference using `git mktree --missing`.

## Test identities

The previous 1,151 unit JUnit entries were unique before and after normalizing
only the two generated UUID parameter labels. The content and role cursor tests
now name the same random input `uuid4.hex` through `pytest.param`. Each retains
the empty string, broken string, random UUID hex and integer cases. Comparison
uses the full JUnit class and test name, checks duplicates before any mapping
and compares the exact retained inventory after excluding only the eight named
new cases. The 391 integration identities use their original labels.

## Measurements and final verification

A profiled pass measured subprocess wall times using the existing scanner and
manifest-verified tool. It counted 87 Git processes, including 81 enumeration and
reference calls, four current-source calls, one metadata batch and one content
batch. The latter two took 0.39 and 0.63 seconds. Enumeration and reference checks
took 16.24 seconds and current-source Git calls took 0.95 seconds. The 21 Gitleaks
processes, including the version check, took 23.66 seconds. Total elapsed time was
58.32 seconds including tool retrieval, expansion, snapshot creation and validation.
The Windows Python process peaked at 115.24 MiB working set. Child peaks were
outside this measurement. Times depend on host load and repository size.

The full `pnpm.cmd run check:secrets` gate completed twice with exit code 0 in
**60.69 seconds** and **62.77 seconds**. Each execution verified 76 commits,
914 historical and 491 current text inputs, 24 binary exclusions in each stage
and three historical and one current configuration exclusions. Each run verified
the complete expected probe set. The history stage remained within its existing
300-second limit. These runs used the pinned 8.30.1 scanner and the original
tool downloader. This evidence covers the local history and working tree at each run.

The frozen environment setup, web checks, both quiet Compose configurations and
workflow gate passed. ShellCheck was unavailable. Actionlint ran YAML and expression
checks. The backend gate passed locked dependencies, Ruff, mypy, 1,159 unit and
engineering tests including all 43 scanner tests, JUnit validation, installed
dependency checks and the OSV advisory check. The normalized 1,151-entry baseline
matched the retained JUnit digest exactly. Both cursor cases have four distinct
labels and the complete 1,159-entry set has no duplicate identities.

A fresh collection matched all 1,159 final unit identities without normalization.
The full `pnpm.cmd run test:integration` command ran all four isolated batches
against the same implementation. Each JUnit report matched its expected partition.
The merged digest exactly matched the prior 391 integration identities.

| Batch | Passed | Wall seconds |
| --- | ---: | ---: |
| Intelligence | 59 | 286.2 |
| Learning | 102 | 321.2 |
| Platform | 153 | 218.1 |
| Planning | 77 | 263.1 |

All 1,542 existing logical cases and eight new tests passed. The final 1,550 results
had zero failures, errors or skips. The inventory remains 45 models, 46 tables
including Alembic metadata and 18 linear migrations with sole head `0018`.
Specification verification confirmed 17 original artifacts, 30 functional and
nine non-functional requirements and 116 traceability entries. Git whitespace
checks passed.

**Task 005.8A is ready for publication.** The local full-history blocker is resolved.
The timings describe this Windows checkout. The scanner retains its existing resource
limits and can still fail closed on larger histories or slow hosts. The local
workflow check had no ShellCheck executable. No remote workflow execution is claimed.
