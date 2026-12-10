"""Render native PULP AXI fabrics, package integration and the AXI memory profile."""
from __future__ import annotations

from flexsoc.tasks.design.soc.composition import Composition
from flexsoc.tasks.design.soc.interconnect.bindings import (
    bind_instances, host_adapters, memory_instances, native_hosts, native_memories,
)
from flexsoc.tasks.design.soc.interconnect.topology import Topology
from flexsoc.templates.engine import templates


TEMPLATE = "design/soc/interconnect/axi_lite/"


def render_crossbar(topology: Topology, settings: dict) -> dict[str, str]:
    """Render the native crossbar with protocol-specific types and per-port cuts."""
    if topology.protocol not in ("axi_lite", "axi"):
        raise ValueError("AXI generator requires an AXI topology")
    full = topology.protocol == "axi"
    hosts = [node for node in topology.nodes if node.role == "host"]
    devices = [node for node in topology.nodes if node.role == "device"]
    if not full and any(set(topology.connections[node.name]) != {device.name for device in devices} for node in hosts):
        raise ValueError("AXI4-Lite requires full connectivity")
    rules = [{"index": i, "base": f"{base:016x}", "end": f"{base + size:016x}"}
             for i, node in enumerate(devices) for base, size in node.ranges]
    domain = settings["clock_domains"][0]
    values = dict(xbar=topology.name, nodes=topology.nodes, hosts=hosts, devices=devices,
                  rules=rules, clock=domain["clock"], reset=domain["reset"])
    if full:
        values.update(addr_width=topology.addr_width, data_width=topology.data_width,
                      id_width=topology.id_width, user_width=topology.user_width,
                      max_outstanding=topology.max_outstanding,
                      connectivity=["".join("1" if device.name in topology.connections[host.name] else "0"
                                            for device in reversed(devices)) for host in hosts])
    template = "design/soc/interconnect/axi/" if full else TEMPLATE
    return {f"{topology.protocol}_{topology.name}_pkg.sv": templates.render(template + "package.sv.j2", **values),
            f"xbar_{topology.name}.sv": templates.render(template + "xbar.sv.j2", **values)}


def render_top(composition: Composition, topology: Topology, settings: dict, ports: dict, rom_images: dict | None = None) -> str:
    """Render either the package-based Lite top or the native Full memory top."""
    if topology.protocol != "axi_lite":
        return render_full_top(composition, topology, settings, ports)
    domain = settings["clock_domains"][0]
    hosts = native_hosts(composition, topology)
    by_endpoint = {node.endpoint: node for node in topology.nodes}
    endpoint_wiring, devices = {}, []
    names = {f"u_{instance.name}" for instance in composition.instances}
    signals = {f"axi_{node.name}_{suffix}" for node in topology.nodes for suffix in ("req", "rsp")}
    for host in hosts:
        local = set(host["signals"])
        if signals & local:
            raise ValueError("generated native endpoint signal collision")
        signals.update(local)
    for instance in composition.instances:
        if not any(endpoint.role == "device" for endpoint in instance.endpoints):
            continue
        endpoint = f"{instance.name}.csr"
        node = by_endpoint.get(endpoint)
        endpoint_wiring[endpoint] = {
            "axi_lite_i": f"local_{instance.name}_req" if node else "'0",
            "axi_lite_o": f"local_{instance.name}_rsp" if node else "",
        }
        if node:
            # The validated power-of-two aperture and alignment permit exact local slicing.
            width = node.ranges[0][1].bit_length() - 1
            devices.append(dict(name=instance.name, ip=instance.ip, node=node.name, width=width))
            signals.update((f"local_{instance.name}_req", f"local_{instance.name}_rsp"))
    for host in hosts:
        endpoint_wiring[host["node"].endpoint] = host["native"]
    instances = bind_instances(composition, domain["clock"], domain["reset"], endpoint_wiring)
    memories = native_memories(composition, topology, rom_images)
    memory_names = {f"u_mem_{mem['name']}" for mem in memories}
    memory_names.update(f"u_mem_bridge_{mem['name']}" for mem in memories)
    signals.update(f"reg_{mem['name']}_{suffix}" for mem in memories for suffix in ("req", "rsp"))
    if names & memory_names:
        raise ValueError("component and memory instance identifiers collide")
    names.update(memory_names)
    adapter_names = {f"u_host_adapter_{host['node'].name}" for host in hosts}
    if names & adapter_names:
        raise ValueError("component and host adapter instance identifiers collide")
    names.update(adapter_names)
    xbar_instance = f"u_xbar_{topology.name}"
    if (xbar_instance in names or signals & (names | {xbar_instance}) or
            (signals | names | {xbar_instance}) & (set(ports) | {domain["clock"], domain["reset"]})):
        raise ValueError("authored top ports or instances collide with generated AXI4-Lite identifiers")
    instances = (host_adapters(hosts, topology.protocol, domain["clock"], domain["reset"])
                 + memory_instances(memories, topology.protocol, domain["clock"], domain["reset"])
                 + instances)
    native_signals = {signal: dtype for host in hosts for signal, dtype in host["signals"].items()}
    return templates.render(TEMPLATE + "fabric.sv.j2", top=settings["name"], clock=domain["clock"],
                            reset=domain["reset"], ports=ports, nodes=topology.nodes, xbar=topology.name,
                            instances=instances,
                            native_signals=native_signals, devices=devices, hosts=hosts, memories=memories)


