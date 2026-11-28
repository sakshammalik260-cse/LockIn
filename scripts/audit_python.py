"""Inspect all locked registry packages against the public OSV advisory database."""

from __future__ import annotations

import json
import sys
import tomllib
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def inspect_results(
    packages: list[dict[str, Any]], results: object
) -> list[dict[str, Any]]:
    if not isinstance(results, list) or len(results) != len(packages):
        raise ValueError("Incomplete advisory response")
    findings = []
    for package, result in zip(packages, results, strict=True):
        if not isinstance(result, dict) or result.get("next_page_token"):
            raise ValueError("Invalid or truncated advisory response")
        vulnerabilities = result.get("vulns", [])
        if not isinstance(vulnerabilities, list):
            raise TypeError("Invalid advisory list")
        if vulnerabilities:
            ids = [item["id"] for item in vulnerabilities]
            findings.append(
                {
                    "name": package["name"],
                    "version": package["version"],
                    "advisories": ids,
                }
            )
    return findings


def audit() -> int:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    packages = [
        package
        for package in lock["package"]
        if package.get("source", {}).get("registry")
    ]
    if not packages:
        raise ValueError("No locked registry packages found")
    request = urllib.request.Request(
        "https://api.osv.dev/v1/querybatch",
        data=json.dumps(
            {
                "queries": [
                    {
                        "package": {"name": package["name"], "ecosystem": "PyPI"},
                        "version": package["version"],
                    }
                    for package in packages
                ]
            }
        ).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.load(response)
    findings = inspect_results(packages, payload["results"])
    report = {
        "source": "https://osv.dev",
        "packages_checked": len(packages),
        "findings": findings,
    }
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports/python-audit.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"OSV: {len(packages)} locked packages checked; {len(findings)} packages with advisories"
    )
    for finding in findings:
        print(
            f"{finding['name']}=={finding['version']}: {', '.join(finding['advisories'])}"
        )
    return 1 if findings else 0


def main() -> None:
    try:
        status = audit()
    except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError):
        print(
            "Python advisory inspection failed or returned incomplete data; the gate cannot pass.",
            file=sys.stderr,
        )
        status = 2
    raise SystemExit(status)


if __name__ == "__main__":
    main()
