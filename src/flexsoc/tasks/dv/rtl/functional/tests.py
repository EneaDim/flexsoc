"""Own authored scenarios and real Cocotb/Verilator functional verification."""
from __future__ import annotations

import ast
import json
import shutil
from dataclasses import replace
from pathlib import Path

from flexsoc.tasks.config.config import Workspace, direct_target
from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.core.evidence.store import EvidenceStore, evidence_state
from flexsoc.tasks.core.evidence.sources import rtl_tb_files, rtl_model_inventory
from flexsoc.tasks.design.soc.verification import scaffold_context
from flexsoc.tasks.design.rtl.flist.flist import Filelist
from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES
from flexsoc.tasks.design.rtl.graph.graph import Graph
from flexsoc.templates.engine import templates

# Stable authored API: these names are imported directly by existing IP/SoC testbenches.
from flexsoc.tasks.dv.rtl.functional.runtime import (
    Scoreboard as Scoreboard,
    CSRDriver as CSRDriver,
    RegIfaceDriver as RegIfaceDriver,
    TLULDriver as TLULDriver,
    AXILiteDriver as AXILiteDriver,
    CycleDriver as CycleDriver,
    StreamBinding as StreamBinding,
    StreamDriver as StreamDriver,
    StreamSink as StreamSink,
    StreamMonitor as StreamMonitor,
    RunArtifacts as RunArtifacts,
    Testbench as Testbench,
    TestContext as TestContext,
    ScenarioRunner as ScenarioRunner,
)
from flexsoc.tasks.dv.rtl.functional.scenario import (
    Register as Register,
    Scenario as Scenario,
    StreamExpectation as StreamExpectation,
    is_scenario_module as is_scenario_module,
    scenario_sources,
    load_scenario,
    _IDENTIFIER,
)
from flexsoc.tasks.dv.rtl.functional.waveform import WaveSignal as WaveSignal, WaveformViewer


from .support_files import prepare_support, require_support
from .contract import RTLTestsRequest, RTLTestsResult
from .verification import RTLVerification
from .simulator import Simulator
from .report import RTLVerificationReport


