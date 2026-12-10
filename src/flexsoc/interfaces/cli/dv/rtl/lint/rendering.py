"""Designer-oriented lint presentation; reporting only, no task or evidence mutation.

The tool matrix counts tool reports.  The review queue groups repeated observations
of the same issue, excluding the derived Slang-Python view when Slang is visible.
"""
from __future__ import annotations

from io import StringIO
import re
import shutil
import sys
from typing import Any

from rich.console import Console
from rich import box
from rich.table import Table
from rich.text import Text

from flexsoc.interfaces.cli.output import render_table
from flexsoc.interfaces.cli.output import ORANGE, BLUE, YELLOW, RED, GREEN, STATUS_COLORS, terminal_color
from flexsoc.tasks.dv.rtl.lint.lint import LintResult, PRIORITIES

OWNERS = ("ip", "common")
_TITLE_COLOR = ORANGE  # RTL lint section and table title accent


def _message_head(message: object) -> str:
    """Primary diagnostic, not tool-generated hints or suppression instructions.

    The original multiline message remains in the structured evidence and JSON.
    """
    for line in str(message or "").splitlines():
        line = line.strip()
        if line and not line.startswith("..."):
            # Verible repeats the rule identifier already shown in Warning.
            return re.sub(r"\s*\[Style:\s*[^\]]+\]\s*\[[\w-]+\]$", "", line)
    return str(message or "").strip().replace("\n", " ")


def _source_position(item: dict[str, Any]) -> str:
    """One copyable file:line:column token (no artificial line breaks)."""
    path = str(item.get("file") or "—")
    line = item.get("line")
    col = item.get("column")
    if line not in (None, "", 0, "0"):
        path += f":{line}"
        if col not in (None, "", 0, "0"):
            path += f":{col}"
    return path


def _diagnostic_rows(rows: list[dict[str, Any]]) -> list[tuple[str, str, str, str]]:
    """Exactly one row per occurrence; no file/rule collapse or lost locations."""
    ordered = sorted(rows, key=lambda d: (
        PRIORITIES.index(str(d.get("priority"))) if d.get("priority") in PRIORITIES else 9,
        str(d.get("file") or ""), int(d.get("line") or 0), int(d.get("column") or 0),
        str(d.get("code") or ""), str(d.get("message") or "")))
    return [(str(d.get("priority") or "P2"), str(d.get("code") or "diagnostic"),
             _message_head(d.get("message")), _source_position(d)) for d in ordered]


_PRIORITY_STYLES = {"P0": f"bold {RED}", "P1": f"bold {ORANGE}",
                    "P2": f"bold {YELLOW}", "P3": f"bold {BLUE}"}


def _use_color(*, plain: bool) -> bool:
    return terminal_color(sys.stdout, "plain" if plain else "rich")


def _diagnostic_table(rows: list[dict[str, Any]], *, color: bool) -> str:
    """Render complete diagnostic paths on their own lines, never in narrow cells."""
    lines = []
    for priority, warning, message, location in _diagnostic_rows(rows):
        if color:
            heading = Text()
            heading.append(priority, style=_PRIORITY_STYLES.get(priority, "bold"))
            heading.append(f"  {warning}", style=f"bold {ORANGE}")
            heading.append(f"  {message}")
            path = Text("    " + location, style=BLUE)
            stream = StringIO()
            console = Console(file=stream, force_terminal=True, color_system="truecolor",
                              width=max(shutil.get_terminal_size((120, 24)).columns, len(location) + 6))
            console.print(heading, overflow="ignore", no_wrap=True)
            console.print(path, overflow="ignore", no_wrap=True)
            lines.append(stream.getvalue().rstrip("\n"))
        else:
            lines.append(f"{priority}  {warning}  {message}\n    {location}")
    return "\n\n".join(lines)


