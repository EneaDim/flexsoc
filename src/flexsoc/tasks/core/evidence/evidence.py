"""Public Evidence lifecycle; persistence belongs to EvidenceStore."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.core.evidence.store import EvidenceEntry, EvidenceStore


@dataclass(frozen=True, slots=True)
class EvidenceRequest:
    """Describe a run-local evidence action and its explicit file inputs."""

    run_dir: Path
    action: str = "inspect"
    stage: str | None = None
    inputs: Mapping[str, Path] = field(default_factory=dict)
    outputs: Mapping[str, Path] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class EvidenceResult:
    """Carry factual evidence observations without interpreting stage success."""

    run_dir: Path
    entries: tuple[EvidenceEntry, ...]


class EvidenceTask(InternalTask[EvidenceResult]):
    """Dispatch one explicit Evidence operation through its store."""

    def __init__(self, request: EvidenceRequest):
        """Retain the request without inspecting or publishing files."""
        self.request = request

    def run(self) -> EvidenceResult:
        """Inspect or publish the requested inventory; never run a producer."""
        request = self.request
        store = EvidenceStore(request.run_dir)
        if request.action == "inspect":
            entries = (store.inspect_one(request.stage),) if request.stage is not None else store.inspect()
        else:
            entries = (store.publish(request.action, request.stage, request.inputs, request.outputs),)
        return EvidenceResult(store.run_dir, entries)
