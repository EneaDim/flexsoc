"""Assemble component instances from resolved endpoint port bindings."""
from __future__ import annotations

from flexsoc.tasks.design.soc.composition import Composition, HOST_PORTS
from flexsoc.tasks.design.soc.interconnect.topology import Topology


def bind_instances(composition: Composition, clock: str, reset: str,
                   endpoint_wiring: dict[str, dict[str, str]]) -> list[dict]:
    """Merge clock, endpoint and explicit port bindings without silent overrides.

    Fabric generators supply the protocol-specific connections, including tie-offs
    for inactive endpoints. A component can contribute more than one endpoint;
    the binding step does not depend on its function or master count.
    """
    expected = {f"{instance.name}.{endpoint.name}" for instance in composition.instances
                for endpoint in instance.endpoints}
    if set(endpoint_wiring) != expected:
        raise ValueError(f"unresolved endpoint bindings: missing {sorted(expected - endpoint_wiring.keys())}, "
                         f"unknown {sorted(endpoint_wiring.keys() - expected)}")
    instances = []
    for instance in composition.instances:
        wiring = {"clk_i": clock, "rst_ni": reset}
        # Sort by endpoint name so declaration order cannot change emitted RTL.
        bindings = []
        for endpoint in sorted(instance.endpoints, key=lambda endpoint: endpoint.name):
            binding = endpoint_wiring[f"{instance.name}.{endpoint.name}"]
            if endpoint.ports is not None:
                if set(binding) != set(endpoint.ports):
                    raise ValueError(f"{instance.name}.{endpoint.name}: incomplete host port map")
                binding = {actual: binding[canonical] for canonical, actual in endpoint.ports.items()}
            bindings.append(binding)
        for binding in (*bindings, instance.ports):
            overlap = wiring.keys() & binding.keys()
            if overlap:
                raise ValueError(f"{instance.name}: duplicate port bindings: {sorted(overlap)}")
            wiring.update(binding)
        instances.append({"module": instance.ip, "name": instance.name,
                          "parameters": instance.parameters, "wiring": wiring})
    return instances


def native_hosts(composition: Composition, topology: Topology) -> list[dict]:
    """Resolve each request/response endpoint; write-only fields are tied off for fetches."""
    endpoints = {f"{instance.name}.{endpoint.name}": endpoint
                 for instance in composition.instances for endpoint in instance.endpoints}
    hosts = []
    for node in topology.nodes:
        if node.role != "host":
            continue
        endpoint = endpoints[node.endpoint]
        prefix = f"host_{node.name}"
        native = {port: f"{prefix}_{port[:-2]}" for port in endpoint.host_ports()}
        payload = {**({"we_o": "1'b0", "wdata_o": "32'b0", "be_o": "4'b1111"}
                       if endpoint.instruction else {}), **native}
        hosts.append({"node": node, "native": native, "payload": payload,
                      "signals": {signal: HOST_PORTS[name][1] for name, signal in native.items()},
                      "instruction": endpoint.instruction})
    return hosts


def host_adapters(hosts: list[dict], protocol: str, clock: str, reset: str) -> list[dict]:
    """Instantiate one typed static adapter for each native endpoint."""
    adapters = []
    for host in hosts:
        name, payload = host["node"].name, host["payload"]
        wiring = {"clk_i": clock, "rst_ni": reset}
        wiring.update({port[:-2] + ("_o" if port.endswith("_i") else "_i"): signal
                       for port, signal in payload.items()})
        parameters = {}
        if protocol == "tlul":
            wiring.update(tl_o=f"tl_{name}_h2d", tl_i=f"tl_{name}_d2h")
        else:
            prefix = "reg" if protocol == "reg_iface" else "axi"
            datatype = "reg" if protocol == "reg_iface" else "axi_lite"
            parameters.update(ReqT=f"{datatype}_req_t", RspT=f"{datatype}_rsp_t")
            wiring.update({f"{prefix}_req_o": f"{prefix}_{name}_req",
                           f"{prefix}_rsp_i": f"{prefix}_{name}_rsp"})
        if protocol != "reg_iface":
            parameters["Instruction"] = "1'b1" if host["instruction"] else "1'b0"
        adapters.append({"module": f"req_rsp_to_{protocol}", "name": f"host_adapter_{name}",
                         "parameters": parameters, "wiring": wiring})
    return adapters


def native_memories(composition: Composition, topology: Topology, images: dict | None) -> list[dict]:
    """Resolve native storage parameters and exact accepted firmware words."""
    memories = []
    for node in topology.nodes:
        name = node.endpoint.split(".")[0]
        if name not in (*composition.memories, *composition.roms):
            continue
        rom = name in composition.roms
        words = node.ranges[0][1] // 4
        image = (images or {}).get(name, [])
        if rom and (not image or len(image) > words):
            raise ValueError(f"{name}: missing or oversized ROM image")
        parameters = {"Words": words, "ReadOnly": "1'b1" if rom else "1'b0"}
        if rom:
            # Use a packed constant, with address zero at the least-significant end.
            # This avoids tool-dependent unpacked assignment-pattern elaboration.
            parameters["ImageWords"] = len(image)
            parameters["Image"] = "{\n" + ",\n".join(
                f"      32'h{word}" for word in reversed(image)) + "\n    }"
        memories.append({"name": node.name, "parameters": parameters})
    return memories


def memory_instances(memories: list[dict], protocol: str, clock: str, reset: str) -> list[dict]:
    """Connect common storage endpoints to the selected native device adapter."""
    result = []
    for memory in memories:
        name = memory["name"]
        wiring = {"clk_i": clock, "rst_ni": reset}
        parameters = dict(memory["parameters"])
        if protocol == "tlul":
            module = "soc_tlul_memory"
            wiring.update(tl_i=f"tl_{name}_h2d", tl_o=f"tl_{name}_d2h")
        else:
            module = "soc_reg_memory"
            parameters.update(ReqT="reg_req_t", RspT="reg_rsp_t")
            wiring.update(reg_req_i=f"reg_{name}_req", reg_rsp_o=f"reg_{name}_rsp")
        result.append({"module": module, "name": f"mem_{name}",
                       "parameters": parameters, "wiring": wiring})
    return result
