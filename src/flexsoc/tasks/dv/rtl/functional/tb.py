"""Prepare and accept authored Cocotb testbench structure."""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path

from flexsoc.tasks.config.config import Configuration, Workspace, direct_target
from flexsoc.executors.process import ExecutionContext
from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.core.evidence.store import EvidenceStore, evidence_state
from flexsoc.tasks.design.rtl.graph.graph import Graph
from flexsoc.tasks.design.rtl.graph.clock_reset import require_consistent_domains, require_clockless_graph
from flexsoc.tasks.design.rtl.flist.flist import Filelist
from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES, rtl_top_path
from flexsoc.templates.engine import templates
from flexsoc.tasks.core.evidence.sources import rtl_tb_files
from .support_files import prepare_support, require_support


@dataclass(frozen=True, slots=True)
class TBRequest:
    """Select a structural operation and its RTL interface."""

    project_root: Path
    workspace: Path
    action: str = "summary"
    interface: str = "all"
    period_ns: float | None = None


@dataclass(frozen=True, slots=True)
class TBResult:
    """Report only the state and files of the authored testbench."""

    top: str
    action: str
    interface: str
    root: Path
    outputs: tuple[Path, ...] = ()
    status: str = "MISSING"
    evidence_state: str = "MISSING"
    interfaces: tuple[tuple[str, str], ...] = ()

    def as_dict(self) -> dict[str, object]:
        """Serialize structural state without simulation results."""
        return {"top": self.top, "action": self.action, "interface": self.interface,
                "root": str(self.root), "outputs": [str(p) for p in self.outputs],
                "status": self.status, "evidence_state": self.evidence_state,
                "interfaces": dict(self.interfaces)}


@dataclass(frozen=True, slots=True)
class TBWindow:
    """Bind one CSR bus window to the domain of its clock and reset."""

    name: str
    domain: str
    request: str
    response: str
    request_type: str
    response_type: str

    @property
    def package(self) -> str | None:
        """Name the register package owning the bus types, if qualified."""
        return self.request_type.split("::", 1)[0] if "::" in self.request_type else None

    @property
    def request_decl(self) -> str:
        """Declare the request in the SystemVerilog TB."""
        return f"{self.request_type} {self.request}"

    @property
    def response_decl(self) -> str:
        """Declare the response in the SystemVerilog TB."""
        return f"{self.response_type} {self.response}"


@dataclass(frozen=True, slots=True)
class TBClock:
    """Represent one configured domain at an explicit simulation period."""

    name: str
    signal: str
    reset: str | None
    reset_polarity: str | None
    period_ns: float


