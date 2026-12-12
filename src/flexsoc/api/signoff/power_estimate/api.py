"""Public power estimate API."""
from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.signoff.power_estimate.power_estimate import PowerEstimateRequest, PowerEstimateResult, PowerEstimateTask


class PowerEstimateAPI:
    """Submit one power estimate Task to the existing Executor."""

    def __init__(self, executor: Executor | None = None):
        """Use the caller's Executor or the standard local Executor."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: PowerEstimateRequest) -> PowerEstimateResult:
        """Execute the requested action exactly once."""
        return self.executor.execute(PowerEstimateTask(request))
