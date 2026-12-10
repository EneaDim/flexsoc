"""Public Vendor API using the local execution boundary."""

from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.vendor.vendor import VendorRequest, VendorResult, VendorTask


class VendorAPI:
    """Submit one vendor import Task to an executor."""

    def __init__(self, executor: Executor | None = None):
        """Keep the selected executor."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: VendorRequest) -> VendorResult:
        """Run exactly one importer task."""
        return self.executor.execute(VendorTask(request))
