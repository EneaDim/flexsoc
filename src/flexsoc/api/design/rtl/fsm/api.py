"""Public API for FSM specification and generation."""
from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.design.rtl.fsm import FSMRequest, FSMResult, FSMTask


class FSMAPI:
    """Submit exactly one FSM task to the existing Executor."""

    def __init__(self, executor: Executor | None = None):
        """Use the caller's Executor or the standard local Executor."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: FSMRequest) -> FSMResult:
        """Execute the selected FSM operation once."""
        return self.executor.execute(FSMTask(request))
