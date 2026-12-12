"""Bound native worker counts without scheduling concurrent engineering Tasks."""
import os


def worker_count(default: int = 2, *, variable: str = "FLEXSOC_JOBS") -> int:
    """Resolve an explicit per-tool CPU budget, limited by local CPU affinity.

    This is not a memory guarantee. Formal engines have their own conservative
    default because a proof worker can consume much more memory than a compiler.
    """
    raw = os.environ.get(variable, str(default))
    if not raw.isascii() or not raw.isdecimal() or not 1 <= int(raw) <= 128:
        raise ValueError(f"{variable} must be an integer in 1..128")
    return limit_workers(int(raw))


def limit_workers(requested: int) -> int:
    """Respect local CPU affinity for an already validated authored budget."""
    available = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
    return min(requested, max(1, available))
