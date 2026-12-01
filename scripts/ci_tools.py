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
import tempfile
import urllib.request
import zipfile
from pathlib import Path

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
    if args.command == "workflows":
        command = [str(tool("actionlint")), "-color"]
        if shutil.which("shellcheck") is None:
            command.append("-shellcheck=")
            print(
                "ShellCheck is unavailable; actionlint YAML/expression checks still run.",
                flush=True,
            )
    else:
        command = [
            str(tool("gitleaks")),
            "git",
            "--redact=100",
            "--config=.gitleaks.toml",
            "--ignore-gitleaks-allow",
            "--no-banner",
            "--log-opts=--all",
            ".",
        ]
    subprocess.run(command, cwd=ROOT, check=True)
    if args.command == "secrets":
        # Scan pending versionable changes too, never the ignored local environment.
        candidates = (
            subprocess.check_output(
                ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
                cwd=ROOT,
            )
            .decode("utf-8")
            .split("\0")
        )
        with tempfile.TemporaryDirectory(prefix="lockin-secret-source-") as temporary:
            snapshot = Path(temporary).resolve()
            if snapshot.parent != Path(tempfile.gettempdir()).resolve():
                raise RuntimeError("Unexpected secret-scan snapshot location")
            for name in filter(None, candidates):
                source = ROOT / name
                if not source.exists() and not source.is_symlink():
                    continue
                destination = snapshot / name
                if not destination.resolve().is_relative_to(snapshot):
                    raise RuntimeError("Unsafe source snapshot path")
                destination.parent.mkdir(parents=True, exist_ok=True)
                if source.is_symlink():
                    destination.write_text(os.readlink(source), encoding="utf-8")
                elif source.is_file() and source.resolve().is_relative_to(ROOT):
                    shutil.copyfile(source, destination)
                else:
                    raise RuntimeError("Refusing external source file")
            subprocess.run(
                [
                    command[0],
                    "dir",
                    "--config=" + str(ROOT / ".gitleaks.toml"),
                    "--ignore-gitleaks-allow",
                    "--redact=100",
                    "--no-banner",
                    ".",
                ],
                cwd=snapshot,
                check=True,
            )


if __name__ == "__main__":
    main()
