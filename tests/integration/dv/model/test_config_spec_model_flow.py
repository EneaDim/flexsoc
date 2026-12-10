"""Run the complete Config/Spec/Model/Model Tests path through public CLI."""
from tests.support.cli import CLIClient
from scripts.run_ip_flow import seed_fixture
import json
import pytest


def invoke(stage, *args):
    """Invoke the public command and preserve its actual result streams."""
    return CLIClient().execute(stage, *args).require().stdout


@pytest.mark.parametrize("profile,expected", (("single", 6), ("multi", 5)))
def test_all_four_stages_and_independent_evidence(tmp_path, monkeypatch, profile, expected):
    """Exercise selected run, four independent Evidence stages, and real pytest."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "runs/uart"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    invoke("config", "--init", "--ws", run, "--name", "uart")
    invoke("config", "--validate")
    seed_fixture(run, profile, "spec", "design/model", "dv/model", name="uart")
    for stage in ("spec", "model", "mtest"):
        invoke(stage, "--validate")
    model = run / "design/model/uart_model.py"
    model.write_text(model.read_text() + "\n# Edited model\n")
    assert json.loads(invoke("model", "--summary", "--json"))["freshness"] == "STALE"
    invoke("model", "--validate")
    tests = run / "dv/model/uart_model_tests.py"
    tests.write_text(tests.read_text() + "\n# Edited tests\n")
    invoke("mtest", "--validate")
    invoke("mtest", "--run")
    report = json.loads(invoke("mtest", "--show", "--json"))
    assert report["status"] == "PASS" and len(report["cases"]) == expected
    assert set(report["cases"].values()) == {"PASS"}
    assert {p.name for p in (run / "dv/model/results").iterdir()} == {"summary.json", "python"}
    assert json.loads(invoke("config", "--summary", "--json"))["freshness"] == "CLEAN"
    assert json.loads(invoke("spec", "--summary", "--json"))["freshness"] == "CLEAN"
    entries = json.loads(invoke("evidence", "--show", "--json"))["stages"]
    relevant = {entry["stage"]: entry for entry in entries}
    assert {"config", "spec", "design/model", "dv/model"}.issubset(relevant)
    assert all(relevant[stage]["freshness"] == "CLEAN" and relevant[stage]["integrity"] == "VERIFIED" for stage in
               ("config", "spec", "design/model", "dv/model"))
    assert not (run / "design/rtl").exists() and not (run / "dv/rtl").exists()
