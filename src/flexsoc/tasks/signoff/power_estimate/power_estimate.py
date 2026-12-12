"""Independent power estimate producer."""

from dataclasses import dataclass
from pathlib import Path
from flexsoc.tasks.core.asic import StageResult, number
from flexsoc.tasks.signoff.common import AnalysisRequest, AnalysisTask
from flexsoc.tasks.signoff.opensta import context, execute_sta
from flexsoc.tasks.signoff.power import instance_power, power_report


@dataclass(frozen=True)
class PowerEstimateRequest(AnalysisRequest):
    """Select a power estimate action on the requested netlist context."""


@dataclass(frozen=True)
class PowerEstimateResult(StageResult):
    """Report power estimate outcome, artifacts and evidence."""


def run_power_estimate(work: Path, values: dict, assumptions: dict) -> dict:
    """Measure vectorless power with explicitly authored input activity and duty."""
    values = {**values, "activity_cmd": "-input", "activity_model": "primary_input_assumption",
              "activity": assumptions["activity"], "duty": assumptions["duty"],
              "instance_power": assumptions.get("instance_power", False)}
    execute_sta(work, values, "signoff/power_estimate/run.tcl.j2", "power_estimate")
    result = power_report(work, values, activity=False)
    result.update(activity_source="primary_input_assumption", activity=assumptions["activity"],
                  duty=assumptions["duty"])
    if values["instance_power"]:
        report = work / "instance_power.rpt"
        instances = instance_power(report.read_text(encoding="utf-8"))
        result.update(instance_report=str(report), instance_count=len(instances),
                      negative_total_instances=sum(row["total_w"] < 0 for row in instances.values()))
    return result


class PowerEstimateTask(AnalysisTask[PowerEstimateResult]):
    """Own the power estimate analysis without invoking another Task."""

    analysis = 'power_estimate'
    result_type = PowerEstimateResult
    native_tools = ('sta',)
    template_names = (
        'power_estimate/run.tcl.j2',
        'opensta/header.tcl.j2',
        'opensta/common.tcl.j2',
        'opensta/sta_routed.tcl.j2',
        'opensta/complete.tcl.j2',
        'power_estimate/power_estimate.tcl.j2',
    )
    source_names = ('power_estimate/power_estimate.py', 'power.py', 'opensta.py')
    workload = False
    blocked_on_inputs = False

    def defaults(self) -> dict:
        """Return only settings consumed by this analysis."""
        return {'activity': 0.1, 'duty': 0.5, 'instance_power': False}

    def configuration(self) -> dict:
        """Validate finite activity and duty assumptions within their physical range."""
        cfg = self.store.read_json(self.settings)
        if set(cfg) == {"activity", "duty"}:
            cfg = {**cfg, "instance_power": False}
        if set(cfg) != set(self.defaults()) or type(cfg["instance_power"]) is not bool:
            raise ValueError("invalid power estimate settings")
        for key in ("activity", "duty"):
            number(cfg[key], key, 0, 1)
        return {**cfg, "test": self.request.test}

    def execute_analysis(self, work, cfg, tech, artifacts, syn, flist, prepared) -> dict:
        """Produce the native analysis or correlate the recorded reports."""
        corner = tech.setup_corner
        ctx = context(work, self.top, self.request.stage, tech.corners[corner], artifacts["netlist"],
                      artifacts["sdc"], artifacts.get("spef"), corner, "setup")
        ctx.update(pdk=tech.name, variant=self.request.interface)
        return run_power_estimate(work, ctx, cfg)
