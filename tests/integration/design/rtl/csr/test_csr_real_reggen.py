"""Run the actual vendored RegGen when its declared Python dependencies exist."""
from __future__ import annotations
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
from scripts.run_ip_flow import seed_fixture, fixture_settings
import json

import importlib.util

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI


@pytest.mark.parametrize("profile", ("single", "multi", "ethernet", "gpio", "rv_timer", "uart"))
def test_real_reggen_produces_all_collateral(tmp_path, profile, capsys, monkeypatch):
    """Verify four real CSR generator actions and published Evidence for each bank."""
    dependencies = ("hjson", "mako", "mistletoe")
    missing = [name for name in dependencies if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip("RegGen dependencies unavailable: " + ", ".join(missing))
    repository = TEST_REPOSITORY
    if not (repository / "vendor/opentitan_reggen/util/regtool.py").is_file():
        pytest.skip("vendored RegGen is not installed")
    run = tmp_path / profile
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    name = "demo" if profile in ("single", "multi") else profile
    assert cli(["config", "--init", "--ws", str(run), "--name", name, "--version", "1.0.0"]) == 0
    seed_fixture(run, profile, 'design/rtl/csr', name=name)
    settings = run / ".flexsoc/settings.json"
    data = json.loads(settings.read_text())
    data.update(csr_banks=fixture_settings(profile, name=name)["csr_banks"])
    if not data.get("clock_domains"):
        data["clock_domains"] = fixture_settings(profile, name=name)["clock_domains"]
    settings.write_text(json.dumps(data))
    for action in ("--rtl", "--sw", "--doc", "--export", "--py"):
        assert cli(["csr", action]) == 0, f"real RegGen failed for {profile} {action}"
    csr = run / "design/rtl/csr"
    assert not (run / ".flexsoc/evidence/design/rtl/csr/evidence.json").exists()
    assert cli(["csr", "--validate"]) == 0
    assert (csr / "py" / f"{name}_regmap.py").is_file()
    names = sorted(p.stem for p in csr.glob("*.hjson"))
    for name in names:
        assert (csr / "rtl" / (name + "_reg_core.sv")).is_file()
        assert (csr / "rtl" / (name + "_reg_pkg.sv")).is_file()
        assert (csr / "sw" / (name + "_regs.h")).is_file()
        assert (csr / "sw" / (name + ".h")).is_file()
        assert (csr / "sw" / (name + ".c")).is_file()
        assert (csr / "doc" / (name + ".md")).is_file()
        assert (csr / "rdl" / (name + ".rdl")).is_file()
    assert not list((csr / "sw").glob("*_mmio.*"))
    assert cli(["csr", "--show", "--json"]) == 0
    output = capsys.readouterr().out
    assert '"record": "RECORDED"' in output
    assert '"freshness": "CLEAN"' in output
