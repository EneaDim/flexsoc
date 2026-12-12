"""Execute a native zero-delay gate workload using the accepted RTL DV harness."""
from dataclasses import dataclass
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from flexsoc.executors.resources import worker_count
from flexsoc.tasks.core.asic import StageResult, external_hashes, native, require_files
from flexsoc.tasks.core.pdk.views import Technology, executable
from flexsoc.tasks.dv import vectors
from flexsoc.tasks.dv.rtl.functional.scenario import load_scenario
from flexsoc.tasks.dv.rtl.functional.simulator import Simulator
from flexsoc.tasks.signoff.common import AnalysisRequest, AnalysisTask
from flexsoc.templates.engine import templates


BUILD_PROFILES = {"fast_build": "-O0", "balanced": "-O1", "fast_sim": "-O2"}


@dataclass(frozen=True)
class GlsRequest(AnalysisRequest):
    """Select a gls action on the requested netlist context."""


@dataclass(frozen=True)
class GlsResult(StageResult):
    """Report gls outcome, artifacts and evidence."""


def specialize_wrapper(text: str, top: str) -> str:
    """Remove only the DUT parameter overrides; retain wrapper types and parameters."""
    pattern = rf"\b{re.escape(top)}\s*#\s*\(\s*(?:\.[A-Za-z_]\w*\s*\([^()]*\)\s*,?\s*)+\)\s*u_dut\s*\("
    text, count = re.subn(pattern, f"{top} u_dut (", text)
    if count > 1 or len(re.findall(rf"\b{re.escape(top)}\s+u_dut\s*\(", text)) != 1:
        raise ValueError("unsupported authored DUT instantiation in the accepted wrapper")
    return text


def vcd_scope(path: Path, top: str) -> str:
    """Resolve the actual unique DUT hierarchy from a nonempty native VCD trace."""
    stack, matches = [], []
    ended, timed = False, False
    with path.open(encoding="utf-8", errors="strict") as stream:
        for line in stream:
            tokens = line.strip().split()
            if not tokens:
                continue
            if tokens[0] == "$scope" and len(tokens) >= 4:
                stack.append(tokens[2])
                if stack[-2:] == [top + "_tb", "u_dut"]:
                    matches.append("/".join(stack))
            elif tokens[0] == "$upscope":
                if not stack:
                    raise ValueError("invalid VCD hierarchy")
                stack.pop()
            elif tokens[0] == "$enddefinitions":
                ended = True
            elif ended and tokens[0].startswith("#") and tokens[0][1:].isdigit() and int(tokens[0][1:]) > 0:
                timed = True
                break
    if not ended or not timed or len(matches) != 1:
        raise ValueError("VCD lacks a unique timed DUT scope")
    return matches[0]


def vcd_window(path: Path) -> dict:
    """Measure the recorded VCD time window with bounded memory, not simulator wall time."""
    units = {"s": 1.0, "ms": 1e-3, "us": 1e-6, "ns": 1e-9, "ps": 1e-12, "fs": 1e-15}
    timescale, declaration, ended = None, None, False
    first, last = None, None
    with path.open(encoding="utf-8", errors="strict") as stream:
        for line in stream:
            token = line.strip()
            if not ended:
                if token.startswith("$timescale"):
                    declaration = token.removeprefix("$timescale")
                elif declaration is not None:
                    declaration += " " + token
                if declaration is not None and "$end" in declaration:
                    match = re.fullmatch(r"\s*(1|10|100)\s*(s|ms|us|ns|ps|fs)\s*\$end\s*", declaration)
                    if not match or timescale is not None:
                        raise ValueError("invalid VCD timescale")
                    timescale = int(match[1]) * units[match[2]]
                    declaration = None
                if token.startswith("$enddefinitions"):
                    ended = True
            elif token.startswith("#"):
                if not token[1:].isdigit():
                    raise ValueError("invalid VCD timestamp")
                tick = int(token[1:])
                if last is not None and tick < last:
                    raise ValueError("nonmonotonic VCD timestamp")
                first = tick if first is None else first
                last = tick
    if timescale is None or first is None or last is None or last <= first:
        raise ValueError("VCD lacks a positive trace window")
    return {"timescale_s": timescale, "first_tick": first, "last_tick": last,
            "duration_s": (last - first) * timescale}


