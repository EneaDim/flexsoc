"""Public per-run Config API."""

from __future__ import annotations

from flexsoc.executors.base import Executor
from flexsoc.executors.local import LocalExecutor
from flexsoc.tasks.config.config import ConfigRequest, ConfigResult, ConfigTask


class ConfigAPI:
    """Submit one configuration Task to the execution boundary."""

    def __init__(self, executor: Executor | None = None):
        """Keep the optional injected executor."""
        self.executor = executor if executor is not None else LocalExecutor()

    def execute(self, request: ConfigRequest) -> ConfigResult:
        """Execute one configuration operation."""
        return self.executor.execute(ConfigTask(request))
