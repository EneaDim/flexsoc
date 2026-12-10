"""Public Filelist API: execute exactly one Task through LocalExecutor."""
from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.design.rtl.flist.flist import FilelistRequest, FilelistResult, FilelistTask


class FilelistAPI:
    """Forward typed requests without interpreting stage results."""

    def __init__(self, executor: Executor | None = None):
        """Select the shared execution boundary."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: FilelistRequest) -> FilelistResult:
        """Execute the Task once and return its technical result."""
        return self.executor.execute(FilelistTask(request))
