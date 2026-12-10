"""Check AXI4-Lite topology, selective cuts and real imported release bindings."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import copy
import json

import pytest

from flexsoc.tasks.design.soc.composition import Composition
from flexsoc.tasks.design.soc.imports import ReleaseResolver, validate_bindings
from flexsoc.tasks.design.soc.interconnect.axi_gen import render_crossbar, render_top
from flexsoc.tasks.design.soc.interconnect.topology import Topology

ROOT = TEST_REPOSITORY
FIXTURE = ROOT / "tests/fixtures/soc/uart_axi_lite"


@pytest.fixture
def authored():
    """Return editable copies of the actual public AXI4-Lite fixture."""
    return (json.loads((FIXTURE.parent / "uart_tlul/settings.json").read_text()),
            json.loads((FIXTURE / "soc.hjson").read_text()),
            json.loads((FIXTURE / "xbar.hjson").read_text()))


@pytest.mark.parametrize("case", ("direct", "cut", "full", "single", "last_address"))
def test_axi_lite_topology(authored, case):
    """Render exact native connectivity, selective five-channel cuts and upper bound."""
    settings, soc, xbar = authored
    if case == "cut":
        xbar["nodes"][1]["pipeline"] = True
    if case == "full":
        host = copy.deepcopy(soc["instances"][0])
        host["name"] = "uart1"
        soc["instances"].append(host)
        xbar["nodes"].append({"name": "second", "type": "host", "endpoint": "uart1.host"})
        xbar["connections"]["second"] = ["gpio", "timer"]
    if case == "single":
        soc["instances"].pop()
        xbar["nodes"].pop()
        xbar["connections"]["uart_host"].pop()
    if case == "last_address":
        xbar["nodes"][2]["addr_range"][0]["base_addr"] = "0xffffffe0"
    topology = Topology.parse(xbar, Composition.parse(soc, settings), settings)
    files = render_crossbar(topology, settings)
    assert files == render_crossbar(topology, settings)
    rtl = files["xbar_main.sv"]
    assert "axi_lite_xbar #(" in rtl and "axi_pkg::NO_LATENCY" in rtl
    assert rtl.count("spill_register #(") == (5 if case == "cut" else 0)
    if case == "cut":
        for channel in ("aw", "w", "ar", "b", "r"):
            assert f"u_cut_gpio_{channel}" in rtl
        assert "u_cut_uart_host" not in rtl
    if case == "full":
        assert "NumHosts = 2" in rtl
    if case == "single":
        assert "NumDevices = 1" in rtl
    if case == "last_address":
        assert "64'h0000000100000000" in rtl


@pytest.mark.parametrize("case", ("sparse", "pass", "cdc", "overlap"))
def test_axi_lite_rejects_unsupported_intent(authored, case):
    """Do not silently expand sparse routes or reinterpret TL-UL FIFO flags."""
    settings, soc, xbar = authored
    if case == "sparse":
        host = copy.deepcopy(soc["instances"][0])
        host["name"] = "uart1"
        soc["instances"].append(host)
        xbar["nodes"].append({"name": "second", "type": "host", "endpoint": "uart1.host"})
        xbar["connections"]["second"] = ["gpio"]
    elif case == "pass":
        xbar["nodes"][0].update(pipeline=True, req_fifo_pass=True)
    elif case == "cdc":
        xbar["nodes"][0]["clock"] = "other"
    else:
        xbar["nodes"][2]["addr_range"][0]["base_addr"] = "0x80000000"
    with pytest.raises(ValueError):
        Topology.parse(xbar, Composition.parse(soc, settings), settings)


def test_axi_lite_real_release_bindings(authored, tmp_path):
    """Verify sealed wrappers, port types, closure and native UART adapter generation."""
    settings, soc, xbar = authored
    composition = Composition.parse(soc, settings)
    topology = Topology.parse(xbar, composition, settings)
    resolver = ReleaseResolver(ROOT / "hw/ips", ROOT, tmp_path / "selected")
    data = resolver.resolve(composition)
    ports = validate_bindings(composition, topology, data, settings)
    rtl = render_top(composition, topology, settings, ports)
    assert "req_rsp_to_axi_lite #(" in rtl
    assert ".axi_req_o(axi_uart_host_req)" in rtl and ".axi_rsp_i(axi_uart_host_rsp)" in rtl
    assert "always_ff" not in rtl
    source = "shared/hw/ips/prim/soc/adapters/req_rsp_to_axi_lite.sv"
    assert source in data["sources"] and source in data["files"]
    adapter = resolver.files[source][0].read_text()
    assert "req_d.aw_valid = 1'b0" in adapter and "req_d.w_valid = 1'b0" in adapter
    assert "req_q <= req_d;" in " ".join(adapter.split())
    assert "axi_rsp_i.b_valid && req_q.b_ready" in adapter
    assert "axi_rsp_i.r_valid && req_q.r_ready" in adapter
    assert "axi_pkg::RESP_DECERR" in adapter and "32'hffffffff" in adapter
    assert "gpio_axi_lite_pkg::axi_lite_req_t" in rtl
    assert "req.aw.addr[3:0]" in rtl and "req.ar.addr[4:0]" in rtl
    assert len(data["sources"]) == len(set(data["sources"]))
    assert any(path.endswith("/axi_lite_xbar.sv") for path in data["sources"])
    assert data["instances"]["uart0"]["scope"] == "SCOPE_GAP"


def test_fabric_generator_owns_render_provenance(authored, tmp_path):
    """Use the real AXI templates and preserve the caller-owned staging boundary."""
    from flexsoc.tasks.design.soc.generation import FabricGenerator
    from flexsoc.executors.process import ExecutionContext

    settings, soc, xbar = authored
    topology = Topology.parse(xbar, Composition.parse(soc, settings), settings)
    stage, metadata, logs = (tmp_path / name for name in ("stage", "metadata", "logs"))
    for path in (stage / "xbar", metadata, logs):
        path.mkdir(parents=True)
    with ExecutionContext().activate() as context:
        names, provenance, log = FabricGenerator(tmp_path, ROOT, topology, settings).generate(stage, metadata, logs)
        assert not context.processes.observed
    expected = render_crossbar(topology, settings)
    assert set(names) == set(expected)
    assert {name: (stage / "xbar" / name).read_text() for name in names} == expected
    assert log.is_file() and log.relative_to(tmp_path).as_posix() == provenance["log"]
    assert "src/flexsoc/tasks/design/soc/generation.py" in provenance["sources"]
