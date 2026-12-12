"""Own the explicit SoC composition, import and acceptance lifecycle."""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from flexsoc.tasks.config.context import Workspace, repository_root

from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.config.configuration import Configuration
from flexsoc.tasks.core.evidence.store import EvidenceEntry, EvidenceStore
from flexsoc.tasks.design.soc.composition import Composition, VERSION, identifier, read_hjson, safe_path
from flexsoc.tasks.design.soc.imports import ReleaseResolver, validate_bindings
from flexsoc.tasks.design.soc.firmware import rom_images
from flexsoc.tasks.design.soc.interconnect.topology import Topology
from flexsoc.tasks.design.soc.generation import FabricGenerator
from flexsoc.templates.engine import templates


@dataclass(frozen=True)
class SocRequest:
    """Identify a single composition operation and its explicit options."""

    action: str = "summary"
    run_dir: Path | None = None
    interface: str | None = None
    ips: tuple[str, ...] = ()
    host: str | None = None
    library: Path | None = None
    project_root: Path | None = None
    force: bool = False


@dataclass(frozen=True)
class SocResult:
    """Report composition status separately from import and acceptance Evidence."""

    status: str
    changed: bool
    run_dir: Path
    files: tuple[Path, ...]
    imports: dict | None
    imported: EvidenceEntry
    accepted: EvidenceEntry
    generated: EvidenceEntry
    top_ports: dict | None = None
    import_applicability: str = "UNAVAILABLE"

    def as_dict(self) -> dict:
        """Expose stable structured data without executing or accepting anything."""
        return {"status": self.status, "changed": self.changed, "run_dir": str(self.run_dir),
                "files": [str(path) for path in self.files], "imports": self.imports,
                "import_applicability": self.import_applicability,
                "import_evidence": {"state": self.imported.state, "freshness": self.imported.freshness,
                                    "integrity": self.imported.integrity, "record": str(self.imported.record),
                                    "changes": self.imported.changes, "outputs": self.imported.outputs},
                "composition_evidence": {"state": self.accepted.state, "freshness": self.accepted.freshness,
                                         "integrity": self.accepted.integrity, "record": str(self.accepted.record),
                                         "changes": self.accepted.changes, "inputs": self.accepted.inputs},
                "top_ports": self.top_ports,
                "rtl_generation": "GENERATED" if self.generated.state == "RECORDED" else "NOT_RUN",
                "generation_evidence": {"state": self.generated.state, "freshness": self.generated.freshness,
                                        "integrity": self.generated.integrity, "record": str(self.generated.record),
                                        "changes": self.generated.changes, "outputs": self.generated.outputs},
                "qualification": "NOT_RUN"}


