"""Invocation-local native execution and filesystem measurements."""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
import subprocess
import time
import os
import json
import uuid
from typing import Callable, Iterator, Sequence

from flexsoc.executors.command_log import active_log, append_external
from flexsoc.tasks.config.context import Workspace


@dataclass
class ProcessBatch:
    """Measure a named group of native calls; the owning task supplies its outcome."""

    label: str
    total: int
    completed: int = 0
    status: str | None = None
    findings: int | None = None


class ProcessRunner:
    """Run native commands and record actual outcomes, not engineering decisions."""

    def __init__(self, activity: Callable | None = None, finished: Callable | None = None,
                 batch_activity: Callable | None = None, task_activity: Callable | None = None):
        """Retain invocation-local observers and measurements."""
        self.activity = activity
        self.finished = finished
        self.batch_activity = batch_activity
        self.task_activity = task_activity
        self._phase: str | None = None
        self.observed: list[dict] = []
        self._batch: ProcessBatch | None = None

    @contextmanager
    def task(self, label: str) -> Iterator[None]:
        """Observe real Python task execution without importing presentation code."""
        with self.task_activity(label) if self.task_activity is not None else nullcontext():
            yield

    @contextmanager
    def phase(self, label: str) -> Iterator[None]:
        """Name a producer-owned operation, including native calls made within it."""
        previous = self._phase
        self._phase = label
        try:
            with self.task(label):
                yield
        finally:
            self._phase = previous

    @contextmanager
    def batch(self, label: str, total: int) -> Iterator[ProcessBatch]:
        """Group related calls without interpreting native exit codes."""
        batch = ProcessBatch(label, total)
        previous = self._batch
        self._batch = batch
        try:
            with self.batch_activity(batch) if self.batch_activity is not None else nullcontext():
                yield batch
        finally:
            self._batch = previous

    def run(self, argv: Sequence[str | Path], *args, phase: str | None = None, **kwargs) -> subprocess.CompletedProcess:
        """Execute a real command and preserve subprocess return/error semantics."""
        command = tuple(str(arg) for arg in argv)
        phase = self._phase or phase
        batch = self._batch
        start = time.monotonic()
        code = None
        result = None
        # A caller-owned regular file is the native transcript, not a second copy.
        logs = []
        for stream in (kwargs.get("stdout"), kwargs.get("stderr")):
            name = getattr(stream, "name", None)
            if isinstance(name, (str, Path)):
                path = Path(name).resolve()
                if path.is_file() and str(path) not in logs:
                    logs.append(str(path))
        try:
            with self.activity(command, tuple(logs), phase) if self.activity is not None and batch is None else nullcontext():
                result = subprocess.run(argv, *args, **kwargs)
            code = result.returncode
            return result
        except subprocess.CalledProcessError as exc:
            code = exc.returncode
            result = exc
            raise
        except subprocess.TimeoutExpired as exc:
            result = exc
            raise
        finally:
            # Native outcomes are factual observations, independent of Task PASS/FAIL.
            elapsed = time.monotonic() - start
            event = {"argv": list(command), "returncode": code, "elapsed_seconds": elapsed,
                     "logs": logs, "phase": phase}
            transcript = active_log()
            if transcript is not None:
                if logs:
                    with transcript.open("a", encoding="utf-8") as stream:
                        for log in logs:
                            stream.write(f"[Native log] {log}\n")
                if result is not None:
                    def text(value):
                        """Decode captured subprocess bytes for the command transcript."""
                        return value.decode(errors="replace") if isinstance(value, bytes) else value or ""
                    stdout, stderr = text(result.stdout), text(result.stderr)
                    if stdout or stderr:
                        append_external(command, code, stdout, stderr)
            if batch is not None:
                batch.completed += 1
                event["batch"] = batch.label
            self.observed.append(event)
            if self.finished is not None:
                self.finished(event)
            if self.finished is None or batch is not None:
                path = active_log()
                if path is not None:
                    status = "interrupted/error" if code is None else f"exit={code}"
                    with path.open("a", encoding="utf-8") as stream:
                        stream.write(f"[EDA] {Path(command[0]).name}: {status}; elapsed={elapsed:.3f} s\n")

    def launch(self, argv: Sequence[str | Path], **kwargs) -> subprocess.Popen:
        """Start a detached viewer; the caller owns its readiness and lifetime."""
        return subprocess.Popen(argv, **kwargs)


