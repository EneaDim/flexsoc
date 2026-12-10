"""Exercise persistent preferences across real independent fx processes."""
from __future__ import annotations

import json
import subprocess
import sys

from scripts.run_ip_flow import seed_fixture


def test_persistent_options_across_processes(tmp_path, monkeypatch):
    """Share selections across stages, without writing hardware acceptance."""
    monkeypatch.delenv("FLEXSOC_ISOLATED", raising=False)
    root = tmp_path / "run"
    second = tmp_path / "other"

    def fx(*args, expected=0):
        """Run the actual public entrypoint in a fresh Python process."""
        result = subprocess.run([sys.executable, "-m", "flexsoc.interfaces.cli.main", *map(str, args)],
                                capture_output=True, text=True, check=False)
        assert result.returncode == expected, (args, result.stdout, result.stderr)
        return result.stdout

    monkeypatch.setenv("FLEXSOC_WS", str(root))
    fx("config", "--init", "--name", "demo")
    fx("config", "--validate")
    seed_fixture(root, "single", "dv/rtl/functional")
    settings = root / ".flexsoc/settings.json"
    accepted = root / ".flexsoc/evidence/config/evidence.json"
    original = {p: p.read_bytes() for p in (settings, accepted)}
    fx("tb", "--summary", "--itf", "axi_lite", "--json")
    first = json.loads(fx("rtest", "--show", "--test", "smoke"))
    assert first["interface"] == "axi_lite" and first["test"] == "smoke"
    second_result = json.loads(fx("rtest", "--show"))
    assert second_result["interface"] == "axi_lite" and second_result["test"] == "smoke"
    all_results = json.loads(fx("rtest", "--summary", "--all"))
    assert all_results["interface"] == "all" and all_results["test"] is None
    assert json.loads(fx("rtest", "--show", "--interfaces"))["action"] == "interfaces"
    assert json.loads(fx("rtest", "--show", "--isolated", "--json"))["test"] is None
    prefs = root / ".flexsoc/cli_settings.json"
    snapshot = prefs.read_bytes()
    fx("tb", "--summary", "--itf", "bogus", expected=2)
    fx("rtest", "--show", "--test", "does_not_exist", expected=1)
    fx("rtest", "-h")
    assert prefs.read_bytes() == snapshot
    assert all(p.read_bytes() == content for p, content in original.items())
    # Config preference inspection inherits presentation without changing it.
    data = json.loads(fx("config", "--show", "--options"))
    assert data == json.loads(fx("config", "--show", "--options", "--json"))
    assert "FlexSoC CLI Settings" in fx("config", "--show", "--options", "--plain")
    assert "FlexSoC CLI Settings" in fx("config", "--show", "--options", "--isolated")
    assert json.loads(fx("config", "--show", "--options")) == data
    assert prefs.read_bytes() == snapshot
    assert all(p.read_bytes() == content for p, content in original.items())
    assert data["shared"]["itf"] == "axi_lite"
    assert data["rtest"]["test"] == "smoke"
    fx("config", "--init", "--ws", second, "--name", "other")
    assert not (second / ".flexsoc/cli_settings.json").exists()
    monkeypatch.setenv("FLEXSOC_WS", str(second))
    assert json.loads(fx("config", "--show", "--options", "--json")) == {}
    # Explicit --ws targets one invocation and never changes the calling shell.
    fx("config", "--show", "--ws", root, "--rich")
    assert json.loads(fx("config", "--show", "--options", "--json")) == {}
    monkeypatch.setenv("FLEXSOC_WS", str(root))
    assert json.loads(fx("config", "--show", "--options", "--json"))["shared"]["itf"] == "axi_lite"
    fx("config", "--show", "--json")
    updated = json.loads(fx("config", "--unset-option", "test"))
    assert "rtest" not in updated
    assert updated == json.loads(prefs.read_text())
    assert json.loads(fx("config", "--reset-options")) == {}
    assert json.loads(prefs.read_text()) == {}


def test_shared_model_language_and_nonpersistent_actions(tmp_path, monkeypatch):
    """Use remembered setup language without repeating setup on a reader."""
    from flexsoc.interfaces.cli.main import FlexSoCCLI
    monkeypatch.delenv("FLEXSOC_ISOLATED", raising=False)
    run = tmp_path / "run"
    cli = FlexSoCCLI()
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo"]) == 0
    assert cli(["model", "--setup", "--lang", "c"]) == 0
    assert cli(["mtest", "--setup"]) == 0
    assert (run / "dv/model/demo_model_tests.c").is_file()
    assert not (run / "dv/model/demo_model_tests.py").exists()
    assert cli(["mtest", "--summary"]) == 0
    assert not (run / "dv/model/results").exists()
    assert cli(["config", "--show", "--options"]) == 0


