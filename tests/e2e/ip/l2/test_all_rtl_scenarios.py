"""Verify functional Trace -> Qualification -> Save -> Load through public CLI."""
from tests.support.cli import CLIClient
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
from scripts.run_ip_flow import seed_fixture, fixture_settings
import importlib.util
import json
import shutil

import pytest


def command(*args):
    """Invoke the public command and preserve its actual result streams."""
    return CLIClient(external=True).execute(*args)


@pytest.mark.parametrize("profile,model_count,rtl_count", (("single", 6, 11), ("multi", 5, 11)))
def test_all_rtl_scenarios_on_cocotb(tmp_path, monkeypatch, profile, model_count, rtl_count):
    """Execute every generated RTL scenario on real Cocotb testbenches."""
    prerequisites = [tool for tool in ("slang", "verilator", "cocotb-config")
                     if shutil.which(tool) is None]
    modules = [name for name in ("hjson", "mako", "mistletoe", "cocotb")
               if importlib.util.find_spec(name) is None]
    repository = TEST_REPOSITORY
    if not (repository / "vendor/opentitan_reggen/util/regtool.py").is_file():
        prerequisites.append("vendored RegGen")
    if prerequisites or modules:
        pytest.skip("Real RTL tools unavailable: " + ", ".join(prerequisites + modules))

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))

    def execute(*args):
        """Invoke one public CLI action and preserve its error diagnostics."""
        code, stdout, stderr = command(*args)
        if code != 0 and args[0] == "rtest" and "--run" in args:
            interface = args[args.index("--itf") + 1]
            scenario = args[args.index("--test") + 1]
            log = (run / "dv/rtl/functional/interfaces" / interface / "results" / scenario / "sim.log")
            if log.is_file():
                stderr += "\nRTL simulation log (last 80 lines):\n" + "\n".join(
                    log.read_text(encoding="utf-8", errors="replace").splitlines()[-80:]
                )
        assert code == 0, (profile, args, stdout, stderr)
        return stdout

    execute("config", "--init", "--ws", run, "--name", "demo")
    settings = run / ".fx/settings.json"
    data = json.loads(settings.read_text(encoding="utf-8"))
    from scripts.run_ip_flow import verification_interfaces
    data["verification_interfaces"] = verification_interfaces(profile)
    data["clock_domains"] = fixture_settings(profile)["clock_domains"]
    data["csr_banks"] = fixture_settings(profile)["csr_banks"]
    seed_fixture(run, profile, "design/rtl/csr", "design/rtl/core", "design/model", "dv/model", "dv/rtl/functional")
    settings.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    execute("config", "--validate")
    execute("csr", "--validate")
    execute("csr", "--rtl")
    execute("csr", "--py")
    execute("model", "--validate")
    execute("model", "--validate")
    execute("mtest", "--validate")
    execute("mtest", "--validate")
    execute("mtest", "--run")
    model = json.loads(execute("mtest", "--show", "--json"))
    assert model["status"] == "PASS"
    assert len(model["cases"]) == model_count
    execute("rtest", "--setup")
    execute("rtest", "--validate")
    catalogue = json.loads(execute("rtest", "--show", "--json"))
    scenarios = tuple(catalogue["tests"])
    assert len(scenarios) == rtl_count
    assert set(catalogue["scenarios"]) == set(scenarios)
    assert all(catalogue["scenarios"][test] == "CLEAN" for test in scenarios)
    execute("rtl", "--validate")
    for interface in ("reg_iface", "tlul", "axi_lite"):
        execute("rtl", "--top", "--itf", interface)
        execute("flist", "--run", "--itf", interface)
        execute("graph", "--run", "--itf", interface)
        execute("tb", "--setup", "--itf", interface,
                "--period-ns", "10")
        execute("tb", "--validate", "--itf", interface)
        for test in scenarios:
            execute("rtest", "--run", "--itf", interface,
                    "--test", test)
            result = json.loads(execute("rtest", "--show", "--json",                                         "--itf", interface, "--test", test))
            assert result["status"] == "PASS", (interface, test, result)
            assert result["evidence_state"] == "CLEAN"
            assert result["inputs_applied"] > 0, (interface, test, result)
            assert result["checks_executed"] > 0, (interface, test, result)
            assert result["checks_failed"] == 0, (interface, test, result)
