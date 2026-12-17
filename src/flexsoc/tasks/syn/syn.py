"""ASIC logic synthesis with optional pre-placement electrical repair."""
from __future__ import annotations

import os
import re
from pathlib import Path
from dataclasses import dataclass

from flexsoc.tasks.impl.orfs import LEGACY_PHYSICAL, execute_orfs, physical_config
from flexsoc.executors.resources import worker_count, limit_workers
from flexsoc.tasks.syn.algorithms import SYNTHESIS_PROFILES, SynthesisAlgorithms
from flexsoc.tasks.core.asic import (StageRequest, StageResult, ASICStage, external_hashes,
    native, number, require_files, write_json)
from flexsoc.tasks.core.pdk.views import accepted_technology
from flexsoc.tasks.syn.qor import mapped_qor
from flexsoc.tasks.design.rtl.graph.graph import Graph
from flexsoc.tasks.design.rtl.graph.clock_reset import require_clockless_graph
from flexsoc.templates.engine import templates


def mapping_period(config: dict) -> float:
    """Use physical clock periods or the explicit combinational I/O budget."""
    defaults = config.get("sdc_defaults", {})
    if config.get("clock_domains") == []:
        period = number(defaults.get("clock_period_ns"), "virtual clock period", 1e-12)
        launch = number(defaults.get("input_delay_ns"), "input delay", 0)
        capture = number(defaults.get("output_delay_ns"), "output delay", 0)
        return number(period - launch - capture, "combinational mapping budget", 1e-12)
    return min(number(d.get("period_ns", defaults.get("clock_period_ns", 10.0)),
                      "clock period", 1e-12) for d in config["clock_domains"])


@dataclass(frozen=True)
class SynRequest(StageRequest):
    """Select one syn lifecycle action for a single RTL interface."""


@dataclass(frozen=True)
class SynResult(StageResult):
    """Report syn acceptance, technical outcome and recorded artifacts."""


