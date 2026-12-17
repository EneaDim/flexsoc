"""Public-CLI, real-tool Multi RX/FIFO/DSP functional simulation regression."""

from __future__ import annotations
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
from scripts.run_ip_flow import seed_fixture, fixture_settings

import importlib.util
import json
import shutil

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI


@pytest.mark.integration
def test_real_multi_pipeline_async_clocks_and_backpressure(tmp_path, monkeypatch, capsys):
    """Run the generated three-clock top through AXI-Lite, FIFO and DSP.

    Model-to-RTL cross-check is intentionally not generalized here: the authored
    RTL scenario vectors remain the expected-output source for this TB gate.
    """
    tools = ("slang", "verilator", "cocotb-config")
    modules = ("cocotb", "hjson", "mako", "mistletoe")
    absent = [item for item in tools if shutil.which(item) is None]
    absent += [item for item in modules if importlib.util.find_spec(item) is None]
    if absent:
        pytest.skip("real RTL simulation prerequisites missing: " + ", ".join(absent))
    repository = TEST_REPOSITORY
    if not (repository / "vendor/opentitan_reggen/util/regtool.py").is_file():
        pytest.skip("vendored RegGen is unavailable")

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(repository)
    run = tmp_path / "multi"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()

    def execute(*arguments):
        assert cli([str(item) for item in arguments]) == 0, arguments
        capsys.readouterr()

    execute("config", "--init", "--ws", run, "--name", "demo")
    path = run / ".fx/settings.json"
    values = json.loads(path.read_text())
    from scripts.run_ip_flow import verification_interfaces
    values["verification_interfaces"] = verification_interfaces("multi")
    values["clock_domains"] = fixture_settings("multi")["clock_domains"]
    values["csr_banks"] = fixture_settings("multi")["csr_banks"]
    if not values.get("clock_domains"):
        values["clock_domains"] = fixture_settings("multi")["clock_domains"]
    seed_fixture(run, "multi", 'design/rtl/csr', 'design/rtl/core', 'design/model', 'dv/model', 'dv/rtl/functional')
    path.write_text(json.dumps(values, indent=2) + "\n")
    execute("config", "--validate")

    for args in (("csr", "--validate"), ("csr", "--rtl"), ("csr", "--py"),
                 ("model", "--validate"),
                 ("mtest", "--validate"),
                 ("mtest", "--run"),
                 ("rtest", "--setup"),
                 ("rtest", "--validate"),
                 ("rtl", "--validate"),
                 ("rtl", "--top", "--itf", "axi_lite"),
                 ("flist", "--run", "--itf", "axi_lite"),
                 ("graph", "--run", "--itf", "axi_lite")):
        execute(*args)

    scenarios = ("smoke", "gearbox_order", "interpolation", "source_switch", "async_clocks", "backpressure")
    execute("tb", "--setup", "--itf", "axi_lite",
            "--period-ns", "10")
    execute("tb", "--validate", "--itf", "axi_lite")

    generated = (run / "dv/rtl/functional/interfaces/axi_lite/tb/cocotb/demo_tb.py").read_text()
    for domain in values["clock_domains"]:
        assert domain["clock"] in generated
    assert "tb.add_clock('clk_tx_i', 7000, True)" in generated
    assert "tb.add_clock('clk_dsp_i', 4000, True)" in generated

    for scenario in scenarios:
        execute("rtest", "--run", "--itf", "axi_lite",
                "--test", scenario)
        assert cli(["rtest", "--show", "--json",                     "--itf", "axi_lite", "--test", scenario]) == 0
        result = json.loads(capsys.readouterr().out)
        assert result["status"] == "PASS", (scenario, result)
        assert result["checks_executed"] > 0, (scenario, result)
        assert result["checks_failed"] == 0, (scenario, result)
        assert result["transactions_completed"] > 0, (scenario, result)
        evidence = run / ".fx/evidence/dv/rtl/functional/execution/axi_lite" / scenario / "evidence.json"
        assert evidence.is_file()
    assert (run / "dv/rtl/functional/interfaces/axi_lite/results/backpressure/sim.log").is_file()
