"""Public execution boundary for run-local Evidence."""

from __future__ import annotations

from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.core.evidence.evidence import EvidenceRequest, EvidenceResult, EvidenceTask


class EvidenceAPI:
    """Send one Evidence request to the current executor."""

    def __init__(self, executor: Executor | None = None):
        """Retain the injected executor or use local execution."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: EvidenceRequest) -> EvidenceResult:
        """Execute one task without interpreting its records."""
        return self.executor.execute(EvidenceTask(request))
