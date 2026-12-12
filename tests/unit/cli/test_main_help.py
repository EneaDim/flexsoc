"""Check the first-run public help and readable operational example."""


from flexsoc.interfaces.cli.main import app


def test_root_help_is_read_only_and_ordered(capsys, tmp_path, monkeypatch):
    """Display the stage lifecycle in order without creating an invocation log."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    assert app(["-h"]) == 0
    help_text = capsys.readouterr().out
    assert help_text.index("doctor     ") < help_text.index("config     ")
    assert help_text.index("config     ") < help_text.index("spec       ")
    assert help_text.index("spec       ") < help_text.index("model      ")
    assert help_text.index("model      ") < help_text.index("mtest      ")
    assert "Contract-driven IP & SoC qualification" in help_text
    assert "traceability and reproducible evidence" in help_text
    assert "fx <command> -h" in help_text
    assert "fx config --init --name demo --ws workspace/runs/demo" in help_text
    assert "cd workspace/runs/demo" in help_text
    assert "fx config --select ./workspace/runs/demo" not in help_text
    assert "fx config --validate\n" in help_text
    assert "fx mtest --run\n" in help_text
    assert "fx mtest --run --ws" not in help_text
    assert "scripts" not in help_text.lower()
    assert "single_demo" not in help_text
    assert not list(tmp_path.iterdir())
    assert app(["--help"]) == 0
    assert app([]) == 0


def test_workflow_stage_help_and_ppa_order(capsys, tmp_path, monkeypatch):
    """Check every public help, with PPA before physical implementation and no writes."""
    from flexsoc.interfaces.cli.main import COMMANDS

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("FLEXSOC_WS", raising=False)
    assert app(["-h"]) == 0
    root = capsys.readouterr().out.split("WORKFLOW", 1)[1].split("QUICK START", 1)[0]
    order = [line.split()[0] for line in root.splitlines() if line.strip()]
    assert order.index("syn") < order.index("sta") < order.index("power_estimate") < order.index("ppa")
    assert order.index("ppa") < order.index("impl") < order.index("signoff") < order.index("report")
    for name in COMMANDS:
        assert app([name, "-h"]) == 0
        help_text = capsys.readouterr().out
        for heading in ("USAGE", "WORKFLOW", "QUICK START", "FILES / RESULTS", "LIMITATIONS / PREREQUISITES"):
            assert heading in help_text, (name, heading)
        assert "OUTPUT AND SUPPORT" in help_text
    assert not list(tmp_path.iterdir())


def test_standalone_help_uses_flexsoc_colors():
    """Render standalone review commands through the shared colored help formatter."""
    from click.testing import CliRunner
    from flexsoc.interfaces.cli.review import dashboard_command, ppa_command

    for command in (dashboard_command, ppa_command()):
        colored = CliRunner().invoke(command, ["-h"], color=True)
        assert colored.exit_code == 0
        assert "\x1b[38;2;255;155;61m" in colored.output
        assert "\x1b[38;2;100;201;255m" in colored.output
        plain = CliRunner().invoke(command, ["-h"], color=False)
        assert plain.exit_code == 0 and "\x1b[" not in plain.output
