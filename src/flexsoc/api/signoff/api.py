"""Public signoff API using the existing local Executor."""
from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.signoff.signoff import SignoffTask
from flexsoc.tasks.syn.common import ASICRequest, ASICResult


class SignoffAPI:
    """Submit one signoff task to the existing Executor."""

    def __init__(self, executor: Executor | None = None):
        """Use the caller's Executor or the standard local Executor."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: ASICRequest) -> ASICResult:
        """Execute the selected operation exactly once."""
        return self.executor.execute(SignoffTask(request))