def test_shell_local_context_and_shared_scope(tmp_path, monkeypatch):
    """Keep two process environments independent and ignore the old pointer."""
    import os

    monkeypatch.delenv("FLEXSOC_ISOLATED", raising=False)
    legacy = tmp_path / "xdg/flexsoc/selected"
    legacy.parent.mkdir(parents=True, exist_ok=True)
    legacy.write_text(str(tmp_path / "unrelated"))
    first, second = tmp_path / "first", tmp_path / "second"

    def fx(run, *args, expected=0):
        """Invoke the real CLI with a distinct environment for each agent."""
        env = dict(os.environ, FLEXSOC_WS=str(run), XDG_CONFIG_HOME=str(legacy.parents[1]))
        result = subprocess.run([sys.executable, "-m", "flexsoc.interfaces.cli.main", *map(str, args)],
                                env=env, capture_output=True, text=True, timeout=30)
        assert result.returncode == expected, (args, result.stdout, result.stderr)
        return result.stdout

    fx(first, "config", "--init", "--name", "first")
    fx(second, "config", "--init", "--name", "second")
    fx(first, "config", "--validate")
    paths = (first / ".flexsoc/settings.json", first / ".flexsoc/evidence/config/evidence.json")
    originals = [path.read_bytes() for path in paths]
    fx(first, "config", "--itf", "reg_iface", "--level", "L1")
    fx(second, "config", "--itf", "axi_lite", "--level", "L2")
    fx(first, "config", "--itf", "tlul")
    assert json.loads(fx(first, "config", "--show", "--options", "--json"))["shared"] == {"itf": "tlul", "level": "L1"}
    assert json.loads(fx(second, "config", "--show", "--options", "--json"))["shared"] == {"itf": "axi_lite", "level": "L2"}
    assert fx(first, "config", "--select", second).strip() == str(second)
    assert json.loads(fx(first, "config", "--show", "--json"))["run_dir"] == str(first)
    fx(first, "config", "--itf", "all")
    assert json.loads(fx(first, "config", "--show", "--options", "--json"))["shared"]["itf"] == "all"
    assert [path.read_bytes() for path in paths] == originals
    assert legacy.read_text() == str(tmp_path / "unrelated")


def test_runtime_management_inherits_presentation(tmp_path, monkeypatch, capsys):
    """Use one presentation contract for all Config preference operations."""
    from flexsoc.interfaces.cli.main import FlexSoCCLI

    monkeypatch.delenv("FLEXSOC_ISOLATED", raising=False)
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()

    def fx(*args):
        """Execute a real public CLI action and return only stdout."""
        code = cli(list(args))
        captured = capsys.readouterr()
        assert code == 0, (args, captured.out, captured.err)
        return captured.out

    fx("config", "--init", "--name", "demo")
    fx("config", "--validate")
    originals = {path: path.read_bytes() for path in (
        run / ".flexsoc/settings.json",
        run / ".flexsoc/evidence/config/evidence.json",
    )}
    prefs = run / ".flexsoc/cli_settings.json"
    fx("tb", "--summary", "--itf", "axi_lite", "--json")
    updated = json.loads(fx("config", "--itf", "tlul"))
    assert updated["shared"]["itf"] == "tlul"
    assert updated["output"]["format"] == "json"
    assert "FlexSoC CLI Settings" in fx("config", "--lang", "python", "--plain")
    assert "FlexSoC CLI Settings" in fx("config", "--level", "L1", "--isolated")
    assert json.loads(prefs.read_text())["output"]["format"] == "json"
    updated = json.loads(fx("config", "--unset-option", "shared.lang"))
    assert "lang" not in updated["shared"]
    assert updated["output"]["format"] == "json"
    assert json.loads(fx("config", "--unset-option", "output.format")) == {
        "shared": {"itf": "tlul", "level": "L1"},
    }
    assert "FlexSoC CLI Settings" in fx("config", "--show", "--options")
    fx("config", "--show", "--json")
    assert json.loads(fx("config", "--reset-options")) == {}
    assert json.loads(prefs.read_text()) == {}
    assert "FlexSoC CLI Settings" in fx("config", "--show", "--options")
    assert all(path.read_bytes() == content for path, content in originals.items())
