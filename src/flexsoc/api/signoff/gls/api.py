"""Public gls API."""
from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.signoff.gls.gls import GlsRequest, GlsResult, GlsTask


class GlsAPI:
    """Submit one gls Task to the existing Executor."""

    def __init__(self, executor: Executor | None = None):
        """Use the caller's Executor or the standard local Executor."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: GlsRequest) -> GlsResult:
        """Execute the requested action exactly once."""
        return self.executor.execute(GlsTask(request))