def full_ports(composition: Composition, topology: Topology) -> dict:
    """Describe explicit flat AXI master and same-width Lite device pins."""
    address, data, ident, user = topology.addr_width, topology.data_width, topology.id_width, topology.user_width
    fields = {"aw": {"addr": address, "id": ident, "len": 8, "size": 3, "burst": 2,
                     "lock": 1, "cache": 4, "prot": 3, "qos": 4, "region": 4, "atop": 6, "user": user},
              "w": {"data": data, "strb": data // 8, "last": 1, "user": user},
              "b": {"id": ident, "resp": 2, "user": user},
              "ar": {"addr": address, "id": ident, "len": 8, "size": 3, "burst": 2,
                     "lock": 1, "cache": 4, "prot": 3, "qos": 4, "region": 4, "user": user},
              "r": {"id": ident, "data": data, "resp": 2, "last": 1, "user": user}}
    lite_fields = {"aw": {"addr": address, "prot": 3}, "w": {"data": data, "strb": data // 8},
                   "b": {"resp": 2}, "ar": {"addr": address, "prot": 3}, "r": {"data": data, "resp": 2}}
    result = {}
    for node in topology.nodes:
        prefix = node.endpoint.split(".")[0]
        if prefix in composition.memories:
            continue
        host = node.role == "host"
        for channel, members in (fields if host else lite_fields).items():
            request = channel in ("aw", "w", "ar")
            for field, width in {**members, "valid": 1, "ready": 1}.items():
                is_request = request if field != "ready" else not request
                direction = "In" if is_request == host else "Out"
                signal = f"{prefix}_{channel}{field}"
                if signal in result:
                    raise ValueError(f"duplicate AXI port {signal}")
                result[signal] = {"direction": direction, "width": width}
    return result


def render_full_top(composition: Composition, topology: Topology, settings: dict, ports: dict) -> str:
    """Connect explicit masters to native PULP bridges and a synchronous byte-write RAM."""
    domain = settings["clock_domains"][0]
    hosts, memories, lite = [], [], []
    for node in topology.nodes:
        prefix = node.endpoint.split(".")[0]
        if node.role == "host":
            hosts.append({"name": node.name, "prefix": prefix})
        elif prefix in composition.memories:
            memories.append({"name": node.name, "words": node.ranges[0][1] // (topology.data_width // 8),
                             "offset_bits": node.ranges[0][1].bit_length() - 1})
        else:
            lite.append({"name": node.name, "prefix": prefix})
    internal = [f"axi_{node.name}_{suffix}" for node in topology.nodes for suffix in ("req", "rsp")]
    internal += [f"{device['name']}_{suffix}" for device in memories + lite for suffix in ("req", "rsp")]
    internal += [f"{device['name']}_{suffix}" for device in memories for suffix in
                 ("valid", "write", "rvalid", "addr", "wdata", "rdata", "strb")]
    internal += [f"{device['name']}_lite_{suffix}" for device in lite for suffix in ("req", "rsp")]
    internal += [f"u_xbar_{topology.name}"] + [f"u_{role}_{device['name']}" for device in memories + lite for role in ("guard", "error")]
    internal += [f"u_storage_{device['name']}" for device in memories]
    internal += [f"u_mem_{device['name']}" for device in memories] + [f"u_bridge_{device['name']}" for device in lite]
    if len(set(internal)) != len(internal) or set(internal) & (set(ports) | {domain["clock"], domain["reset"]}):
        raise ValueError("native AXI identifiers collide")
    if ports != full_ports(composition, topology):
        raise ValueError("AXI Full port bindings do not match the selected topology")
    return templates.render("design/soc/interconnect/axi/fabric.sv.j2", top=settings["name"],
                            xbar=topology.name, clock=domain["clock"], reset=domain["reset"], ports=ports,
                            nodes=topology.nodes, hosts=hosts, memories=memories, lite=lite, instances=[], axi_full=True,
                            devices=memories + lite, max_outstanding=topology.max_outstanding,
                            byte_shift=(topology.data_width // 8).bit_length() - 1)
