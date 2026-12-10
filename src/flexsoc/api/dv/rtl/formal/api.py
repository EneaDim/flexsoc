"""Public FORMAL stage API."""
from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.dv.rtl.formal.formal import FormalRequest, FormalResult, FormalTask


class FormalAPI:
    """Dispatch one independent formal operation through the common Executor."""

    def __init__(self, executor: Executor | None = None):
        """Use the standard executor unless explicitly supplied by the caller."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: FormalRequest) -> FormalResult:
        """Execute exactly the requested lifecycle operation."""
        return self.executor.execute(FormalTask(request))
