"""Submit native SoC operations through the existing Executor."""
from __future__ import annotations

from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.design.soc.soc import SocRequest, SocResult, SocTask


class SocAPI:
    """Expose the typed SoC composition operation."""

    def __init__(self, executor: Executor | None = None):
        """Use the shared LocalExecutor unless an Executor is explicitly supplied."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: SocRequest) -> SocResult:
        """Execute exactly one requested Task."""
        return self.executor.execute(SocTask(request))
