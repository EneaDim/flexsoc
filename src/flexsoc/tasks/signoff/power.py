"""Reuse OpenSTA vectorless and VCD activity power producers."""
import math
import re
from pathlib import Path

from flexsoc.tasks.signoff.sta import execute_sta
from flexsoc.tasks.signoff.fusion import correlate
from flexsoc.tasks.syn.common import require_files
from flexsoc.templates.engine import templates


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
    if activity:
        percentages = ACTIVITY_PERCENT_RE.findall(text)
        if len(percentages) != 1 or not 0 < float(percentages[0]) <= 100:
            raise ValueError("OpenSTA did not annotate a positive fraction of the workload")
        result["annotated_percent"] = float(percentages[0])
    return result


def run_power(work: Path, values: dict, analysis: str, assumptions: dict) -> dict:
    """Generate statistical or activity-based power, or correlate aligned timing paths."""
    if analysis == "power_estimate":
        body = templates.render("signoff/opensta/power_estimate.tcl.j2", **values, activity_cmd="-input",
                                activity_model="primary_input_assumption", activity=assumptions["activity"],
                                duty=assumptions["duty"])
    else:
        prefix = templates.render("signoff/opensta/activity.tcl.j2", **values)
        name = "fusion" if analysis == "fusion" else "power_analysis"
        body = prefix + "\n" + templates.render(f"signoff/opensta/{name}.tcl.j2", **values)
    execute_sta(work, values, body, analysis)
    report = work / ("fusion.rpt" if analysis == "fusion" else "power.rpt")
    require_files(report)
    text = report.read_text(encoding="utf-8")
    result = power_values(text, activity=analysis != "power_estimate")
    if analysis == "fusion":
        per_cell = work / ".highest_power.rpt"
        require_files(per_cell)
        result.update(correlate(text, per_cell.read_text(encoding="utf-8")))
    # Measurement success is not a power-budget acceptance decision.
    return {"status": "GENERATED", "report": str(report), **result}
