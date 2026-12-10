"""Project accepted FlexSoC topology into the native OpenTitan TLGen contract."""
from __future__ import annotations

from flexsoc.tasks.design.soc.composition import Composition
from flexsoc.tasks.design.soc.interconnect.bindings import (
    bind_instances, host_adapters, memory_instances, native_hosts, native_memories,
)
from flexsoc.tasks.design.soc.interconnect.topology import Topology
from flexsoc.templates.engine import templates


def native_config(topology: Topology, settings: dict) -> dict:
    """Preserve exact address windows and independent request/response FIFO intent."""
    domain = settings["clock_domains"][0]
    clock, reset = domain["clock"], domain["reset"]
    nodes = []
    for node in topology.nodes:
        entry = {"name": node.name, "type": node.role, "clock": clock, "reset": reset,
                 "xbar": False, "pipeline": node.pipeline,
                 "req_fifo_pass": node.req_fifo_pass, "rsp_fifo_pass": node.rsp_fifo_pass}
        if node.ranges:
            entry["addr_range"] = [{"base_addr": hex(base), "size_byte": hex(size)}
                                   for base, size in node.ranges]
        nodes.append(entry)
    return {"name": topology.name, "type": "xbar", "clock": clock, "reset": reset,
            "clock_connections": {clock: domain["name"]},
            "reset_connections": {reset: domain["name"]}, "nodes": nodes,
            "connections": {name: list(targets) for name, targets in topology.connections.items()}}


def render_top(composition: Composition, topology: Topology, settings: dict, ports: dict, rom_images: dict | None = None) -> str:
    """Connect native host endpoints and selected CSR devices to TLGen RTL."""
    domain = settings["clock_domains"][0]
    clock, reset = domain["clock"], domain["reset"]
    # Resolve each native endpoint independently; the fabric does not assign
    # special ownership to one privileged host. Each adapter has its own credit.
    signals = {f"tl_{n.name}_{direction}" for n in topology.nodes for direction in ("h2d", "d2h")}
    hosts = native_hosts(composition, topology)
    endpoints = {f"{i.name}.{e.name}": e for i in composition.instances for e in i.endpoints}
    for host in hosts:
        names = set(host["signals"])
        if names & signals:
            raise ValueError("generated TL-UL endpoint signal collision")
        signals.update(names)
    memories = native_memories(composition, topology, rom_images)
    instance_names = {f"u_{i.name}" for i in composition.instances}
    instance_names.add(f"u_xbar_{topology.name}")
    instance_names.update(f"u_host_adapter_{host['node'].name}" for host in hosts)
    instance_names.update(f"u_mem_{mem['name']}" for mem in memories)
    if (signals & instance_names or (signals | instance_names) & (set(ports) | {clock, reset}) or
            len(instance_names) != len(composition.instances) + 1 + len(hosts) + len(memories)):
        raise ValueError("authored top ports or instances collide with generated TL-UL identifiers")
    by_endpoint = {node.endpoint: node for node in topology.nodes}
    endpoint_wiring = {}
    for endpoint, definition in endpoints.items():
        if definition.role != "device":
            continue
        node = by_endpoint.get(endpoint)
        endpoint_wiring[endpoint] = {
            "tl_i": f"tl_{node.name}_h2d" if node else "tlul_pkg::TL_H2D_DEFAULT",
            "tl_o": f"tl_{node.name}_d2h" if node else "",
        }
    for host in hosts:
        endpoint_wiring[host["node"].endpoint] = host["native"]
    instances = bind_instances(composition, clock, reset, endpoint_wiring)
    instances = (host_adapters(hosts, topology.protocol, clock, reset)
                 + memory_instances(memories, topology.protocol, clock, reset)
                 + instances)
    native_signals = {signal: dtype for host in hosts for signal, dtype in host["signals"].items()}
    return templates.render("design/soc/interconnect/tlul/fabric.sv.j2", top=settings["name"], clock=clock, reset=reset,
                            ports=ports, nodes=topology.nodes, xbar=topology.name, instances=instances,
                            native_signals=native_signals,
                            hosts=hosts, memories=memories)