def _context_table(title: str, headers: tuple[str, ...], rows: list[tuple[object, ...]],
                   *, color: bool) -> str:
    """Lint-only minimal table: no vertical rules; complete, copyable cells."""
    if not color:
        return render_table(title, headers, rows, color=False).strip("\n")
    table = Table(title=title, title_style=f"bold {_TITLE_COLOR}",
                  box=box.SIMPLE_HEAD, show_edge=False,
                  show_lines=False, header_style=f"bold {BLUE}", padding=(0, 2))
    for name in headers:
        table.add_column(name, no_wrap=True, overflow="ignore")
    for row in rows:
        table.add_row(*(Text(str(value), style=(GREEN if "Path" in headers and headers[index] == "Path"
                                                    else STATUS_COLORS.get(str(value), "")))
                        for index, value in enumerate(row)))
    width = max(shutil.get_terminal_size((120, 24)).columns,
                max((sum(len(str(v)) for v in row) for row in rows), default=0) + 12,
                100)
    stream = StringIO()
    Console(file=stream, force_terminal=True, color_system="truecolor", width=width).print(table)
    return stream.getvalue().rstrip("\n")


def _section_title(title: str, *, color: bool) -> str:
    """Accent structural headings, while keeping --plain byte-copyable."""
    if not color:
        return title
    stream = StringIO()
    Console(file=stream, force_terminal=True, color_system="truecolor").print(
        Text(title, style=f"bold {_TITLE_COLOR}"))
    return stream.getvalue().rstrip("\n")


def render_lint(result: LintResult, *, show: bool, plain: bool = False) -> str:
    """Display tool status and individual, copyable diagnostic paths."""
    color = _use_color(plain=plain)
    scope = result.filters
    statuses = {status: sum(r["status"] == status for r in result.records)
                for status in ("PASS", "FAILED", "STALE", "NOT_RUN")}
    if show:
        # Diagnostics use readable lines, not width-constrained tables.
        output = [_context_table(f"RTL LINT / {result.top}",
                                 ("Interface", "Tool", "Priority", "Owner"),
                                 [(str(scope.get("interface", "all")),
                                   str(scope.get("tool", "all")),
                                   str(scope.get("priority", "all")),
                                   str(scope.get("owner", "all")))], color=color)]
        for name in dict.fromkeys(r["tool"] for r in result.records):
            for record in (r for r in result.records if r["tool"] == name):
                bus = record["interface"]
                relevant = [d for d in result.diagnostics
                            if d.get("tool") == name and d.get("interface") == bus]
                heading = f"{name} / {bus}"
                if record.get("derived_from"):
                    heading += f" [derived from {record['derived_from']}]"
                output.append(_context_table(heading,
                                             ("Status", "P0", "P1", "P2", "P3"),
                                             [(record["status"],
                                               *(record["counts"][p] for p in PRIORITIES))],
                                             color=color))
                if record["status"] in {"FAILED", "STALE", "NOT_RUN"}:
                    output.append(_context_table("ANALYSIS ISSUE", ("Field", "Value"),
                                                 [("Reason", record.get("reason") or record["status"])],
                                                 color=color))
                for owner in OWNERS:
                    belonging = [d for d in relevant if d.get("owner", "unknown") == owner]
                    if belonging:
                        output.append(_section_title(owner.upper(), color=color))
                        output.append(_diagnostic_table(belonging, color=color))
                if not relevant:
                    output.append("No diagnostics in selected scope.")
                files = []
                if record.get("evidence"):
                    files.append(("Evidence", str(result.root / record["evidence"])))
                if record.get("log"):
                    files.append(("Log", str(result.root / record["log"])))
                if files:
                    output.append(_context_table("EVIDENCE", ("Type", "Path"), files, color=color))
        return "\n\n".join(output)

    output = [_context_table(f"RTL LINT / {result.top}", ("PASS", "FAILED", "STALE", "NOT_RUN"),
                             [tuple(statuses.values())], color=color)]
    if any(statuses[s] for s in ("FAILED", "STALE", "NOT_RUN")):
        output.append("ATTENTION: some analyses are incomplete or stale; findings are not sign-off evidence.")
    output.append("PASS = analysis completed, not warning-free.")
    output.append(_context_table("TOOLS / INTERFACES",
                                 ("Tool", "Interface", "Status", "P0", "P1", "P2", "P3"),
                                 [(r["tool"] + ("*" if r.get("derived_from") else ""),
                                   r["interface"], r["status"],
                                   *(r["counts"][p] for p in PRIORITIES))
                                  for r in result.records], color=color))
    for record in result.records:
        if record["status"] == "FAILED" and record.get("reason"):
            output.append(f"{record['tool']} / {record['interface']}: {record['reason']}")
    output.append("Detail: fx lint --show")
    return "\n\n".join(output)
