"""Read-only source inspection and safe specification import (no reference execution)."""

import ast
import hashlib
import json
import re
import stat
import zipfile
from importlib import import_module
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree as ET

# PyYAML is already installed through the locked toolchain; no new dependency.
# Import dynamically because its optional typing stubs are not installed.
yaml = import_module("yaml")

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs/specifications/original"
NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def write(path, content):
    target = ROOT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="\n")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def archive_entries(path):
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        if sum(e.file_size for e in entries) >= 100_000_000:
            raise ValueError("Archive exceeds uncompressed size bound")
        seen = set()
        files = set()
        for entry in entries:
            # ZipInfo.filename is normalized on Windows; inspect the raw name too.
            name = entry.orig_filename
            parts = PurePosixPath(name).parts
            reserved = {"con", "prn", "aux", "nul"} | {
                f"{prefix}{i}" for prefix in ("com", "lpt") for i in range(1, 10)
            }
            unsafe = (
                not parts
                or entry.filename != name
                or name.startswith("/")
                or "\\" in name
                or any(
                    p in {".", ".."}
                    or ":" in p
                    or p.endswith((".", " "))
                    or p.split(".", 1)[0].casefold() in reserved
                    or any(ord(c) < 32 for c in p)
                    for p in parts
                )
                or stat.S_ISLNK(entry.external_attr >> 16)
                or stat.S_IFMT(entry.external_attr >> 16)
                not in {0, stat.S_IFREG, stat.S_IFDIR}
                or entry.flag_bits & 1
                or name.casefold() in seen
            )
            if unsafe:
                raise ValueError("Unsafe archive member")
            seen.add(name.casefold())
            if not entry.is_dir():
                files.add(name.casefold())
        for entry in entries:
            if any(
                str(parent).casefold() in files
                for parent in PurePosixPath(entry.filename).parents
                if str(parent) != "."
            ):
                raise ValueError("Archive file/directory collision")
        if archive.testzip() is not None:
            raise ValueError("Archive CRC failure")
        # Every member is preflighted before yielding any content for extraction.
        for entry in entries:
            yield entry, archive.read(entry)


def convert_docx(path):
    entries = {e.filename: data for e, data in archive_entries(path)}
    root = ET.fromstring(entries["word/document.xml"])

    def paragraph(el):
        return "".join(t.text or "" for t in el.findall(".//w:t", NS))

    lines = []
    blocks = []
    for index, el in enumerate(root.find("w:body", NS), 1):
        tag = el.tag.split("}")[-1]
        if tag == "p":
            value = paragraph(el)
            if not value:
                continue
            style = el.find("w:pPr/w:pStyle", NS)
            style = style.get(f"{{{NS['w']}}}val", "") if style is not None else ""
            prefix = (
                "#" * int(style[-1]) + " "
                if re.fullmatch(r"Heading[1-6]", style)
                else ""
            )
            lines.extend([f"<!-- source block {index} -->", prefix + value, ""])
            blocks.append({"block": index, "style": style, "text": value})
        elif tag == "tbl":
            rows = [
                [
                    paragraph(cell).replace("|", "\\|")
                    for cell in row.findall("w:tc", NS)
                ]
                for row in el.findall("w:tr", NS)
            ]
            if rows:
                width = max(map(len, rows))
                rows = [r + [""] * (width - len(r)) for r in rows]
                lines.extend(
                    [
                        f"<!-- source table block {index} -->",
                        "| " + " | ".join(rows[0]) + " |",
                        "| " + " | ".join(["---"] * width) + " |",
                    ]
                )
                lines.extend("| " + " | ".join(r) + " |" for r in rows[1:])
                lines.append("")
                blocks.append({"block": index, "rows": rows})
    return "\n".join(lines), blocks, entries


