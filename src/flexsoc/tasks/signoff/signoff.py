"""Shared post-synthesis and post-implementation signoff lifecycle."""
from pathlib import Path
import re
from dataclasses import replace

from flexsoc.tasks.dv.rtl.functional.scenario import load_scenario
from flexsoc.tasks.signoff.eqy import run_eqy
from flexsoc.tasks.signoff.gls import run_gls
from flexsoc.tasks.signoff.power import run_power
from flexsoc.tasks.signoff.sta import context, run_timing
from flexsoc.tasks.syn.common import (ASICRequest, ASICResult, ASICStage, current_external,
    external_hashes, number)
from flexsoc.tasks.core.pdk.views import accepted_technology

ANALYSES = ("sta", "power_estimate", "gls", "power_analysis", "fusion", "eqy")


class SignoffTask(ASICStage):
    """Select a native analysis context without duplicating engineering engines."""

    def __init__(self, request: ASICRequest):
        """Bind the explicit implementation abstraction and analysis selection."""
        if request.stage not in ("post_syn", "post_impl") or request.analysis not in ("all", *ANALYSES):
            raise ValueError("invalid signoff stage or analysis")
        super().__init__(request, f"signoff/{request.stage}")

    def defaults(self) -> dict:
        """Scaffold only workload and analysis controls; PDK owns the corners."""
        return {"test": "smoke", "seed": 1, "proof_depth": 5, "activity": 0.1, "duty": 0.5}

    def configuration(self) -> dict:
        """Validate settings without running a native producer."""
        cfg = self.store.read_json(self.settings)
        if set(cfg) != set(self.defaults()):
            raise ValueError("invalid signoff settings; move corner selection to pdk/settings.json (see PDK guide)")
        if not isinstance(cfg["test"], str) or not re.fullmatch(r"[A-Za-z_]\w*", cfg["test"]):
            raise ValueError("select an authored Scenario name")
        for key in ("seed", "proof_depth"):
            if type(cfg[key]) is not int:
                raise ValueError(f"{key} must be an integer")
            number(cfg[key], key, 1)
        number(cfg["activity"], "activity", 0, 1)
        number(cfg["duty"], "duty", 0, 1)
        return cfg

    def inspect(self, status: str | None = None) -> ASICResult:
        """Read each sealed analysis independently, without re-running it."""
        base = super().inspect(status)
        names = ANALYSES if self.request.analysis == "all" else (self.request.analysis,)
        details = {}
        for name in names:
            entry = self.store.inspect_one(f"{self.stage}/execution/{name}")
            data = self.read_execution(entry)
            fresh = entry.freshness if not data or (current_external(data.get("external", {})) and self.current_rtl() and self.current_technology(data.get("external", {}))) else "STALE"
            details[name] = {**data, "status": data.get("status", "NOT_RUN"), "freshness": fresh,
                             "integrity": entry.integrity}
        states = [item["status"] for item in details.values()]
        clean = all(item["freshness"] == "CLEAN" and item["integrity"] == "VERIFIED" for item in details.values())
        outcome = "FAIL" if any(s in ("FAIL", "BLOCKED") for s in states) else "NOT_RUN" if all(s == "NOT_RUN" for s in states) else (
            "COMPLETE" if clean and all(s in ("PASS", "GENERATED", "REVIEW") for s in states) else "PARTIAL")
        return replace(base, status=status or outcome, details=details,
                       freshness="CLEAN" if clean else "STALE" if any(d["freshness"] == "STALE" for d in details.values()) else "UNKNOWN",
                       integrity="CORRUPT" if any(d["integrity"] == "CORRUPT" for d in details.values()) else
                       "VERIFIED" if all(d["integrity"] == "VERIFIED" for d in details.values()) else "MISSING")

    def produce(self) -> ASICResult:
        """Run the selected analyses in dependency order, preserving successful results."""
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
        names = ANALYSES if self.request.analysis == "all" else (self.request.analysis,)
        for name in names:
            self.analyze(name, cfg, tech, artifacts, syn, flist, dict(inputs), dict(external))
        return self.inspect()

    def analyze(self, name, cfg, tech, artifacts, syn, flist, inputs, external) -> None:
        """Prepare exact dependencies and record one real native analysis attempt."""
        itf, stage = self.request.interface, self.request.stage
        parameters = syn["parameters"]
        producer = {"eqy": "eqy", "gls": "gls", "sta": "sta"}.get(name, "power")
        template_root = self.project / "src/flexsoc/templates/signoff"
        if name == "eqy":
            template_names = ("eqy/eqy.eqy.j2", "eqy/cells.ys.j2")
        elif name == "gls":
            template_names = ("gls/cell_models.ys.j2",)
        else:
            template_names = tuple("opensta/" + item + ".tcl.j2" for item in
                ("header", "common", "sta_routed", name, *(
                    ("sdf",) if name == "sta" else ("activity",) if name != "power_estimate" else ())))
        external.update(external_hashes((Path(__file__).with_name(f"{producer}.py"),
            *(template_root / path for path in template_names))))
        if producer == "power":
            external.update(external_hashes((Path(__file__).with_name("sta.py"),)))
        if name == "fusion":
            external.update(external_hashes((Path(__file__).with_name("fusion.py"),)))
        wave = {}
        status = "FAIL"
        try:
            tools = ("eqy", "yosys", "sby", "bitwuzla") if name == "eqy" else (
                ("make", "verilator", "cocotb-config", "yosys") if name == "gls" else ("sta",))
            external.update(external_hashes(self.tools(*tools)))
            target = self.root / f"dv/rtl/functional/interfaces/{itf}/tb/cocotb"
            scenarios = self.root / "dv/rtl/functional/scenarios"
            regmap = self.root / f"design/rtl/csr/py/{self.top}_regmap.py"
            if name == "gls":
                for key in ("dv/rtl/functional", f"dv/rtl/functional/scenario/{cfg['test']}", f"dv/rtl/tb/{itf}/cocotb"):
                    inputs.update(self.evidence_inputs(key, "ACCEPTED"))
                if regmap.is_file():
                    inputs.update(self.evidence_inputs("design/rtl/csr/py", "RECORDED"))
                scenario = load_scenario(scenarios, cfg["test"], seed=cfg["seed"])
                if scenario.rtl_parameters != parameters:
                    raise ValueError("GLS Scenario parameters differ from the synthesized specialization")
                external.update(external_hashes((self.project / "src/flexsoc/tasks/dv/rtl/functional").glob("*.py")))
            if name in ("power_analysis", "fusion"):
                status = "BLOCKED"
                key = f"{self.stage}/execution/gls"
                wave = self.read_execution(self.store.inspect_one(key))
                if wave.get("status") != "PASS" or not current_external(wave.get("external", {})):
                    raise ValueError("current passing gate-level workload is required for activity analysis")
                inputs.update(self.evidence_inputs(key, "RECORDED"))
                external.update(wave["external"])
                status = "FAIL"
        except (OSError, RuntimeError, ValueError) as exc:
            before = self.store.fingerprint(inputs)
            self.record(inputs, before, external, {"status": status, "reason": str(exc)}, (), analysis=name)
            return
        before = self.store.fingerprint(inputs)
        previous = self.store.inspect_one(f"{self.stage}/execution/{name}")
        data = self.read_execution(previous)
        if (previous.freshness == "CLEAN" and previous.integrity == "VERIFIED" and previous.inputs == before
                and data.get("external") == external and data.get("status") in ("PASS", "GENERATED", "REVIEW")):
            return
        work = self.attempt(inputs, external)
        try:
            if name == "eqy":
                listing = work / "rtl.f"
                listing.write_text("\n".join(flist.inspect().native_lines) + "\n", encoding="utf-8")
                data = run_eqy(work, self.top, stage, listing, self.root / syn["artifacts"]["netlist"],
                    artifacts["netlist"], tech, parameters, len(self.config.read()["clock_domains"]) > 1, cfg["proof_depth"])
            elif name == "gls":
                data = run_gls(work, self.top, target, scenarios, regmap, flist.inspect().native_lines,
                    self.root / f"design/rtl/interfaces/{itf}/{self.top}.sv", artifacts["netlist"],
                    tech, cfg["test"], cfg["seed"], parameters)
            else:
                def values(folder: Path, mode: str) -> dict:
                    """Select the same physical context for timing and workload analysis."""
                    corner = tech.setup_corner if mode == "setup" else tech.hold_corner
                    return context(folder, self.top, stage, tech.corners[corner], artifacts["netlist"],
                                   artifacts["sdc"], artifacts.get("spef"), corner, mode)
                if name == "sta":
                    modes = {mode: run_timing(work / mode, values(work / mode, mode)) for mode in ("setup", "hold")}
                    data = {"status": "FAIL" if any(m["status"] == "FAIL" for m in modes.values()) else
                            "REVIEW" if any(m["status"] == "REVIEW" for m in modes.values()) else "PASS", "modes": modes}
                else:
                    ctx = values(work, "setup")
                    if wave:
                        ctx.update(activity_file=wave["wave"], activity_scope=wave["scope"],
                                   gls_report=wave["report"], workload=cfg["test"])
                    data = run_power(work, ctx, name, cfg)
        except (OSError, RuntimeError, ValueError) as exc:
            data = {"status": "FAIL", "reason": str(exc)}
        outputs = tuple(p for p in work.rglob("*") if p.is_file() and not p.is_symlink()
                        and "build" not in p.relative_to(work).parts and
                        (p.suffix in {".log", ".rpt", ".tcl", ".ys", ".eqy", ".json", ".jsonl", ".xml", ".vcd", ".sdf", ".sv", ".v", ".f"} or p.name in {"PASS", "FAIL", "UNKNOWN", "ERROR", "TIMEOUT", "status", "logfile.txt", "partition.list"}))
        self.record(inputs, before, external, {**data, "attempt": str(work.relative_to(self.root))}, outputs, analysis=name)
