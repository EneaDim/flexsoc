"""Shared OpenSTA context and native invocation, without a timing-analysis Task dependency."""
import re
from pathlib import Path

from flexsoc.tasks.core.asic import native
from flexsoc.tasks.core.pdk.views import executable
from flexsoc.templates.engine import templates


def context(work: Path, top: str, stage: str, liberty: Path, netlist: Path,
            sdc: Path, spef: Path | None, corner: str, mode: str) -> dict:
    """Use one aligned timing context for every shared OpenSTA producer."""
    return {"analysis": "", "design": top, "variant": "", "pdk": "", "stage": stage,
            "corner": corner, "mode": mode, "workload": "", "top": top, "liberty": str(liberty),
            "macro_liberties": "{}", "netlist": str(netlist), "sdc": str(sdc),
            "spef": str(spef) if spef else "{}", "activity_file": "{}", "activity_scope": "{}",
            "gls_report": "{}", "report_dir": str(work), "limitations": "# Engineering analysis; not foundry signoff.",
            "delay_type": "max" if mode == "setup" else "min", "endpoint_group_limit": 10,
            "endpoint_path_limit": 1,
            "clock_network": "propagated" if spef else "ideal",
            "interconnect": "extracted" if spef else "pre_layout",
            "has_spef": bool(spef)}


def execute_sta(work: Path, values: dict, template_name: str, analysis: str) -> None:
    """Run OpenSTA and require a completion marker, not merely a zero exit code."""
    work.mkdir(parents=True, exist_ok=True)
    values = {**values, "analysis": analysis}
    script = work / ("sta.tcl" if analysis == "sta" else "analysis.tcl")
    templates.write(template_name, script, force=True, **values)
    log = native([executable("sta"), "-exit", script], work, work / "sta.log",
                 phase=f"Timing — {values['corner']}" if analysis == "sta" else analysis.replace("_", " ").capitalize())
    if not re.search(r"^FLEXSOC_SIGNOFF_COMPLETE\s*$", log, re.M) or re.search(r"^\s*(?:Error:|ERROR:)", log, re.M):
        raise ValueError(f"OpenSTA analysis did not complete cleanly: {work / 'sta.log'}")
