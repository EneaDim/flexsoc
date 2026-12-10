"""Public API for the scoped qualification operation."""
from __future__ import annotations
from flexsoc.executors.local import LocalExecutor
from flexsoc.executors.base import Executor
from flexsoc.tasks.core.qualify.qualify import QualifyRequest, QualifyResult, QualifyTask


class QualifyAPI:
    """Execute exactly one qualification request."""

    def __init__(self, executor: Executor | None = None):
        """Use one local or supplied executor."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: QualifyRequest) -> QualifyResult:
        """Return a qualification decision from one Task.run invocation."""
        return self.executor.execute(QualifyTask(request))
