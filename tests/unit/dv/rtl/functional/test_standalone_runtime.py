"""Verify actual generated workspace support, without installing FlexSoC."""
import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

from flexsoc.tasks.config.config import ConfigRequest, ConfigTask
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.templates.dv.rtl.functional import support
from flexsoc.tasks.dv.rtl.functional.contract import RTLTestsRequest
from flexsoc.tasks.dv.rtl.functional.tests import RTLTestsTask, load_scenario


def test_runtime_has_no_framework_imports(tmp_path):
    """Use actual RTest setup, then execute a local authored case in isolation."""
    run = tmp_path / "run"
    ConfigTask(ConfigRequest("init", run, {"name": "demo", "version": "1.0.0"})).run()
    settings = run / ".fx/settings.json"
    config = json.loads(settings.read_text())
    config["csr_banks"] = {}
    config["verification_interfaces"] = {
        "input": {"direction": "input", "clock": "clk_i", "fields": {"data": "data_i"}},
        "output": {"direction": "output", "clock": "clk_i", "fields": {"data": "data_o"}},
    }
    settings.write_text(json.dumps(config))
    task = RTLTestsTask(RTLTestsRequest("setup", run))
    task.setup()
    root = task.verification.root
    target = root / "support"
    scenarios = root / "scenarios"
    # The generated package is the canonical static template set, not a copy
    # of backend implementation modules.
    template_root = Path(support.__file__).parent
    assert template_root.parts[-5:] == ("templates", "dv", "rtl", "functional", "support")
    assert {path.name for path in target.glob("*.py")} == {
        path.name for path in template_root.glob("*.py")
    }
    for path in target.glob("*.py"):
        assert path.read_bytes() == (template_root / path.name).read_bytes()
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom) and node.level == 0:
                assert not (node.module or "").startswith("flexsoc")
            elif isinstance(node, ast.Import):
                assert all(not alias.name.startswith("flexsoc") for alias in node.names)
    scenario = scenarios / "functional.py"
    assert "from support import" in scenario.read_text()
    scenario.write_text('''from support import Scenario, StreamExpectation
async def sequence(tb):
    await tb.send("input")
def build(seed=1):
    return Scenario("functional", sequence, seed=seed, inputs={"input": ({"data": 3},)},
                    expected={"output": (StreamExpectation(({"data": 9},)),)})
''')
    script = '''import importlib.util
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
assert importlib.util.find_spec("flexsoc") is None
from support import Scoreboard
from support.scenario import load_scenario
from support.export import RunArtifacts, wire_records
assert wire_records({"fields": {"data": {"width": 8, "signed": True}},
                     "records": [{"data": -5}]}) == ({"data": 251},)
case = load_scenario(Path(sys.argv[1]) / "scenarios", "functional", seed=7)
assert case.seed == 7
board = Scoreboard()
board.expect("output", case.expected["output"][0])
board.observe("output", {"data": 9}, 0)
board.finish()
assert board.metrics()["passed_checks"] == 1
assert not any(key == "flexsoc" or key.startswith("flexsoc.") for key in sys.modules)
'''
    subprocess.run([sys.executable, "-I", "-S", "-c", script, str(root)], check=True)
    assert load_scenario(scenarios, "functional", seed=7).seed == 7
    task.validate()
    store = EvidenceStore(run)
    stage = "dv/rtl/functional/scenario/functional"
    assert store.inspect_one(stage).freshness == "CLEAN"
    helper = target / "scoreboard.py"
    helper.write_text(helper.read_text() + "\n# User edit\n")
    assert store.inspect_one(stage).freshness == "STALE"
    preserved = helper.read_bytes()
    task.setup()
    assert helper.read_bytes() == preserved
    task.validate()
    extra = target / "custom.py"
    extra.write_text('"""Additional authored helper."""\n')
    assert store.inspect_one(stage).freshness == "STALE"
    task.validate()
    extra.unlink()
    assert store.inspect_one(stage).freshness == "STALE"
    helper.unlink()
    with pytest.raises(ValueError, match="incomplete local verification support"):
        task.setup()


