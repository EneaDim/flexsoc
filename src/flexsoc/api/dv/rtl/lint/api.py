"""Public RTL lint API; no legacy backend imports."""
from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.dv.rtl.lint.lint import LintRequest, LintResult, LintTask


class LintAPI:
    """Expose recorded RTL lint evidence through the common Executor contract."""

    def __init__(self, executor: Executor | None = None):
        """Use the supplied executor or the shared local implementation."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: LintRequest) -> LintResult:
        """Dispatch one lint operation; the Task owns tools and saved results."""
        return self.executor.execute(LintTask(request))
