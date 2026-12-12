"""Validate public Config commands against real run files and Evidence."""

import json

from flexsoc.interfaces.cli.main import FlexSoCCLI


def test_bad_modes_fail_without_creating_run(tmp_path):
    """Reject invalid option combinations through the actual CLI."""
    cli = FlexSoCCLI()
    run = tmp_path / "run"
    for argv in (["--init", "--show"], ["--select", str(run), "--ws", str(run)],
                 ["--validate", "--name", "other"], ["--init", "--ws", str(run)]):
        assert cli(["config", *argv]) != 0, argv
    assert not run.exists()


def test_json_view_uses_real_config_and_preserves_evidence(tmp_path, capsys):
    """Read the actual settings and verify JSON output is non-mutating."""
    cli = FlexSoCCLI()
    run = tmp_path / "run"
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo", "--version", "1.0.0"]) == 0
    capsys.readouterr()
    assert cli(["config", "--show", "--ws", str(run), "--json"]) == 0
    output = capsys.readouterr().out
    payload = json.loads(output)
    assert payload["status"] == "READ"
    assert payload["integrity"] == "MISSING"
    assert payload["values"]["name"] == "demo"
    assert "\x1b[" not in output
    assert not (run / ".fx/evidence/config/evidence.json").exists()


def test_help_is_standalone_and_ordered(capsys):
    """Expose real help without loading any Task or tools."""
    cli = FlexSoCCLI()
    assert cli(["config", "-h"]) == 0
    output = capsys.readouterr().out
    for heading in ("WORKFLOW", "QUICK START", "FILES / RESULTS", "LIMITATIONS / PREREQUISITES"):
        assert heading in output
    assert output.index("WORKFLOW") < output.index("QUICK START")
    assert "--init" in output and "--select PATH" in output
    assert "--debug" not in output and "--run" not in output
    assert "--level" not in output and "--all" not in output
    headings = ("PROJECT:", "WORKSPACE:", "HARDWARE:", "VALIDATION AND INSPECTION:",
                "CLI PREFERENCES:", "OUTPUT AND SUPPORT:")
    assert [output.index(heading) for heading in headings] == sorted(output.index(heading) for heading in headings)
    assert output.index("HARDWARE:") < output.index("--clock DOMAIN PORT", output.index("HARDWARE:")) < output.index("VALIDATION AND INSPECTION:")


def test_reset_and_input_clock_intent_validation(tmp_path):
    """Accept only declared, disjoint reset groups and data input launch clocks."""
    from flexsoc.tasks.config.configuration import Configuration
    import pytest

    cfg = {"name": "probe", "clock_domains": [
        {"name": f"d{i}", "clock": f"c{i}", "reset": f"r{i}", "reset_polarity": "active_low"}
        for i in range(3)], "reset_groups": [["r0", "r1", "r2"]], "input_clock_domains": {"data_i": "c0"}}
    task = Configuration(tmp_path)
    task.check(cfg)
    for key, value in (("reset_groups", [["r0", "r1"], ["r1", "r2"]]),
                       ("reset_groups", [["r0", "unknown"]]), ("reset_groups", [["r0"]]),
                       ("input_clock_domains", {"c0": "c1"}), ("input_clock_domains", {"data_i": "unknown"})):
        with pytest.raises(ValueError):
            task.check(dict(cfg, **{key: value}))


