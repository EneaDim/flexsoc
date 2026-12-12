"""Run the real public fx dispatcher through API, Executor, Task, and rendering."""
from tests.support.cli import CLIClient

import json
from pathlib import Path

from flexsoc.interfaces.cli.main import app


def invoke(*args):
    """Invoke the public command and preserve its actual result streams."""
    return CLIClient().execute("config", *args).require().stdout


def test_init_select_validate_update_read(tmp_path, monkeypatch):
    """An edit leaves Evidence stale until validation; read commands never accept it."""
    run = tmp_path / "workspace" / "runs" / "dev"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    created = json.loads(invoke("--init", "--name", "uart", "--json"))
    assert created["status"] == "CREATED"
    assert created["freshness"] == "NOT_RUN"
    assert created["saved_values"] == {"name": "uart"}
    assert created["values"]["version"] == "0.1.0"
    assert not (run / "spec").exists()
    assert json.loads(invoke("--show", "--json"))["saved_values"]["name"] == "uart"
    accepted = json.loads(invoke("--validate", "--json"))
    assert (accepted["status"], accepted["freshness"], accepted["integrity"]) == (
        "VALIDATED", "CLEAN", "VERIFIED")
    updated = json.loads(invoke("--version", "0.2.0", "--json"))
    assert updated["status"] == "UPDATED"
    assert updated["changed"]
    assert updated["freshness"] == "STALE"
    config = run / ".fx" / "settings.json"
    evidence = run / ".fx" / "evidence" / "config" / "evidence.json"
    before = {str(p): p.stat().st_mtime_ns for p in (config, evidence, evidence.with_suffix('.sha256'))}
    shown = json.loads(invoke("--show", "--json"))
    assert shown["status"] == "READ" and shown["values"]["version"] == "0.2.0"
    assert "FlexSoC Config" in invoke("--summary")
    assert {str(p): Path(p).stat().st_mtime_ns for p in map(Path, before)} == before
    assert json.loads(invoke("--validate", "--json"))["freshness"] == "CLEAN"


def test_two_independent_runs_and_override(tmp_path, monkeypatch):
    """Explicit --ws reads another run without changing the persistent selection."""
    run_a, run_b = tmp_path / "runs" / "a", tmp_path / "runs" / "b"
    invoke("--init", "--ws", run_a, "--name", "alpha")
    invoke("--init", "--ws", run_b, "--name", "beta")
    # Only the shell sets its active workspace; explicit overrides do not change it.
    monkeypatch.setenv("FLEXSOC_WS", str(run_b))
    assert json.loads(invoke("--show", "--json"))["values"]["name"] == "beta"
    assert json.loads(invoke("--show", "--ws", run_a, "--json"))["values"]["name"] == "alpha"
    assert json.loads(invoke("--show", "--json"))["values"]["name"] == "beta"
    # Select validates and returns a path; the shell explicitly adopts it.
    selected = invoke("--select", run_a).strip()
    assert selected == str(run_a)
    assert json.loads(invoke("--show", "--json"))["values"]["name"] == "beta"
    monkeypatch.setenv("FLEXSOC_WS", selected)
    assert json.loads(invoke("--show", "--json"))["values"]["name"] == "alpha"
    assert not (run_b / ".fx" / "evidence").exists()


def test_existing_invalid_and_corrupt(tmp_path):
    """Invalid updates preserve input, and altered records report corruption."""
    from contextlib import redirect_stdout, redirect_stderr
    from io import StringIO
    run = tmp_path / "runs" / "dev"
    invoke("--init", "--ws", run, "--name", "uart")
    config = run / ".fx" / "settings.json"
    original = config.read_bytes()
    for args in (("--init", "--ws", run, "--name", "duplicate"),
                 ("--name", "invalid/name", "--ws", run),
                 ("--select", tmp_path / "missing")):
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            assert app(["config", *map(str, args)]) != 0
    assert config.read_bytes() == original
    invoke("--validate", "--ws", run)
    record = run / ".fx" / "evidence" / "config" / "evidence.json"
    record.write_text("{}", encoding="utf-8")
    assert json.loads(invoke("--summary", "--ws", run, "--json"))["integrity"] == "CORRUPT"



def test_default_update_does_not_materialize_default(tmp_path):
    """An unchanged optional default does not get persisted by later updates."""
    run = tmp_path / "runs" / "dev"
    invoke("--init", "--ws", run, "--name", "uart")
    result = json.loads(invoke("--name", "uart", "--ws", run, "--json"))
    assert result["changed"] is False
    assert result["saved_values"] == {"name": "uart"}
    assert result["values"]["version"] == "0.1.0"


def test_malformed_json_and_unsafe_config_symlink(tmp_path):
    """Malformed JSON and a symlinked Config file cannot be accepted."""
    from contextlib import redirect_stdout, redirect_stderr
    from io import StringIO
    run = tmp_path / "runs" / "dev"
    invoke("--init", "--ws", run, "--name", "uart")
    config = run / ".fx" / "settings.json"
    config.write_text('{"name": 22}', encoding="utf-8")
    with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
        assert app(["config", "--validate", "--ws", str(run)]) != 0
    config.unlink()
    external = tmp_path / "external.json"
    external.write_text('{"name":"hijack"}', encoding="utf-8")
    config.symlink_to(external)
    with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
        assert app(["config", "--show", "--ws", str(run)]) != 0
    assert not (run / ".fx" / "evidence").exists()


