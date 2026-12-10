"""Verify native AXI4-Lite fabric with real elaboration and native simulation."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import copy
import json
import shutil
import subprocess
from graphlib import TopologicalSorter

import pytest

from flexsoc.tasks.design.soc.composition import Composition
from flexsoc.tasks.design.soc.imports import ReleaseResolver
from flexsoc.tasks.design.soc.interconnect.axi_gen import render_crossbar
from flexsoc.tasks.design.soc.interconnect.topology import Topology

ROOT = TEST_REPOSITORY
FIXTURE = ROOT / "tests/fixtures/soc/uart_axi_lite"


@pytest.fixture(params=(False, True), ids=("direct", "cut"))
def fabric(tmp_path, request):
    """Generate a fully connected two-host AXI4-Lite fabric and resolve the actual PULP dependencies."""
    settings = json.loads((FIXTURE.parent / "uart_tlul/settings.json").read_text())
    soc = json.loads((FIXTURE / "soc.hjson").read_text())
    xbar = json.loads((FIXTURE / "xbar.hjson").read_text())
    host = copy.deepcopy(soc["instances"][0])
    host["name"] = "uart1"
    soc["instances"].append(host)
    xbar["nodes"].append({"name": "second", "type": "host", "endpoint": "uart1.host"})
    xbar["nodes"][2]["addr_range"][0]["base_addr"] = "0xffffffe0"
    xbar["connections"]["second"] = ["gpio", "timer"]
    if request.param:
        for node in xbar["nodes"]:
            node["pipeline"] = True
    topology = Topology.parse(xbar, Composition.parse(soc, settings), settings)
    generated = render_crossbar(topology, settings)
    resolver = ReleaseResolver(ROOT / "hw/ips", ROOT, tmp_path / "selected")
    includes = resolver.axi_lite_dependencies()
    inputs = [f"-I{ROOT / name.removeprefix('shared/')}" for name in includes]
    inputs.extend(str(resolver.files[name][0]) for name in TopologicalSorter(resolver.order).static_order())
    for name, content in generated.items():
        path = tmp_path / name
        path.write_text(content)
        inputs.append(str(path))
    inputs.append(str(FIXTURE / "fabric_tb.sv"))
    return inputs


def test_axi_lite_fabric_elaborates(fabric, tmp_path):
    """Elaborate the actual generated two-host AXI4-Lite fabric and its checking testbench."""
    if shutil.which("slang") is None:
        pytest.skip("Slang unavailable")
    result = subprocess.run(["slang", "--top", "fabric_tb", "--timescale=1ns/1ps", *fabric],
                            cwd=tmp_path, text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, (result.stdout, result.stderr)


def test_axi_lite_fabric_transactions(fabric, tmp_path):
    """Check real contention, response routing, backpressure, decode and reset."""
    if shutil.which("verilator") is None:
        pytest.skip("Verilator unavailable")
    command = ["verilator", "--binary", "--timing", "--assert", "-Wno-fatal",
               "--timescale", "1ns/1ps", "--top-module", "fabric_tb", *fabric]
    result = subprocess.run(command, cwd=tmp_path, text=True, capture_output=True, timeout=180)
    assert result.returncode == 0, (result.stdout, result.stderr)
    result = subprocess.run([str(tmp_path / "obj_dir/Vfabric_tb")], cwd=tmp_path,
                            text=True, capture_output=True, timeout=30)
    assert result.returncode == 0 and "AXI_LITE_FABRIC_PASS" in result.stdout, (result.stdout, result.stderr)
