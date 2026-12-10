"""Typed execution boundary shared by all engineering stages."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TypeVar
from flexsoc.tasks.base import InternalTask

T = TypeVar("T")


class Executor(ABC):
    """Execute a submitted engineering task without knowing its domain."""

    @abstractmethod
    def execute(self, task: InternalTask[T]) -> T:
        """Return the concrete task's result without changing its semantics."""
