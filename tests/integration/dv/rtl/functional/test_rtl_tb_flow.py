"""Exercise the current TB templates and real Verilator/Slang/RegGen binaries."""
from __future__ import annotations
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
from scripts.run_ip_flow import seed_fixture, fixture_settings

import importlib.util
import json
import os
import subprocess
import sys
import shutil
import xml.etree.ElementTree as ET

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI


@pytest.mark.parametrize("profile,interface", (
    ("single", "axi_lite"),
    ("single", "reg_iface"),
    ("single", "tlul"),
    ("multi", "axi_lite"),
))
def test_real_rtl_testbench_and_python_csr_master(tmp_path, monkeypatch, capsys,
                                                    profile, interface):
    """Simulate actual RTL: built-in Cocotb CSR transport uses the generated Python register map."""
    missing_tools = [name for name in ("slang", "verilator", "make", "fst2vcd") if shutil.which(name) is None]
    missing_modules = [name for name in ("hjson", "mako", "mistletoe")
                       if importlib.util.find_spec(name) is None]
    if shutil.which("cocotb-config") is None:
        missing_tools.append("cocotb-config")
    if importlib.util.find_spec("cocotb") is None:
        missing_modules.append("cocotb")
    if interface == "axi_lite" and importlib.util.find_spec("cocotbext") is None:
        missing_modules.append("cocotbext-axi")
    if missing_tools or missing_modules:
        pytest.skip("real-tool prerequisites missing: " + ", ".join(missing_tools + missing_modules))
    repository = TEST_REPOSITORY
    if not (repository / "vendor/opentitan_reggen/util/regtool.py").is_file():
        pytest.skip("vendored RegGen is unavailable")
    monkeypatch.chdir(repository)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()

    def execute(*arguments):
        """Invoke the real public CLI, retaining diagnostics for failed producers."""
        assert cli([str(argument) for argument in arguments]) == 0, arguments
        capsys.readouterr()

    execute("config", "--init", "--ws", run, "--name", "demo")
    settings = run / ".fx/settings.json"
    config = json.loads(settings.read_text())
    from scripts.run_ip_flow import verification_interfaces
    config["verification_interfaces"] = verification_interfaces(profile)
    config["clock_domains"] = fixture_settings(profile)["clock_domains"]
    config["csr_banks"] = fixture_settings(profile)["csr_banks"]
    if not config.get("clock_domains"):
        config["clock_domains"] = fixture_settings(profile)["clock_domains"]
    seed_fixture(run, profile, 'design/rtl/csr', 'design/rtl/core', 'design/model', 'dv/model', 'dv/rtl/functional')
    settings.write_text(json.dumps(config))
    execute("config", "--validate")
    execute("csr", "--validate")
    execute("csr", "--validate")
    execute("csr", "--rtl")
    execute("csr", "--py")
    execute("model", "--validate")
    execute("mtest", "--validate")
    execute("mtest", "--run")
    execute("rtest", "--setup")
    execute("rtest", "--validate")

    execute("rtest", "--validate")
    execute("rtl", "--validate")
    execute("rtl", "--validate")
    execute("rtl", "--top", "--itf", interface)
    execute("flist", "--run", "--itf", interface)
    execute("graph", "--run", "--itf", interface)
    execute("tb", "--setup", "--itf", interface,
            "--period-ns", "10")
    execute("tb", "--validate", "--itf", interface)
    execute("rtest", "--run", "--itf", interface,
            "--test", "smoke")
    assert cli(["rtest", "--show", "--json",                 "--itf", interface, "--test", "smoke"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "PASS"
    assert result["evidence_state"] == "CLEAN"
    assert result["inputs_applied"] > 0
    assert result["checks_executed"] > 0
    assert result["checks_failed"] == 0
    assert (run / ".fx/evidence/dv/rtl/functional/execution" / interface /
            "smoke/evidence.json").is_file()

    # Prepare the actual Verilator FST via the public CLI without a display.
    artifacts = run / "dv/rtl/functional/interfaces" / interface / "results/smoke"
    evidence = run / ".fx/evidence/dv/rtl/functional/execution" / interface / "smoke/evidence.json"
    recorded = {p: p.read_bytes() for p in (artifacts / "wave.fst", artifacts / "run.json", evidence)}
    env = dict(os.environ, FLEXSOC_ISOLATED="0")
    def fx(*args):
        """Use fresh public CLI processes to prove persistent option precedence."""
        completed = subprocess.run([sys.executable, "-m", "flexsoc.interfaces.cli.main", *args],
                                   env=env, capture_output=True, text=True, timeout=90)
        assert completed.returncode == 0, (args, completed.stdout, completed.stderr)
        return json.loads(completed.stdout)

    first = fx("rtest", "--wave", "--itf", interface, "--test", "smoke", "--viewer", "surfer",
               "--display-backend", "x11", "--wave-format", "auto", "--wave-view", "functional",
               "--prepare-only", "--json")
    details = first["viewer_details"]
    assert first["viewer_status"] == "PREPARED" and details["format"] == "vcd"
    assert details["selected_signals"] > 0 and details["value_changes"] > 0
    assert {group["name"] for group in details["groups"]} >= ({"Clock and reset", "Input - samples_in", "Output - samples_out"} if profile == "single" else {"Clock and reset", "Input - adc_in", "Input - tx_loopback_in", "Output - symbols_out"})
    second = fx("rtest", "--wave", "--prepare-only", "--viewer", "gtkwave", "--wave-view", "ports")
    details = second["viewer_details"]
    assert details["format"] == "fst" and details["cache_hit"] and details["view"] == "ports"
    assert details["requested_backend"] == "x11" and second["interface"] == interface
    third = fx("rtest", "--wave", "--prepare-only")
    assert third["viewer"] == "gtkwave" and third["viewer_details"]["view"] == "ports"
    assert third["viewer_details"]["cache_hit"] and third["test"] == "smoke"
    assert all(p.read_bytes() == content for p, content in recorded.items())
    assert fx("rtest", "--show")["evidence_state"] == "CLEAN"
    preferences = fx("config", "--show", "--options")
    assert preferences["rtest"]["display_backend"] == "x11"
    assert preferences["rtest"]["wave_format"] == "auto"
    assert preferences["rtest"]["wave_view"] == "ports"

    group_name = "adaptation" if profile == "single" else "timing_recovery"
    group_file = run / "dv/rtl/functional/layouts" / (group_name + ".json")
    old_groups = group_file.read_bytes()
    selected_groups = fx("rtest", "--wave", "--prepare-only", "--wave-layout", str(group_file))
    details = selected_groups["viewer_details"]
    assert details["view"] == "authored" and details["layout_source"] == str(group_file)
    block = ".u_equalizer." if profile == "single" else ".u_timing."
    assert any(block in signal for group in details["groups"] for signal in group["signals"])
    assert group_file.read_bytes() == old_groups
    assert all(p.read_bytes() == content for p, content in recorded.items())
    fx("config", "--unset-option", "rtest.wave_layout")

    if profile == "multi":
        custom = tmp_path / "custom.gtkw"
        custom.write_bytes((artifacts / "viewer/wave.gtkw").read_bytes())
        original_layout = custom.read_bytes()
        selected = fx("rtest", "--wave", "--prepare-only", "--wave-layout", str(custom), "--wave-format", "vcd")
        assert selected["viewer_details"]["custom_layout"] and selected["viewer_details"]["format"] == "vcd"
        reused = fx("rtest", "--wave", "--prepare-only")
        assert reused["viewer_details"]["layout"] == str(custom)
        assert reused["viewer_details"]["format"] == "vcd" and custom.read_bytes() == original_layout
        fx("config", "--unset-option", "rtest.wave_layout")
        automatic = fx("rtest", "--wave", "--prepare-only", "--wave-format", "auto")
        assert not automatic["viewer_details"]["custom_layout"] and automatic["viewer_details"]["format"] == "fst"

    if profile == "single":
        # Deliberately corrupt one authored expectation and prove real Cocotb FAIL.
        case = run / "dv/rtl/functional/scenarios/smoke.py"
        original = case.read_text(encoding="utf-8")
        # Mutate only the expected record, not the input, RTL or runtime.
        marker = 'StreamExpectation(expected)'
        assert original.count(marker) == 1
        mutated = original.replace(marker, 'StreamExpectation(({"result": expected[0]["result"] ^ 1}, *expected[1:]))', 1)
        case.write_text(mutated, encoding="utf-8")
        execute("rtest", "--validate")
        code = cli(["rtest", "--run", "--itf", interface, "--test", "smoke"])
        assert code != 0, "a deliberately incorrect expected output must fail real RTL simulation"
        assert "FAIL" in capsys.readouterr().out
        # A compiler or import error must not satisfy this negative scenario.
        artifacts = run / "dv/rtl/functional/interfaces" / interface / "results/smoke"
        cases = ET.parse(artifacts / "results.xml").findall(".//testcase")
        assert len(cases) == 1
        assert cases[0].find("failure") is not None or cases[0].find("error") is not None
        trace = [json.loads(line) for line in (artifacts / "control.jsonl").read_text().splitlines()]
        assert trace[-1]["op"] == "complete" and trace[-1]["status"] == "FAIL"
        assert "samples_out.result: got=" in trace[-1]["error"]

        failed = json.loads((artifacts / "run.json").read_text())
        assert failed["metrics"]["execution_seconds"] > 0
        assert failed["metrics"]["scoreboard"]["failed_checks"] > 0
        assert failed["metrics"]["results_bytes"] > 0
        execute("rtest", "--report", "--itf", interface, "--test", "smoke")
        html = (run / "dv/rtl/functional/reports" / interface / "scenario-smoke.html").read_text()
        assert 'class="FAIL"' in html and "got=" in html and "results.xml" in html
