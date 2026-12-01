"""Portable backend gates and fail-closed JUnit validation."""

from __future__ import annotations

import argparse
import shlex
import subprocess
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def verify_junit(path: Path, *, minimum: int = 1) -> int:
    cases = list(ET.parse(path).getroot().iter("testcase"))
    if len(cases) < minimum:
        raise RuntimeError(
            f"Expected at least {minimum} test results, found {len(cases)}"
        )
    for case in cases:
        if any(case.find(tag) is not None for tag in ("skipped", "failure", "error")):
            raise RuntimeError(
                "JUnit gate requires every selected test to pass, with no skips"
            )
    print(f"JUnit gate: {len(cases)} passed, no skips", flush=True)
    return len(cases)


def run(arguments: list[str]) -> None:
    print("+ " + shlex.join(arguments), flush=True)
    subprocess.run(arguments, cwd=ROOT, check=True)


def backend() -> None:
    version = (ROOT / ".python-version").read_text().strip()
    if ".".join(map(str, sys.version_info[:3])) != version:
        raise RuntimeError("Python does not match .python-version")
    (ROOT / "reports").mkdir(exist_ok=True)
    for arguments in [
        ["uv", "lock", "--check"],
        ["uv", "sync", "--check", "--locked", "--package", "lockin-api"],
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "apps/api",
            "database/migrations",
            "scripts",
            "tests/engineering",
        ],
        [
            sys.executable,
            "-m",
            "ruff",
            "format",
            "--check",
            "apps/api",
            "database/migrations",
            "scripts",
            "tests/engineering",
        ],
        [
            sys.executable,
            "-m",
            "mypy",
            "--config-file",
            "pyproject.toml",
            "apps/api/src",
            "apps/api/tests",
            "database/migrations",
            "scripts",
            "tests/engineering",
        ],
        [
            sys.executable,
            "-m",
            "pytest",
            "-c",
            "apps/api/pyproject.toml",
            "apps/api/tests",
            "tests/engineering",
            "-m",
            "not integration",
            "-W",
            "error",
            "-p",
            "no:cacheprovider",
            "--basetemp",
            str(Path(tempfile.gettempdir()) / ("lockin-unit-" + uuid.uuid4().hex)),
            "--junitxml=reports/unit.xml",
            "--tb=short",
        ],
    ]:
        run(arguments)
    verify_junit(ROOT / "reports/unit.xml")
    run(["uv", "pip", "check", "--python", sys.executable])
    run([sys.executable, "-m", "scripts.audit_python"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["backend", "junit"])
    parser.add_argument("--report", type=Path, default=ROOT / "reports/integration.xml")
    parser.add_argument("--minimum", type=int, default=5)
    args = parser.parse_args()
    if args.command == "backend":
        backend()
    else:
        verify_junit(args.report, minimum=args.minimum)


if __name__ == "__main__":
    main()
