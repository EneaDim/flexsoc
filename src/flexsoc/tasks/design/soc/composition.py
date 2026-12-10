"""Strict authored SoC composition and selected release identities."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


IDENTIFIER = r"[A-Za-z_][A-Za-z0-9_]*"
VERSION = r"[0-9]+\.[0-9]+\.[0-9]+"
HOST_PORTS = {"req_o": ("Out", "logic"), "gnt_i": ("In", "logic"),
              "addr_o": ("Out", "logic[31:0]"), "we_o": ("Out", "logic"),
              "wdata_o": ("Out", "logic[31:0]"), "be_o": ("Out", "logic[3:0]"),
              "valid_i": ("In", "logic"), "rdata_i": ("In", "logic[31:0]"),
              "err_i": ("In", "logic")}
WRITE_PORTS = {"we_o", "wdata_o", "be_o"}


def identifier(value: object, label: str) -> str:
    """Require a safe, unescaped SystemVerilog identifier."""
    if not isinstance(value, str) or not re.fullmatch(IDENTIFIER, value):
        raise ValueError(f"invalid {label}: {value!r}")
    return value


def fields(value: object, required: set[str], optional: set[str], label: str) -> dict:
    """Reject missing and unknown fields instead of silently ignoring options."""
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object")
    missing, extra = required - value.keys(), value.keys() - required - optional
    if missing or extra:
        raise ValueError(f"{label}: missing {sorted(missing)}, unsupported {sorted(extra)}")
    return value


def safe_path(path: Path) -> Path:
    """Return an absolute path without traversing symbolic links."""
    path = path.expanduser().absolute()
    if '..' in path.parts or any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError(f"unsafe path: {path}")
    return path


def read_hjson(path: Path) -> dict:
    """Decode the pinned HJSON grammar and reject duplicate keys at every level."""
    try:
        import hjson
    except ImportError as exc:
        raise ValueError("SoC requires the project's pinned hjson==3.1.0 dependency") from exc

    def unique(pairs: list[tuple[str, object]]) -> dict:
        """Preserve authored ordering while refusing ambiguous duplicate keys."""
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate HJSON key {key!r} in {path}")
            result[key] = value
        return result

    value = hjson.loads(safe_path(path).read_text(encoding="utf-8"), object_pairs_hook=unique)
    if not isinstance(value, dict):
        raise ValueError(f"expected HJSON object: {path}")
    return value


@dataclass(frozen=True)
class Endpoint:
    """Name one explicitly connected or inactive hardware endpoint."""

    name: str
    role: str
    protocol: str
    connected: bool
    ports: dict[str, str] | None = None
    instruction: bool = False

    def host_ports(self) -> dict[str, str]:
        """Return canonical-to-component names for a native request/response host."""
        names = HOST_PORTS.keys() - WRITE_PORTS if self.instruction else HOST_PORTS.keys()
        return self.ports if self.ports is not None else {name: name for name in HOST_PORTS if name in names}


@dataclass(frozen=True)
class Instance:
    """Select an immutable IP release, its variant and top-level bindings."""

    name: str
    ip: str
    version: str
    interface: str
    domain: str
    parameters: dict[str, int]
    endpoints: tuple[Endpoint, ...]
    ports: dict[str, str]

    source_type: str = "package"

    def selection(self) -> dict:
        """Describe import dependencies independently of wiring and addresses."""
        return {"name": self.name, "ip": self.ip, "version": self.version,
                "interface": self.interface, "parameters": self.parameters,
                **({"source": self.source_type} if self.source_type != "package" else {})}


@dataclass(frozen=True)
class Composition:
    """Represent the first supported single-domain package composition."""

    instances: tuple[Instance, ...]
    external_hosts: tuple[str, ...] = ()
    memories: tuple[str, ...] = ()
    lite_devices: tuple[str, ...] = ()
    roms: tuple[str, ...] = ()

    @classmethod
    def parse(cls, document: dict, settings: dict) -> Composition:
        """Validate authored structure before touching releases or generated files."""
        fields(document, {"schema", "instances"}, {"external_hosts", "memories", "lite_devices", "roms"}, "soc")
        if type(document["schema"]) is not int or document["schema"] != 1:
            raise ValueError("unsupported SoC schema")
        domains = settings.get("clock_domains", [])
        if len(domains) != 1 or domains[0].get("reset_polarity") != "active_low":
            raise ValueError("initial SoC profile requires one explicit active-low reset domain")
        if settings.get("kind") != "soc":
            raise ValueError("SoC requires Config kind=soc")
        entries = document["instances"]
        native = []
        for field in ("external_hosts", "memories", "lite_devices", "roms"):
            entries_for_field = document.get(field, [])
            if not isinstance(entries_for_field, list):
                raise ValueError(f"{field} must be an array")
            native.append(tuple(identifier(name, field) for name in entries_for_field))
        native_names = [name for group in native for name in group]
        if len(set(native_names)) != len(native_names):
            raise ValueError("duplicate native component name")
        if not isinstance(entries, list) or (not entries and not native_names):
            raise ValueError("composition must contain instances or native components")
        if native[0] and (entries or not native[1] or native[3]):
            raise ValueError("AXI memory profile requires external hosts and RAM without package/ROM integration")
        if not native[0] and native[2]:
            raise ValueError("AXI-Lite external devices require the AXI Full profile")
        instances, names = [], set()
        for entry in entries:
            fields(entry, {"name", "source", "interface", "domain", "endpoints", "ports"},
                   {"parameters"}, "instance")
            name = identifier(entry["name"], "instance name")
            if name in names or name in native_names:
                raise ValueError(f"duplicate instance: {name}")
            names.add(name)
            source = fields(entry["source"], {"type", "name", "version"}, set(), f"{name} source")
            ip = identifier(source["name"], "release name")
            source_type = source["type"]
            version = source["version"]
            if source_type == "package":
                pattern = VERSION
            elif source_type == "vendor" and ip == "ibex":
                pattern = r"[0-9a-f]{40}"
            else:
                raise ValueError("unsupported component source")
            if not isinstance(version, str) or not re.fullmatch(pattern, version):
                raise ValueError(f"invalid release version: {version!r}")
            if entry["interface"] not in ("tlul", "reg_iface", "axi_lite") or entry["domain"] != domains[0]["name"]:
                raise ValueError(f"{name}: only TL-UL/RegIface/AXI4-Lite and the configured single domain are supported")
            parameters = entry.get("parameters", {})
            if not isinstance(parameters, dict):
                raise ValueError(f"{name}: parameters must be an object")
            for key, value in parameters.items():
                identifier(key, "parameter")
                if type(value) is not int or value < 0:
                    raise ValueError(f"{name}: parameter values must be nonnegative integers")
            endpoints = entry["endpoints"]
            if not isinstance(endpoints, list) or not endpoints:
                raise ValueError(f"{name}: endpoints must be a nonempty array")
            resolved, endpoint_names = [], set()
            for endpoint in endpoints:
                fields(endpoint, {"name", "type", "protocol"}, {"connected", "ports", "instruction"}, f"{name} endpoint")
                key = identifier(endpoint["name"], "endpoint name")
                role, protocol = endpoint["type"], endpoint["protocol"]
                connected = endpoint.get("connected", True)
                if (key in endpoint_names or type(connected) is not bool or
                        (role, protocol) not in (("host", "req_rsp"), ("device", entry["interface"])) or
                        (role == "host" and not connected)):
                    raise ValueError(f"{name}: invalid or duplicate endpoint {key}")
                instruction = endpoint.get("instruction", False)
                mapping = endpoint.get("ports")
                if type(instruction) is not bool or (instruction and role != "host"):
                    raise ValueError(f"{name}.{key}: instruction endpoint requires a request/response host")
                if mapping is not None:
                    expected_ports = HOST_PORTS.keys() - WRITE_PORTS if instruction else HOST_PORTS.keys()
                    if role != "host" or not isinstance(mapping, dict) or set(mapping) != expected_ports:
                        raise ValueError(f"{name}.{key}: invalid host port map")
                    for port in mapping.values():
                        identifier(port, "native port")
                    if len(set(mapping.values())) != len(mapping):
                        raise ValueError(f"{name}.{key}: duplicate native port")
                endpoint_names.add(key)
                resolved.append(Endpoint(key, role, protocol, connected, mapping, instruction))
            ports = entry["ports"]
            if not isinstance(ports, dict):
                raise ValueError(f"{name}: ports must be an object")
            for port, binding in ports.items():
                identifier(port, "port name")
                if not isinstance(binding, str) or not binding:
                    raise ValueError(f"{name}.{port}: expected explicit top signal or constant")
            instances.append(Instance(name, ip, version, entry["interface"], entry["domain"],
                                      dict(parameters), tuple(resolved), dict(ports), source_type))
        return cls(tuple(instances), *native)

    def selections(self) -> list[dict]:
        """Return deterministic instance selections for import comparison."""
        return [instance.selection() for instance in sorted(self.instances, key=lambda item: item.name)] + [
            {"name": name, "source": kind} for kind, group in (("external_host", self.external_hosts),
              ("memory", self.memories), ("lite_device", self.lite_devices), ("rom", self.roms)) for name in sorted(group)]
