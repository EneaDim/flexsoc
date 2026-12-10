"""Verify independent CDC/RDC reports from an actual Slang-produced graph."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import importlib.util
import json
from pathlib import Path
import shutil
import pytest
from flexsoc.interfaces.cli.main import FlexSoCCLI
from scripts.run_ip_flow import seed_fixture, fixture_settings


@pytest.mark.eda
def test_real_graph_consumers(tmp_path, capsys, monkeypatch):
    """Exercise actual Graph production, both consumers, and upstream invalidation."""
    if not shutil.which("slang"):
        pytest.skip("Slang executable is unavailable")
    missing = [name for name in ("hjson", "mako", "mistletoe") if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip("RegGen dependencies unavailable: " + ", ".join(missing))
    root = TEST_REPOSITORY
    if not (root / "vendor/opentitan_reggen/util/regtool.py").is_file():
        pytest.skip("vendored RegGen unavailable")
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo"]) == 0
    (run / ".flexsoc/settings.json").write_text(json.dumps(fixture_settings("single")))
    seed_fixture(run, "single", "design/rtl/csr", "design/rtl/core", name="demo")
    for args in (("config", "--validate"), ("csr", "--validate"), ("csr", "--rtl"),
                 ("rtl", "--validate"), ("rtl", "--top", "--itf", "reg_iface"),
                 ("flist", "--run", "--itf", "reg_iface"), ("graph", "--run", "--itf", "reg_iface")):
        assert cli(list(args)) == 0, args
    graph = run / "design/rtl/interfaces/reg_iface/graph"
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in graph.iterdir() if p.is_file()}
    for scope in ("cdc", "rdc"):
        capsys.readouterr()
        assert cli([scope, "--run", "--json"]) == 0
        result = json.loads(capsys.readouterr().out)
        assert result["technical_status"] == "REVIEW"
        assert result["freshness"] == "CLEAN"
        assert result["integrity"] == "VERIFIED"
        assert result["details"]["sequential_elements"] > 0
        assert result["review"]["status"] == "OPEN"
        technical = {Path(result[k]): Path(result[k]).read_bytes() for k in ("summary", "report")}
        # These are test-only engineering decisions in an isolated temporary run.
        metadata = ["-m", "Test-only acceptance", "--reviewer", "pytest", "--reference", "test fixture"]
        assert cli([scope, "--accept", "coverage:all", *metadata, "--json"]) == 0
        accepted = json.loads(capsys.readouterr().out)
        assert accepted["review"]["dimensions"]["coverage"] == "PASS_REVIEWED"
        assert accepted["technical_status"] == "REVIEW"
        if accepted["review"]["status"] == "OPEN":
            assert cli([scope, "--accept", "all", *metadata, "--json"]) == 0
            accepted = json.loads(capsys.readouterr().out)
        assert accepted["review"]["status"] == "PASS_REVIEWED"
        assert cli([scope, "--summary", "--require-closed", "--json"]) == 0
        capsys.readouterr()
        assert cli([scope, "--revoke", "coverage:all", *metadata, "--json"]) == 0
        reopened = json.loads(capsys.readouterr().out)
        assert reopened["review"]["status"] == "OPEN"
        assert cli([scope, "--summary", "--require-closed", "--json"]) == 1
        capsys.readouterr()
        assert all(path.read_bytes() == value for path, value in technical.items())
    intent = run / "dv/rtl/cdc/reg_iface/intent.tcl"
    # The fixture has a real data input and configured boundary clock.
    index = json.loads((graph / "graph.json").read_text())
    config = fixture_settings("single")
    clock = config["clock_domains"][0]["clock"]
    excluded = {d["clock"] for d in config["clock_domains"]} | {d.get("reset") for d in config["clock_domains"]}
    data_port = next(p["name"] for p in index["ports"] if p["direction"] == "input" and p["name"] not in excluded)
    intent.write_text(f"accellera_cdc::set_module -name {index['top']}\n"
                      f"accellera_cdc::set_port -name {data_port} -direction input -cdc_static {clock}\n")
    assert cli(["cdc", "--validate", "--json"]) == 1
    stale = json.loads(capsys.readouterr().out)
    assert stale["freshness"] == "STALE" and stale["review"]["status"] == "STALE"
    assert stale["review"]["ledger_state"] == "STALE"
    assert cli(["rdc", "--validate", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["freshness"] == "CLEAN"
    assert cli(["cdc", "--run", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["freshness"] == "CLEAN" and result["integrity"] == "VERIFIED"
    assert result["review"]["ledger_state"] == "STALE" and result["review"]["status"] == "OPEN"
    check = next(c for c in result["details"]["checks"] if c["id"] == "CDC-017")
    assert check["status"] == "REVIEW" and check["findings"][0]["port"] == data_port
    intent.write_text(f"accellera_cdc::set_module -name {index['top']}\n"
                      "accellera_cdc::set_port -name nonexistent_port -direction input -cdc_static " + clock + "\n")
    assert cli(["cdc", "--validate", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["freshness"] == "STALE"
    assert cli(["cdc", "--run", "--json"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["technical_status"] == "FAIL" and result["freshness"] == "CLEAN"
    assert cli(["cdc", "--accept", "all", *metadata, "--json"]) == 0
    failed = json.loads(capsys.readouterr().out)
    assert failed["review"]["status"] == "FAIL" and failed["technical_status"] == "FAIL"
    assert cli(["cdc", "--summary", "--require-closed", "--json"]) == 1
    capsys.readouterr()
    assert cli(["cdc", "--validate", "--json"]) == 0
    capsys.readouterr()
    intent.unlink()
    assert cli(["cdc", "--validate", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["freshness"] == "STALE"
    assert cli(["cdc", "--run", "--json"]) == 0
    capsys.readouterr()
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in before} == before
    core = run / "design/rtl/core/demo_core.sv"
    core.write_text(core.read_text() + "\n// Changed source.\n")
    for scope in ("cdc", "rdc"):
        assert cli([scope, "--summary", "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["freshness"] == "STALE"