def test_help_does_not_touch_files(tmp_path):
    """Top-level help is independent of run selection and file creation."""
    from contextlib import redirect_stdout
    from io import StringIO
    with redirect_stdout(StringIO()) as output:
        assert app(["config", "-h"]) == 0
    assert "WORKFLOW" in output.getvalue()
    assert not (tmp_path / "runs").exists()


def test_init_force_changes_only_its_run(tmp_path, monkeypatch):
    """Init and force affect the target only, never the shell context or acceptance."""
    first = tmp_path / "runs/first"
    second = tmp_path / "runs/second"
    monkeypatch.setenv("FLEXSOC_WS", str(first))
    invoke("--init", "--ws", first, "--name", "first")
    invoke("--validate")
    invoke("--init", "--ws", second, "--name", "second")
    assert json.loads(invoke("--show", "--json"))["saved_values"]["name"] == "first"
    result = json.loads(invoke("--init", "--force", "--ws", first, "--name", "fresh", "--json"))
    assert result["freshness"] == "STALE"
    assert json.loads(invoke("--show", "--json"))["saved_values"]["name"] == "fresh"
    assert json.loads(invoke("--show", "--ws", second, "--json"))["saved_values"]["name"] == "second"


def test_failed_init_keeps_existing_selection(tmp_path, monkeypatch):
    """A rejected initialization must not switch away from the active run."""
    from contextlib import redirect_stdout, redirect_stderr
    from io import StringIO
    first = tmp_path / "runs/first"
    second = tmp_path / "runs/second"
    invoke("--init", "--ws", first, "--name", "first")
    invoke("--init", "--ws", second, "--name", "second")
    monkeypatch.setenv("FLEXSOC_WS", str(second))
    with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
        assert app(["config", "--init", "--ws", str(first), "--name", "duplicate"]) != 0
    assert json.loads(invoke("--show", "--json"))["saved_values"]["name"] == "second"


def test_directory_context_and_explicit_precedence(tmp_path, monkeypatch):
    """Use the nearest configured directory without changing the shell or another run."""
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    monkeypatch.chdir(first)
    assert json.loads(invoke("--init", "--name", "first", "--json"))["run_dir"] == str(first)
    invoke("--validate")
    invoke("--init", "--ws", second, "--name", "second")
    child = first / "design/model"
    child.mkdir(parents=True)
    monkeypatch.chdir(child)
    assert json.loads(invoke("--show", "--json"))["run_dir"] == str(first)
    assert json.loads(invoke("--show", "--ws", second, "--json"))["run_dir"] == str(second)
    monkeypatch.setenv("FLEXSOC_WS", str(second))
    assert json.loads(invoke("--show", "--json"))["run_dir"] == str(first)
    assert json.loads(invoke("--show", "--ws", second, "--json"))["run_dir"] == str(second)
    monkeypatch.setenv("FLEXSOC_WS", str(tmp_path / "deleted"))
    invoke("--validate")
    assert json.loads(invoke("--show", "--json"))["run_dir"] == str(first)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FLEXSOC_WS", str(second))
    assert json.loads(invoke("--show", "--json"))["run_dir"] == str(second)
    monkeypatch.chdir(child)
    monkeypatch.delenv("FLEXSOC_WS")
    assert json.loads(invoke("--show", "--isolated", "--json"))["run_dir"] == str(first)
    assert not (second / ".fx/evidence").exists()
    assert not (child / ".fx").exists()


def test_directory_context_rejects_missing_and_unsafe_markers(tmp_path, monkeypatch):
    """Never discover an unrelated workspace or follow a symlinked settings marker."""
    import pytest
    from flexsoc.tasks.config.context import Workspace

    monkeypatch.chdir(tmp_path)
    with pytest.raises(FileNotFoundError, match="no workspace"):
        Workspace()
    (tmp_path / ".fx").mkdir()
    target = tmp_path / "external.json"
    target.write_text('{"name":"external"}')
    (tmp_path / ".fx/settings.json").symlink_to(target)
    with pytest.raises(ValueError, match="unsafe workspace marker"):
        Workspace()


def test_repository_root_resolution_from_nested_workspace(tmp_path, monkeypatch):
    """Anchor shared hardware paths at the enclosing checkout, not the run directory."""
    from flexsoc.tasks.config.context import repository_root
    from flexsoc.tasks.design.rtl.flist.flist import Filelist

    root = tmp_path / "checkout"
    (root / "src/flexsoc").mkdir(parents=True)
    (root / "src/flexsoc/__init__.py").touch()
    (root / "pyproject.toml").touch()
    (root / "hw").mkdir()
    run = root / "workspace/demo"
    invoke("--init", "--ws", run, "--name", "demo")
    monkeypatch.chdir(run)
    assert repository_root() == root
    assert Filelist(None, "tlul").project == root
    assert Filelist(None, "tlul", tmp_path).project == tmp_path
    monkeypatch.chdir(tmp_path)
    assert repository_root() == tmp_path