def test_existing_authored_imports_share_class_identity():
    """Preserve real consumers while migrating their authored import paths."""
    from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Testbench, Scoreboard
    from flexsoc.templates.dv.rtl.functional.support.export import VerifiedVectors, validate_vectors, wire_records
    from flexsoc.templates.dv.rtl.functional.support import export

    assert (Scenario, Testbench, Scoreboard) == (support.Scenario, support.Testbench,
                                               support.Scoreboard)
    assert (VerifiedVectors, validate_vectors, wire_records) == (
        export.VerifiedVectors, export.validate_vectors, export.wire_records)


def test_previous_support_requires_explicit_migration(tmp_path):
    """Never overwrite a workspace that owns a previous support layout."""
    from flexsoc.tasks.dv.rtl.functional.support_files import prepare_support

    assert prepare_support(tmp_path)
    target = tmp_path / "support"
    assert (target / "export.py").is_file()
    assert not (target / "artifacts.py").exists()
    assert not (target / "vectors.py").exists()
    (target / "export.py").unlink()
    (target / "artifacts.py").write_text("# Previous authored export\n")
    (target / "vectors.py").write_text("# Previous authored vectors\n")
    before = {path.name: path.read_bytes() for path in target.glob("*.py")}
    with pytest.raises(ValueError, match="incomplete local verification support"):
        prepare_support(tmp_path)
    assert {path.name: path.read_bytes() for path in target.glob("*.py")} == before



def test_shipped_verification_sources_have_no_backend_imports():
    """Keep authored Model/RTL code and generated Python support independent."""
    from scripts.run_ip_flow import FIXTURES

    sources = [path for path in FIXTURES.rglob("*.py")
               if any(part in path.relative_to(FIXTURES).as_posix()
                      for part in ("/design/model/", "/dv/model/", "/dv/rtl/functional/"))]
    assert sources
    for path in sources:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
            if isinstance(node, ast.ImportFrom) and node.level == 0:
                assert (node.module or "").split(".")[0] not in {"flexsoc", "flexsoc_dv"}, path
            elif isinstance(node, ast.Import):
                assert all(alias.name.split(".")[0] not in {"flexsoc", "flexsoc_dv"}
                           for alias in node.names), path


def test_real_model_export_and_local_reader_without_backend(tmp_path):
    """Execute a real authored Model case and consume its portable output locally."""
    import os
    from scripts.run_ip_flow import seed_fixture
    from flexsoc.tasks.dv.rtl.functional.support_files import prepare_support

    run = tmp_path / "run"
    seed_fixture(run, "single", "design/model", "dv/model", languages=("python",))
    model = run / "design/model"
    runner = run / "dv/model/demo_model_tests.py"
    results = run / "dv/model/results/python"
    results.mkdir(parents=True)
    # Deny backend imports even if the developer's interpreter has an editable
    # FlexSoC install. The actual native pytest and reference model still run.
    script = '''import importlib.abc
import sys
class NoBackend(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] in {"flexsoc", "flexsoc_dv"}:
            raise AssertionError("Unexpected backend import: " + fullname)
assert not any(k.split(".")[0] in {"flexsoc", "flexsoc_dv"} for k in sys.modules)
sys.meta_path.insert(0, NoBackend())
sys.path.insert(0, sys.argv[1])
import pytest
raise SystemExit(pytest.main(["-q", "-p", "no:cacheprovider", sys.argv[2], "-k", "impulse_response"]))
'''
    env = dict(os.environ, FLEXSOC_MODEL_ARTIFACTS=str(results))
    env.pop("PYTHONPATH", None)
    subprocess.run([sys.executable, "-I", "-c", script, str(model), str(runner)],
                   cwd=model, env=env, check=True, timeout=180)
    functional = run / "dv/rtl/functional"
    prepare_support(functional)
    reader = '''import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from support.export import read_vectors, wire_records
vector = read_vectors(Path(sys.argv[2]), "impulse_response", 1)
assert [r["sample"] for r in wire_records(vector.data["inputs"]["samples_in"])] == [16384] + [0] * 9
assert [r["result"] for r in wire_records(vector.data["expected"]["samples_out"])] == [8192, 0xf000, 2048] + [0] * 7
assert not any(k.split(".")[0] in {"flexsoc", "flexsoc_dv"} for k in sys.modules)
'''
    subprocess.run([sys.executable, "-I", "-S", "-c", reader, str(functional), str(run)],
                   env=env, check=True, timeout=30)
    # Standalone output is valid data, not a seal or a framework qualification.
    assert EvidenceStore(run).inspect_one("dv/model").state == "MISSING"
