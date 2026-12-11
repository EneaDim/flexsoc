"""Execute a native zero-delay gate workload using the accepted RTL DV harness."""
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from flexsoc.tasks.dv.rtl.functional.simulator import Simulator
from flexsoc.tasks.syn.common import native, require_files
from flexsoc.tasks.core.pdk.views import Technology, executable
from flexsoc.templates.engine import templates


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


def run_gls(work: Path, top: str, target: Path, scenarios: Path, regmap: Path,
            native_lines: tuple[str, ...], rtl_top: Path, gate: Path, technology: Technology,
            test: str, seed: int, parameters: dict) -> dict:
    """Compile the mapped DUT with real cell functions and run an existing Scenario."""
    models = technology.cell_models
    if not models:
        script = work / "models.ys"
        model = work / "cells.v"
        script.write_text(templates.render("signoff/gls/cell_models.ys.j2",
            liberty=technology.liberty, model=model), encoding="utf-8")
        native([executable("yosys"), "-s", script], work, work / "models.log")
        require_files(model)
        models = (model,)
    listing = work / "gate.f"
    if sum(line.strip() == str(rtl_top) for line in native_lines) != 1:
        raise ValueError("verified RTL filelist must contain the selected top exactly once")
    listing.write_text("\n".join([*(line for line in native_lines if line.strip() != str(rtl_top)),
                                  *map(str, models), str(gate)]) + "\n", encoding="utf-8")
    wrapper = work / (top + "_tb.sv")
    wrapper.write_text(specialize_wrapper((target / wrapper.name).read_text(encoding="utf-8"), top), encoding="utf-8")
    wave, report = work / "wave.vcd", work / "results.xml"
    log = native([executable("make"), "SIM=verilator", f"TEST_NAME={test}", f"SEED={seed}",
        "WAVES=1", "WAVE_FORMAT=vcd", "HDL_COVERAGE=0", f"FLEXSOC_FILELIST={listing}",
        f"FLEXSOC_TB_SOURCE={wrapper}", f"FLEXSOC_SCENARIOS={scenarios}", f"FLEXSOC_REGMAP={regmap}",
        f"FLEXSOC_ARTIFACTS={work}", f"SIM_BUILD={work / 'build'}", f"WAVE_FILE={wave}",
        f"COCOTB_RESULTS_FILE={report}", "PARAMETERS=" + " ".join(f"{k}={v}" for k, v in parameters.items())],
        target, work / "sim.log")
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
            "inputs_applied": applied, "checks": checked, "wave": str(wave), "scope": vcd_scope(wave, top),
            "report": str(report)}
