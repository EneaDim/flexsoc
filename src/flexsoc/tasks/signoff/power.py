"""Shared native power report parsers, used by both power analyses and Fusion."""
import math
from collections.abc import Iterable
import re
from pathlib import Path

from flexsoc.tasks.core.asic import require_files


POWER_RE = re.compile(r"^\s*Total\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)", re.M)
ACTIVITY_PERCENT_RE = re.compile(r"^annotated_percent=([0-9]+(?:\.[0-9]+)?)%\s*$", re.M)


def power_values(text: str, *, activity: bool = False) -> dict:
    """Require measured report totals and, for workload power, actual annotation."""
    matches = POWER_RE.findall(text)
    if len(matches) != 1:
        raise ValueError("OpenSTA report lacks unique power totals")
    values = tuple(map(float, matches[0]))
    if not all(math.isfinite(v) and v >= 0 for v in values):
        raise ValueError("invalid power totals")
    result = dict(zip(("internal_w", "switching_w", "leakage_w", "total_w"), values))
    result["dynamic_w"] = values[0] + values[1]
    if activity:
        percentages = ACTIVITY_PERCENT_RE.findall(text)
        if len(percentages) != 1 or not 0 < float(percentages[0]) <= 100:
            raise ValueError("OpenSTA did not annotate a positive fraction of the workload")
        result["annotated_percent"] = float(percentages[0])
        counts = {}
        for key in ("annotated_pins", "unannotated_pins"):
            matches = re.findall(rf"^{key}=(\d+)$", text, re.M)
            if len(matches) != 1:
                raise ValueError(f"missing unique native {key}")
            counts[key] = int(matches[0])
        total = sum(counts.values())
        if not total or abs(100 * counts["annotated_pins"] / total - result["annotated_percent"]) > 0.011:
            raise ValueError("inconsistent native activity annotation counts")
        result.update(counts)
    return result


def instance_power(text: str | Iterable[str]) -> dict:
    """Parse signed internal power without clipping; reject nonfinite or invalid rows."""
    instances = {}
    for line in text.splitlines() if isinstance(text, str) else text:
        columns = line.split(maxsplit=4)
        if len(columns) != 5:
            continue
        try:
            powers = tuple(map(float, columns[:4]))
        except ValueError:
            continue  # Native report headers are not data rows.
        name = columns[4].rstrip("\r\n")
        # Liberty internal energy can include a signed switching-energy correction.
        # Preserve its sign, including a negative instance total, for model review.
        if not all(math.isfinite(value) for value in powers) or powers[1] < 0 or powers[2] < 0:
            raise ValueError(f"invalid instance power: {name}: {columns[:4]}")
        if powers[3] < 0 and powers[0] >= 0:
            raise ValueError(f"invalid instance total power: {name}: {columns[:4]}")
        row = dict(zip(("internal_w", "switching_w", "leakage_w", "total_w"), powers))
        if name in instances and instances[name] != row:
            raise ValueError(f"conflicting instance power: {name}")
        instances[name] = row
    if not instances:
        raise ValueError("missing native instance-power rows")
    return instances


def read_instance_power(path: Path) -> dict:
    """Stream a native instance report without holding its complete text in RAM."""
    with path.open(encoding="utf-8") as stream:
        return instance_power(stream)


def power_report(work: Path, values: dict, *, activity: bool) -> dict:
    """Normalize common native totals and preserve their exact engineering context."""
    report = work / "power.rpt"
    require_files(report)
    result = power_values(report.read_text(encoding="utf-8"), activity=activity)
    return {"status": "GENERATED", "report": str(report), "stage": values["stage"],
            "corner": values["corner"], "top": values["top"], "pdk": values["pdk"],
            "netlist": values["netlist"], "sdc": values["sdc"], "spef": values["spef"], **result}
