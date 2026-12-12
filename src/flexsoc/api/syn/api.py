"""Public synthesis API using the existing local Executor."""
from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.syn.syn import SynRequest, SynResult, SynTask


class SynAPI:
    """Submit one synthesis task to the existing Executor."""

    def __init__(self, executor: Executor | None = None):
        """Use the caller's Executor or the standard local Executor."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: SynRequest) -> SynResult:
        """Execute the selected operation exactly once."""
        return self.executor.execute(SynTask(request))
