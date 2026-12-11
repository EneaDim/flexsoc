"""ASIC logic synthesis and pre-placement electrical repair."""
from __future__ import annotations

import os
import re
from pathlib import Path

from flexsoc.tasks.impl.orfs import DEFAULT_PHYSICAL, execute_orfs, physical_config
from flexsoc.tasks.syn.algorithms import SYNTHESIS_PROFILES, SynthesisAlgorithms
from flexsoc.tasks.syn.common import (ASICRequest, ASICResult, ASICStage, external_hashes,
    native, number, require_files, write_json)
from flexsoc.tasks.core.pdk.views import accepted_technology
from flexsoc.templates.engine import templates


class SynTask(ASICStage):
    """Generate and record the canonical mapped and electrically repaired netlist."""

    def __init__(self, request: ASICRequest):
        """Bind the selected synthesis interface."""
        super().__init__(request, "syn")

    def defaults(self) -> dict:
        """Scaffold only stage-owned optimization controls and specialization."""
        return {"profile": "delay1", "repair_jobs": 2, "parameters": {}}

    def configuration(self) -> dict:
        """Check mapping options and native script tokens."""
        data = self.store.read_json(self.settings)
        if set(data) != set(self.defaults()):
            raise ValueError("unsupported synthesis settings; move technology selection to pdk/settings.json (see PDK guide)")
        if data["profile"] not in SYNTHESIS_PROFILES:
            raise ValueError("unknown ABC optimization profile")
        if not isinstance(data["parameters"], dict) or any(
                not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) or type(value) is not int
                for key, value in data["parameters"].items()):
            raise ValueError("parameters must map public integer parameter names to integer values")
        if type(data["repair_jobs"]) is not int:
            raise ValueError("repair_jobs must be an integer")
        number(data["repair_jobs"], "repair_jobs", 1, 128)
        return data

    def produce(self) -> ASICResult:
        """Run the original synthesis prepass, ABC mapping and OpenROAD repair in order."""
        cfg = self.configuration()
        tech = accepted_technology(self.store)
        flist, sdc, inputs, rtl_external = self.rtl_inputs()
        inputs.update(self.evidence_inputs(self.stage, "ACCEPTED"))
        inputs.update(self.evidence_inputs("pdk", "ACCEPTED"))
        yosys, openroad, make = self.tools("yosys", "openroad", "make")
        external = external_hashes((*tech.files(), *rtl_external, yosys, openroad, make,
                                    *Path(__file__).parent.glob("*.py"),
                                    *Path(__file__).parents[1].joinpath("core/pdk").glob("*.py"),
                                    Path(__file__).parents[1] / "impl/orfs.py",
                                    self.project / "src/flexsoc/templates/impl/orfs/config.mk.j2",
                                    *sorted((self.project / "src/flexsoc/templates/syn").rglob("*.j2"))))
        before = self.store.fingerprint(inputs)
        previous = self.inspect()
        if previous.status == "GENERATED" and previous.freshness == "CLEAN" and previous.details.get("external") == external and self.store.inspect_one(f"{self.stage}/execution").inputs == before:
            return previous
        work = self.attempt(inputs, external)
        pre, preserved = work / "pre.json", work / "preserved.json"
        raw, mapped, mapped_json = (work / name for name in ("raw.v", "mapped.v", "mapped.json"))
        status, reason = "GENERATED", ""
        outputs: tuple[Path, ...] = ()
        try:
            # Preserve explicit clock gate intent using Liberty metadata, not hardcoded cell names.
            use_gate = any(re.search(r"\bfx_prim_clk_gate\b", p.read_text(encoding="utf-8", errors="replace"))
                           for p in flist.inspect().sources if p.name != "fx_prim_clk_gate.sv")
            gate_map = work / "clock_gate_map.v" if use_gate else None
            if gate_map:
                gate_map.write_text(SynthesisAlgorithms.render_clock_gate_techmap(
                    SynthesisAlgorithms.select_clock_gate_cell(tech.liberty)), encoding="utf-8")
            # Persist the actual verified source closure as consumed by Yosys/Slang.
            listing = work / "rtl.f"
            listing.write_text("\n".join(flist.inspect().native_lines) + "\n", encoding="utf-8")
            script = work / "pre.ys"
            text = templates.render("syn/yosys/presynth_slang.ys.j2", liberty=tech.liberty,
                ips=self.project / "hw/ips", clock_gate_map=gate_map or "",
                filelists=(listing,), top=self.top, output=pre, parameters=cfg["parameters"])
            script.write_text(text, encoding="utf-8")
            native([yosys, "-s", script], work, work / "pre.log")
            require_files(pre)
            cells = SynthesisAlgorithms.apply_reset_distribution_preservation(pre, preserved, self.top)
            classification = "structural_reset_distribution"
            if not cells:
                cells = SynthesisAlgorithms.apply_async_sequential_preservation(pre, preserved, self.top)
                classification = "async_sequential_fallback"
            write_json(work / "reset_preservation.json", {"classification": classification, "cells": list(cells)})
            # Derive the ABC clock target from the fastest authored clock; constraints remain in SDC.
            config = self.config.read()
            period = min(number(d.get("period_ns", config.get("sdc_defaults", {}).get("clock_period_ns", 10.0)),
                                "clock period", 1e-12) for d in config["clock_domains"])
            abc_script, constraints = work / "profile.abc", work / "abc.constr"
            abc_script.write_text(SynthesisAlgorithms.abc_script(cfg["profile"], period), encoding="utf-8")
            load = config.get("sdc_defaults", {}).get("output_load", 0.1)
            constraints.write_text(SynthesisAlgorithms.render_abc_constraints(tech.spec.driving_cell,
                SynthesisAlgorithms._abc_load_ff(tech.liberty, load)), encoding="utf-8")
            tie = ("hilomap -singleton -hicell " + " ".join(tech.spec.tie_hi) + " -locell " + " ".join(tech.spec.tie_lo)) if tech.spec.tie_hi else ""
            buffer = "insbuf -buf " + " ".join(tech.spec.min_buffer) if tech.spec.min_buffer else ""
            script = work / "synth.ys"
            script.write_text(templates.render("syn/yosys/synth_asic.ys.j2", top=self.top,
                liberty=tech.liberty, preserved_json=preserved, plot="", generic_il=work / "generic.il",
                dffmap_il=work / "dffmap.il", abc_il=work / "abc.il", clean_il=work / "clean.il",
                abc_command=f"abc -keepff -liberty {tech.liberty} -script {abc_script} -constr {constraints}",
                hilomap=tie, insbuf=buffer, raw_v=raw, raw_json=work / "raw.json"), encoding="utf-8")
            native([yosys, "-s", script], work, work / "synth.log")
            require_files(raw, work / "raw.json")
            # ORFS imports the existing mapped netlist; only floorplan context is required for repair.
            repair = work / "repair_work"
            repair.mkdir()
            physical = physical_config(tech, self.top, raw, sdc, repair / "config.mk", DEFAULT_PHYSICAL)
            execute_orfs(tech, physical, repair, work / "floorplan.log", "2_1_floorplan", cfg["repair_jobs"])
            odb = repair / "results" / tech.platform / self.top / "base/2_1_floorplan.odb"
            require_files(odb)
            script = work / "repair.tcl"
            script.write_text(templates.render("syn/openroad/repair.tcl.j2", slew_margin=10, cap_margin=10), encoding="utf-8")
            native([openroad, "-exit", script], work, work / "repair.log", env={**os.environ,
                "FLEXSOC_REPAIR_LIBERTY": str(tech.repair_liberty), "FLEXSOC_REPAIR_ODB": str(odb),
                "FLEXSOC_REPAIR_SDC": str(sdc), "FLEXSOC_REPAIR_OUT": str(mapped)})
            require_files(mapped)
            script = work / "mapped_json.ys"
            script.write_text(templates.render("syn/yosys/repair_json.ys.j2", liberty=tech.liberty,
                top=self.top, netlist=mapped, json=mapped_json), encoding="utf-8")
            native([yosys, "-s", script], work, work / "mapped_json.log")
            require_files(mapped_json)
            if self.top not in self.store.read_json(mapped_json).get("modules", {}):
                raise ValueError("mapped JSON is missing the selected top")
            outputs = (mapped, mapped_json, raw, pre, work / "reset_preservation.json", work / "raw.json")
        except (OSError, ValueError, RuntimeError) as exc:
            status, reason = "FAIL", str(exc)
        logs = tuple(work.glob("*.log"))
        outputs += tuple(p for p in (work / "generic.il", work / "dffmap.il", work / "abc.il", work / "clean.il", work / "preserved.json", work / "clock_gate_map.v") if p.is_file())
        scripts = tuple(p for p in work.iterdir() if p.is_file() and p.suffix in {".ys", ".tcl", ".abc", ".constr", ".f"})
        artifacts = {"netlist": str(mapped.relative_to(self.root)), "json": str(mapped_json.relative_to(self.root)),
                     "sdc": str(sdc.relative_to(self.root)), "gold": str(pre.relative_to(self.root))} if status == "GENERATED" else {}
        self.record(inputs, before, external, {"status": status, "reason": reason,
            "attempt": str(work.relative_to(self.root)), "parameters": cfg["parameters"], "artifacts": artifacts}, (*outputs, *logs, *scripts))
        return self.inspect()
