"""Resolve selected historical package inputs without loading or changing releases."""
from __future__ import annotations

import posixpath
import re
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from flexsoc.tasks.core.package.release import Release
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.design.rtl.flist.flist import SourcePaths
from flexsoc.tasks.design.rtl.graph.ast import RAW_AST, COMPRESSED_AST, ast_name, read_ast
from flexsoc.tasks.design.soc.composition import Composition, Instance, HOST_PORTS, IDENTIFIER, safe_path
from flexsoc.tasks.design.soc.interconnect.topology import Topology



class ReleaseResolver:
    """Verify historical package seals and assemble a deterministic selected closure."""

    def __init__(self, library: Path, project: Path, scratch: Path):
        """Keep explicit roots and a caller-owned temporary directory for selected artifacts."""
        self.library = safe_path(library)
        self.project = safe_path(project)
        self.scratch = safe_path(scratch)
        if self.scratch.is_relative_to(self.library):
            raise ValueError("import scratch must be outside the release library")
        self.files: dict[str, tuple[Path, str]] = {}
        self.definitions: dict[str, str] = {}
        self.order: dict[str, set[str]] = {}

    def add(self, name: str, source: Path, digest: str) -> str:
        """Register one exact destination and verify its original content."""
        source = safe_path(source)
        if not source.is_file():
            raise ValueError(f"unsafe package file: {source}")
        if EvidenceStore.sha256(source) != digest:
            raise ValueError(f"dependency fingerprint mismatch: {source}")
        if name in self.files and self.files[name][1] != digest:
            raise ValueError(f"conflicting dependency: {name}")
        self.files[name] = (source, digest)
        return name

    def resolve(self, composition: Composition) -> dict:
        """Resolve each unique selected release once, then retain instance scope."""
        releases, instances, versions = {}, {}, {}
        if (composition.roms or (composition.memories and not composition.external_hosts)) and not any(
                item.source_type == "package" for item in composition.instances):
            raise ValueError("initial native memory profile requires at least one imported peripheral package")
        for instance in sorted(composition.instances, key=lambda item: item.name):
            previous = versions.setdefault(instance.ip, instance.version)
            if previous != instance.version:
                raise ValueError(f"conflicting versions of module {instance.ip}")
            key = f"{instance.ip}/{instance.version}/{instance.interface}"
            if key not in releases:
                releases[key] = self.ibex_release(instance) if instance.source_type == "vendor" else self.release(instance)
            release = releases[key]
            # Scope is based on the archived elaboration, not on passing functional tests.
            params = instance.parameters
            if set(params) - set(release["parameters"]):
                raise ValueError(f"{instance.name}: unknown parameter override")
            if params and (instance.ip != "uart" or set(params) != {"EnableHost"} or
                           release["parameters"].get("EnableHost") != "1'b0" or
                           params["EnableHost"] not in (0, 1)):
                raise ValueError(f"{instance.name}: parameter override is outside the initial profile")
            gap = instance.source_type == "vendor" or params.get("EnableHost", 0) == 1
            instances[instance.name] = {"release": key, "parameters": params,
                "scope": "SCOPE_GAP" if gap else "QUALIFIED",
                "limitations": (["Ibex vendor source has no FlexSoC IP qualification."] if instance.source_type == "vendor" else ["EnableHost=1 is not covered by the archived default structural elaboration; "
                                 "resolve the actual RTL closure and verify this variant before L2."] if gap else [])}
        fabric_includes = []
        protocol = composition.instances[0].interface if composition.instances else "axi"
        if composition.instances:
            self.primitive(f"soc/adapters/req_rsp_to_{protocol}.sv")
        if composition.memories or composition.roms:
            self.primitive("storage/fx_prim_ram.sv")
            self.primitive("storage/fx_prim_rom.sv")
            self.primitive("soc/memory/soc_memory.sv")
            if protocol == "tlul":
                self.tlul_memory_dependencies()
                self.primitive("soc/memory/soc_tlul_memory.sv")
            elif protocol in ("reg_iface", "axi_lite"):
                self.primitive("soc/memory/soc_reg_memory.sv")
        if composition.external_hosts:
            fabric_includes = self.axi_lite_dependencies(full=True)
        elif any(i.interface == "reg_iface" for i in composition.instances):
            fabric_includes = self.reg_iface_dependencies()
        elif any(i.interface == "axi_lite" for i in composition.instances):
            fabric_includes = self.axi_lite_dependencies()
        for path in self.order:
            if path.startswith("shared/hw/ips/prim/soc/"):
                self.order[path].update(value for name, value in self.definitions.items()
                                        if name.endswith("_pkg") and value != path)
        if composition.memories or composition.roms:
            storage = self.definitions["soc_memory"]
            self.order[storage].update(self.definitions[name] for name in ("fx_prim_ram", "fx_prim_rom"))
            for name in ("soc_tlul_memory", "soc_reg_memory"):
                if name in self.definitions:
                    self.order[self.definitions[name]].add(storage)
        try:
            order = list(TopologicalSorter({k: tuple(sorted(v)) for k, v in self.order.items()}).static_order())
        except CycleError as exc:
            raise ValueError("incompatible archived compilation orders") from exc
        return {"schema": 1, "selections": composition.selections(), "releases": releases,
                "instances": instances, "sources": order,
                "include_dirs": sorted({directory for release in releases.values()
                                        for directory in release["include_dirs"]} | set(fabric_includes)),
                "files": {name: digest for name, (_, digest) in sorted(self.files.items())}}

    def primitive(self, relative: str) -> None:
        """Include one selected FlexSoC primitive in the fingerprinted closure."""
        source = self.project / "hw/ips/prim" / relative
        target = self.add(f"shared/hw/ips/prim/{relative}", source, EvidenceStore.sha256(source))
        if self.definitions.setdefault(source.stem, target) != target:
            raise ValueError(f"conflicting primitive definition: {source.stem}")
        self.order.setdefault(target, set())

    def ibex_release(self, instance: Instance) -> dict:
        """Import the pinned unmodified RV32 core and FF register-file sources."""
        manifest_path = self.project / "vendor/lowrisc_ibex.sources.json"
        manifest = EvidenceStore.read_json(safe_path(manifest_path))
        if instance.version != manifest["revision"] or instance.parameters:
            raise ValueError("Ibex requires the pinned RV32IMC profile without parameter overrides")
        root = self.project / "vendor/lowrisc_ibex"
        prefix = "shared/vendor/lowrisc_ibex"
        for name, digest in manifest["files"].items():
            self.add(f"{prefix}/{name}", root / name, digest)
        for name, digest in manifest["pin_files"].items():
            self.add(f"shared/{name}", self.project / name, digest)
        self.add("shared/vendor/lowrisc_ibex.sources.json", manifest_path, EvidenceStore.sha256(manifest_path))
        targets = [f"{prefix}/{name}" for name in manifest["sources"]]
        # The fabric-independent integration RTL is authored, not generated.
        # Include it in the same fingerprinted import closure as upstream RTL.
        wrapper = self.project / "hw/soc/rtl/ibex.sv"
        targets.append(self.add("shared/hw/soc/rtl/ibex.sv", wrapper, EvidenceStore.sha256(wrapper)))
        for index, target in enumerate(targets):
            module = Path(target).stem
            if self.definitions.setdefault(module, target) != target:
                raise ValueError(f"conflicting Ibex definition: {module}")
            self.order.setdefault(target, set()).update(targets[index-1:index])
        ports = {"clk_i": ("In", "logic"), "rst_ni": ("In", "logic"),
                 "boot_addr_i": ("In", "logic[31:0]"), "irq_timer_i": ("In", "logic"),
                 "alert_o": ("Out", "logic")}
        for prefix_name in ("instr", "data"):
            for name, spec in HOST_PORTS.items():
                if prefix_name == "instr" and name in ("we_o", "wdata_o", "be_o"):
                    continue
                ports[f"{prefix_name}_{'rvalid_i' if name == 'valid_i' else name}"] = spec
        return {"name": instance.ip, "version": instance.version, "interface": instance.interface,
                "policy": "VENDOR_RV32IMC_DEVELOPMENT", "parameters": {}, "csr_size": None,
                "ports": {name: {"direction": spec[0], "type": spec[1]} for name, spec in ports.items()},
                "sources": targets, "include_dirs": [f"{prefix}/{name}" for name in manifest["include_dirs"]],
                "closure_scope": "VENDOR_RV32IMC"}

    def tlul_memory_dependencies(self) -> None:
        """Add the upstream SRAM adapter and its byte-lane companion to the selected closure."""
        for module in ("tlul_sram_byte", "tlul_adapter_sram"):
            relative = f"vendor/lowrisc_ip/ip/tlul/rtl/{module}.sv"
            source = self.project / relative
            target = self.add(f"shared/{relative}", source, EvidenceStore.sha256(source))
            if self.definitions.setdefault(module, target) != target:
                raise ValueError(f"conflicting memory adapter definition: {module}")
            # The selected IP closures supply the packages, FIFO and integrity primitives.
            # Slang resolves and records any additional native dependencies.
            self.order.setdefault(target, set()).update(
                path for name, path in self.definitions.items()
                if name in ("tlul_pkg", "prim_mubi_pkg", "prim_util_pkg", "prim_secded_pkg", "tlul_sram_byte")
                and path != target)

    def reg_iface_dependencies(self) -> list[str]:
        """Materialize the pinned PULP fabric closure, including ordered package inputs."""
        libraries = {
            "common_cells": ("cf_math_pkg", "lzc", "rr_arb_tree", "stream_arbiter_flushable",
                             "stream_arbiter", "addr_decode"),
            "register_interface": ("reg_mux", "reg_demux", "reg_err_slv", "reg_cut"),
        }
        includes = {"common_cells": ("registers.svh",),
                    "register_interface": ("typedef.svh", "assign.svh")}
        previous = None
        roots = []
        for library, modules in libraries.items():
            prefix = f"vendor/pulp/{library}"
            paths = [f"vendor/pulp_{library}.{suffix}.hjson" for suffix in ("vendor", "lock")]
            paths.append(f"{prefix}/LICENSE")
            paths.extend(f"{prefix}/include/{library}/{name}" for name in includes[library])
            for path in paths:
                source = safe_path(self.project / path)
                self.add(f"shared/{path}", source, EvidenceStore.sha256(source))
            if includes[library]:
                roots.append(f"shared/{prefix}/include")
            for module in modules:
                relative = f"{prefix}/src/{module}.sv"
                source = safe_path(self.project / relative)
                target = self.add(f"shared/{relative}", source, EvidenceStore.sha256(source))
                if self.definitions.setdefault(module, target) != target:
                    raise ValueError(f"conflicting PULP fabric definition: {module}")
                self.order.setdefault(target, set()).update((previous,) if previous else ())
                previous = target
        return roots

    def axi_lite_dependencies(self, *, full: bool = False) -> list[str]:
        """Materialize the pinned native AXI crossbar, bridge and memory closure."""
        libraries = {
            "common_cells": ("cf_math_pkg", "lzc", "rr_arb_tree", "fifo_v3", "addr_decode",
                             "spill_register_flushable", "spill_register", "delta_counter", "counter", "stream_register"),
            "axi": ("axi_pkg", "axi_intf", "axi_atop_filter", "axi_err_slv", "axi_lite_to_axi",
                    "axi_lite_demux", "axi_lite_mux", "axi_lite_xbar"),
        }
        if full:
            libraries["common_cells"] += ("stream_fifo", "stream_mux", "stream_fork", "stream_fork_dynamic",
                "stream_join", "stream_to_mem", "mem_to_banks_detailed", "id_queue", "onehot_to_bin")
            libraries["axi"] += ("axi_cut", "axi_multicut", "axi_demux_simple", "axi_demux", "axi_id_prepend",
                "axi_mux", "axi_xbar", "axi_to_detailed_mem", "axi_burst_splitter", "axi_to_axi_lite")
        roots = []
        for library, modules in libraries.items():
            prefix = f"vendor/pulp/{library}"
            paths = [f"vendor/pulp_{library}.{suffix}.hjson" for suffix in ("vendor", "lock")]
            paths.append(f"{prefix}/LICENSE")
            if full and library == "axi":
                paths.append("vendor/patches/pulp_axi/axi_xbar/0001-Normalize-upstream-whitespace.patch")
                paths.append("vendor/patches/pulp_axi/axi_demux_simple/0001-Normalize-upstream-whitespace.patch")
            if full and library == "common_cells":
                paths.append("vendor/patches/pulp_common_cells/assertions/0001-Normalize-upstream-whitespace.patch")
            headers = (("registers.svh", "assertions.svh") if full else ("registers.svh",)) if library == "common_cells" else ("typedef.svh", "assign.svh", "port.svh")
            paths.extend(f"{prefix}/include/{library}/{name}" for name in headers)
            roots.append(f"shared/{prefix}/include")
            for path in paths:
                source = safe_path(self.project / path)
                self.add(f"shared/{path}", source, EvidenceStore.sha256(source))
            for module in modules:
                relative = f"{prefix}/src/{module}.sv"
                source = safe_path(self.project / relative)
                target = self.add(f"shared/{relative}", source, EvidenceStore.sha256(source))
                if self.definitions.setdefault(module, target) != target:
                    raise ValueError(f"conflicting PULP fabric definition: {module}")
                # Preserve archived package ordering; extra module definitions need no ordering.
                if target in self.order:
                    continue
                self.order[target] = set()
                if library == "axi" and module != "axi_pkg":
                    self.order[target].add("shared/vendor/pulp/axi/src/axi_pkg.sv")
                if library == "common_cells" and module != "cf_math_pkg":
                    self.order[target].add("shared/vendor/pulp/common_cells/src/cf_math_pkg.sv")
        return roots

    def release(self, instance: Instance) -> dict:
        """Verify one L2 release and resolve its selected default RTL closure."""
        release = Release(safe_path(self.library / instance.ip / instance.version))
        manifest = release.manifest
        root = release.directory
        if (manifest["name"], manifest["version"], manifest["level"]) != (instance.ip, instance.version, "L2") or instance.interface not in manifest["interfaces"]:
            raise ValueError(f"{instance.ip}: requested L2 release/interface is unavailable")
        inventory = manifest["files"]
        prefix = f"packages/{instance.ip}/{instance.version}"
        attestation = EvidenceStore.read_json(root / manifest["attestation"])
        settings = EvidenceStore.read_json(root / release.metadata_dir / "settings.json")
        if settings.get("kind", "ip") != "ip" or len(settings.get("csr_banks", {})) != 1:
            raise ValueError(f"{instance.ip}: only a single-bank IP is supported initially")
        domains = settings.get("clock_domains", [])
        if len(domains) != 1 or (domains[0].get("clock"), domains[0].get("reset"), domains[0].get("reset_polarity")) != ("clk_i", "rst_ni", "active_low"):
            raise ValueError(f"{instance.ip}: unsupported archived clock/reset contract")
        variant = f"design/rtl/interfaces/{instance.interface}"
        flist = f"{variant}/flist/rtl.f"
        info = flist + ".json"
        ast_paths = {f"{variant}/graph/{name}" for name in (RAW_AST, COMPRESSED_AST)} & inventory.keys()
        if len(ast_paths) != 1:
            raise ValueError(f"{instance.ip}: package lacks a unique sealed AST")
        ast_path = next(iter(ast_paths))
        graph_path = f"{variant}/graph/graph.json"
        required = {flist, info, ast_path, graph_path, f"{variant}/{instance.ip}.sv"}
        if not required <= inventory.keys():
            raise ValueError(f"{instance.ip}: package lacks sealed filelist or elaboration")
        # Only the selected elaboration and integration collateral are restored.
        collateral = required | {f"{release.metadata_dir}/settings.json", manifest["attestation"]}
        collateral.update(k for k in inventory if k.startswith((f"{release.metadata_dir}/qualification/", "design/model/"))
                          or (k.startswith("design/rtl/csr/") and k.endswith(".hjson"))
                          or (k.startswith("design/rtl/csr/sw/") and Path(k).suffix in (".h", ".c"))
                          or Path(k).name.lower().startswith(("license", "licence", "notice")))
        if manifest["schema"] == 3:
            root = self.scratch / prefix
            release.materialize(root, collateral)
        closure = EvidenceStore.read_json(root / info)
        graph = EvidenceStore.read_json(root / graph_path)
        if (closure.get("schema"), closure.get("interface"), closure.get("top"), closure.get("filelist_sha256")) != (1, instance.interface, instance.ip, inventory[flist]):
            raise ValueError(f"{instance.ip}: filelist identity or fingerprint mismatch")
        if (ast_name(graph) != Path(ast_path).name or
                (graph.get("top"), graph.get("interface"), graph.get("ast_sha256")) != (instance.ip, instance.interface, inventory[ast_path])):
            raise ValueError(f"{instance.ip}: graph identity or fingerprint mismatch")
        if (graph.get("inputs", {}).get("sources") != closure.get("sources") or
                graph.get("inputs", {}).get("includes") != closure.get("includes") or
                graph.get("inputs", {}).get("filelist") != inventory[flist]):
            raise ValueError(f"{instance.ip}: graph and filelist source closure differ")
        sources, includes = closure["sources"], closure["includes"]
        if not isinstance(sources, dict) or not isinstance(includes, dict) or set(sources) & set(includes):
            raise ValueError(f"{instance.ip}: invalid selected source inventory")
        roots = SourcePaths(root, self.project, root / f"{variant}/{instance.ip}.sv",
                            sources, includes)
        relocated = {}
        selected = {}
        archived_projects = {roots.original_project}
        for old, digest in {**sources, **includes}.items():
            original = Path(old)
            source = roots.resolve(old)
            if original.is_relative_to(roots.origin):
                relative = source.relative_to(root).as_posix()
                if not relative.startswith("design/rtl/") or inventory.get(relative) != digest:
                    raise ValueError(f"unsealed package source: {old}")
                target = f"{prefix}/{relative}"
            else:
                if manifest["external_files"].get(old) != digest:
                    raise ValueError(f"unsealed external dependency: {old}")
                relative = source.relative_to(self.project).as_posix()
                target = f"shared/{relative}"
            selected[old] = (target, source, digest)
        if manifest["schema"] == 3:
            release.materialize(root, {source.relative_to(root).as_posix()
                                       for target, source, _ in selected.values()
                                       if target.startswith(prefix + "/")})
        for old, (target, source, digest) in selected.items():
            relocated[old] = self.add(target, source, digest)
        # Preserve the actual filelist order and include search roots.
        ordered, include_dirs = [], []
        for line in (root / flist).read_text(encoding="utf-8").splitlines():
            if line.startswith("+incdir+"):
                directory = Path(line.removeprefix("+incdir+"))
                if not directory.is_absolute() or '..' in directory.parts:
                    raise ValueError(f"unsafe archived include root: {line}")
                include_root = self._include_root(directory, includes, relocated)
                if include_root is not None:
                    include_dirs.append(include_root)
            elif line in sources:
                ordered.append(line)
            else:
                raise ValueError(f"unsupported archived filelist entry: {line!r}")
        if len(ordered) != len(sources) or set(ordered) != set(sources):
            raise ValueError(f"{instance.ip}: filelist does not match the recorded closure")
        targets = [relocated[old] for old in ordered]
        for index, target in enumerate(targets):
            self.order.setdefault(target, set()).update(targets[index-1:index] if index else ())
        # The sealed Slang AST provides definitions and real port/parameter metadata.
        ast = read_ast(root / ast_path)
        members = ast["design"]["members"]
        top = next((node for node in members if node.get("kind") == "Instance" and node.get("name") == instance.ip), None)
        if top is None:
            raise ValueError(f"{instance.ip}: missing elaborated top")
        body = top["body"]["members"]
        packages = [item for unit in members if unit.get("kind") == "CompilationUnit"
                    for item in unit["members"] if item.get("kind") == "Package"]
        for definition in [*ast["definitions"], *packages]:
            source_file = definition["source_file"]
            target = self._definition_source(instance.ip, source_file, sources, relocated, archived_projects)
            name = definition["name"]
            if self.definitions.setdefault(name, target) != target:
                raise ValueError(f"conflicting SystemVerilog definition: {name}")
        ports = {item["name"]: {"direction": item["direction"], "type": re.sub(r"^\d+ ", "", item["type"])}
                 for item in body if item.get("kind") == "Port"}
        params = {item["name"]: item["value"] for item in body if item.get("kind") == "Parameter" and item.get("isPort")}
        block = next((item for item in packages if item["name"] == instance.ip + "_reg_pkg"), None)
        width = next((item["value"] for item in block["members"] if item.get("name") == "BlockAw"), None) if block else None
        if not isinstance(width, str) or not width.isdecimal() or not 2 <= int(width) <= 32:
            raise ValueError(f"{instance.ip}: unresolved CSR local address width")
        for name in sorted(collateral):
            self.add(f"{prefix}/{name}", root / name, inventory[name])
        manifest_path = release.directory / release.manifest_name
        digest = release.manifest_sha256
        self.add(f"{prefix}/{release.manifest_name}", manifest_path, digest)
        # Record the current vendor pin and notice for the selected TL-UL dependency.
        # Archived attestations cover actual RTL bytes, not necessarily the vendor lock.
        for name in ("vendor/lowrisc_ip.vendor.hjson", "vendor/lowrisc_ip.lock.hjson", "LICENCE"):
            source = safe_path(self.project / name)
            self.add(f"shared/{name}", source, EvidenceStore.sha256(source))
        return {"name": instance.ip, "version": instance.version, "interface": instance.interface,
                "manifest_sha256": digest, "attestation": manifest["attestation"],
                "attestation_sha256": inventory[manifest["attestation"]], "policy": attestation.get("policy"),
                "ports": ports, "parameters": params, "csr_size": 2**int(width),
                "sources": targets, "include_dirs": sorted(set(include_dirs)),
                "closure_scope": "ARCHIVED_DEFAULT_ELABORATION"}

    @staticmethod
    def _definition_source(ip: str, source_file: str, sources: dict, relocated: dict,
                           archived_projects: set[Path]) -> str:
        """Resolve Slang paths against the original project and the sealed source inventory."""
        path = Path(source_file)
        if not path.is_absolute():
            # Graph invokes Slang from the project root. Recover that root from
            # verified external source namespaces, never from the current cwd.
            if len(archived_projects) != 1:
                raise ValueError(f"{ip}: ambiguous original project for definition source {source_file}")
            path = next(iter(archived_projects)) / path
        original = posixpath.normpath(path.as_posix())
        if original not in sources:
            raise ValueError(f"{ip}: unresolved definition source {source_file}")
        return relocated[original]

    @staticmethod
    def _include_root(directory: Path, includes: dict, relocated: dict) -> str | None:
        """Relocate a consumed include root, omitting unused search directories."""
        roots = set()
        for old in includes:
            path = Path(old)
            if path.is_relative_to(directory):
                suffix = path.relative_to(directory)
                target = Path(relocated[old])
                if not suffix.parts or target.parts[-len(suffix.parts):] != suffix.parts:
                    raise ValueError(f"cannot relocate include root: {directory}")
                roots.add(Path(*target.parts[:-len(suffix.parts)]).as_posix())
        if len(roots) > 1:
            raise ValueError(f"unresolved include root: {directory}")
        # Filelist records all consumed headers separately from search paths.
        # Every recorded header was already checked and relocated above.
        return next(iter(roots), None)


