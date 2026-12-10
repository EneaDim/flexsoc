"""Typed API for HJSON and CSR collateral lifecycle."""
from __future__ import annotations

from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.design.rtl.csr.csr import CSRRequest, CSRResult, CSRTask


class CSRAPI:
    """Submit exactly one CSR request through the shared executor."""

    def __init__(self, executor: Executor | None = None):
        """Keep a supplied or local execution boundary."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: CSRRequest) -> CSRResult:
        """Return one technical Result for the requested CSR action."""
        return self.executor.execute(CSRTask(request))
