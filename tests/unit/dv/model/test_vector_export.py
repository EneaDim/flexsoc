"""Exercise the actual authored Model Test and its sealed vector artifact."""
from scripts.run_ip_flow import seed_fixture
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.dv.model.tests import ModelTestsRequest, ModelTestsTask
from flexsoc.tasks.dv.rtl.functional.scenario import load_verified_vectors
from flexsoc.templates.dv.rtl.functional.support.export import wire_records

import pytest


def test_single_model_exports_verified_impulse(tmp_path):
    """Use native pytest, not a fabricated report or expected DUT response."""
    seed_fixture(tmp_path, "single", "design/model", "dv/model", languages=("python",))
    # ModelTestsTask consumes a Config name through the normal scaffold path.
    from flexsoc.tasks.config.config import Workspace
    from tests.support.cli import CLIClient

    CLIClient().execute("config", "--init", "--ws", tmp_path, "--name", "demo").require(0)
    task = ModelTestsTask(ModelTestsRequest(action="run", run_dir=tmp_path))
    result = task.run()
    assert result.status == "PASS", result.detail
    assert len(result.cases) == 6 and result.cases["impulse_response"] == "PASS"
    vector, dependencies = load_verified_vectors(tmp_path, "impulse_response", 1)
    assert vector["configuration"]["initial_taps"] == [32768, -16384, 8192, 0, 0, 0, 0, 0]
    assert vector["configuration"]["sample_frac"] == 15
    assert vector["configuration"]["adapt"] is False
    assert [r["sample"] for r in vector["inputs"]["samples_in"]["records"]] == [16384] + [0] * 9
    assert [r["result"] for r in vector["expected"]["samples_out"]["records"]] == [8192, -4096, 2048] + [0] * 7
    assert wire_records(vector["expected"]["samples_out"])[1] == {"result": 0xF000}
    path = Workspace(tmp_path).root / "dv/model/results/python/vectors/impulse_response-1.json"
    assert path in dependencies
    entry = EvidenceStore(tmp_path).inspect_one("dv/model")
    assert entry.outputs[path.relative_to(tmp_path).as_posix()] == EvidenceStore.sha256(path)
    # A tampered artifact must never be treated as the model oracle.
    path.write_text(path.read_text() + "\n")
    with pytest.raises(ValueError, match="current verified"):
        load_verified_vectors(tmp_path, "impulse_response", 1)



def test_invalid_portable_export_cannot_publish_passing_model(tmp_path):
    """A genuine passing pytest case must not attest malformed vector data."""
    from tests.support.cli import CLIClient

    CLIClient().execute("config", "--init", "--ws", tmp_path, "--name", "demo").require()
    seed_fixture(tmp_path, "single", "design/model", "dv/model", languages=("python",))
    source = tmp_path / "dv/model/demo_model_tests.py"
    with source.open("a", encoding="utf-8") as handle:
        handle.write('''

def test_invalid_export():
    import os
    from pathlib import Path
    folder = Path(os.environ["FLEXSOC_MODEL_ARTIFACTS"]) / "vectors"
    folder.mkdir(exist_ok=True)
    (folder / "invalid_export-1.json").write_text("{}")
''')
    result = ModelTestsTask(ModelTestsRequest(action="run", run_dir=tmp_path)).run()
    assert result.cases["test_invalid_export"] == "PASS"
    assert result.status == "FAILED"
    assert "Invalid portable vector invalid_export-1.json" in (
        tmp_path / "dv/model/results/python/stderr.log").read_text()
