"""Real instrumented Cocotb coverage, without mocked RTL tools or fake reports."""
from __future__ import annotations
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
from scripts.run_ip_flow import seed_fixture, fixture_settings

import importlib.util
import json
import shutil

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI


def test_instrumented_cocotb_verilator_coverage_uses_real_files(tmp_path, monkeypatch, capsys):
    """Drive a real Single DUT, then merge only measured Verilator coverage."""
    tools = ("slang", "verilator", "verilator_coverage", "cocotb-config", "make")
    modules = ("hjson", "mako", "mistletoe", "cocotb")
    missing = [item for item in tools if not shutil.which(item)]
    missing.extend(item for item in modules if importlib.util.find_spec(item) is None)
    repo = TEST_REPOSITORY
    if missing or not (repo / "vendor/opentitan_reggen/util/regtool.py").is_file():
        pytest.skip("real tool prerequisites unavailable: " + ", ".join(missing))
    monkeypatch.chdir(repo)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    steps = (
        ("config", "--init", "--ws", str(run), "--name", "demo"),
        # Config validation follows the explicit clock-domain update below.
        ("csr", "--validate"),
        ("csr", "--rtl"),
        ("csr", "--py"),
        ("model", "--validate"),
        ("mtest", "--validate"),
        ("mtest", "--run"),
        ("rtl", "--validate"),
        ("rtl", "--top", "--itf", "reg_iface"),
        ("flist", "--run", "--itf", "reg_iface"),
        ("graph", "--run", "--itf", "reg_iface"),
        ("rtest", "--setup"),
        ("rtest", "--validate"),

        ("tb", "--setup", "--itf", "reg_iface", "--period-ns", "10"),
        ("tb", "--validate", "--itf", "reg_iface"),
        ("rtest", "--run", "--itf", "reg_iface", "--test", "smoke", "--coverage", "--seed", "42"),
        ("coverage", "--run", "--itf", "reg_iface"),
        ("coverage", "--validate", "--itf", "reg_iface"),
    )
    assert cli(list(steps[0])) == 0
    settings = run / ".fx/settings.json"
    values = json.loads(settings.read_text())
    from scripts.run_ip_flow import verification_interfaces
    values["verification_interfaces"] = verification_interfaces("single")
    values["clock_domains"] = [{"name": "main", "clock": "clk_i", "reset": "rst_ni",
                                "reset_polarity": "active_low"}]
    values["csr_banks"] = fixture_settings("single")["csr_banks"]
    if not values.get("clock_domains"):
        values["clock_domains"] = fixture_settings("single")["clock_domains"]
    seed_fixture(run, "single", 'design/rtl/csr', 'design/rtl/core', 'design/model', 'dv/model', 'dv/rtl/functional')
    settings.write_text(json.dumps(values))
    assert cli(["config", "--validate"]) == 0
    for args in steps[1:]:
        capsys.readouterr()
        if args[:2] == ("rtest", "--run"):
            monkeypatch.delenv("FLEXSOC_ISOLATED", raising=False)
        assert cli(list(args)) == 0, f"real CLI stage failed: {args}"
        if args[:2] == ("coverage", "--run"):
            rendered = capsys.readouterr()
            assert "Merge coverage databases / Verilator Coverage" in rendered.err
            assert "Annotate source coverage / Verilator Coverage" in rendered.err
            assert "Aggregation result" in rendered.out and "Not assessed (no coverage target)" in rendered.out
            assert "Included coverage databases" not in rendered.out
            assert "Result: PASS; Freshness:" not in rendered.out
        if args[:2] == ("tb", "--validate"):
            tb = run / "dv/rtl/functional/interfaces/reg_iface/tb/cocotb"
            assert {path.name for path in tb.iterdir()} == {"demo_tb.sv", "demo_tb.py", "Makefile"}
    root = run / "dv/rtl/functional/coverage/reg_iface"
    database = run / "dv/rtl/functional/interfaces/reg_iface/results/smoke/coverage.dat"
    assert database.stat().st_size > 0
    assert (root / "merged.dat").stat().st_size > 0
    assert (root / "summary.json").is_file()

    report = json.loads((root / "summary.json").read_text())
    assert report["status"] == "PASS" and report["total"]["total"] > 0
    assert (root / "coverage.log").is_file()
    evidence = run / ".fx/evidence/dv/rtl/coverage/reg_iface/evidence.json"
    assert evidence.is_file()
    assert database.relative_to(run).as_posix() in json.loads(evidence.read_text())["inputs"]
    files = (database, root / "merged.dat", root / "summary.json")
    evidence_bytes = evidence.read_bytes()
    evidence_before = evidence.stat().st_mtime_ns
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in files}
    for action in ("--summary", "--show", "--validate"):
        capsys.readouterr()
        assert cli(["coverage", action, "--itf", "reg_iface"]) == 0
        rendered = capsys.readouterr()
        # Only the detailed view exposes the included database inventory.
        assert ("Included coverage databases" in rendered.out) == (action == "--show")
        if action == "--show":
            assert "smoke" in rendered.out
        assert "Merge coverage databases / Verilator Coverage" not in rendered.err
        assert "Annotate source coverage / Verilator Coverage" not in rendered.err
    assert before == {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in files}
    assert evidence.read_bytes() == evidence_bytes
    assert evidence.stat().st_mtime_ns > evidence_before
    # Report the actual sealed simulation and coverage data, without another EDA run.
    output = database.parent
    record = json.loads((output / "run.json").read_text())
    metrics = record["metrics"]
    assert metrics["execution_seconds"] > 0 and metrics["process_seconds"] > 0
    assert metrics["simulation_time_ps"] > 0 and metrics["results_bytes"] > 0
    assert metrics["build_bytes"] > 0 and metrics["scoreboard"]["passed_checks"] > 0
    assert metrics["scoreboard"]["unexpected_transactions"] == 0
    assert metrics["scoreboard"]["pending_transactions"] == 0
    assert report["metrics"]["execution_seconds"] > 0 and report["metrics"]["results_bytes"] > 0
    assert cli(["rtest", "--report", "--itf", "reg_iface", "--test", "smoke"]) == 0
    html = (run / "dv/rtl/functional/reports/reg_iface/scenario-smoke.html").read_text()
    assert 'class="PASS"' in html and "results.xml" in html and "aggregate coverage" in html
    assert "control.jsonl" in html and "Simulation time (ps)" in html
    assert "Stream Explorer" in html and "CSR Explorer" in html
    assert before == {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in files}
    # A non-instrumented run supersedes its old database; saved coverage is stale.
    # Override only coverage after the first actual instrumented run.
    assert cli(["rtest", "--run", "--no-coverage"]) == 0
    updated = json.loads((output / "run.json").read_text())
    assert updated["seed"] == 42 and updated["coverage"] is False
    assert not database.exists()
    assert cli(["coverage", "--validate", "--itf", "reg_iface"]) != 0
    assert cli(["coverage", "--run", "--itf", "reg_iface"]) != 0
