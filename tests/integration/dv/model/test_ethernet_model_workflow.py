"""Exercise three complete FlexSoC model workflows using public CLI commands."""
from tests.support.cli import CLIClient
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
from scripts.run_ip_flow import seed_fixture

import json



ETHERNET_FIXTURE = TEST_REPOSITORY / "tests" / "fixtures" / "ethernet"


def invoke(stage, *args):
    """Invoke the public command and preserve its actual result streams."""
    return CLIClient().execute(stage, *args).require().stdout


def start(run, name, profile):
    """Create one Config and authored Spec baseline from the chosen scaffold."""
    invoke("config", "--init", "--ws", run, "--name", name, "--version", "1.0.0")
    invoke("config", "--validate")
    seed_fixture(run, profile, "spec", "design/model", "dv/model", name=name)
    for stage in ("spec", "model", "mtest"):
        invoke(stage, "--validate")


def check_evidence(run):
    """Assert that the four stages retain separate, clean Evidence records."""
    result = json.loads(invoke("evidence", "--show", "--json"))
    stages = {entry["stage"]: entry for entry in result["stages"]}
    for name in ("config", "spec", "design/model", "dv/model"):
        assert stages[name]["integrity"] == "VERIFIED", (name, stages[name])
        assert stages[name]["freshness"] == "CLEAN", (name, stages[name])




def test_ethernet_1_0_0_from_real_ip_fixture(tmp_path, monkeypatch):
    """Run authentic Ethernet 1.0.0 Spec and the independent direct functional Ethernet test suite."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "ethernet" / "ethernet"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    start(run, "ethernet", "ethernet")
    invoke("mtest", "--validate")
    invoke("mtest", "--run")
    report = json.loads(invoke("mtest", "--show", "--json"))
    assert report["status"] == "PASS", report
    assert len(report["cases"]) == 60, report
    assert set(report["cases"].values()) == {"PASS"}
    output = run / "dv/model/results"
    assert {p.name for p in output.iterdir()} == {"summary.json", "python"}
    assert (output / "python/junit.xml").is_file()
    assert all((run / "spec" / name).read_bytes() == (ETHERNET_FIXTURE / "spec" / name).read_bytes()
               for name in ("cds.md", "tds.md", "requirements.yaml", "testplan.yaml"))
    # Editing the actual authored test must make the evidence stale.
    tests = run / "dv/model/ethernet_model_tests.py"
    tests.write_text(tests.read_text(encoding="utf-8") + "\n# Local test edit.\n",
                     encoding="utf-8")
    assert json.loads(invoke("mtest", "--summary", "--json"))["freshness"] == "STALE"
    invoke("mtest", "--validate")
    state = json.loads(invoke("mtest", "--show", "--json"))
    assert state["freshness"] == "STALE" and state["acceptance_freshness"] == "CLEAN"
    invoke("mtest", "--run")
    check_evidence(run)
