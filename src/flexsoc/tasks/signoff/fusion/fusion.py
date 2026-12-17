"""Join recorded native timing paths with workload instance power by exact identity."""
from dataclasses import dataclass
import json
from heapq import nsmallest
from pathlib import Path

from flexsoc.tasks.core.asic import StageResult, current_external
from flexsoc.tasks.signoff.common import AnalysisRequest, AnalysisTask
from flexsoc.tasks.signoff.power import read_instance_power
from flexsoc.tasks.signoff.sta.sta import native_paths


@dataclass(frozen=True)
class FusionRequest(AnalysisRequest):
    """Select a fusion action on the requested netlist context."""


@dataclass(frozen=True)
class FusionResult(StageResult):
    """Report fusion outcome, artifacts and evidence."""


def correlate(document: dict, instances: dict, mode: str = "setup") -> dict:
    """Correlate data-path instances from native JSON, retaining unmatched identities."""
    paths = native_paths(document, mode)
    all_names, matched_names = set(), set()
    matches = 0
    for path, check in zip(paths, document["checks"]):
        if not isinstance(check.get("source_path"), list):
            raise ValueError("missing native data-path points")
        names = {point["instance"] for point in check["source_path"] if point.get("instance")}
        known = names & instances.keys()
        all_names.update(names)
        matched_names.update(known)
        matches += len(known)
        path["matched_instances"] = sorted(known)
        path["unmatched_instances"] = sorted(names - known)
        path["matched_instance_power_w"] = sum(instances[name]["total_w"] for name in known)
    if not paths or not matches:
        raise ValueError("fusion requires native paths and nonempty exact instance-power matches")
    return {"paths": paths, "matched_stage_instances": matches, "instance_count": len(instances),
            "unique_path_instances": len(all_names), "unique_matched_instances": len(matched_names),
            "match_percent": 100 * len(matched_names) / len(all_names),
            "unique_matched_power_w": sum(instances[name]["total_w"] for name in matched_names),
            "hotspots": [{"instance": name, **instances[name]} for name in nsmallest(10,
                instances, key=lambda name: (-instances[name]["total_w"], name))],
            "semantics": "average matched instance power; not marginal path energy"}


class FusionTask(AnalysisTask[FusionResult]):
    """Own the fusion analysis without invoking another Task."""

    analysis = 'fusion'
    result_type = FusionResult
    native_tools = ()
    template_names = ()
    source_names = ('fusion/fusion.py', 'sta/sta.py', 'power.py')
    workload = True
    blocked_on_inputs = True

    def defaults(self) -> dict:
        """Return only settings consumed by this analysis."""
        return {}

    def prepare(self, cfg, tech, artifacts, syn, inputs, external) -> dict:
        """Verify and collect the additional evidence consumed by this analysis."""
        power, power_inputs = self.require_stage(f"{self.base_stage}/power_analysis/{self.request.test}")
        key = f"{self.base_stage}/sta/execution"
        timing = self.read_execution(self.store.inspect_one(key))
        if not current_external(timing.get("external", {})):
            raise ValueError("current timing evidence is required for fusion")
        corner = timing.get("corners", {}).get(tech.setup_corner, {})
        if not corner.get("constraint_ok") or "setup" not in corner.get("modes", {}):
            raise ValueError("completed constrained setup timing is required for fusion")
        expected = {"corner": tech.setup_corner, "stage": self.request.stage, "pdk": tech.name, "top": self.top,
                    "netlist": str(artifacts["netlist"]), "sdc": str(artifacts["sdc"]),
                    "spef": str(artifacts["spef"]) if "spef" in artifacts else "{}"}
        if any(power.get(key) != value for key, value in expected.items()):
            raise ValueError("timing and power contexts differ")
        inputs.update(power_inputs)
        inputs.update(self.evidence_inputs(key, "RECORDED"))
        external.update(power["external"])
        external.update(timing["external"])
        return {"timing": timing, "power": power}

    def execute_analysis(self, work, cfg, tech, artifacts, syn, flist, prepared) -> dict:
        """Produce the native analysis or correlate the recorded reports."""
        timing, power = prepared["timing"], prepared["power"]
        paths = Path(timing["corners"][tech.setup_corner]["modes"]["setup"]["paths_json"])
        instance_report = Path(power["instance_report"])
        data = correlate(json.loads(paths.read_text(encoding="utf-8")),
                         read_instance_power(instance_report))
        data.update(status="GENERATED", corner=tech.setup_corner, stage=self.request.stage, top=self.top,
                    pdk=tech.name, workload=cfg["test"], timing_report=str(paths), instance_report=str(instance_report),
                    total_w=power["total_w"], annotated_percent=power["annotated_percent"],
                    instance_power_model_review=power.get("instance_power_model_review"),
                    negative_total_instances=power.get("negative_total_instances"))
        return data
