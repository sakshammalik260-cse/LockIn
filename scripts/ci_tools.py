"""Run verified upstream security/Actions tools without global installation."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import platform
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile
from pathlib import Path

from scripts.secret_scan import ScanError, scan

ROOT = Path(__file__).resolve().parents[1]


def tool(name: str) -> Path:
    config = json.loads((ROOT / ".github/ci-tools.json").read_text(encoding="utf-8"))[
        name
    ]
    asset = config["assets"][f"{platform.system()}-{platform.machine()}"]
    executable = name + (".exe" if os.name == "nt" else "")
    destination = ROOT / ".ci-tools" / (name + "-" + config["version"])
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / executable
    # Always verify downloaded archive contents; do not trust a mutable executable cache.
    url = f"https://github.com/{config['repository']}/releases/download/v{config['version']}/{asset['file']}"
    with urllib.request.urlopen(url, timeout=60) as response:
        archive = response.read()
    if hashlib.sha256(archive).hexdigest() != asset["sha256"]:
        raise RuntimeError("Upstream tool archive checksum mismatch")
    if asset["file"].endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            binary = bundle.read(executable)
    else:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as bundle:
            member = bundle.extractfile(executable)
            if member is None:
                raise RuntimeError("Expected tool executable missing")
            binary = member.read()
    # Extract exactly the expected file; archive paths/symlinks are never extracted.
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o755)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(binary)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["workflows", "secrets"])
    args = parser.parse_args()
    if args.command == "secrets":
        try:
            result = scan(ROOT, tool("gitleaks"))
        except (ScanError, OSError, ValueError, subprocess.SubprocessError):
            # Do not emit raw scanner output, secret-bearing paths or exception text.
            print(
                "Secret gate failed: required scanning did not complete cleanly.",
                flush=True,
            )
            raise SystemExit(1) from None
        print(
            "Verified secret coverage: " + json.dumps(result, sort_keys=True),
            flush=True,
        )
        return
    if args.command == "workflows":
        command = [str(tool("actionlint")), "-color"]
        if shutil.which("shellcheck") is None:
            command.append("-shellcheck=")
            print(
                "ShellCheck is unavailable; actionlint YAML/expression checks still run.",
                flush=True,
            )
    subprocess.run(command, cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
