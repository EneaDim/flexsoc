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
    settings = root / ".fx/settings.json"
    accepted = root / ".fx/evidence/config/evidence.json"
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
    fx("sta", "--show", "--stage", "post_impl")
    gls = json.loads(fx("gls", "--show"))
    assert gls["stage"] == "signoff/post_impl/axi_lite/gls/smoke"
    prefs = root / ".fx/cli_settings.json"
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
    assert data["shared"]["test"] == "smoke"
    fx("config", "--init", "--ws", second, "--name", "other")
    assert not (second / ".fx/cli_settings.json").exists()
    monkeypatch.setenv("FLEXSOC_WS", str(second))
    assert json.loads(fx("config", "--show", "--options", "--json")) == {}
    # Explicit --ws targets one invocation and never changes the calling shell.
    fx("config", "--show", "--ws", root, "--rich")
    assert json.loads(fx("config", "--show", "--options", "--json")) == {}
    monkeypatch.setenv("FLEXSOC_WS", str(root))
    assert json.loads(fx("config", "--show", "--options", "--json"))["shared"]["itf"] == "axi_lite"
    fx("config", "--show", "--json")
    updated = json.loads(fx("config", "--unset-option", "test"))
    assert "test" not in updated["shared"]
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
    paths = (first / ".fx/settings.json", first / ".fx/evidence/config/evidence.json")
    originals = [path.read_bytes() for path in paths]
    fx(first, "config", "--itf", "reg_iface")
    fx(second, "config", "--itf", "axi_lite")
    fx(first, "config", "--itf", "tlul")
    assert json.loads(fx(first, "config", "--show", "--options", "--json"))["shared"] == {"itf": "tlul"}
    assert json.loads(fx(second, "config", "--show", "--options", "--json"))["shared"] == {"itf": "axi_lite"}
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
        run / ".fx/settings.json",
        run / ".fx/evidence/config/evidence.json",
    )}
    prefs = run / ".fx/cli_settings.json"
    fx("tb", "--summary", "--itf", "axi_lite", "--json")
    updated = json.loads(fx("config", "--itf", "tlul"))
    assert updated["shared"]["itf"] == "tlul"
    assert updated["output"]["format"] == "json"
    assert "FlexSoC CLI Settings" in fx("config", "--lang", "python", "--plain")
    assert "FlexSoC CLI Settings" in fx("config", "--itf", "tlul", "--isolated")
    assert json.loads(prefs.read_text())["output"]["format"] == "json"
    updated = json.loads(fx("config", "--unset-option", "shared.lang"))
    assert "lang" not in updated["shared"]
    assert updated["output"]["format"] == "json"
    assert json.loads(fx("config", "--unset-option", "output.format")) == {
        "shared": {"itf": "tlul"},
    }
    assert "FlexSoC CLI Settings" in fx("config", "--show", "--options")
    fx("config", "--show", "--json")
    assert json.loads(fx("config", "--reset-options")) == {}
    assert json.loads(prefs.read_text()) == {}
    assert "FlexSoC CLI Settings" in fx("config", "--show", "--options")
    assert all(path.read_bytes() == content for path, content in originals.items())


