"""Physical-only OpenROAD-flow-scripts implementation and resumable checkpoints."""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
import shutil
import time

from flexsoc.executors.process import ExecutionContext
from flexsoc.tasks.impl.orfs import DEFAULT_PHYSICAL, LEGACY_PHYSICAL, execute_orfs, physical_config
from flexsoc.executors.resources import worker_count, limit_workers
from flexsoc.tasks.core.asic import (StageRequest, StageResult, ASICStage, external_hashes,
    number, require_files, write_json)
from flexsoc.tasks.core.pdk.views import accepted_technology
from flexsoc.tasks.impl.qor import physical_qor, routing_diagnostics, intermediate_qor


# Pinned ORFS dependency-aware targets. Never use the forcing do-* recipes.
# The final finish target owns extraction, final reports and stream-out.
PHYSICAL_PHASES = (
    ("1_synth", "Import mapped netlist"),
    ("2_1_floorplan", "Floorplan / die and core"),
    ("2_2_floorplan_macro", "Floorplan / macro placement"),
    ("2_3_floorplan_tapcell", "Floorplan / tapcells and endcaps"),
    ("2_4_floorplan_pdn", "Floorplan / power grid"),
    ("3_1_place_gp_skip_io", "Placement / initial global placement"),
    ("3_2_place_iop", "Placement / I/O pins"),
    ("3_3_place_gp", "Placement / timing-driven global placement"),
    ("3_4_place_resized", "Placement / electrical repair"),
    ("3_5_place_dp", "Placement / detailed legalization"),
    ("4_1_cts", "CTS / clock tree and timing repair"),
    ("5_1_grt", "Routing / global routing"),
    ("5_2_route", "Routing / detailed routing"),
    ("5_3_fillcell", "Routing / filler cells"),
    ("6_1_fill", "Finalization / density-fill stage"),
    ("finish", "Finalization / extraction and GDS"),
)


def physical_phases(platform: str, top: str) -> list[dict]:
    """Declare observable native work with paths relative to its attempt."""
    result = Path("results") / platform / top / "base"
    logs = Path("logs") / platform / top / "base"
    return [{"target": target, "label": label, "status": "PENDING", "elapsed_seconds": None,
             "driver_log": str(Path("logs/driver") / f"{index:02d}-{target}.log"),
             "native_log": str(logs / ("6_report.log" if target == "finish" else f"{target}.log")),
             "checkpoints": [str(result / name) for name in (
                 ("6_final.v", "6_final.sdc", "6_final.spef", "6_final.odb", "6_final.gds")
                 if target == "finish" else (f"{target}.odb",))]}
            for index, (target, label) in enumerate(PHYSICAL_PHASES, 1)]


def checkpoint_signature(paths: tuple[Path, ...]) -> tuple | None:
    """Observe existing real checkpoint files without following symlinks."""
    if any(path.is_symlink() or not path.is_file() for path in paths):
        return None
    return tuple((stat.st_ino, stat.st_mtime_ns, stat.st_size)
                 for stat in (path.stat() for path in paths))


def run_physical(tech, config: Path, work: Path, jobs: int, phases: list[dict]) -> None:
    """Run each native target, verify its artifact, and stop on the first failure."""
    for index, phase in enumerate(phases, 1):
        files = tuple(work / name for name in phase["checkpoints"])
        before = checkpoint_signature(files)
        started = time.monotonic()
        phase["status"] = "RUNNING"
        try:
            with ExecutionContext.current().processes.phase(f"{index:02d}/{len(phases)}  {phase['label']}"):
                execute_orfs(tech, config, work, work / phase["driver_log"], phase["target"], jobs)
                require_files(*files)
            # Only a caller-verified resumed attempt may contain preexisting files.
            phase["status"] = "REUSED" if before is not None and before == checkpoint_signature(files) else "COMPLETED"
        except (OSError, RuntimeError, ValueError) as exc:
            phase["status"] = "FAILED"
            phase["reason"] = str(exc)
            raise
        finally:
            phase["elapsed_seconds"] = time.monotonic() - started


@dataclass(frozen=True)
class ImplRequest(StageRequest):
    """Select one impl lifecycle action for a single RTL interface."""


@dataclass(frozen=True)
class ImplResult(StageResult):
    """Report impl acceptance, technical outcome and recorded artifacts."""


