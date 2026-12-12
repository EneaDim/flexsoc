"""Read recorded GLS attempt telemetry without executing or qualifying a workload."""
from pathlib import Path
from flexsoc.tasks.config.context import Workspace
import json
import math
import re


def _document(path: Path) -> dict:
    """Treat absent, interrupted or malformed operational files as unavailable."""
    try:
        if path.is_symlink() or not path.is_file():
            return {}
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _duration(event: dict) -> float | None:
    """Use measured elapsed time only, including failed native invocations."""
    value = event.get("elapsed_seconds")
    if type(value) in (int, float) and math.isfinite(value) and value >= 0:
        return float(value)
    return None



# Verilator reports its own elapsed phases, not the subsequent Cocotb Make
# compiler/linker timings. The pinned 5.050 banner uses these field names.
_VERILATION = re.compile(
    r"^- Verilator: Walltime (\d+(?:\.\d+)?) s "
    r"\(elab=(\d+(?:\.\d+)?), cvt=(\d+(?:\.\d+)?), "
    r"bld=(\d+(?:\.\d+)?)\); cpu ", re.MULTILINE)
_CPP_FILES = re.compile(r"into [\d.]+ MB in (\d+) C\+\+ files")


def verilator_phases(path: Path) -> dict:
    """Read one unambiguous native Verilation report, including interrupted builds."""
    matches, counts = [], []
    try:
        with path.open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                match = _VERILATION.search(line)
                if match:
                    matches.append(tuple(map(float, match.groups())))
                match = _CPP_FILES.search(line)
                if match:
                    counts.append(int(match[1]))
    except OSError:
        return {"status": "UNAVAILABLE"}
    if len(matches) != 1:
        return {"status": "AMBIGUOUS" if matches else "UNAVAILABLE"}
    wall, elaboration, conversion, internal_build = matches[0]
    return {"status": "OBSERVED", "wall_s": wall, "elaboration_s": elaboration,
            "conversion_s": conversion, "internal_build_s": internal_build,
            "cpp_files": counts[0] if len(counts) == 1 else None}

def inspect_attempts(root: Path, folder: Path) -> list[dict]:
    """Match preserved attempt logs to CLI process metrics by exact absolute path.

    This is operational history, not sealed Evidence. A replaced attempt or a
    moved workspace may not have a unique matching measurement. Do not infer
    timings or a comparable benchmark from such records.
    """
    attempts = folder / "attempts"
    logs = Workspace(root).metadata / "logs"
    if attempts.is_symlink() or not attempts.is_dir():
        return []
    if logs.is_symlink() or logs.parent.is_symlink():
        return []
    records = []
    for path in sorted(logs.glob("gls-*-metrics.json")):
        data = _document(path)
        if data.get("stage") == "gls" and isinstance(data.get("processes"), list):
            records.append((path, data))
    rows = []
    for attempt in sorted(attempts.iterdir(), key=lambda p: p.name):
        if attempt.is_symlink() or not attempt.is_dir() or not attempt.name.isascii() or not attempt.name.isdigit():
            continue
        qor = _document(attempt / "qor.json")
        native = {name: (attempt / filename).resolve() for name, filename in (
            ("models", "models.log"), ("compile", "compile.log"), ("simulation", "sim.log"))
            if (attempt / filename).is_file() and not (attempt / filename).is_symlink()}
        matches = []
        for path, data in records:
            # Old measurements cannot describe an attempt which was overwritten.
            try:
                if any(log.stat().st_mtime_ns > path.stat().st_mtime_ns for log in native.values()):
                    continue
            except OSError:
                continue
            events = {}
            for name, log in native.items():
                found = [event for event in data["processes"] if isinstance(event, dict)
                         and isinstance(event.get("logs"), list) and str(log) in event["logs"]]
                if len(found) == 1:
                    events[name] = found[0]
            if events and set(events) == set(native):
                matches.append((path, data, events))
        row = {"attempt": str(attempt.resolve()), "profile": qor.get("build_profile"),
               "seed": qor.get("seed"), "jobs": qor.get("build_jobs"),
               "status": qor.get("status"), "checks": qor.get("checks"),
               "logs": {name: str(log) for name, log in native.items()},
               "measurement": "UNAVAILABLE" if not matches else "AMBIGUOUS" if len(matches) > 1 else "OBSERVED",
               "models_s": None, "compile_s": None, "simulation_s": None,
               "build_written_bytes": None, "metrics": None,
               "verilation": verilator_phases(native["compile"]) if "compile" in native
               else {"status": "UNAVAILABLE"}, "remaining_make_s": None}
        if len(matches) == 1:
            path, data, events = matches[0]
            row.update({name + "_s": _duration(event) for name, event in events.items()})
            size = data.get("build_written_bytes")
            row.update(metrics=str(path.resolve()), build_written_bytes=size if type(size) is int and size >= 0 else None)
            # Difference includes Make orchestration, C++ compile/link and any
            # other work outside Verilator. It is not a compiler-only timer.
            phases = row["verilation"]
            if phases["status"] == "OBSERVED" and row["compile_s"] is not None:
                if row["compile_s"] >= phases["wall_s"]:
                    row["remaining_make_s"] = row["compile_s"] - phases["wall_s"]
        rows.append(row)
    return rows
