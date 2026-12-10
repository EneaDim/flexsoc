"""Typed API boundary for functional traceability."""
from __future__ import annotations

from flexsoc.executors.local import LocalExecutor
from flexsoc.executors.base import Executor
from flexsoc.tasks.core.trace.trace import TraceTask, TraceRequest, TraceResult


class TraceAPI:
    """Submit one Trace task through the shared execution boundary."""

    def __init__(self, executor: Executor | None = None):
        """Accept an executor for this API instance."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: TraceRequest) -> TraceResult:
        """Run exactly one requested Trace operation."""
        return self.executor.execute(TraceTask(request))
