"""Local execution of exactly one typed engineering task."""
from __future__ import annotations

from flexsoc.executors.base import Executor, T
from flexsoc.executors.process import ExecutionContext
from flexsoc.tasks.base import InternalTask


class LocalExecutor(Executor):
    """Bind one invocation context and execute the submitted task locally."""

    def execute(self, task: InternalTask[T]) -> T:
        """Reuse the caller's observation context or create an isolated one."""
        with ExecutionContext.current().activate() as context:
            with context.processes.task(type(task).__name__):
                return task.run()
