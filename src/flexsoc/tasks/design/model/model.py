"""Create and accept authored reference models independently of other stages."""
from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from flexsoc.tasks.config.config import Workspace
from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.templates.engine import templates
from flexsoc.tasks.core.evidence.sources import model_files, model_inventory
from flexsoc.tasks.design.soc.verification import scaffold_context

EXTENSIONS = {"python": ("py",), "c": ("c", "h"), "octave": ("m",), "matlab": ("m",)}


@dataclass(frozen=True, slots=True)
class ModelRequest:
    """Describe an authored Model operation within a selected run."""

    action: str = "summary"
    run_dir: Path | None = None
    lang: str = "python"
    force: bool = False


@dataclass(frozen=True, slots=True)
class ModelResult:
    """Report model source paths and Evidence without executing tests."""

    status: str
    changed: bool
    run_dir: Path
    files: tuple[Path, ...]
    freshness: str
    integrity: str
    evidence_path: Path
    changes: dict[str, str | None]
    detail: str = ""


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


class ModelTask(InternalTask[ModelResult]):
    """Own the editable reference model and its accepted source baseline."""

    def __init__(self, request: ModelRequest):
        """Locate a run, without creating directories or writing files."""
        self.request = request
        self.run_dir = Workspace(request.run_dir).root
        self.model = ReferenceModel(self.run_dir)
        self.directory = self.model.directory

    def run(self) -> ModelResult:
        """Execute setup, acceptance, or the requested read-only view."""
        action = self.request.action
        if action == "setup":
            if self.request.lang not in EXTENSIONS:
                raise ValueError("invalid Model scaffold language")
            files = tuple(self.directory / f"{self.model.name()}_model.{ext}" for ext in EXTENSIONS[self.request.lang])
            self.model.check_paths(files)
            self.model.files()  # Check the authored tree before writing any scaffold.
            changed = self.create(files)
            status = "CREATED"
        elif action == "validate":
            files = self.model.files()
            if files:
                self.model.check_paths(files)
                EvidenceStore(self.run_dir).publish("accept", "design/model", self.model.sources())
            status, changed = ("VALIDATED", True) if files else ("NOT_RUN", False)
        elif action == "summary":
            status, changed = "READ", False
        elif action == "show":
            status, changed = "READ", False
        else:
            raise ValueError(f"unknown Model action: {action}")
        evidence = EvidenceStore(self.run_dir).inspect_one("design/model")
        return ModelResult(status, changed, self.run_dir, self.model.files(), evidence.freshness,
                           evidence.integrity, evidence.record, evidence.changes,
                           "No authored Model sources" if status == "NOT_RUN" else "")

    def create(self, files: tuple[Path, ...]) -> bool:
        """Render only missing or explicitly replaced model scaffold files."""
        pending = tuple(path for path in files if self.request.force or not path.exists())
        if not pending:
            return False
        top = self.model.name()
        language = "matlab" if self.request.lang == "octave" else self.request.lang
        context = scaffold_context(self.run_dir, required=False) if language == "python" else {}
        self.directory.mkdir(parents=True, exist_ok=True)
        for path in pending:
            template = f"design/model/{language}/model.{path.suffix[1:]}.j2"
            content = templates.render(template, top=top, soc=context)
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self.directory,
                                             prefix=".model-", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(content)
            try:
                os.replace(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)
        return True
