"""Public Rdc API: execute exactly one Task through LocalExecutor."""
from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.dv.rtl.rdc.rdc import RdcRequest, RdcResult, RdcTask


class RdcAPI:
    """Forward typed requests without interpreting stage results."""

    def __init__(self, executor: Executor | None = None):
        """Select the shared execution boundary."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: RdcRequest) -> RdcResult:
        """Execute the Task once and return its technical result."""
        return self.executor.execute(RdcTask(request))
