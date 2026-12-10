"""Typed API for the model lifecycle."""
from __future__ import annotations

from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.design.model.model import ModelRequest, ModelResult, ModelTask


class ModelAPI:
    """Submit one typed model request through the shared executor."""

    def __init__(self, executor: Executor | None = None):
        """Use the supplied executor or the local execution boundary."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: ModelRequest) -> ModelResult:
        """Execute the requested Task once and return its technical Result."""
        return self.executor.execute(ModelTask(request))
