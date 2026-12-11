"""Render the shared OpenSTA timing and analysis templates and parse actual reports."""
from __future__ import annotations

import math
import re
from pathlib import Path

from flexsoc.tasks.syn.common import native, require_files
from flexsoc.tasks.core.pdk.views import executable
from flexsoc.templates.engine import templates


FLOAT = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
WNS_RE = re.compile(rf"^\s*wns(?:\s+\w+)?\s+({FLOAT})\s*$", re.I | re.M)
TNS_RE = re.compile(rf"^\s*tns(?:\s+\w+)?\s+({FLOAT})\s*$", re.I | re.M)
UNCONSTRAINED_RE = re.compile(r"\bThere (?:is|are)\s+(\d+)\s+unconstrained endpoints?\b", re.I)
NO_CLOCK_RE = re.compile(r"\bThere (?:is|are)\s+(\d+)\s+registers? (?:with no|without) clock\b", re.I)


def timing_metrics(text: str, stage: str, mode: str) -> dict:
    """Classify actual WNS/TNS and constraints, retaining pre-CTS hold as advisory."""
    wns, tns = WNS_RE.findall(text), TNS_RE.findall(text)
    if len(wns) != 1 or len(tns) != 1:
        raise ValueError("OpenSTA report lacks unique WNS/TNS metrics")
    wns, tns = float(wns[0]), float(tns[0])
    if not math.isfinite(wns) or not math.isfinite(tns):
        raise ValueError("nonfinite timing metrics")
    unconstrained = max((int(n) for n in UNCONSTRAINED_RE.findall(text)), default=0)
    no_clock = max((int(n) for n in NO_CLOCK_RE.findall(text)), default=0)
    violations = len(re.findall(r"slack\s+\(VIOLATED\)", text, re.I))
    role = "advisory" if stage == "post_syn" and mode == "hold" else "gating"
    violation = wns < 0 or tns < 0 or violations > 0
    status = "FAIL" if unconstrained or no_clock or (violation and role == "gating") else "REVIEW" if violation else "PASS"
    return {"status": status, "wns": wns, "tns": tns, "unconstrained_endpoints": unconstrained,
            "violating_paths": violations, "registers_without_clock": no_clock, "role": role}


def context(work: Path, top: str, stage: str, liberty: Path, netlist: Path,
            sdc: Path, spef: Path | None, corner: str, mode: str) -> dict:
    """Use one aligned timing context for every shared OpenSTA producer."""
    return {"analysis": "", "design": top, "variant": "", "pdk": "", "stage": stage,
            "corner": corner, "mode": mode, "workload": "", "top": top, "liberty": str(liberty),
            "macro_liberties": "{}", "netlist": str(netlist), "sdc": str(sdc),
            "spef": str(spef) if spef else "{}", "activity_file": "{}", "activity_scope": "{}",
            "gls_report": "{}", "report_dir": str(work), "limitations": "# Engineering analysis; not foundry signoff.",
            "delay_type": "max" if mode == "setup" else "min", "endpoint_group_limit": 50,
            "endpoint_path_limit": 1, "near_critical_limit": 0.1,
            "clock_network": "propagated" if spef else "ideal",
            "interconnect": "extracted" if spef else "pre_layout",
            "routed_block": templates.render("signoff/opensta/sta_routed.tcl.j2") if spef else ""}


def execute_sta(work: Path, values: dict, body: str, analysis: str) -> None:
    """Run OpenSTA and require a completion marker, not merely a zero exit code."""
    work.mkdir(parents=True, exist_ok=True)
    values = {**values, "analysis": analysis, "final_block": body + '\nputs "FLEXSOC_SIGNOFF_COMPLETE"\nexit\n'}
    script = work / "analysis.tcl"
    script.write_text(templates.render("signoff/opensta/header.tcl.j2", **values) + "\n" +
                      templates.render("signoff/opensta/common.tcl.j2", **values), encoding="utf-8")
    log = native([executable("sta"), "-exit", script], work, work / "sta.log")
    if not re.search(r"^FLEXSOC_SIGNOFF_COMPLETE\s*$", log, re.M) or re.search(r"^\s*(?:Error:|ERROR:)", log, re.M):
        raise ValueError(f"OpenSTA analysis did not complete cleanly: {work / 'sta.log'}")


def run_timing(work: Path, values: dict) -> dict:
    """Produce one setup or hold report and its native SDF timing artifact."""
    sdf = work / "timing.sdf"
    body = templates.render("signoff/opensta/sta.tcl.j2", **values) + "\n" + templates.render(
        "signoff/opensta/sdf.tcl.j2", sdf_file=str(sdf), divider="/")
    execute_sta(work, values, body, "sta")
    report = work / "timing.rpt"
    require_files(report, sdf)
    result = timing_metrics(report.read_text(encoding="utf-8"), values["stage"], values["mode"])
    return {**result, "corner": values["corner"], "mode": values["mode"], "report": str(report), "sdf": str(sdf)}