def test_authored_core_selection_is_validated_and_persisted(tmp_path, monkeypatch, capsys):
    """Store a nonconventional filename and module atomically, never as a preference."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    cli = FlexSoCCLI()
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo"]) == 0
    settings = run / ".fx/settings.json"
    original = settings.read_bytes()
    for options in (
        ["--core-file", "entry.sv"], ["--core-module", "engine"],
        ["--core-file", "../entry.sv", "--core-module", "engine"],
        ["--core-file", "/tmp/entry.sv", "--core-module", "engine"],
        ["--core-file", "entry.v", "--core-module", "engine"],
        ["--core-file", "nested/./entry.sv", "--core-module", "engine"],
        ["--core-file", "entry.sv", "--core-module", "demo"],
        ["--core-file", "entry.sv", "--core-module", "bad-module"],
    ):
        assert cli(["config", *options]) != 0, options
        assert settings.read_bytes() == original
    assert cli(["config", "--validate"]) == 0
    assert cli(["config", "--core-file", "frontend/entry.sv", "--core-module", "engine"]) == 0
    assert json.loads(settings.read_text())["rtl_core"] == {"file": "frontend/entry.sv", "module": "engine"}
    capsys.readouterr()
    assert cli(["config", "--show", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["freshness"] == "STALE"
    assert not (run / "design").exists()
    assert cli(["config", "--validate"]) == 0


def test_project_kind_is_authored_and_not_an_operational_preference(tmp_path, capsys, monkeypatch):
    """Preserve the historical IP default and explicitly initialize a SoC identity."""
    monkeypatch.delenv("FLEXSOC_ISOLATED", raising=False)
    cli = FlexSoCCLI()
    ip, soc = tmp_path / "ip", tmp_path / "soc"
    assert cli(["config", "--init", "--ws", str(ip), "--name", "ip", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["values"]["kind"] == "ip" and "kind" not in payload["saved_values"]
    assert cli(["config", "--init", "--ws", str(soc), "--name", "soc", "--kind", "soc", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["saved_values"]["kind"] == "soc"
    assert cli(["config", "--validate", "--ws", str(soc), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["freshness"] == "CLEAN"
    assert cli(["config", "--kind", "ip", "--ws", str(soc)]) != 0
    assert json.loads((soc / ".fx/settings.json").read_text())["kind"] == "soc"


def test_progressive_hardware_edits(tmp_path, monkeypatch, capsys):
    """Keep initial identity minimal; edit hardware atomically and accept explicitly."""
    monkeypatch.setenv("FLEXSOC_WS", str(tmp_path / "run"))
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--name", "demo"]) == 0
    path = tmp_path / "run/.fx/settings.json"
    assert "clock_domains" not in json.loads(path.read_text())
    assert cli(["config", "--validate"]) == 0
    assert cli(["config", "--clock", "main", "clk_i", "--clock", "rx", "rx_clk_i",
                "--reset", "main", "rst_ni", "low", "--reset", "rx", "rst_ni", "low",
                "--period", "main", "50", "--period", "rx", "40", "--async", "main", "rx"]) == 0
    saved = json.loads(path.read_text())
    assert saved["clock_domains"] == [
        {"name": "main", "clock": "clk_i", "reset": "rst_ni", "reset_polarity": "active_low", "period_ns": 50},
        {"name": "rx", "clock": "rx_clk_i", "reset": "rst_ni", "reset_polarity": "active_low", "period_ns": 40},
    ]
    assert saved["clock_relationships"] == [{"clocks": ["clk_i", "rx_clk_i"], "relation": "asynchronous"}]
    capsys.readouterr()
    assert cli(["config", "--show", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["freshness"] == "STALE"
    before = path.read_bytes()
    for options in (
        ["--period", "main", "60", "--period", "rx", "0"],
        ["--period", "main", "nan"], ["--period", "unknown", "10"],
        ["--reset", "rx", "rst_ni", "high"], ["--clock", "main", "other"],
        ["--sync", "main", "rx", "--async", "rx", "main"],
        ["--validate", "--period", "main", "60"], ["--discover", "tlul"],
    ):
        assert cli(["config", *options]) != 0, options
        assert path.read_bytes() == before
    assert cli(["config", "--sync", "rx", "main"]) == 0
    assert json.loads(path.read_text())["clock_relationships"] == [
        {"clocks": ["rx_clk_i", "clk_i"], "relation": "synchronous"}]
    assert cli(["config", "--validate"]) == 0
    capsys.readouterr()
    assert cli(["config", "--show", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["freshness"] == "CLEAN"


def test_new_metadata_and_explicit_historical_workspace(tmp_path, monkeypatch):
    """Discover .fx workspaces without changing historical metadata paths."""
    from flexsoc.tasks.config.context import Workspace
    import pytest

    current = tmp_path / "new"
    old = tmp_path / "historical"
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--name", "new", "--ws", str(current)]) == 0
    assert (current / ".fx/settings.json").is_file()
    assert not (current / ".flexsoc").exists()
    (old / ".flexsoc").mkdir(parents=True)
    (old / ".flexsoc/settings.json").write_text('{"name": "historical"}\n')
    monkeypatch.setenv("FLEXSOC_WS", str(old))
    child = current / "spec"
    child.mkdir()
    monkeypatch.chdir(child)
    assert Workspace().root == current
    assert Workspace().metadata == current / ".fx"
    assert cli(["config", "--validate"]) == 0
    assert (current / ".fx/evidence/config/evidence.json").is_file()
    monkeypatch.chdir(tmp_path)
    assert Workspace().root == old
    assert Workspace().metadata == old / ".flexsoc"
    assert cli(["config", "--show", "--ws", str(old)]) == 0
    assert not (old / ".fx").exists()
    monkeypatch.delenv("FLEXSOC_WS")
    monkeypatch.chdir(old)
    with pytest.raises(FileNotFoundError):
        Workspace()
    (old / ".fx").mkdir()
    with pytest.raises(ValueError, match="ambiguous workspace metadata"):
        Workspace(old)
