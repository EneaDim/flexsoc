"""Create, accept, and inspect a run's authored Spec documents."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from flexsoc.tasks.config.context import Workspace
from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.core.evidence.sources import customer_files, spec_files
from flexsoc.tasks.spec.documents import SpecDocuments
from flexsoc.templates.engine import templates

DOCUMENTS = ("cds.md", "tds.md", "requirements.yaml", "testplan.yaml")


@dataclass(frozen=True, slots=True)
class SpecRequest:
    """Identify one Spec operation, scaffold choice, and optional run."""

    action: str = "summary"
    run_dir: Path | None = None
    force: bool = False


@dataclass(frozen=True, slots=True)
class SpecResult:
    """Report authored document paths, changes, and recorded Evidence state."""

    status: str
    changed: bool
    run_dir: Path
    files: tuple[Path, ...]
    freshness: str
    integrity: str
    evidence_path: Path
    requirements: dict
    testpoints: dict
    issues: tuple[str, ...]
    errors: tuple[str, ...]


class SpecTask(InternalTask[SpecResult]):
    """Own one Spec bundle without requiring Config, Model, RTL, or Trace."""

    def __init__(self, request: SpecRequest):
        """Keep the request and resolve its selected run without writing."""
        self.request = request
        self.run_dir = Workspace(request.run_dir).root
        self.directory = self.run_dir / "spec"
        self.files = tuple(self.directory / name for name in DOCUMENTS)

    def run(self) -> SpecResult:
        """Handle setup, acceptance, or a read-only view in workflow order."""
        action = self.request.action
        changed = False
        if action == "setup":
            # Never follow indirect paths or accept an authoring scaffold.
            changed = self.create()
            status = "CREATED"
        elif action == "validate":
            status = "VALIDATED"
        elif action in ("summary", "show"):
            status = "READ"
        else:
            raise ValueError(f"unknown Spec action: {action}")

        documents = SpecDocuments(self.directory).read()
        files = documents["files"]
        if action == "validate":
            if documents["errors"]:
                status = "INVALID"
            elif not files:
                status = "MISSING"
            else:
                inputs = {path.relative_to(self.run_dir).as_posix(): path for path in files}
                EvidenceStore(self.run_dir).publish("accept", "spec", inputs)
                changed = True
        evidence = EvidenceStore(self.run_dir).inspect_one("spec")
        return SpecResult(status, changed, self.run_dir, files,
                          evidence.freshness, evidence.integrity, evidence.record,
                          documents["requirements"], documents["testpoints"],
                          tuple(documents["issues"]), tuple(documents["errors"]))

    def create(self) -> bool:
        """Render the generic four-document scaffold without losing edits."""
        inventory = spec_files(self.directory)
        if any(path.exists() and not path.is_file() for path in self.files):
            raise ValueError("unsafe specification destination")
        name = self.run_dir.name
        settings = Workspace(self.run_dir).metadata / "settings.json"
        if settings.is_file() and not settings.is_symlink():
            data = json.loads(settings.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("name"), str):
                name = data["name"]
        context = {"ip_name": name}
        pending = [path for path in self.files if self.request.force or not path.exists()]
        if customer_files(self.directory, inventory) and not self.files[0].exists():
            pending = [path for path in pending if path != self.files[0]]
        if not pending:
            return False
        self.directory.mkdir(parents=True, exist_ok=True)
        for target in pending:
            content = templates.render(f"spec/{target.name}.j2", **context)
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self.directory,
                                             prefix=".spec-", delete=False) as stream:
                temp = Path(stream.name)
                stream.write(content)
            try:
                os.replace(temp, target)
            finally:
                temp.unlink(missing_ok=True)
        return True