def test_asic_and_reports_share_abstraction_workload_and_attempt(tmp_path, monkeypatch):
    """Capture real CLI requests without claiming any native EDA execution."""
    from flexsoc.interfaces.cli.main import FlexSoCCLI
    from flexsoc.interfaces.cli import review
    from flexsoc.api.signoff.sta.api import StaAPI
    from flexsoc.api.signoff.gls.api import GlsAPI
    from flexsoc.api.signoff.power_analysis.api import PowerAnalysisAPI
    from flexsoc.tasks.core.asic import StageResult

    monkeypatch.delenv("FLEXSOC_ISOLATED", raising=False)
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    assert FlexSoCCLI()(["config", "--init", "--name", "demo"]) == 0
    original = (run / ".fx/settings.json").read_bytes()
    requests = []

    def execute(self, request):
        requests.append(request)
        return StageResult(request.action, "signoff/probe", request.interface, "PASS",
                           "settings.json", "CLEAN", "CLEAN", "VERIFIED")

    for api in (StaAPI, GlsAPI, PowerAnalysisAPI):
        monkeypatch.setattr(api, "execute", execute)

    def fx(*args, expected=0):
        assert FlexSoCCLI()(list(args)) == expected

    fx("sta", "--run", "--itf", "tlul", "--stage", "post_impl", "--new-attempt")
    fx("gls", "--setup", "--test", "tracking")
    assert not requests[-1].new_attempt
    fx("gls", "--run")
    assert (requests[-1].interface, requests[-1].stage, requests[-1].test) == ("tlul", "post_impl", "tracking")
    assert requests[-1].new_attempt and not requests[-1].reuse
    fx("power_analysis", "--run", "--reuse")
    fx("sta", "--run")
    assert requests[-1].reuse and not requests[-1].new_attempt
    fx("sta", "--show")
    assert not requests[-1].reuse and not requests[-1].new_attempt
    fx("sta", "--run", "--new-attempt", "--reuse", expected=2)
    fx("gls", "--show", "--isolated")
    assert (requests[-1].interface, requests[-1].stage, requests[-1].test) == ("reg_iface", "post_syn", "smoke")
    fx("gls", "--show")
    assert requests[-1].test == "tracking"
    outputs = []
    monkeypatch.setattr(review, "generate", lambda *a, **kw: outputs.append(a) or 0)
    fx("power_analysis", "--view")
    assert outputs[-1][3:6] == ("tlul", "post_impl", ("tracking",))
    fx("report", "--view")
    assert outputs[-1][3:6] == ("tlul", "post_impl", ("tracking",))
    fx("sta", "--view", "--stage", "post_syn")
    fx("gls", "--show")
    assert requests[-1].stage == "post_syn"
    assert (run / ".fx/settings.json").read_bytes() == original


def test_cwd_workspaces_and_explicit_levels_across_processes(tmp_path, monkeypatch):
    """Use two directory contexts and persist only the intended preferences."""
    import os
    from tests.support.paths import REPOSITORY

    env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, (REPOSITORY / "src", REPOSITORY))))
    env.pop("FLEXSOC_WS", None)
    env.pop("FLEXSOC_ISOLATED", None)

    def fx(cwd, *args, expected=0):
        """Invoke the real public entry point from the specified working directory."""
        result = subprocess.run([sys.executable, "-m", "flexsoc.interfaces.cli.main", *map(str, args)],
                                cwd=cwd, env=env, capture_output=True, text=True, timeout=30)
        assert result.returncode == expected, (args, result.stdout, result.stderr)
        return json.loads(result.stdout) if expected == 0 else None

    first, second = tmp_path / "first", tmp_path / "second"
    for run, interface in ((first, "tlul"), (second, "axi_lite")):
        fx(tmp_path, "config", "--init", "--ws", run, "--name", run.name, "--json")
        fx(run, "config", "--validate", "--json")
        fx(run, "config", "--itf", interface, "--json")
        fx(run, "spec", "--setup", "--json")
    child = first / "spec"
    assert fx(child, "config", "--show", "--json")["run_dir"] == str(first)
    assert fx(child, "config", "--show", "--ws", second, "--json")["run_dir"] == str(second)
    assert fx(first, "trace", "--show", "--level", "L2", "--json")["interface"] == "tlul"
    assert fx(first, "trace", "--show", "--json")["level"] == "L1"
    assert fx(second, "trace", "--show", "--level", "L2", "--json")["interface"] == "axi_lite"
    for run, interface in ((first, "tlul"), (second, "axi_lite")):
        data = fx(run, "config", "--show", "--options", "--json")
        assert data["shared"] == {"itf": interface}
        settings = run / ".fx/settings.json"
        before = settings.read_bytes()
        fx(run, "config", "--level", "L3", expected=2)
        fx(run, "config", "--all", expected=2)
        assert settings.read_bytes() == before
