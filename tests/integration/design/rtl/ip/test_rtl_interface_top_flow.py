"""Verify per-interface RTL top publication through the public CLI."""
from __future__ import annotations
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
from scripts.run_ip_flow import seed_fixture, fixture_settings
import importlib.util
import shutil

import json

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI


@pytest.mark.parametrize("profile", ("single", "multi", "ethernet", "gpio", "rv_timer", "uart"))
def test_rtl_tops_have_distinct_evidence_and_one_authored_core(tmp_path, monkeypatch, capsys, profile):
    """Generate each interface variant and preserve independent stale evidence."""
    if not shutil.which("slang") or any(importlib.util.find_spec(m) is None for m in ("hjson", "mako", "mistletoe")):
        pytest.skip("real RegGen/Slang prerequisites missing")
    monkeypatch.chdir(TEST_REPOSITORY)
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    name = "demo" if profile in ("single", "multi") else profile
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert cli(["config", "--init", "--ws", str(run), "--name", name, "--version", "1.0.0"]) == 0
    seed_fixture(run, profile, 'design/rtl/csr', 'design/rtl/core', name=name)
    settings = run / ".flexsoc/settings.json"
    data = json.loads(settings.read_text())
    data.update(csr_banks=fixture_settings(profile, name=name)["csr_banks"])
    if not data.get("clock_domains"):
        data["clock_domains"] = fixture_settings(profile, name=name)["clock_domains"]
    settings.write_text(json.dumps(data))
    assert cli(["rtl", "--validate"]) == 0
    assert cli(["csr", "--validate"]) == 0
    banks = sorted(p.stem for p in (run / "design/rtl/csr").glob("*.hjson"))
    assert cli(["config", "--validate"]) == 0
    assert cli(["csr", "--rtl"]) == 0
    capsys.readouterr()

    def evidence_states():
        """Read all Evidence stage states through the public JSON renderer."""
        capsys.readouterr()
        assert cli(["evidence", "--show", "--json"]) == 0
        return {stage["stage"]: stage for stage in json.loads(capsys.readouterr().out)["stages"]}

    for interface in ("reg_iface", "tlul", "axi_lite"):
        assert cli(["rtl", "--top", "--itf", interface]) == 0
        folder = run / "design/rtl/interfaces" / interface
        top = folder / f"{name}.sv"
        assert top.is_file()
        assert f"module {name}" in top.read_text(encoding="utf-8")
        for bank in banks:
            assert (folder / "csr" / (bank + "_reg_top.sv")).is_file()
        if interface == "axi_lite":
            for bank in banks:
                assert (folder / "csr" / (bank + "_axi_lite_pkg.sv")).is_file()
        entry = evidence_states()[f"design/rtl/interfaces/{interface}"]
        assert (entry["state"], entry["freshness"], entry["integrity"]) == ("RECORDED", "CLEAN", "VERIFIED")

    extra = run / "design/rtl/core/helper.sv"
    extra.write_text("module helper; endmodule\n", encoding="utf-8")
    assert cli(["rtl", "--summary"]) == 0
    assert "STALE" in capsys.readouterr().out
    states = evidence_states()
    assert states["design/rtl"]["freshness"] == "STALE"
    for interface in ("reg_iface", "tlul", "axi_lite"):
        assert states[f"design/rtl/interfaces/{interface}"]["freshness"] == "STALE"
    # Generation is independent of the explicit authored acceptance.
    assert cli(["rtl", "--top", "--itf", "reg_iface", "--force"]) == 0
    assert evidence_states()["design/rtl"]["freshness"] == "STALE"
    assert cli(["rtl", "--validate"]) == 0
    states = evidence_states()
    assert states["design/rtl/interfaces/reg_iface"]["freshness"] == "CLEAN"
    for interface in ("tlul", "axi_lite"):
        assert states[f"design/rtl/interfaces/{interface}"]["freshness"] == "STALE"
    capsys.readouterr()
    assert cli(["rtl", "--show", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["freshness"] == "CLEAN"
    assert data["integrity"] == "VERIFIED"
