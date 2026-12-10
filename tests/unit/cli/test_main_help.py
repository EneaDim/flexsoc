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
    assert 'export FLEXSOC_WS="$PWD/workspace/runs/demo"' in help_text
    assert "fx config --select ./workspace/runs/demo" not in help_text
    assert "fx config --validate\n" in help_text
    assert "fx mtest --run\n" in help_text
    assert "fx mtest --run --ws" not in help_text
    assert "scripts" not in help_text.lower()
    assert "single_demo" not in help_text
    assert not list(tmp_path.iterdir())
    assert app(["--help"]) == 0
    assert app([]) == 0
