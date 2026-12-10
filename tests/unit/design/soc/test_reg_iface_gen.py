"""Exercise the shared topology and RegIface elaboration contract."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import copy
import json

import pytest

from flexsoc.tasks.design.soc.composition import Composition
from flexsoc.tasks.design.soc.interconnect.reg_iface_gen import render_crossbar
from flexsoc.tasks.design.soc.interconnect.topology import Topology

FIXTURE = TEST_REPOSITORY / "tests" / "fixtures/soc"


@pytest.mark.parametrize("case", ("single", "sparse", "full", "last_address", "cut"))
def test_reg_iface_topologies(case):
    """Elaborate exact connections, an error target, boundary addresses and cuts."""
    settings = json.loads((FIXTURE / "uart_tlul/settings.json").read_text())
    soc = json.loads((FIXTURE / "uart_reg_iface/soc.hjson").read_text())
    xbar = json.loads((FIXTURE / "uart_reg_iface/xbar.hjson").read_text())
    if case == "single":
        soc["instances"].pop()
        xbar["nodes"].pop()
        xbar["connections"]["uart_host"].pop()
    if case in ("sparse", "full"):
        host = copy.deepcopy(soc["instances"][0])
        host["name"] = "uart1"
        soc["instances"].append(host)
        xbar["nodes"].append({"name": "second", "type": "host", "endpoint": "uart1.host"})
        xbar["connections"]["second"] = ["gpio"] if case == "sparse" else ["gpio", "timer"]
    if case == "last_address":
        xbar["nodes"][2]["addr_range"][0]["base_addr"] = "0xffffffe0"
    if case == "cut":
        xbar["nodes"][0]["pipeline"] = True
        xbar["nodes"][1]["pipeline"] = True
    topology = Topology.parse(xbar, Composition.parse(soc, settings), settings)
    files = render_crossbar(topology, settings)
    assert files == render_crossbar(topology, settings)
    rtl = files["xbar_main.sv"]
    pkg = files["reg_main_pkg.sv"]
    assert "reg_err_slv" in rtl and "addr_decode" in rtl
    assert ("reg_cut #" in rtl) == (case == "cut")
    assert rtl.count("reg_mux #") == {"sparse": 1, "full": 2}.get(case, 0)
    if case == "single":
        assert ".NoPorts(2)" in rtl and "timer" not in rtl
    if case == "sparse":
        assert "assign sm1_timer_ds_req = s1n_uart_host_ds_req[1];" in rtl
        assert "ADDR_MAP_SECOND" in pkg
    if case == "last_address":
        assert "33'h100000000" in pkg


@pytest.mark.parametrize("case", ("pass", "cdc", "mixed", "unreachable", "overlap"))
def test_reg_iface_rejects_unsupported_intent(case):
    """Refuse unsupported buffering/domain/interface options and invalid routes."""
    settings = json.loads((FIXTURE / "uart_tlul/settings.json").read_text())
    soc = json.loads((FIXTURE / "uart_reg_iface/soc.hjson").read_text())
    xbar = json.loads((FIXTURE / "uart_reg_iface/xbar.hjson").read_text())
    if case == "pass":
        xbar["nodes"][0].update(pipeline=True, req_fifo_pass=True)
    elif case == "cdc":
        xbar["nodes"][0]["clock"] = "other"
    elif case == "mixed":
        soc["instances"][1]["interface"] = "tlul"
        soc["instances"][1]["endpoints"][0]["protocol"] = "tlul"
    elif case == "unreachable":
        xbar["connections"]["uart_host"].pop()
    else:
        xbar["nodes"][2]["addr_range"][0]["base_addr"] = "0x80000000"
    with pytest.raises(ValueError):
        Topology.parse(xbar, Composition.parse(soc, settings), settings)
