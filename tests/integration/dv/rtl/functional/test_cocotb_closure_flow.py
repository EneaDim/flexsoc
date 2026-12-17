"""Real-tool closure gate for Cocotb across CSR transports and clock profiles.

This does not mock a simulator, synthesize test outcomes, or silently skip a
present-but-failing tool.  Missing prerequisites are explicit pytest skips.
"""
from __future__ import annotations
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
from scripts.run_ip_flow import seed_fixture, fixture_settings

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI


def _require_toolchain() -> Path:
    tools = ("slang", "verilator", "cocotb-config", "make")
    modules = ("cocotb", "hjson", "mako", "mistletoe")
    missing = [tool for tool in tools if shutil.which(tool) is None]
    missing += [module for module in modules if importlib.util.find_spec(module) is None]
    repo = TEST_REPOSITORY
    if not (repo / "vendor/opentitan_reggen/util/regtool.py").is_file():
        missing.append("vendored RegGen")
    if missing:
        pytest.skip("real EDA tools unavailable: " + ", ".join(missing))
    return repo


@pytest.mark.integration
@pytest.mark.parametrize("profile", ("single", "multi"))
@pytest.mark.parametrize("interface", ("reg_iface", "tlul", "axi_lite"))
def test_real_cocotb_transport_and_scenario_closure(
    tmp_path, monkeypatch, capsys, profile, interface
):
    """Generate and actually simulate every top interface with Cocotb.

    Multi additionally exercises sequential Energy and output backpressure.
    Expected results come from authored RTL vectors, not simulator mocks.
    """
    repo = _require_toolchain()
    monkeypatch.chdir(repo)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / f"{profile}_{interface}"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()

    def execute(*args):
        assert cli([str(a) for a in args]) == 0, f"real CLI stage failed: {args}"
        capsys.readouterr()

    execute("config", "--init", "--ws", run, "--name", "demo")
    path = run / ".fx/settings.json"
    values = json.loads(path.read_text(encoding="utf-8"))
    from scripts.run_ip_flow import verification_interfaces
    values["verification_interfaces"] = verification_interfaces(profile)
    values["clock_domains"] = fixture_settings(profile)["clock_domains"]
    values["csr_banks"] = fixture_settings(profile)["csr_banks"]
    if not values.get("clock_domains"):
        values["clock_domains"] = fixture_settings(profile)["clock_domains"]
    seed_fixture(run, profile, 'design/rtl/csr', 'design/rtl/core', 'design/model', 'dv/model', 'dv/rtl/functional')
    path.write_text(json.dumps(values, indent=2) + "\n", encoding="utf-8")
    execute("config", "--validate")

    for args in (
        ("csr", "--validate"),
        ("csr", "--rtl"),
        ("csr", "--py"),
        ("model", "--validate"),
        ("mtest", "--validate"),
        ("mtest", "--run"),
        ("rtest", "--setup"),
        ("rtest", "--validate"),
        ("rtl", "--validate"),
        ("rtl", "--top", "--itf", interface),
        ("flist", "--run", "--itf", interface),
        ("graph", "--run", "--itf", interface),
    ):
        execute(*args)

    scenarios = ("smoke", "impulse_response") if profile == "single" else (
        "smoke", "interpolation", "backpressure"
    )
    for name in scenarios:
        execute("rtest", "--show", "--test", name)

    execute("tb", "--setup", "--itf", interface,
            "--period-ns", "10")
    execute("tb", "--validate", "--itf", interface)
    tb = run / "dv/rtl/functional/interfaces" / interface / "tb/cocotb"
    assert {path.name for path in tb.iterdir()} == {"demo_tb.sv", "demo_tb.py", "Makefile"}

    for name in scenarios:
        execute("rtest", "--run", "--itf", interface,
                "--test", name)
        assert cli(["rtest", "--show", "--json",                     "--itf", interface, "--test", name]) == 0
        result = json.loads(capsys.readouterr().out)
        assert result["status"] == "PASS"
        assert result["evidence_state"] == "CLEAN"
        assert result["inputs_applied"] > 0
        assert result["checks_executed"] > 0
        assert result["checks_failed"] == 0
        assert (run / ".fx/evidence/dv/rtl/functional/execution" / interface / name / "evidence.json").is_file()

        if name in {"impulse_response", "interpolation"}:
            from flexsoc.tasks.core.evidence.store import EvidenceStore
            entry = EvidenceStore(run).inspect_one(f"dv/rtl/functional/execution/{interface}/{name}")
            assert f"dv/model/results/python/vectors/{name}-1.json" in entry.inputs
            assert (entry.freshness, entry.integrity) == ("CLEAN", "VERIFIED")
