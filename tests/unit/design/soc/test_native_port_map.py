"""Verify distinct instruction and data ports through the shared binding."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import json

import pytest

from flexsoc.tasks.design.soc.composition import Composition, HOST_PORTS, WRITE_PORTS
from flexsoc.tasks.design.soc.interconnect.topology import Topology
from flexsoc.tasks.design.soc.interconnect import axi_gen, reg_iface_gen, tlul_gen

FIXTURE = TEST_REPOSITORY / "tests/fixtures/soc/uart_tlul_multi"


@pytest.mark.parametrize("interface", ("tlul", "reg_iface", "axi_lite"))
def test_instruction_and_data_ports(interface):
    """Render two native interfaces on one component without CPU-specific RTL."""
    settings = json.loads((FIXTURE.parent / "uart_tlul/settings.json").read_text())
    doc = json.loads((FIXTURE / "soc.hjson").read_text())
    xbar = json.loads((FIXTURE / "xbar.hjson").read_text())
    first, second = doc["instances"][:2]
    first["endpoints"] = [
        {"name": "instruction", "type": "host", "protocol": "req_rsp", "instruction": True,
         "ports": {name: "instr_" + ("rvalid_i" if name == "valid_i" else name)
                   for name in HOST_PORTS if name not in WRITE_PORTS}},
        {"name": "data", "type": "host", "protocol": "req_rsp",
         "ports": {name: "data_" + ("rvalid_i" if name == "valid_i" else name) for name in HOST_PORTS}},
    ]
    doc["instances"].remove(second)
    host_nodes = [node for node in xbar["nodes"] if node["type"] == "host"]
    for node, endpoint in zip(host_nodes, ("instruction", "data")):
        node["endpoint"] = f"uart0.{endpoint}"
    xbar["protocol"] = interface
    for instance in doc["instances"]:
        instance["interface"] = interface
        for endpoint in instance["endpoints"]:
            if endpoint["type"] == "device":
                endpoint["protocol"] = interface
    comp = Composition.parse(doc, settings)
    topology = Topology.parse(xbar, comp, settings)
    rtl = {"tlul": tlul_gen, "reg_iface": reg_iface_gen, "axi_lite": axi_gen}[interface].render_top(comp, topology, settings, {})
    assert ".instr_req_o(" in rtl and ".instr_rvalid_i(" in rtl
    assert ".data_we_o(" in rtl and ".data_rvalid_i(" in rtl
    assert ".instr_we_o(" not in rtl
    assert rtl.count(f"req_rsp_to_{interface} #(") == 2
    assert ".we_i(1'b0)" in rtl and ".be_i(4'b1111)" in rtl
    if interface != "reg_iface":
        assert ".Instruction(1'b1)" in rtl and ".Instruction(1'b0)" in rtl
    assert "always_ff" not in rtl
    # Invalid maps must fail during authored validation, not elaboration.
    first["endpoints"][0]["ports"]["we_o"] = "instr_we_o"
    with pytest.raises(ValueError, match="invalid host port map"):
        Composition.parse(doc, settings)
