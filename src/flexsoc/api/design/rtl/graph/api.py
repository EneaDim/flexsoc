"""Public Graph API: execute exactly one Task through LocalExecutor."""
from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.design.rtl.graph.graph import GraphRequest, GraphResult, GraphTask


class GraphAPI:
    """Forward typed requests without interpreting stage results."""

    def __init__(self, executor: Executor | None = None):
        """Select the shared execution boundary."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: GraphRequest) -> GraphResult:
        """Execute the Task once and return its technical result."""
        return self.executor.execute(GraphTask(request))
