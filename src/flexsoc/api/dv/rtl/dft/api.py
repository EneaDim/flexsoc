"""Public API for independent DFT screening."""

from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.dv.rtl.dft.dft import DftRequest, DftResult, DftTask


class DftAPI:
    """Submit a single DFT Task through the shared Executor."""

    def __init__(self, executor: Executor | None = None):
        """Use the existing LocalExecutor by default."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: DftRequest) -> DftResult:
        """Return the observed Task result."""
        return self.executor.execute(DftTask(request))
