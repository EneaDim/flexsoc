"""Exercise Config clock intent and SDC with real RegGen and Slang."""
from __future__ import annotations
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
from scripts.run_ip_flow import seed_fixture, fixture_settings

import importlib.util
import json
import shutil

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI


def test_config_clock_contract_and_evidence(tmp_path, monkeypatch, capsys):
    """Accept optional clock intent in the current Config contract."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo"]) == 0
    assert cli(["config", "--validate"]) == 0
    settings = run / ".flexsoc/settings.json"
    values = json.loads(settings.read_text())
    assert "clock_domains" not in values
    values["clock_domains"] = [{"name": "main", "clock": "clk_i", "reset": "rst_ni",
                                  "reset_polarity": "active_low"}]
    settings.write_text(json.dumps(values))
    capsys.readouterr()
    assert cli(["config", "--show", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["freshness"] == "STALE"
    assert cli(["config", "--validate"]) == 0
    capsys.readouterr()
    assert cli(["config", "--show", "--json"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["freshness"] == "CLEAN"
    assert output["values"]["clock_domains"][0]["clock"] == "clk_i"
    bad = dict(values)
    bad["clock_domains"] = [dict(values["clock_domains"][0], reset_polarity="sideways")]
    settings.write_text(json.dumps(bad))
    assert cli(["config", "--validate"]) != 0
    settings.write_text(json.dumps(values))
    capsys.readouterr()
    assert cli(["config", "--show", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["freshness"] == "CLEAN"


@pytest.mark.parametrize("interface", ("reg_iface", "tlul", "axi_lite"))
@pytest.mark.parametrize("profile", ("single", "multi"))
def test_real_sdc_per_interface(tmp_path, monkeypatch, capsys, interface, profile):
    """Use real RegGen/Slang, then validate authored SDC and structural reports."""
    if shutil.which("slang") is None:
        pytest.skip("Slang executable is unavailable")
    missing = [name for name in ("hjson", "mako", "mistletoe")
               if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip("RegGen dependencies unavailable: " + ", ".join(missing))
    repository = TEST_REPOSITORY
    if not (repository / "vendor/opentitan_reggen/util/regtool.py").is_file():
        pytest.skip("vendored RegGen is unavailable")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo"]) == 0
    settings = run / ".flexsoc/settings.json"
    values = json.loads(settings.read_text())
    values["clock_domains"] = fixture_settings(profile)["clock_domains"]
    values["csr_banks"] = fixture_settings(profile)["csr_banks"]
    if not values.get("clock_domains"):
        values["clock_domains"] = fixture_settings(profile)["clock_domains"]
    seed_fixture(run, profile, 'design/rtl/csr', 'design/rtl/core')
    settings.write_text(json.dumps(values))
    for args in (("config", "--validate"), ("csr", "--validate"), ("csr", "--rtl"),
                 ("rtl", "--validate"),
                 ("rtl", "--top", "--itf", interface),
                 ("flist", "--run", "--itf", interface),
                 ("graph", "--run", "--itf", interface),
                 ("sdc", "--run", "--itf", interface)):
        assert cli(list(args)) == 0, f"real producer failed: {args}"
    sdc = run / "design/rtl/interfaces" / interface / "sdc/demo.sdc"
    assert sdc.is_file()
    assert "create_clock" in sdc.read_text()
    for section in ("PRIMARY CLOCKS", "CLOCK RELATIONSHIPS", "INPUT CONSTRAINTS",
                    "OUTPUT CONSTRAINTS", "TIMING EXCEPTIONS"):
        assert section in sdc.read_text()
    report = json.loads((sdc.parent / "results/summary.json").read_text())
    assert report["status"] in {"GENERATED", "PARTIAL"}
    assert report["checks"]["top_ports"] > 0
    capsys.readouterr()
    assert cli(["sdc", "--show", "--itf", interface, "--json"]) == 0
    observed = json.loads(capsys.readouterr().out)
    assert observed["authored_evidence"] == "MISSING"
    assert observed["execution_evidence"] == "CLEAN"
    before = {p: p.stat().st_mtime_ns for p in (sdc, sdc.parent / "results/summary.json")}
    assert cli(["sdc", "--summary", "--itf", interface]) == 0
    assert cli(["sdc", "--show", "--itf", interface]) == 0
    assert {p: p.stat().st_mtime_ns for p in before} == before
    assert cli(["sdc", "--run", "--itf", interface]) != 0
    sdc.write_text(sdc.read_text() + "# user correction\n")
    capsys.readouterr()
    assert cli(["sdc", "--summary", "--itf", interface, "--json"]) == 0
    observed = json.loads(capsys.readouterr().out)
    assert observed["execution_freshness"] == "STALE"
    assert cli(["sdc", "--validate", "--itf", interface]) == 0
    capsys.readouterr()
    assert cli(["sdc", "--show", "--itf", interface, "--json"]) == 0
    observed = json.loads(capsys.readouterr().out)
    assert observed["authored_evidence"] == "CLEAN"
    assert observed["execution_freshness"] == "STALE"
    assert cli(["sdc", "--run", "--force", "--itf", interface]) == 0
    assert "# user correction" not in sdc.read_text()
    capsys.readouterr()
    assert cli(["sdc", "--summary", "--itf", interface, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["authored_freshness"] == "STALE"


def test_sdc_requires_graph_without_silent_elaboration(tmp_path, monkeypatch, capsys):
    """Reject --run before Graph exists, without producing or accepting files."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--ws", str(run), "--name", "example"]) == 0
    settings = run / ".flexsoc/settings.json"
    config = json.loads(settings.read_text())
    config["clock_domains"] = [{"name": "main", "clock": "clk_i", "reset": "rst_ni",
                                "reset_polarity": "active_low"}]
    settings.write_text(json.dumps(config))
    assert cli(["config", "--validate"]) == 0
    assert cli(["sdc", "--run", "--itf", "axi_lite"]) != 0
    assert cli(["sdc", "--validate", "--itf", "axi_lite"]) != 0
    assert not (run / "design/rtl/interfaces/axi_lite/sdc").exists()
    assert not (run / "design/rtl/interfaces/axi_lite/graph").exists()
