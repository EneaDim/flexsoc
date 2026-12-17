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
    (run / ".fx/settings.json").write_text(json.dumps(fixture_settings("single")))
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
    # Legacy user-authored files are neither read nor tracked by either stage.
    legacy = run / "dv/rtl/cdc/reg_iface/intent.tcl"
    legacy.write_text("Unsupported legacy content must not be interpreted.\n")
    for scope in ("cdc", "rdc"):
        assert cli([scope, "--validate", "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["freshness"] == "CLEAN"
        assert cli([scope, "--run", "--json"]) == 0
        result = json.loads(capsys.readouterr().out)
        assert result["freshness"] == "CLEAN" and result["integrity"] == "VERIFIED"
        assert result["technical_status"] == "REVIEW"
    assert legacy.read_text() == "Unsupported legacy content must not be interpreted.\n"
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in before} == before
    core = run / "design/rtl/core/demo_core.sv"
    core.write_text(core.read_text() + "\n// Changed source.\n")
    for scope in ("cdc", "rdc"):
        assert cli([scope, "--summary", "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["freshness"] == "STALE"