def validate_bindings(composition: Composition, topology: Topology, imports: dict, settings: dict) -> dict:
    """Resolve endpoint types, exact top-level widths, tie-offs and CSR window limits."""
    if imports["selections"] != composition.selections():
        raise ValueError("instance selection changed; run fx soc --import explicitly")
    if topology.protocol == "axi":
        from flexsoc.tasks.design.soc.interconnect.axi_gen import full_ports
        ports = full_ports(composition, topology)
        domain = settings["clock_domains"][0]
        if set(ports) & {domain["clock"], domain["reset"]}:
            raise ValueError("native AXI port collides with clock/reset")
        return ports
    domain = settings["clock_domains"][0]
    reserved = {domain["clock"], domain["reset"]}
    bindings, sizes = {}, {}
    host_count = 0
    for instance in composition.instances:
        entry = imports["instances"][instance.name]
        release = imports["releases"][entry["release"]]
        ports = release["ports"]
        expected = {"clk_i": ("In", "logic"), "rst_ni": ("In", "logic"),
                    "tl_i": ("In", "tlul_pkg::tl_h2d_t"), "tl_o": ("Out", "tlul_pkg::tl_d2h_t")}
        if instance.interface == "reg_iface":
            expected = {"clk_i": ("In", "logic"), "rst_ni": ("In", "logic"),
                        "reg_req_i": ("In", f"{instance.ip}_reg_pkg::reg_req_t"),
                        "reg_rsp_o": ("Out", f"{instance.ip}_reg_pkg::reg_rsp_t")}
        if instance.interface == "axi_lite":
            expected = {"clk_i": ("In", "logic"), "rst_ni": ("In", "logic"),
                        "axi_lite_i": ("In", f"{instance.ip}_axi_lite_pkg::axi_lite_req_t"),
                        "axi_lite_o": ("Out", f"{instance.ip}_axi_lite_pkg::axi_lite_rsp_t")}
        endpoints = {endpoint.name: endpoint for endpoint in instance.endpoints}
        hosts = [endpoint for endpoint in instance.endpoints if endpoint.role == "host"]
        csr = endpoints.get("csr")
        if instance.source_type == "vendor":
            expected = {"clk_i": ("In", "logic"), "rst_ni": ("In", "logic")}
            if len(hosts) != 2 or len(endpoints) != 2 or sum(host.instruction for host in hosts) != 1:
                raise ValueError(f"{instance.name}: Ibex requires instruction and data host endpoints")
        elif csr is None or (csr.role, csr.protocol) != ("device", instance.interface) or any(
                endpoint.role == "device" and endpoint.name != "csr" for endpoint in instance.endpoints):
            raise ValueError(f"{instance.name}: unresolved standard CSR endpoint")
        # Host mode owns the data FIFOs, but its CSR port remains functional
        # for configuration/status (including the serial NCO). The topology
        # decides whether to connect that independent device endpoint.
        if instance.ip == "uart" and hosts and (len(hosts) != 1 or
                instance.parameters.get("EnableHost") != 1):
            raise ValueError(f"{instance.name}: UART host requires one host endpoint and EnableHost=1")
        if instance.source_type == "package" and not hosts and (not csr.connected or instance.parameters.get("EnableHost") == 1):
            raise ValueError(f"{instance.name}: no active compatible endpoint")
        for host in hosts:
            if host.name != "host" and host.ports is None:
                raise ValueError(f"{instance.name}: named host requires explicit port map")
            for canonical, actual in host.host_ports().items():
                if actual in expected:
                    raise ValueError(f"{instance.name}: duplicate endpoint port {actual}")
                expected[actual] = HOST_PORTS[canonical]
            host_count += 1
        for name, (direction, datatype) in expected.items():
            if ports.get(name) != {"direction": direction, "type": datatype}:
                raise ValueError(f"{instance.name}: incompatible endpoint port {name}")
        external = set(ports) - set(expected)
        if set(instance.ports) != external:
            raise ValueError(f"{instance.name}: missing ports {sorted(external - set(instance.ports))}, "
                             f"unknown ports {sorted(set(instance.ports) - external)}")
        for name, target in instance.ports.items():
            info = ports[name]
            datatype = re.fullmatch(r"logic(?:\[(\d+):(\d+)\])?", info["type"])
            if datatype is None or info["direction"] not in ("In", "Out"):
                raise ValueError(f"{instance.name}.{name}: unsupported external port type")
            width = abs(int(datatype[1]) - int(datatype[2])) + 1 if datatype[1] else 1
            constant = re.fullmatch(r"(\d+)'([bhd])([0-9a-fA-F]+)", target)
            if constant:
                try:
                    number = int(constant[3], {"b": 2, "h": 16, "d": 10}[constant[2]])
                except ValueError as exc:
                    raise ValueError(f"{instance.name}.{name}: invalid tie-off") from exc
                if info["direction"] != "In" or int(constant[1]) != width or number >= 2**width:
                    raise ValueError(f"{instance.name}.{name}: tie-off must fit an input's exact width")
            else:
                if not re.fullmatch(IDENTIFIER, target) or target in reserved:
                    raise ValueError(f"{instance.name}.{name}: invalid top signal {target!r}")
                binding = {"direction": info["direction"], "width": width}
                previous = bindings.get(target)
                if previous and (previous["width"] != width or
                                 previous["direction"] == binding["direction"] == "Out"):
                    raise ValueError(f"conflicting top signal binding: {target}")
                # Explicit output-to-input fanout is ordinary SoC wiring (e.g. IRQ).
                # Keep the single driven output observable at the external top.
                if previous is None or binding["direction"] == "Out":
                    bindings[target] = binding
        if instance.source_type == "package":
            sizes[f"{instance.name}.csr"] = release["csr_size"]
        else:
            boot = instance.ports["boot_addr_i"]
            match = re.fullmatch(r"32'([bhd])([0-9a-fA-F]+)", boot)
            rom_bases = {node.ranges[0][0] for node in topology.nodes
                         if node.endpoint.split(".")[0] in composition.roms}
            if not match or int(match[2], {"b": 2, "h": 16, "d": 10}[match[1]]) not in rom_bases:
                raise ValueError(f"{instance.name}: boot address must select an explicit ROM base")
    if host_count < 1:
        raise ValueError("package profile requires at least one request/response host")
    for node in topology.nodes:
        if node.role == "device" and node.endpoint in sizes and any(size != sizes[node.endpoint] for _, size in node.ranges):
            raise ValueError(f"{node.name}: window must equal the verified local CSR aperture ({sizes[node.endpoint]} bytes)")
    return bindings
