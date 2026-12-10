"""Typed engineering tasks submitted to an Executor."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Generic, TypeVar

T = TypeVar("T")


class InternalTask(ABC, Generic[T]):
    """Python work, always invoked by an executor."""

    @abstractmethod
    def run(self) -> T:
        """Perform the task under an executor."""
