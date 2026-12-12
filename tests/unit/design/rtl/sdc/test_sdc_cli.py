"""Check SDC's real public CLI options and read-only behavior."""
from __future__ import annotations

import json

from flexsoc.interfaces.cli.main import FlexSoCCLI


def test_sdc_read_only_and_missing_clock_contract(tmp_path, monkeypatch, capsys):
    """Read an L1-only workspace without inventing RTL or clock domains."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    cli = FlexSoCCLI()
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo"]) == 0
    assert cli(["config", "--validate"]) == 0
    metadata = run / ".fx"
    before = {path.relative_to(metadata): path.read_bytes()
              for path in metadata.rglob("*") if path.is_file()}
    capsys.readouterr()
    assert cli(["sdc", "--summary", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "NOT_RUN"
    assert result["interface"] == "reg_iface"
    assert result["authored_integrity"] == "MISSING"
    assert {path.relative_to(metadata): path.read_bytes()
            for path in metadata.rglob("*") if path.is_file()} == before
    assert cli(["sdc", "--run"]) != 0
    after = {path.relative_to(metadata): path.read_bytes()
             for path in metadata.rglob("*") if path.is_file()}
    # A rejected execution may write a command transcript, never technical state.
    assert before == {path: data for path, data in after.items() if path.parts[0] != "logs"}
    assert any(path.parts[0] == "logs" for path in after.keys() - before.keys())
    assert not (run / "design/rtl/interfaces").exists()


def test_sdc_help_and_conflicting_options(tmp_path, monkeypatch, capsys):
    """Reject contradictory operations without creating an active workspace."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    cli = FlexSoCCLI()
    assert cli(["sdc", "--help"]) == 0
    assert "--validate" in capsys.readouterr().out
    assert cli(["sdc", "--validate", "--run"]) != 0
    assert cli(["sdc", "--force", "--show"]) != 0
    assert not (tmp_path / "xdg").exists()