class RTLTestsTask(InternalTask[RTLTestsResult]):
    """Own authored acceptance, simulation publication and explicit views."""

    def __init__(self, request: RTLTestsRequest):
        """Select the functional domain without executing any producer."""
        self.verification = RTLVerification(request)

    def setup(self) -> None:
        """Create missing authored sources, without overwriting edits."""
        prepare_support(self.verification.root)
        self.verification.scenarios.mkdir(parents=True, exist_ok=True)
        self.verification.root.mkdir(parents=True, exist_ok=True)
        package = self.verification.scenarios / "__init__.py"
        if package.is_symlink():
            raise ValueError(f"unsafe RTL authored source: {package}")
        if not package.exists():
            package.write_text(templates.render("dv/rtl/functional/tests/__init__.py.j2"), encoding="utf-8")
        files = {}
        if not scenario_sources(self.verification.scenarios):
            files["functional.py"] = "scenario.py.j2"
        for filename, template in files.items():
            path = self.verification.scenarios / filename
            if path.is_symlink():
                raise ValueError(f"unsafe RTL authored source: {path}")
            if not path.exists():
                path.write_text(templates.render(
                    f"dv/rtl/functional/tests/{template}", top=self.verification.top,
                    soc=scaffold_context(self.verification.run_dir),
                    clock_names=[item["clock"] for item in self.verification.config.get("clock_domains", ())],
                    csr_names=sorted(self.verification.config.get("csr_banks", {})),
                    interface_fields={name: tuple(binding["fields"]) for name, binding in
                                      self.verification.config.get("verification_interfaces", {}).items()},
                    pin_interfaces=[name for name, binding in self.verification.config.get("verification_interfaces", {}).items()
                                    if "valid" not in binding],
                    input_interfaces=[name for name, binding in self.verification.config.get("verification_interfaces", {}).items()
                                      if binding["direction"] == "input"],
                    output_interfaces=[name for name, binding in self.verification.config.get("verification_interfaces", {}).items()
                                       if binding["direction"] == "output"]), encoding="utf-8")

    def validate(self) -> None:
        """Validate all authored scenarios before accepting their inputs."""
        sources = self.verification.source_files()
        if (self.verification.root / "support").exists():
            require_support(self.verification.root)
        for source in sources:
            if source.is_symlink() or not source.is_file():
                raise FileNotFoundError(f"RTL authored source missing: {source}")
            if source.suffix == ".py":
                ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        if self.verification.has_csr() and self.verification.evidence("design/rtl/csr/py") != "CLEAN":
            raise ValueError("CSR Python map is stale; run fx csr --py")
        names = self.verification.names()
        if not names:
            raise ValueError("no authored RTL scenario factories")
        clocks = ({item["clock"] for item in self.verification.config["clock_domains"]}
                  if "clock_domains" in self.verification.config else None)
        vector_dependencies = {}
        for name in names:
            case = load_scenario(self.verification.scenarios, name)
            case.validate(clocks=clocks, interfaces=self.verification.config.get("verification_interfaces", {}))
            if direct_target(self.verification.config) and case.rtl_parameters:
                raise ValueError("direct scenario specialization requires matching authored parameter defaults and Graph")
            vector_dependencies[name] = case.vector_dependencies
        dependencies = (*sources, Workspace(self.verification.run_dir).metadata / "settings.json", *((self.verification.regmap,) if self.verification.has_csr() else ()))
        dependencies += rtl_model_inventory(self.verification.run_dir)
        EvidenceStore(self.verification.run_dir).publish("accept", "dv/rtl/functional", self.verification.inputs(*sources))
        for name, vector_files in vector_dependencies.items():
            EvidenceStore(self.verification.run_dir).publish("accept", f"dv/rtl/functional/scenario/{name}",
                self.verification.inputs(*dependencies, *vector_files))

    def run(self) -> RTLTestsResult:
        """Dispatch one operation without implicit setup or acceptance."""
        req = self.verification.request
        if req.interface not in (*RTL_INTERFACES, "all"):
            raise ValueError(f"unsupported CSR interface: {req.interface}")
        if req.test and (not _IDENTIFIER.fullmatch(req.test) or req.test.startswith("_")):
            raise ValueError(f"invalid RTL scenario: {req.test}")
        if req.coverage and req.action != "run":
            raise ValueError("coverage requires run")
        if req.action == "run" and (not 0 < req.timeout_s < float("inf") or req.seed < 0):
            raise ValueError("invalid simulation timeout or seed")
        if req.action == "clean" and req.interface == "all":
            raise ValueError("--clean requires --itf")
        if req.action in {"run", "wave"} and (not req.test or req.interface == "all"):
            raise ValueError(f"--{req.action} requires --itf and --test")
        if req.action == "interfaces":
            if req.test or req.interface != "all":
                raise ValueError("interface contract is independent of test and CSR transport")
            return self.verification.show_interfaces()
        if req.action == "setup":
            self.setup()
        elif req.action == "validate":
            self.validate()
        elif req.action == "run":
            return self.simulate()
        elif req.action == "export-c":
            from .software import export_configuration
            return export_configuration(self.verification)
        elif req.action == "clean":
            return self.clean()
        elif req.action == "report":
            return RTLVerificationReport(self.verification).write()
        elif req.action == "wave" or (req.action in {"show", "summary"} and req.test and req.interface != "all"):
            return self.show_test()
        elif req.action not in {"summary", "show", "list"}:
            raise ValueError(f"unsupported RTL tests operation: {req.action}")
        names = self.verification.names() if self.verification.scenarios.exists() else ()
        if req.test and req.test not in names:
            raise ValueError(f"unknown RTL scenario: {req.test}")
        result = self.verification.summarize(self.verification.top, self.verification.root)
        status = {"setup": "PREPARED", "validate": "VALIDATED", "list": "READ"}.get(req.action, result.status)
        entry = EvidenceStore(self.verification.run_dir).inspect_one("dv/rtl/functional")
        return replace(result, action=req.action, status=status, test=req.test,
                       freshness=entry.freshness, integrity=entry.integrity,
                       sources=self.verification.source_files(required=False), tests=names,
                       evidence_state=self.verification.evidence("dv/rtl/functional"),
                       scenarios={name: self.verification.evidence(f"dv/rtl/functional/scenario/{name}") for name in names})

    def simulate(self) -> RTLTestsResult:
        """Check accepted inputs, execute one simulator and record its outcome."""
        req = self.verification.request
        top, run_root = self.verification.top, self.verification.run_dir
        target = self.verification.target(req.interface)
        filelist = Filelist(run_root, req.interface)
        rtl = filelist.entry
        stage = f"dv/rtl/tb/{req.interface}/cocotb"
        # Scenario and TB acceptance already fingerprint the consumed Config.
        # Do not gate a standalone simulation on unrelated Config acceptance.
        for key, message in (("design/rtl/csr/py", "run fx csr --py"),
                             ("dv/rtl/functional", "run fx rtest --validate"),
                             (f"dv/rtl/functional/scenario/{req.test}", "run fx rtest --validate"),
                             (stage, "run fx tb --validate")):
            if key == "design/rtl/csr/py" and not self.verification.has_csr():
                continue
            if self.verification.evidence(key) != "CLEAN":
                raise ValueError(f"{key} is missing, stale or corrupt; {message}")
        closure = filelist.inspect()
        if closure.status != "CLEAN":
            raise ValueError("RTL filelist is not current; run fx flist --run")
        scenario = load_scenario(self.verification.scenarios, req.test, seed=req.seed)
        scenario.validate(interfaces=self.verification.config.get("verification_interfaces", {}))
        if req.interface == "direct" and scenario.rtl_parameters:
            raise ValueError("direct scenario specialization requires matching authored parameter defaults and Graph")
        sources = tuple(target / name for name in (f"{top}_tb.sv", f"{top}_tb.py", "Makefile"))
        if not all(p.is_file() for p in sources):
            raise ValueError("incomplete shared-runtime TB; prepare and validate a new scaffold")
        if any(p.is_symlink() for p in sources):
            raise ValueError("unsafe TB source")
        tree = ast.parse(sources[1].read_text(encoding="utf-8"))
        if not any(isinstance(node, ast.FunctionDef) and node.name == "build_tb" for node in tree.body):
            raise ValueError("obsolete TB scaffold; migrate authored edits to build_tb explicitly")
        scenario_files = self.verification.source_files()
        inputs = self.verification.inputs(*rtl_tb_files(target), rtl, *scenario_files, *((self.verification.regmap,) if self.verification.has_csr() else ()),
                             Workspace(run_root).metadata / "settings.json", filelist.path, filelist.manifest)
        dependencies = rtl_model_inventory(run_root)
        for path in (*closure.sources, *closure.includes, *dependencies):
            if path.is_file() and not path.is_symlink() and path.is_relative_to(run_root):
                inputs.update(self.verification.inputs(path))
        evidence = EvidenceStore(run_root)
        if scenario.vector_dependencies:
            vector_inputs = self.verification.inputs(*scenario.vector_dependencies)
            accepted = evidence.inspect_one(f"dv/rtl/functional/scenario/{req.test}")
            if ((accepted.state, accepted.freshness, accepted.integrity)
                    != ("ACCEPTED", "CLEAN", "VERIFIED")
                    or not vector_inputs.keys() <= accepted.inputs.keys()):
                raise ValueError("Model vector provenance not accepted; run fx rtest --validate")
            inputs.update(vector_inputs)
        before = evidence.fingerprint(inputs)
        input_hashes = {path.relative_to(self.verification.scenarios).as_posix(): before[path.relative_to(run_root).as_posix()]
                        for path in scenario_files if path.is_relative_to(self.verification.scenarios)}
        result = Simulator(self.verification).execute_test(top, req.interface, target, self.verification.scenarios, sources,
                                   req.test, parameters=scenario.rtl_parameters, coverage=req.coverage,
                                   filelist=filelist, closure=closure, input_hashes=input_hashes)
        record = target.parent.parent / "results" / req.test / "run.json"
        if (filelist.inspect().status != "CLEAN" or evidence.fingerprint(inputs) != before or
                (scenario.vector_dependencies and self.verification.evidence("dv/model") != "CLEAN") or
                set(self.verification.inputs(*self.verification.source_files(), *rtl_model_inventory(run_root), *rtl_tb_files(target))) - set(inputs)):
            data = json.loads(record.read_text(encoding="utf-8"))
            data.update(status="FAIL", reason="Accepted simulation inputs changed during execution")
            record.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            return replace(result, status="FAIL", reason=data["reason"], evidence_state="STALE")
        artifacts = (record, result.log, result.report, result.wave, record.parent / "config.json",
                     record.parent / "control.jsonl")
        for category in ("inputs", "requested", "accepted", "applied", "expected", "actual"):
            artifacts += tuple(sorted((record.parent / category).glob("*")))
        if req.coverage and result.status == "PASS":
            artifacts += (record.parent / "coverage.dat",)
        tracked = {p.relative_to(run_root).as_posix(): p for p in artifacts
                   if p is not None and p.is_file()}
        entry = EvidenceStore(run_root).publish("record", self.verification.execution_stage(req.interface, req.test), inputs, tracked)
        return replace(result, evidence_state=evidence_state(entry.freshness, entry.integrity),
                       freshness=entry.freshness, integrity=entry.integrity)

    def clean(self) -> RTLTestsResult:
        """Explicitly remove generated simulation outputs, not authored files."""
        req = self.verification.request
        buses = self.verification.interfaces()
        for bus in buses:
            target = self.verification.target(bus)
            for path in (target / "sim_build", target.parent.parent / "results"):
                if path.is_symlink() or (path.exists() and not path.is_dir()):
                    raise ValueError(f"unsafe generated output directory: {path}")
                if path.is_dir():
                    shutil.rmtree(path)
        return RTLTestsResult(self.verification.top, "clean", req.interface, "cocotb", self.verification.root, (), status="CLEANED")

    def show_test(self) -> RTLTestsResult:
        """Read a stored simulation or launch an explicitly requested waveform viewer."""
        req = self.verification.request
        if req.test not in self.verification.names():
            raise ValueError(f"unknown RTL scenario: {req.test}")
        target = self.verification.target(req.interface)
        record = target.parent.parent / "results" / req.test / "run.json"
        if record.parent.is_symlink() or record.parent.parent.is_symlink():
            raise ValueError("unsafe simulation result directory")
        if not record.exists():
            if req.action == "wave":
                raise FileNotFoundError(f"no test result for {req.test}: {record}")
            return RTLTestsResult(self.verification.top, req.action, req.interface, "cocotb", target, (), test=req.test)
        if record.is_symlink():
            raise ValueError(f"unsafe run record: {record}")
        data = json.loads(record.read_text(encoding="utf-8"))
        entry = EvidenceStore(self.verification.run_dir).inspect_one(self.verification.execution_stage(req.interface, req.test))
        current = evidence_state(entry.freshness, entry.integrity, present=entry.state != "MISSING")
        if current in {"INVALID", "MISSING"} or set(entry.changes) & set(entry.outputs):
            raise ValueError(f"simulation record is unverified or altered: {record}")
        freshness = entry.freshness
        if current == "CLEAN" and Filelist(self.verification.run_dir, req.interface).inspect().status != "CLEAN":
            freshness, current = "STALE", "STALE"
        log, wave = record.parent / "sim.log", record.parent / "wave.fst"
        if any(p.is_symlink() for p in (log, wave)):
            raise ValueError("unsafe simulation artifact")
        available = wave if wave.is_file() and wave.stat().st_size else None
        viewer_log = viewer_status = viewer_pid = None
        details = {}
        if req.action == "wave":
            if (current != "CLEAN" or available is None or
                    not {record.relative_to(self.verification.run_dir).as_posix(), wave.relative_to(self.verification.run_dir).as_posix()} <= set(entry.outputs)):
                raise ValueError("no current verified waveform; run fx rtest --run first")
            # Use accepted hardware metadata and actual dump hierarchy, never
            # a profile name or a guessed TOP path.
            ports = []
            parameters = dict(data.get("parameters", {}))
            if req.wave_view in {"functional", "ports"} and req.wave_layout is None:
                graph = Graph(self.verification.run_dir, req.interface).inspect()
                if graph.status != "CLEAN" or graph.integrity != "VERIFIED":
                    raise ValueError("structured waveform views require a current Graph; use --wave-view all or run fx graph --run")
                ports = [port["name"] for port in graph.ports]
                # Historical Graph indexes still describe ports. The viewer
                # also reads parameter declarations directly from the dump.
                if graph.boundary is not None:
                    parameters.update({name: parameters.get(name) for name in graph.boundary["parameter_names"]})
            details = WaveformViewer(req, self.verification.top, self.verification.config, ports, parameters).prepare(available)
            if req.prepare_only:
                viewer_status = "PREPARED"
            else:
                viewer_status, viewer_pid, viewer_log = WaveformViewer.launch(req, details)
        return RTLTestsResult(self.verification.top, req.action, req.interface, "cocotb", target, (),
                    data["status"], req.test, log,
                    Path(data["report"]) if data.get("report") else None,
                    data.get("exit_code"), data.get("reason", ""), tuple(data.get("diagnostic", ())),
                    tuple((c["case"], c["status"], c["reason"]) for c in data.get("cases", ())),
                    available, req.viewer if req.action == "wave" else None, viewer_status,
                    viewer_pid, viewer_log, evidence_state=current, freshness=freshness, integrity=entry.integrity,
                    inputs_applied=data.get("inputs_applied"), checks_executed=data.get("checks_executed"),
                    checks_failed=data.get("checks_failed"), transactions_completed=data.get("transactions_completed"),
                    metrics=data.get("metrics", {}), viewer_details=details)
