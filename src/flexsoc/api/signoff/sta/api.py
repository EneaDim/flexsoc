"""Public sta API."""
from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.signoff.sta.sta import StaRequest, StaResult, StaTask


class StaAPI:
    """Submit one sta Task to the existing Executor."""

    def __init__(self, executor: Executor | None = None):
        """Use the caller's Executor or the standard local Executor."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: StaRequest) -> StaResult:
        """Execute the requested action exactly once."""
        return self.executor.execute(StaTask(request))
