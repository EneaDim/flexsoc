"""Public API for generating functional RTL testbench structures."""

from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.dv.rtl.functional.tb import TBRequest, TBResult, TBTask


class TBAPI:
    """Submit testbench generation to the selected executor."""

    def __init__(self, executor: Executor | None = None):
        """Use the supplied executor or the shared local implementation."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: TBRequest) -> TBResult:
        """Dispatch structural operations through the Executor."""
        return self.executor.execute(TBTask(request))
