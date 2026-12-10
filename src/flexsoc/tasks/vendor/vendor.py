"""Invoke the repository's authoritative vendor importer once."""

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from flexsoc.executors.process import ExecutionContext
from flexsoc.tasks.base import InternalTask


@dataclass(frozen=True, slots=True)
class VendorRequest:
    """Identify a pinned manifest to import."""

    project_root: Path
    name: str


@dataclass(frozen=True, slots=True)
class VendorResult:
    """Report the one importer execution and its diagnostics."""

    name: str
    target: Path
    returncode: int
    output: str


class VendorTask(InternalTask[VendorResult]):
    """Delegate one locked import to src/util/vendor.py."""

    def __init__(self, request: VendorRequest):
        """Remember the selected manifest."""
        self.request = request

    def run(self) -> VendorResult:
        """Check manifest boundaries and invoke the existing importer once."""
        request = self.request
        if not re.fullmatch(r"[a-z][a-z0-9_]*", request.name):
            raise ValueError(f"invalid vendor name: {request.name}")
        root = request.project_root.expanduser().resolve()
        directory = root / "vendor"
        manifest = directory / f"{request.name}.vendor.hjson"
        lock = directory / f"{request.name}.lock.hjson"
        importer = root / "src/util/vendor.py"
        target = directory / request.name
        for path in (directory, manifest, lock, importer, target):
            if path.is_symlink():
                raise ValueError(f"unsafe vendor symlink: {path}")
        if not all(path.is_file() for path in (manifest, lock, importer)):
            raise FileNotFoundError(f"missing vendor manifest, lock or importer for {request.name}")
        if target.exists():
            raise FileExistsError(f"vendor destination already exists: {target}")
        command = (sys.executable, "-B", str(importer), str(manifest))
        try:
            completed = ExecutionContext.current().processes.run(command, cwd=root, capture_output=True,
                                       text=True, timeout=1200, check=False)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"vendor importer timed out: {request.name}") from exc
        output = "\n".join(part for part in (completed.stdout.strip(), completed.stderr.strip()) if part)
        return VendorResult(request.name, target, completed.returncode, output)
