"""Public API for RTL scenario sources and generated vectors."""
from __future__ import annotations

from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.dv.rtl.functional.tests import RTLTestsRequest, RTLTestsResult, RTLTestsTask


class RTLTestsAPI:
    """Execute one RTL test Task without running other stages."""

    def __init__(self, executor: Executor | None = None):
        """Keep one executor for public requests."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: RTLTestsRequest) -> RTLTestsResult:
        """Submit one functional operation and return its Result."""
        return self.executor.execute(RTLTestsTask(request))
