"""Exercise tutorial L1 and RTL workflows using real public CLI processes."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import importlib.util
import json
import os
import shutil
import subprocess
import sys

import pytest
from flexsoc.tasks.dv.rtl.functional.tests import scenario_sources
from scripts.run_ip_flow import fixture_settings


SCRIPT = TEST_REPOSITORY / "scripts/run_ip_flow.py"
REPOSITORY = SCRIPT.parents[1]


@pytest.mark.e2e
@pytest.mark.parametrize("profile", ("single", "multi", "ethernet"))
def test_full_workflow_with_real_dv(tmp_path, profile):
    """Run real L1, RTL, CSR, and DV producers without repeating CSR generation.

    No simulator is stubbed: missing external prerequisites skip the test,
    while a real RTL or Cocotb failure fails the test with full diagnostics.
    """
    required_tools = ("fx", "slang", "verilator", "verilator_coverage", "cocotb-config")
    required_modules = ("cocotb", "cocotbext", "hjson", "mako", "mistletoe")
    missing = [name for name in required_tools if shutil.which(name) is None]
    missing += [name for name in required_modules
                if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip("real DV prerequisites missing: " + ", ".join(missing))
    if not (REPOSITORY / "vendor/opentitan_reggen/util/regtool.py").is_file():
        pytest.skip("vendored RegGen is unavailable")

    run = tmp_path / f"full_{profile}_dv"
    command = [sys.executable, str(SCRIPT), "--profile", profile, "--run", str(run),
               "--library", str(tmp_path / "library"), "--languages", "python"]
    environment = os.environ.copy()
    environment["XDG_CONFIG_HOME"] = str(tmp_path / "xdg")
    result = subprocess.run(command, cwd=REPOSITORY, env=environment,
                            capture_output=True, text=True, timeout=1800,
                            check=False)
    assert result.stdout.count("+ fx csr --py") == 1, (result.stdout, result.stderr)
    assert result.returncode == 0, (result.stdout, result.stderr)
    original = run
    run = original.with_name(f"{original.name}_l1_reloaded")
    # Full continues in the checkpoint, not in the original L1 workspace.
    assert not (original / "design/rtl").exists()
    assert (run / ".fx/qualification/L1/qualification.json").is_file()
    name = fixture_settings(profile)["name"]
    assert sorted(p.name for p in (run / "design/rtl/csr/py").iterdir() if p.is_file()) == [f"{name}_regmap.py"]
    scenarios = {p.stem for p in scenario_sources(run / "dv/rtl/functional/scenarios")}
    assert scenarios and ("gmii_min_1000" if profile == "ethernet" else "smoke") in scenarios
    for interface in ("reg_iface", "tlul", "axi_lite"):
        tb_root = run / "dv/rtl/functional/interfaces" / interface / "tb/cocotb"
        assert {p.name for p in tb_root.iterdir() if p.is_file()} == {f"{name}_tb.sv", f"{name}_tb.py", "Makefile"}
        for scenario in scenarios:
            folder = tb_root.parent.parent / "results" / scenario
            record = json.loads((folder / "run.json").read_text())
            assert record["status"] == "PASS" and record["checks_executed"] > 0
            assert record["inputs_applied"] > 0 and record["checks_failed"] == 0
            assert (folder / "coverage.dat").stat().st_size > 0
            assert (folder / "config.json").is_file()
            trace = [json.loads(line) for line in (folder / "control.jsonl").read_text().splitlines()]
            assert trace[-1]["op"] == "complete" and trace[-1]["status"] == "PASS"
            # CSR-only scenarios have native control events/checks, not packet vectors.
            if not (profile == "ethernet" and scenario in {
                    "smoke", "reset_defaults", "control_rw", "ifg_rw", "irq_enable_rw"}):
                for category in ("inputs", "requested", "accepted", "expected", "actual"):
                    assert any((folder / category).iterdir()), (profile, interface, scenario, category)
        l2_trace = json.loads((run / ".fx/trace/L2" / interface / "summary.json").read_text())
        assert l2_trace["interface"] == interface
        assert l2_trace["scenarios"] == dict.fromkeys(scenarios, "PASS")
        # Ethernet has declared allocations without implemented scenarios; preserve
        # those gaps rather than treating a passing executed inventory as closure.
        if profile in ("single", "multi"):
            assert not l2_trace["issues"], l2_trace["issues"]
        coverage = json.loads((run / "dv/rtl/functional/coverage" / interface / "summary.json").read_text())
        assert coverage["status"] == "PASS" and coverage["total"]["total"] > 0
        assert set(coverage["scenarios"]) == scenarios
    steps = json.loads((run / ".fx/workflow_summary.json").read_text())["steps"]
    assert all(step["workspace"] == str(run) for step in steps
               if step["command"][1] in {"csr", "rtl", "flist", "graph", "sdc", "lint", "cdc", "rdc", "tb", "rtest", "coverage"})
    for interface in ("reg_iface", "tlul", "axi_lite"):
        commands = [step["command"][1:3] for step in steps
                    if "--itf" in step["command"] and
                    step["command"][step["command"].index("--itf") + 1] == interface]
        order = [("graph", "--run"), ("graph", "--validate"), ("sdc", "--run"),
                 ("lint", "--run"), ("lint", "--validate"), ("cdc", "--run"), ("cdc", "--validate"),
                 ("rdc", "--run"), ("rdc", "--validate"), ("tb", "--setup"),
                 ("rtest", "--run"), ("trace", "--run"), ("coverage", "--run")]
        indices = [commands.index(list(item)) for item in order]
        assert indices == sorted(indices)
        for stage in ("cdc", "rdc"):
            assert (run / "dv/rtl" / stage / interface / "summary.json").is_file()
    assert not (run / "dv/rtl/functional/tests").exists()


@pytest.mark.e2e
@pytest.mark.parametrize("profile,count", (("single", 11), ("multi", 11), ("ethernet", 21),
                                                   ("gpio", 9), ("rv_timer", 10), ("uart", 20)))
def test_dv_setup_only(tmp_path, profile, count):
    """Use actual generators and Slang without launching functional simulation."""
    missing = [name for name in ("fx", "slang") if not shutil.which(name)]
    missing += [name for name in ("hjson", "mako", "mistletoe")
                if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip("real setup prerequisites missing: " + ", ".join(missing))
    if not (REPOSITORY / "vendor/opentitan_reggen/util/regtool.py").is_file():
        pytest.skip("vendored RegGen unavailable")
    run = tmp_path / profile
    environment = dict(os.environ, XDG_CONFIG_HOME=str(tmp_path / "xdg"))
    result = subprocess.run([sys.executable, str(SCRIPT), "--flow", "both", "--profile", profile,
                             "--run", str(run), "--period-ns", "10", "--dv-setup", "--languages", "python"],
                            cwd=REPOSITORY, env=environment, capture_output=True, text=True, timeout=600)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert "+ fx rtest --run" not in result.stdout
    root = run / "dv/rtl/functional"
    assert len(scenario_sources(root / "scenarios")) == count
    top = fixture_settings(profile)["name"]
    for interface in ("reg_iface", "tlul", "axi_lite"):
        folder = root / "interfaces" / interface
        assert {p.name for p in (folder / "tb/cocotb").iterdir() if p.is_file()} == {
            f"{top}_tb.sv", f"{top}_tb.py", "Makefile"}
        graph = json.loads((run / "design/rtl/interfaces" / interface / "graph/graph.json").read_text())
        assert "boundary" in graph and all("datatype" in port for port in graph["ports"])
        if profile == "uart":
            assert len(graph["ports"]) == 16 and "EnableHost" in graph["boundary"]["parameter_names"]
        if profile in {"single", "multi"}:
            expected = ["NumTaps"] if profile == "single" else ["GearboxFactor", "TxFifoDepth", "AdcFifoDepth", "SamplesPerSymbol"]
            assert graph["boundary"]["parameter_names"] == expected
        assert not (folder / "results").exists()
