"""Resolve shell-local workspace context and persist operational preferences."""

from __future__ import annotations

import fcntl
import json
import os
import tempfile
from dataclasses import dataclass
from typing import Callable
from pathlib import Path


WORKSPACE_ENV = "FLEXSOC_WS"


@dataclass(frozen=True, slots=True, init=False)
class Workspace:
    """Resolve one explicit or shell-local root without reading authored Config."""

    root: Path

    def __init__(self, explicit: Path | None = None):
        """Check canonical path safety; allow a new, not-yet-created workspace."""
        if explicit is None:
            value = os.environ.get(WORKSPACE_ENV)
            if not value:
                raise FileNotFoundError("no workspace; export FLEXSOC_WS=/absolute/run or pass --ws PATH")
            explicit = Path(value).expanduser()
            if not explicit.is_absolute():
                raise ValueError("FLEXSOC_WS must be an absolute workspace path")
        run = Path(explicit).expanduser()
        if any(path.is_symlink() for path in (run.absolute(), *run.absolute().parents)) or (run / ".flexsoc").is_symlink():
            raise ValueError(f"unsafe run directory: {run}")
        object.__setattr__(self, "root", run.resolve())

    @property
    def metadata(self) -> Path:
        """Return the workspace-local administrative directory."""
        return self.root / ".flexsoc"


class RuntimeSettings:
    """Own operational preferences, separately from authored hardware intent."""

    def __init__(self, run: Path | None):
        """Bind an explicit workspace, or an unconfigured read-only context."""
        self.run = Workspace(run).root if run is not None else None

    def read(self) -> dict:
        """Read workspace-local preferences without changing them."""
        if self.run is None:
            return {}
        path = self.run / ".flexsoc/cli_settings.json"
        if path.is_symlink():
            raise ValueError(f"unsafe CLI settings: {path}")
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or any(not isinstance(value, dict) for value in data.values()):
                raise ValueError("expected a mapping of scopes")
            return data
        except (OSError, ValueError) as exc:
            raise ValueError(f"invalid CLI settings: {exc}") from exc

    def update(self, change: Callable[[dict], None]) -> dict:
        """Merge explicit preference changes under the workspace-local lock."""
        if self.run is None:
            raise ValueError("runtime settings require an explicit workspace")
        directory = self.run / ".flexsoc"
        if directory.is_symlink():
            raise ValueError(f"unsafe CLI settings directory: {directory}")
        lock = directory / "cli_settings.lock"
        fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            data = self.read()
            before = json.dumps(data, sort_keys=True)
            change(data)
            if json.dumps(data, sort_keys=True) != before:
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False) as target:
                    temp = Path(target.name)
                    json.dump(data, target, indent=2, sort_keys=True)
                    target.write("\n")
                try:
                    os.replace(temp, directory / "cli_settings.json")
                finally:
                    temp.unlink(missing_ok=True)
            return data
