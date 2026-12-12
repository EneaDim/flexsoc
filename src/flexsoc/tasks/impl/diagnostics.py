"""Read raw ORFS progress, including attempts interrupted before Evidence publication.

These observations are operational diagnostics, never verified checkpoints or
qualification. Keep this reader independent of the physical producer.
"""
from pathlib import Path
import re

from flexsoc.tasks.impl.qor import routing_diagnostics


# Native ORFS GNU time summary and TritonRoute's coded iteration messages.
_TIME = re.compile(r"Elapsed time:\s*(\S+)\[h:\]min:sec\..*?Peak memory:\s*(\d+)KB")
_ITERATION = re.compile(r"\[INFO DRT-0195\]\s+Start (\d+)(?:st|nd|rd|th) optimization iteration")
_VIOLATIONS = re.compile(r"\[INFO DRT-0199\]\s+Number of violations\s*=\s*(\d+)\b")
_SAMPLE = re.compile(r"elapsed time\s*=\s*([\d:.]+),\s*memory\s*=\s*(\d+(?:\.\d+)?)\s*\(MB\)")


def read_driver(path: Path) -> dict:
    """Retain the last native time summary without inventing phase completion."""
    result = {"log": str(path), "elapsed": None, "peak_memory_kb": None}
    with path.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            match = _TIME.search(line)
            if match:
                result.update(elapsed=match[1], peak_memory_kb=int(match[2]))
    return result


def read_detailed_route(path: Path) -> dict:
    """Associate reported DRC counts with actual observed optimization iterations."""
    rows = []
    iteration = None
    sample = None
    completed_message = False
    with path.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            match = _ITERATION.search(line)
            if match:
                iteration = int(match[1])
            match = _VIOLATIONS.search(line)
            if match:
                rows.append({"iteration": iteration, "violations": int(match[1])})
            match = _SAMPLE.search(line)
            if match:
                sample = {"elapsed": match[1], "memory_mb": float(match[2])}
            if "[INFO DRT-0198]" in line and "Complete detail routing" in line:
                completed_message = True
    return {"log": str(path), "iterations": rows, "last_started_iteration": iteration,
            "last_resource_sample": sample, "complete_message_seen": completed_message}


def inspect_latest_attempt(stage: Path) -> dict:
    """Inspect the newest numeric attempt without modifying files or trusting logs."""
    attempts = stage / "attempts"
    if attempts.is_symlink() or not attempts.is_dir():
        return {}
    candidates = [p for p in attempts.iterdir() if p.name.isascii() and p.name.isdigit()
                  and p.is_dir() and not p.is_symlink()]
    if not candidates:
        return {}
    work = max(candidates, key=lambda p: int(p.name)).resolve()
    result = {"scope": "RAW_NATIVE_LOGS_NOT_EVIDENCE", "attempt": str(work),
              "driver_logs": [], "global_route": [], "detailed_route": [], "errors": []}

    def safe(path):
        # Do not follow symlinked log files or directories out of the attempt.
        return (path.is_file() and not any(p.is_symlink() for p in (path, *path.parents)
                if p.is_relative_to(work)) and path.resolve().is_relative_to(work))

    def collect(paths, reader, key):
        for path in sorted(paths):
            if safe(path):
                try:
                    result[key].append(reader(path))
                except OSError as exc:
                    result["errors"].append(f"{path}: {exc}")

    collect((work / "logs/driver").glob("*.log"), read_driver, "driver_logs")
    collect((work / "logs").glob("*/*/base/5_1_grt.log"), routing_diagnostics, "global_route")
    collect((work / "logs").glob("*/*/base/5_2_route.log"), read_detailed_route, "detailed_route")
    if not result["detailed_route"]:
        collect((work / "logs/driver").glob("*-5_2_route.log"), read_detailed_route, "detailed_route")
    return result
