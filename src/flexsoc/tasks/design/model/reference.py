"""Read the authored reference model without performing stage operations."""
from __future__ import annotations

import json
import re
from pathlib import Path

from flexsoc.tasks.config.context import Workspace
from flexsoc.tasks.core.evidence.sources import model_files, model_inventory


class ReferenceModel:
    """Own model identity and the safe inventory shared by Model and DV Model."""

    def __init__(self, run_dir: Path):
        """Bind the model to its workspace without reading or writing files."""
        self.run_dir = run_dir
        self.directory = run_dir / "design" / "model"

    def name(self) -> str:
        """Use the configured run name for source filenames, if available."""
        settings = Workspace(self.run_dir).metadata / "settings.json"
        name = self.run_dir.name
        if settings.is_file() and not settings.is_symlink():
            values = json.loads(settings.read_text(encoding="utf-8"))
            if isinstance(values, dict):
                name = values.get("name", name)
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", name):
            raise ValueError(f"invalid model name: {name}")
        return name

    def files(self) -> tuple[Path, ...]:
        """Discover authored model sources across all supported languages."""
        return model_files(self.directory)

    def check_paths(self, files: tuple[Path, ...]) -> None:
        """Reject unsafe directories and authored source symlinks."""
        if (self.directory.is_symlink() or self.directory.parent.is_symlink()
                or any(path.is_symlink() for path in files)):
            raise ValueError("unsafe model source path")
        if any(path.exists() and not path.is_file() for path in files):
            raise ValueError("model source must be a regular file")

    def sources(self) -> dict[str, Path]:
        """Describe authored model files relative to the run for Evidence."""
        return {path.relative_to(self.run_dir).as_posix(): path for path in model_inventory(self.run_dir)}
