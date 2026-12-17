"""Shared signoff lifecycle and native analysis provenance."""
from dataclasses import dataclass
from pathlib import Path
import re
from typing import TypeVar

from flexsoc.tasks.core.asic import (StageRequest, StageResult, ASICStage, external_hashes,
    write_json)
from flexsoc.tasks.core.pdk.views import accepted_technology

ANALYSES = ("sta", "power_estimate", "gls", "power_analysis", "fusion", "eqy")


@dataclass(frozen=True)
class AnalysisRequest(StageRequest):
    """Select the source abstraction and workload for one signoff analysis."""

    stage: str = "post_syn"
    test: str = "smoke"


AnalysisResultT = TypeVar("AnalysisResultT", bound=StageResult)


class AnalysisTask(ASICStage[AnalysisResultT]):
    """Execute one explicitly selected signoff producer and seal its own result."""

    analysis: str
    native_tools: tuple[str, ...]
    template_names: tuple[str, ...]
    source_names: tuple[str, ...]
    workload: bool = False
    blocked_on_inputs: bool = False

    def __init__(self, request: AnalysisRequest):
        """Bind the selected source abstraction and independent analysis path."""
        if request.stage not in ("post_syn", "post_impl"):
            raise ValueError("invalid signoff stage")
        if not re.fullmatch(r"[A-Za-z_]\w*", request.test):
            raise ValueError("select an authored Scenario name")
        if request.interface == "direct" and self.analysis not in ("sta", "power_estimate", "gls", "power_analysis"):
            raise ValueError("analysis not supported for direct modules")
        self.base_stage = f"signoff/{request.stage}/{request.interface}"
        super().__init__(request, f"signoff/{request.stage}")
        self.stage = f"{self.base_stage}/{self.analysis}"
        if self.workload:
            self.stage += f"/{request.test}"
        self.folder = self.root / self.stage
        self.settings = self.store.checked_file(f"{self.stage}/settings.json")

    def configuration(self) -> dict:
        """Read and validate the selected analysis settings before any native work."""
        cfg = self.store.read_json(self.settings)
        if set(cfg) != set(self.defaults()):
            raise ValueError(f"invalid {self.analysis} settings; use the stage setup scaffold")
        return {**cfg, "test": self.request.test}

    def produce(self) -> AnalysisResultT:
        """Run one analysis against the explicit accepted source abstraction."""
        cfg = self.configuration()
        itf, stage = self.request.interface, self.request.stage
        syn, inputs = self.require_stage(f"syn/{itf}")
        tech = accepted_technology(self.store)
        source = syn
        if stage == "post_impl":
            source, upstream = self.require_stage(f"impl/{itf}")
            inputs.update(upstream)
        flist, _, rtl, rtl_external = self.rtl_inputs()
        inputs.update(rtl)
        inputs.update(self.evidence_inputs(self.stage, "ACCEPTED"))
        inputs.update(self.evidence_inputs("pdk", "ACCEPTED"))
        artifacts = {key: self.root / value for key, value in source["artifacts"].items()}
        external = {**syn["external"], **source["external"], **external_hashes((
            *tech.files(), *rtl_external, Path(__file__)))}
        self.analyze(cfg, tech, artifacts, syn, flist, inputs, external)
        return self.inspect()

    def prepare(self, cfg, tech, artifacts, syn, inputs, external) -> dict:
        """Return any additional consumed evidence for this analysis."""
        return {}

    def execute_analysis(self, work, cfg, tech, artifacts, syn, flist, prepared) -> dict:
        """Execute the concrete analysis; no other public Task may be invoked."""
        raise NotImplementedError

    def analyze(self, cfg, tech, artifacts, syn, flist, inputs, external) -> None:
        """Verify native dependencies, reuse only current results and publish evidence."""
        name = self.analysis
        source_root = Path(__file__).parent
        template_root = self.project / "src/flexsoc/templates/signoff"
        external.update(external_hashes((source_root.parent / "core/asic.py",
            *((source_root / path).resolve() for path in self.source_names),
            *((template_root / path).resolve() for path in self.template_names))))
        status = "FAIL"
        try:
            external.update(external_hashes(self.tools(*self.native_tools)))
            status = "BLOCKED" if self.blocked_on_inputs else "FAIL"
            prepared = self.prepare(cfg, tech, artifacts, syn, inputs, external)
        except (OSError, RuntimeError, ValueError) as exc:
            before = self.store.fingerprint(inputs)
            self.record(inputs, before, external, {"status": status, "reason": str(exc)}, ())
            return
        before = self.store.fingerprint(inputs)
        previous = self.store.inspect_one(f"{self.stage}/execution")
        data = self.read_execution(previous)
        if (self.request.reuse and previous.freshness == "CLEAN" and previous.integrity == "VERIFIED" and previous.inputs == before
                and data.get("external") == external and data.get("status") in ("PASS", "GENERATED", "REVIEW")):
            return
        work = self.attempt(inputs, external)
        try:
            data = self.execute_analysis(work, cfg, tech, artifacts, syn, flist, prepared)
        except (OSError, RuntimeError, ValueError) as exc:
            data = {"status": "FAIL", "reason": str(exc)}
        if name != "sta":
            data = {**data, "qor": str(work / "qor.json")}
            write_json(work / "qor.json", data)
        outputs = tuple(p for p in work.rglob("*") if p.is_file() and not p.is_symlink()
                        and "build" not in p.relative_to(work).parts and
                        (name != "eqy" or "strategies" not in p.relative_to(work).parts or p.name in {"status", "logfile.txt", "run.log"}) and
                        (name != "eqy" or "partitions" not in p.relative_to(work).parts) and
                        (p.suffix in {".log", ".rpt", ".tcl", ".ys", ".eqy", ".json", ".jsonl", ".xml", ".vcd", ".sdf", ".sv", ".v", ".f"} or p.name in {"PASS", "FAIL", "UNKNOWN", "ERROR", "TIMEOUT", "status", "logfile.txt", "partition.list"}))
        self.record(inputs, before, external, {**data, "attempt": str(work.relative_to(self.root))}, outputs)
