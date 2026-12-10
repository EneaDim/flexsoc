"""Exercise the authored RTL core lifecycle through the public FlexSoC CLI."""
from __future__ import annotations
from scripts.run_ip_flow import fixture_settings

import json

from flexsoc.interfaces.cli.main import FlexSoCCLI


def test_rtl_core_edit_accept_and_readonly_views(tmp_path, monkeypatch, capsys):
    """Track an edited core and additional module without accidental acceptance."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo", "--version", "1.0.0"]) == 0
    assert cli(["rtl", "--setup"]) == 0
    core = run / "design/rtl/core/demo_core.sv"
    assert core.is_file()
    original = core.read_bytes()
    assert cli(["rtl", "--summary", "--json"]) == 0
    payload = capsys.readouterr().out
    data = json.loads(payload[payload.find("{\n"):])
    assert data["evidence_state"] == "MISSING"
    assert cli(["rtl", "--validate"]) == 0
    capsys.readouterr()
    core.write_bytes(original + b"\n// authored edit\n")
    helper = core.parent / "demo_tx.sv"
    helper.write_text("module demo_tx; endmodule\n", encoding="utf-8")
    assert cli(["rtl", "--summary", "--json"]) == 0
    payload = capsys.readouterr().out
    observed = json.loads(payload[payload.find("{\n"):])
    assert observed["freshness"] == "STALE"
    assert len(observed["files"]) == 2
    assert cli(["rtl", "--setup"]) == 0
    assert core.read_bytes() == original + b"\n// authored edit\n"
    assert cli(["rtl", "--validate"]) == 0
    capsys.readouterr()
    evidence = run / ".flexsoc/evidence/design/rtl/evidence.json"
    original_times = {p: p.stat().st_mtime_ns for p in (core, helper, evidence)}
    assert cli(["rtl", "--summary"]) == 0
    assert cli(["rtl", "--show", "--json"]) == 0
    payload = capsys.readouterr().out
    observed = json.loads(payload[payload.find("{\n"):])
    assert observed["freshness"] == "CLEAN"
    assert observed["integrity"] == "VERIFIED"
    assert original_times == {p: p.stat().st_mtime_ns for p in original_times}
    assert cli(["rtl", "--setup", "--force"]) == 0
    assert core.read_bytes() == original
    assert helper.is_file()
    assert cli(["rtl", "--show", "--json"]) == 0
    payload = capsys.readouterr().out
    observed = json.loads(payload[payload.find("{\n"):])
    assert observed["freshness"] == "STALE"


def test_rtl_core_multi_scaffold_and_explicit_workspace(tmp_path, monkeypatch, capsys):
    """Scaffold multi-clock core with an explicit run path and no CSR dependency."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "multi"
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--ws", str(run), "--name", "ethernet", "--version", "1.0.0"]) == 0
    settings = run / ".flexsoc/settings.json"
    values = json.loads(settings.read_text())
    values["clock_domains"] = fixture_settings("multi")["clock_domains"]
    settings.write_text(json.dumps(values))
    assert cli(["rtl", "--setup", "--ws", str(run)]) == 0
    core = run / "design/rtl/core/ethernet_core.sv"
    content = core.read_text(encoding="utf-8")
    assert "clk_adc_i" in content
    assert "clk_dsp_i" in content
    assert "clk_tx_i" in content
    assert "rst_tx_ni" in content
    assert len(tuple(core.parent.glob("*.sv"))) == 1
    assert not (run / "design/rtl/csr").exists()
    assert cli(["rtl", "--validate", "--ws", str(run)]) == 0
    assert cli(["rtl", "--show", "--ws", str(run)]) == 0
    assert "CLEAN" in capsys.readouterr().out


def test_custom_core_scaffold_and_source_selection(tmp_path, monkeypatch, capsys):
    """Scaffold the configured entry and reject a mismatched declared module."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo",
                "--core-file", "nested/entry.sv", "--core-module", "engine"]) == 0
    assert cli(["rtl", "--setup"]) == 0
    core = run / "design/rtl/core/nested/entry.sv"
    assert "module engine (" in core.read_text()
    assert not (run / "design/rtl/core/demo_core.sv").exists()
    original = core.read_bytes()
    assert cli(["rtl", "--setup"]) == 0
    assert original == core.read_bytes()
    capsys.readouterr()
    assert cli(["rtl", "--show", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["core_file"] == str(core) and data["core_module"] == "engine"
    # The selected file must declare the selected module, even if another
    # authored file declares it. No external tool or output is needed here.
    core.write_text("module wrong(input logic clk_i); endmodule\n")
    (core.parent / "engine.sv").write_text("module engine(input logic clk_i); endmodule\n")
    assert cli(["rtl", "--validate"]) == 0
    capsys.readouterr()
    assert cli(["rtl", "--top", "--itf", "reg_iface"]) != 0
    output = capsys.readouterr().out
    assert "diagnostics" in output or "Diagnostics" in output
    assert not (run / "design/rtl/interfaces").exists()


def test_rtl_acceptance_tracks_headers_and_data(tmp_path, monkeypatch):
    """The authored inventory is broader than compilation units."""
    from flexsoc.tasks.config.config import ConfigRequest, ConfigTask
    from flexsoc.tasks.design.rtl.ip.ip import RTLRequest, RTLTask

    run = tmp_path / "run"
    ConfigTask(ConfigRequest("init", run, {"name": "demo"})).run()
    def task(action):
        """Execute an RTL action in the isolated test workspace."""
        return RTLTask(RTLRequest(action, run)).run()
    assert task("setup").integrity == "MISSING"
    directory = run / "design/rtl/core"
    header = directory / "width.svh"
    header.write_text("`define WIDTH 8\n")
    data = directory / "lookup.mem"
    data.write_bytes(b"01\n")
    assert task("validate").freshness == "CLEAN"
    header.write_text("`define WIDTH 9\n")
    assert task("show").freshness == "STALE"
    assert task("validate").freshness == "CLEAN"
    data.unlink()
    assert task("show").freshness == "STALE"