class TBTask(InternalTask[TBResult]):
    """Own the structural testbench sources, never simulator execution."""

    def __init__(self, request: TBRequest):
        """Resolve the selected workspace and structural inputs."""
        self.request = request
        config = Configuration(request.workspace)
        self.values = config.read()
        self.run_root = config.run_dir
        self.top = self.values["name"]
        self.functional = self.run_root / "dv/rtl/functional"
        self.target = self.functional / "interfaces" / request.interface / "tb/cocotb"
        self.rtl = (rtl_top_path(self.run_root, self.values, request.interface)
                    if request.interface != "all" else None)
        self.stage = f"dv/rtl/tb/{request.interface}/cocotb"

    def setup(self) -> TBResult:
        """Generate missing structural sources and preserve all authored edits."""
        req = self.request
        values, run_root, top = self.values, self.run_root, self.top
        project = req.project_root.expanduser().resolve()
        sources = self.sources()
        for path in (*sources, self.target, self.target.parent, self.target.parent.parent):
            if path.is_symlink() or (path in sources and path.exists() and not path.is_file()):
                raise ValueError(f"unsafe TB destination: {path}")
        if any((self.target / name).exists() for name in ("tb.py", f"{top}_regmap.py")):
            raise ValueError("old TB scaffold found; preserve authored edits and prepare a new workspace")
        if all(path.is_file() for path in sources):
            created = False
            if "from support import" in sources[1].read_text(encoding="utf-8"):
                created = prepare_support(self.functional)
            return TBResult(top, "setup", req.interface, self.target, sources,
                            "CREATED" if created else "PRESERVED", self.evidence(self.stage))
        period = req.period_ns
        if period is not None and not (0 < period < float("inf")):
            raise ValueError("TB setup requires a positive finite --period-ns")
        domains = values.get("clock_domains")
        if not isinstance(domains, list) or (not domains and req.interface != "direct"):
            raise ValueError("TB setup requires Config clock_domains")
        for domain in domains:
            value = domain.get("period_ns", period)
            if value is None or not 0 < float(value) < float("inf"):
                raise ValueError(f"clock domain {domain['name']} needs Config period_ns or --period-ns")
        # Graph owns RTL interpretation. Setup never runs Slang or SDC.
        graph = Graph(run_root, req.interface, project).inspect()
        if graph.status != "CLEAN" or graph.integrity != "VERIFIED":
            raise ValueError(f"TB setup requires a current Graph ({graph.status}); run fx graph --run --itf {req.interface}")
        if graph.boundary is None:
            if graph.boundary_error:
                raise ValueError(f"cannot generate TB from this boundary: {graph.boundary_error}; author the wrapper explicitly")
            raise ValueError(f"Graph lacks symbolic boundary metadata; run fx graph --run --force --itf {req.interface}")
        require_consistent_domains(domains, graph.ports, graph.events)
        if not domains:
            require_clockless_graph(graph, values)
        clocks = tuple(TBClock(
            domain["name"], domain["clock"], domain.get("reset"),
            ("low" if domain["reset_polarity"] == "active_low" else "high")
            if domain.get("reset") else None,
            float(domain.get("period_ns", period))) for domain in domains)
        files = self.render(top, clocks, req.interface, graph.ports, graph.boundary, self.target)
        created = prepare_support(self.functional)
        for path, body in files.items():
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(body.rstrip() + "\n", encoding="utf-8")
                created = True
        return TBResult(top, "setup", req.interface, self.target, self.sources(),
                        "CREATED" if created else "PRESERVED", self.evidence(self.stage))

    def validate(self) -> TBResult:
        """Check and explicitly accept the current authored structural inputs."""
        sources = self.sources()
        if any((self.target / name).exists() for name in ("tb.py", f"{self.top}_regmap.py")):
            raise ValueError("old TB scaffold found; prepare a new workspace")
        if not all(p.is_file() for p in sources):
            raise FileNotFoundError("incomplete Cocotb TB scaffold; run fx tb --setup")
        for source in sources:
            if source.suffix == ".py":
                tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
                if ((self.functional / "support").exists() or any(
                        isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "support"
                        for node in ast.walk(tree))):
                    require_support(self.functional)
                if not any(isinstance(node, ast.FunctionDef) and node.name == "build_tb"
                           for node in tree.body):
                    raise ValueError("TB scaffold must define build_tb(dut, scenario); migrate authored edits explicitly")
        # Validate the wrapper as a distinct top, not another elaboration of
        # the bare DUT. This also covers fully authored testbenches.
        filelist = Filelist(self.run_root, self.request.interface, project_root=self.request.project_root)
        closure = filelist.inspect()
        if closure.status != "CLEAN":
            raise ValueError("TB validation requires a current RTL filelist; run fx flist --run")
        tb_files = rtl_tb_files(self.target)
        dependencies = (*tb_files, self.rtl, Workspace(self.run_root).metadata / "settings.json",
                        filelist.path, filelist.manifest,
                        *(p for p in (*closure.sources, *closure.includes)
                          if p.is_file() and p.is_relative_to(self.run_root)))
        if self.request.interface == "direct":
            graph = Graph(self.run_root, "direct", self.request.project_root).inspect()
            if graph.status != "CLEAN" or graph.integrity != "VERIFIED":
                raise ValueError("direct TB validation requires a current Graph; run fx graph --run --itf direct")
            require_consistent_domains(self.values["clock_domains"], graph.ports, graph.events)
            if not self.values["clock_domains"]:
                require_clockless_graph(graph, self.values)
            dependencies += (graph.index, graph.ast)
        inputs = {p.relative_to(self.run_root).as_posix(): p for p in dependencies}
        evidence = EvidenceStore(self.run_root)
        before = evidence.fingerprint(inputs)
        with filelist.native_filelist() as native:
            command = ["slang", "--single-unit", "--top", f"{self.top}_tb",
                       "--timescale=1ns/1ps", "-DSYNTHESIS", "-f", str(native),
                       str(self.target / f"{self.top}_tb.sv")]
            completed = ExecutionContext.current().processes.run(command, cwd=self.request.project_root, timeout=300,
                                       capture_output=True, text=True, check=False)
        if completed.returncode:
            raise ValueError(f"Slang TB structural validation failed: {completed.stderr or completed.stdout}")
        if (filelist.inspect().status != "CLEAN" or evidence.fingerprint(inputs) != before or
                rtl_tb_files(self.target) != tb_files):
            raise ValueError("TB inputs changed during validation; rerun explicitly")
        EvidenceStore(self.run_root).publish("accept", self.stage, inputs)
        return TBResult(self.top, "validate", self.request.interface, self.target,
                        sources, "VALIDATED", "CLEAN")

    def run(self) -> TBResult:
        """Dispatch exactly one structural action."""
        req = self.request
        if req.action not in {"setup", "validate", "summary", "show"}:
            raise ValueError(f"unsupported TB operation: {req.action}; use fx rtest for simulation")
        allowed = set(RTL_INTERFACES)
        if req.action in {"summary", "show"}:
            allowed.add("all")
        if req.interface not in allowed:
            raise ValueError(f"unsupported CSR interface: {req.interface}")
        return {"setup": self.setup, "validate": self.validate,
                "summary": self.summary, "show": self.show}[req.action]()

    def summary(self) -> TBResult:
        """Read the acceptance state for the selected interfaces."""
        if self.request.interface != "all":
            buses = (self.request.interface,)
        elif direct_target(self.values):
            buses = ("direct",)
        else:
            buses = tuple(bus for bus in RTL_INTERFACES if bus != "direct" and
                          ((self.values.get("kind") != "soc" and bus != "axi") or
                           (self.run_root / "design/rtl/interfaces" / bus / f"{self.top}.sv").is_file()))
        states = tuple((bus, self.evidence(f"dv/rtl/tb/{bus}/cocotb")) for bus in buses)
        state = states[0][1] if len({s for _, s in states}) == 1 else "INCOMPLETE" if states else "MISSING"
        return TBResult(self.top, self.request.action, self.request.interface, self.functional,
                        status=state, evidence_state=state, interfaces=states)

    def show(self) -> TBResult:
        """Read authored paths and acceptance without inspecting simulation results."""
        if self.request.interface == "all":
            return self.summary()
        state = self.evidence(self.stage)
        return TBResult(self.top, "show", self.request.interface, self.target,
                        self.sources(), state, state)

    def evidence(self, stage: str) -> str:
        """Read generic Evidence state without modifying records."""
        entry = EvidenceStore(self.run_root).inspect_one(stage)
        return evidence_state(entry.freshness, entry.integrity, present=entry.state != "MISSING")

    def sources(self) -> tuple[Path, ...]:
        """Find authored TB files, excluding simulator products and caches."""
        if any(p.is_symlink() for p in (self.target, self.target.parent, self.target.parent.parent)):
            raise ValueError(f"unsafe TB directory: {self.target}")
        paths = tuple(self.target / name for name in (f"{self.top}_tb.sv", f"{self.top}_tb.py", "Makefile"))
        if any(p.is_symlink() for p in paths):
            raise ValueError("unsafe TB source symlink")
        return paths

    def render(self, top: str, clocks: tuple[TBClock, ...], interface: str,
               ports: tuple[dict, ...], boundary: dict, target: Path) -> dict[Path, str]:
        """Render the symbolic, native-verified boundary without reopening RTL."""
        parameter_text, parameter_names, imports = (boundary[key]
            for key in ("parameters", "parameter_names", "imports"))
        clock_names = {item.signal for item in clocks}
        reset_names = {item.reset for item in clocks if item.reset}
        suffixes = {"reg_iface": ("reg_req_i", "reg_rsp_o"), "tlul": ("tl_i", "tl_o"),
                    "axi_lite": ("axi_lite_i", "axi_lite_o"), "axi": ("axi_req_i", "axi_rsp_o"),
                    "direct": ("", "")}
        request_suffix, response_suffix = suffixes[interface]
        declarations = {port["name"]: port for port in ports}
        windows = []
        banks = self.values.get("csr_banks")
        if banks is None:
            # The conventional unprefixed single bank is the only implicit binding.
            if request_suffix in declarations:
                if len(clocks) != 1:
                    raise ValueError("declare csr_banks in Config for multiple clock domains")
                domain = clocks[0].name
                banks = {domain: {"prefix": "", "domain": domain}}
            else:
                if any(name.endswith("_" + request_suffix) for name in declarations):
                    raise ValueError("declare csr_banks in Config for prefixed CSR windows")
                banks = {}
        if interface == "axi" and banks:
            raise ValueError("AXI Full masters use explicit flat ports, not implicit CSR drivers")
        for label, bank in sorted(banks.items()):
            prefix = bank["prefix"] + "_" if bank["prefix"] else ""
            name, response = prefix + request_suffix, prefix + response_suffix
            if (name not in declarations or declarations[name]["direction"] != "input" or
                    response not in declarations or declarations[response]["direction"] != "output"):
                raise ValueError(f"incomplete CSR bus window {name}/{response}")
            domain = bank["domain"]
            if domain not in {item.name for item in clocks}:
                raise ValueError(f"unknown CSR window clock domain: {domain}")
            if declarations[name]["dimensions"] or declarations[response]["dimensions"]:
                raise ValueError(f"CSR window arrays require an authored binding: {label}")
            windows.append(TBWindow(label, domain, name, response,
                                    declarations[name]["datatype"], declarations[response]["datatype"]))
        control_names = clock_names | reset_names | {p["name"] for p in ports
            if p["role"] in {"forwarded-clock", "inverted-clock"}}
        excluded = {window.request for window in windows} | {window.response for window in windows}
        excluded |= control_names
        signals = [port for port in ports if port["name"] not in excluded]
        # Group named connections without changing their meaning or duplicating ports.
        groups = [("Clock and reset", [p["name"] for p in ports if p["name"] in control_names]),
                  ("CSR interfaces", [p["name"] for p in ports if p["name"] in excluded - control_names]),
                  ("Functional inputs", [p["name"] for p in signals if p["direction"] == "input"]),
                  ("Functional outputs", [p["name"] for p in signals if p["direction"] == "output"]),
                  ("Other ports", [p["name"] for p in signals if p["direction"] not in {"input", "output"}])]
        width = max((len(p["name"]) for p in ports), default=0)
        pin_lines = []
        remaining = len(ports)
        for label, names in groups:
            if names:
                pin_lines.append(f"        // {label}")
                for name in names:
                    remaining -= 1
                    pin_lines.append(f"        .{name.ljust(width)}({name})" + ("," if remaining else ""))
        dut_connections = "\n".join(pin_lines)
        def local_declarations(selected):
            """Render native symbolic types and unpacked dimensions as local signals."""
            align = max((len(port["datatype"]) for port in selected), default=0)
            return "\n".join(f"    {p['datatype'].ljust(align)} {p['name']}{p['dimensions']};" for p in selected)
        clocks_decl = local_declarations([p for p in ports if p["name"] in control_names])
        signal_decls = {direction: local_declarations([p for p in signals if p["direction"] == direction])
                        for direction in ("input", "output", "inout")}
        clock_map = {domain.signal: (int(round(domain.period_ns * 1000)), True) for domain in clocks}
        reset_map = {domain.name: (domain.signal, domain.reset, domain.reset_polarity == "low")
                     for domain in clocks if domain.reset}
        # Normalize the declared stream capabilities against the actual boundary.
        # An arbitrary data port does not reveal handshake semantics by itself.
        input_names = tuple(p["name"] for p in signals if p["direction"] == "input")
        output_names = tuple(p["name"] for p in signals if p["direction"] == "output")
        bindings = []
        pin_bindings = []
        claimed = set()
        for name, item in sorted(self.values.get("verification_interfaces", {}).items()):
            clock = item.get("clock")
            if "valid" not in item:
                fields = item["fields"]
                data_ports = input_names if item["direction"] == "input" else output_names
                bound_pins = set(fields.values())
                if (interface != "direct" or not bound_pins <= set(data_ports)
                        or (clock is not None and clock not in clock_map)
                        or (item["direction"] == "input" and bound_pins & claimed)):
                    raise ValueError(f"{name}: invalid direct-pin binding")
                formats = {}
                for field, pin in fields.items():
                    port = declarations[pin]
                    match = re.fullmatch(r"(?:logic|bit|reg)( signed| unsigned)?(?:\[(-?\d+):(-?\d+)\])?",
                                         port.get("resolved_type", ""))
                    if port.get("dimensions") or not match:
                        raise ValueError(f"{name}: direct groups require packed integral pins: {pin}")
                    width = 1 if match[2] is None else abs(int(match[2]) - int(match[3])) + 1
                    formats[field] = {"width": width, "signed": match[1] == " signed"}
                if item["direction"] == "input":
                    claimed.update(bound_pins)
                pin_bindings.append({"name": repr(name), "direction": repr(item["direction"]),
                                     "clock": repr(clock), "fields": repr(fields), "formats": repr(formats)})
                continue
            if clock not in clock_map:
                if declarations.get(clock, {}).get("direction") != "output" or "period_ns" not in item:
                    raise ValueError(f"{name}: clock needs a configured domain or observed output with period_ns")
                clock_map[clock] = (int(round(item["period_ns"] * 1000)), False)
            elif "period_ns" in item and clock_map[clock][0] != int(round(item["period_ns"] * 1000)):
                raise ValueError(f"{name}: conflicting clock period for {clock}")
            valid, ready, fields = item["valid"], item.get("ready"), item["fields"]
            data_pins = {valid, *fields.values()}
            data_ports, ready_ports = ((set(input_names), set(output_names)) if item["direction"] == "input"
                                       else (set(output_names), set(input_names)))
            if not data_pins <= data_ports or (ready is not None and ready not in ready_ports):
                raise ValueError(f"{name}: verification binding direction disagrees with RTL Top")
            owned = data_pins if item["direction"] == "input" else ({ready} if ready else set())
            if owned & claimed:
                raise ValueError(f"{name}: verification binding drives an already owned signal")
            claimed.update(owned)
            bindings.append({"name": repr(name), "clock": repr(clock), "valid": repr(valid),
                             "ready": repr(ready), "fields": repr(fields),
                             "direction": item["direction"]})
        if any(period < 4 or period % 2 for period, _ in clock_map.values()):
            raise ValueError("TB clocks require even integer picosecond periods >= 4")
        driver_class = {"reg_iface": "RegIfaceDriver", "tlul": "TLULDriver", "axi_lite": "AXILiteDriver", "axi": None, "direct": None}[interface]
        csr_bindings = []
        for window in windows:
            clock = next(d.signal for d in clocks if d.name == window.domain)
            reset = reset_map.get(window.domain)
            csr_bindings.append({"name": repr(window.name), "clock": repr(clock),
                                 "reset": repr(reset[1]) if reset else None,
                                 "active_low": repr(reset[2]) if reset else "True"})
        root = "dv/rtl/functional/tb/cocotb"
        return {
            target / f"{top}_tb.sv": templates.render(f"{root}/tb.sv.j2", top=top,
                clock_decls=clocks_decl, input_decls=signal_decls["input"],
                output_decls=signal_decls["output"], other_decls=signal_decls["inout"], dut_pins=dut_connections,
                interface=interface, windows=windows, default_package=f"{top}_reg_pkg",
                parameters=parameter_text, parameter_names=parameter_names, imports=imports),
            target / f"{top}_tb.py": templates.render(f"{root}/tb.py.j2",
                clocks=[(repr(signal), period, repr(driven)) for signal, (period, driven) in clock_map.items()],
                resets=[(repr(name), repr(clock), repr(signal), repr(low))
                        for name, (clock, signal, low) in reset_map.items()],
                csr_bindings=csr_bindings, driver_class=driver_class, pin_bindings=pin_bindings,
                input_bindings=[binding for binding in bindings if binding["direction"] == "input"],
                output_bindings=[binding for binding in bindings if binding["direction"] == "output"],
                inputs=repr(input_names), outputs=repr(output_names)),
            target / "Makefile": templates.render(f"{root}/Makefile.j2", top=top),
        }
