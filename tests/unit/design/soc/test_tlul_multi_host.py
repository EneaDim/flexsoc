"""Exercise the multi-master top with real package contracts and native TLGen."""
from flexsoc.tasks.dv.rtl.functional.support_files import prepare_support
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import json
import os
import subprocess
import sys

import pytest

from flexsoc.tasks.design.soc.composition import Composition
from flexsoc.tasks.design.soc.imports import ReleaseResolver, validate_bindings
from flexsoc.tasks.design.soc.interconnect.topology import Topology
from flexsoc.tasks.design.soc.interconnect.tlul_gen import native_config, render_top

ROOT = TEST_REPOSITORY
FIXTURE = ROOT / "tests/fixtures/soc/uart_tlul_multi"


@pytest.fixture(scope="module")
def resolved(tmp_path_factory):
    """Use the real historical seals and wrapper metadata, not fake port definitions."""
    settings = json.loads((FIXTURE.parent / "uart_tlul/settings.json").read_text())
    composition = Composition.parse(json.loads((FIXTURE / "soc.hjson").read_text()), settings)
    resolver = ReleaseResolver(ROOT / "hw/ips", ROOT, tmp_path_factory.mktemp("selected"))
    return settings, composition, resolver.resolve(composition)


def test_two_hosts_share_release_and_import_software(resolved):
    """Bind independent master adapters and preserve sealed C sources outside RTL."""
    settings, composition, data = resolved
    topology = Topology.parse(json.loads((FIXTURE / "xbar.hjson").read_text()), composition, settings)
    ports = validate_bindings(composition, topology, data, settings)
    assert data["instances"]["uart0"]["release"] == data["instances"]["uart1"]["release"]
    assert ports["uart1_tx_o"] == {"direction": "Out", "width": 1}
    for ip in ("uart", "gpio", "rv_timer"):
        prefix = f"packages/{ip}/1.0.0/design/rtl/csr/sw/"
        assert prefix + f"{ip}_regs.h" in data["files"]
        assert (prefix + f"{ip}_mmio.c" in data["files"] or
                prefix + f"{ip}.c" in data["files"])
        assert not any(name.startswith(prefix) for name in data["sources"])
    top = render_top(composition, topology, settings, ports)
    for name in ("uart_host", "uart1_host"):
        assert f"u_host_adapter_{name} (" in top
        assert f".req_i(host_{name}_req)" in top
        assert f".gnt_o(host_{name}_gnt)" in top
        assert f".tl_{name}_i(tl_{name}_h2d)" in top
    assert top.count("req_rsp_to_tlul #(") == 2
    adapter = "shared/hw/ips/prim/soc/adapters/req_rsp_to_tlul.sv"
    assert adapter in data["sources"] and adapter in data["files"]
    assert "always_ff" not in top
    assert ".req_o(host_uart_host_req)" in top
    assert ".req_o(host_uart1_host_req)" in top
    assert ".tl_i(tlul_pkg::TL_H2D_DEFAULT)" in top
    with pytest.raises(ValueError, match="collide"):
        render_top(composition, topology, settings, {**ports, "host_uart1_host_req": {}})


@pytest.mark.parametrize("buffered", (False, True))
def test_real_tlgen_multi_host(resolved, tmp_path, buffered):
    """Elaborate the native 2x2 topology and inspect actual socket parameters."""
    pytest.importorskip("mako")
    settings, composition, _ = resolved
    document = json.loads((FIXTURE / "xbar.hjson").read_text())
    if buffered:
        document["nodes"][0].update(pipeline=True, req_fifo_pass=True)
        document["nodes"][1].update(pipeline=True, rsp_fifo_pass=True)
        document["nodes"][2].update(pipeline=True, req_fifo_pass=True)
        document["nodes"][3].update(pipeline=True, rsp_fifo_pass=True)
    topology = Topology.parse(document, composition, settings)
    path = tmp_path / "native.json"
    path.write_text(json.dumps(native_config(topology, settings)))
    script = '''import json, pathlib, sys, tlgen
xbar = tlgen.validate(json.loads(pathlib.Path(sys.argv[1]).read_text()))
assert xbar is not None and tlgen.elaborate(xbar)
for name, text in tlgen.generate(xbar):
    if name.endswith('.sv'):
        pathlib.Path(sys.argv[2], pathlib.Path(name).name).write_text(text)
'''
    result = subprocess.run([sys.executable, "-c", script, str(path), str(tmp_path)],
                            env=dict(os.environ, PYTHONPATH=os.pathsep.join(str(ROOT / path) for path in ("vendor/opentitan_tlgen/util", "vendor/opentitan_reggen/util"))), cwd=ROOT,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, (result.stdout, result.stderr)
    rtl = (tmp_path / "xbar_main.sv").read_text()
    assert rtl.count("tlul_socket_1n #(") == 2
    assert rtl.count("tlul_socket_m1 #(") == 2
    if buffered:
        # Native templates omit the default pass=1 and depth=1 parameters.
        # Exactly one host/device in each direction explicitly disables pass.
        for parameter in ("HReqPass", "HRspPass", "DReqPass", "DRspPass"):
            assert rtl.count(f".{parameter}  (1'b0)") == 1
            assert f".{parameter}  (1'b1)" not in rtl
        assert "HReqDepth (4'h0)" not in rtl and "DReqDepth (4'h0)" not in rtl
    else:
        assert rtl.count(".HReqDepth (4'h0)") == 2
        assert rtl.count(".DReqDepth (4'h0)") == 2


def test_tlul_rejects_partial_connectivity(resolved):
    """Do not advertise sparse instruction/data permissions before decode is verified."""
    settings, composition, _ = resolved
    document = json.loads((FIXTURE / "xbar.hjson").read_text())
    document["connections"]["uart1_host"].pop()
    with pytest.raises(ValueError, match="invalid or duplicate device connections"):
        Topology.parse(document, composition, settings)


def test_dual_host_scenario_contract(tmp_path):
    """Load the real authored scenario without substituting a simulator result."""
    from flexsoc.tasks.dv.rtl.functional.tests import load_scenario

    import shutil
    folder = tmp_path / "dv/rtl/functional/scenarios"
    shutil.copytree(FIXTURE / "dv/rtl/functional/scenarios", folder)
    prepare_support(folder.parent)
    scenario = load_scenario(folder, "dual_host")
    scenario.validate(clocks={"clk_i"}, interfaces={})
    assert not scenario.csr_config and not scenario.rtl_parameters
