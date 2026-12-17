"""Exercise the actual AXI Full producer and reusable vertical RTL stages."""
from flexsoc.tasks.dv.rtl.functional.support_files import prepare_support
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import json
import shutil

import pytest

from flexsoc.api.dv.rtl.lint.api import LintAPI
from flexsoc.tasks.design.rtl.flist.flist import FilelistRequest, FilelistTask
from flexsoc.tasks.design.rtl.graph.graph import GraphRequest, GraphTask
from flexsoc.tasks.design.rtl.sdc.sdc import SdcRequest, SdcTask
from flexsoc.tasks.design.soc.composition import Composition
from flexsoc.tasks.design.soc.imports import ReleaseResolver, validate_bindings
from flexsoc.tasks.design.soc.interconnect.axi_gen import render_crossbar, render_top
from flexsoc.tasks.design.soc.interconnect.topology import Topology
from flexsoc.tasks.dv.rtl.functional.tb import TBRequest, TBTask
from flexsoc.tasks.dv.rtl.functional.tests import load_scenario
from flexsoc.tasks.dv.rtl.lint.lint import LintRequest

ROOT = TEST_REPOSITORY
FIXTURE = ROOT / "tests/fixtures/soc/axi_memory"


@pytest.mark.parametrize("width,buffered,single", ((64, False, False), (64, True, False), (32, True, True)))
def test_axi_full_native_elaboration(tmp_path, width, buffered, single):
    """Resolve native RTL, elaborate the memory and bridge, and validate a real TB."""
    if shutil.which("slang") is None:
        pytest.skip("Slang unavailable")
    settings, soc, xbar = (json.loads((FIXTURE / name).read_text()) for name in
                           ("settings.json", "soc.hjson", "xbar.hjson"))
    xbar.update(addr_width=width, data_width=width)
    if buffered:
        xbar["nodes"][0]["pipeline"] = xbar["nodes"][2]["pipeline"] = True
    if single:
        soc["external_hosts"].remove("dma")
        xbar["nodes"].pop(1)
        xbar["connections"].pop("dma")
    composition = Composition.parse(soc, settings)
    topology = Topology.parse(xbar, composition, settings)
    resolver = ReleaseResolver(ROOT / "hw/ips", ROOT, tmp_path / "selected")
    imported = resolver.resolve(composition)
    assert imported["releases"] == {}  # No historical package is falsely accepted.
    ports = validate_bindings(composition, topology, imported, settings)
    run = tmp_path / "run"
    variant = run / "design/rtl/interfaces/axi"
    (variant / "xbar").mkdir(parents=True)
    for name, body in render_crossbar(topology, settings).items():
        (variant / "xbar" / name).write_text(body)
    (variant / "demo_soc.sv").write_text(render_top(composition, topology, settings, ports))
    for name, (source, _) in resolver.files.items():
        target = run / "design/rtl/dependencies" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    seed = run / ".fx/rtl/axi/inputs.f"
    seed.parent.mkdir(parents=True)
    (run / ".fx/settings.json").write_text(json.dumps(settings))
    seed.write_text("\n".join([*(f"+incdir+design/rtl/dependencies/{name}" for name in imported["include_dirs"]),
                              *(f"design/rtl/dependencies/{name}" for name in imported["sources"]),
                              *(f"design/rtl/interfaces/axi/xbar/{name}" for name in render_crossbar(topology, settings))]) + "\n")
    filelist = FilelistTask(FilelistRequest("run", run, "axi", project_root=ROOT)).run()
    assert filelist.status == "CLEAN"
    assert {"axi_xbar.sv", "axi_to_detailed_mem.sv", "axi_to_axi_lite.sv", "demo_soc.sv"} <= {p.name for p in filelist.sources}
    graph = GraphTask(GraphRequest("run", run, "axi", project_root=ROOT)).run()
    assert graph.status == "CLEAN"
    assert graph.boundary is not None, graph.boundary_error
    graph_bytes = graph.index.read_bytes()
    tb = TBTask(TBRequest(ROOT, run, "setup", "axi", 10)).run()
    assert tb.status == "CREATED"
    assert TBTask(TBRequest(ROOT, run, "validate", "axi")).run().status == "VALIDATED"
    assert graph.index.read_bytes() == graph_bytes
    assert {"demo_soc.u_xbar_main.u_axi_xbar", "demo_soc.u_mem_ram", "demo_soc.u_bridge_peripheral"} <= set(graph.instances)
    assert ("demo_soc.u_xbar_main.u_cut_cpu" in graph.instances) == buffered
    for action in ("run", "validate"):
        lint = LintAPI().execute(LintRequest(ROOT, run, action, "axi", "slang"))
        assert len(lint.records) == 1 and lint.records[0]["status"] == "PASS"
    sdc = SdcTask(SdcRequest("run", run, "axi", project_root=ROOT)).run()
    assert sdc.status in {"GENERATED", "PARTIAL"}
    assert not (run / ".fx/evidence/config").exists()


