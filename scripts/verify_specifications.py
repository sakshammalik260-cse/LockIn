"""Validate Task 004 documentation without executing any reference contents."""

import csv
import hashlib
import json
import re
import struct
import zlib
from collections import Counter
from importlib import import_module
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET

from fastapi.openapi.models import OpenAPI

from scripts.specification_audit import ROOT, SOURCE, archive_entries, convert_docx


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def validate():
    results = {}
    manifest = json.loads(
        (ROOT / "docs/specifications/source-manifest.json").read_text(encoding="utf-8")
    )
    require(len(manifest) == 17, "Source inventory count")
    require(
        {p.name for p in SOURCE.iterdir()} == {m["filename"] for m in manifest},
        "Source set changed",
    )
    for item in manifest:
        data = (SOURCE / item["filename"]).read_bytes()
        require(
            len(data) == item["bytes"] and sha(data) == item["sha256"],
            "Source integrity",
        )
    results["original_sources_verified"] = len(manifest)
    design_entries = list(archive_entries(SOURCE / "LockIn_Design_System_v1.0.zip"))
    extracted_manifest = json.loads(
        (ROOT / "docs/specifications/archive-manifest.json").read_text()
    )
    for item in extracted_manifest:
        data = (ROOT / "docs/design/reference" / item["path"]).read_bytes()
        require(sha(data) == item["sha256"], "Extracted source changed")
    results["safe_archive_entries_verified"] = len(design_entries)
    results["safe_archive_files_verified"] = sum(
        not e.is_dir() for e, _ in design_entries
    )
    for item in manifest:
        if not item["filename"].endswith(".docx"):
            continue
        _, blocks, _ = convert_docx(SOURCE / item["filename"])
        saved = json.loads(
            (
                ROOT / "docs/specifications/converted" / (item["filename"] + ".json")
            ).read_text(encoding="utf-8")
        )
        require(saved == blocks, "DOCX conversion text/row mismatch")
    results["docx_body_conversions_verified"] = 3
    proto = (SOURCE / "LockIn_UI_Prototype.html").read_bytes()
    require(
        proto
        == (
            ROOT / "docs/design/reference/lockin_design_v1/Reference_Prototype.html"
        ).read_bytes(),
        "Archive prototype differs",
    )
    results["archive_prototype_identical"] = True
    images = {}
    for path in SOURCE.glob("*.png"):
        data = path.read_bytes()
        require(data[:8] == b"\x89PNG\r\n\x1a\n", "PNG signature")
        offset = 8
        while offset < len(data):
            length = struct.unpack(">I", data[offset : offset + 4])[0]
            kind = data[offset + 4 : offset + 8]
            content = data[offset + 8 : offset + 8 + length]
            crc = struct.unpack(">I", data[offset + 8 + length : offset + 12 + length])[
                0
            ]
            require(zlib.crc32(kind + content) == crc, "PNG CRC")
            offset += length + 12
        images[path.name] = dict(
            zip(("width", "height"), struct.unpack(">II", data[16:24]), strict=True)
        )
    results["png_dimensions_crc_verified"] = images

    yaml = import_module("yaml")

    class UniqueLoader(yaml.SafeLoader):
        pass

    def unique_mapping(loader, node):
        pairs = loader.construct_pairs(node)
        mapping = dict(pairs)
        require(len(mapping) == len(pairs), "Duplicate YAML key")
        return mapping

    UniqueLoader.add_constructor("tag:yaml.org,2002:map", unique_mapping)
    api = yaml.load(
        (SOURCE / "openapi.yaml").read_text(encoding="utf-8"), Loader=UniqueLoader
    )
    OpenAPI.model_validate(api)
    refs = []

    def walk(value):
        if isinstance(value, dict):
            if "$ref" in value:
                ref = value["$ref"]
                require(ref.startswith("#/"), "External OpenAPI reference")
                target = api
                for part in ref[2:].split("/"):
                    target = target[part.replace("~1", "/").replace("~0", "~")]
                refs.append(ref)
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(api)
    operations = []
    missing_idempotency = []
    for route, item in api["paths"].items():
        for method, op in item.items():
            if method not in {
                "get",
                "post",
                "put",
                "patch",
                "delete",
                "head",
                "options",
                "trace",
            }:
                continue
            operations.append((route, method, op))
            parameters = item.get("parameters", []) + op.get("parameters", [])
            for name in re.findall(r"\{([^}]+)\}", route):
                require(
                    any(
                        p.get("name") == name
                        and p.get("in") == "path"
                        and p.get("required") is True
                        for p in parameters
                    ),
                    "Missing required path parameter",
                )
            require(bool(op.get("responses")), "Missing responses")
            if method in {"post", "put", "patch", "delete"} and not any(
                p.get("name", "").lower() == "idempotency-key" for p in parameters
            ):
                missing_idempotency.append(method.upper() + " " + route)
    require(
        len({op[2]["operationId"] for op in operations}) == len(operations),
        "Duplicate operation ID",
    )
    results["api"] = {
        "paths": len(api["paths"]),
        "operations": len(operations),
        "schemas": len(api["components"]["schemas"]),
        "resolved_ref_occurrences": len(refs),
        "fastapi_model_validation": "passed; not full OAS semantic validation",
        "mutations_without_idempotency_header": missing_idempotency,
        "public_security_overrides": [
            m.upper() + " " + p for p, m, o in operations if o.get("security") == []
        ],
        "unrestricted_object_schemas": [
            name
            for name, schema in api["components"]["schemas"].items()
            if schema.get("type") == "object" and not schema.get("properties")
        ],
    }

    tables = json.loads((ROOT / "database/schemas/entity-registry.json").read_text())
    sql = (SOURCE / "schema.sql").read_text(encoding="utf-8")
    require(
        len(re.findall(r"CREATE TABLE\s+", sql)) == len(tables) == 61, "Table count"
    )
    names = {t["table"] for t in tables}
    dictionary = (SOURCE / "DATABASE.md").read_text(encoding="utf-8")
    require(
        set(re.findall(r"^\| ([a-z_]+) \|", dictionary, re.MULTILINE)) == names,
        "Data dictionary names",
    )
    require(
        all(p in names for t in tables for p, _ in t["foreign_keys"]),
        "Unresolved table FK",
    )
    diagrams = {}
    for path in SOURCE.glob("*.svg"):
        text = path.read_text(encoding="utf-8")
        require("<!ENTITY" not in text, "SVG entity declaration")
        root = ET.fromstring(text)
        labels = [el.text for el in root.iter() if el.tag.endswith("}text") and el.text]
        diagrams[path.name] = {
            "text_labels": labels,
            "tables_named": sorted(names & set(labels)),
            "external_dtd": "<!DOCTYPE" in text,
        }
    results["database"] = {
        "table_count": len(tables),
        "dictionary_matches": True,
        "diagrams": diagrams,
    }

    trace = list(
        csv.DictReader(
            (ROOT / "docs/specifications/TRACEABILITY.csv").open(
                encoding="utf-8", newline=""
            )
        )
    )
    require(
        len({r["requirement_id"] for r in trace}) == len(trace),
        "Duplicate requirement IDs",
    )
    require(
        all(all(value.strip() for value in r.values()) for r in trace),
        "Empty traceability cell",
    )
    require(
        {r["requirement_id"] for r in trace if r["kind"] == "functional"}
        == {f"FR-{i:02d}" for i in range(1, 31)},
        "FR coverage",
    )
    require(sum(r["kind"] == "non-functional" for r in trace) == 9, "NFR coverage")
    source_blocks = json.loads(
        (ROOT / "docs/specifications/converted/LockIn_PRD_v1.0.docx.json").read_text(
            encoding="utf-8"
        )
    )
    # Every substantive source body block or table is linked; title/heading-only
    # blocks are context rather than counted requirements.
    represented = {
        int(re.search(r"#block-(\d+)", r["original_source"])[1]) for r in trace
    }
    excluded_metadata = {2, 3, 5, 6, 7, 8, 10, 23, 33, 44, 50, 57, 64, 78, 86, 94, 103}
    expected = {
        b["block"]
        for b in source_blocks
        if not b.get("style", "").startswith("Heading")
        and b["block"] not in excluded_metadata
    }
    require(expected <= represented, "Unrepresented substantive PRD block")
    screen_text = (ROOT / "docs/design/screen-registry.md").read_text(encoding="utf-8")
    component_text = (ROOT / "docs/design/component-registry.md").read_text(
        encoding="utf-8"
    )
    require(
        len(re.findall(r"^\| S\d\d ", screen_text, re.MULTILINE)) == 40, "Screen count"
    )
    require(
        len(re.findall(r"^\| C\d\d \|", component_text, re.MULTILINE)) == 20,
        "Component count",
    )
    for row in trace[:30]:
        require(
            row["ui_screen_dependencies"] != "UNRESOLVED", "Missing FR screen coverage"
        )
    results["traceability"] = {
        "rows": len(trace),
        "kinds": dict(Counter(r["kind"] for r in trace)),
        "substantive_prd_blocks_covered": len(expected),
        "functional_screen_coverage": "30/30",
        "implementation_claims": "no product FR implemented",
    }

    token_dir = ROOT / "docs/design/reference/lockin_design_v1"
    tokens = json.loads((token_dir / "tokens.json").read_text())
    require(tokens["light"].keys() == tokens["dark"].keys(), "Theme keys differ")
    css = (token_dir / "tokens.css").read_text(encoding="utf-8")
    css_blocks = re.findall(r"([^{}]+)\{([^{}]+)\}", css)
    for name, token_block in tokens.items():
        body = css_blocks[0 if name == "light" else 1 if name == "dark" else 2][1]
        parsed = dict(re.findall(r"--li-([\w-]+)\s*:\s*([^;]+);", body))
        for key, value in token_block.items():
            require(
                parsed.get(key) == value, "CSS/JSON token mismatch: " + name + "/" + key
            )
    require(
        tokens["light"]["lime"] == tokens["dark"]["lime"] == "#D4F542", "Lime palette"
    )

    def luminance(hex_color):
        rgb = [int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        channels = [
            c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb
        ]
        return sum(
            c * w for c, w in zip(channels, (0.2126, 0.7152, 0.0722), strict=True)
        )

    contrasts = []
    pairs = [
        ("text", "bg"),
        ("text", "surface"),
        ("muted", "surface"),
        ("muted", "bg"),
        ("accent", "surface"),
        ("on-lime", "lime"),
        ("on-primary", "primary"),
        ("control-border", "surface"),
        ("control-border", "bg"),
        ("focus", "surface"),
        ("success", "success-bg"),
        ("warning", "warning-bg"),
        ("danger", "danger-bg"),
        ("info", "info-bg"),
    ]
    for theme in ("light", "dark"):
        for foreground, background in pairs:
            a, b = sorted(
                [
                    luminance(tokens[theme][foreground]),
                    luminance(tokens[theme][background]),
                ]
            )
            ratio = (b + 0.05) / (a + 0.05)
            threshold = 3 if foreground in {"control-border", "focus"} else 4.5
            require(ratio >= threshold, "Selected token contrast below threshold")
            contrasts.append(
                {
                    "theme": theme,
                    "pair": foreground + "/" + background,
                    "ratio": round(ratio, 2),
                    "threshold": threshold,
                }
            )
    results["tokens"] = {
        "values_verified": sum(map(len, tokens.values())),
        "contrast_pairs": contrasts,
    }

    # Only inspect versionable documentation, never local credentials/environment.
    scan_items = []
    for item in manifest:
        path = SOURCE / item["filename"]
        if path.suffix in {".docx", ".zip"}:
            for entry, data in archive_entries(path):
                if Path(entry.filename).suffix.lower() in {
                    ".xml",
                    ".rels",
                    ".md",
                    ".html",
                    ".json",
                    ".css",
                }:
                    scan_items.append(
                        (path.name + "!" + entry.filename, data.decode("utf-8"))
                    )
        elif path.suffix != ".png":
            scan_items.append((path.name, path.read_text(encoding="utf-8")))
    external = {}
    unsafe = {}
    sensitive_hits = []
    patterns = [
        r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----",
        r"AKIA[0-9A-Z]{16}",
        r"AIza[0-9A-Za-z_-]{35}",
        r"gh[pousr]_[A-Za-z0-9]{30,}",
        r"(?i)(?:password|api_key|access_token|secret_key)\s*[:=]\s*['\"][^'\"]{12,}['\"]",
    ]
    for name, text in scan_items:
        urls = re.findall(r"https?://[^\s<>\"')]+", text)
        if urls:
            # Record domains only; never include query strings that could contain secrets.
            external[name] = sorted({urlsplit(url).netloc for url in urls})
        flags = [
            label
            for label, pattern in [
                ("javascript", r"<script\b"),
                ("inline_event", r"\bon\w+\s*="),
                ("html_insertion", r"innerHTML"),
                ("local_storage", r"localStorage"),
                ("external_dtd", r"<!DOCTYPE"),
                ("sql_ddl", r"CREATE TABLE"),
                ("python_main", r"if __name__"),
            ]
            if re.search(pattern, text)
        ]
        if flags:
            unsafe[name] = flags
        for number, pattern in enumerate(patterns, 1):
            if re.search(pattern, text):
                sensitive_hits.append(
                    {"source": name, "pattern": number, "value": "REDACTED"}
                )
    results["static_source_review"] = {
        "text_parts_scanned": len(scan_items),
        "external_domains": external,
        "active_content_markers": unsafe,
        "credential_pattern_hits": sensitive_hits,
        "limits": "Pattern scan is not a complete DLP/credential or malware certification; originals are never executed.",
    }

    link_errors = []
    checked = 0
    # Extracted source documents retain historical relative links; do not silently
    # rewrite immutable reference content. Record these separately from new docs.
    historical_errors = []
    for base in [
        ROOT / "docs",
        ROOT / "contracts",
        ROOT / "database/schemas",
        ROOT / "database/diagrams",
        ROOT / "assets/branding",
    ]:
        for path in base.rglob("*.md"):
            if SOURCE in path.parents or "reference" in path.parts:
                continue
            text = path.read_text(encoding="utf-8")
            for link in re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", text):
                if link.startswith(("http:", "https:", "mailto:", "#")):
                    continue
                target = unquote(link.split("#", 1)[0].split(' "', 1)[0].strip("<>"))
                if not target:
                    continue
                checked += 1
                if not (path.parent / target).exists():
                    item = {"file": path.relative_to(ROOT).as_posix(), "target": target}
                    (
                        historical_errors if "foundation" in path.parts else link_errors
                    ).append(item)
    for path in (ROOT / "README.md", ROOT / "AGENTS.md"):
        for link in re.findall(
            r"!?\[[^\]]*\]\(([^)]+)\)", path.read_text(encoding="utf-8")
        ):
            if link.startswith(("http:", "https:", "mailto:", "#")):
                continue
            checked += 1
            if not (ROOT / unquote(link.split("#", 1)[0])).exists():
                link_errors.append({"file": path.name, "target": link})
    require(
        not link_errors, "Broken new documentation links: " + json.dumps(link_errors)
    )
    results["links"] = {
        "local_targets_checked": checked,
        "new_document_errors": link_errors,
        "historical_reference_errors": historical_errors,
        "external_urls_fetched": False,
    }
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports/task004-validation.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "originals": 17,
                "archive_entries": len(design_entries),
                "tables": 61,
                "operations": len(operations),
                "schemas": len(api["components"]["schemas"]),
                "traceability_rows": len(trace),
                "token_values": sum(map(len, tokens.values())),
                "contrast_pairs": len(contrasts),
                "local_links": checked,
                "credential_pattern_hits": len(sensitive_hits),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    validate()
