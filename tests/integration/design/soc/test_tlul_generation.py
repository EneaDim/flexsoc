"""Verify generated fabrics and the actual enabled UART structural elaboration."""
from flexsoc.tasks.dv.rtl.functional.support_files import prepare_support
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import json
import os
import shutil
import subprocess
import sys

import pytest

from flexsoc.tasks.design.rtl.flist.flist import FilelistRequest, FilelistTask
from flexsoc.tasks.design.rtl.graph.graph import GraphRequest, GraphTask
from flexsoc.tasks.design.rtl.sdc.sdc import SdcRequest, SdcTask
from flexsoc.tasks.design.soc.composition import Composition
from flexsoc.tasks.design.soc.imports import ReleaseResolver, validate_bindings
from flexsoc.tasks.design.soc.interconnect import axi_gen, reg_iface_gen, tlul_gen
from flexsoc.tasks.design.soc.interconnect.topology import Topology
from flexsoc.tasks.dv.rtl.functional.tests import load_scenario
from flexsoc.api.dv.rtl.lint.api import LintAPI
from flexsoc.tasks.dv.rtl.lint.lint import LintRequest
from flexsoc.tasks.dv.rtl.functional.tb import TBRequest, TBTask

ROOT = TEST_REPOSITORY
FIXTURE = ROOT / "tests/fixtures/soc/uart_tlul"


@pytest.mark.parametrize("profile,interface", (("uart_tlul", "tlul"), ("uart_tlul_multi", "tlul"),
                                               ("uart_reg_iface", "reg_iface"), ("uart_axi_lite", "axi_lite")))
