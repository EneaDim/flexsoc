"""Shared human vocabulary for the FlexSoC lifecycle and observed processes.

This module describes presentation only. The command catalogue, Task Results,
producer-owned phases and raw process observations remain the sources of truth.
"""

from __future__ import annotations

import re
from pathlib import Path


# Command names remain stable for scripting. These are engineering display names,
# not additional stages, dependencies or qualification gates.
STAGE_NAMES = {
    "doctor": "Toolchain inspection",
    "vendor": "Vendor source management",
    "config": "Configuration",
    "spec": "Specification",
    "model": "Reference model",
    "mtest": "Model verification",
    "trace": "Requirements traceability",
    "qualify": "Qualification",
    "package": "Release package",
    "evidence": "Evidence inspection",
    "csr": "CSR collateral",
    "fsm": "FSM generation",
    "rtl": "RTL core",
    "flist": "RTL filelist",
    "graph": "RTL structural analysis",
    "sdc": "Timing constraints",
    "lint": "RTL lint",
    "lint_catalog": "Lint catalogue",
    "cdc": "Clock domain crossing analysis",
    "rdc": "Reset domain crossing analysis",
    "dft": "RTL testability screening",
    "tb": "Functional DV testbench",
    "rtest": "Functional RTL verification",
    "coverage": "Functional DV coverage",
    "formal": "Formal RTL verification",
    "pdk": "Technology views",
    "syn": "Logic synthesis",
    "sta": "Static timing analysis",
    "power_estimate": "Power estimation",
    "ppa": "Synthesis PPA exploration",
    "gls": "Gate-level simulation",
    "power_analysis": "Workload power analysis",
    "fusion": "Timing and power correlation",
    "eqy": "Netlist equivalence",
    "impl": "Physical implementation",
    "signoff": "Signoff inspection",
    "report": "IP engineering review",
    "soc": "SoC integration",
}

# Only actions with an actual, distinct operation need a more specific name.
ACTION_NAMES = {
    ("config", "initialize"): "Initialize workspace configuration",
    ("csr", "rtl"): "Generate CSR RTL",
    ("csr", "sw"): "Generate CSR software collateral",
    ("csr", "doc"): "Generate CSR documentation",
    ("csr", "export rdl"): "Export CSR SystemRDL",
    ("csr", "python driver"): "Generate CSR Python collateral",
    ("rtl", "top"): "Generate RTL integration top",
    ("flist", "run"): "Resolve RTL source closure",
    ("graph", "run"): "Elaborate RTL structural graph",
    ("sdc", "run"): "Generate timing constraints",
    ("trace", "run"): "Build requirements traceability",
    ("qualify", "run"): "Evaluate qualification gates",
    ("pdk", "fetch"): "Acquire technology views",
    ("pdk", "revisions"): "Discover technology revisions",
    ("pdk", "views"): "Discover installed technology views",
    ("coverage", "run"): "Aggregate recorded coverage",
}

TASK_NAMES = {
    "DoctorTask": "doctor", "VendorTask": "vendor", "ConfigTask": "config",
    "SpecTask": "spec", "ModelTask": "model", "ModelTestsTask": "mtest",
    "TraceTask": "trace", "QualifyTask": "qualify", "PackageTask": "package",
    "EvidenceTask": "evidence", "CSRTask": "csr", "FSMTask": "fsm",
    "RTLTask": "rtl", "FilelistTask": "flist", "GraphTask": "graph",
    "SdcTask": "sdc", "LintTask": "lint", "CdcTask": "cdc", "RdcTask": "rdc", "DftTask": "dft",
    "TBTask": "tb", "RTLTestsTask": "rtest", "CoverageTask": "coverage",
    "FormalTask": "formal", "PDKTask": "pdk", "SynTask": "syn", "ImplTask": "impl",
    "SocTask": "soc",
    "StaTask": "sta", "GlsTask": "gls", "EqyTask": "eqy", "FusionTask": "fusion", "PowerEstimateTask": "power_estimate", "PowerAnalysisTask": "power_analysis",
}

SIGNOFF_COMMANDS = {"sta", "power_estimate", "gls", "power_analysis", "fusion", "eqy", "signoff"}


def command_stage(context: str) -> str:
    """Extract the public command from the invocation heading, not its selectors."""
    return context.split(" / ", 1)[0].strip().lower()


def operation_name(stage: str, action: str) -> str:
    """Name the selected public action without inferring an internal substep."""
    name = STAGE_NAMES.get(stage, stage.replace("_", " ").capitalize() or "Process execution")
    if (stage, action) in ACTION_NAMES:
        return ACTION_NAMES[stage, action]
    if action in {"run", "execute", ""}:
        return name
    verb = {"setup": "Prepare", "validate": "Validate", "summary": "Inspect",
            "show": "Inspect", "initialize": "Initialize"}.get(action, action.capitalize())
    return f"{verb} {name[0].lower()}{name[1:]}"


