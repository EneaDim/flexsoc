"""Invoke the repository's authoritative vendor importer once."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from flexsoc.executors.process import ExecutionContext
from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.core.evidence.store import EvidenceStore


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


def verify_snapshot(project: Path, name: str) -> None:
    """Verify a content-pinned vendor snapshot without inventing an upstream revision."""
    root = project / "vendor" / name
    lock = root.with_suffix(".lock.json")
    if root.is_symlink() or lock.is_symlink() or root.parent.is_symlink():
        raise ValueError(f"unsafe vendor snapshot: {name}")
    data = json.loads(lock.read_text(encoding="utf-8"))
    if data.get("schema") != 1 or data.get("name") != name or not data.get("files"):
        raise ValueError(f"invalid vendor snapshot lock: {lock}")
    for relative, expected in data["files"].items():
        key = PurePosixPath(relative)
        if key.is_absolute() or key.as_posix() != relative or ".." in key.parts or not key.parts:
            raise ValueError(f"unsafe vendor snapshot path: {relative}")
        path = root / key
        if any(parent.is_symlink() for parent in path.parents if parent.is_relative_to(root)):
            raise ValueError(f"unsafe vendor snapshot path: {relative}")
        if EvidenceStore.sha256(path) != expected:
            raise ValueError(f"vendor snapshot checksum mismatch: {path}")
    actual = {p.relative_to(root).as_posix() for p in root.rglob("*")
              if p.is_symlink() or (p.is_file() and "__pycache__" not in p.parts)}
    if actual != set(data["files"]):
        raise ValueError(f"vendor snapshot inventory mismatch: {name}")


class VendorTask(InternalTask[VendorResult]):
    """Delegate one locked import to the content-pinned upstream importer."""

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
        importer = directory / "opentitan_vendor/util/vendor.py"
        target = directory / request.name
        for path in (directory, manifest, lock, importer, target):
            if path.is_symlink():
                raise ValueError(f"unsafe vendor symlink: {path}")
        if not all(path.is_file() for path in (manifest, lock, importer)):
            raise FileNotFoundError(f"missing vendor manifest, lock or importer for {request.name}")
        if target.exists():
            raise FileExistsError(f"vendor destination already exists: {target}")
        verify_snapshot(root, "opentitan_vendor")
        command = (sys.executable, "-B", str(importer), str(manifest))
        try:
            completed = ExecutionContext.current().processes.run(command, cwd=root, capture_output=True,
                                       text=True, timeout=1200, check=False)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"vendor importer timed out: {request.name}") from exc
        output = "\n".join(part for part in (completed.stdout.strip(), completed.stderr.strip()) if part)
        return VendorResult(request.name, target, completed.returncode, output)
