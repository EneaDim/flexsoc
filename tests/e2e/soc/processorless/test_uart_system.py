"""Exercise tutorial L1 and RTL workflows using real public CLI processes."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import importlib.util
import json
import os
import shutil
import subprocess

import pytest


SCRIPT = TEST_REPOSITORY / "scripts/run_ip_flow.py"
REPOSITORY = SCRIPT.parents[1]


@pytest.mark.e2e
@pytest.mark.parametrize("interface", ("tlul", "reg_iface", "axi_lite"))
@pytest.mark.parametrize("buffered", (False, True))
def test_uart_soc(tmp_path, buffered, interface):
    """Run the actual generated SoC through UART RX/TX with native Verilator/Cocotb."""
    required = ("fx", "slang", "verilator", "verilator_coverage", "cocotb-config", "verible-verilog-syntax", "verible-verilog-lint")
    missing = [tool for tool in required if shutil.which(tool) is None]
    missing += [module for module in ("hjson", "mako", "cocotb", "cocotb_bus")
                if importlib.util.find_spec(module) is None]
    if missing:
        pytest.skip("Native SoC prerequisites unavailable: " + ", ".join(missing))
    run = tmp_path / "run"
    common = REPOSITORY / "tests/fixtures/soc/uart_tlul"
    fixture = common.parent / f"uart_{interface}"
    environment = dict(os.environ, XDG_CONFIG_HOME=str(tmp_path / "xdg"),
                       FLEXSOC_WS=str(run), FLEXSOC_ISOLATED="0")

    def execute(*args, screening=False):
        """Use one real public command and preserve diagnostics on failure."""
        result = subprocess.run(["fx", *map(str, args)],
                                cwd=REPOSITORY, env=environment, capture_output=True,
                                text=True, timeout=1000)
        if screening:
            observed = json.loads(result.stdout)
            assert observed["technical_status"] in {"PASS", "REVIEW", "FAIL"}
            assert result.returncode == (1 if observed["technical_status"] == "FAIL" else 0), (args, result.stderr)
            assert (observed["freshness"], observed["integrity"], observed["upstream"]) == ("CLEAN", "VERIFIED", "CLEAN")
            return observed["details"]
        assert result.returncode == 0, (args, result.stdout, result.stderr)

    execute("config", "--init", "--name", "demo_soc", "--kind", "soc")
    shutil.copyfile(common / "settings.json", run / ".fx/settings.json")
    execute("config", "--validate")
    execute("config", "--itf", interface)
    execute("soc", "--setup", "--ip", "uart0=uart/1.0.0",
            "--ip", "gpio0=gpio/1.0.0", "--ip", "timer0=rv_timer/1.0.0", "--host", "uart0")
    authored = run / "design/soc"
    shutil.copyfile(fixture / "soc.hjson", authored / "soc.hjson")
    document = json.loads((fixture / "xbar.hjson").read_text())
    if buffered:
        document["nodes"][0].update(pipeline=True)
        document["nodes"][1].update(pipeline=True, req_fifo_pass=interface == "tlul")
    (authored / "xbar.hjson").write_text(json.dumps(document))
    library = REPOSITORY / "hw/ips"
    if not buffered:
        compact_library = tmp_path / "compact-library"
        for ip in ("uart", "gpio", "rv_timer"):
            source = library / ip / "1.0.0"
            manifest = json.loads((source / ".flexsoc/manifest.json").read_text())
            if manifest["schema"] == 2:
                execute("package", "--compact", source, "--library", compact_library)
            else:
                shutil.copytree(source, compact_library / ip / "1.0.0")
        library = compact_library
    execute("soc", "--import", "--library", library)
    execute("soc", "--validate")
    execute("model", "--setup", "--lang", "python")
    assert (run / "design/model/demo_soc_model.py").is_file()
    execute("model", "--validate")
    execute("mtest", "--setup")
    model_scenario = run / "dv/model/scenarios/functional.py"
    entry = run / "dv/model/demo_soc_model_tests.py"
    assert "Independent inputs" in entry.read_text()
    model_scenario.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REPOSITORY / "tests/fixtures/soc/model_tests.py", entry)
    shutil.copyfile(common / "dv/model/scenarios/functional.py", model_scenario)
    execute("mtest", "--validate")
    execute("mtest", "--run")
    model_result = json.loads((run / "dv/model/results/summary.json").read_text())
    assert model_result["status"] == "PASS" and model_result["cases"] == {"functional": "PASS"}
    execute("soc", "--run")
    variant = run / "design/rtl/interfaces" / interface
    assert {path.name for path in (variant / "xbar").iterdir()} == {"xbar_main.sv", {"tlul": "tl_main_pkg.sv", "reg_iface": "reg_main_pkg.sv", "axi_lite": "axi_lite_main_pkg.sv"}[interface]}
    assert not (variant / "sources.f").exists() and not (authored / "logs").exists()
    execute("flist", "--run")
    assert (variant / "flist/rtl.f").is_file()
    execute("graph", "--run")
    execute("lint", "--run", "--tool", "all")
    execute("lint", "--validate")
    execute("sdc", "--run")
    execute("sdc", "--validate")
    for scope in ("cdc", "rdc"):
        result = execute(scope, "--run", "--json", screening=True)
        execute(scope, "--validate")
        assert result["interface"] == interface and len(result["checks"]) == (17 if scope == "cdc" else 18)
    execute("tb", "--setup", "--period-ns", 10)
    execute("tb", "--validate")
    relative = "dv/rtl/functional/scenarios"
    execute("rtest", "--setup")
    scaffold = run / relative / "functional.py"
    assert "SoC fabric:" in scaffold.read_text()
    # The fixture represents editing the scaffold, including the scenario ID.
    edited = scaffold.with_name("host_system.py")
    scaffold.rename(edited)
    shutil.copyfile(common / relative / edited.name, edited)
    execute("rtest", "--validate")
    execute("rtest", "--run", "--test", "host_system")
    report = run / "dv/rtl/functional/interfaces" / interface / "results/host_system/run.json"
    record = json.loads(report.read_text())
    assert record["status"] == "PASS" and record["checks_executed"] > 0
    assert record["inputs_applied"] > 0 and record["checks_failed"] == 0
