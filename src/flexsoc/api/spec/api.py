"""Submit authored Spec operations through the shared execution boundary."""

from __future__ import annotations

from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.spec.spec import SpecRequest, SpecResult, SpecTask


class SpecAPI:
    """Expose one typed Spec operation to the Executor."""

    def __init__(self, executor: Executor | None = None):
        """Store the executor selected for Spec operations."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: SpecRequest) -> SpecResult:
        """Execute exactly one Spec Task and return its technical result."""
        return self.executor.execute(SpecTask(request))
