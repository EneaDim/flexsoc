"""Run the authored dual-UART SoC fabric matrix through the actual public native workflow."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = TEST_REPOSITORY
FIXTURE = ROOT / "tests/fixtures/soc/uart_tlul_multi"


@pytest.mark.e2e
@pytest.mark.parametrize("buffered", (False, True))
@pytest.mark.parametrize("interface", ("tlul", "reg_iface", "axi_lite"))
def test_dual_uart_fabric(tmp_path, buffered, interface):
    """Verify both real serial masters and native fabric routing with Cocotb."""
    tools = ("fx", "slang", "verilator", "cocotb-config")
    modules = ("hjson", "mako", "cocotb", "cocotb_bus")
    missing = [tool for tool in tools if shutil.which(tool) is None]
    missing += [module for module in modules if importlib.util.find_spec(module) is None]
    if missing:
        pytest.skip("native SoC prerequisites unavailable: " + ", ".join(missing))
    run = tmp_path / "run"
    environment = dict(os.environ, XDG_CONFIG_HOME=str(tmp_path / "xdg"))

    def execute(*args):
        """Run one public CLI operation and preserve diagnostics on failure."""
        result = subprocess.run(["fx", *map(str, args), "--ws", str(run), "--isolated"],
                                cwd=ROOT, env=environment, capture_output=True, text=True, timeout=1000)
        assert result.returncode == 0, (args, result.stdout, result.stderr)

    execute("config", "--init", "--name", "demo_soc", "--kind", "soc")
    shutil.copyfile(FIXTURE.parent / "uart_tlul/settings.json", run / ".flexsoc/settings.json")
    execute("config", "--validate")
    execute("soc", "--setup", "--itf", interface, "--ip", "uart0=uart/1.0.0",
            "--ip", "gpio0=gpio/1.0.0", "--ip", "timer0=rv_timer/1.0.0", "--host", "uart0")
    authored = run / "design/soc"
    composition = json.loads((FIXTURE / "soc.hjson").read_text())
    for instance in composition["instances"]:
        instance["interface"] = interface
        for endpoint in instance["endpoints"]:
            if endpoint["type"] == "device":
                endpoint["protocol"] = interface
    # Exercise explicit native endpoint binding through the real public flow.
    master = composition["instances"][1]["endpoints"][0]
    master["name"] = "serial_master"
    master["ports"] = {name: name for name in ("req_o", "gnt_i", "addr_o", "we_o",
                       "wdata_o", "be_o", "valid_i", "rdata_i", "err_i")}
    (authored / "soc.hjson").write_text(json.dumps(composition))
    xbar = json.loads((FIXTURE / "xbar.hjson").read_text())
    xbar["protocol"] = interface
    for node in xbar["nodes"]:
        if node["endpoint"] == "uart1.host":
            node["endpoint"] = "uart1.serial_master"
    if buffered:
        for node in xbar["nodes"]:
            node["pipeline"] = True
    (authored / "xbar.hjson").write_text(json.dumps(xbar))
    execute("soc", "--import", "--library", ROOT / "hw/ips")
    execute("soc", "--validate")
    execute("soc", "--run")
    execute("flist", "--run", "--itf", interface)
    execute("graph", "--run", "--itf", interface)
    execute("sdc", "--run", "--itf", interface)
    execute("tb", "--setup", "--itf", interface, "--period-ns", 10)
    execute("tb", "--validate", "--itf", interface)
    execute("rtest", "--setup")
    relative = Path("dv/rtl/functional/scenarios")
    scenario = run / relative / "dual_host.py"
    (run / relative / "functional.py").rename(scenario)
    shutil.copyfile(FIXTURE / relative / scenario.name, scenario)
    execute("rtest", "--validate")
    execute("rtest", "--run", "--itf", interface, "--test", "dual_host")
    record = json.loads((run / "dv/rtl/functional/interfaces" / interface / "results/dual_host/run.json").read_text())
    assert record["status"] == "PASS" and record["checks_executed"] > 0
    assert record["inputs_applied"] > 0 and record["checks_failed"] == 0
