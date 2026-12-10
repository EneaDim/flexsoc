"""Public API for saving, loading and compacting qualified releases."""
from __future__ import annotations
from flexsoc.executors.local import LocalExecutor
from flexsoc.executors.base import Executor
from flexsoc.tasks.core.package.package import PackageRequest, PackageResult, PackageTask


class PackageAPI:
    """Dispatch one explicit package transfer through the local executor."""

    def __init__(self, executor: Executor | None = None):
        """Keep one local or injected executor."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: PackageRequest) -> PackageResult:
        """Run one package operation and return its factual result."""
        return self.executor.execute(PackageTask(request))
