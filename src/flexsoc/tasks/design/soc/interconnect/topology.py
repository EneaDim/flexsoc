"""Validate the OpenTitan-inspired topology independently of RTL generation."""
from __future__ import annotations

from dataclasses import dataclass

from flexsoc.tasks.design.soc.composition import Composition, Endpoint, fields, identifier


@dataclass(frozen=True)
class Node:
    """Represent one host/device endpoint and its requested buffering and windows."""

    name: str
    role: str
    endpoint: str
    ranges: tuple[tuple[int, int], ...]
    pipeline: bool
    req_fifo_pass: bool
    rsp_fifo_pass: bool


@dataclass(frozen=True)
class Topology:
    """Hold a validated single-clock interconnect topology, without generating RTL."""

    name: str
    protocol: str
    nodes: tuple[Node, ...]
    connections: dict[str, tuple[str, ...]]
    addr_width: int = 32
    data_width: int = 32
    id_width: int = 1
    user_width: int = 1
    max_outstanding: int = 1

    @classmethod
    def parse(cls, document: dict, composition: Composition, settings: dict) -> Topology:
        """Check the supported profile and exact endpoint/connectivity/address contract."""
        fields(document, {"schema", "name", "type", "protocol", "clock", "reset",
                          "clock_connections", "reset_connections", "addr_width", "data_width",
                          "nodes", "connections", "unmapped_access", "max_outstanding"}, {"id_width", "user_width"}, "xbar")
        name = identifier(document["name"], "crossbar name")
        if name != name.lower():
            raise ValueError("Crossbar names must be lowercase")
        protocol = document["protocol"]
        full = protocol == "axi"
        addr_width, data_width = document["addr_width"], document["data_width"]
        outstanding = document["max_outstanding"]
        id_width, user_width = document.get("id_width", 1), document.get("user_width", 1)
        if (type(document["schema"]) is not int or document["schema"] != 1 or
                document["type"] != "xbar" or protocol not in ("tlul", "reg_iface", "axi_lite", "axi") or
                any(type(value) is not int for value in (addr_width, data_width, outstanding, id_width, user_width)) or
                document["unmapped_access"] != "error"):
            raise ValueError("unsupported xbar profile")
        if full:
            if (addr_width not in (32, 64) or data_width not in (32, 64) or
                    not 1 <= id_width <= 8 or not 1 <= user_width <= 8 or not 1 <= outstanding <= 16):
                raise ValueError("AXI requires 32/64-bit address and data, 1..8 ID/user bits and 1..16 outstanding")
        elif ((addr_width, data_width, outstanding) != (32, 32, 1) or
              {"id_width", "user_width"} & document.keys()):
            raise ValueError("TL-UL, RegIface and AXI4-Lite require 32-bit, one outstanding, no ID/user options")
        if full:
            if not composition.external_hosts or composition.instances:
                raise ValueError("AXI Full requires the external-master memory profile")
        elif composition.external_hosts or any(instance.interface != protocol for instance in composition.instances):
            raise ValueError("fabric and device interfaces are incompatible")
        domain = settings["clock_domains"][0]
        clock, reset = domain["clock"], domain["reset"]
        if clock != clock.lower() or reset != reset.lower():
            raise ValueError("Crossbar clock/reset names must be lowercase")
        if (document["clock"] != clock or document["reset"] != reset or
                document["clock_connections"] != {clock: domain["name"]} or
                document["reset_connections"] != {reset: domain["name"]}):
            raise ValueError("xbar clock/reset must bind to the configured single domain")
        endpoints = {f"{i.name}.{e.name}": e for i in composition.instances for e in i.endpoints if e.connected}
        if full:
            endpoints.update({f"{name}.axi": Endpoint("axi", "host", "axi", True)
                              for name in composition.external_hosts})
            endpoints.update({f"{name}.axi": Endpoint("axi", "device", "axi", True)
                              for name in (*composition.memories, *composition.lite_devices)})
        if not full:
            endpoints.update({f"{name}.{protocol}": Endpoint(protocol, "device", protocol, True)
                              for name in (*composition.memories, *composition.roms)})
        entries = document["nodes"]
        if not isinstance(entries, list) or not entries:
            raise ValueError("nodes must be a nonempty array")
        nodes, used, names, windows = [], set(), set(), []
        for entry in entries:
            fields(entry, {"name", "type", "endpoint"}, {"clock", "reset", "pipeline",
                   "req_fifo_pass", "rsp_fifo_pass", "addr_range"}, "xbar node")
            key = identifier(entry["name"], "node name")
            if key != key.lower() or key.startswith(("s1n_", "sm1_", "asf_", "dev_sel_")):
                raise ValueError(f"{key}: reserved or non-lowercase crossbar node name")
            role, endpoint = entry["type"], entry["endpoint"]
            if (not isinstance(endpoint, str) or endpoint not in endpoints or endpoint in used or
                    key in names or role != endpoints[endpoint].role):
                raise ValueError(f"invalid/duplicate node or endpoint: {key}")
            if entry.get("clock", clock) != clock or entry.get("reset", reset) != reset:
                raise ValueError(f"{key}: asynchronous domains are not implemented yet")
            flags = [entry.get(field, False) for field in ("pipeline", "req_fifo_pass", "rsp_fifo_pass")]
            if any(type(flag) is not bool for flag in flags) or (not flags[0] and any(flags[1:])):
                raise ValueError(f"{key}: FIFO passthrough requires an enabled pipeline")
            if protocol != "tlul" and any(flags[1:]):
                raise ValueError(f"{key}: selected fabric does not support TL-UL FIFO passthrough")
            used.add(endpoint)
            names.add(key)
            ranges = []
            if role == "device":
                address = entry.get("addr_range")
                if not isinstance(address, list) or len(address) != 1:
                    raise ValueError(f"{key}: exactly one explicit address window is required")
                row = fields(address[0], {"base_addr", "size_byte"}, set(), f"{key} address")
                try:
                    base, size = (int(row[k], 0) for k in ("base_addr", "size_byte"))
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"{key}: base_addr and size_byte must be integer strings") from exc
                if base < 0 or size < 4 or size & (size - 1) or (protocol == "tlul" and base % 4096) or base % size or base + size > 2**addr_width or (addr_width == 64 and base + size == 2**64):
                    raise ValueError(f"{key}: invalid fabric alignment, window size or address overflow")
                if full and (size < 4096 or (endpoint.split(".")[0] in composition.memories and size > 16 * 1024 * 1024)):
                    raise ValueError(f"{key}: AXI apertures require at least 4 KiB; on-chip RAM is limited to 16 MiB")
                if not full and endpoint.split(".")[0] in (*composition.memories, *composition.roms) and not 4096 <= size <= 1024 * 1024:
                    raise ValueError(f"{key}: native memory size must be 4 KiB..1 MiB")
                ranges.append((base, size))
                windows.append((base, base + size, key))
            elif "addr_range" in entry:
                raise ValueError(f"{key}: host must not declare an address window")
            nodes.append(Node(key, role, endpoint, tuple(ranges), *flags))
        if used != set(endpoints):
            raise ValueError(f"unconnected endpoints: {sorted(set(endpoints) - used)}")
        ordered = sorted(windows)
        for (_, end, previous), (start, _, current) in zip(ordered, ordered[1:]):
            if start < end:
                raise ValueError(f"address overlap: {previous} and {current}")
        hosts = {node.name for node in nodes if node.role == "host"}
        devices = {node.name for node in nodes if node.role == "device"}
        if protocol == "tlul" and len(devices) < 2:
            raise ValueError("TL-UL requires at least two devices: TLGen direct links bypass decode")
        if protocol == "tlul" and len(hosts) > 15:
            raise ValueError("TL-UL socket M1 requires fewer than 16 hosts")
        if not hosts or not devices:
            raise ValueError("interconnect requires at least one host and device")
        connections = document["connections"]
        if not isinstance(connections, dict) or set(connections) != hosts:
            raise ValueError("connections must define every host exactly once")
        for host, targets in connections.items():
            if (not isinstance(targets, list) or any(not isinstance(t, str) for t in targets) or
                    not targets or len(targets) != len(set(targets)) or not set(targets) <= devices or
                    (protocol in ("tlul", "axi_lite") and set(targets) != devices)):
                raise ValueError(f"{host}: invalid or duplicate device connections for the selected profile")
        if set().union(*(set(targets) for targets in connections.values())) != devices:
            raise ValueError("unreachable interconnect device")
        return cls(name, protocol, tuple(nodes), {key: tuple(value) for key, value in connections.items()},
                   addr_width, data_width, id_width, user_width, outstanding)
