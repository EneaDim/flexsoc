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
METADATA_DIR = ".fx"
HISTORICAL_METADATA_DIR = ".flexsoc"


@dataclass(frozen=True, slots=True, init=False)
class Workspace:
    """Resolve explicit, current-directory or fallback shell workspace context."""

    root: Path

    def __init__(self, explicit: Path | None = None):
        """Check canonical path safety; allow a new, not-yet-created workspace."""
        if explicit is None:
            cwd = Path.cwd()
            for candidate in (cwd, *cwd.parents):
                marker = candidate / METADATA_DIR / "settings.json"
                if (candidate / METADATA_DIR).is_symlink() or marker.is_symlink():
                    raise ValueError(f"unsafe workspace marker: {marker}")
                if marker.exists():
                    if not marker.is_file():
                        raise ValueError(f"invalid workspace marker: {marker}")
                    explicit = candidate
                    break
            if explicit is None:
                value = os.environ.get(WORKSPACE_ENV)
                if not value:
                    raise FileNotFoundError("no workspace; enter a configured workspace or pass --ws PATH")
                explicit = Path(value).expanduser()
                if not explicit.is_absolute():
                    raise ValueError("FLEXSOC_WS must be an absolute workspace path")
        run = Path(explicit).expanduser()
        if (any(path.is_symlink() for path in (run.absolute(), *run.absolute().parents))
                or any((run / name).is_symlink()
                       for name in (METADATA_DIR, HISTORICAL_METADATA_DIR))):
            raise ValueError(f"unsafe run directory: {run}")
        if (run / METADATA_DIR).exists() and (run / HISTORICAL_METADATA_DIR).exists():
            raise ValueError(f"ambiguous workspace metadata: {run}")
        object.__setattr__(self, "root", run.resolve())

    @property
    def metadata(self) -> Path:
        """Use .fx for new workspaces and retain existing historical paths."""
        historical = self.root / HISTORICAL_METADATA_DIR
        return historical if historical.exists() else self.root / METADATA_DIR


def repository_root(explicit: Path | None = None) -> Path:
    """Find the enclosing FlexSoC checkout, preserving explicit/custom roots."""
    if explicit is not None:
        return Path(explicit).expanduser().resolve()
    cwd = Path.cwd()
    for candidate in (cwd, *cwd.parents):
        if ((candidate / "pyproject.toml").is_file()
                and (candidate / "src/flexsoc/__init__.py").is_file()
                and (candidate / "hw").is_dir()):
            return candidate
    # A custom or installed environment may deliberately use a different root.
    return cwd


class RuntimeSettings:
    """Own operational preferences, separately from authored hardware intent."""

    def __init__(self, run: Path | None):
        """Bind an explicit workspace, or an unconfigured read-only context."""
        self.run = Workspace(run).root if run is not None else None

    def read(self) -> dict:
        """Read workspace-local preferences without changing them."""
        if self.run is None:
            return {}
        path = Workspace(self.run).metadata / "cli_settings.json"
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
        directory = Workspace(self.run).metadata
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