class SynTask(ASICStage[SynResult]):
    """Generate the canonical mapped netlist using the selected synthesis strategy."""

    result_type = SynResult

    def __init__(self, request: SynRequest):
        """Bind the selected synthesis interface."""
        super().__init__(request, "syn")

    def defaults(self) -> dict:
        """Scaffold only stage-owned optimization controls and specialization."""
        return {"strategy": "logical", "profile": "area3", "repair_jobs": worker_count(), "parameters": {}}

    def configuration(self) -> dict:
        """Check mapping options and native script tokens."""
        data = self.store.read_json(self.settings)
        if set(data) != set(self.defaults()):
            raise ValueError("unsupported synthesis settings; move technology selection to pdk/settings.json (see PDK guide)")
        if data["strategy"] not in ("logical", "electrical"):
            raise ValueError("strategy must be logical or electrical")
        if data["profile"] not in SYNTHESIS_PROFILES:
            raise ValueError("unknown ABC optimization profile")
        if not isinstance(data["parameters"], dict) or any(
                not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) or type(value) is not int
                for key, value in data["parameters"].items()):
            raise ValueError("parameters must map public integer parameter names to integer values")
        if type(data["repair_jobs"]) is not int:
            raise ValueError("repair_jobs must be an integer")
        number(data["repair_jobs"], "repair_jobs", 1, 128)
        if self.request.interface == "direct":
            if data["strategy"] != "logical":
                raise ValueError("direct synthesis supports logical mapping only")
            if data["parameters"]:
                raise ValueError("direct specialization requires matching authored parameter defaults and Graph")
        return data

    def produce(self) -> SynResult:
        """Elaborate and map RTL, optionally repairing the mapped design physically."""
        cfg = self.configuration()
        tech = accepted_technology(self.store)
        flist, sdc, inputs, rtl_external = self.rtl_inputs()
        inputs.update(self.evidence_inputs(self.stage, "ACCEPTED"))
        inputs.update(self.evidence_inputs("pdk", "ACCEPTED"))
        config = self.config.read()
        if self.request.interface == "direct" and config.get("clock_domains") == []:
            graph = Graph(self.root, "direct", self.project)
            result = graph.inspect()
            if result.status != "CLEAN":
                raise ValueError("clockless synthesis requires a current Graph")
            require_clockless_graph(result, config)
            inputs.update(self.evidence_inputs(graph.stage, "RECORDED"))
        period = mapping_period(config)
        yosys, = self.tools("yosys")
        repair_tools = self.tools("openroad", "make") if cfg["strategy"] == "electrical" else ()
        external = external_hashes((*tech.files(), *rtl_external, yosys, *repair_tools,
                                    *Path(__file__).parent.glob("*.py"),
                                    Path(__file__).parents[1] / "core/asic.py",
                                    *Path(__file__).parents[1].joinpath("core/pdk").glob("*.py"),
                                    Path(__file__).parents[1] / "impl/orfs.py",
                                    self.project / "src/flexsoc/executors/resources.py",
                                    self.project / "src/flexsoc/templates/impl/orfs/config.mk.j2",
                                    self.project / "src/flexsoc/templates/common/filelist.f.j2",
                                    *sorted((self.project / "src/flexsoc/templates/syn").rglob("*.j2"))))
        before = self.store.fingerprint(inputs)
        previous = self.inspect()
        if self.request.reuse and previous.status == "GENERATED" and previous.freshness == "CLEAN" and previous.details.get("external") == external and self.store.inspect_one(f"{self.stage}/execution").inputs == before:
            return previous
        work = self.attempt(inputs, external)
        scripts_dir, logs_dir, scratch = (work / name for name in ("scripts", "logs", "work"))
        for folder in (scripts_dir, logs_dir, scratch):
            folder.mkdir()
        pre = work / f"{self.top}_gold.json"
        selection = scripts_dir / "reset_selection.txt"
        selected = scratch / "reset_selected.txt"
        mapped, mapped_json = work / f"{self.top}.v", work / f"{self.top}.json"
        raw, raw_json = (scratch / f"{self.top}_raw.v", scratch / f"{self.top}_raw.json") if cfg["strategy"] == "electrical" else (mapped, mapped_json)
        status, reason = "GENERATED", ""
        outputs: tuple[Path, ...] = ()
        qor = {}
        try:
            # Preserve explicit clock gate intent using Liberty metadata, not hardcoded cell names.
            use_gate = any(re.search(r"\bfx_prim_clk_gate\b", p.read_text(encoding="utf-8", errors="replace"))
                           for p in flist.inspect().sources if p.name != "fx_prim_clk_gate.sv")
            gate_map = scratch / "clock_gate_map.v" if use_gate else None
            if gate_map:
                gate_map.write_text(SynthesisAlgorithms.render_clock_gate_techmap(
                    SynthesisAlgorithms.select_clock_gate_cell(tech.liberty)), encoding="utf-8")
            # Persist the actual verified source closure as consumed by Yosys/Slang.
            listing = scripts_dir / "rtl.f"
            templates.write("common/filelist.f.j2", listing, lines=flist.inspect().native_lines)
            script = scripts_dir / "pre.ys"
            text = templates.render("syn/yosys/presynth_slang.ys.j2", liberty=tech.liberty,
                ips=self.project / "hw/ips", clock_gate_map=gate_map or "",
                filelists=(listing,), top=self.top, output=pre, parameters=cfg["parameters"])
            script.write_text(text, encoding="utf-8")
            native([yosys, "-s", script], work, logs_dir / "pre.log", phase="RTL elaboration")
            require_files(pre)
            design = self.store.read_json(pre)
            cells = SynthesisAlgorithms.reset_distribution_cells(design, self.top)
            classification = "structural_reset_distribution"
            if not cells:
                cells = SynthesisAlgorithms.async_sequential_cells(design, self.top)
                classification = "async_sequential_fallback"
            del design
            expected_selection = SynthesisAlgorithms.preservation_selection(self.top, cells)
            selection.write_text(expected_selection, encoding="utf-8")
            write_json(scratch / "reset_preservation.json", {"classification": classification, "cells": list(cells)})
            # Map against the physical clock or explicit combinational budget; constraints remain in SDC.
            abc_script, constraints = scripts_dir / "profile.abc", scripts_dir / "abc.constr"
            abc_script.write_text(SynthesisAlgorithms.abc_script(cfg["profile"], period), encoding="utf-8")
            load = config.get("sdc_defaults", {}).get("output_load", 0.1)
            constraints.write_text(SynthesisAlgorithms.render_abc_constraints(tech.spec.driving_cell,
                SynthesisAlgorithms._abc_load_ff(tech.liberty, load)), encoding="utf-8")
            script = scripts_dir / "synth.ys"
            script.write_text(templates.render("syn/yosys/synth_asic.ys.j2", top=self.top,
                liberty=tech.liberty, gold_json=pre, plot="",
                selection=selection, selected=selected, selection_count=len(cells),
                abc_script=abc_script, constraints=constraints,
                tie_hi=tech.spec.tie_hi, tie_lo=tech.spec.tie_lo, min_buffer=tech.spec.min_buffer, raw_v=raw, raw_json=raw_json), encoding="utf-8")
            native([yosys, "-s", script], work, logs_dir / "synth.log", phase="Technology mapping")
            if cells:
                SynthesisAlgorithms.verify_preservation_selection(expected_selection, selected)
            require_files(raw, raw_json)
            if cfg["strategy"] == "electrical":
                openroad, _ = repair_tools
                # ORFS imports the existing mapped netlist; only floorplan context is required for repair.
                repair = scratch / "repair"
                repair.mkdir()
                physical = physical_config(tech, self.top, raw, sdc, repair / "config.mk", LEGACY_PHYSICAL)
                execute_orfs(tech, physical, repair, logs_dir / "floorplan.log", "2_1_floorplan", limit_workers(cfg["repair_jobs"]))
                odb = repair / "results" / tech.platform / self.top / "base/2_1_floorplan.odb"
                require_files(odb)
                script = scripts_dir / "repair.tcl"
                script.write_text(templates.render("syn/openroad/repair.tcl.j2", slew_margin=10, cap_margin=10), encoding="utf-8")
                native([openroad, "-exit", script], work, logs_dir / "repair.log", phase="Electrical repair", env={**os.environ,
                    "FLEXSOC_REPAIR_LIBERTY": str(tech.repair_liberty), "FLEXSOC_REPAIR_ODB": str(odb),
                    "FLEXSOC_REPAIR_SDC": str(sdc), "FLEXSOC_REPAIR_OUT": str(mapped)})
                require_files(mapped)
                script = scripts_dir / "mapped_json.ys"
                script.write_text(templates.render("syn/yosys/repair_json.ys.j2", liberty=tech.liberty,
                    top=self.top, netlist=mapped, json=mapped_json), encoding="utf-8")
                native([yosys, "-s", script], work, logs_dir / "mapped_json.log", phase="Netlist structure")
                require_files(mapped_json)
            document = self.store.read_json(mapped_json)
            if self.top not in document.get("modules", {}):
                raise ValueError("mapped JSON is missing the selected top")
            qor = {**mapped_qor(document, self.top, tech.liberty),
                   "top": self.top, "pdk": tech.name, "corner": tech.mapping_corner,
                   "profile": cfg["profile"], "strategy": cfg["strategy"], "stage": "post_syn"}
            write_json(work / "qor.json", qor)
            outputs = (mapped, mapped_json, pre, scratch / "reset_preservation.json", work / "qor.json")
            if cells:
                outputs += (selected,)
        except (OSError, ValueError, RuntimeError) as exc:
            status, reason = "FAIL", str(exc)
        logs = tuple(logs_dir.glob("*.log"))
        scripts = tuple(p for p in scripts_dir.iterdir() if p.is_file())
        if (scratch / "clock_gate_map.v").is_file():
            scripts += (scratch / "clock_gate_map.v",)
        artifacts = {"netlist": str(mapped.relative_to(self.root)), "json": str(mapped_json.relative_to(self.root)),
                     "sdc": str(sdc.relative_to(self.root)), "gold": str(pre.relative_to(self.root)), "qor": str((work / "qor.json").relative_to(self.root))} if status == "GENERATED" else {}
        self.record(inputs, before, external, {"status": status, "reason": reason,
            "attempt": str(work.relative_to(self.root)), "parameters": cfg["parameters"], "artifacts": artifacts, "qor_metrics": qor}, (*outputs, *logs, *scripts))
        return self.inspect()