def run_gls(work: Path, top: str, target: Path, scenarios: Path, regmap: Path,
            native_lines: tuple[str, ...], rtl_top: Path, gate: Path, technology: Technology,
            test: str, seed: int, parameters: dict, *, build_profile: str = "balanced") -> dict:
    """Compile the mapped DUT with real cell functions and run an existing Scenario."""
    if not isinstance(build_profile, str) or build_profile not in BUILD_PROFILES:
        raise ValueError("build_profile must be fast_build, balanced or fast_sim")
    opt_fast = BUILD_PROFILES[build_profile]
    # The accepted harness owns compile arguments. Older generated Makefiles
    # omit underscore tracing; fail explicitly rather than silently measuring
    # a different gate activity policy. Never overwrite authored TB files.
    if "--trace-underscore" not in (target / "Makefile").read_text(encoding="utf-8"):
        raise ValueError("GLS requires --trace-underscore in the accepted VCD Makefile; refresh and validate TB explicitly")
    models = technology.cell_models
    if not models:
        script = work / "models.ys"
        model = work / "cells.v"
        script.write_text(templates.render("signoff/gls/cell_models.ys.j2",
            liberty=technology.liberty, model=model), encoding="utf-8")
        native([executable("yosys"), "-s", script], work, work / "models.log", phase="Cell models")
        require_files(model)
        models = (model,)
    listing = work / "gate.f"
    if sum(line.strip() == str(rtl_top) for line in native_lines) != 1:
        raise ValueError("verified RTL filelist must contain the selected top exactly once")
    templates.write("common/filelist.f.j2", listing,
                    lines=[*(line for line in native_lines if line.strip() != str(rtl_top)), *map(str, models), str(gate)])
    wrapper = work / (top + "_tb.sv")
    wrapper.write_text(specialize_wrapper((target / wrapper.name).read_text(encoding="utf-8"), top), encoding="utf-8")
    wave, report = work / "wave.vcd", work / "results.xml"
    jobs = worker_count()
    argv = [executable("make"), f"-j{jobs}", "SIM=verilator", f"OPT_FAST={opt_fast}", "OPT_SLOW=-O0", f"TEST_NAME={test}", f"SEED={seed}",
        "WAVES=1", "WAVE_FORMAT=vcd", "HDL_COVERAGE=0", f"FLEXSOC_FILELIST={listing}",
        f"FLEXSOC_TB_SOURCE={wrapper}", f"FLEXSOC_SCENARIOS={scenarios}", f"FLEXSOC_REGMAP={regmap}",
        f"FLEXSOC_ARTIFACTS={work}", f"SIM_BUILD={work / 'build'}", f"WAVE_FILE={wave}",
        f"COCOTB_RESULTS_FILE={report}", "PARAMETERS=" + " ".join(f"{k}={v}" for k, v in parameters.items())]
    # Cocotb 2.1's Verilator Makefile exposes the Vtop executable and the
    # results XML as native dependency-aware targets. No custom build engine.
    binary = work / "build/Vtop"
    native([*argv, binary], target, work / "compile.log", phase="Gate compilation")
    require_files(binary)
    log = native([*argv, report], target, work / "sim.log", phase=f"Gate simulation / {test}")
    require_files(wave, report, work / "config.json", work / "control.jsonl")
    try:
        cases = ET.parse(report).getroot().findall(".//testcase")
    except ET.ParseError as exc:
        raise ValueError("invalid native GLS JUnit") from exc
    if not cases or any(case.find(tag) is not None for case in cases for tag in ("failure", "error", "skipped")):
        raise ValueError("GLS JUnit contains failed, skipped or missing tests")
    applied, checked, failed, _ = Simulator.execution_counts(log)
    if not applied or not checked or failed != 0:
        raise ValueError("GLS did not report passing functional checks")
    trace = (work / "control.jsonl").read_text(encoding="utf-8").splitlines()
    if not trace or json.loads(trace[-1]).get("status") != "PASS":
        raise ValueError("GLS runtime did not finalize successfully")
    return {"status": "PASS", "timing": "zero_delay", "test": test, "seed": seed,
            "inputs_applied": applied, "checks": checked, "failed_checks": failed,
            "junit_cases": len(cases), "build_jobs": jobs, "build_profile": build_profile,
            "opt_fast": opt_fast, "opt_slow": "-O0", "trace_underscore_requested": True, "trace_window": vcd_window(wave),
            "wave": str(wave), "scope": vcd_scope(wave, top),
            "report": str(report)}


