"""Public power analysis API."""
from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.signoff.power_analysis.power_analysis import PowerAnalysisRequest, PowerAnalysisResult, PowerAnalysisTask


class PowerAnalysisAPI:
    """Submit one power analysis Task to the existing Executor."""

    def __init__(self, executor: Executor | None = None):
        """Use the caller's Executor or the standard local Executor."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: PowerAnalysisRequest) -> PowerAnalysisResult:
        """Execute the requested action exactly once."""
        return self.executor.execute(PowerAnalysisTask(request))