def task_label(label: str, context: str, action: str) -> str:
    """Use a known Task identity or preserve the actual producer-owned phase."""
    if not label.endswith("Task"):
        return label
    stage = TASK_NAMES.get(label)
    if label == "SignoffTask" and command_stage(context) in SIGNOFF_COMMANDS:
        stage = command_stage(context)
    if stage is not None:
        return operation_name(stage, action)
    return f"{action.capitalize()} {label.removesuffix('Task')}".strip()


def native_argv(argv: tuple[str, ...]) -> tuple[str, ...]:
    """Unwrap only the GNU timeout invocation shape used by FlexSoC formal jobs."""
    if (len(argv) > 3 and Path(argv[0]).name == "timeout"
            and argv[1].startswith("--kill-after=")):
        return argv[3:]
    return argv


def python_module(args: tuple[str, ...]) -> str | None:
    """Read an interpreter's actual module selector, not arbitrary script arguments."""
    index = 0
    while index < len(args):
        flag = args[index]
        if flag == "-m":
            return args[index + 1] if index + 1 < len(args) else None
        if flag in {"-X", "-W", "--check-hash-based-pycs"}:
            index += 2
        elif flag in {"-c", "--", "-"} or not flag.startswith("-"):
            return None
        else:
            index += 1
    return None


def process_label(argv: tuple[str, ...]) -> str:
    """Name the observed engine without exposing flags, script text or arguments."""
    command = native_argv(argv)
    executable = Path(command[0]).name
    if re.fullmatch(r"python(?:\d+(?:\.\d+)*)?", executable):
        module = python_module(command[1:])
        if module == "pytest":
            return "Python · pytest"
        return "Python"
    if executable == "make" and "SIM=verilator" in command[1:]:
        return "Make · Verilator + Cocotb"
    return {"yosys": "Yosys", "slang": "Slang", "sta": "OpenSTA",
            "openroad": "OpenROAD", "eqy": "EQY", "sby": "SBY",
            "verilator": "Verilator", "verilator_coverage": "Verilator Coverage",
            "yosys-abc": "ABC", "yosys-smtbmc": "Yosys SMTBMC", "bitwuzla": "Bitwuzla",
            "iverilog": "Icarus Verilog", "vvp": "Icarus Verilog",
            "make": "Make", "gcc": "GCC", "g++": "G++", "git": "Git",
            "ciel": "Ciel", "klayout": "KLayout", "octave": "Octave",
            "matlab": "MATLAB"}.get(executable, executable)


def native_activity(argv: tuple[str, ...], phase: str | None, context: str,
                    action: str) -> tuple[str, str]:
    """Prefer the producer phase; otherwise describe the actual command action.

    Known engine combinations are derived only from explicit producer phases or
    native invocation selectors. A compound tool run stays one activity until
    the producer supplies finer observations.
    """
    stage = command_stage(context)
    command = native_argv(argv)
    engine = process_label(argv)
    if phase:
        if stage == "syn" and phase == "RTL elaboration" and engine == "Yosys":
            engine = "Yosys + Slang"
        elif stage == "syn" and phase == "Technology mapping" and engine == "Yosys":
            engine = "Yosys + ABC"
        elif phase.startswith("Timing — ") and engine == "OpenSTA":
            phase = "Static timing analysis — " + phase.split(" — ", 1)[1]
        elif phase == "Cell models":
            phase = "Cell model preparation"
        elif phase.startswith("Gate simulation / "):
            phase = "Gate-level simulation / " + phase.split(" / ", 1)[1]
        if engine == "Make" and (stage == "impl" or phase == "Floorplan preparation"):
            engine = "Make · ORFS"
        return phase, engine
    executable = Path(command[0]).name
    if stage == "doctor" or (len(command) > 1 and command[1] in {"--version", "-V"}):
        return "Inspect tool version and availability", engine
    if stage == "formal":
        if command[1:] in {("--help",), ("-c", "version")}:
            return "Inspect formal tool capabilities", engine
        if engine == "Yosys" and command[-2:] == ("-p", "help read_slang"):
            return "Check Slang frontend availability", engine
    if stage == "soc" and engine == "Python" and action in {"run", "top"}:
        return "Generate SoC interconnect", engine
    if stage == "mtest" and engine in {"Make", "GCC", "G++"}:
        return "Build model tests", engine
    if stage == "csr" and engine == "Python" and action in {"rtl", "sw", "doc", "export rdl"}:
        return operation_name(stage, action), "Python · RegGen"
    if executable == "verilator_coverage" and len(command) > 1:
        operation = {"--write": "Merge coverage databases", "--annotate": "Annotate source coverage"}.get(command[1])
        if operation:
            return operation, engine
    if stage in STAGE_NAMES:
        return operation_name(stage, action), engine
    return "Process execution", engine
