"""Shared terminal tables, progress counts and execution summaries."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
import sys
import os
import re
import shutil
import time
from io import StringIO
from pathlib import Path
from typing import TextIO

from rich.console import Console

from rich import box as rich_box
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

ORANGE = "#ff9b3d"
BLUE = "#64c9ff"
GREEN = "#4ade80"
YELLOW = "#facc15"
RED = "#f87171"
SLATE = "#94a3b8"
ORANGE_RGB = tuple(bytes.fromhex(ORANGE[1:]))
BLUE_RGB = tuple(bytes.fromhex(BLUE[1:]))

STATUS_COLORS = {
    "PASS": GREEN, "PASSED": GREEN, "OK": GREEN, "CLEAN": GREEN,
    "VERIFIED": GREEN, "MAPPED": GREEN, "QUALIFIED": GREEN,
    "COMPLETED": GREEN, "EXIT 0": GREEN, "SAVED": BLUE, "PREPARED": BLUE,
    "NOT_RUN": YELLOW, "MISSING": YELLOW, "PARTIAL": YELLOW,
    "UNVERIFIED": YELLOW, "STALE": YELLOW, "UNKNOWN": YELLOW,
    "NO_MODEL_CASES": YELLOW, "FAILED": RED, "FAIL": RED, "ERROR": RED,
    "TIMEOUT": RED, "CORRUPT": RED, "INVALID": RED, "EXTRA_UNMAPPED": RED,
}


def terminal_color(stream: TextIO, mode: str = "rich") -> bool:
    """Use live ANSI only on a real terminal and honor explicit suppression."""
    return (mode == "rich" and stream.isatty() and "NO_COLOR" not in os.environ
            and os.environ.get("TERM") != "dumb")


def status_color(value: str, fallback: str = "") -> str:
    """Recognize status values and counted statuses, without guessing success."""
    if value in STATUS_COLORS:
        return STATUS_COLORS[value]
    counted = r"\d+ (?:FAILED|INVALID|STALE|MISSING|CLEAN)"
    if re.fullmatch(rf"{counted}(?: · {counted})*", value):
        states = {part.split()[-1] for part in value.split(" · ")}
        return RED if states & {"FAILED", "INVALID"} else YELLOW if states & {"STALE", "MISSING"} else GREEN
    if re.fullmatch(r"EXIT \d+", value):
        return RED
    return fallback


def terminal_text(renderable, stream: TextIO) -> str:
    """Render Rich content for the real destination width/color capability."""
    output = StringIO()
    try:
        width = os.get_terminal_size(stream.fileno()).columns
    except (OSError, ValueError):
        width = shutil.get_terminal_size((100, 24)).columns
    console = Console(file=output, force_terminal=True, color_system="truecolor",
                      width=max(40, width))
    console.print(renderable)
    return output.getvalue().rstrip("\n")


@contextmanager
def process_activity(label: str, context: str, stream: TextIO, mode: str):
    """Animate only an indeterminate activity, not a fictional percentage."""
    if terminal_color(stream, mode):
        from rich.markup import escape
        from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn, TimeElapsedColumn
        from rich.theme import Theme

        description = f"[bold {BLUE}]{escape(label)}[/] running"
        if context:
            description += f" [{SLATE}]· {escape(context)}[/]"
        console = Console(file=stream, stderr=True, theme=Theme({"progress.elapsed": GREEN}))
        with Progress(SpinnerColumn("dots", style=BLUE), TextColumn("{task.description}"),
                      BarColumn(bar_width=12, pulse_style=BLUE, style=SLATE),
                      TimeElapsedColumn(), console=console,
                      transient=True, redirect_stdout=False, redirect_stderr=False) as progress:
            progress.add_task(description, total=None)
            yield
    else:
        if mode != "silent":
            print(f"[EDA] {label} running...", file=stream, flush=True)
        yield


def process_finished(label: str, code: int | None, elapsed: float, stream: TextIO,
                     mode: str) -> None:
    """Report the actual child exit status and measured elapsed time."""
    status = "interrupted/error" if code is None else f"exit={code}"
    message = f"[EDA] {label}: {status}; elapsed={elapsed:.3f} s"
    if mode != "silent":
        if terminal_color(stream, mode):
            color = SLATE
            text = Text("• ", style=color)
            text.append(label, style=BLUE)
            text.append(f"  {status}", style=color)
            text.append(f"  elapsed={elapsed:.3f} s", style=SLATE)
            Console(file=stream, stderr=True).print(text)
        else:
            print(message, file=stream, flush=True)


def process_label(argv: tuple[str, ...]) -> str:
    """Describe a real invocation for display, without inferring build phases."""
    label = Path(argv[0]).name
    if label.startswith("python") and len(argv) > 1:
        label += f" / {Path(argv[2] if argv[1] == '-m' and len(argv) > 2 else argv[1]).name}"
    if label == "make" and "SIM=verilator" in argv:
        label = "Make / Verilator + Cocotb"
    if label == "verilator_coverage" and len(argv) > 1:
        label = {"--write": "Coverage / Merge databases",
                 "--annotate": "Coverage / Annotate sources"}.get(argv[1], label)
    return label


@contextmanager
def progress_mode(mode: str, context: str = ""):
    """Attach CLI-only rendering to real subprocess observations."""
    from flexsoc.executors.process import ExecutionContext, ProcessRunner

    active = None

    @contextmanager
    def batch_activity(batch):
        """Render one real progress counter and one task-owned outcome per batch."""
        nonlocal active
        started = time.monotonic()
        terminal = getattr(sys.stderr, "console", sys.stderr)
        try:
            if terminal_color(terminal, mode):
                from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeElapsedColumn

                console = Console(file=terminal, stderr=True)
                with Progress(SpinnerColumn("dots", style=BLUE), TextColumn("{task.description}", markup=False),
                              BarColumn(bar_width=12), TextColumn("{task.completed:.0f}/{task.total:.0f}"),
                              TimeElapsedColumn(), console=console, transient=True,
                              redirect_stdout=False, redirect_stderr=False) as progress:
                    active = (progress, progress.add_task(batch.label, total=batch.total))
                    yield
            else:
                print(f"[EDA] {batch.label} running ({batch.total} calls)...", file=sys.stderr, flush=True)
                yield
        finally:
            active = None
            status = batch.status or "INTERRUPTED"
            findings = f"; findings={batch.findings}" if batch.findings is not None else ""
            message = (f"{batch.label}: {status}; calls={batch.completed}/{batch.total}"
                       f"{findings}; elapsed={time.monotonic() - started:.3f} s")
            if terminal_color(terminal, mode):
                color = RED if status != "PASS" else YELLOW if batch.findings else GREEN
                Console(file=sys.stderr, stderr=True).print(Text(message, style=color))
            else:
                print(f"[EDA] {message}", file=sys.stderr, flush=True)

    def activity(argv):
        """Render the active child on the actual terminal, not the command-log tee."""
        terminal = getattr(sys.stderr, "console", sys.stderr)
        return process_activity(process_label(argv), context, terminal, mode)

    def finished(event):
        """Render the measured child completion to the CLI/log stream."""
        if "batch" in event:
            if active is not None:
                progress, task = active
                progress.advance(task)
            return
        process_finished(process_label(tuple(event["argv"])), event["returncode"],
                         event["elapsed_seconds"], sys.stderr, mode)

    runner = ProcessRunner(activity if mode != "silent" else None,
                           finished if mode != "silent" else None,
                           batch_activity if mode != "silent" else None)
    with ExecutionContext(runner).activate():
        yield runner.observed


_MODE = ContextVar("fx_output_mode", default="rich")


@contextmanager
def output_mode(mode: str):
    """Set presentation for renderers without an explicit plain parameter."""
    token = _MODE.set(mode)
    try:
        yield
    finally:
        _MODE.reset(token)


def format_bytes(value: int | None) -> str:
    """Format measured logical bytes in decimal units."""
    if value is None:
        return "—"
    for scale, unit in ((10**9, "GB"), (10**6, "MB"), (10**3, "KB")):
        if value >= scale:
            return f"{value / scale:.2f} {unit}"
    return f"{value} B"


def render_table(
    title: str, columns: Sequence[str], rows: Iterable[Sequence[object]],
    *, color: bool | None = None,
) -> str:
    """Render complete cells in a deterministic table without terminal dependencies."""
    records = [tuple(str(cell) if cell is not None else "—" for cell in row)
               for row in rows]
    if not columns or any(len(row) != len(columns) for row in records):
        raise ValueError("table rows must match the column count")
    if color is None:
        color = terminal_color(sys.stdout, _MODE.get())
    if color:
        table = Table(title=Text(title, style=f"bold {ORANGE}"),
                      header_style=f"bold {BLUE}", border_style=SLATE, box=rich_box.ROUNDED,
                      show_lines=False, expand=False)
        for name in columns:
            table.add_column(str(name), overflow="fold")
        for row in records:
            table.add_row(*(Text(value, style=status_color(value, ORANGE if i == 0 else ""))
                            for i, value in enumerate(row)))
        return terminal_text(table, sys.stdout)
    widths = [max([len(str(name)), *(len(part) for row in records for part in row[index].split("\n"))])
              for index, name in enumerate(columns)]

    def line(cells: Sequence[str]) -> str:
        """Align the cells while preserving identifiers and long values."""
        return "  ".join(str(cell).ljust(width) for cell, width in zip(cells, widths)).rstrip()

    header = line(columns)
    separator = line(tuple("-" * width for width in widths))
    lines = [title, header, separator]
    for row in records:
        cells = [cell.split("\n") for cell in row]
        for index in range(max(map(len, cells))):
            lines.append(line(tuple(parts[index] if index < len(parts) else "" for parts in cells)))
    return "\n".join(lines)


def render_metric_table(title: str, rows: Sequence[tuple[str, int, int, float | None]]) -> str:
    """Present measured counts and proportional bars, without inventing closure targets."""
    try:
        width = os.get_terminal_size(sys.stdout.fileno()).columns
    except (OSError, ValueError):
        width = shutil.get_terminal_size((100, 24)).columns
    if not terminal_color(sys.stdout, _MODE.get()) or width < 76:
        return render_table(title, ("Type", "Hit", "Total", "Coverage"), [
            (name, hit, total, f"{percent:.2f}%" if percent is not None else "—")
            for name, hit, total, percent in rows], color=False)
    table = Table(title=Text(title, style=f"bold {ORANGE}"), header_style=BLUE,
                  border_style=SLATE, box=rich_box.ROUNDED)
    for name in ("Type", "Hit", "Total", "Coverage", "Measured fraction"):
        table.add_column(name, justify="right" if name in {"Hit", "Total", "Coverage"} else "left", overflow="fold")
    for name, hit, total, percent in rows:
        bar = Text("—", style=SLATE)
        if percent is not None:
            filled = round(20 * min(100, max(0, percent)) / 100)
            bar = Text("━" * filled, style=BLUE)
            bar.append("━" * (20 - filled), style=SLATE)
        table.add_row(Text(name, style=ORANGE), f"{hit:,}", f"{total:,}",
                      Text(f"{percent:.2f}%" if percent is not None else "—", style=BLUE), bar)
    return terminal_text(table, sys.stdout)


def render_completion(title: str, success: bool, rows: Sequence[tuple[str, object]], *,
                      paths: Sequence[tuple[str, object]] = (),
                      stream=None) -> str:
    """Present real measurements with semantic color and a plain equivalent.

    This is execution status, never a technical PASS or qualification decision.
    Paths are provided by the owning command; the renderer never reads files.
    """
    stream = sys.stdout if stream is None else stream
    status = "COMPLETED" if success else "FAILED"
    if not terminal_color(stream, _MODE.get()):
        details = " | ".join(f"{name}: {value}" for name, value in rows)
        return "\n".join([f"{title} · {status} | {details}",
                          *(f"{name}: {value}" for name, value in paths)])
    accent = GREEN if success else RED
    table = Table.grid(padding=(0, 2), expand=True)
    table.add_column(style=SLATE, no_wrap=True)
    table.add_column(overflow="fold")
    for name, value in rows:
        style = (accent if name == "Exit code" else BLUE if name == "Elapsed" else "")
        table.add_row(Text(name), Text(str(value), style=style))
    if paths:
        table.add_row("", "")
    for name, value in paths:
        table.add_row(Text(name), Text(str(value), style=SLATE))
    heading = Text(f"{'✓' if success else '✗'} {status}", style=f"bold {accent}")
    heading.append(f"  ·  {title}", style=f"bold {ORANGE}")
    return terminal_text(Panel(table, title=heading, title_align="left",
                               border_style=accent, box=rich_box.ROUNDED), stream)


def render_progress_count(label: str, completed: int, total: int, failed: int) -> str:
    """Display known, completed work counts, not time-estimated progress."""
    message = f"{label}: {completed}/{total} completed · {completed - failed} succeeded · {failed} failed"
    if not terminal_color(sys.stdout, _MODE.get()):
        return message
    filled = 16 * completed // max(1, total)
    text = Text(label + "  ", style=f"bold {ORANGE}")
    text.append("━" * filled, style=BLUE)
    text.append("━" * (16 - filled), style=SLATE)
    text.append(f"  {completed}/{total}", style=BLUE)
    text.append(f"  {completed - failed} succeeded", style=GREEN)
    text.append(f"  {failed} failed", style=RED if failed else SLATE)
    return terminal_text(text, sys.stdout)
