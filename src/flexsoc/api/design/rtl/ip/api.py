"""Public RTL core/top API; execution and source generation belong to the Task."""
from __future__ import annotations

from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.design.rtl.ip.ip import RTLRequest, RTLResult, RTLTask


class RTLCoreAPI:
    """Expose RTL operations without duplicating Task or Evidence logic."""

    def __init__(self, executor: Executor | None = None):
        """Use the supplied executor or the shared local implementation."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: RTLRequest) -> RTLResult:
        """Forward the request to the selected Executor, returning its result.

        The API does not render RTL, read producer manifests or validate
        evidence independently: the task remains the single owner.
        """
        return self.executor.execute(RTLTask(request))
