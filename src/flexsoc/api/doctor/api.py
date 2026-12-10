"""Public read-only Doctor API."""

from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.doctor.doctor import DoctorRequest, DoctorResult, DoctorTask


class DoctorAPI:
    """Submit one DoctorTask through the chosen executor."""

    def __init__(self, executor: Executor | None = None):
        """Keep the execution boundary for this API."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: DoctorRequest) -> DoctorResult:
        """Execute one read-only inspection."""
        return self.executor.execute(DoctorTask(request))
