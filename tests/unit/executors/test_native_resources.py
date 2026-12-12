"""Validate native worker policy and affinity limits."""
import pytest
from flexsoc.executors import resources


def test_worker_budget(monkeypatch):
    """Resolve requested jobs against affinity and reject invalid explicit limits."""
    monkeypatch.setattr(resources.os, "sched_getaffinity", lambda pid: {0, 1, 2, 3})
    monkeypatch.delenv("FLEXSOC_JOBS", raising=False)
    assert resources.worker_count() == 2
    monkeypatch.setenv("FLEXSOC_JOBS", "8")
    assert resources.worker_count() == 4
    assert resources.limit_workers(3) == 3
    assert resources.worker_count(1, variable="FLEXSOC_FORMAL_JOBS") == 1
    for value in ("0", "-1", "1.5", "129", "auto"):
        monkeypatch.setenv("FLEXSOC_JOBS", value)
        with pytest.raises(ValueError, match="FLEXSOC_JOBS"):
            resources.worker_count()