def main():
    inventory = []
    for path in sorted(SOURCE.iterdir()):
        data = path.read_bytes()
        inventory.append(
            {"filename": path.name, "bytes": len(data), "sha256": digest(data)}
        )
    manifest = ROOT / "docs/specifications/source-manifest.json"
    if manifest.exists():
        if json.loads(manifest.read_text(encoding="utf-8")) != inventory:
            raise ValueError("Original source integrity mismatch; refusing import")
        print("All original sources match the retained SHA-256 manifest.")
        print("Import already exists; use verify_specifications.py for validation.")
        return
    write(
        "docs/specifications/source-manifest.json",
        json.dumps(inventory, indent=2) + "\n",
    )
    for filename, destination in [
        ("LockIn_PRD_v1.0.docx", "docs/product/PRD.md"),
        ("LockIn_SDD_v1.0.docx", "docs/architecture/SDD.md"),
        (
            "LockIn_Competitor_Research_and_USP.docx",
            "docs/research/competitor-analysis.md",
        ),
    ]:
        markdown, blocks, entries = convert_docx(SOURCE / filename)
        write(
            destination,
            f"# Source transcription: {filename}\n\nImported v1.0 reference; source block locators retained. Implementation status and precedence: [documentation index](../README.md).\n\n"
            + markdown,
        )
        write(
            "docs/specifications/converted/" + filename + ".json",
            json.dumps(blocks, ensure_ascii=False, indent=2) + "\n",
        )
        extras = {
            k: len(v)
            for k, v in entries.items()
            if k.startswith("word/media/")
            or any(
                x in k for x in ("footnote", "endnote", "comment", "header", "footer")
            )
        }
        print(filename, "blocks", len(blocks), "extras", extras)
    extracted = []
    for entry, data in archive_entries(SOURCE / "LockIn_Design_System_v1.0.zip"):
        if entry.is_dir():
            continue
        destination = ROOT / "docs/design/reference" / entry.filename
        assert destination.resolve().is_relative_to(
            (ROOT / "docs/design/reference").resolve()
        )
        if destination.exists():
            assert destination.read_bytes() == data, "Refusing overwrite"
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
        extracted.append(
            {"path": entry.filename, "bytes": len(data), "sha256": digest(data)}
        )
    write(
        "docs/specifications/archive-manifest.json",
        json.dumps(extracted, indent=2) + "\n",
    )
    api = yaml.safe_load((SOURCE / "openapi.yaml").read_text(encoding="utf-8"))
    operations = []
    for route, item in api["paths"].items():
        for method, operation in item.items():
            if method in {
                "get",
                "put",
                "post",
                "patch",
                "delete",
                "head",
                "options",
                "trace",
            }:
                operations.append(
                    {
                        "method": method.upper(),
                        "path": route,
                        "operation_id": operation["operationId"],
                        "domain": ", ".join(operation.get("tags", [])),
                        "actor": operation.get("x-actor"),
                        "phase": operation.get("x-release"),
                        "summary": operation.get("summary"),
                        "status": "planned",
                    }
                )
    write("contracts/operation-registry.json", json.dumps(operations, indent=2) + "\n")
    refs = []

    def walk(value):
        if isinstance(value, dict):
            if "$ref" in value:
                ref = value["$ref"]
                refs.append(ref)
                assert ref.startswith("#/"), "External reference"
                target = api
                for part in ref[2:].split("/"):
                    target = target[part.replace("~1", "/").replace("~0", "~")]
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(api)
    assert len({o["operation_id"] for o in operations}) == len(operations)
    for route, item in api["paths"].items():
        for method, op in item.items():
            if method.upper() not in {o["method"] for o in operations}:
                continue
            params = item.get("parameters", []) + op.get("parameters", [])
            for name in re.findall(r"\{([^}]+)\}", route):
                assert any(
                    p.get("name") == name
                    and p.get("in") == "path"
                    and p.get("required") is True
                    for p in params
                )
            assert op.get("responses")
    sql = (SOURCE / "schema.sql").read_text(encoding="utf-8")
    tables = []
    for match in re.finditer(r"CREATE TABLE (\w+)\s*\((.*?)\n\);", sql, re.DOTALL):
        name, body = match.groups()
        prefix = sql[: match.start()]
        comment = re.findall(r"-- ([^\n]*)", prefix)[-1]
        refs_table = re.findall(r"REFERENCES\s+(\w+)\s*\(([^)]+)\)", body)
        indexes = re.findall(
            r"CREATE (?:UNIQUE )?INDEX[^;]+\bON\s+" + name + r"\b[^;]*;", sql
        )
        tables.append(
            {
                "table": name,
                "domain_purpose": comment,
                "definition": body.strip(),
                "foreign_keys": refs_table,
                "indexes": indexes,
                "owner": "planned lockin_migrator; domain service unresolved",
                "isolation": "user_id or transitive ownership must be enforced; public catalog projection separately reviewed",
                "retention": "DATABASE.md lifecycle proposal; deletion SLA unresolved",
                "vector": re.findall(r"vector\(\d+\)", body),
                "migration_dependencies": sorted(
                    {r[0] for r in refs_table if r[0] != name}
                ),
            }
        )
    names = {t["table"] for t in tables}
    assert all(parent in names for t in tables for parent, _ in t["foreign_keys"])
    write("database/schemas/entity-registry.json", json.dumps(tables, indent=2) + "\n")
    ast.parse((SOURCE / "intelligence_reference.py").read_text(encoding="utf-8"))
    summary = {
        "sources": len(inventory),
        "tables": len(tables),
        "paths": len(api["paths"]),
        "operations": len(operations),
        "schemas": len(api["components"]["schemas"]),
        "internal_refs_resolved": len(refs),
        "archive_files": len(extracted),
        "logo_identical": (SOURCE / inventory[0]["filename"]).read_bytes()
        == (SOURCE / "LockIn_Logo.png").read_bytes(),
        "previews_identical": (SOURCE / "LockIn_UI_Preview.png").read_bytes()
        == (SOURCE / "LockIn_UI_Dark_Preview.png").read_bytes(),
    }
    write(
        "docs/specifications/audit-summary.json", json.dumps(summary, indent=2) + "\n"
    )
    print(json.dumps(summary, indent=2))
    print("Archive:", [e["path"] for e in extracted])


if __name__ == "__main__":
    main()