class GlsTask(AnalysisTask[GlsResult]):
    """Own the gls analysis without invoking another Task."""

    analysis = 'gls'
    result_type = GlsResult
    native_tools = ('make', 'verilator', 'cocotb-config', 'yosys')
    template_names = ('gls/cell_models.ys.j2', '../common/filelist.f.j2')
    source_names = ('gls/gls.py', '../../executors/resources.py')
    workload = True
    blocked_on_inputs = False

    def defaults(self) -> dict:
        """Return only settings consumed by this analysis."""
        return {'seed': 1, 'build_profile': 'balanced'}

    def prepare(self, cfg, tech, artifacts, syn, inputs, external) -> dict:
        """Verify and collect the additional evidence consumed by this analysis."""
        itf = self.request.interface
        target = self.root / f"dv/rtl/functional/interfaces/{itf}/tb/cocotb"
        scenarios = self.root / "dv/rtl/functional/scenarios"
        regmap = self.root / f"design/rtl/csr/py/{self.top}_regmap.py"
        for key in ("dv/rtl/functional", f"dv/rtl/functional/scenario/{cfg['test']}", f"dv/rtl/tb/{itf}/cocotb"):
            inputs.update(self.evidence_inputs(key, "ACCEPTED"))
        if regmap.is_file():
            inputs.update(self.evidence_inputs("design/rtl/csr/py", "RECORDED"))
        scenario = load_scenario(scenarios, cfg["test"], seed=cfg["seed"])
        if scenario.vector_dependencies:
            vector_inputs = self.inventory(*scenario.vector_dependencies)
            accepted = self.store.inspect_one(f"dv/rtl/functional/scenario/{cfg['test']}")
            if ((accepted.state, accepted.freshness, accepted.integrity)
                    != ("ACCEPTED", "CLEAN", "VERIFIED")
                    or not vector_inputs.keys() <= accepted.inputs.keys()):
                raise ValueError("Model vector provenance not accepted; run fx rtest --validate")
            external.update(external_hashes((Path(vectors.__file__),)))
        if scenario.rtl_parameters != syn["parameters"]:
            raise ValueError("GLS Scenario parameters differ from the synthesized specialization")
        external.update(external_hashes((self.project / "src/flexsoc/tasks/dv/rtl/functional").glob("*.py")))
        return {"target": target, "scenarios": scenarios, "regmap": regmap}

    def configuration(self) -> dict:
        """Validate the explicit gls execution settings."""
        cfg = self.store.read_json(self.settings)
        # Seed-only authored settings retain a valid contract without rewriting.
        if set(cfg) == {"seed"}:
            cfg = {**cfg, "build_profile": self.defaults()["build_profile"]}
        if set(cfg) != set(self.defaults()):
            raise ValueError("invalid gls settings; use the stage setup scaffold")
        if type(cfg["seed"]) is not int or cfg["seed"] < 1:
            raise ValueError("seed must be a positive integer")
        if not isinstance(cfg["build_profile"], str) or cfg["build_profile"] not in BUILD_PROFILES:
            raise ValueError("build_profile must be fast_build, balanced or fast_sim")
        return {**cfg, "test": self.request.test}

    def execute_analysis(self, work, cfg, tech, artifacts, syn, flist, prepared) -> dict:
        """Produce the native analysis or correlate the recorded reports."""
        return run_gls(work, self.top, prepared["target"], prepared["scenarios"], prepared["regmap"],
                       flist.inspect().native_lines,
                       self.root / f"design/rtl/interfaces/{self.request.interface}/{self.top}.sv", artifacts["netlist"],
                       tech, cfg["test"], cfg["seed"], syn["parameters"], build_profile=cfg["build_profile"])