class SocTask(InternalTask[SocResult]):
    """Manage authored composition and resolved release inputs, never other producers."""

    def __init__(self, request: SocRequest):
        """Locate the selected run and owned paths without writing files."""
        self.request = request
        if request.run_dir is not None:
            safe_path(request.run_dir)
        self.config = Configuration(request.run_dir)
        self.run_dir = safe_path(self.config.run_dir)
        self.directory = self.run_dir / "design/soc"
        self.soc = self.directory / "soc.hjson"
        self.xbar = self.directory / "xbar.hjson"
        self.imports = self.directory / "imports.json"
        self.dependencies = self.run_dir / "design/rtl/dependencies"

    def setup(self) -> SocResult:
        """Create only editable HJSON; addresses and external wiring remain authored."""
        settings = self.settings()
        for path in (self.soc, self.xbar):
            safe_path(path)
        if any(path.exists() and not path.is_file() for path in (self.soc, self.xbar)):
            raise ValueError("SoC scaffold paths must be regular files")
        if self.soc.is_file() and self.xbar.is_file():
            return self.result("EXISTS", False)
        if self.request.interface not in ("tlul", "reg_iface", "axi_lite", "axi"):
            raise ValueError("select one physical fabric interface for setup")
        if bool(self.request.ips) != bool(self.request.host):
            raise ValueError("--ip and --host must be provided together for the UART example profile")
        interface = self.request.interface
        domain = settings["clock_domains"][0]
        clock, reset = domain["clock"], domain["reset"]
        xbar = {"schema": 1, "name": "main", "type": "xbar", "protocol": interface,
                "clock": clock, "reset": reset, "clock_connections": {clock: domain["name"]},
                "reset_connections": {reset: domain["name"]}, "addr_width": 32, "data_width": 32,
                "nodes": [], "connections": {}, "unmapped_access": "error", "max_outstanding": 1}
        if interface == "axi":
            if self.request.ips or self.request.host:
                raise ValueError("AXI memory scaffold uses authored external hosts, not --ip/--host")
            # Native memory example with an external master; no assumed CPU or IP.
            soc = {"schema": 1, "instances": [], "external_hosts": ["host0"],
                   "memories": ["ram0"], "lite_devices": []}
            xbar.update(addr_width=64, data_width=64, id_width=4, user_width=1, max_outstanding=4,
                        nodes=[{"name": "host0", "type": "host", "endpoint": "host0.axi", "pipeline": False},
                               {"name": "ram0", "type": "device", "endpoint": "ram0.axi", "pipeline": False,
                                "addr_range": [{"base_addr": "EDIT", "size_byte": "EDIT"}]}],
                        connections={"host0": ["ram0"]})
            return self.write_scaffold(soc, xbar)
        if not self.request.ips:
            # Generic authored starting point: no assumed IP, host or address map.
            soc = {"schema": 1, "instances": [], "memories": [], "roms": []}
            return self.write_scaffold(soc, xbar)
        # Preserve the explicit UART demonstration profile used by existing workflows.
        instances, nodes, names, devices = [], [], set(), []
        host_node = self.request.host + "_host"
        for selection in self.request.ips:
            match = re.fullmatch(r"([^=]+)=([^/]+)/([^/]+)", selection)
            if match is None:
                raise ValueError(f"invalid IP selection: {selection!r}")
            name, ip, version = match.groups()
            identifier(name, "instance name")
            identifier(ip, "release name")
            if not re.fullmatch(VERSION, version) or name in names:
                raise ValueError(f"invalid version or duplicate instance: {selection}")
            names.add(name)
            is_host = name == self.request.host
            if is_host and ip != "uart":
                raise ValueError("the initial host profile requires the UART package")
            endpoints = [{"name": "csr", "type": "device", "protocol": interface, "connected": not is_host}]
            if is_host:
                endpoints.insert(0, {"name": "host", "type": "host", "protocol": "req_rsp"})
            instances.append({"name": name, "source": {"type": "package", "name": ip, "version": version},
                              "interface": interface, "domain": domain["name"],
                              "parameters": {"EnableHost": 1} if is_host else {},
                              "endpoints": endpoints, "ports": {}})
            node = {"name": host_node if is_host else name, "type": "host" if is_host else "device",
                    "endpoint": f"{name}.{'host' if is_host else 'csr'}", "pipeline": False}
            if not is_host:
                node["addr_range"] = [{"base_addr": "EDIT", "size_byte": "EDIT"}]
                devices.append(name)
            nodes.append(node)
        if self.request.host not in names or len(devices) < (2 if interface == "tlul" else 1) or host_node in devices:
            raise ValueError("setup requires a unique UART host and the required number of devices (TL-UL: 2, RegIface: 1)")
        soc = {"schema": 1, "instances": instances}
        xbar.update(nodes=nodes, connections={host_node: devices})
        return self.write_scaffold(soc, xbar)

    def write_scaffold(self, soc: dict, xbar: dict) -> SocResult:
        """Publish the two authored documents without overwriting existing files."""
        # Render both files before publishing either. No import or acceptance here.
        text = (templates.render("design/soc/soc.hjson.j2", document=json.dumps(soc, indent=2)),
                templates.render("design/soc/interconnect/xbar.hjson.j2", document=json.dumps(xbar, indent=2)))
        self.directory.mkdir(parents=True, exist_ok=True)
        written = []
        try:
            for path, content in zip((self.soc, self.xbar), text):
                if path.is_file():
                    continue
                with path.open("x", encoding="utf-8") as stream:
                    written.append(path)
                    stream.write(content)
        except OSError:
            for path in written:
                path.unlink()
            raise
        return self.result("CREATED" if written else "EXISTS", bool(written))

    def validate(self) -> SocResult:
        """Accept current composition only against an intact, matching import snapshot."""
        settings = self.settings(accepted=True)
        composition = Composition.parse(read_hjson(self.soc), settings)
        topology = Topology.parse(read_hjson(self.xbar), composition, settings)
        imported = self.evidence("design/soc/import")
        if (imported.state, imported.freshness, imported.integrity) != ("RECORDED", "CLEAN", "VERIFIED"):
            raise ValueError("no clean, verified SoC import; run fx soc --import explicitly")
        data = self.read_imports(imported)
        if data is None:
            raise ValueError("missing verified import metadata")
        ports = validate_bindings(composition, topology, data, settings)
        xbar_module = f"xbar_{topology.name}"
        if (settings["name"] in data["definitions"] or xbar_module in data["definitions"] or
                settings["name"] == xbar_module or any(i.name == xbar_module for i in composition.instances) or
                set(ports) & {f"u_{name}" for name in (xbar_module, *(i.name for i in composition.instances))}):
            raise ValueError("SoC identifiers collide with imported or generated identifiers")
        # Accept exact current authored inputs, imported files and the import seal.
        config_record = self.evidence("config").record
        paths = {path.relative_to(self.run_dir).as_posix(): safe_path(path) for path in
                 (self.config.path, config_record, config_record.with_suffix(".sha256"),
                  self.soc, self.xbar, imported.record, imported.record.with_suffix(".sha256"))}
        rom_images(self.directory, composition, topology)
        paths.update({path.relative_to(self.run_dir).as_posix(): safe_path(path)
                      for path in (self.directory / f"{name}.hex" for name in composition.roms)})
        paths.update({name: safe_path(self.run_dir / name) for name in imported.outputs})
        accepted = EvidenceStore(self.run_dir).publish("accept", "design/soc", paths)
        if (accepted.state, accepted.freshness, accepted.integrity) != ("ACCEPTED", "CLEAN", "VERIFIED"):
            raise ValueError("composition acceptance did not produce a clean, verified record")
        return self.result("VALIDATED", True, ports)

    def run(self) -> SocResult:
        """Dispatch exactly one explicitly requested operation."""
        action = self.request.action
        if action == "setup":
            return self.setup()
        if action == "import":
            return self.import_releases()
        if action == "validate":
            return self.validate()
        if action == "run":
            return self.generate_rtl()
        if action in ("summary", "show"):
            return self.result("READ", False)
        raise ValueError(f"unsupported SoC action: {action}")

    def import_releases(self) -> SocResult:
        """Resolve selected packages, materialize their verified closure and record Evidence."""
        settings = self.settings(accepted=True)
        if self.request.library is None:
            raise ValueError("--import requires an explicit --library")
        composition = Composition.parse(read_hjson(self.soc), settings)
        with tempfile.TemporaryDirectory(prefix=".soc-release-", dir=self.run_dir) as temporary:
            resolver = ReleaseResolver(self.request.library, repository_root(self.request.project_root),
                                       Path(temporary))
            data = resolver.resolve(composition)
            data["definitions"] = dict(sorted(resolver.definitions.items()))
            self.materialize_import(data, resolver)
        return self.result("IMPORTED", True)

    def materialize_import(self, data: dict, resolver: ReleaseResolver) -> None:
        """Publish a resolved source set and its shared Evidence, retaining previous files on failure."""
        # Never replace unrelated or tampered generated directories by guessing ownership.
        for path in (self.imports, self.dependencies, self.dependencies.parent):
            safe_path(path)
        previous = self.evidence("design/soc/import")
        present = self.dependencies.exists() or self.imports.exists()
        if present:
            if (previous.state, previous.freshness, previous.integrity) != ("RECORDED", "CLEAN", "VERIFIED"):
                raise ValueError("existing import is not clean and verified; preserve it and resolve the conflict explicitly")
            self.read_imports(previous)
        elif previous.integrity != "MISSING":
            raise ValueError("import Evidence exists without its complete output set")
        # Reject unsafe Evidence destinations before publication.
        for path in (previous.record, previous.record.with_suffix(".sha256")):
            safe_path(path)
            if path.exists() and not path.is_file():
                raise ValueError(f"unsafe import Evidence destination: {path}")
        self.dependencies.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".soc-import-", dir=self.run_dir) as temporary:
            staging = Path(temporary)
            new = staging / "dependencies"
            new.mkdir()
            for name, (source, digest) in sorted(resolver.files.items()):
                target = new / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(safe_path(source), target)
                if EvidenceStore.sha256(target) != digest:
                    raise ValueError(f"dependency changed during import: {source}")
            metadata = staging / "imports.json"
            metadata.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            # Atomically publish the prepared closure. On filesystem failure restore the previous files.
            old = staging / "previous"
            old.mkdir()
            # Preserve the shared record and seal as opaque bytes for rollback;
            # only EvidenceStore creates or verifies a new record.
            record_paths = (previous.record, previous.record.with_suffix(".sha256"))
            for path in record_paths:
                if path.exists():
                    shutil.copyfile(path, old / path.name)
            moved, published = [], []
            try:
                for target, source in ((self.dependencies, new), (self.imports, metadata)):
                    if target.exists():
                        backup = old / target.name
                        os.rename(target, backup)
                        moved.append((backup, target))
                    os.rename(source, target)
                    published.append(target)
                outputs = {self.imports.relative_to(self.run_dir).as_posix(): self.imports}
                outputs.update({(self.dependencies / name).relative_to(self.run_dir).as_posix():
                                self.dependencies / name for name in resolver.files})
                recorded = EvidenceStore(self.run_dir).publish("record", "design/soc/import", {}, outputs=outputs)
                if (recorded.state, recorded.freshness, recorded.integrity) != ("RECORDED", "CLEAN", "VERIFIED"):
                    raise ValueError("import did not produce a clean, verified record")
            except (OSError, ValueError):
                for target in reversed(published):
                    os.rename(target, staging / ("rejected-" + target.name))
                for backup, target in reversed(moved):
                    os.rename(backup, target)
                for path in record_paths:
                    backup = old / path.name
                    if backup.exists():
                        os.replace(backup, path)
                    else:
                        path.unlink(missing_ok=True)
                raise

    def generate_rtl(self) -> SocResult:
        """Generate the selected crossbar and integration top from accepted inputs."""
        accepted = self.evidence("design/soc")
        if (accepted.state, accepted.freshness, accepted.integrity) != ("ACCEPTED", "CLEAN", "VERIFIED"):
            raise ValueError("SoC composition is not clean and accepted; run fx soc --validate explicitly")
        hasher = EvidenceStore(self.run_dir)
        inputs = {name: self.run_dir / name for name in accepted.inputs}
        for path in (accepted.record, accepted.record.with_suffix(".sha256")):
            inputs[path.relative_to(self.run_dir).as_posix()] = path
        snapshot = hasher.fingerprint(inputs)
        if any(snapshot[name] != digest for name, digest in accepted.inputs.items()):
            raise ValueError("accepted SoC inputs changed before generation")
        settings = self.settings(accepted=True)
        composition = Composition.parse(read_hjson(self.soc), settings)
        topology = Topology.parse(read_hjson(self.xbar), composition, settings)
        data = self.read_imports(self.evidence("design/soc/import"))
        if data is None:
            raise ValueError("missing clean, verified SoC import")
        ports = validate_bindings(composition, topology, data, settings)
        interface = topology.protocol
        project = safe_path(repository_root(self.request.project_root))
        generator = FabricGenerator(self.run_dir, project, topology, settings)
        images = rom_images(self.directory, composition, topology)
        top = generator.render_top(composition, ports, images)
        variant = safe_path(self.run_dir / "design/rtl/interfaces" / interface)
        # Keep RTL in design and technical inputs/diagnostics in workspace metadata.
        metadata = safe_path(Workspace(self.run_dir).metadata / "soc" / interface)
        seed = safe_path(Workspace(self.run_dir).metadata / "rtl" / interface / "inputs.f")
        logs = safe_path(Workspace(self.run_dir).metadata / "soc/logs")
        destinations = (variant / f"{settings['name']}.sv", variant / "xbar", metadata, seed)
        previous = self.evidence("design/soc/generation")
        for path in (*destinations, previous.record, previous.record.with_suffix(".sha256")):
            safe_path(path)
        existing = {p.relative_to(self.run_dir).as_posix() for target in destinations
                    for p in ([target] if not target.is_dir() else target.rglob("*"))
                    if safe_path(p).is_file()}
        if any(p.exists() for p in destinations) or previous.integrity != "MISSING":
            if not self.request.force:
                raise FileExistsError("SoC RTL already exists; use --run --force to regenerate")
            # Attempt logs are append-only and not replaced by regeneration.
            previous_logs = {name for name in previous.outputs
                             if (self.run_dir / name).parent == logs}
            if (previous.state != "RECORDED" or previous.integrity != "VERIFIED" or
                    len(previous_logs) != 1 or existing | previous_logs != set(previous.outputs) or
                    set(previous.changes) & set(previous.outputs)):
                raise ValueError("generated RTL has missing, modified, untracked or old-layout outputs; "
                                 "preserve them and use a clean workspace or resolve explicitly")
        variant.mkdir(parents=True, exist_ok=True)
        # Keep each native attempt log, including a failed producer invocation.
        logs.mkdir(parents=True, exist_ok=True)
        seed.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".soc-gen-", dir=variant) as temporary:
            stage = Path(temporary)
            xbar = stage / "xbar"
            xbar.mkdir()
            staged_metadata = stage / metadata.name
            staged_metadata.mkdir()
            generated_names, provenance, native_log = generator.generate(stage, staged_metadata, logs)
            (staged_metadata / "provenance.json").write_text(json.dumps(provenance, indent=2) + "\n",
                                                            encoding="utf-8")
            (stage / destinations[0].name).write_text(top, encoding="utf-8")
            # The optional Filelist input is a generic run-relative source seed,
            # not a final closure. Slang resolves new fabric dependencies.
            lines = [*(f"+incdir+design/rtl/dependencies/{name}" for name in data["include_dirs"]),
                     *(f"design/rtl/dependencies/{name}" for name in data["sources"]),
                     *(f"design/rtl/interfaces/{interface}/xbar/{name}" for name in generated_names)]
            (stage / seed.name).write_text("\n".join(lines) + "\n", encoding="utf-8")
            if hasher.fingerprint(inputs) != snapshot:
                raise ValueError("accepted SoC inputs changed during generation")
            # Replace only the generator-owned file set, retaining prior bytes
            # if publication or Evidence recording fails.
            backup = stage / "previous"
            backup.mkdir()
            records = (previous.record, previous.record.with_suffix(".sha256"))
            for path in records:
                if path.exists():
                    shutil.copyfile(path, backup / path.name)
            moved, published = [], []
            try:
                for target in destinations:
                    if target.exists():
                        old = backup / target.name
                        os.rename(target, old)
                        moved.append((old, target))
                    os.rename(stage / target.name, target)
                    published.append(target)
                outputs = {p.relative_to(self.run_dir).as_posix(): p for target in destinations
                           for p in ([target] if target.is_file() else target.rglob("*")) if p.is_file()}
                native_log = safe_path(native_log)
                outputs[native_log.relative_to(self.run_dir).as_posix()] = native_log
                recorded = EvidenceStore(self.run_dir).publish("record", "design/soc/generation", inputs, outputs)
                if ((recorded.state, recorded.freshness, recorded.integrity) != ("RECORDED", "CLEAN", "VERIFIED")
                        or recorded.inputs != snapshot):
                    raise ValueError("generation did not record the exact accepted SoC inputs")
            except (OSError, ValueError):
                for target in reversed(published):
                    os.rename(target, stage / target.name)
                for old, target in reversed(moved):
                    os.rename(old, target)
                for path in records:
                    if (backup / path.name).exists():
                        os.replace(backup / path.name, path)
                    else:
                        path.unlink(missing_ok=True)
                raise
        return self.result("GENERATED", True, ports)

    def settings(self, *, accepted: bool = False) -> dict:
        """Read the existing Config contract and require acceptance when consumed."""
        settings = self.config.read()
        if settings.get("kind") != "soc":
            raise ValueError("SoC requires Config kind=soc")
        identifier(settings["name"], "SoC top name")
        domains = settings.get("clock_domains", [])
        if len(domains) != 1 or domains[0].get("reset_polarity") != "active_low":
            raise ValueError("declare one active-low clock/reset domain in settings.json")
        if accepted:
            evidence = self.evidence("config")
            if (evidence.state, evidence.freshness, evidence.integrity) != ("ACCEPTED", "CLEAN", "VERIFIED"):
                raise ValueError("Config is not accepted; run fx config --validate explicitly")
        return settings

    def evidence(self, stage: str) -> EvidenceEntry:
        """Inspect one shared Evidence record without changing its state."""
        return EvidenceStore(self.run_dir).inspect_one(stage)

    def read_imports(self, evidence: EvidenceEntry) -> dict | None:
        """Read only sealed import metadata and reject untracked dependency additions."""
        if (evidence.state, evidence.freshness, evidence.integrity) != ("RECORDED", "CLEAN", "VERIFIED"):
            return None
        data = json.loads(safe_path(self.imports).read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("files"), dict):
            raise ValueError("invalid SoC import metadata")
        root = safe_path(self.dependencies)
        expected = {self.imports.relative_to(self.run_dir).as_posix(),
                    *(safe_path(root / name).relative_to(self.run_dir).as_posix() for name in data["files"])}
        expected_dirs = {parent.relative_to(root).as_posix() for name in data["files"]
                         for parent in (root / name).parents if parent != root and parent.is_relative_to(root)}
        actual, directories = set(), set()
        for path in root.rglob("*"):
            safe_path(path)
            if path.is_dir():
                directories.add(path.relative_to(root).as_posix())
            else:
                if not path.is_file():
                    raise ValueError(f"unsafe dependency entry: {path}")
                actual.add(path.relative_to(root).as_posix())
        if (set(data["files"]) != actual or directories != expected_dirs or
                set(evidence.outputs) != expected or any(
                evidence.outputs[(root / name).relative_to(self.run_dir).as_posix()] != digest
                for name, digest in data["files"].items())):
            raise ValueError("untracked or inconsistent SoC dependency inventory")
        return data

    def result(self, status: str, changed: bool, top_ports: dict | None = None) -> SocResult:
        """Build a read-only result from current stage-owned evidence and paths."""
        imported = self.evidence("design/soc/import")
        accepted = self.evidence("design/soc")
        data = self.read_imports(imported)
        files = tuple(path for path in (self.soc, self.xbar, self.imports) if safe_path(path).is_file())
        generated = self.evidence("design/soc/generation")
        files += tuple(self.run_dir / name for name in generated.outputs)
        applicability = "UNAVAILABLE"
        if data is not None:
            # Import integrity is independent of whether the current authored
            # component selection still matches the verified snapshot.
            try:
                composition = Composition.parse(read_hjson(self.soc), self.settings())
            except (ValueError, FileNotFoundError, TypeError, KeyError):
                applicability = "UNKNOWN"
            else:
                applicability = ("MATCHED" if data["selections"] == composition.selections()
                                 else "REIMPORT_REQUIRED")
        return SocResult(status, changed, self.run_dir, files, data, imported, accepted,
                         generated, top_ports, applicability)
