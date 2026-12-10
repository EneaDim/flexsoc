"""Exercise the system model and actual native Python test runner."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import ast
import importlib.util
import json
import shutil

import pytest

from flexsoc.interfaces.cli.main import app
from flexsoc.tasks.design.soc.composition import Composition
from flexsoc.tasks.design.soc.imports import ReleaseResolver
from flexsoc.tasks.design.soc.interconnect.topology import Topology
from flexsoc.tasks.design.soc.verification import verification_context
from flexsoc.templates.engine import templates

ROOT = TEST_REPOSITORY
FIXTURES = ROOT / "tests/fixtures/soc"


def prepare(run, profile):
    """Materialize authored JSON-subset fixtures and the real selected package models."""
    fixture = FIXTURES / profile
    config, soc, xbar = (json.loads((fixture / name).read_text()) for name in
                         ("settings.json", "soc.hjson", "xbar.hjson"))
    composition = Composition.parse(soc, config)
    topology = Topology.parse(xbar, composition, config)
    settings = run / ".flexsoc/settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps(config))
    authored = run / "design/soc"
    authored.mkdir(parents=True)
    for name in ("soc.hjson", "xbar.hjson"):
        shutil.copyfile(fixture / name, authored / name)
    if composition.instances:
        resolver = ReleaseResolver(ROOT / "hw/ips", ROOT, run.parent / (run.name + "-selected"))
        manifest = resolver.resolve(composition)
        for name, (source, _) in resolver.files.items():
            if "/design/model/" in name:
                dest = run / "design/rtl/dependencies" / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, dest)
        (authored / "imports.json").write_text(json.dumps(manifest))
    return fixture, verification_context(composition, topology, config)


def invoke(run, stage, *args):
    """Execute a real CLI command without selecting or changing preferences."""
    assert app([stage, *args, "--ws", str(run), "--isolated"]) == 0


@pytest.mark.parametrize("profile", ("axi_memory", "uart_tlul"))
def test_system_model_native_runner(tmp_path, profile):
    """Render the configured templates and execute real model tests and Evidence."""
    run = tmp_path / "run"
    fixture, context = prepare(run, profile)
    # Render from the real parsed fixture dictionaries; the public HJSON setup
    # path is separately tested when its pinned parser is available.
    paths = {
        "design/model/demo_soc_model.py": "design/model/python/model.py.j2",
        "dv/model/demo_soc_model_tests.py": "dv/model/tests/python/model_tests.py.j2",
    }
    for relative, template in paths.items():
        target = run / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(templates.render(template, top="demo_soc", soc=context))
    scenario = run / "dv/model/scenarios/functional.py"
    entry = run / "dv/model/demo_soc_model_tests.py"
    assert "Independent inputs" in entry.read_text()
    scenario.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(fixture / "dv/model/scenarios/functional.py", scenario)
    shutil.copyfile(FIXTURES / "model_tests.py", entry)
    invoke(run, "model", "--validate")
    invoke(run, "mtest", "--validate")
    invoke(run, "mtest", "--run")
    summary = json.loads((run / "dv/model/results/summary.json").read_text())
    assert summary["status"] == "PASS" and summary["cases"] == {"functional": "PASS"}
    evidence = run / ".flexsoc/evidence/dv/model/evidence.json"
    record = json.loads(evidence.read_text())
    assert "design/soc/xbar.hjson" in record["inputs"]
    if profile == "uart_tlul":
        assert any(name.endswith("/gpio_model.py") for name in record["inputs"])
    assert not (run / "design/rtl/interfaces").exists()
    # A change in the actual model dependency must make the recorded run stale.
    dependency = (run / "design/rtl/dependencies/packages/gpio/1.0.0/design/model/gpio_model.py"
                  if profile == "uart_tlul" else run / "design/soc/xbar.hjson")
    dependency.write_text(dependency.read_text() + "\n")
    from flexsoc.tasks.dv.model.tests import ModelTestsTask, ModelTestsRequest
    assert ModelTestsTask(ModelTestsRequest("summary", run)).run().freshness == "STALE"


@pytest.mark.parametrize("profile", ("axi_memory", "uart_tlul"))
def test_system_model_public_scaffold(tmp_path, profile):
    """Use actual Model, MTest and RTest setup operations before editing the scaffold."""
    if importlib.util.find_spec("hjson") is None:
        pytest.skip("Pinned HJSON parser unavailable")
    run = tmp_path / "run"
    fixture, context = prepare(run, profile)
    invoke(run, "model", "--setup")
    invoke(run, "mtest", "--setup")
    invoke(run, "rtest", "--setup")
    source = run / "design/model/demo_soc_model.py"
    scenario = run / "dv/model/scenarios/functional.py"
    rtl = run / "dv/rtl/functional/scenarios/functional.py"
    assert context["protocol"] in source.read_text()
    assert context["hosts"][0] in rtl.read_text()
    entry = run / "dv/model/demo_soc_model_tests.py"
    assert "Independent inputs" in entry.read_text()
    scenario.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(fixture / "dv/model/scenarios/functional.py", scenario)
    shutil.copyfile(FIXTURES / "model_tests.py", entry)
    snapshot = scenario.read_bytes()
    invoke(run, "mtest", "--setup")
    assert scenario.read_bytes() == snapshot
    invoke(run, "model", "--validate")
    invoke(run, "mtest", "--validate")
    invoke(run, "mtest", "--run")
    assert json.loads((run / "dv/model/results/summary.json").read_text())["status"] == "PASS"


@pytest.mark.parametrize("profile", ("axi_memory", "uart_tlul"))
def test_system_rtl_template_context(tmp_path, profile):
    """Render the real RTL scenario template with the configured protocol and ports."""
    _, context = prepare(tmp_path / "run", profile)
    source = templates.render("dv/rtl/functional/tests/scenario.py.j2", top="demo_soc",
                              soc=context, clock_names=[context["clock"]], csr_names=[],
                              input_interfaces=[], output_interfaces=[])
    ast.parse(source)
    assert f"SoC fabric: {context['protocol']}" in source
    assert context["hosts"][0] in source and context["reset"] in source
    assert all(f"0x{base:x}" in source for base, _ in context["windows"].values())
    if profile == "axi_memory":
        assert 'AxiBus.from_prefix(dut, "cpu")' in source
        assert 'AxiBus.from_prefix(dut, "dma")' in source
        assert 'AxiLiteBus.from_prefix(dut, "peripheral")' in source


def test_added_imported_model_dependency_invalidates_acceptance(tmp_path):
    """A newly available IP model must invalidate a prior SoC model snapshot."""
    from flexsoc.tasks.core.evidence.evidence import EvidenceRequest, EvidenceTask
    from flexsoc.tasks.design.model.model import ModelRequest, ModelTask

    run = tmp_path / 'run'
    prepare(run, 'uart_tlul')
    manifest = run / 'design/soc/imports.json'
    inventory = manifest.read_bytes()
    manifest.unlink()
    source = run / 'design/model/demo_soc_model.py'
    source.parent.mkdir(parents=True)
    source.write_text('def compute(value):\n    return value\n')
    ModelTask(ModelRequest('validate', run)).run()
    task = EvidenceTask(EvidenceRequest(run, stage='design/model'))
    assert task.run().entries[0].freshness == 'CLEAN'
    # Restore the actual ReleaseResolver inventory, not a synthetic tool report.
    manifest.write_bytes(inventory)
    entry = task.run().entries[0]
    assert entry.integrity == 'VERIFIED' and entry.freshness == 'STALE'
    assert 'design/soc/imports.json' in entry.changes
    assert any(name.endswith('/gpio_model.py') for name in entry.changes)
    result = ModelTask(ModelRequest('summary', run)).run()
    assert result.freshness == entry.freshness and result.changes == entry.changes
