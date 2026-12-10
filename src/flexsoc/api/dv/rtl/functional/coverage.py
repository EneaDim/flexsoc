"""Public RTL coverage API."""

from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.dv.rtl.functional.coverage import CoverageRequest, CoverageResult, CoverageTask


class CoverageAPI:
    """Expose recorded RTL coverage through the shared Executor.

    The task owns Verilator database aggregation and provenance checks;
    this API does not rerun tests or reinterpret measured points.
    """

    def __init__(self, executor: Executor | None = None):
        """Select the shared execution boundary."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: CoverageRequest) -> CoverageResult:
        """Aggregate on --run; otherwise return stored results with separate
        technical result, input freshness, and artifact integrity assessments.
        """
        return self.executor.execute(CoverageTask(request))
