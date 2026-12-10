"""Audit the central lint policy against official, changing vendor rule lists.

Manual maintenance tool: no network calls during `fx lint` commands.
"""
from __future__ import annotations

import argparse
import json
import re
from html.parser import HTMLParser
from urllib.request import urlopen

from .priority import POLICY_PATH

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


def inspect_rows(tool: str = "all", priority: str = "all") -> list[dict[str, str]]:
    """Read the tracked policy offline; never query vendors or a workspace."""
    from .priority import read_policy, PRIORITIES, TOOLS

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
