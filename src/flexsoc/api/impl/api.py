"""Public implementation API using the existing local Executor."""
from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.impl.impl import ImplRequest, ImplResult, ImplTask


class ImplAPI:
    """Submit one implementation task to the existing Executor."""

    def __init__(self, executor: Executor | None = None):
        """Use the caller's Executor or the standard local Executor."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: ImplRequest) -> ImplResult:
        """Execute the selected operation exactly once."""
        return self.executor.execute(ImplTask(request))