class ImplTask(ASICStage[ImplResult]):
    """Consume the canonical synthesis netlist, never silently resynthesize RTL."""

    result_type = ImplResult

    def __init__(self, request: ImplRequest):
        """Bind the selected physical implementation interface."""
        super().__init__(request, "impl")

    def defaults(self) -> dict:
        """Scaffold the existing ORFS physical controls."""
        return {**DEFAULT_PHYSICAL, "jobs": worker_count()}

    def configuration(self) -> dict:
        """Check physical geometry and execution controls before acceptance."""
        data = self.store.read_json(self.settings)
        if set(data) == set(LEGACY_PHYSICAL):
            data = {**DEFAULT_PHYSICAL, **data, "place_density_lb_addon": 0.20, "cts_cluster_size": 8}
        if set(data) != set(DEFAULT_PHYSICAL):
            raise ValueError("unsupported implementation settings; use the setup scaffold")
        for key, limit in (("place_density_lb_addon", 0.99), ("routing_layer_adjustment", 0.95)):
            if data[key] is not None:
                number(data[key], key, 0, limit)
        for key, lower, upper in (("routing_iterations", 1, 1000), ("cts_cluster_size", 1, 1024),
                                  ("global_padding", 0, 32), ("detail_padding", 0, 32)):
            value = data[key]
            if value is None and key in ("routing_iterations", "cts_cluster_size"):
                continue
            if type(value) is not int:
                raise ValueError(f"{key} must be an integer")
            number(value, key, lower, upper)
        number(data["setup_slack_margin"], "setup_slack_margin")
        number(data["core_utilization"], "core_utilization", 1, 99)
        number(data["place_density"], "place_density", 0.01, 1)
        number(data["hold_slack_margin"], "hold_slack_margin")
        for key in ("slew_margin", "cap_margin"):
            number(data[key], key, 0, 100)
        if type(data["jobs"]) is not int:
            raise ValueError("jobs must be an integer")
        number(data["jobs"], "jobs", 1, 128)
        return data

    def inspect(self, status: str | None = None) -> ImplResult:
        """Project checkpoint metrics from the sealed Result without rerunning tools."""
        result = super().inspect(status)
        qor = result.details.get("qor_metrics", {})
        if qor and "intermediate" not in qor:
            qor = {**qor, "intermediate": intermediate_qor(qor.get("checkpoints", {}),
                                                           result.details.get("phases", []))}
            return replace(result, details={**result.details, "qor_metrics": qor})
        return result

    def produce(self) -> ImplResult:
        """Run native physical targets, preserving compatible completed checkpoints."""
        cfg = self.configuration()
        itf = self.request.interface
        syn, inputs = self.require_stage(f"syn/{itf}")
        tech = accepted_technology(self.store)
        _, sdc, rtl_inputs, rtl_external = self.rtl_inputs()
        inputs.update(rtl_inputs)
        inputs.update(self.evidence_inputs(self.stage, "ACCEPTED"))
        inputs.update(self.evidence_inputs("pdk", "ACCEPTED"))
        netlist = self.root / syn["artifacts"]["netlist"]
        external = {**syn["external"], **external_hashes((*tech.files(), *rtl_external,
            *self.tools("make", "yosys", "openroad", "klayout"), Path(__file__),
            Path(__file__).parents[1] / "core/asic.py",
            Path(__file__).with_name("orfs.py"), Path(__file__).with_name("qor.py"),
            self.project / "src/flexsoc/executors/resources.py",
            *sorted((self.project / "src/flexsoc/templates/impl/orfs").glob("*.j2"))))}
        before = self.store.fingerprint(inputs)
        previous = self.inspect()
        if self.request.reuse and previous.status == "GENERATED" and previous.freshness == "CLEAN" and previous.details.get("external") == external and self.store.inspect_one(f"{self.stage}/execution").inputs == before:
            return previous
        work = self.attempt(inputs, external, resume=True)
        # Never resume a checkpoint that was edited after the previous measured attempt.
        previous_entry = self.store.inspect_one(f"{self.stage}/execution")
        if any(work.iterdir()):
            if previous.details.get("attempt") != str(work.relative_to(self.root)):
                raise ValueError(f"unrecorded ORFS work directory; inspect and move it aside explicitly: {work}")
            if previous_entry.integrity != "VERIFIED" or any(
                    name in previous_entry.outputs for name in previous_entry.changes):
                raise ValueError(f"ORFS checkpoint outputs were changed; inspect {work}")
        status, reason = "GENERATED", ""
        final = work / "results" / tech.platform / self.top / "base"
        artifacts = {kind: final / f"6_final.{suffix}" for kind, suffix in
                     (("netlist", "v"), ("sdc", "sdc"), ("spef", "spef"), ("odb", "odb"), ("gds", "gds"))}
        phases = physical_phases(tech.platform, self.top)
        jobs = limit_workers(cfg["jobs"])
        try:
            config = physical_config(tech, self.top, netlist, sdc, work / "config.mk", cfg)
            run_physical(tech, config, work, jobs, phases)
            require_files(*artifacts.values())
            canonical = work / f"{self.top}.v"
            shutil.copyfile(artifacts["netlist"], canonical)
            artifacts["netlist"] = canonical
        except (OSError, RuntimeError, ValueError) as exc:
            status, reason = "FAIL", str(exc)
        qor = {**physical_qor(work / "logs" / tech.platform / self.top / "base"),
               "routing": routing_diagnostics(work / "logs" / tech.platform / self.top / "base/5_1_grt.log"),
               "physical_settings": cfg, "native_jobs": jobs,
               "top": self.top, "pdk": tech.name, "stage": "post_impl"}
        qor["intermediate"] = intermediate_qor(qor["checkpoints"], phases)
        # A generated layout must not conceal a known native routing violation.
        if status == "GENERATED":
            overflow = qor["routing"].get("total", {}).get("overflow")
            drc = qor["metrics"].get("route_drc_errors")
            if (overflow is not None and overflow > 0) or (drc is not None and drc > 0):
                status, reason = "FAIL", f"Native routing violations: overflow={overflow}, DRC errors={drc}"
        write_json(work / "qor.json", qor)
        artifacts["qor"] = work / "qor.json"
        # The native checkpoints are evidence even on a failed physical attempt.
        outputs = tuple(p for folder in (work / "results", work / "reports", work / "logs")
                        for p in sorted(folder.rglob("*")) if p.is_file() and not p.is_symlink())
        outputs += tuple(p for p in (work / "config.mk", work / "pre_global_route.tcl", work / "orfs.log", work / f"{self.top}.v", work / "qor.json") if p.is_file())
        self.record(inputs, before, external, {"status": status, "reason": reason,
            "attempt": str(work.relative_to(self.root)), "qor_metrics": qor, "phases": phases, "artifacts": {
                kind: str(path.relative_to(self.root)) for kind, path in artifacts.items()} if status == "GENERATED" else {}}, outputs)
        return self.inspect()