def test_axi_memory_scenario_contract(tmp_path):
    """Validate the real authored scenario without substituting a simulator."""
    import shutil
    folder = tmp_path / "dv/rtl/functional/scenarios"
    shutil.copytree(FIXTURE / "dv/rtl/functional/scenarios", folder)
    prepare_support(folder.parent)
    scenario = load_scenario(folder, "axi_memory")
    scenario.validate(clocks={"clk_i"}, interfaces={})
    assert not scenario.csr_config and not scenario.rtl_parameters


def test_axi_full_public_scaffold(tmp_path, capsys):
    """Use the real CLI to create an editable native profile without generating RTL."""
    from flexsoc.interfaces.cli.main import app

    run = tmp_path / "run"
    assert app(["config", "--init", "--name", "demo_soc", "--kind", "soc", "--ws", str(run), "--isolated"]) == 0
    shutil.copyfile(FIXTURE / "settings.json", run / ".fx/settings.json")
    assert app(["config", "--validate", "--ws", str(run), "--isolated"]) == 0
    assert app(["soc", "--setup", "--itf", "axi", "--ws", str(run), "--isolated"]) == 0
    assert "external_hosts" in (run / "design/soc/soc.hjson").read_text()
    assert "EDIT" in (run / "design/soc/xbar.hjson").read_text()
    assert not (run / "design/rtl").exists()
    capsys.readouterr()


def test_axi_full_public_lifecycle(tmp_path, capsys):
    """Verify native import, acceptance and generation through the public HJSON flow."""
    pytest.importorskip("hjson", reason="pinned HJSON parser required")
    from flexsoc.interfaces.cli.main import app

    run = tmp_path / "run"

    def invoke(*args):
        """Execute a public operation and preserve diagnostics on failure."""
        status = app([*map(str, args), "--ws", str(run), "--isolated"])
        captured = capsys.readouterr()
        assert status == 0, (args, captured.out, captured.err)
        return captured.out

    invoke("config", "--init", "--name", "demo_soc", "--kind", "soc")
    shutil.copyfile(FIXTURE / "settings.json", run / ".fx/settings.json")
    invoke("config", "--validate")
    invoke("soc", "--setup", "--itf", "axi")
    for name in ("soc.hjson", "xbar.hjson"):
        shutil.copyfile(FIXTURE / name, run / "design/soc" / name)
    imported = json.loads(invoke("soc", "--import", "--library", ROOT / "hw/ips", "--project-root", ROOT, "--json"))
    assert imported["status"] == "IMPORTED" and imported["imports"]["releases"] == {}
    accepted = json.loads(invoke("soc", "--validate", "--json"))
    assert accepted["composition_evidence"]["state"] == "ACCEPTED"
    generated = json.loads(invoke("soc", "--run", "--project-root", ROOT, "--json"))
    assert generated["generation_evidence"]["integrity"] == "VERIFIED"
    assert generated["qualification"] == "NOT_RUN"
    assert {path.name for path in (run / "design/rtl/interfaces/axi/xbar").iterdir()} == {"xbar_main.sv", "axi_main_pkg.sv"}
    assert (run / ".fx/rtl/axi/inputs.f").is_file()
