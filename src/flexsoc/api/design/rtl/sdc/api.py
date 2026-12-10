"""Public API for per-interface authored SDC."""
from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.design.rtl.sdc import SdcRequest, SdcResult, SdcTask


class SdcAPI:
    """Submit one SDC Task to the Executor."""

    def __init__(self, executor: Executor | None = None):
        """Retain the caller's Executor or use the local one."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: SdcRequest) -> SdcResult:
        """Execute the requested SDC operation exactly once."""
        return self.executor.execute(SdcTask(request))
