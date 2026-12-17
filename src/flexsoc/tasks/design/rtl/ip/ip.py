"""Own authored functional RTL core sources independently of CSR and bus tops."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from flexsoc.tasks.config.config import Workspace, direct_target, rtl_core_selection
from flexsoc.executors.process import ExecutionContext
from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.core.evidence.sources import csr_files, rtl_core_files
from flexsoc.tasks.design.rtl.flist.flist import read_source_seed, rtl_libraries
from flexsoc.tasks.design.rtl.graph.boundary import module_boundary
from flexsoc.templates.engine import templates


@dataclass(frozen=True, slots=True)
class RTLRequest:
    """Describe one authored RTL core operation in a selected run."""

    action: str = "summary"
    run_dir: Path | None = None
    force: bool = False
    interface: str = "reg_iface"


@dataclass(frozen=True, slots=True)
class RTLResult:
    """Report the authored core sources and their accepted Evidence."""

    status: str
    changed: bool
    run_dir: Path
    files: tuple[Path, ...]
    freshness: str
    integrity: str
    evidence_path: Path
    changes: dict[str, str | None]
    variant: str | None = None
    generated: tuple[Path, ...] = ()
    producer_freshness: str = "UNKNOWN"
    variants: dict[str, dict[str, str]] | None = None
    core_file: Path | None = None
    core_module: str | None = None
    diagnostics: tuple[str, ...] = ()


class RTLTask(InternalTask[RTLResult]):
    """Scaffold and accept authored SystemVerilog; integrate a selected bus top."""

    def __init__(self, request: RTLRequest):
        """Resolve the selected run without creating files."""
        self.request = request
        self.run_dir = Workspace(request.run_dir).root
        self.directory = self.run_dir / "design" / "rtl" / "core"

    def run(self) -> RTLResult:
        """Execute one setup, acceptance or read-only core operation."""
        action = self.request.action
        settings = self.settings()
        core_file, core_module = rtl_core_selection(settings)
        core = self.directory / core_file
        self.check_paths((core,))
        diagnostics = ()
        generated = ()
        if action == "setup":
            changed = self.setup(settings, core, core_module)
            status = "CREATED" if changed else "PRESERVED"
        elif action == "validate":
            if not core.is_file():
                status, changed = "MISSING", False
                diagnostics = (f"authored core is missing: {core}",)
            else:
                EvidenceStore(self.run_dir).publish("accept", "design/rtl", self.sources())
                status, changed = "VALIDATED", True
        elif action == "top":
            if direct_target(settings):
                raise ValueError("direct authored top needs no wrapper; use fx flist --run --itf direct")
            if self.request.interface not in ("reg_iface", "tlul", "axi_lite"):
                raise ValueError("unsupported CSR interface")
            try:
                generated = self.generate_top(settings, core, core_module)
                status, changed = "GENERATED", True
            except FileNotFoundError as exc:
                status, changed, diagnostics = "NOT_RUN", False, (str(exc),)
            except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
                status, changed, diagnostics = "FAILED", False, (str(exc),)
        elif action == "summary":
            status, changed = "READ", False
        elif action == "show":
            status, changed = "READ", False
        else:
            raise ValueError(f"unknown RTL core action: {action}")
        evidence = EvidenceStore(self.run_dir).inspect_one("design/rtl")
        variant = self.request.interface if action == "top" else None
        producer = (EvidenceStore(self.run_dir).inspect_one(f"design/rtl/interfaces/{variant}") if variant else None)
        variants = {}
        for interface in ("reg_iface", "tlul", "axi_lite"):
            entry = EvidenceStore(self.run_dir).inspect_one(f"design/rtl/interfaces/{interface}")
            variants[interface] = {"record": entry.state, "freshness": entry.freshness,
                                   "integrity": entry.integrity}
        return RTLResult(status, changed, self.run_dir, self.files(), evidence.freshness,
                         evidence.integrity, evidence.record, evidence.changes, variant, generated,
                         producer.freshness if producer else "UNKNOWN", variants, core, core_module, diagnostics)

    def setup(self, settings: dict, core: Path, core_module: str) -> bool:
        """Render the configured authored core without elaborating any RTL."""
        templates_to_write = [(core, "design/rtl/ip/core/core.sv.j2")]
        self.check_paths(tuple(path for path, _ in templates_to_write))
        changed = False
        for path, template in templates_to_write:
            if path.exists() and not self.request.force:
                continue
            pins = dict.fromkeys(signal for domain in settings.get("clock_domains", ())
                                 for signal in (domain["clock"], domain.get("reset")) if signal)
            ports = [f"input logic {signal}" for signal in pins]
            for bank in settings.get("csr_banks", {}).values():
                block = bank["block"]
                ports.extend((f"input {block}_reg_pkg::{block}_reg2hw_t {bank['reg2hw']}",
                              f"output {block}_reg_pkg::{block}_hw2reg_t {bank['hw2reg']}"))
            for pin, spec in settings.get("functional_ports", {}).items():
                signed = " signed" if spec.get("signed") else ""
                width = f" [{spec['width'] - 1}:0]" if spec["width"] > 1 else ""
                ports.append(f"{spec['direction']} logic{signed}{width} {pin}")
            content = templates.render(template, core_module=core_module, ports=ports)
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                             prefix=".rtl-core-", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(content)
            try:
                os.replace(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)
            changed = True
        return changed

    def generate_top(self, settings: dict, core: Path, core_module: str) -> tuple[Path, ...]:
        """Produce one interface top from the configured, Slang-elaborated core."""
        interface = self.request.interface
        name = settings["name"]
        if not core.is_file() or core.is_symlink():
            raise FileNotFoundError(f"authored core is missing: {core}")
        csr_dir = self.run_dir / "design/rtl/csr"
        bank_sources = csr_files(csr_dir)
        blocks = [source.stem for source in bank_sources]
        if blocks:
            csr = EvidenceStore(self.run_dir).inspect_one("design/rtl/csr/rtl")
            if csr.state != "RECORDED" or csr.freshness != "CLEAN" or csr.integrity != "VERIFIED":
                raise FileNotFoundError("CSR RTL is not current; run fx csr --rtl")
        domains = {item["name"]: item for item in settings.get("clock_domains", ())}
        bank_bindings = settings.get("csr_banks")
        if bank_bindings is None:
            if blocks == [name] and len(domains) <= 1:
                domain_name = next(iter(domains), "main")
                domains.setdefault(domain_name, {"clock": "clk_i", "reset": "rst_ni", "reset_polarity": "active_low"})
                bank_bindings = {domain_name: {"block": name, "domain": domain_name,
                    "reg2hw": "reg2hw", "hw2reg": "hw2reg", "prefix": ""}}
            elif not blocks:
                bank_bindings = {}
            else:
                raise ValueError("declare csr_banks in Config for this hardware")
        if set(blocks) != {bank["block"] for bank in bank_bindings.values()}:
            raise ValueError("configured CSR banks disagree with authored HJSON")
        packages = tuple(csr_dir / "rtl" / f"{block}_reg_pkg.sv" for block in blocks)
        if any(not item.is_file() or item.is_symlink() for item in packages):
            raise ValueError("generated CSR packages are missing")
        tool = shutil.which("slang")
        if tool is None:
            raise FileNotFoundError("slang is required to inspect core ports; install the pinned toolchain")
        sources = self.files()
        project = Path(__file__).resolve().parents[6]
        roots, extra = rtl_libraries(project)
        seed = Workspace(self.run_dir).metadata / "rtl" / interface / "inputs.f"
        seed_sources, seed_includes = read_source_seed(self.run_dir, seed)
        target = self.run_dir / "design/rtl/interfaces" / interface
        # Never consume the previous generated variant when regenerating it.
        positions = [path for path in seed_sources if not path.is_relative_to(target)]
        if not seed.exists():
            positions = [path for path in sources if path.suffix in {".sv", ".v"}]
        positions = tuple(dict.fromkeys((*packages, *positions, core)))
        search = [argument for folder in (self.directory, csr_dir / "rtl", *roots) if folder.is_dir()
                  for argument in (f"-I{folder}", "--libdir", str(folder), "--libdir", str(folder / "..."))]
        search.extend(f"-I{folder}" for folder in (*seed_includes, *extra))
        # Ask the same native compiler for elaborated identity and authored syntax.
        # No SV parser or parameter-expression evaluator is implemented in FlexSoC.
        with tempfile.TemporaryDirectory(prefix="flexsoc-core-") as temporary:
            cst_path = Path(temporary) / "cst.json"
            deps_path = Path(temporary) / "deps.f"
            process = ExecutionContext.current().processes.run([tool, "--top", core_module, "--timescale=1ns/1ps", "--ast-json", "-",
                                      "--ast-json-source-info", "--cst-json", str(cst_path), "--Mall", str(deps_path),
                                      "--quiet", *search, *(str(item) for item in positions)],
                                     cwd=self.run_dir, capture_output=True, text=True, timeout=120, check=False)
            if process.returncode:
                raise ValueError(f"Slang core elaboration failed: {process.stderr.strip() or process.stdout.strip()}")
            try:
                data = json.loads(process.stdout)
                cst = json.loads(cst_path.read_text(encoding="utf-8"))
                dependencies = tuple(Path(os.path.abspath(self.run_dir / line.strip()))
                                     for line in deps_path.read_text().splitlines()
                                     if line.strip() and not line.lstrip().startswith("#"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError(f"Slang did not return valid AST/CST and dependencies: {exc}") from exc
        # External library closure is owned by Filelist; keep every local input here.
        local_deps = tuple(path for path in dependencies if path.is_relative_to(self.run_dir))
        roots = data.get("design", {}).get("members", [])
        matches = [node for node in roots if node.get("kind") == "Instance" and
                   node.get("name") == core_module]
        if len(matches) != 1:
            raise ValueError("Slang AST has no unique core top instance")
        body = matches[0].get("body", {})
        declaration_file = body.get("source_file") or matches[0].get("source_file")
        if (not isinstance(declaration_file, str)
                or (self.run_dir / declaration_file).resolve() != core.resolve()):
            raise ValueError(f"Slang did not locate {core_module} in the selected file: {core}")
        members = body.get("members", [])
        # Slang verifies the actual RTL and resolves the identity of every port.
        ports = [node for node in members if node.get("kind") == "Port"]
        if not ports:
            raise ValueError("Slang did not report any core ports")
        names = [port.get("name") for port in ports]
        if len(names) != len(set(names)) or any(not isinstance(value, str) or
                                                not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", value)
                                                for value in names):
            raise ValueError("invalid or duplicate core port names")
        if any(port.get("direction") not in {"In", "Out", "InOut"} or
               not isinstance(port.get("type"), str) or not port["type"].strip() for port in ports):
            raise ValueError("Slang did not resolve a supported core port direction/type")
        boundary = module_boundary(cst, core_module, ports)
        parameter_text, parameter_names, header_imports = (boundary[key] for key in ("parameters", "parameter_names", "imports"))
        port_declarations = {name: port["declaration"] for name, port in boundary["ports"].items()}
        domain_signals = {signal for item in domains.values()
                          for signal in (item["clock"], item.get("reset")) if signal}
        if not domain_signals.issubset(names):
            raise ValueError("configured clock/reset is missing from the core")
        external, clock_ports, functional_ports, csr_ports, core_pins = [], [], [], [], []
        register_pairs = {}
        for label, bank in bank_bindings.items():
            register_pairs[bank["reg2hw"]] = f"{label}_reg2hw"
            register_pairs[bank["hw2reg"]] = f"{label}_hw2reg"
            for key, direction in (("reg2hw", "In"), ("hw2reg", "Out")):
                match = next((p for p in ports if p["name"] == bank[key]), None)
                if match is None or match.get("direction") != direction:
                    raise ValueError(f"invalid core CSR port {bank[key]}")
        for port in ports:
            label = port["name"]
            core_pins.append(f".{label}({register_pairs.get(label, label)})")
            if label in register_pairs:
                continue
            declaration = port_declarations[label]
            external.append(declaration)
            if label in domain_signals:
                clock_ports.append(declaration)
            else:
                functional_ports.append(declaration)
        banks = []
        for label, bank in sorted(bank_bindings.items()):
            block = bank["block"]
            prefix = bank["prefix"] + "_" if bank["prefix"] else ""
            domain = domains[bank["domain"]]
            clock, reset = domain["clock"], domain["reset"]
            if domain["reset_polarity"] == "active_high":
                reset = "~" + reset
            if interface == "reg_iface":
                external.extend((f"input {block}_reg_pkg::reg_req_t {prefix}reg_req_i",
                                 f"output {block}_reg_pkg::reg_rsp_t {prefix}reg_rsp_o"))
                bus_pins = (f".reg_req_i({prefix}reg_req_i)", f".reg_rsp_o({prefix}reg_rsp_o)")
            elif interface == "tlul":
                external.extend((f"input tlul_pkg::tl_h2d_t {prefix}tl_i",
                                 f"output tlul_pkg::tl_d2h_t {prefix}tl_o"))
                bus_pins = (f".tl_i({prefix}tl_i)", f".tl_o({prefix}tl_o)")
            else:
                external.extend((f"input {block}_axi_lite_pkg::axi_lite_req_t {prefix}axi_lite_i",
                                 f"output {block}_axi_lite_pkg::axi_lite_rsp_t {prefix}axi_lite_o"))
                bus_pins = (f".axi_lite_i({prefix}axi_lite_i)", f".axi_lite_o({prefix}axi_lite_o)")
            csr_ports.extend(external[-2:])
            banks.append({"block": block, "label": label, "clock": clock,
                          "reset": reset, "reg2hw": label + "_reg2hw", "hw2reg": label + "_hw2reg",
                          "bus_pins": bus_pins})
        wrapper_dir = target / "csr"
        rtl_root = self.run_dir / "design/rtl"
        interfaces_dir = rtl_root / "interfaces"
        if (rtl_root.is_symlink() or interfaces_dir.is_symlink() or
                target.is_symlink() or wrapper_dir.is_symlink()):
            raise ValueError("unsafe RTL interface output directory")
        port_sections = [
            {"title": "Clock and reset inputs", "ports": clock_ports},
            {"title": "Functional IP inputs and outputs", "ports": functional_ports},
            {"title": "CSR bus interfaces", "ports": csr_ports},
        ]
        port_sections = [section for section in port_sections if section["ports"]]
        contents = {target / f"{name}.sv": templates.render("design/rtl/ip/top/ip_top.sv.j2",
                    top=name, core_module=core_module, port_sections=port_sections, port_count=len(external),
                    imports=header_imports, parameters=parameter_text,
                    parameter_names=parameter_names,
                    banks=banks, core_pins=core_pins)}
        for bank in banks:
            block = bank["block"]
            contents[wrapper_dir / f"{block}_reg_top.sv"] = templates.render(
                f"design/rtl/ip/top/wrappers/{interface}.sv.j2", block=block)
            if interface == "axi_lite":
                contents[wrapper_dir / f"{block}_axi_lite_pkg.sv"] = templates.render(
                    "design/rtl/ip/top/axi_lite_pkg.sv.j2", block=block)
        stage = f"design/rtl/interfaces/{interface}"
        previous = EvidenceStore(self.run_dir).inspect_one(stage)
        owned = {self.run_dir / name for name in previous.outputs} if previous.integrity == "VERIFIED" and previous.state == "RECORDED" else set()
        if any(path.parent not in (target, wrapper_dir) or path.suffix != ".sv" or
               path.is_symlink() or (path.exists() and not path.is_file()) for path in owned):
            raise ValueError("unsafe recorded RTL top output")
        if not self.request.force and any(path.exists() for path in owned):
            raise FileExistsError("RTL top exists; use --force")
        for file in contents:
            if (file.is_symlink() or not file.resolve().is_relative_to(self.run_dir) or
                    any(parent.is_symlink() for parent in file.parents if
                        parent == rtl_root or rtl_root in parent.parents)):
                raise ValueError(f"unsafe RTL top output: {file}")
            if file.exists() and (not self.request.force or file not in owned):
                raise FileExistsError(f"RTL top exists or is unrecorded: {file}")
        input_paths = (*sources, *packages, *bank_sources, *positions, *local_deps,
                       Workspace(self.run_dir).metadata / "settings.json", *((seed,) if seed.exists() else ()))
        inputs = {source.relative_to(self.run_dir).as_posix(): source for source in input_paths}
        outputs = {file.relative_to(self.run_dir).as_posix(): file for file in contents}
        if inputs.keys() & outputs.keys():
            raise ValueError("RTL generation input overlaps generated output")
        EvidenceStore(self.run_dir).fingerprint(inputs)
        for file, content in contents.items():
            file.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=file.parent,
                                             prefix=".rtl-top-", delete=False) as stream:
                staged = Path(stream.name)
                stream.write(content)
            try:
                os.replace(staged, file)
            finally:
                staged.unlink(missing_ok=True)
        for obsolete in owned - contents.keys():
            obsolete.unlink(missing_ok=True)
        EvidenceStore(self.run_dir).publish("record", stage, inputs, outputs)
        return tuple(contents)

    def settings(self) -> dict:
        """Read the configured public module identity and authored core selection."""
        path = Workspace(self.run_dir).metadata / "settings.json"
        if path.is_symlink() or not path.is_file():
            raise FileNotFoundError(f"run Config not available: {path}")
        settings = json.loads(path.read_text(encoding="utf-8"))
        name = settings.get("name")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", name):
            raise ValueError(f"invalid RTL core name: {name}")
        return settings

    def files(self) -> tuple[Path, ...]:
        """Discover authored RTL source, header and data files below the core directory."""
        return rtl_core_files(self.directory)

    def check_paths(self, files: tuple[Path, ...]) -> None:
        """Reject source symlinks and unsafe intermediate source directories."""
        if any(parent.is_symlink() for parent in (self.directory, *self.directory.parents)
               if parent.is_relative_to(self.run_dir)):
            raise ValueError("unsafe RTL core directory")
        for path in files:
            if (not path.is_relative_to(self.directory) or not path.resolve().is_relative_to(self.run_dir)
                    or path.is_symlink() or (path.exists() and not path.is_file())):
                raise ValueError(f"unsafe RTL core source: {path}")
            if any(parent.is_symlink() for parent in path.parents if parent == self.directory or self.directory in parent.parents):
                raise ValueError(f"unsafe RTL core source directory: {path}")

    def sources(self) -> dict[str, Path]:
        """Index all authored RTL files for run-local Evidence."""
        return {path.relative_to(self.run_dir).as_posix(): path for path in self.files()}
