"""Public PDK API using the standard Executor."""
from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.core.pdk.pdk import PDKRequest, PDKResult, PDKTask


class PDKAPI:
    """Execute one explicit technology operation."""

    def __init__(self, executor: Executor | None = None):
        """Use the supplied or default local Executor."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: PDKRequest) -> PDKResult:
        """Submit the selected PDK task exactly once."""
        return self.executor.execute(PDKTask(request))
