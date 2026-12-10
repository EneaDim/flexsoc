"""Elaborate a RegIface crossbar using pinned PULP transaction primitives."""
from __future__ import annotations

from flexsoc.tasks.design.soc.composition import Composition
from flexsoc.tasks.design.soc.interconnect.bindings import (
    bind_instances, host_adapters, memory_instances, native_hosts, native_memories,
)
from flexsoc.tasks.design.soc.interconnect.topology import Topology
from flexsoc.templates.engine import templates


TEMPLATE = "design/soc/interconnect/reg_iface/"


def render_crossbar(topology: Topology, settings: dict) -> dict[str, str]:
    """Build per-host decoders and per-device arbiters only for declared edges."""
    if topology.protocol != "reg_iface":
        raise ValueError("RegIface generator requires a RegIface topology")
    devices = {node.name: node for node in topology.nodes if node.role == "device"}
    hosts = []
    for node in topology.nodes:
        if node.role != "host":
            continue
        targets = topology.connections[node.name]
        rules = [{"index": index, "base": f"{base:09x}", "end": f"{base + size:09x}"}
                 for index, target in enumerate(targets) for base, size in devices[target].ranges]
        hosts.append({"node": node, "targets": targets, "rules": rules,
                      "select_width": max(1, len(targets).bit_length())})
    routes = [{"node": node, "inputs": [(host["node"].name, host["targets"].index(name))
                                        for host in hosts if name in host["targets"]]}
              for name, node in devices.items()]
    domain = settings["clock_domains"][0]
    values = dict(xbar=topology.name, nodes=topology.nodes, hosts=hosts, devices=routes,
                  clock=domain["clock"], reset=domain["reset"])
    return {f"reg_{topology.name}_pkg.sv": templates.render(TEMPLATE + "package.sv.j2", **values),
            f"xbar_{topology.name}.sv": templates.render(TEMPLATE + "xbar.sv.j2", **values)}


def render_top(composition: Composition, topology: Topology, settings: dict, ports: dict, rom_images: dict | None = None) -> str:
    """Bind independent native hosts and typed local CSR ports to the generated fabric."""
    domain = settings["clock_domains"][0]
    hosts = native_hosts(composition, topology)
    by_endpoint = {node.endpoint: node for node in topology.nodes}
    endpoint_wiring, devices = {}, []
    names = {f"u_{instance.name}" for instance in composition.instances}
    signals = {f"reg_{node.name}_{suffix}" for node in topology.nodes for suffix in ("req", "rsp")}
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
            "reg_req_i": f"local_{instance.name}_req" if node else "'0",
            "reg_rsp_o": f"local_{instance.name}_rsp" if node else "",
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
        raise ValueError("authored top ports or instances collide with generated RegIface identifiers")
    instances = (host_adapters(hosts, topology.protocol, domain["clock"], domain["reset"])
                 + memory_instances(memories, topology.protocol, domain["clock"], domain["reset"])
                 + instances)
    native_signals = {signal: dtype for host in hosts for signal, dtype in host["signals"].items()}
    return templates.render(TEMPLATE + "fabric.sv.j2", top=settings["name"], clock=domain["clock"],
                            reset=domain["reset"], ports=ports, nodes=topology.nodes, xbar=topology.name,
                            instances=instances,
                            native_signals=native_signals, devices=devices, hosts=hosts, memories=memories)