@pytest.mark.parametrize("buffered", (False, True))
def test_native_generated_soc_elaborates(tmp_path, buffered, profile, interface):
    """Use sealed IP sources, real TLGen and real Slang without a CSR top producer."""
    if shutil.which("slang") is None:
        pytest.skip("Slang unavailable")
    if interface == "tlul":
        pytest.importorskip("mako")
    fixture = FIXTURE.parent / profile
    settings = json.loads((FIXTURE / "settings.json").read_text())
    composition = Composition.parse(json.loads((fixture / "soc.hjson").read_text()), settings)
    document = json.loads((fixture / "xbar.hjson").read_text())
    if buffered:
        document["nodes"][0].update(pipeline=True)
        document["nodes"][1].update(pipeline=True, req_fifo_pass=interface == "tlul")
    topology = Topology.parse(document, composition, settings)
    resolver = ReleaseResolver(ROOT / "hw/ips", ROOT, tmp_path / "selected")
    imports = resolver.resolve(composition)
    imports["definitions"] = resolver.definitions
    ports = validate_bindings(composition, topology, imports, settings)
    run = tmp_path / "run"
    (run / ".fx").mkdir(parents=True)
    (run / ".fx/settings.json").write_text(json.dumps(settings))
    variant = run / "design/rtl/interfaces" / interface
    xbar = variant / "xbar"
    xbar.mkdir(parents=True)
    if interface == "tlul":
        config = run / ".fx/soc/tlul/tlgen.hjson"
        config.parent.mkdir(parents=True)
        config.write_text(json.dumps(tlul_gen.native_config(topology, settings)))
        script = '''import json, sys, pathlib, tlgen
source = pathlib.Path(sys.argv[1])
xbar = tlgen.validate(json.loads(source.read_text()))
assert xbar is not None and tlgen.elaborate(xbar)
for name, text in tlgen.generate(xbar):
    if name.endswith('.sv'):
        (pathlib.Path(sys.argv[2]) / pathlib.Path(name).name).write_text(text)
'''
        result = subprocess.run([sys.executable, "-c", script, str(config), str(xbar)],
                                env=dict(os.environ, PYTHONPATH=os.pathsep.join(str(ROOT / path) for path in ("vendor/opentitan_tlgen/util", "vendor/opentitan_reggen/util"))),
                                cwd=ROOT, capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, (result.stdout, result.stderr)
        (variant / "demo_soc.sv").write_text(tlul_gen.render_top(composition, topology, settings, ports))
        generated_names = ("tl_main_pkg.sv", "xbar_main.sv")
    else:
        generator = reg_iface_gen if interface == "reg_iface" else axi_gen
        generated = generator.render_crossbar(topology, settings)
        generated_names = tuple(generated)
        for name, text in generated.items():
            (xbar / name).write_text(text)
        (variant / "demo_soc.sv").write_text(generator.render_top(composition, topology, settings, ports))
    dependencies = run / "design/rtl/dependencies"
    for name, (source, _) in resolver.files.items():
        target = dependencies / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    seed = [*(f"+incdir+design/rtl/dependencies/{name}" for name in imports["include_dirs"]),
            *(f"design/rtl/dependencies/{name}" for name in imports["sources"]),
            *(f"design/rtl/interfaces/{interface}/xbar/{name}" for name in generated_names)]
    inputs = run / ".fx/rtl" / interface / "inputs.f"
    inputs.parent.mkdir(parents=True)
    inputs.write_text("\n".join(seed) + "\n")
    assert {path.name for path in xbar.iterdir()} == set(generated_names)
    filelist = FilelistTask(FilelistRequest("run", run, interface, project_root=ROOT)).run()
    assert filelist.status == "CLEAN" and filelist.integrity == "VERIFIED"
    expected = {"tlul": {"tlul_adapter_host.sv", "tlul_socket_1n.sv"},
                "reg_iface": {"addr_decode.sv", "reg_demux.sv", "reg_err_slv.sv"},
                "axi_lite": {"addr_decode.sv", "axi_lite_xbar.sv", "axi_lite_demux.sv", "axi_err_slv.sv"}}[interface]
    assert expected | {"xbar_main.sv"} <= {p.name for p in filelist.sources}
    if interface == "reg_iface":
        assert ("reg_cut.sv" in {p.name for p in filelist.sources}) == buffered
    # Graph provides the symbolic boundary; TB never repeats DUT elaboration.
    graph = GraphTask(GraphRequest("run", run, interface, project_root=ROOT)).run()
    assert graph.status == "CLEAN" and graph.integrity == "VERIFIED"
    assert graph.boundary is not None, graph.boundary_error
    graph_bytes = graph.index.read_bytes()
    tb = TBTask(TBRequest(ROOT, run, "setup", interface, 10)).run()
    assert tb.status == "CREATED"
    assert TBTask(TBRequest(ROOT, run, "validate", interface)).run().status == "VALIDATED"
    assert graph.index.read_bytes() == graph_bytes
    assert "demo_soc.u_uart0.u_core.u_host" in graph.instances
    assert "demo_soc.u_gpio0" in graph.instances and "demo_soc.u_timer0" in graph.instances
    if profile == "uart_tlul_multi":
        assert "demo_soc.u_uart1.u_core.u_host" in graph.instances
        assert "tlul_socket_m1.sv" in {p.name for p in filelist.sources}
    assert not (run / "design/rtl/core").exists()
    if interface == "axi_lite":
        assert "demo_soc.u_xbar_main.u_axi_lite_xbar" in graph.instances
        assert ("demo_soc.u_xbar_main.u_cut_gpio_aw" in graph.instances) == buffered
    # Native lint runs against the same resolved filelist, without a second RTL producer.
    for action in ("run", "validate"):
        lint = LintAPI().execute(LintRequest(ROOT, run, action, interface, "slang"))
        assert len(lint.records) == 1 and lint.records[0]["status"] == "PASS"
    sdc = SdcTask(SdcRequest("run", run, interface, project_root=ROOT)).run()
    assert sdc.status in {"GENERATED", "PARTIAL"}
    assert sdc.execution_freshness == "CLEAN"
    assert not (run / ".fx/evidence/config").exists()
    # This proves the actual structural elaboration, not serial functional PASS.


def test_fixture_scenario_contract(tmp_path):
    """Load the real authored serial scenario without inventing simulator results."""
    import shutil
    path = tmp_path / "dv/rtl/functional/scenarios"
    shutil.copytree(FIXTURE / "dv/rtl/functional/scenarios", path)
    prepare_support(path.parent)
    scenario = load_scenario(path, "host_system")
    scenario.validate(clocks={"clk_i"}, interfaces={})
    assert not scenario.csr_config and not scenario.rtl_parameters
