"""Public fusion API."""
from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.signoff.fusion.fusion import FusionRequest, FusionResult, FusionTask


class FusionAPI:
    """Submit one fusion Task to the existing Executor."""

    def __init__(self, executor: Executor | None = None):
        """Use the caller's Executor or the standard local Executor."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: FusionRequest) -> FusionResult:
        """Execute the requested action exactly once."""
        return self.executor.execute(FusionTask(request))
