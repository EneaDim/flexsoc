"""Classify native diagnostics and inspect the tracked lint policy.

Vendor catalog auditing is an explicit developer operation, never part of lint execution.
"""
from __future__ import annotations

import argparse
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Mapping
from urllib.request import urlopen


PRIORITIES = ("P0", "P1", "P2", "P3")
TOOLS = ("slang", "verilator", "verible-syntax", "verible-lint")
POLICY_PATH = Path(__file__).with_name("priority-map.json")


def read_policy(path: Path | None = None) -> dict[str, Any]:
    """Load exactly one priority per tool/code, rejecting duplicates and typos."""
    source = path or POLICY_PATH
    doc = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or doc.get("schema") != "flexsoc.lint.priority-map.v3":
        raise ValueError(f"unsupported lint priority policy: {source}")
    if doc.get("default") not in PRIORITIES or not isinstance(doc.get("tools"), dict):
        raise ValueError(f"invalid lint priority policy: {source}")
    if set(doc["tools"]) != {"slang", "verilator", "verible-lint"}:
        raise ValueError("lint priority policy must specify all three rule catalogs")
    tables = {}
    for tool, groups in doc["tools"].items():
        if not isinstance(groups, dict) or set(groups) != set(PRIORITIES):
            raise ValueError(f"invalid priority groups for {tool}")
        codes = {}
        for priority, entries in groups.items():
            if not isinstance(entries, list):
                raise ValueError(f"lint priority {tool}/{priority} must be a list")
            for code in entries:
                if not isinstance(code, str) or not code or code.strip() != code:
                    raise ValueError(f"invalid lint code in {tool}/{priority}: {code!r}")
                if code != (code.upper() if tool == "verilator" else code.lower()):
                    raise ValueError(f"noncanonical lint code in {tool}/{priority}: {code}")
                key = code.upper()
                if key in codes:
                    raise ValueError(f"duplicate lint priority code in {tool}: {code}")
                codes[key] = priority
        tables[tool] = codes
    return {"tools": tables, "default": doc["default"]}


def classify(tool: str, code: str, severity: str, policy: Mapping[str, Any]) -> str:
    """Apply a review priority without hiding errors or unknown tool codes."""
    if str(severity).lower() in {"fatal", "error"}:
        return "P0"
    key = str(code).strip().removeprefix("-W").upper()
    return policy.get("tools", {}).get(tool, {}).get(key, policy.get("default", "P2"))


def inspect_rows(tool: str = "all", priority: str = "all") -> list[dict[str, str]]:
    """Read the tracked policy offline; never query vendors or a workspace."""
    if tool not in (*TOOLS, "all"):
        raise ValueError(f"unknown lint tool: {tool}")
    if priority not in (*PRIORITIES, "all"):
        raise ValueError(f"unknown lint priority: {priority}")
    policy = read_policy()
    names = TOOLS if tool == "all" else (tool,)
    rows = []
    for name in names:
        # Verible syntax has no named style-rule catalog.
        source = name
        mapping = policy["tools"].get(source, {})
        for code, level in mapping.items():
            if priority in ("all", level):
                native = code if name == "verilator" else code.lower()
                rows.append({"tool": name, "code": native, "priority": level, "source": source})
    return sorted(rows, key=lambda row: (
        TOOLS.index(row["tool"]), PRIORITIES.index(row["priority"]), row["code"]))


# Manual vendor catalog maintenance.

SOURCES = {
    "verilator": "https://verilator.org/guide/latest/warnings.html",
    "slang": "https://www.sv-lang.com/warning-ref.html",
    "verible-lint": "https://chipsalliance.github.io/verible/verilog_lint.html",
}


class Headings(HTMLParser):
    def __init__(self):
        super().__init__()
        self.headings: list[str] = []
        self.tagged: list[tuple[str, str]] = []
        self._heading_tag = ""
        self._depth = 0
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"h2", "h3", "h4", "h5"}:
            self._depth += 1
            if self._depth == 1:
                self._text = []
                self._heading_tag = tag

    def handle_data(self, data: str) -> None:
        if self._depth:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in {"h2", "h3", "h4", "h5"} and self._depth:
            self._depth -= 1
            if not self._depth:
                heading = "".join(self._text).strip()
                self.headings.append(heading)
                self.tagged.append((self._heading_tag, heading))


def catalog_codes(tool: str, html: str) -> set[str]:
    parser = Headings()
    parser.feed(html)
    if tool == "slang":
        # The same official page documents -W groups as well as diagnostics.
        # Group selectors are *not* emitted codes and must not be counted.
        warnings: set[str] = set()
        in_groups = False
        for tag, heading in parser.tagged:
            if tag == "h3" and heading.strip() == "Warning Groups":
                in_groups = True
            if not in_groups and tag == "h4":
                warnings.update(name.upper() for name in re.findall(r"-W([a-z][a-z0-9-]+)", heading))
        return warnings
    if tool == "verilator":
        return {heading.replace("¶", "").strip().upper() for heading in parser.headings
                if re.fullmatch(r"[A-Z][A-Z0-9_]{2,}", heading.replace("¶", "").strip())
                and heading.replace("¶", "").strip() not in {"ERRORS", "WARNINGS"}}
    if tool == "verible-lint":
        return {heading.replace("¶", "").strip().upper() for heading in parser.headings
                if re.fullmatch(r"[a-z][a-z0-9]+(?:-[a-z0-9]+)+", heading.replace("¶", "").strip())}
    raise ValueError(f"unsupported analyzer: {tool}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare central lint priorities with official rule catalogs")
    parser.add_argument("--update", action="store_true", help="append missing codes as P2 for manual review")
    options = parser.parse_args()
    doc = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    if doc.get("schema") != "flexsoc.lint.priority-map.v3":
        raise SystemExit("Unsupported policy schema")
    total_missing = 0
    for tool, url in SOURCES.items():
        with urlopen(url, timeout=20) as response:
            html = response.read().decode("utf-8")
        codes = catalog_codes(tool, html)
        if not codes:
            raise SystemExit(f"No warning codes extracted from {url}; documentation layout may have changed")
        entries = doc["tools"][tool]
        missing = sorted(codes - {code.upper() for group in entries.values() for code in group})
        total_missing += len(missing)
        print(f"{tool}: official={len(codes)} explicit={sum(map(len, entries.values()))} new={len(missing)}")
        for code in missing:
            print(f"  {code}: P2 (review required)")
            if options.update:
                entries["P2"].append(code if tool == "verilator" else code.lower())
    if options.update and total_missing:
        for groups in doc["tools"].values():
            for codes in groups.values():
                codes.sort()
        POLICY_PATH.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"Updated {POLICY_PATH}: {total_missing} new codes; review their P-levels")
    elif not options.update and total_missing:
        print("Use --update to add missing codes as P2, then review and commit policy")


if __name__ == "__main__":
    main()
