"""NFR-01/03: mock failures and real pinned-scanner completion regressions.

Also runs with stdlib unittest on Linux; no pytest-only fixtures or new packages.
Synthetic Git objects/refs exist only inside TemporaryDirectory, never main Git.
"""

import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from scripts import ci_tools
from scripts import secret_scan as gate


def synthetic_secret() -> str:
    return (
        "gh"
        + "p_"
        + hashlib.sha256(b"not-a-real-token-regression-only").hexdigest()[:36]
    )


def archive(entries: dict[str, bytes]) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for name, data in entries.items():
            bundle.writestr(name, data)
    return output.getvalue()


def evidence(files=(("a.txt", 2),), *, code=0, logs=b"INF completed"):
    return subprocess.CompletedProcess(
        [],
        code,
        json.dumps(
            [
                {
                    "File": name,
                    "StartLine": line,
                    "EndLine": line,
                    "RuleID": "github-pat",
                    "Secret": "REDACTED",
                }
                for name, line in files
            ]
        ).encode(),
        logs,
    )


class FailClosedUnitTests(unittest.TestCase):
    def test_valid_completion_evidence(self):
        gate.validate_result(evidence(), {("a.txt", 2)})

    def test_zero_exit_source_error(self):
        with self.assertRaises(gate.ScanError):
            gate.validate_result(
                evidence(code=0, logs=b"ERR source failed; no leaks found"),
                {("a.txt", 2)},
            )

    def test_zero_exit_is_not_clean_completion(self):
        with self.assertRaises(gate.ScanError):
            gate.validate_result(evidence((), code=0), {("a.txt", 2)})

    def test_partial_after_successful_processing(self):
        with self.assertRaisesRegex(gate.ScanError, "coverage_incomplete"):
            gate.validate_result(evidence(), {("a.txt", 2), ("b.txt", 2)})

    def test_source_error_even_with_all_probes(self):
        with self.assertRaisesRegex(gate.ScanError, "source_error"):
            gate.validate_result(
                evidence(logs=b"ERR source read failed"), {("a.txt", 2)}
            )

    def test_unexpected_skip(self):
        with self.assertRaisesRegex(gate.ScanError, "source_error"):
            gate.validate_result(
                evidence(logs=b"WRN skipping archive: unsupported"), {("a.txt", 2)}
            )

    def test_nonzero_or_terminated_scanner(self):
        for code in (2, -9):
            with self.subTest(code=code), self.assertRaises(gate.ScanError):
                gate.validate_result(evidence(code=code), {("a.txt", 2)})

    def test_missing_malformed_or_duplicate_evidence(self):
        for raw in (b"", b"null", b"{}", b"[{}]", b"not json", b'[{"File":[]}]', b"[]"):
            with self.subTest(raw=raw), self.assertRaises(gate.ScanError):
                result = evidence()
                result.stdout = raw
                gate.validate_result(result, {("a.txt", 2)})
        with self.assertRaises(gate.ScanError):
            gate.validate_result(evidence((("a.txt", 2), ("a.txt", 2))), {("a.txt", 2)})

    def test_unexpected_finding_is_failure(self):
        with self.assertRaisesRegex(gate.ScanError, "secrets_found"):
            gate.validate_result(evidence((("a.txt", 1), ("a.txt", 2))), {("a.txt", 2)})

    def test_git_failure_is_checked_independently(self):
        result = subprocess.CompletedProcess([], 128, b"", b"synthetic failure")
        with (
            patch.object(gate, "execute", return_value=result),
            self.assertRaises(gate.ScanError),
        ):
            gate.git(Path.cwd(), "rev-list", "--all")

    def test_batch_metadata_rejects_invalid_responses(self):
        oid = "a" * 40
        other = "b" * 40
        valid = f"{oid} blob 2\n".encode()
        for response in (
            b"",
            valid[:-1],
            valid + valid,
            f"{oid} missing\n".encode(),
            f"{other} blob 2\n".encode(),
            f"{oid} tree 2\n".encode(),
            f"{oid} blob -1\n".encode(),
            f"{oid} blob 02\n".encode(),
            f"{oid} blob {gate.MAX_BLOB + 1}\n".encode(),
            b"\xff\n",
        ):
            with (
                self.subTest(length=len(response)),
                patch.object(gate, "git", return_value=response),
                self.assertRaises(gate.ScanError),
            ):
                gate._blob_sizes(Path.cwd(), [oid])
        with patch.object(gate, "git", return_value=valid) as git:
            with self.assertRaises(gate.ScanError):
                gate._blob_sizes(Path.cwd(), [oid, other])
            with self.assertRaises(gate.ScanError):
                gate._blob_sizes(Path.cwd(), [oid + "\n"])
            self.assertEqual(git.call_count, 1)

    def test_batch_content_rejects_incorrect_framing_and_digest(self):
        data = b"a\r\n\x00\xff"
        oid = hashlib.sha1(b"blob 5\0" + data).hexdigest()
        header = f"{oid} blob 5\n".encode()
        valid = header + data + b"\n"
        for response in (
            b"",
            valid[:-1],
            valid[:-2],
            valid + b"\n",
            valid + valid,
            valid.replace(b"blob", b"tree"),
            valid.replace(b" 5\n", b" 4\n"),
            b"b" * 40 + valid[40:],
            header + b"abcde\n",
            f"{oid} missing\n".encode(),
            header + data + b"\r\n",
        ):
            with (
                self.subTest(length=len(response)),
                patch.object(gate, "git", return_value=response),
                self.assertRaises(gate.ScanError),
            ):
                list(gate._read_batch(Path.cwd(), [("a", oid)], {oid: 5}))

    def test_batch_process_failure_and_stderr(self):
        for status, errors in ((128, b""), (0, b"synthetic failure")):
            result = subprocess.CompletedProcess([], status, b"", errors)
            with (
                patch.object(gate, "execute", return_value=result),
                self.assertRaisesRegex(gate.ScanError, "git_failed"),
            ):
                gate._blob_sizes(Path.cwd(), ["a" * 40])

    def test_batch_timeout_reaps_child_and_closes_files(self):
        children = []
        streams = []
        original = subprocess.Popen
        temp_file = tempfile.TemporaryFile

        def capture_file():
            stream = temp_file()
            streams.append(stream)
            return stream

        def launch(*args, **kwargs):
            child = original(
                [sys.executable, "-c", "import time; time.sleep(30)"], **kwargs
            )
            children.append(child)
            return child

        token = gate.DEADLINE.set(time.monotonic() + 0.05)
        try:
            with (
                patch.object(tempfile, "TemporaryFile", side_effect=capture_file),
                patch.object(subprocess, "Popen", side_effect=launch),
                self.assertRaisesRegex(gate.ScanError, "subprocess_timeout"),
            ):
                gate._blob_sizes(Path.cwd(), ["a" * 40])
        finally:
            gate.DEADLINE.reset(token)
        self.assertEqual(len(children), 1)
        self.assertIsNotNone(children[0].returncode)
        self.assertEqual(len(streams), 3)
        self.assertTrue(all(stream.closed for stream in streams))

    def test_batch_output_bound_and_near_limit_fallback(self):
        data = b"z" * 80
        oid = hashlib.sha256(b"blob 80\0" + data).hexdigest()
        header = f"{oid} blob 80\n".encode()
        entries = [("a", oid), ("b", oid)]
        for ceiling, content in ((160, header + data + b"\n"), (80, data)):
            with (
                patch.object(gate, "MAX_OUTPUT", ceiling),
                patch.object(
                    gate, "git", side_effect=[header, content, content]
                ) as git,
            ):
                self.assertEqual(
                    list(gate._history_blobs(Path.cwd(), entries)),
                    [("a", data), ("b", data)],
                )
                self.assertEqual(git.call_count, 3)
                self.assertEqual(
                    git.call_args_list[0].kwargs["request"], (oid + "\n").encode()
                )
                self.assertEqual(
                    git.call_args_list[1].args[2],
                    "--batch" if ceiling == 160 else "blob",
                )

    def test_invalid_history_scope(self):
        for scope in ("HEAD", "bad..range", "--all --invalid"):
            with (
                self.subTest(scope=scope),
                self.assertRaisesRegex(gate.ScanError, "scope_invalid"),
            ):
                gate.history_inputs(Path.cwd(), gate.Budget(), scope)

    def test_shallow_history_rejected(self):
        with (
            patch.object(gate, "git", return_value=b"true\n"),
            self.assertRaisesRegex(gate.ScanError, "shallow"),
        ):
            gate.history_inputs(Path.cwd(), gate.Budget())

    def test_unreadable_current_input(self):
        with (
            patch.object(gate, "git", side_effect=[b"required.txt\0", b""]),
            patch.object(Path, "lstat", side_effect=PermissionError),
            self.assertRaisesRegex(gate.ScanError, "unreadable"),
        ):
            gate.current_inputs(Path.cwd(), gate.Budget())

    def test_corrupt_unsupported_and_unsafe_archive(self):
        for data in (
            b"not a zip",
            archive({"../escape.txt": b"clean"}),
            archive({"bad.bin": b"\x00\xff"}),
        ):
            with self.assertRaises(gate.ScanError):
                gate.expand("required.zip", data, gate.Budget())

    def test_nested_archive_depth_and_member_budget(self):
        data = archive({"leaf.txt": b"clean"})
        for _ in range(gate.MAX_DEPTH):
            data = archive({"nested.zip": data})
        with self.assertRaises(gate.ScanError):
            gate.expand("outer.zip", data, gate.Budget())
        with patch.object(gate, "MAX_ENTRIES", 1), self.assertRaises(gate.ScanError):
            gate.expand(
                "outer.zip", archive({"a.txt": b"a", "b.txt": b"b"}), gate.Budget()
            )

    def test_unknown_archive_extra_field_rejected(self):
        with self.assertRaises(gate.ScanError):
            gate.validate_zip_extra(b"\xff\xff\x01\x00x")

    def test_archive_size_and_compression_budget(self):
        with patch.object(gate, "MAX_BLOB", 100), self.assertRaises(gate.ScanError):
            gate.expand("outer.zip", archive({"large.txt": b"a" * 1000}), gate.Budget())
        with patch.object(gate, "MAX_RATIO", 1), self.assertRaises(gate.ScanError):
            gate.expand("outer.zip", archive({"large.txt": b"a" * 1000}), gate.Budget())

    def test_document_conversion_failure(self):
        with self.assertRaisesRegex(gate.ScanError, "unsupported_text_encoding"):
            gate.expand(
                "required.docx",
                archive({"word/document.xml": b"\xff\xfe\x01"}),
                gate.Budget(),
            )

    def test_scanner_execution_timeout_and_termination(self):
        with self.assertRaisesRegex(gate.ScanError, "timeout"):
            gate.execute(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                Path.cwd(),
                timeout=0.05,
            )
        result = gate.execute(
            [sys.executable, "-c", "raise SystemExit(17)"], Path.cwd()
        )
        self.assertEqual(result.returncode, 17)
        with self.assertRaises(gate.ScanError):
            gate.execute([str(Path.cwd() / "no-such-synthetic-executable")], Path.cwd())

    def test_temp_snapshot_cleaned_on_failure_and_success(self):
        paths = []

        def runner(args, cwd, **kwargs):
            paths.append(cwd)
            if len(paths) == 1:
                raise gate.ScanError("synthetic_failure")
            return evidence((("a.txt", 3),))

        with patch.object(gate, "execute", side_effect=runner):
            with self.assertRaises(gate.ScanError):
                gate.scan_inputs(
                    [("a.txt", "")],
                    Path("unused"),
                    Path("unused"),
                    time.monotonic() + 10,
                )
            gate.scan_inputs(
                [("a.txt", "")], Path("unused"), Path("unused"), time.monotonic() + 10
            )
        self.assertTrue(all(not p.exists() for p in paths))

    def test_each_stage_failure_fails_gate(self):
        version = subprocess.CompletedProcess([], 0, b"8.30.1\n", b"")
        for failing_stage in (0, 1):
            with (
                self.subTest(stage=failing_stage),
                patch.object(gate, "execute", return_value=version),
                patch.object(gate, "history_inputs", return_value=([], b"", 0)),
                patch.object(gate, "current_inputs", return_value=([], {})),
                patch.object(gate, "git", return_value=b""),
                patch.object(
                    gate,
                    "scan_inputs",
                    side_effect=[gate.ScanError("failed")]
                    if failing_stage == 0
                    else [0, gate.ScanError("failed")],
                ),
                self.assertRaises(gate.ScanError),
            ):
                gate.scan(Path.cwd(), Path("unused"))

    def test_cli_redacts_failure_diagnostics(self):
        secret = synthetic_secret()
        output = io.StringIO()
        with (
            patch.object(sys, "argv", ["ci_tools", "secrets"]),
            patch.object(ci_tools, "tool", return_value=Path("unused")),
            patch.object(ci_tools, "scan", side_effect=gate.ScanError(secret)),
            contextlib.redirect_stdout(output),
            self.assertRaises(SystemExit) as raised,
        ):
            ci_tools.main()
        self.assertEqual(raised.exception.code, 1)
        self.assertTrue(
            secret not in output.getvalue(), "redaction failed; value omitted"
        )


class RealPinnedScannerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configured = os.environ.get("LOCKIN_SECRET_SCANNER")
        cls.executable = (
            Path(configured).resolve()
            if configured
            else ci_tools.tool("gitleaks").resolve()
        )

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="lockin-secret-regression-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.env = {
            **os.environ,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_AUTHOR_NAME": "Synthetic",
            "GIT_AUTHOR_EMAIL": "synthetic@example.invalid",
            "GIT_COMMITTER_NAME": "Synthetic",
            "GIT_COMMITTER_EMAIL": "synthetic@example.invalid",
        }
        self.git("init", "--quiet")
        self.config = (ci_tools.ROOT / ".gitleaks.toml").read_bytes()
        (self.root / ".gitleaks.toml").write_bytes(self.config)

    def git(self, *args, data=None):
        result = subprocess.run(
            ["git", *args],
            cwd=self.root,
            env=self.env,
            input=data,
            capture_output=True,
            check=False,
            timeout=10,
        )
        if result.returncode:
            self.fail("synthetic Git setup failed; diagnostics withheld")
        return result.stdout.strip()

    def commit_objects(self, files, *, ref="refs/heads/main", parent=None):
        entries = []
        for name, data in sorted(files.items()):
            oid = self.git("hash-object", "-w", "--stdin", data=data).decode()
            entries.append(f"100644 blob {oid}\t{name}\n")
        tree = self.git("mktree", data="".join(entries).encode()).decode()
        parents = ("-p", parent) if parent else ()
        commit = self.git(
            "commit-tree", tree, *parents, "-m", "Synthetic regression"
        ).decode()
        self.git("update-ref", ref, commit)

    def test_history_batch_matches_legacy_inputs(self):
        original = {
            "deleted.txt": b"historic only\r\n",
            "empty.txt": b"",
            "duplicate.txt": b"shared bytes\n",
            "image.png": b"\x89PNG\r\n\x1a\n\x00\xff\r\n",
            "unicode-\u03bb.txt": "synthetic \u03bb\n".encode(),
            "large.txt": b"synthetic line\n" * 100000,
        }
        self.commit_objects(original)
        parent = self.git("rev-parse", "refs/heads/main").decode()
        self.commit_objects(
            {"duplicate.txt": original["duplicate.txt"], "empty.txt": b"next"},
            parent=parent,
        )
        self.commit_objects(
            {"other.txt": original["duplicate.txt"]},
            ref="refs/heads/other",
            parent=parent,
        )
        revisions = gate.git(self.root, "rev-list", "--all", "--reverse")
        pairs = set()
        for commit in revisions.splitlines():
            tree = gate.git(self.root, "ls-tree", "-rz", "--full-tree", commit.decode())
            for entry in tree.split(b"\0"):
                if entry:
                    header, name = entry.split(b"\t", 1)
                    pairs.add((name.decode(), header.split()[2].decode()))
        legacy = []
        old_budget = gate.Budget()
        for name, oid in sorted(pairs):
            size = int(gate.git(self.root, "cat-file", "-s", oid))
            data = gate.git(self.root, "cat-file", "blob", oid)
            self.assertEqual(len(data), size)
            legacy.extend(gate.expand(name, data, old_budget))
        new_budget = gate.Budget()
        with patch.object(gate, "git", wraps=gate.git) as git:
            inputs, observed, count = gate.history_inputs(self.root, new_budget)
        self.assertEqual((inputs, observed, count), (legacy, revisions, 3))
        self.assertEqual(new_budget, old_budget)
        self.assertEqual(new_budget.binaries, 1)
        self.assertEqual(
            [call.args[2] for call in git.call_args_list if call.args[1] == "cat-file"],
            ["--batch-check", "--batch"],
        )
        self.assertIn(("deleted.txt", "historic only\n"), inputs)
        self.assertIn(("other.txt", "shared bytes\n"), inputs)

    def test_missing_history_blob_fails_closed(self):
        oid = self.git(
            "hash-object", "--stdin", data=b"synthetic missing blob"
        ).decode()
        tree = self.git(
            "mktree", "--missing", data=f"100644 blob {oid}\tmissing.txt\n".encode()
        ).decode()
        commit = self.git("commit-tree", tree, "-m", "Synthetic missing blob").decode()
        self.git("update-ref", "refs/heads/main", commit)
        with self.assertRaisesRegex(gate.ScanError, "git_metadata_invalid"):
            gate.history_inputs(self.root, gate.Budget())

    def test_history_reference_change_after_batch(self):
        self.commit_objects({"initial.txt": b"initial"})
        original = gate._history_blobs

        def read_and_change(root, versions):
            yield from original(root, versions)
            self.commit_objects({"new.txt": b"changed"}, ref="refs/heads/new")

        with (
            patch.object(gate, "_history_blobs", side_effect=read_and_change),
            self.assertRaisesRegex(gate.ScanError, "history_changed"),
        ):
            gate.history_inputs(self.root, gate.Budget())

    def test_clean_scan_and_legitimately_empty_history(self):
        (self.root / "clean.txt").write_text(
            "clean synthetic content\n", encoding="utf-8"
        )
        result = gate.scan(self.root, self.executable)
        self.assertEqual(result["history_commits"], 0)
        self.assertEqual(result["current_text_inputs"], 1)
        self.assertEqual(result["current_existing_config_exclusions"], 1)

    def test_real_clean_nonempty_history(self):
        self.commit_objects({"clean.txt": b"historical synthetic text\n"})
        self.assertEqual(gate.scan(self.root, self.executable)["history_commits"], 1)

    def test_real_current_secret_detection_is_redacted(self):
        (self.root / "required.txt").write_text(synthetic_secret(), encoding="utf-8")
        with self.assertRaises(gate.ScanError) as caught:
            gate.scan(self.root, self.executable)
        self.assertTrue(
            synthetic_secret() not in str(caught.exception),
            "redaction failed; value omitted",
        )

    def test_real_all_refs_history_detects_non_head_secret(self):
        self.commit_objects(
            {"hidden.txt": synthetic_secret().encode()}, ref="refs/heads/side"
        )
        self.commit_objects({"clean.txt": b"clean main history\n"})
        with self.assertRaisesRegex(gate.ScanError, "secrets_found"):
            gate.scan(self.root, self.executable)

    def test_real_docx_secret_detected(self):
        (self.root / "required.docx").write_bytes(
            archive(
                {"word/document.xml": ("<w>" + synthetic_secret() + "</w>").encode()}
            )
        )
        with self.assertRaisesRegex(gate.ScanError, "secrets_found"):
            gate.scan(self.root, self.executable)

    def test_real_split_docx_text_detected(self):
        token = synthetic_secret()
        document = (
            "<doc><run>" + token[:20] + "</run><run>" + token[20:] + "</run></doc>"
        ).encode()
        (self.root / "required.docx").write_bytes(
            archive({"word/document.xml": document})
        )
        with self.assertRaisesRegex(gate.ScanError, "secrets_found"):
            gate.scan(self.root, self.executable)

    def test_real_document_conversion_failure(self):
        (self.root / "required.docx").write_bytes(
            archive({"word/document.xml": b"<unclosed>"})
        )
        with self.assertRaisesRegex(gate.ScanError, "document_conversion_failed"):
            gate.scan(self.root, self.executable)

    def test_upstream_converter_failure_and_raw_blob_inspection(self):
        attributes = b"*.docx diff=synthetic\n"
        document = archive({"word/document.xml": b"<doc>clean synthetic fixture</doc>"})
        (self.root / ".gitattributes").write_bytes(attributes)
        (self.root / "required.docx").write_bytes(document)
        self.commit_objects({".gitattributes": attributes, "required.docx": document})
        with patch.dict(
            os.environ,
            {
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": "diff.synthetic.textconv",
                "GIT_CONFIG_VALUE_0": sys.executable + ' -c "raise SystemExit(42)"',
            },
        ):
            result = gate.execute(
                [
                    str(self.executable),
                    "git",
                    "--config=" + str(self.root / ".gitleaks.toml"),
                    "--no-banner",
                    "--redact=100",
                    "--log-opts=--all",
                    ".",
                ],
                self.root,
            )
            self.assertEqual(result.returncode, 0)
            self.assertTrue(b"ERR" in result.stderr)
            # Hardened history never invokes Git textconv or executes source inputs.
            self.assertEqual(
                gate.scan(self.root, self.executable)["history_commits"], 1
            )

    def test_real_nested_zip_secret_detected(self):
        (self.root / "required.zip").write_bytes(
            archive(
                {"nested.zip": archive({"required.txt": synthetic_secret().encode()})}
            )
        )
        with self.assertRaisesRegex(gate.ScanError, "secrets_found"):
            gate.scan(self.root, self.executable)

    def test_real_zip_comment_secret_detected(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as bundle:
            bundle.writestr("clean.txt", b"clean")
            bundle.comment = synthetic_secret().encode()
        (self.root / "required.zip").write_bytes(data.getvalue())
        with self.assertRaisesRegex(gate.ScanError, "secrets_found"):
            gate.scan(self.root, self.executable)

    def test_approved_archive_exception_does_not_hide_another_secret(self):
        path = "docs/specifications/original/LockIn_Design_System_v1.0.zip.contents/lockin_design_v1/DESIGN_SYSTEM.md"
        public_label = "ke" + "y: " + "accessible editor, " + "run/submit/cancel;\n"
        deadline = time.monotonic() + 30
        gate.scan_inputs(
            [(path, public_label)],
            self.executable,
            self.root / ".gitleaks.toml",
            deadline,
        )
        with self.assertRaisesRegex(gate.ScanError, "secrets_found"):
            gate.scan_inputs(
                [(path, public_label + synthetic_secret())],
                self.executable,
                self.root / ".gitleaks.toml",
                deadline,
            )

    def test_real_corrupted_document_fails(self):
        (self.root / "required.docx").write_bytes(b"corrupted synthetic document")
        with self.assertRaises(gate.ScanError):
            gate.scan(self.root, self.executable)

    def test_upstream_invalid_git_false_success_and_hardened_rejection(self):
        self.commit_objects({"clean.txt": b"clean"})
        result = gate.execute(
            [
                str(self.executable),
                "git",
                "--config=" + str(self.root / ".gitleaks.toml"),
                "--no-banner",
                "--redact=100",
                "--log-opts=--invalid-lockin-option",
                ".",
            ],
            self.root,
        )
        self.assertEqual(result.returncode, 0)
        self.assertTrue(b"ERR" in result.stderr)
        with self.assertRaises(gate.ScanError):
            gate.history_inputs(self.root, gate.Budget(), "--invalid-lockin-option")


if __name__ == "__main__":
    unittest.main()
