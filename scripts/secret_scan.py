"""NFR-01/03: independently enumerated, bounded, fail-closed secret inputs.

Gitleaks 8.30.1 is used only on validated plain-text snapshots. Every required
text input has a random end-of-input probe whose redacted JSON finding is required.
These probes are completion evidence, never allowlisted user content. Raw scanner
output and input-derived errors are never printed. See secret-scanning.md.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import secrets
import stat
import string
import struct
import subprocess
import tempfile
import time
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree as ET

MAX_BLOB = 32 * 1024 * 1024
MAX_TEXT = 8 * 1024 * 1024
MAX_LINE = 1024 * 1024
MAX_TOTAL = 256 * 1024 * 1024
MAX_ENTRIES = 10000
MAX_COMMITS = 512
MAX_DEPTH = 3
MAX_RATIO = 1000
PROCESS_SECONDS = 60
STAGE_SECONDS = 300
MAX_OUTPUT = 32 * 1024 * 1024
DEADLINE: ContextVar[float | None] = ContextVar("secret_scan_deadline", default=None)


@contextmanager
def stage_limit():
    token = DEADLINE.set(time.monotonic() + STAGE_SECONDS)
    try:
        yield
    finally:
        DEADLINE.reset(token)


class ScanError(RuntimeError):
    """Fixed codes only. Never attach paths, input, diagnostics or driver text."""


@dataclass
class Budget:
    size: int = 0
    entries: int = 0
    binaries: int = 0
    existing_config_exclusions: int = 0

    def consume(self, size: int) -> None:
        deadline = DEADLINE.get()
        if deadline is not None and time.monotonic() >= deadline:
            raise ScanError("stage_timeout")
        self.size += size
        self.entries += 1
        if self.size > MAX_TOTAL or self.entries > MAX_ENTRIES:
            raise ScanError("input_budget_exceeded")


@contextmanager
def _stdin(request: bytes) -> Iterator[int]:
    if not request:
        yield subprocess.DEVNULL
        return
    with tempfile.TemporaryFile() as source:
        source.write(request)
        source.seek(0)
        yield source.fileno()


def execute(
    arguments: list[str],
    cwd: Path,
    *,
    timeout: float = PROCESS_SECONDS,
    request: bytes = b"",
) -> subprocess.CompletedProcess[bytes]:
    """Bound time and captured disk output; terminate/reap failures; no shell."""
    stage_deadline = DEADLINE.get()
    if stage_deadline is not None:
        timeout = min(timeout, stage_deadline - time.monotonic())
    try:
        with (
            _stdin(request) as source,
            tempfile.TemporaryFile() as output,
            tempfile.TemporaryFile() as errors,
            subprocess.Popen(
                arguments,
                cwd=cwd,
                stdout=output,
                stderr=errors,
                stdin=source,
                env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
            ) as process,
        ):
            deadline = time.monotonic() + timeout
            while True:
                if (
                    os.fstat(output.fileno()).st_size > MAX_OUTPUT
                    or os.fstat(errors.fileno()).st_size > MAX_OUTPUT
                ):
                    process.kill()
                    process.wait()
                    raise ScanError("subprocess_output_limit")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    process.kill()
                    process.wait()
                    raise ScanError("subprocess_timeout")
                try:
                    process.wait(timeout=min(remaining, 0.05))
                    break
                except subprocess.TimeoutExpired:
                    continue
            output.seek(0)
            errors.seek(0)
            stdout, stderr = (
                output.read(MAX_OUTPUT + 1),
                errors.read(MAX_OUTPUT + 1),
            )
            if max(len(stdout), len(stderr)) > MAX_OUTPUT:
                raise ScanError("subprocess_output_limit")
            return subprocess.CompletedProcess(
                arguments, process.returncode, stdout, stderr
            )
    except OSError:
        raise ScanError("subprocess_unavailable") from None


def git(root: Path, *arguments: str, request: bytes = b"") -> bytes:
    result = execute(["git", "-C", str(root), *arguments], root, request=request)
    if result.returncode != 0 or result.stderr:
        raise ScanError("git_failed")
    return result.stdout


def safe_name(name: str) -> str:
    parts = PurePosixPath(name).parts
    reserved = {"con", "prn", "aux", "nul"} | {
        f"{p}{i}" for p in ("com", "lpt") for i in range(1, 10)
    }
    if (
        not parts
        or len(name) > 240
        or name.startswith("/")
        or str(PurePosixPath(name)) != name
        or "\\" in name
        or any(
            p in {".", "..", ".git"}
            or ":" in p
            or p.endswith((".", " "))
            or p.split(".", 1)[0].casefold() in reserved
            or any(ord(c) < 32 for c in p)
            for p in parts
        )
    ):
        raise ScanError("unsafe_input_path")
    return name


def decode_text(data: bytes) -> str:
    try:
        text = data.decode(
            "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        )
    except UnicodeError:
        raise ScanError("unsupported_text_encoding") from None
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if (
        "\x00" in text
        or len(text.encode("utf-8")) > MAX_TEXT
        or any(len(line.encode("utf-8")) > MAX_LINE for line in text.split("\n"))
    ):
        raise ScanError("text_resource_or_encoding_limit")
    return text


def validate_zip_extra(data: bytes) -> None:
    """Only structurally bounded Unix timestamp/UID/GID metadata is supported."""
    while data:
        if len(data) < 4:
            raise ScanError("archive_extra_invalid")
        kind, size = struct.unpack("<HH", data[:4])
        payload, data = data[4 : 4 + size], data[4 + size :]
        if len(payload) != size:
            raise ScanError("archive_extra_invalid")
        if kind == 0x5455 and size in {1, 5, 9, 13} and payload[0] & ~7 == 0:
            continue
        if kind == 0x7875 and size >= 5 and payload[0] == 1:
            uid_size = payload[1]
            if 1 <= uid_size <= 8 and 2 + uid_size < size:
                gid_size = payload[2 + uid_size]
                if 1 <= gid_size <= 8 and size == 3 + uid_size + gid_size:
                    continue
        raise ScanError("archive_extra_unsupported")


def expand(
    name: str, data: bytes, budget: Budget, depth: int = 0
) -> list[tuple[str, str]]:
    """Inspect data only; never execute sources, external converters or members."""
    safe_name(name)
    budget.consume(len(data))
    if len(data) > MAX_BLOB:
        raise ScanError("blob_limit")
    suffix = PurePosixPath(name).suffix.lower()
    # Preserve the pinned default exclusion for its own root configuration.
    # This is counted explicitly, not reported as required text coverage.
    if name == ".gitleaks.toml":
        budget.existing_config_exclusions += 1
        return []
    if suffix in {".zip", ".docx"} or data.startswith(b"PK\x03\x04"):
        if depth >= MAX_DEPTH:
            raise ScanError("archive_depth_limit")
        result: list[tuple[str, str]] = []
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                members = archive.infolist()
                if (
                    len(members) > MAX_ENTRIES
                    or sum(m.file_size for m in members) > MAX_TOTAL
                ):
                    raise ScanError("archive_resource_limit")
                seen: set[str] = set()
                metadata = [m.orig_filename for m in members]
                if archive.comment:
                    metadata.append(decode_text(archive.comment))
                for member in members:
                    validate_zip_extra(member.extra)
                    if member.comment:
                        metadata.append(decode_text(member.comment))
                    entry = member.orig_filename.rstrip("/")
                    safe_name(entry)
                    if (
                        member.filename.rstrip("/") != entry
                        or entry.casefold() in seen
                        or member.flag_bits & 1
                        or stat.S_IFMT(member.external_attr >> 16)
                        not in {0, stat.S_IFREG, stat.S_IFDIR}
                        or member.file_size > MAX_BLOB
                        or member.file_size > max(member.compress_size, 1) * MAX_RATIO
                    ):
                        raise ScanError("archive_unsafe_or_resource_limit")
                    seen.add(entry.casefold())
                    if member.is_dir():
                        continue
                    with archive.open(member) as stream:
                        content = stream.read(MAX_BLOB + 1)
                    if len(content) != member.file_size:
                        raise ScanError("archive_entry_incomplete")
                    result.extend(
                        expand(name + ".contents/" + entry, content, budget, depth + 1)
                    )
                metadata_text = "\n".join(metadata)
                budget.consume(len(metadata_text.encode("utf-8")))
                result.append(
                    (
                        name + ".contents/__archive_metadata.txt",
                        decode_text(metadata_text.encode("utf-8")),
                    )
                )
        except (
            zipfile.BadZipFile,
            NotImplementedError,
            RuntimeError,
            OSError,
            EOFError,
            ValueError,
        ) as error:
            if isinstance(error, ScanError):
                raise
            raise ScanError("archive_unreadable") from None
        return result
    # Existing raster/font binary scope is explicit, signature checked and counted.
    signatures = {
        ".png": (b"\x89PNG\r\n\x1a\n",),
        ".jpg": (b"\xff\xd8\xff",),
        ".jpeg": (b"\xff\xd8\xff",),
        ".ico": (b"\x00\x00\x01\x00",),
        ".ttf": (b"\x00\x01\x00\x00", b"OTTO"),
        ".woff2": (b"wOF2",),
    }
    if suffix in signatures:
        if not data.startswith(signatures[suffix]):
            raise ScanError("binary_signature_invalid")
        budget.binaries += 1
        return []
    text = decode_text(data)
    result = [(name, text)]
    if ".docx.contents/" in name and suffix == ".xml":
        if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
            raise ScanError("document_entities_unsupported")
        try:
            tree = ET.fromstring(text)
        except ET.ParseError:
            raise ScanError("document_conversion_failed") from None
        if sum(1 for _ in tree.iter()) > 100000:
            raise ScanError("document_element_limit")
        visible = "".join(tree.itertext())
        budget.consume(len(visible.encode("utf-8")))
        result.append((name + ".visible.txt", decode_text(visible.encode("utf-8"))))
    return result


def _batch(root: Path, mode: str, ids: list[str]) -> bytes:
    """NFR-01/03: bounded binary stdin avoids pipe deadlocks on Windows."""
    if not ids:
        return b""
    if len(ids) > MAX_ENTRIES or any(
        not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", oid) for oid in ids
    ):
        raise ScanError("git_object_invalid")
    request = ("\n".join(ids) + "\n").encode("ascii")
    return git(root, "cat-file", mode, request=request)


def _blob_sizes(root: Path, ids: list[str]) -> dict[str, int]:
    lines = _batch(root, "--batch-check", ids).split(b"\n")
    if len(lines) != len(ids) + 1 or lines[-1]:
        raise ScanError("git_metadata_incomplete")
    sizes = {}
    for oid, line in zip(ids, lines[:-1], strict=True):
        match = re.fullmatch(oid.encode("ascii") + rb" blob (0|[1-9][0-9]{0,9})", line)
        if not match:
            raise ScanError("git_metadata_invalid")
        size = int(match[1])
        if size > MAX_BLOB:
            raise ScanError("blob_limit")
        sizes[oid] = size
    return sizes


def _verify_blob(oid: str, size: int, data: bytes) -> None:
    digest = hashlib.new("sha1" if len(oid) == 40 else "sha256")
    digest.update(f"blob {size}\0".encode("ascii"))
    digest.update(data)
    if len(data) != size or digest.hexdigest() != oid:
        raise ScanError("git_blob_incomplete")


def _blob_header(oid: str, size: int) -> bytes:
    return f"{oid} blob {size}\n".encode("ascii")


def _read_batch(
    root: Path, entries: list[tuple[str, str]], sizes: dict[str, int]
) -> Iterator[tuple[str, bytes]]:
    response = _batch(root, "--batch", [oid for _, oid in entries])
    offset = 0
    for name, oid in entries:
        size = sizes[oid]
        header = _blob_header(oid, size)
        if not response.startswith(header, offset):
            raise ScanError("git_blob_header_invalid")
        start = offset + len(header)
        end = start + size
        if response[end : end + 1] != b"\n":
            raise ScanError("git_blob_incomplete")
        data = response[start:end]
        _verify_blob(oid, size, data)
        yield name, data
        offset = end + 1
    if offset != len(response):
        raise ScanError("git_blob_extra_data")


def _history_blobs(
    root: Path, versions: list[tuple[str, str]]
) -> Iterator[tuple[str, bytes]]:
    sizes = _blob_sizes(root, sorted({oid for _, oid in versions}))
    entries: list[tuple[str, str]] = []
    used = 0
    for name, oid in versions:
        size = sizes[oid]
        framed = len(_blob_header(oid, size)) + size + 1
        if used + framed > MAX_OUTPUT and entries:
            yield from _read_batch(root, entries, sizes)
            entries = []
            used = 0
        if framed > MAX_OUTPUT:
            # A legal near-limit blob fits only without the protocol framing.
            data = git(root, "cat-file", "blob", oid)
            _verify_blob(oid, size, data)
            yield name, data
            continue
        entries.append((name, oid))
        used += framed
    if entries:
        yield from _read_batch(root, entries, sizes)


def history_inputs(
    root: Path, budget: Budget, scope: str = "--all"
) -> tuple[list[tuple[str, str]], bytes, int]:
    if scope != "--all":
        raise ScanError("history_scope_invalid")
    if git(root, "rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ScanError("history_is_shallow")
    revisions = git(root, "rev-list", "--all", "--reverse")
    commits = revisions.splitlines()
    if len(commits) > MAX_COMMITS or int(
        git(root, "rev-list", "--all", "--count")
    ) != len(commits):
        raise ScanError("history_coverage_invalid")
    versions: set[tuple[str, str]] = set()
    for commit in commits:
        if not re.fullmatch(rb"[0-9a-f]{40}|[0-9a-f]{64}", commit):
            raise ScanError("history_revision_invalid")
        for entry in git(root, "ls-tree", "-rz", "--full-tree", commit.decode()).split(
            b"\0"
        ):
            if not entry:
                continue
            header, raw_path = entry.split(b"\t", 1)
            mode, kind, oid = header.split()
            if kind != b"blob" or mode not in {b"100644", b"100755", b"120000"}:
                raise ScanError("unsupported_git_entry")
            versions.add((safe_name(raw_path.decode("utf-8")), oid.decode()))
            if len(versions) > MAX_ENTRIES:
                raise ScanError("history_input_limit")
    if len(versions) > MAX_ENTRIES:
        raise ScanError("history_input_limit")
    inputs = []
    for name, data in _history_blobs(root, sorted(versions)):
        inputs.extend(expand(name, data, budget))
    if git(root, "rev-list", "--all", "--reverse") != revisions:
        raise ScanError("history_changed")
    return inputs, revisions, len(commits)


def current_inputs(
    root: Path, budget: Budget
) -> tuple[list[tuple[str, str]], dict[str, str]]:
    raw = git(root, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
    deleted = set(git(root, "ls-files", "--deleted", "-z").split(b"\0"))
    inputs = []
    hashes = {}
    seen: set[str] = set()
    for encoded in sorted(set(raw.split(b"\0")) - {b""}):
        name = safe_name(encoded.decode("utf-8"))
        if name.casefold() in seen:
            raise ScanError("input_path_collision")
        seen.add(name.casefold())
        path = root / name
        try:
            metadata = path.lstat()
            if stat.S_ISLNK(metadata.st_mode):
                data = os.readlink(path).encode("utf-8")
            elif stat.S_ISREG(metadata.st_mode) and path.resolve().is_relative_to(
                root.resolve()
            ):
                with path.open("rb") as stream:
                    data = stream.read(MAX_BLOB + 1)
            else:
                raise ScanError("required_input_not_regular")
        except FileNotFoundError:
            if encoded in deleted:
                hashes[name] = "deleted"
                continue
            raise ScanError("required_input_missing") from None
        except OSError:
            raise ScanError("required_input_unreadable") from None
        hashes[name] = hashlib.sha256(data).hexdigest()
        inputs.extend(expand(name, data, budget))
    return inputs, hashes


def validate_result(
    result: subprocess.CompletedProcess[bytes], expected: set[tuple[str, int]]
) -> None:
    if result.returncode != 0:  # findings are validated independently below
        raise ScanError("scanner_exit_or_completion_invalid")
    try:
        diagnostic = result.stderr.decode("utf-8")
        findings = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeError, ValueError):
        raise ScanError("scanner_evidence_malformed") from None
    if re.search(
        r"\b(?:ERR|FTL|PNC)\b|partial scan|skipping (?:file|directory|archive)|permission denied",
        diagnostic,
        re.IGNORECASE,
    ):
        raise ScanError("scanner_source_error")
    if not isinstance(findings, list):
        raise ScanError("scanner_evidence_malformed")
    covered: set[tuple[str, int]] = set()
    for finding in findings:
        if not isinstance(finding, dict):
            raise ScanError("scanner_evidence_malformed")
        if (
            not isinstance(finding.get("File"), str)
            or type(finding.get("StartLine")) is not int
        ):
            raise ScanError("scanner_evidence_malformed")
        key = (finding.get("File"), finding.get("StartLine"))
        if (
            key in expected
            and finding.get("RuleID") == "github-pat"
            and finding.get("EndLine") == key[1]
            and finding.get("Secret") == "REDACTED"
        ):
            if key in covered:
                raise ScanError("scanner_evidence_duplicate")
            covered.add(key)
        else:
            raise ScanError("secrets_found_or_unknown_finding")
    if covered != expected:
        raise ScanError("scanner_coverage_incomplete")


def scan_inputs(
    inputs: list[tuple[str, str]], executable: Path, config: Path, deadline: float
) -> int:
    # Preserve original relative paths (and the exact existing path allowlists).
    # Multiple historical versions of a path occupy separate bounded batches.
    batches: list[dict[str, str]] = []
    for name, text in inputs:
        # Strengthen upstream path skips for supported text, never change its rules.
        if (
            "gitleaks.toml" in name
            or name.endswith(".svg")
            or PurePosixPath(name).name == "pnpm-lock.yaml"
        ):
            name = "verified-text-" + hashlib.sha256(name.encode()).hexdigest() + ".txt"
        for batch in batches:
            if (
                name not in batch
                and sum(len(v.encode()) for v in batch.values()) + len(text.encode())
                <= MAX_TEXT
            ):
                batch[name] = text
                break
        else:
            batches.append({name: text})
    for batch in batches:
        if time.monotonic() >= deadline:
            raise ScanError("stage_timeout")
        with tempfile.TemporaryDirectory(prefix="lockin-verified-scan-") as temporary:
            snapshot = Path(temporary)
            expected = set()
            for name, text in batch.items():
                target = snapshot / safe_name(name)
                target.parent.mkdir(parents=True, exist_ok=True)
                probe = (
                    "gh"
                    + "p_"
                    + "".join(
                        secrets.SystemRandom().sample(
                            string.ascii_letters + string.digits, 36
                        )
                    )
                )
                target.write_text(
                    text + "\n# LOCKIN VERIFIED END OF INPUT\n" + probe + "\n",
                    encoding="utf-8",
                    newline="\n",
                )
                expected.add((name, text.count("\n") + 3))
            result = execute(
                [
                    str(executable),
                    "dir",
                    "--config=" + str(config),
                    "--redact=100",
                    "--ignore-gitleaks-allow",
                    "--no-banner",
                    "--no-color",
                    "--exit-code=0",
                    "--report-format=json",
                    "--report-path=-",
                    ".",
                ],
                snapshot,
                timeout=min(PROCESS_SECONDS, deadline - time.monotonic()),
            )
            validate_result(result, expected)
    return len(inputs)


def scan(root: Path, executable: Path) -> dict[str, int]:
    root, executable = root.resolve(), executable.resolve()
    version = execute([str(executable), "version"], root)
    if version.returncode or version.stdout.strip() != b"8.30.1" or version.stderr:
        raise ScanError("scanner_version_invalid")
    config = root / ".gitleaks.toml"
    result: dict[str, int] = {}
    for stage in ("history", "current"):
        with stage_limit():
            deadline = time.monotonic() + STAGE_SECONDS
            budget = Budget()
            if stage == "history":
                inputs, revisions, count = history_inputs(root, budget)
                result["history_commits"] = count
            else:
                inputs, hashes = current_inputs(root, budget)
            result[stage + "_text_inputs"] = scan_inputs(
                inputs, executable, config, deadline
            )
            result[stage + "_binary_exclusions"] = budget.binaries
            result[stage + "_existing_config_exclusions"] = (
                budget.existing_config_exclusions
            )
            if stage == "history":
                if git(root, "rev-list", "--all", "--reverse") != revisions:
                    raise ScanError("history_changed")
            else:
                _, current_hashes = current_inputs(root, Budget())
                if current_hashes != hashes:
                    raise ScanError("current_sources_changed")
    return result
