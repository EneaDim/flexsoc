"""Independent power analysis producer."""

from dataclasses import dataclass
from pathlib import Path
from flexsoc.tasks.core.asic import StageResult, current_external, require_files
from flexsoc.tasks.signoff.common import AnalysisRequest, AnalysisTask
from flexsoc.tasks.signoff.opensta import context, execute_sta
from flexsoc.tasks.signoff.power import instance_power, power_report


@dataclass(frozen=True)
class PowerAnalysisRequest(AnalysisRequest):
    """Select a power analysis action on the requested netlist context."""


@dataclass(frozen=True)
class PowerAnalysisResult(StageResult):
    """Report power analysis outcome, artifacts and evidence."""


def run_power_analysis(work: Path, values: dict) -> dict:
    """Measure workload power and preserve signed per-instance model diagnostics."""
    execute_sta(work, values, "signoff/power_analysis/run.tcl.j2", "power_analysis")
    result = power_report(work, values, activity=True)
    per_cell = work / "instance_power.rpt"
    require_files(per_cell)
    instances = instance_power(per_cell.read_text(encoding="utf-8"))
    negative_internal = sum(row["internal_w"] < 0 for row in instances.values())
    negative_total = sum(row["total_w"] < 0 for row in instances.values())
    result.update(instance_report=str(per_cell), instance_count=len(instances),
                  negative_internal_instances=negative_internal, negative_total_instances=negative_total,
                  instance_power_model_review="REVIEW" if negative_total else "PASS",
                  activity_source="gate_vcd", workload=values["workload"],
                  trace_window=values["trace_window"],
                  trace_window_energy_j_estimate=result["total_w"] * values["trace_window"]["duration_s"])
    return result


class PowerAnalysisTask(AnalysisTask[PowerAnalysisResult]):
    """Own the workload power analysis without invoking another Task."""

    analysis = 'power_analysis'
    result_type = PowerAnalysisResult
    native_tools = ('sta',)
    template_names = (
        'power_analysis/run.tcl.j2',
        'opensta/header.tcl.j2',
        'opensta/common.tcl.j2',
        'opensta/sta_routed.tcl.j2',
        'opensta/complete.tcl.j2',
        'power_analysis/activity.tcl.j2',
        'power_analysis/power_analysis.tcl.j2',
    )
    source_names = ('power_analysis/power_analysis.py', 'power.py', 'opensta.py')
    workload = True
    blocked_on_inputs = True

    def defaults(self) -> dict:
        """Return only settings consumed by this analysis."""
        return {}

    def prepare(self, cfg, tech, artifacts, syn, inputs, external) -> dict:
        """Verify and collect the additional evidence consumed by this analysis."""
        key = f"{self.base_stage}/gls/{self.request.test}/execution"
        wave = self.read_execution(self.store.inspect_one(key))
        if wave.get("status") != "PASS" or not current_external(wave.get("external", {})):
            raise ValueError("current passing gate-level workload is required for activity analysis")
        inputs.update(self.evidence_inputs(key, "RECORDED"))
        external.update(wave["external"])
        return {"wave": wave}

    def execute_analysis(self, work, cfg, tech, artifacts, syn, flist, prepared) -> dict:
        """Produce the native analysis or correlate the recorded reports."""
        corner = tech.setup_corner
        ctx = context(work, self.top, self.request.stage, tech.corners[corner], artifacts["netlist"],
                      artifacts["sdc"], artifacts.get("spef"), corner, "setup")
        ctx.update(pdk=tech.name, variant=self.request.interface)
        wave = prepared["wave"]
        ctx.update(activity_file=wave["wave"], activity_scope=wave["scope"], gls_report=wave["report"],
                   workload=cfg["test"], trace_window=wave["trace_window"])
        return run_power_analysis(work, ctx)
