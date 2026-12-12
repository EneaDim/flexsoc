"""One persistent log per public fx invocation and its external commands."""

from __future__ import annotations

import contextvars
import datetime as dt
import shlex
import re
import sys
import traceback
import uuid
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path

from flexsoc.tasks.config.context import Workspace

_ACTIVE_LOG: contextvars.ContextVar[Path | None] = contextvars.ContextVar("fx_command_log", default=None)


def active_log() -> Path | None:
    """Return the invocation log used by the local executor, if any."""
    return _ACTIVE_LOG.get()


def log_directory(args: list[str]) -> Path:
    """Use the same explicit or shell-local workspace as the public command."""
    def option(name: str) -> str | None:
        """Find the explicit option without modifying the argument list."""
        for index, arg in enumerate(args):
            if arg == name and index + 1 < len(args):
                return args[index + 1]
            if arg.startswith(name + "="):
                return arg.split("=", 1)[1]
        return None

    chosen = option("--ws") or option("--workdir")
    run = Workspace(Path(chosen) if chosen else None).root
    directory = Workspace(run).metadata / "logs"
    if directory.is_symlink():
        raise ValueError(f"unsafe command log directory: {directory}")
    return directory



class _Tee:
    """Mirror console output into a text log without changing terminal behavior."""

    def __init__(self, console, log):
        """Retain the actual streams without changing terminal capabilities."""
        self.console, self.log = console, log
        self.encoding = getattr(console, "encoding", "utf-8")

    def write(self, value):
        """Write the same text to both destinations."""
        self.console.write(value)
        self.log.write(value)
        return len(value)

    def flush(self):
        """Flush both streams to preserve live diagnostics."""
        self.console.flush()
        self.log.flush()

    def isatty(self):
        """Report the real terminal capability."""
        return self.console.isatty()

    def fileno(self):
        """Expose the console descriptor to terminal-aware renderers."""
        return self.console.fileno()


@contextmanager
def log_invocation(args: list[str]):
    """Capture output, errors and subprocess details in one workspace log."""
    directory = log_directory(args)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    command = (args[0] if args and re.fullmatch(r"[A-Za-z0-9_-]+", args[0])
               else "command")
    path = directory / f"{stamp}-{command}-{uuid.uuid4().hex[:8]}.log"
    if path.is_symlink():
        raise ValueError(f"unsafe CLI log: {path}")
    path.touch(exist_ok=False, mode=0o600)
    with path.open("a", encoding="utf-8", buffering=1) as stream:
        stream.write(f"Command: fx {shlex.join(args)}\nCWD: {Path.cwd()}\n")
        stream.write(f"Started: {dt.datetime.now(dt.timezone.utc).isoformat()}\n\n")
        token = _ACTIVE_LOG.set(path)
        try:
            with redirect_stdout(_Tee(sys.stdout, stream)), redirect_stderr(_Tee(sys.stderr, stream)):
                try:
                    yield path
                except BaseException:
                    traceback.print_exc(file=stream)
                    raise
        finally:
            _ACTIVE_LOG.reset(token)
            stream.write(f"\nFinished: {dt.datetime.now(dt.timezone.utc).isoformat()}\n")


def append_external(argv: tuple[str, ...], returncode: int | None, stdout: str, stderr: str) -> None:
    """Keep complete captured external-tool output, even when the task summarizes it."""
    path = active_log()
    if path is None:
        return
    with path.open("a", encoding="utf-8") as stream:
        stream.write(f"\n[External] {shlex.join(argv)}\nExit code: {returncode}\n")
        if stdout:
            stream.write(f"[stdout]\n{stdout}\n")
        if stderr:
            stream.write(f"[stderr]\n{stderr}\n")


def latest_log(args: list[str]) -> Path:
    """Select the newest regular transcript for a command and explicit scope."""
    directory = log_directory(args)
    def selection(values):
        """Extract the common explicit result selectors from recorded arguments."""
        result = {"--test": "smoke"} if values and values[0] in ("gls", "power_analysis", "fusion") else {}
        for index, item in enumerate(values):
            for name in ("--itf", "--stage", "--test", "--analysis"):
                if item == name and index + 1 < len(values):
                    result[name] = values[index + 1]
                elif item.startswith(name + "="):
                    result[name] = item.split("=", 1)[1]
        return result
    wanted = selection(args)
    for path in sorted(directory.glob(f"*-{args[0]}-*.log"), reverse=True):
        if path.is_symlink() or not path.is_file():
            continue
        with path.open(encoding="utf-8", errors="replace") as stream:
            first = stream.readline()
        if not first.startswith("Command: fx "):
            continue
        recorded = selection(shlex.split(first.removeprefix("Command: fx ")))
        if all(recorded.get(name) == value for name, value in wanted.items()):
            return path
    raise FileNotFoundError(f"no recorded {args[0]} transcript in {directory}")