class ExecutionContext:
    """Scope native process dependencies to one invocation, not the application."""

    def __init__(self, processes: ProcessRunner | None = None):
        """Use a supplied runner or an isolated local runner."""
        self.processes = processes if processes is not None else ProcessRunner()

    @classmethod
    def current(cls) -> ExecutionContext:
        """Return the active context, or an isolated context for direct domain use."""
        context = _CONTEXT.get()
        return context if context is not None else cls()

    @contextmanager
    def activate(self) -> Iterator[ExecutionContext]:
        """Bind this context for the duration of a call and restore its predecessor."""
        token = _CONTEXT.set(self)
        try:
            yield self
        finally:
            _CONTEXT.reset(token)


_CONTEXT: ContextVar[ExecutionContext | None] = ContextVar("fx_execution_context", default=None)


def file_bytes(paths) -> int:
    """Measure distinct regular files, never following symbolic links."""
    return sum(path.stat().st_size for path in set(paths)
               if not path.is_symlink() and path.is_file())


def tree_bytes(root: Path) -> int:
    """Measure the logical byte size of a directory's real files."""
    return file_bytes(root.rglob("*")) if root.is_dir() and not root.is_symlink() else 0


def snapshot_files(root: Path | None) -> dict[str, tuple[int, int, int]]:
    """Snapshot workspace regular-file metadata; do not read large artifacts.

    CLI logs and operational preferences are excluded. Sizes are logical bytes,
    not disk blocks. File signatures detect rewrites even at unchanged size.
    """
    result = {}
    if root is None or not root.is_dir() or root.is_symlink():
        return result
    metadata = Workspace(root).metadata.name
    ignored = {f"{metadata}/{name}" for name in (
        "cli_settings.json", "cli_settings.lock", "workflow_summary.json")}
    for folder, dirs, files in os.walk(root, followlinks=False):
        directory = Path(folder)
        dirs[:] = [name for name in dirs if not (directory / name).is_symlink()
                   and (directory / name).relative_to(root).as_posix() != f"{metadata}/logs"
                   and name != "__pycache__"]
        for name in files:
            path = directory / name
            key = path.relative_to(root).as_posix()
            if key in ignored or path.is_symlink():
                continue
            try:
                if path.is_file():
                    stat = path.stat()
                    result[key] = (stat.st_size, stat.st_mtime_ns, stat.st_ino)
            except FileNotFoundError:
                # A temporary file may disappear during another tool's cleanup.
                continue
    return result


def written_sizes(before: dict, after: dict) -> dict[str, int]:
    """Count the final sizes of new or rewritten files, separating build caches."""
    changed = {path: stat for path, stat in after.items() if before.get(path) != stat}
    build = sum(stat[0] for path, stat in changed.items()
                if set(Path(path).parts) & {"build", "build-coverage", "sim_build"})
    total = sum(stat[0] for stat in changed.values())
    return {"written_bytes": total - build, "build_written_bytes": build,
            "written_files": len(changed), "workspace_bytes": sum(stat[0] for stat in after.values())}


class ExecutionMetrics:
    """Measure one operation independently of its terminal presentation."""

    def __init__(self, workspace: Path | None):
        """Capture the initial file metadata only for a measured workspace."""
        self.workspace = workspace
        self.before = snapshot_files(workspace)
        self.started = time.monotonic()

    @property
    def elapsed(self) -> float:
        """Return the elapsed wall-clock interval using a monotonic clock."""
        return time.monotonic() - self.started

    def publish(self, stage: str, status: int, elapsed: float, observed: list[dict]) -> tuple[dict, Path]:
        """Persist actual native process observations and filesystem measurements."""
        if self.workspace is None or not observed:
            raise ValueError("metrics require a measured workspace and native calls")
        metrics = {"stage": stage, "exit_code": status, "elapsed_seconds": elapsed,
                   "processes": observed, **written_sizes(self.before, snapshot_files(self.workspace))}
        directory = Workspace(self.workspace).metadata / "logs"
        if directory.is_symlink() or directory.parent.is_symlink():
            raise ValueError("unsafe command measurement directory")
        directory.mkdir(exist_ok=True)
        path = directory / f"{stage}-{uuid.uuid4().hex}-metrics.json"
        with path.open("x", encoding="utf-8") as stream:
            json.dump(metrics, stream, indent=2, sort_keys=True)
            stream.write("\n")
        return metrics, path
