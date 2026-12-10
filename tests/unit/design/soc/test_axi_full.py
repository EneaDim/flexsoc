"""Validate the authored native AXI memory contract and generated interface."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import json

import pytest

from flexsoc.tasks.design.soc.composition import Composition
from flexsoc.tasks.design.soc.interconnect.axi_gen import full_ports, render_crossbar, render_top
from flexsoc.tasks.design.soc.interconnect.topology import Topology

FIXTURE = TEST_REPOSITORY / "tests" / "fixtures/soc/axi_memory"


@pytest.fixture
def authored():
    """Load the real processorless system fixture."""
    return tuple(json.loads((FIXTURE / name).read_text()) for name in ("settings.json", "soc.hjson", "xbar.hjson"))


@pytest.mark.parametrize("width", (32, 64))
def test_axi_full_render(authored, width):
    """Generate real native types, sparse routes, cuts, memory and bridge."""
    settings, soc, xbar = authored
    xbar.update(addr_width=width, data_width=width)
    xbar["nodes"][0]["pipeline"] = True
    composition = Composition.parse(soc, settings)
    topology = Topology.parse(xbar, composition, settings)
    ports = full_ports(composition, topology)
    assert ports["cpu_awaddr"] == {"direction": "In", "width": width}
    assert ports["cpu_rdata"] == {"direction": "Out", "width": width}
    assert ports["peripheral_awvalid"] == {"direction": "Out", "width": 1}
    assert ports["peripheral_bvalid"] == {"direction": "In", "width": 1}
    assert ports["cpu_awid"]["width"] == 4
    generated = render_crossbar(topology, settings)
    assert "DeviceIdWidth = HostIdWidth + $clog2(2)" in generated["axi_main_pkg.sv"]
    assert "2'b01" in generated["xbar_main.sv"] and "2'b11" in generated["xbar_main.sv"]
    assert "u_cut_cpu" in generated["xbar_main.sv"] and "u_cut_dma" not in generated["xbar_main.sv"]
    rtl = render_top(composition, topology, settings, ports)
    assert "axi_to_detailed_mem" in rtl and "axi_to_axi_lite" in rtl
    assert f"soc_memory #(.DataWidth(DataWidth), .Words({0x10000 // (width // 8)}))" in rtl
    assert "RESP_SLVERR" in rtl and "BURST_INCR" in rtl
    assert ".addr_i(ram_addr[" in rtl and ".be_i(ram_strb)" in rtl
    assert "always_ff" not in rtl


@pytest.mark.parametrize("case", ("duplicate", "no_memory", "mixed", "wrong_protocol", "width", "id", "outstanding", "small", "overlap", "unreachable", "fifo", "overflow"))
def test_axi_full_rejects_invalid_intent(authored, case):
    """Reject ambiguous profiles and unsupported address or protocol options."""
    settings, soc, xbar = authored
    if case == "duplicate":
        soc["memories"].append("cpu")
    elif case == "no_memory":
        soc["memories"] = []
    elif case == "mixed":
        soc["instances"] = [{}]
    elif case == "wrong_protocol":
        xbar["protocol"] = "axi_lite"
    elif case == "width":
        xbar["data_width"] = 128
    elif case == "id":
        xbar["id_width"] = 0
    elif case == "outstanding":
        xbar["max_outstanding"] = 0
    elif case == "small":
        xbar["nodes"][2]["addr_range"][0]["size_byte"] = "0x10"
    elif case == "overlap":
        xbar["nodes"][3]["addr_range"][0]["base_addr"] = "0x80000000"
    elif case == "unreachable":
        xbar["connections"]["cpu"] = ["ram"]
    elif case == "fifo":
        xbar["nodes"][0].update(pipeline=True, req_fifo_pass=True)
    else:
        xbar["nodes"][2]["addr_range"][0]["base_addr"] = "0xffffffffffff0000"
    with pytest.raises(ValueError):
        Topology.parse(xbar, Composition.parse(soc, settings), settings)
