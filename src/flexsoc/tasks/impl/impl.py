"""Physical-only OpenROAD-flow-scripts implementation and resumable checkpoints."""
from __future__ import annotations

from pathlib import Path

from flexsoc.tasks.impl.orfs import DEFAULT_PHYSICAL, execute_orfs, physical_config
from flexsoc.tasks.syn.common import (ASICRequest, ASICResult, ASICStage, external_hashes,
    number, require_files)
from flexsoc.tasks.core.pdk.views import accepted_technology


class ImplTask(ASICStage):
    """Consume the canonical synthesis netlist, never silently resynthesize RTL."""

    def __init__(self, request: ASICRequest):
        """Bind the selected physical implementation interface."""
        super().__init__(request, "impl")

    def defaults(self) -> dict:
        """Scaffold the existing ORFS physical controls."""
        return DEFAULT_PHYSICAL.copy()

    def configuration(self) -> dict:
        """Check physical geometry and execution controls before acceptance."""
        data = self.store.read_json(self.settings)
        if set(data) != set(DEFAULT_PHYSICAL):
            raise ValueError("unsupported implementation settings; use the setup scaffold")
        number(data["core_utilization"], "core_utilization", 1, 99)
        number(data["place_density"], "place_density", 0.01, 1)
        number(data["hold_slack_margin"], "hold_slack_margin")
        for key in ("slew_margin", "cap_margin"):
            number(data[key], key, 0, 100)
        if type(data["jobs"]) is not int:
            raise ValueError("jobs must be an integer")
        number(data["jobs"], "jobs", 1, 128)
        return data

    def produce(self) -> ASICResult:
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
            Path(__file__).with_name("orfs.py"), self.project / "src/flexsoc/templates/impl/orfs/config.mk.j2"))}
        before = self.store.fingerprint(inputs)
        previous = self.inspect()
        if previous.status == "GENERATED" and previous.freshness == "CLEAN" and previous.details.get("external") == external and self.store.inspect_one(f"{self.stage}/execution").inputs == before:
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
        try:
            config = physical_config(tech, self.top, netlist, sdc, work / "config.mk", cfg)
            execute_orfs(tech, config, work, work / "orfs.log", "finish", cfg["jobs"])
            require_files(*artifacts.values())
        except (OSError, RuntimeError, ValueError) as exc:
            status, reason = "FAIL", str(exc)
        # The native checkpoints are evidence even on a failed physical attempt.
        outputs = tuple(p for folder in (work / "results", work / "reports", work / "logs")
                        for p in sorted(folder.rglob("*")) if p.is_file() and not p.is_symlink())
        outputs += tuple(p for p in (work / "config.mk", work / "orfs.log") if p.is_file())
        self.record(inputs, before, external, {"status": status, "reason": reason,
            "attempt": str(work.relative_to(self.root)), "artifacts": {
                kind: str(path.relative_to(self.root)) for kind, path in artifacts.items()} if status == "GENERATED" else {}}, outputs)
        return self.inspect()
