"""Shared terminal tables, progress counts and execution summaries."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from contextlib import contextmanager, nullcontext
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
from rich.table import Table
from rich.text import Text

from flexsoc.interfaces.cli.activity import native_activity, task_label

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
    "GENERATED": GREEN, "ACCEPTED": GREEN, "CREATED": BLUE, "PRESERVED": BLUE,
    "REVIEW": YELLOW, "BLOCKED": YELLOW, "REUSED": BLUE, "PENDING": SLATE,
}


def terminal_color(stream: TextIO, mode: str = "rich") -> bool:
    """Use live ANSI only on a real terminal and honor explicit suppression."""
    return (mode == "rich" and stream.isatty() and "NO_COLOR" not in os.environ
            and os.environ.get("TERM") != "dumb")


def status_color(value: str, fallback: str = "") -> str:
    """Recognize status values and counted statuses, without guessing success."""
    state = value.split(" (", 1)[0]
    if state in STATUS_COLORS:
        return STATUS_COLORS[state]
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


class LiveActivity:
    """Keep one terminal live area for Python work, native calls and counted batches."""

    def __init__(self, stream: TextIO, context: str):
        """Bind the actual terminal, not the persistent command-log tee."""
        from rich.spinner import Spinner

        self.console = Console(file=stream, stderr=True)
        self.context = context
        self.current = None
        self.live = None
        self.heading_shown = False
        self.spinner = Spinner("dots", style=BLUE)

    def heading(self) -> Text:
        """Build the single command heading with restrained brand accents."""
        title = Text("FLEXSOC", style=f"bold {ORANGE}")
        if self.context:
            title.append("  /  " + self.context.upper(), style=f"bold {BLUE}")
        return title

    @staticmethod
    def elapsed_text(elapsed: float, *, running: bool) -> str:
        """Format measured durations consistently without estimating completion."""
        if elapsed < 60:
            return f"{elapsed:.1f} s" if running else f"{elapsed:.2f} s"
        minutes, seconds = divmod(int(elapsed), 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"

    def activity_row(self, label, duration: str, color: str):
        """Keep the operation dominant and its elapsed time right-aligned."""
        row = Table.grid(expand=True, padding=(0, 1))
        row.width = min(self.console.width, 96)
        row.add_column(ratio=1, overflow="fold")
        row.add_column(justify="right", no_wrap=True)
        row.add_row(label, Text(duration, style=color))
        return row

    def render(self):
        """Show actual elapsed time and a count only when a total is known."""
        from rich.console import Group

        rows = [] if self.heading_shown else [self.heading()]
        if self.current is not None:
            label, tool, log, batch, started = self.current
            elapsed = time.monotonic() - started
            title = Text(label, style="bold")
            if batch is not None:
                title.append(f"  ·  {batch.completed}/{batch.total}", style=SLATE)
            self.spinner.update(text=title)
            rows.extend([Text(""), self.activity_row(self.spinner, self.elapsed_text(elapsed, running=True), BLUE)])
            if tool:
                rows.append(Text("  " + tool, style=SLATE))
            if log:
                rows.append(Text("  Log: " + log, style=SLATE))
        return Group(*rows)

    @contextmanager
    def scope(self, label: str, tool: str = "", log: str = "", batch=None):
        """Temporarily select an operation without nesting Rich Live instances."""
        from rich.live import Live

        previous = self.current
        self.current = (label, tool, log, batch, time.monotonic())
        try:
            if self.live is not None:
                self.live.refresh()
                yield
            else:
                with Live(get_renderable=self.render, console=self.console, transient=True,
                          refresh_per_second=4, redirect_stdout=False, redirect_stderr=False) as live:
                    self.live = live
                    try:
                        yield
                    finally:
                        self.live = None
        finally:
            self.current = previous
            if self.live is not None:
                self.live.refresh()

    def completed(self, label: str, elapsed: float, color: str, *, tool: str = "", detail: str = "",
                  logs: Sequence[str] = ()) -> None:
        """Keep measured completed operations above the transient live row."""
        if not self.heading_shown:
            self.heading_shown = True
            self.console.print(self.heading())
        text = Text("✓ " if color == GREEN else "! " if color == YELLOW else "✗ ", style=color)
        text.append(label, style="bold")
        self.console.print()
        self.console.print(self.activity_row(text, self.elapsed_text(elapsed, running=False), SLATE))
        if tool:
            self.console.print(Text("  " + tool, style=SLATE))
        if detail:
            self.console.print(Text("  " + detail, style=color))
        for log in logs:
            self.console.print(Text("  Log: " + log, style=SLATE))


def short_path(value: object, root: Path | None = None) -> str:
    """Use workspace-relative references in human output; retain absolute paths in records."""
    from flexsoc.executors.command_log import active_log

    if root is None:
        log = active_log()
        if log is not None:
            root = log.parent.parent.parent
    path = Path(str(value))
    if root is not None and path.is_absolute():
        try:
            return path.relative_to(root).as_posix()
        except ValueError:
            pass
    return str(value)


def append_activity(message: str) -> None:
    """Persist one plain native observation, never transient ANSI frames."""
    from flexsoc.executors.command_log import active_log

    path = active_log()
    if path is not None:
        with path.open("a", encoding="utf-8") as stream:
            stream.write(message + "\n")


@contextmanager
def progress_mode(mode: str, context: str = "", action: str = ""):
    """Attach presentation to actual Python and native operations for one CLI invocation."""
    from flexsoc.executors.process import ExecutionContext, ProcessRunner

    terminal = getattr(sys.stderr, "console", sys.stderr)
    display = LiveActivity(terminal, context) if terminal_color(terminal, mode) else None

    @contextmanager
    def batch_activity(batch):
        """Display counted work and the task-owned engineering outcome once."""
        started = time.monotonic()
        try:
            if display is not None:
                with display.scope(batch.label, batch=batch):
                    yield
            else:
                print(f"[EDA] {batch.label} running ({batch.total} calls)...", file=sys.stderr, flush=True)
                yield
        finally:
            status = batch.status or "INTERRUPTED"
            findings = f"; findings={batch.findings}" if batch.findings is not None else ""
            message = (f"{batch.label}: {status}; calls={batch.completed}/{batch.total}"
                       f"{findings}; elapsed={time.monotonic() - started:.3f} s")
            if display is not None:
                color = RED if status != "PASS" else YELLOW if batch.findings else GREEN
                display.completed(batch.label, time.monotonic() - started, color,
                                  detail=f"{status} · {batch.completed}/{batch.total} calls{findings}")
                append_activity(message)
            else:
                print(f"[EDA] {message}", file=sys.stderr, flush=True)

    @contextmanager
    def activity(argv, logs, phase):
        """Describe the actual tool operation, not a guessed percentage of work."""
        label, tool = native_activity(argv, phase, context, action)
        if display is not None:
            with display.scope(label, tool, logs[0] if logs else ""):
                yield
        else:
            print(f"[EDA] {label} / {tool} running...", file=sys.stderr, flush=True)
            for log in logs:
                print(f"  Log: {log}", file=sys.stderr, flush=True)
            yield

    def task_activity(label):
        """Give internal Python work the same live display as native operations."""
        if display is None:
            return nullcontext()
        return display.scope(task_label(label, context, action), "FlexSoC · Python" if label.endswith("Task") else "")

    def finished(event):
        """Expose the observed process outcome without claiming a design PASS."""
        if "batch" in event:
            return
        label, tool = native_activity(tuple(event["argv"]), event.get("phase"), context, action)
        code, elapsed = event["returncode"], event["elapsed_seconds"]
        status = "interrupted/error" if code is None else f"exit={code}"
        message = f"[EDA] {label + ' / ' if label != tool else ''}{tool}: {status}; elapsed={elapsed:.3f} s"
        if display is not None:
            display.completed(label, elapsed, GREEN if code == 0 else RED, tool=tool,
                              detail="" if code == 0 else status, logs=event["logs"])
            append_activity(message)
        else:
            print(message, file=sys.stderr, flush=True)

    runner = ProcessRunner(activity if mode != "silent" else None,
                           finished if mode != "silent" else None,
                           batch_activity if mode != "silent" else None,
                           task_activity if display is not None else None)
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


def rich_output() -> bool:
    """Check whether compact human presentation is appropriate for stdout."""
    return terminal_color(sys.stdout, _MODE.get())


def render_stage_status(name: str, result, root: Path | None) -> str:
    """Summarize a recorded stage without conflating freshness, integrity and outcome."""
    from rich.console import Group

    header = Text(name.upper(), style=f"bold {ORANGE}")
    header.append("  ·  " + result.stage, style=SLATE)
    header.append("  ·  " + result.status, style=f"bold {status_color(result.status, BLUE)}")
    state = Text("  Evidence  ", style=SLATE)
    for index, (label, value) in enumerate((("authored", result.authored), ("result", result.freshness),
                                           ("integrity", result.integrity))):
        if index:
            state.append("  ·  ", style=SLATE)
        state.append(label + " ", style=SLATE)
        state.append(value, style=status_color(value, ""))
    content = [header, state]
    if result.action in {"setup", "validate"}:
        content.append(Text("  Settings: " + short_path(result.settings, root), style=SLATE))
    reason = result.details.get("reason")
    if reason:
        content.append(Text("  " + str(reason), style=status_color(result.status, YELLOW)))
    return "\n" + terminal_text(Group(*content), sys.stdout)


def format_bytes(value: int | None) -> str:
    """Format measured logical bytes in decimal units."""
    if value is None:
        return "—"
    for scale, unit in ((10**9, "GB"), (10**6, "MB"), (10**3, "KB")):
        if value >= scale:
            return f"{value / scale:.2f} {unit}"
    return f"{value} B"


def human_cell(value: object) -> str:
    """Display structured values as labeled lines, never Python dictionary reprs."""
    if value is None:
        return "—"
    if isinstance(value, Mapping):
        return "\n".join(f"{key}: " + human_cell(item).replace("\n", "\n  ")
                         for key, item in value.items()) or "—"
    if isinstance(value, (list, tuple)):
        return "\n".join("• " + human_cell(item).replace("\n", "\n  ")
                         for item in value) or "—"
    return str(value)


def render_table(
    title: str, columns: Sequence[str], rows: Iterable[Sequence[object]],
    *, color: bool | None = None,
) -> str:
    """Render complete cells in a deterministic table without terminal dependencies."""
    records = [tuple(human_cell(cell) for cell in row)
               for row in rows]
    if not columns or any(len(row) != len(columns) for row in records):
        raise ValueError("table rows must match the column count")
    if color is None:
        color = terminal_color(sys.stdout, _MODE.get())
    if color:
        if tuple(columns) in {("Field", "Value"), ("Metric", "Value")}:
            from rich.console import Group

            grid = Table.grid(padding=(0, 3))
            grid.add_column(style=SLATE, overflow="fold")
            grid.add_column(overflow="fold")
            for key, value in records:
                grid.add_row(Text(key), Text(value, style=status_color(value, "")))
            return "\n" + terminal_text(Group(Text(title, style=f"bold {ORANGE}"), grid), sys.stdout)
        table = Table(title=Text(title, style=f"bold {ORANGE}"),
                      header_style=f"bold {SLATE}", box=rich_box.SIMPLE_HEAD,
                      border_style=SLATE, title_justify="left", padding=(0, 1),
                      show_lines=False, expand=False)
        for name in columns:
            table.add_column(str(name), overflow="fold")
        for row in records:
            table.add_row(*(Text(value, style=status_color(value, "bold" if i == 0 else ""))
                            for i, value in enumerate(row)))
        return "\n" + terminal_text(table, sys.stdout)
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
                  border_style=SLATE, box=rich_box.SIMPLE_HEAD, title_justify="left")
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
    return "\n" + terminal_text(table, sys.stdout)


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
    values = dict(rows)
    heading = Text(f"{'✓' if success else '✗'} {title.upper()} {status}", style=f"bold {accent}")
    heading.append(f"  ·  Elapsed {values.get('Elapsed', '—')}", style=SLATE)
    for key in ("External calls", "Artifacts written", "Build files written"):
        value = values.get(key)
        if value is not None and value not in (0, "0 B"):
            heading.append(f"  ·  {key}: {value}", style=SLATE)
    if not success:
        heading.append(f"  ·  Exit {values.get('Exit code', '—')}", style=accent)
    from rich.console import Group

    content = [heading]
    for name, value in rows:
        if name not in {"Elapsed", "Exit code", "External calls", "Artifacts written", "Build files written"}:
            content.append(Text(f"  {name}: {value}", style=status_color(str(value), SLATE)))
    for name, value in paths:
        content.append(Text(f"  {name}: {value}", style=SLATE))
    return "\n" + terminal_text(Group(*content), stream) + "\n"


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
